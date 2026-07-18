# -*- coding: utf-8 -*-
"""pytest 配置：把 paper_agent 目录加入 sys.path，使 `backend.*` 可导入；注册 e2e marker。"""
import sys
from pathlib import Path

PAPER_AGENT_ROOT = Path(__file__).resolve().parents[2]  # .../paper_agent
if str(PAPER_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(PAPER_AGENT_ROOT))


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: 真实端到端用例(慢/耗 token，需 MinerU+arxiv)")
