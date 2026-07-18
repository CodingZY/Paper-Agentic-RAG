# -*- coding: utf-8 -*-
"""retrieve/hybrid.py：混合检索编排（路由 → bm25+向量 RRF → rerank → [图扩展]）。

对应 README「图谱增强检索」+ TEST_PLAN 阶段4 编排，供阶段4 测试 T4.1/T4.5 与阶段5 agent 复用。
单次调用返回 context（拼好可喂 LLM 的上下文片段）+ trace（路由/各路命中/融合/rerank/图扩展，供 tracing）。

融合键（RRF 的 id）：
- chunk 级：f"{paper_id}:{chunk_index}"（bm25 用 MySQL chunk 主键、向量用 Qdrant point uuid，二者不一致，
  故用 (paper_id,chunk_index) 作公共键）；
- 论文级：str(paper_id)（bm25 与向量均以 paper_id 为键）。
"""
import logging
from typing import Any, Dict, List, Optional

from . import router, bm25, vector, rrf, rerank, graph_expand
from ..db import qdrant
from ..ingest import graph

logger = logging.getLogger("paper_agent.retrieve")


def _report_text(deepseek_report: Any) -> str:
    """把七字段报告拼成可重排的纯文本（deepdive 场景用）。"""
    if not deepseek_report:
        return ""
    if isinstance(deepseek_report, dict):
        return " ".join(f"{k}:{v}" for k, v in deepseek_report.items() if v)
    return str(deepseek_report)


def _context_text(hit: Dict[str, Any], context_field: str) -> str:
    """按场景取重排/上下文文本。"""
    if context_field == "deepseek_report":
        return _report_text(hit.get("deepseek_report")) or (hit.get("abstract") or "")
    if context_field == "content":
        return hit.get("content") or ""
    return hit.get("abstract") or hit.get("content") or ""


def _chunk_key(hit: Dict[str, Any]) -> str:
    return f"{hit.get('paper_id')}:{hit.get('chunk_index')}"


def hybrid_retrieve(query: str, top_k: int = 5, use_llm_router: bool = True,
                    force_graph_expand: Optional[bool] = None,
                    rerank_threshold: float = rerank.RERANK_THRESHOLD,
                    ) -> Dict[str, Any]:
    """混合检索主入口。

    :param query: 用户提问。
    :param top_k: 最终 context 取 top_k。
    :param use_llm_router: 路由是否用 LLM 分类（False 走规则兜底，确定性）。
    :param force_graph_expand: 强制开/关图扩展（None=按 query_type=reasoning 决定）。
    :param rerank_threshold: rerank 得分<该值丢弃。
    :return: {"context":[...], "trace":{...}}。
    """
    rt = router.route(query, use_llm=use_llm_router)
    scenario = rt["scenario"]
    cfg = rt
    trace: Dict[str, Any] = {
        "query": query, "scenario": scenario, "classifier": rt["classifier"],
        "year_min": rt["year_min"], "collection": rt["collection"],
        "context_field": rt["context_field"], "graph_expand_planned": False,
        "bm25": [], "vector": [], "rrf": [], "rerank": [], "graph_expand": [],
    }

    # ---- 两路检索 + RRF ----
    fused: List[Dict[str, Any]] = []
    if scenario == "detail":
        b = bm25.search_chunks(query, top_n=20)
        v = vector.search_chunks(query, top_n=20)
        for h in b:
            h["key"] = _chunk_key(h); h["text"] = _context_text(h, "content")
        for h in v:
            h["key"] = _chunk_key(h); h["text"] = _context_text(h, "content")
        fused_raw = rrf.rrf_fuse([b, v])
        by_key = {h["key"]: h for h in (b + v)}
        fused = [{**by_key[f["id"]], "fused_score": f["score"]} for f in fused_raw if f["id"] in by_key]
        trace["bm25"] = [{"id": h["key"], "score": h.get("score")} for h in b]
        trace["vector"] = [{"id": h["key"], "score": h.get("score")} for h in v]
    else:  # lookup / deepdive / reasoning —— 论文级
        b = bm25.search_papers(query, top_n=20)
        v = vector.search_abstracts(query, top_n=20, year_min=rt["year_min"])
        for h in b:
            h["key"] = str(h["paper_id"]); h["text"] = _context_text(h, "abstract")
        for h in v:
            h["key"] = str(h["paper_id"]); h["text"] = _context_text(h, rt["context_field"])
        fused_raw = rrf.rrf_fuse([b, v])
        by_key = {h["key"]: h for h in (b + v)}
        # 向量结果优先（含 deepseek_report 等全字段）；bm25 仅补 paper_id 命中
        for f in fused_raw:
            if f["id"] in by_key:
                h = dict(by_key[f["id"]])
                # 论文级统一补全字段：若该命中来自 bm25（无 deepseek_report），从 Qdrant 补
                if rt["context_field"] == "deepseek_report" and not h.get("deepseek_report"):
                    ap = qdrant.get_abstract_point(int(f["id"]))
                    if ap:
                        h.update({k: ap.get(k) for k in
                                  ("title", "year", "abstract", "deepseek_report")})
                    h["text"] = _context_text(h, rt["context_field"])
                h["fused_score"] = f["score"]
                fused.append(h)
        trace["bm25"] = [{"id": h["key"], "score": h.get("score")} for h in b]
        trace["vector"] = [{"id": h["key"], "score": h.get("score")} for h in v]

    trace["rrf"] = [{"id": h["key"], "score": h.get("fused_score")} for h in fused]

    # ---- rerank（按场景上下文文本）----
    ranked = rerank.rerank(query, fused, threshold=rerank_threshold)
    trace["rerank"] = [{"id": h.get("key") or str(h.get("id")), "score": h.get("score"),
                        "source": h.get("rerank_source")} for h in ranked]
    trace["rerank_source"] = ranked[0].get("rerank_source") if ranked else None

    # ---- 图扩展（仅 reasoning）----
    do_expand = (force_graph_expand if force_graph_expand is not None
                 else graph_expand.expand_enabled(scenario))
    trace["graph_expand_planned"] = do_expand
    context: List[Dict[str, Any]] = []
    if do_expand and ranked:
        seeds = [h["paper_id"] for h in ranked if h.get("paper_id") is not None][:top_k]
        nbrs = graph_expand.expand(seeds)
        trace["graph_expand"] = [{"paper_id": n["paper_id"], "weight": n["weight"],
                                  "shared": n.get("shared")} for n in nbrs]
        for n in nbrs:
            ap = qdrant.get_abstract_point(n["paper_id"])
            if not ap:
                continue
            context.append({
                "paper_id": n["paper_id"], "title": ap.get("title"),
                "text": ap.get("abstract") or _report_text(ap.get("deepseek_report")),
                "source": "graph_expand", "weight": n["weight"],
            })

    # ---- 组装最终 context（rerank 命中 + 图扩展邻居）----
    for h in ranked[:top_k]:
        context.append({
            "paper_id": h.get("paper_id"), "title": h.get("title"),
            "text": _context_text(h, rt["context_field"]),
            "source": "rerank", "score": h.get("score"),
            "fused_score": h.get("fused_score"),
        })

    return {"context": context, "trace": trace}
