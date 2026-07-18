# -*- coding: utf-8 -*-
"""阶段5 测试（TEST_PLAN T5.1~T5.6）：LangGraph agent + FAQ 复用 + arxiv 触发 + tracing + SSE。

- T5.1 FAQ 复用：相似问 → source=faq 直接复用历史答案
- T5.2 FAQ 不复用：无关问 → faq_reuse 返回 None（走 agent + 回写）
- T5.3 arxiv 触发：evaluator 规则 local_hits<K→need_arxiv；已补检不再触发；arxiv_tool_node mock 不崩
- T5.4 tracing：trace 含 5 节点 span + arxiv_triggered 标记
- T5.5 SSE：/api/chat 依次 progress→trace→chunk→final；final 含引用
- T5.6 图扩展：reasoning 问 → need_graph_expand + graph_expand_planned

依赖 case2 真实数据 + 真实 LLM/embedding（耗 token）。FAQ 测试前清 faqs 表（当前为测试专用，0 真实 FAQ）。
arxiv 真实下载（429 风险）用 mock search_and_download 规避，仅验逻辑。

运行：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage5.py -v -s
"""
import pytest

from backend.agent import graph, nodes, faq as faq_mod
from backend.agent.tracing_inproc import InProcTracer as Tracer
from backend.db import mysql, qdrant
from backend.ingest import arxiv_dl, pipeline
from fastapi.testclient import TestClient
from backend.main import app


# ============================================================
# 清理：只删测试前缀的 FAQ（TESTFAQ:），不动真实用户 FAQ
# ============================================================
_FAQ_PREFIX = "TESTFAQ:"
def _clean_test_faqs():
    """只删 question 以 TESTFAQ: 开头的测试 FAQ（mysql + qdrant）。真实用户 FAQ 保留。"""
    for f in mysql.list_faqs():
        if (f.get("question") or "").startswith(_FAQ_PREFIX):
            _clean_faqs(f["id"])


def _clean_faqs(*faq_ids):
    for fid in faq_ids:
        if fid is None:
            continue
        mysql.delete_faq(fid)
        try:
            qdrant._client().delete("faqs", points_selector=[fid])
        except Exception:
            pass


@pytest.fixture(autouse=True)
def _no_real_arxiv(monkeypatch):
    """每个用例前：mock 掉真实 arxiv（避免 429/下载挂起）。

    arxiv 节点逻辑已在 T5.3 单测验证；e2e 测的是 tracing/SSE/图扩展，不需真实 arxiv。
    **不再无差别清空 faqs**——/chat 真实问答会写 FAQ，autouse 全清会误删用户数据。
    各用例如需干净 faqs 环境，自行调 _clean_faqs（如 T5.1/test_t5_5 自己 store/clean）。
    """
    monkeypatch.setattr(arxiv_dl, "build_arxiv_query",
                        lambda q, gap="", **kw: 'cat:cs.CV AND ti:"test"')
    monkeypatch.setattr(arxiv_dl, "search_and_download", lambda *a, **kw: [])
    yield


# ============================================================
# T5.1 FAQ 复用（≥0.85）
# ============================================================
def test_t5_1_faq_reuse():
    # 只清测试前缀 FAQ，保留真实用户 FAQ
    _clean_test_faqs()
    q1 = _FAQ_PREFIX + "开放词汇目标检测近3年里程碑论文有哪些"
    a1 = "[TEST FAQ] OVOD 近三年里程碑：DINOv2、VLD、CoDet 等。"
    fid = faq_mod.store_faq(q1, a1)
    assert fid is not None
    try:
        # 相似问 Q2（措辞不同、语义同）→ 应复用 a1
        q2 = _FAQ_PREFIX + "近三年开放词汇目标检测有哪些里程碑"
        hit = faq_mod.faq_reuse(q2)
        assert hit is not None, "相似问应命中 FAQ 复用"
        assert hit["answer"] == a1
        assert hit["score"] >= faq_mod.FAQ_REUSE_THRESHOLD, \
            f"vec cosine 应≥0.85，实际 {hit['score']}"
        # run_agent 短路：source=faq，不进 agent
        res = graph.run_agent(q2)
        assert res["source"] == "faq", "FAQ 命中应短路，source=faq"
        assert res["answer"] == a1
    finally:
        _clean_faqs(fid)


