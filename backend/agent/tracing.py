# -*- coding: utf-8 -*-
"""tracer 协议 + 工厂。env TRACER_BACKEND 选后端：auto|langfuse|inprocess。

- inprocess：纯内存（测试/CI/无 langfuse）。
- langfuse：后台上报 + 内存镜像（to_dict 走镜像，前端 SSE 同步）。
- auto：探活 langfuse /health，可达用 langfuse 否则降级 inprocess。

调用方一律 get_tracer(trace_name, metadata)，节点仍用 tracer.span/record/finish（零改）。
"""
import logging
from typing import Any, Dict, Optional

from ..config import settings
from .tracing_inproc import InProcTracer

# 向后兼容别名：v1 调用方 `from .tracing import Tracer` 仍可用（Task 5 正式接 get_tracer）
Tracer = InProcTracer

logger = logging.getLogger("paper_agent.tracing")

_BACKEND: Optional[str] = None  # 探活结果缓存（单例）


def _probe_langfuse() -> bool:
    """GET {LANGFUSE_BASE_URL}/api/public/health，2s 超时。可达+有 key 返回 True。"""
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return False
    try:
        import requests
        r = requests.get(f"{settings.langfuse_base_url}/api/public/health", timeout=2)
        return r.status_code == 200
    except Exception as e:
        logger.warning("langfuse 探活失败，降级 in-process tracer: %s", e)
        return False


def _resolve_backend() -> str:
    global _BACKEND
    if _BACKEND is not None:
        return _BACKEND
    want = (settings.tracer_backend or "auto").lower()
    if want == "inprocess":
        _BACKEND = "inprocess"
    elif want == "langfuse":
        _BACKEND = "langfuse"
    else:  # auto
        _BACKEND = "langfuse" if _probe_langfuse() else "inprocess"
        if _BACKEND == "inprocess":
            logger.warning("TRACER_BACKEND=auto 且 langfuse 不可达，使用 in-process tracer")
    return _BACKEND


def get_tracer(trace_name: str = "", metadata: Optional[Dict[str, Any]] = None):
    """按 TRACER_BACKEND 返回 tracer 实例。每次调用建新实例（每条 trace 独立）。"""
    backend = _resolve_backend()
    if backend == "langfuse":
        try:
            from .tracing_langfuse import LangfuseTracer
            return LangfuseTracer(trace_name, metadata)
        except Exception as e:
            logger.warning("LangfuseTracer 构造失败，降级 in-process: %s", e)
    return InProcTracer(trace_name, metadata)


def flush_all():
    """进程退出时 flush（main.py shutdown 调用）。"""
    try:
        from .tracing_langfuse import _global_flush
        _global_flush()
    except Exception:
        pass
