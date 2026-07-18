# -*- coding: utf-8 -*-
"""agent/nodes.py：LangGraph 5 节点 + FAQ 短路（README「Nodes & Edges」）。

1. faq_check（前置短路）：faq_reuse 命中 → 直接给答案，不进 agent（T5.1/T5.2）。
2. query_analyzer：router.classify_query（LLM+规则回退）→ query_type/year_filter/need_graph_expand。
3. local_retriever：hybrid.hybrid_retrieve（三场景路由+RRF+rerank+[图扩展]）→ local_context + 命中数 + 引用。
4. evaluator：本地命中论文数 < K(3) → need_arxiv=True（T5.3）。
5. arxiv_tool_node：build_arxiv_query→search_and_download→ingest_arxiv_paper→build_graph（T5.7），复检回 local_retriever。
6. generator：LLM 据 context+question 生成最终答案 + 引用块；source=agent 时回写 FAQ。
"""
import logging
from typing import Any, Dict, List

from openai import OpenAI

from ..config import settings
from ..db import mysql
from ..ingest import pipeline, arxiv_dl
from ..retrieve import router, hybrid
from . import faq as faq_mod
from .tracing_inproc import InProcTracer as Tracer
from .state import AgentState

logger = logging.getLogger("paper_agent.agent")

K = 3   # 本地命中论文 < K → 触发 arxiv 补检（TEST_PLAN T5.3 / README「evaluator」）


def _llm() -> OpenAI:
    return OpenAI(base_url=settings.llm_api_base, api_key=settings.llm_api_key, timeout=300)


# ============================================================
# 1. FAQ 短路（T5.1/T5.2）
# ============================================================
def faq_check(state: AgentState, tracer: Tracer = None) -> AgentState:
    q = state.get("question", "")
    span = tracer.span("faq_check") if tracer else None
    # force_refresh：强制重新检索，跳过 FAQ 复用（demo 看全程用）
    if state.get("force_refresh"):
        state["source"] = "agent"
        if span: span.record(reused=False, forced=True)
        if span: span.finish()
        return state
    hit = faq_mod.faq_reuse(q) if q else None
    if hit:
        state["source"] = "faq"
        state["answer"] = hit["answer"]
        if span: span.record(reused=True, faq_id=hit["faq_id"], score=hit["score"])
    else:
        state["source"] = "agent"
        if span: span.record(reused=False)
    if span: span.finish()
    return state


# ============================================================
# 2. query_analyzer
# ============================================================
def query_analyzer(state: AgentState, tracer: Tracer = None) -> AgentState:
    q = state.get("question", "")
    span = tracer.span("query_analyzer") if tracer else None
    try:
        plan = router.classify_query(q)             # LLM 意图识别
    except Exception:
        plan = router.classify_query_rules(q)       # 规则回退
    state["query_type"] = plan.get("query_type") or "lookup"
    state["year_filter"] = plan.get("year")
    state["need_graph_expand"] = (state["query_type"] == "reasoning")
    if span: span.record(query_type=state["query_type"], year_filter=state["year_filter"],
                        need_graph_expand=state["need_graph_expand"]); span.finish()
    return state


# ============================================================
# 3. local_retriever
# ============================================================
def _paper_id_from_hit(hid: str) -> int:
    """rerank/rrf id → paper_id（chunk key 形如 'pid:idx' → pid；paper 级即 pid）。"""
    return int(str(hid).split(":")[0])


def local_retriever(state: AgentState, tracer: Tracer = None) -> AgentState:
    q = state.get("question", "")
    span = tracer.span("local_retriever") if tracer else None
    # arxiv 补检复检（retried=True）：补检元数据未入库，复跑 hybrid 结果不变 → 跳过，直接保留
    # arxiv 补检追加的 context/citations，省 ~20s 重复检索
    if state.get("retried") and state.get("local_context"):
        if span: span.record(local_hits=state.get("local_hits", 0), skipped="retried"); span.finish()
        logger.info("local_retriever: 补检后复检跳过 hybrid（保留 arxiv 补检 context）")
        return state
    rt = hybrid.hybrid_retrieve(q, top_k=K, use_llm_router=False,
                                force_graph_expand=state.get("need_graph_expand"))
    tr = rt.get("trace") or {}
    # 命中论文数 = rerank 通过阈值后的去重 paper 数
    rerank = tr.get("rerank") or []
    pids = []
    for h in rerank:
        try:
            pids.append(_paper_id_from_hit(h["id"]))
        except Exception:
            continue
    seen, distinct = set(), []
    for p in pids:
        if p not in seen:
            seen.add(p); distinct.append(p)
    state["local_hits"] = len(distinct)
    state["seed_paper_ids"] = distinct
    # 引用块
    cites: List[Dict[str, Any]] = []
    for pid in distinct:
        p = mysql.get_paper(pid)
        if p:
            cites.append({"paper_id": pid, "title": p.get("title"), "year": p.get("date"),
                          "pdf_url": p.get("pdf_url")})
    # arxiv 补检复检时（retried=True）：保留补检追加的 arxiv context/citations，本地检索结果在前
    arxiv_ctx = [c for c in (state.get("local_context") or [])
                 if isinstance(c, dict) and str(c.get("paper_id", "")).startswith("arxiv")]
    if arxiv_ctx:
        existing_cites = state.get("citations") or []
        seen_cite = {str(c.get("paper_id")) for c in cites if isinstance(c, dict)}
        for c in existing_cites:
            if isinstance(c, dict) and str(c.get("paper_id")) not in seen_cite:
                cites.append(c); seen_cite.add(str(c.get("paper_id")))
        state["local_context"] = (rt.get("context") or []) + arxiv_ctx
    else:
        state["local_context"] = rt.get("context") or []
    state["citations"] = cites
    if span:
        span.record(local_hits=state["local_hits"], scenario=tr.get("scenario"),
                    bm25=tr.get("bm25"), vector=tr.get("vector"), rrf=tr.get("rrf"),
                    rerank=rerank, graph_expand_planned=tr.get("graph_expand_planned"))
        span.finish()
    return state


