# -*- coding: utf-8 -*-
"""agent/state.py：LangGraph agent 状态（README「State Schema」）。

5 节点共享状态：query_analyzer → local_retriever → evaluator → [arxiv_tool_node] → generator，
前置 FAQ 复用短路（命中即直接返回，不进 agent）。
"""
from typing import List, Optional, TypedDict, Any


class AgentState(TypedDict, total=False):
    messages: List[Any]              # 对话消息（含用户提问）
    question: str                     # 当前用户提问（从 messages 取出）
    query_plan: dict                  # 解析出的过滤条件（年份范围、关键词等）
    query_type: str                   # lookup/deepdive/detail/reasoning
    need_graph_expand: bool           # 推理类问题启用 1 跳图扩展
    year_filter: Optional[int]        # query_analyzer 提取的年份下限（>=当前-3）
    local_context: List[str]          # 召回的本地上下文（Chunk + Graph 扩展）
    local_hits: int                   # 本地 RRF 命中论文数
    need_arxiv: bool                  # 是否需要触发 arxiv 检索
    arxiv_triggered: bool             # 是否实际触发了 arxiv（tracing 用）
    arxiv_added: int                   # arxiv 补检追加的元数据篇数（tracing 用）
    seed_paper_ids: List[int]         # 种子论文 id（图扩展/引用用）
    citations: List[dict]             # 引用块（{paper_id,title,year,pdf_url}）
    answer: str                       # 最终综述/答案
    source: str                       # faq / agent（tracing 用）
    trace: dict                       # tracing 累积（节点 span + 检索分数）
    # 内部
    retried: bool                     # arxiv 补检后是否已复检（防死循环）
    force_refresh: bool               # 强制重新检索，跳过 FAQ 复用（demo 看全程用）
