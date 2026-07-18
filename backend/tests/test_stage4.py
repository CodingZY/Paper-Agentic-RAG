# -*- coding: utf-8 -*-
"""阶段4 测试（TEST_PLAN T4.0~T4.5）：混合检索引擎，基于 case2 真实数据。

执行顺序（硬性前置门，TEST_PLAN 阶段4 顶部）：
  T4.0.1 先跑 case2 4 篇完整入库（@e2e，慢，需 MinerU+arxiv+LLM+embed）
  → T4.0.2 校验 → T4.1~T4.5 对真实数据断言。

分层：
- 纯函数用例（不依赖 case2，always-green）：T4.1 RRF 数值 / T4.2 rerank 阈值 / T4.3 路由 / T4.4 year 过滤构造。
- 真实数据用例（依赖 T4.0.1 已跑，缺数据时 skip 并提示先跑 T4.0.1）。

运行（纯函数，快）：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage4.py -v -s -m "not e2e"
运行（含 case2 入库，慢 ~20min）：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage4.py::test_t4_0_1_ingest_case2 -v -s
  再跑真实数据用例：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage4.py -v -s -m "not e2e"
"""
import logging
from typing import Dict, List

import pytest
import requests
from openai import OpenAI
from qdrant_client import QdrantClient

from backend.retrieve import rrf, bm25, vector, rerank, router, graph_expand, hybrid
from backend.ingest import pipeline, arxiv_dl, graph
from backend.db import mysql, qdrant
from backend.config import settings

# case2 4 篇 arxiv id（TEST_PLAN T4.0.1，对齐 README case2）
CASE2 = [
    ("2104.14294", "DINO"),        # 2021-04
    ("2304.07193", "DINOv2"),      # 2023-04
    ("2508.10104", "DINOv3"),      # 2025-08（实测确认：title "DINOv3"）
    ("2403.10191", "GenRegionLang"),  # 2024-03（实测确认：Generative Region-Language Pretraining for Open-Ended Object Detection）
]


# ============================================================
# 服务就绪门（MinerU/Qdrant/LLM/embed 任一不可用则 skip e2e）
# ============================================================
def _services_up() -> str:
    try:
        requests.get(settings.mineru_api, timeout=5)
    except Exception as e:
        return f"MinerU 不可用: {e}"
    try:
        QdrantClient(url=settings.qdrant_url, timeout=10).get_collections()
    except Exception as e:
        return f"Qdrant 不可用: {e}"
    if not (settings.llm_api_key and settings.embed_api_key):
        return "缺少 LLM_API_KEY/EMBED_API_KEY"
    return ""


def _case2_pids() -> Dict[str, int]:
    """查 case2 4 篇是否已入库（按 arxiv id 派生 filename），返回 {name: paper_id}。"""
    out: Dict[str, int] = {}
    for aid, name in CASE2:
        p = mysql.get_paper_by_filename(f"{aid}.pdf")
        if p:
            out[name] = p["id"]
    return out


def _chunk_key(h: Dict) -> str:
    return f"{h.get('paper_id')}:{h.get('chunk_index')}"


# ============================================================
# T4.1 RRF 融合（纯函数，数值对）—— 不依赖 case2
# ============================================================
def test_t4_1_rrf_matches_handcalc():
    # TEST_PLAN 示例：BM25 rank=[A,B,C]、向量 rank=[B,A,D]，k=60
    bm25_rank = ["A", "B", "C"]
    vec_rank = ["B", "A", "D"]
    fused = rrf.rrf_fuse([bm25_rank, vec_rank], k=60)

    # 手算期望
    scores: Dict[str, float] = {}
    for lst in (bm25_rank, vec_rank):
        for rank, hid in enumerate(lst, start=1):
            scores[hid] = scores.get(hid, 0.0) + 1.0 / (60 + rank)
    expected = [{"id": k, "score": v} for k, v in
                sorted(scores.items(), key=lambda x: (-x[1]))]

    assert [f["id"] for f in fused] == [e["id"] for e in expected], \
        f"RRF 顺序与手算不符: {fused} vs {expected}"
    for f, e in zip(fused, expected):
        assert f["score"] == pytest.approx(e["score"], rel=1e-12)
    # A、B 各在一路 rank1+另一路 rank2 → 同分（最高）；C、D 仅一路 rank3 → 同分（次之）
    assert fused[0]["score"] > fused[-1]["score"]
    assert fused[0]["id"] in ("A", "B") and fused[-1]["id"] in ("C", "D")


