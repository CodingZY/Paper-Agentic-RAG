# -*- coding: utf-8 -*-
"""agent/tracing.py：轻量级 in-process tracer（README 称 langfuse，本环境无 langfuse 服务）。

产出与 TEST_PLAN T5.4 断言一致的可观测结构：5 节点 span + 每路检索的 BM25/向量/融合分 +
arxiv 是否触发标记 + tokens/耗时。经 SSE trace 事件下发前端 tracing 抽屉。
接口与 langfuse 一致（span(name)/record/finish），后续可替换为 langfuse client 不改调用方。
"""
import time
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("paper_agent.tracing")


class Span:
    def __init__(self, name: str):
        self.name = name
        self.start = time.time()
        self.end: Optional[float] = None
        self.data: Dict[str, Any] = {}      # 检索分数 / arxiv 标记 / tokens 等

    def record(self, **kw):
        self.data.update(kw)

    def finish(self):
        self.end = time.time()

    def to_dict(self) -> Dict[str, Any]:
        # 持续时间 = end-start（已 finish）；未 finish 则用当前时间。注意：不能用
        # `self.end or time.time() - self.start`——or 优先级低于 -，且 self.end 是时间戳（truthy），
        # 会直接返回时间戳×1000 得到天文数字。显式判断 end 是否已设置。
        if self.end is not None:
            dur = self.end - self.start
        else:
            dur = time.time() - self.start
        return {
            "name": self.name,
            "latency_ms": round(dur * 1000, 1),
            "data": self.data,
        }


class Tracer:
    """累积 span；最终 to_dict() 供 SSE trace 事件。"""

    def __init__(self):
        self.spans: List[Span] = []
        self._cur: Optional[Span] = None

    def span(self, name: str) -> Span:
        s = Span(name)
        self.spans.append(s)
        self._cur = s
        return s

    def record(self, **kw):
        if self._cur:
            self._cur.record(**kw)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "spans": [s.to_dict() for s in self.spans],
            "arxiv_triggered": any(
                s.data.get("arxiv_triggered") for s in self.spans),
            "node_count": len(self.spans),
        }
