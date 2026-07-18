# -*- coding: utf-8 -*-
"""agent/graph.py：LangGraph 5 节点编排（README「Nodes & Edges」）。

START → faq_check →[faq 命中? END : query_analyzer]
       → local_retriever → evaluator →[need_arxiv 且未补检? arxiv_tool_node → local_retriever : generator]
       → generator → END
"""
from functools import partial
from typing import Any, Dict

from langgraph.graph import StateGraph, START, END

from . import nodes
from .state import AgentState
from .tracing import get_tracer
from .tracing_inproc import InProcTracer


def build_app(tracer: InProcTracer = None):
    """构造编译后的 LangGraph app；tracer 非空则各节点绑定 tracer 记录 span。"""
    g = StateGraph(AgentState)

    def bind(fn):
        return partial(fn, tracer=tracer) if tracer else fn

    g.add_node("faq_check", bind(nodes.faq_check))
    g.add_node("query_analyzer", bind(nodes.query_analyzer))
    g.add_node("local_retriever", bind(nodes.local_retriever))
    g.add_node("evaluator", bind(nodes.evaluator))
    g.add_node("arxiv_tool_node", bind(nodes.arxiv_tool_node))
    g.add_node("generator", bind(nodes.generator))

    g.add_edge(START, "faq_check")
    g.add_conditional_edges(
        "faq_check",
        lambda s: END if s.get("source") == "faq" else "query_analyzer")
    g.add_edge("query_analyzer", "local_retriever")
    g.add_edge("local_retriever", "evaluator")
    g.add_conditional_edges(
        "evaluator",
        lambda s: "arxiv_tool_node" if (s.get("need_arxiv") and not s.get("retried"))
        else "generator")
    g.add_edge("arxiv_tool_node", "local_retriever")   # 补检后复检
    g.add_edge("generator", END)
    return g.compile()


def run_agent(question: str, top_k: int = 3, force_refresh: bool = False) -> Dict[str, Any]:
    """跑完整 agent（FAQ 短路 + 5 节点），返回最终 state（含 trace）。

    force_refresh=True 时跳过 FAQ 复用，强制走完整检索流程（测试/演示看全程用）。
    """
    tracer = get_tracer("agent_run", metadata={"question": question})
    app = build_app(tracer)
    state: AgentState = {"question": question, "messages": [], "source": "agent",
                        "retried": False, "force_refresh": force_refresh}
    result = app.invoke(state, config={"recursion_limit": 30})
    result["trace"] = tracer.to_dict()
    tracer.flush()
    return result