def test_rrf_empty_and_single():
    assert rrf.rrf_fuse([]) == []
    assert rrf.rrf_fuse([[], []]) == []
    out = rrf.rrf_fuse([["X"]])
    assert out == [{"id": "X", "score": pytest.approx(1.0 / 61)}]


# ============================================================
# T4.2 rerank 阈值过滤（<0.3 丢弃）—— 真实打分，不依赖 case2
# ============================================================
def test_t4_2_rerank_threshold_filter():
    query = "self-supervised vision transformer distillation"
    docs = [
        {"id": "dino", "text": "DINO uses self-distillation for vision transformer representation learning"},
        {"id": "dinov2", "text": "DINOv2 learns robust visual features without supervision via ViT"},
        {"id": "unrelated", "text": "quantum error correction superconducting qubit circuits"},  # 0 词面重叠
    ]
    ranked = rerank.rerank(query, docs, threshold=0.3)

    # ① 结果得分全部 >= 阈值（<0.3 已丢弃）
    assert all(d["score"] >= 0.3 for d in ranked), \
        f"存在 <0.3 未过滤: {[(d['id'], d['score']) for d in ranked]}"
    # ② 0 词面重叠的无关文档被丢弃（fallback 得分 0.0；真实 BGE 亦极低）
    assert all(d["id"] != "unrelated" for d in ranked), "无关文档应被 <0.3 过滤"
    # ③ 按分降序
    scs = [d["score"] for d in ranked]
    assert scs == sorted(scs, reverse=True)
    # ④ 至少保留一个相关文档
    assert len(ranked) >= 1
    # ⑤ 标注打分来源（bge 或 fallback）
    assert ranked[0].get("rerank_source") in ("bge", "fallback")


def test_rerank_empty():
    assert rerank.rerank("q", [], threshold=0.3) == []


# ============================================================
# T4.3 三场景路由（规则兜底，确定性）—— 不依赖 case2
# ============================================================
def test_t4_3_router_scenarios():
    cases = [
        ("DINO系列近几年的发展里程碑", "lookup", "paper_abstracts"),
        ("DINOv2的消融实验设计逻辑", "deepdive", "paper_abstracts"),
        ("DINO论文里自蒸馏公式的推导细节", "detail", "paper_chunks"),
    ]
    for q, exp_scenario, exp_col in cases:
        rt = router.route(q, use_llm=False)            # 规则兜底，确定性
        assert rt["scenario"] == exp_scenario, f"{q} -> {rt['scenario']}"
        assert rt["collection"] == exp_col, f"{q} -> {rt['collection']}"
    # deepdive 取 deepseek_report 字段；detail 取 chunk content
    assert router.scenario_config("deepdive")["context_field"] == "deepseek_report"
    assert router.scenario_config("detail")["context_field"] == "content"
    # reasoning 启用图扩展；其余不启用
    assert router.scenario_config("reasoning")["graph_expand"] is True
    assert router.scenario_config("lookup")["graph_expand"] is False


def test_router_year_extraction():
    rt = router.route("2024年以来的开放词汇检测里程碑", use_llm=False)
    assert rt["year_min"] == 2024                       # lookup 可过滤 → year_min 生效
    rt2 = router.route("DINOv2的消融设计逻辑", use_llm=False)
    assert rt2["year_min"] is None                       # deepdive 不可过滤 → year_min 置空


# ============================================================
# T4.4 year 过滤构造（纯）—— 不依赖 case2
# ============================================================
def test_t4_4_year_filter_build():
    assert vector._year_filter(None) is None
    flt = vector._year_filter(2024)
    assert flt is not None and flt.must
    cond = flt.must[0]
    assert cond.key == "year"
    assert cond.range.gte == 2024


