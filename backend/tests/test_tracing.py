# -*- coding: utf-8 -*-
"""tracing 模块纯函数测试（inproc 结构 / factory 降级 / trace_url / flush）。"""
import time
from backend.agent.tracing import get_tracer
from backend.agent.tracing_inproc import InProcTracer


def test_inproc_to_dict_shape():
    """inproc to_dict 与 v1 一致：{spans, arxiv_triggered, node_count} + 顶层 scenario/local_hits/graph_expand_planned。"""
    t = InProcTracer()
    sp = t.span("faq_check")
    sp.record(reused=False)
    sp.finish()
    sp2 = t.span("local_retriever")
    sp2.record(local_hits=3, scenario="reasoning", bm25=[1], vector=[2],
               rrf=[3], rerank=[], graph_expand_planned=True)
    sp2.finish()
    d = t.to_dict()
    assert d["node_count"] == 2
    assert d["arxiv_triggered"] is False
    names = [s["name"] for s in d["spans"]]
    assert names == ["faq_check", "local_retriever"]
    # 顶层提升字段
    assert d["scenario"] == "reasoning"
    assert d["local_hits"] == 3
    assert d["graph_expand_planned"] is True
    # local_retriever span data 仍含 bm25/vector/rrf
    lr = d["spans"][1]
    assert "bm25" in lr["data"] and "vector" in lr["data"] and "rrf" in lr["data"]
    # latency_ms 合理
    for s in d["spans"]:
        assert 0 <= s["latency_ms"] <= 60_000


def test_inproc_arxiv_triggered_flag():
    t = InProcTracer()
    sp = t.span("arxiv_tool_node")
    sp.record(arxiv_triggered=True, arxiv_added=2)
    sp.finish()
    assert t.to_dict()["arxiv_triggered"] is True


def test_inproc_flush_noop():
    t = InProcTracer()
    t.flush()  # 不抛异常