# ============================================================
# 4. evaluator（T5.3）
# ============================================================
def evaluator(state: AgentState, tracer: Tracer = None) -> AgentState:
    span = tracer.span("evaluator") if tracer else None
    hits = state.get("local_hits", 0)
    # 本地命中论文数 < K → 补检（README「evaluator」）。已补检过则不再触发（防死循环）。
    need = (hits < K) and not state.get("retried", False)
    state["need_arxiv"] = bool(need)
    if span: span.record(local_hits=hits, need_arxiv=need); span.finish()
    return state


# ============================================================
# 5. arxiv_tool_node（T5.7）—— 问答时轻量补检：只取元数据，不下载/不入库
# ============================================================
def arxiv_tool_node(state: AgentState, tracer: Tracer = None,
                    max_new: int = 3) -> AgentState:
    """召回不足时联网补检：只检索 arxiv 元数据（秒级），把摘要补入 local_context 供 generator 用。

    **不在问答流里下载 PDF/走完整入库管线**——那要 MinerU+LLM×2+embed，每篇 6-7 分钟，
    问答会卡死 30min+（用户反馈「回答一直出不来」）。重入库操作留给 /arxiv 页用户主动触发。
    下载入库（max_results=10、cutoff=3）已写在 api/arxiv.py 的 /api/arxiv/download。
    """
    q = state.get("question", "")
    gap = f"本地命中 {state.get('local_hits', 0)} 篇，不足 K={K}"
    span = tracer.span("arxiv_tool_node") if tracer else None
    n_added = 0
    try:
        arxiv_q = arxiv_dl.build_arxiv_query(q, gap=gap)
        # search_list 只检索元数据（不下载 PDF、不 ingest），秒级
        metas = arxiv_dl.search_list(arxiv_q, max_results=max_new, cutoff_years=3)
        ctx = state.get("local_context") or []
        cites = state.get("citations") or []
        seen_pids = {c.get("paper_id") for c in cites if isinstance(c, dict)}
        for m in metas:
            if not m.get("abstract"):
                continue
            ctx.append({
                "paper_id": f"arxiv:{m.get('aid', '')}",
                "title": m.get("title", ""),
                "year": (m.get("date") or "")[:4] or None,
                "text": f"[arxiv 联网补检] {m.get('title','')}\n{m.get('abstract','')}",
            })
            aid = m.get("aid", "")
            if aid not in seen_pids:
                cites.append({"paper_id": aid, "title": m.get("title", ""),
                              "year": (m.get("date") or "")[:4] or None,
                              "pdf_url": m.get("pdf_url")})
                seen_pids.add(aid)
            n_added += 1
        state["local_context"] = ctx
        state["citations"] = cites
        state["local_hits"] = state.get("local_hits", 0) + n_added   # 补检后命中数更新
        state["arxiv_triggered"] = True
        state["arxiv_added"] = n_added
        state["retried"] = True
        logger.info("arxiv_tool_node: 联网补检 %d 篇元数据（不入库，秒级）", n_added)
    except Exception as e:
        logger.warning("arxiv_tool_node 失败（不阻断）: %s", e)
        state["retried"] = True    # 避免死循环
    if span: span.record(arxiv_triggered=True, arxiv_added=n_added); span.finish()
    return state


# ============================================================
# 6. generator
# ============================================================
_GEN_SYS = """你是论文研究助手。基于给定的检索上下文（来自已入库论文的摘要/报告/分块）回答用户问题。
要求：直接、准确、不臆造；在引用论观点处标注 [paper_id]；末尾用「## 引用」列出引用论文。"""


def generator(state: AgentState, tracer: Tracer = None) -> AgentState:
    q = state.get("question", "")
    # local_context 为 [{paper_id,title,text,...}]（hybrid 检索结果）；拼 text 作上下文
    ctx_items = state.get("local_context") or []
    ctx = "\n\n".join(str(c.get("text", "")) for c in ctx_items if isinstance(c, dict))[:15000]
    cites = state.get("citations") or []
    cite_block = "\n".join(f"[{c['paper_id']}] {c.get('title','')} ({c.get('year','')})" for c in cites)
    span = tracer.span("generator") if tracer else None
    answer = ""
    try:
        r = _llm().chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "system", "content": _GEN_SYS},
                      {"role": "user",
                       "content": f"用户问题：{q}\n\n检索上下文：\n{ctx}\n\n可引用论文：\n{cite_block}"}])
        answer = (r.choices[0].message.content or "").strip()
    except Exception as e:
        answer = f"(生成失败：{e})" if not ctx else "（基于本地上下文，生成异常，已返回原始片段）"
    state["answer"] = answer
    if state.get("source", "agent") == "agent":
        try:
            faq_mod.store_faq(q, answer)   # 回写历史 FAQ（T5.2）
        except Exception:
            pass
    if span: span.record(tokens=len(answer)); span.finish()
    return state
