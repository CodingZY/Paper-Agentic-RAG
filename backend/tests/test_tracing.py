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


from unittest.mock import MagicMock, patch


class _FakeObs:
    """模拟 langfuse observation：记录 update/end 调用。"""
    def __init__(self, name, root=None):
        self.name = name
        self._root = root
        self.id = f"obs-{name}"
        self.trace_id = "fake-trace-id"
        self.updated = []
        self.ended = False
        self._child_calls = 0
    def update(self, metadata=None, **kw):
        self.updated.append({"metadata": metadata, **kw})
    def end(self):
        self.ended = True
    def start_observation(self, name=None, **kw):
        self._child_calls += 1
        return _FakeObs(name, root=self)
    @property
    def child_calls(self):
        return self._child_calls


class _FakeRoot(_FakeObs):
    pass


class _FakeCtx:
    """模拟 langfuse start_as_current_observation 返回的 context manager。"""
    def __init__(self, root):
        self._root = root
    def __enter__(self):
        return self._root
    def __exit__(self, *a):
        return False


def _fake_lf():
    lf = MagicMock()
    root = _FakeRoot("agent_run")
    lf.start_as_current_observation.return_value = _FakeCtx(root)
    lf.get_trace_url.return_value = "http://localhost:3000/traces/fake"
    return lf, root


def test_langfuse_tracer_uses_mirror(monkeypatch):
    """LangfuseTracer.to_dict 走内存镜像，不依赖 langfuse 往返；span 经 root.start_observation 归 trace。"""
    from backend.agent import tracing_langfuse
    lf, root = _fake_lf()
    monkeypatch.setattr(tracing_langfuse, "_get_client", lambda: lf)
    monkeypatch.setattr(tracing_langfuse, "settings",
                        MagicMock(langfuse_base_url="http://localhost:3000",
                                  langfuse_public_key="pk", langfuse_secret_key="sk"))

    t = tracing_langfuse.LangfuseTracer("agent_run", {"question": "q"})
    sp = t.span("local_retriever")
    sp.record(local_hits=3, scenario="reasoning", bm25=[1], vector=[2], rrf=[3])
    sp.finish()
    d = t.to_dict()
    # 镜像结构
    assert d["node_count"] == 1
    assert d["spans"][0]["name"] == "local_retriever"
    assert "bm25" in d["spans"][0]["data"]
    assert d["scenario"] == "reasoning" and d["local_hits"] == 3
    # trace_url 来自 lf.get_trace_url
    assert d["trace_url"] == "http://localhost:3000/traces/fake"
    assert t.trace_url == "http://localhost:3000/traces/fake"
    # span 经 root.start_observation 创建（归同一 trace）
    assert root.child_calls >= 1
    # langfuse obs 被调 update + end
    assert sp._obs.updated and sp._obs.ended


def test_langfuse_tracer_failure_silent(monkeypatch):
    """langfuse 调用抛异常时不影响 to_dict（镜像仍可用）。"""
    from backend.agent import tracing_langfuse
    lf, root = _fake_lf()
    # 让 root.start_observation 抛
    root.start_observation = lambda **k: (_ for _ in ()).throw(RuntimeError("boom"))
    monkeypatch.setattr(tracing_langfuse, "_get_client", lambda: lf)
    monkeypatch.setattr(tracing_langfuse, "settings",
                        MagicMock(langfuse_base_url="x", langfuse_public_key="pk", langfuse_secret_key="sk"))
    t = tracing_langfuse.LangfuseTracer("t", {})
    sp = t.span("faq_check")  # 不抛
    sp.record(reused=True)
    sp.finish()
    d = t.to_dict()
    assert d["node_count"] == 1  # 镜像仍在
    assert d["spans"][0]["data"]["reused"] is True


def test_get_tracer_inprocess(monkeypatch):
    """TRACER_BACKEND=inprocess → InProcTracer。"""
    from backend.agent import tracing
    monkeypatch.setattr(tracing, "settings",
                        MagicMock(tracer_backend="inprocess", langfuse_base_url="x",
                                  langfuse_public_key="", langfuse_secret_key=""))
    tracing._BACKEND = None  # 重置缓存
    t = tracing.get_tracer("t")
    assert type(t).__name__ == "InProcTracer"


def test_get_tracer_auto_unreachable(monkeypatch):
    """auto + langfuse 不可达 → 降级 InProcTracer。"""
    from backend.agent import tracing
    monkeypatch.setattr(tracing, "settings",
                        MagicMock(tracer_backend="auto", langfuse_base_url="http://nope:9999",
                                  langfuse_public_key="pk", langfuse_secret_key="sk"))
    monkeypatch.setattr(tracing, "_probe_langfuse", lambda: False)
    tracing._BACKEND = None
    t = tracing.get_tracer("t")
    assert type(t).__name__ == "InProcTracer"


def test_get_tracer_cache(monkeypatch):
    """探活结果缓存：第二次不探活。"""
    from backend.agent import tracing
    monkeypatch.setattr(tracing, "settings",
                        MagicMock(tracer_backend="auto", langfuse_base_url="x",
                                  langfuse_public_key="pk", langfuse_secret_key="sk"))
    calls = {"n": 0}
    def _count():
        calls["n"] += 1
        return True
    monkeypatch.setattr(tracing, "_probe_langfuse", _count)
    tracing._BACKEND = None
    tracing.get_tracer("a")
    tracing.get_tracer("b")
    assert calls["n"] == 1  # 只探活一次


def test_flush_all_safe(monkeypatch):
    """flush_all 在无 langfuse client 时不抛。"""
    from backend.agent import tracing
    tracing._BACKEND = None
    tracing.flush_all()  # 无 client，静默