# ============================================================
# T5.2 FAQ 不复用（<0.85）
# ============================================================
def test_t5_2_faq_no_reuse():
    """库内有 OVOD 综述类 FAQ，另问一个**主题不同**的 KB 问题（DINOv2 数据工程）
    → 与已存 FAQ 向量 cosine <0.85 → 不复用，走 agent 并回写新 FAQ。
    （不用「天气」等与知识库无关的问题——本系统是论文助手，测试问句均应在知识库主题域内。）"""
    _clean_test_faqs()
    q1 = _FAQ_PREFIX + "开放词汇目标检测近3年里程碑论文有哪些"
    a1 = "[TEST FAQ] OVOD 近三年里程碑综述。"
    fid = faq_mod.store_faq(q1, a1)
    try:
        # Q3：同为知识库主题（DINOv2 数据工程），但与 Q1（OVOD 里程碑综述）措辞/主题不同 → 不复用
        q3 = _FAQ_PREFIX + "DINOv2 的训练数据集规模、来源和数据清洗策略是什么"
        hit = faq_mod.faq_reuse(q3)
        assert hit is None, f"主题不同的 KB 问题不应命中 FAQ（cosine 应<0.85），实际 hit={hit}"
        # 走 agent：source=agent，且回写一条新 FAQ
        res = graph.run_agent(q3, force_refresh=True)
        assert res["source"] == "agent", "不复用应走 agent"
        faqs = mysql.list_faqs()
        written = [f for f in faqs if q3 in (f.get("question") or "")]
        assert written, "agent 路径应回写新 FAQ"
        for f in written:
            _clean_faqs(f["id"])
    finally:
        _clean_faqs(fid)


# ============================================================
# T5.3 arxiv 触发（evaluator 规则 + arxiv_tool_node mock）
# ============================================================
def test_t5_3_arxiv_trigger_rules():
    # 本地命中 < K=3 且未补检 → need_arxiv
    s = {"local_hits": 2, "retried": False}
    nodes.evaluator(s)
    assert s["need_arxiv"] is True, "命中<3 应触发 arxiv"

    # 命中 ≥ K → 不触发
    s = {"local_hits": 5, "retried": False}
    nodes.evaluator(s)
    assert s["need_arxiv"] is False, "命中≥3 不应触发"

    # 已补检过 → 不再触发（防死循环）
    s = {"local_hits": 0, "retried": True}
    nodes.evaluator(s)
    assert s["need_arxiv"] is False, "已补检不应再触发"


def test_t5_3_arxiv_tool_node_mocked(monkeypatch):
    """mock search_and_download 返回空 → arxiv_tool_node 不崩，标记 triggered/retried。
    用 KB 相关的检索式，不实连 arxiv。"""
    monkeypatch.setattr(arxiv_dl, "build_arxiv_query",
                        lambda q, gap="", **kw: 'cat:cs.CV AND (ti:"open vocabulary" OR abs:"detection")')
    monkeypatch.setattr(arxiv_dl, "search_and_download", lambda *a, **kw: [])
    s = {"question": "开放词汇目标检测中借鉴 CLIP 思想的方法", "local_hits": 0,
         "seed_paper_ids": [], "retried": False}
    nodes.arxiv_tool_node(s)
    assert s["arxiv_triggered"] is True
    assert s["retried"] is True


# ============================================================
# T5.4 tracing 完整（5 节点 span）
# ============================================================
@pytest.mark.e2e
def test_t5_4_tracing_complete():
    # force_refresh 跳过 FAQ 复用，保证走完整 agent 路径（无需清空真实 faqs）
    res = graph.run_agent("DINO 系列近几年的发展里程碑", force_refresh=True)
    trace = res.get("trace") or {}
    names = [sp["name"] for sp in trace.get("spans", [])]
    # 非 FAQ 路径应含 5 节点（faq_check/query_analyzer/local_retriever/evaluator/generator，
    # 若命中<3 还会插 arxiv_tool_node + 二次 local_retriever）
    assert "query_analyzer" in names and "local_retriever" in names and "generator" in names
    assert trace.get("node_count", 0) >= 5, f"应≥5 节点 span，实际 {names}"
    assert "arxiv_triggered" in trace
    # 每路检索分（local_retriever span 含 bm25/vector/rrf）
    lr = next((sp for sp in trace["spans"] if sp["name"] == "local_retriever"), None)
    assert lr and "bm25" in lr["data"] and "vector" in lr["data"] and "rrf" in lr["data"]
    # latency_ms 应为合理的持续时间（毫秒），而非时间戳×1000 的天文数字
    # 单节点跑 < 60s，故 latency_ms 应落在 [0, 60000]；若 >1e6 说明算成时间戳了（bug）
    for sp in trace["spans"]:
        lat = sp.get("latency_ms")
        assert lat is not None, f"span {sp['name']} 缺 latency_ms"
        assert 0 <= lat <= 60_000, \
            f"span {sp['name']} latency_ms={lat} 不合理（应为 0~60000ms 持续时间）"


