# -*- coding: utf-8 -*-
"""langfuse 后端 tracer（v4 OTel-based）：后台上报 + 内存镜像。

to_dict() 永远走内存镜像（前端 SSE 同步），langfuse 异步上报并行不悖。
子 span 经 root.start_observation() 创建，自动归同一 trace（已验证 v4 API）。
所有 langfuse 调用 try/except，失败只 logger.debug，不影响主流程。
"""
import time
import logging
from typing import Any, Dict, List, Optional

from ..config import settings

logger = logging.getLogger("paper_agent.tracing")

_client = None  # langfuse.Langfuse 单例


def _get_client():
    """懒加载 langfuse client 单例。"""
    global _client
    if _client is not None:
        return _client
    from langfuse import Langfuse
    _client = Langfuse(
        host=settings.langfuse_base_url,
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
    )
    return _client


def _global_flush():
    """进程退出 flush（tracing.flush_all 调）。"""
    try:
        if _client is not None:
            _client.flush()
    except Exception as e:
        logger.debug("langfuse flush 失败: %s", e)


class LangfuseSpan:
    """langfuse observation 句柄 + 内存镜像。"""

    def __init__(self, name: str, obs, owner: "LangfuseTracer"):
        self.name = name
        self._obs = obs            # langfuse observation（可能为 None 若创建失败）
        self._owner = owner
        self.start = time.time()
        self.end: Optional[float] = None
        self.data: Dict[str, Any] = {}

    def record(self, **kw):
        self.data.update(kw)
        try:
            if self._obs is not None:
                self._obs.update(metadata=kw)
        except Exception as e:
            logger.debug("langfuse update 失败: %s", e)

    def finish(self):
        self.end = time.time()
        try:
            if self._obs is not None:
                self._obs.end()
        except Exception as e:
            logger.debug("langfuse end 失败: %s", e)

    def to_dict(self) -> Dict[str, Any]:
        dur = (self.end - self.start) if self.end is not None else (time.time() - self.start)
        return {"name": self.name, "latency_ms": round(dur * 1000, 1), "data": self.data}


class LangfuseTracer:
    """langfuse trace root + 子 span（兄弟归并）+ 内存镜像。"""

    def __init__(self, trace_name: str = "", metadata: Optional[Dict[str, Any]] = None):
        self.trace_name = trace_name
        self.metadata = metadata or {}
        self.spans: List[LangfuseSpan] = []
        self._root = None
        self._trace_url: Optional[str] = None
        lf = _get_client()
        try:
            # v4：start_as_current_observation 返回 context manager，with 进入拿到 root
            # LangfuseSpan；with 退出后 root 仍可建子 span（已验证 child 与 root 同 trace_id）。
            with lf.start_as_current_observation(name=trace_name or "trace",
                                                metadata=self.metadata) as root:
                self._root = root
                self._trace_url = lf.get_trace_url()
        except Exception as e:
            logger.debug("langfuse root 创建失败: %s", e)

    def span(self, name: str) -> LangfuseSpan:
        obs = None
        try:
            if self._root is not None:
                obs = self._root.start_observation(name=name, as_type="span")
        except Exception as e:
            logger.debug("langfuse span 创建失败 %s: %s", name, e)
        s = LangfuseSpan(name, obs, self)
        self.spans.append(s)
        return s

    def record(self, **kw):
        if self.spans:
            self.spans[-1].record(**kw)

    def flush(self):
        try:
            _global_flush()
        except Exception as e:
            logger.debug("langfuse flush 失败: %s", e)

    @property
    def trace_url(self) -> Optional[str]:
        return self._trace_url

    def to_dict(self) -> Dict[str, Any]:
        spans = [s.to_dict() for s in self.spans]
        out: Dict[str, Any] = {
            "spans": spans,
            "arxiv_triggered": any(s.data.get("arxiv_triggered") for s in self.spans),
            "node_count": len(spans),
            "trace_url": self._trace_url,
        }
        lr = next((s for s in self.spans if s.name == "local_retriever"), None)
        if lr:
            for k in ("scenario", "local_hits", "graph_expand_planned"):
                if k in lr.data:
                    out[k] = lr.data[k]
        return out