# ============================================================
# T4.0.1 case2 数据入库（@e2e，慢）—— 阶段4 前置门
# ============================================================
@pytest.mark.e2e
def test_t4_0_1_ingest_case2():
    msg = _services_up()
    if msg:
        pytest.skip(msg)

    pids: List[int] = []
    for aid, name in CASE2:
        result = arxiv_dl.search_by_id(aid)
        assert result is not None, f"arxiv 未查到 {aid}({name})"
        info = pipeline.ingest_arxiv_paper(result)
        pids.append(info["paper_id"])
        # 每篇落库完整：arxiv_papers + 报告 + 节点 + chunk + Qdrant abstract
        assert info["chunks"] >= 1, f"{name} 未切出 chunk"

    # 跨文档建图（B3 语义连边：DINO 家族语义同源 self-supervised/distillation/ViT）
    n_edges = pipeline.build_graph(pids)
    assert n_edges >= 1, f"case2 4 篇未建出任何图边(B3 语义 weight<阈值): edges={n_edges}"

    # 幂等：再跑一次应全部跳过（已完整入库）
    again = pipeline.ingest_arxiv_paper(arxiv_dl.search_by_id(CASE2[0][0]))
    assert again["skipped"] is True, "重复入库应跳过(幂等)"


# ============================================================
# case2 真实数据夹具（缺数据时 skip，提示先跑 T4.0.1）
# ============================================================
@pytest.fixture(scope="module")
def case2():
    pids = _case2_pids()
    if len(pids) < 4:
        pytest.skip(f"case2 未完整入库({len(pids)}/4)；先跑 "
                    f"pytest test_stage4.py::test_t4_0_1_ingest_case2 -m e2e")
    return pids


# ============================================================
# T4.0.2 数据就绪校验
# ============================================================
def test_t4_0_2_data_ready(case2):
    family = set(case2.values())
    # 4 篇均有节点 + chunk + Qdrant abstract point
    for name, pid in case2.items():
        assert mysql.get_graph_node(pid) is not None, f"{name} 缺 graph_node"
        assert mysql.get_chunks(pid), f"{name} 缺 chunks"
        assert qdrant.get_abstract_point(pid) is not None, f"{name} 缺 Qdrant abstract point"
    # 4 篇间至少 1 条真实连边
    edges = [e for e in mysql.get_all_edges()
             if e["src_paper_id"] in family or e["dst_paper_id"] in family]
    assert len(edges) >= 1, "case2 4 篇间无任何 graph_edges"


# ============================================================
# T4.1 RRF（真实 rank，基于 case2）
# ============================================================
def test_t4_1_rrf_real(case2):
    query = "self-distillation 在视觉表征学习中的作用"
    b = bm25.search_chunks(query, top_n=20)
    v = vector.search_chunks(query, top_n=20)
    assert b and v, "case2 chunk 检索为空，无法验证 RRF"
    bl = [{"id": _chunk_key(h)} for h in b]
    vl = [{"id": _chunk_key(h)} for h in v]
    fused = rrf.rrf_fuse([bl, vl], k=60)

    # 手算期望（用同一真实 rank）
    scores: Dict[str, float] = {}
    for lst in (bl, vl):
        for rank, h in enumerate(lst, start=1):
            scores[h["id"]] = scores.get(h["id"], 0.0) + 1.0 / (60 + rank)
    expected_ids = [k for k, _ in sorted(scores.items(), key=lambda x: (-x[1]))]
    assert [f["id"] for f in fused] == expected_ids, "真实 rank RRF 与手算不符"
    # DINO 家族语义相关：top 命中应来自 case2 论文
    family = set(case2.values())
    top_paper_ids = {_chunk_key(h).split(":")[0] for h in (b + v)}
    assert family & {int(p) for p in top_paper_ids}, "召回未命中任何 case2 论文"


# ============================================================
# T4.2 rerank（真实数据，基于 case2）
# ============================================================
def test_t4_2_rerank_real(case2):
    query = "DINO self-distillation method for vision"
    v = vector.search_chunks(query, top_n=10)
    assert v, "case2 向量检索为空"
    docs = [{"id": h["id"], "text": h.get("content") or "", "paper_id": h["paper_id"]} for h in v]
    # 补一条无关文档，保证 <0.3 过滤可验证
    docs.append({"id": "UNREL", "text": "量子纠错超导量子比特线路 quantum error correction", "paper_id": None})
    ranked = rerank.rerank(query, docs, threshold=0.3)

    assert all(d["score"] >= 0.3 for d in ranked), "存在 <0.3 未过滤"
    assert all(d["id"] != "UNREL" for d in ranked), "无关文档应被过滤"
    assert len(ranked) >= 1
    # 相关文档来自 case2
    assert any(d["paper_id"] in set(case2.values()) for d in ranked), "重排未保留 case2 相关 chunk"


