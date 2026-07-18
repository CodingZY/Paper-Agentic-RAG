# -*- coding: utf-8 -*-
"""pytest 配置：把 paper_agent 目录加入 sys.path，使 `backend.*` 可导入；注册 e2e marker。"""
import sys
import os
from pathlib import Path

import pytest

PAPER_AGENT_ROOT = Path(__file__).resolve().parents[2]  # .../paper_agent
if str(PAPER_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(PAPER_AGENT_ROOT))


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: 真实端到端用例(慢/耗 token，需 MinerU+arxiv)")


@pytest.fixture(autouse=True)
def _force_inprocess_tracer(monkeypatch):
    """测试默认用 in-process tracer（不依赖 docker langfuse）+ 重置后端缓存。

    每个 test 之间重置 tracing._BACKEND，避免上一个 test 的探活结果污染。
    """
    monkeypatch.setenv("TRACER_BACKEND", "inprocess")
    from backend.agent import tracing
    tracing._BACKEND = None
    yield
    tracing._BACKEND = None

