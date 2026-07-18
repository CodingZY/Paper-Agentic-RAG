# -*- coding: utf-8 -*-
"""api/chat.py：POST /api/chat SSE 流式问答（README「/api/chat SSE」+ TEST_PLAN T5.5/T5.4）。

事件序列：progress(start) → [progress(每节点)…] → trace → chunk(s) → final。
逐节点 progress：用 LangGraph app.stream（每完成一个节点 yield 一次），前端实时看到
「FAQ检查→意图分析→本地检索→召回评估→(arxiv补检)→生成」的检索过程（T5.4 可视化）。
final 含引用块。

关键：gen_events 保持**同步生成器**（test_stage5 用 list() 同步消费 + 注入 runner）。
HTTP 层用 _bridge 把同步 gen 跑在后台线程、帧经 asyncio.Queue 传递给 async 生成器——
**不阻塞 uvicorn 事件循环**（旧实现同步 run_agent 直接在 async 里跑会卡死事件循环，
导致 progress 帧发不出去、其它请求全挂、前端 10min 无响应）。
"""
import asyncio
import json
import threading
from typing import Any, Iterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ..agent.graph import build_app
from ..agent.tracing import get_tracer

router = APIRouter(prefix="/api", tags=["chat"])

# LangGraph 节点 → 中文标签（前端逐节点进度展示）
NODE_LABEL = {
    "faq_check": "FAQ 复用检查",
    "query_analyzer": "意图分析",
    "local_retriever": "本地混合检索",
    "evaluator": "召回评估",
    "arxiv_tool_node": "arxiv 补检下载",
    "generator": "生成答案",
}


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def gen_events(question: str, runner=None, force_refresh: bool = False) -> Iterator[str]:
    """生成 SSE 事件流（同步生成器，可 list() 消费；T5.5 注入 runner 走单调路径）。

    - runner 非空（测试注入 fast fake）→ 单调路径：progress→trace→chunk→final（T5.5 契约）。
    - runner=None（生产）→ app.stream 逐节点：每节点 yield progress（含 trace-so-far +
      local_hits/need_arxiv/query_type），最后 trace→chunk→final。
    """
    yield _sse("progress", {"stage": "start", "msg": "开始检索", "node": None})
    if not question or not question.strip():
        yield _sse("final", {"answer": "", "citations": [], "source": "agent", "error": "空提问"})
        return

    # 测试注入 runner → 单调路径
    if runner is not None:
        try:
            result = runner(question)
            yield _sse("trace", result.get("trace") or {})
            answer = result.get("answer") or ""
            for i in range(0, len(answer), 200):
                yield _sse("chunk", {"text": answer[i:i + 200]})
            yield _sse("final", {
                "answer": answer,
                "citations": result.get("citations") or [],
                "source": result.get("source", "agent"),
                "local_hits": result.get("local_hits", 0),
            })
        except Exception as e:
            yield _sse("progress", {"stage": "error", "msg": str(e)})
            yield _sse("final", {"answer": "", "citations": [], "source": "agent", "error": str(e)})
        return

    # 生产：app.stream 逐节点流式
    tracer = None
    try:
        tracer = get_tracer("chat_run", metadata={"question": question})
        app = build_app(tracer)
        init_state = {"question": question, "messages": [], "source": "agent",
                      "retried": False, "force_refresh": bool(force_refresh)}
        final: dict = dict(init_state)
        for chunk in app.stream(init_state, config={"recursion_limit": 30}):
            node = next(iter(chunk), "?") if isinstance(chunk, dict) else "?"
            st = chunk.get(node, {}) if isinstance(chunk, dict) else {}
            if isinstance(st, dict):
                final.update(st)
            yield _sse("progress", {
                "stage": node, "node": node,
                "msg": NODE_LABEL.get(node, node),
                "trace": tracer.to_dict(),
                "trace_url": tracer.trace_url,
                "local_hits": final.get("local_hits"),
                "need_arxiv": final.get("need_arxiv"),
                "query_type": final.get("query_type"),
                "source": final.get("source"),
                "arxiv_added": final.get("arxiv_added"),
            })
        yield _sse("trace", tracer.to_dict())
        answer = final.get("answer") or ""
        for i in range(0, len(answer), 200):
            yield _sse("chunk", {"text": answer[i:i + 200]})
        yield _sse("final", {
            "answer": answer,
            "citations": final.get("citations") or [],
            "source": final.get("source", "agent"),
            "local_hits": final.get("local_hits", 0),
        })
        tracer.flush()
    except Exception as e:
        yield _sse("progress", {"stage": "error", "msg": str(e)})
        yield _sse("final", {"answer": "", "citations": [], "source": "agent", "error": str(e)})
        if tracer is not None:
            tracer.flush()


_SENTINEL = object()


async def _bridge(sync_gen: Iterator[str]):
    """同步生成器 → async 生成器：后台线程跑 gen、帧经 asyncio.Queue 传递。

    避免同步 agent（LLM/embedding 阻塞调用）卡死事件循环；逐帧下发实现真流式。
    """
    loop = asyncio.get_event_loop()
    q: asyncio.Queue = asyncio.Queue()

    def _worker():
        try:
            for frame in sync_gen:
                asyncio.run_coroutine_threadsafe(q.put(frame), loop)
        except Exception as e:  # noqa
            asyncio.run_coroutine_threadsafe(q.put(_sse("progress", {"stage": "error", "msg": str(e)})), loop)
        finally:
            asyncio.run_coroutine_threadsafe(q.put(_SENTINEL), loop)

    threading.Thread(target=_worker, daemon=True).start()
    while True:
        item = await q.get()
        if item is _SENTINEL:
            break
        yield item


@router.post("/chat")
async def chat(req: Request):
    """SSE 流式问答。body: {"question": "..."}。"""
    try:
        body = await req.json()
    except Exception:
        body = {}
    question = (body.get("question") or "").strip() if isinstance(body, dict) else ""
    force_refresh = bool(body.get("force_refresh")) if isinstance(body, dict) else False
    return StreamingResponse(_bridge(gen_events(question, force_refresh=force_refresh)),
                             media_type="text/event-stream")