# ============================================================
# T4.3 三场景路由（真实 query + 真实召回非空）
# ============================================================
def test_t4_3_router_real_nonempty(case2):
    cases = [
        ("DINO系列近几年的发展里程碑", "paper_abstracts"),
        ("DINOv2的消融实验设计逻辑", "paper_abstracts"),
        ("DINO论文里自蒸馏公式的推导细节", "paper_chunks"),
    ]
    for q, exp_col in cases:
        rt = router.route(q, use_llm=False)
        assert rt["collection"] == exp_col, f"{q} -> {rt['collection']}"
        if exp_col == "paper_chunks":
            hits = vector.search_chunks(q, top_n=5)
        else:
            hits = vector.search_abstracts(q, top_n=5, year_min=rt["year_min"])
        assert hits, f"{q} 路由命中 {exp_col} 但真实召回为空"


# ============================================================
# T4.4 year 过滤（真实年份分布，基于 case2）
# ============================================================
def test_t4_4_year_filter_real(case2):
    q = "vision transformer self-supervised representation"
    # year>=2024 → 仅 DINOv3(2025)/GenRegionLang(2024)
    hi = vector.search_abstracts(q, top_n=20, year_min=2024)
    yrs = [h["year"] for h in hi if h.get("year") is not None]
    assert yrs and all(y >= 2024 for y in yrs), f"year 过滤后含 <2024: {yrs}"
    must = {case2["DINOv3"], case2["GenRegionLang"]}
    assert any(h["paper_id"] in must for h in hi), "year>=2024 未召回 DINOv3/GenRegionLang"

    # 不过滤 → DINO(2021)/DINOv2(2023) 回归
    all_hits = vector.search_abstracts(q, top_n=20)
    all_yrs = [h["year"] for h in all_hits if h.get("year") is not None]
    assert any(y < 2024 for y in all_yrs), f"未过滤应含 <2024: {all_yrs}"


# ============================================================
# T4.5 图扩展（推理类问题，case2 真实图边）
# ============================================================
def test_t4_5_graph_expand_real(case2):
    family = set(case2.values())

    # a) 仅 reasoning 触发扩展；非推理不扩展
    assert graph_expand.expand_enabled("reasoning") is True
    assert graph_expand.expand_enabled("lookup") is False

    # b) 1 跳扩展 == 该种子直接邻居（weight>=OPERATIONAL 阈值，top5），仅 1 跳
    for name, pid in case2.items():
        nbrs = graph_expand.expand([pid], top=5)
        nbr_pids = {n["paper_id"] for n in nbrs}
        direct = {e["dst_paper_id"] if e["src_paper_id"] == pid else e["src_paper_id"]
                   for e in mysql.get_edges_of(pid)
                   if (e.get("weight") or 0) >= graph.OPERATIONAL_WEIGHT_THRESHOLD}
        assert nbr_pids <= direct, f"{name} 扩展超出 1 跳直接邻居: {nbr_pids} vs {direct}"

    # c) 至少一条 DINO 家族内部边（B3 语义建图成功）
    has_family_edge = False
    for name, pid in case2.items():
        if any(n["paper_id"] in family for n in graph_expand.expand([pid], top=5)):
            has_family_edge = True
            break
    assert has_family_edge, "case2 家族内部无图边（实体抽取/建边未达阈值）"

    # d) hybrid 编排：reasoning 启用图扩展，lookup 不启用
    rt_reason = hybrid.hybrid_retrieve(
        "DINO到DINOv3的方法如何继承演进、各自借鉴了哪些思想", top_k=3, use_llm_router=False)
    assert rt_reason["trace"]["graph_expand_planned"] is True, "reasoning 应启用图扩展"
    rt_lookup = hybrid.hybrid_retrieve(
        "DINO系列近几年的发展里程碑", top_k=3, use_llm_router=False)
    assert rt_lookup["trace"]["graph_expand_planned"] is False, "lookup 不应启用图扩展"
