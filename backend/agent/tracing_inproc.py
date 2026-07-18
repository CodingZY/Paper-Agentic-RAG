# -*- coding: utf-8 -*-
"""in-process tracer（v1 行为迁移）。内存累积 span，to_dict() 同步喂 SSE。

无外部依赖，测试/CI/无 langfuse 时使用。接口与 LangfuseTracer 一致。
"""
import time
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("paper_agent.tracing")


class InProcSpan:
    def __init__(self, name: str):
        self.name = name
        self.start = time.time()
        self.end: Optional[float] = None
        self.data: Dict[str, Any] = {}

    def record(self, **kw):
        self.data.update(kw)

    def finish(self):
        self.end = time.time()

    def to_dict(self) -> Dict[str, Any]:
        # 持续时间：已 finish 则 end-start，否则用当前时间。不能用 `self.end or ...`，
        # 因为 or 优先级低于 -，且 self.end 是时间戳（truthy）会返回时间戳×1000。
        if self.end is not None:
            dur = self.end - self.start
        else:
            dur = time.time() - self.start
        return {"name": self.name, "latency_ms": round(dur * 1000, 1), "data": self.data}


class InProcTracer:
    """累积 span；to_dict() 供 SSE。trace_url=None（无 langfuse 后端）。"""

    def __init__(self, trace_name: str = "", metadata: Optional[Dict[str, Any]] = None):
        self.trace_name = trace_name
        self.metadata = metadata or {}
        self.spans: List[InProcSpan] = []
        self._cur: Optional[InProcSpan] = None

    def span(self, name: str) -> InProcSpan:
        s = InProcSpan(name)
        self.spans.append(s)
        self._cur = s
        return s

    def record(self, **kw):
        if self._cur:
            self._cur.record(**kw)

    def flush(self):
        """no-op（in-process 无后台缓冲）。"""
        pass

    @property
    def trace_url(self) -> Optional[str]:
        return None

    def to_dict(self) -> Dict[str, Any]:
        spans = [s.to_dict() for s in self.spans]
        out: Dict[str, Any] = {
            "spans": spans,
            "arxiv_triggered": any(s.data.get("arxiv_triggered") for s in self.spans),
            "node_count": len(spans),
            "trace_url": None,
        }
        # 从 local_retriever span 提升关键字段到顶层（前端 ChatView 期望）
        lr = next((s for s in self.spans if s.name == "local_retriever"), None)
        if lr:
            for k in ("scenario", "local_hits", "graph_expand_planned"):
                if k in lr.data:
                    out[k] = lr.data[k]
        return out