# ============================================================
# T5.5 SSE 流式（progress→trace→chunk→final）
# ============================================================
@pytest.mark.e2e
def test_t5_5_sse_events_order():
    """SSE 事件顺序与结构。直接测 chat.gen_events（事件生成逻辑），runner 用 fast fake——
    本用例验 SSE 帧结构（progress→trace→chunk→final、final 含引用块），agent 逻辑见 T5.4/T5.6。
    （TestClient+StreamingResponse 全量收 body 在本环境会 hang，故直测生成器。）"""
    import json
    from backend.api import chat

    def fake_runner(question):
        return {"answer": "DINO 到 DINOv3 的演进：自蒸馏→通用视觉特征。" * 3,
                "citations": [{"paper_id": 162, "title": "DINO", "year": "2021-04",
                              "pdf_url": "https://arxiv.org/pdf/2104.14294"}],
                "source": "agent", "local_hits": 3, "trace": {"spans": [], "node_count": 5}}

    frames = list(chat.gen_events("DINO 到 DINOv3 的方法如何继承演进", runner=fake_runner))
    # 解析每帧
    events = []
    for frame in frames:
        ev, _, body = frame.partition("\n")
        assert ev.startswith("event: "), f"帧应以 event: 开头，实际 {frame[:20]!r}"
        evname = ev[7:].strip()
        assert body.startswith("data: "), f"帧应以 data: 开头"
        events.append((evname, json.loads(body[6:])))

    types = [e[0] for e in events]
    assert "progress" in types and "trace" in types and "chunk" in types and "final" in types, \
        f"应含四类事件，实际 {types}"
    assert types.index("progress") < types.index("trace") < types.index("final"), \
        f"顺序应为 progress→trace→final，实际 {types}"
    final = next(d for t, d in events if t == "final")
    assert "answer" in final and "citations" in final
    assert isinstance(final["citations"], list)
    assert final.get("answer"), "final 应含答案"
    assert final["citations"][0]["paper_id"] == 162, "final 引用块应携带论文信息"
    # chunk 应为 final.answer 的分段
    chunks = "".join(d["text"] for t, d in events if t == "chunk")
    assert chunks == final["answer"]


def test_t5_5_sse_empty_question():
    """空提问 → progress + final(error)，不崩。"""
    from backend.api import chat
    frames = list(chat.gen_events(""))
    assert len(frames) >= 2
    assert frames[0].startswith("event: progress")
    assert any(f.startswith("event: final") and '"error"' in f for f in frames)


# ============================================================
# T5.6 图扩展端到端（reasoning → need_graph_expand + planned）
# ============================================================
@pytest.mark.e2e
def test_t5_6_graph_expand_reasoning():
    # force_refresh 跳过 FAQ 复用，保证走完整 agent + 图扩展路径
    res = graph.run_agent("DINO 到 DINOv3 的方法如何继承演进、各自借鉴了哪些思想",
                          force_refresh=True)
    assert res.get("need_graph_expand") is True, "reasoning 问应 need_graph_expand=True"
    lr = next((sp for sp in res["trace"]["spans"] if sp["name"] == "local_retriever"), None)
    assert lr and lr["data"].get("graph_expand_planned") is True, "应启用图扩展"
    # 图扩展后召回 ≥ 不扩展（此处断言 context 非空 + 含 DINO 家族种子）
    assert res.get("local_hits", 0) >= 1
    seed = set(res.get("seed_paper_ids") or [])
    assert seed, "应有种子论文"
