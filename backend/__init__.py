# -*- coding: utf-8 -*-
"""backend 包：paper_agent 后端根包。

约定：所有模块统一通过 `from backend.config import settings` 读取配置，
不直接读 os.getenv，便于测试时注入与集中管理。
"""
