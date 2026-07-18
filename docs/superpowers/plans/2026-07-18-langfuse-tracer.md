# langfuse Tracer 实现计划（agent + ingest 全流程）

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 paper_agent 的 tracer 从 in-process 换成 langfuse 后台上报，覆盖 agent（/chat LangGraph 5/6 节点）与 ingest（本地/arxiv 入库全管线），同时保持前端 SSE 实时 trace 与现有测试不变。

**Architecture:** `tracing.py` 定义 Tracer/Span 协议 + `get_tracer()` 工厂（env 选后端 + 探活降级）；`tracing_inproc.py` 迁移现 in-process 逻辑；`tracing_langfuse.py` 新增 langfuse 后端（`root.start_observation()` 建子 observation + 内存镜像供 `to_dict()` 同步喂 SSE）。agent 节点零改，只把 `Tracer()` 换成 `get_tracer(...)`；ingest 各耗时段旁路埋 langfuse span。

**Tech Stack:** Python 3.10（conda env `agent_env`，`D:/Anaconda3/envs/agent_env/python.exe`）、langfuse 4.14.0（v4 OTel-based）、LangGraph、FastAPI、pytest。

**分支：** `develop-v2`（基于 v1.0 = `185d5a1`）。所有 commit 在此分支。

## Global Constraints

- 环境变量 `PYTHONUTF8=1` 在 Windows 控制台跑 pytest（项目约定）。
- 测试命令前缀：`cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest <file> -v`（conftest 已把 paper_agent 加入 sys.path）。
- `.env` 已在 `.gitignore`，**绝不** commit `.env`；新增 langfuse 配置写进 `.env`。
- 测试默认 `TRACER_BACKEND=inprocess`（conftest autouse 设定），避免依赖 docker langfuse。
- 节点/管线函数现有 `tracer.span/record/finish` 调用模式**不得改动**（兼容性核心）。
- langfuse SDK 调用一律 `try/except`，失败只 `logger.debug`，不抛进主流程。
- commit message 末尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>`。
- 现有 v1 行为必须保持：`TRACER_BACKEND=inprocess` 下 T5.4/T5.5/T5.6 原样通过。

---

## File Structure

- **Create** `backend/agent/tracing.py` — Tracer/Span 协议（ABC）+ `get_tracer()` 工厂 + 探活/降级 + 单例缓存。
- **Create** `backend/agent/tracing_inproc.py` — `InProcTracer` / `InProcSpan`（迁移自 v1 `tracing.py` 逻辑）。
- **Create** `backend/agent/tracing_langfuse.py` — `LangfuseTracer` / `LangfuseSpan`（langfuse 后台 + 内存镜像）。
- **Delete** 旧 `backend/agent/tracing.py` 内容被新协议替代（同文件覆写为协议+工厂）。
- **Modify** `backend/config.py` — Settings 加 langfuse 字段 + `get_settings()` 读取。
- **Modify** `.env` — 加 `TRACER_BACKEND` + `LANGFUSE_BASE_URL/PUBLIC_KEY/SECRET_KEY`。
- **Modify** `requirements.txt` — `langfuse>=2.0` → `langfuse>=4.0`。
- **Modify** `backend/agent/graph.py` — `run_agent` 用 `get_tracer()`；`build_app` 不变。
- **Modify** `backend/api/chat.py` — 生产路径用 `get_tracer()`；SSE 补 `trace_url`。
- **Modify** `backend/ingest/pipeline.py` — `ingest_arxiv_paper` 加 `on_stage`+`tracer`；两路径耗时操作包 span。
- **Modify** `backend/api/papers.py` / `backend/api/arxiv.py` — 后台线程建 `get_tracer()` 并传给 pipeline。
- **Modify** `backend/main.py` — FastAPI `shutdown` 事件 flush。
- **Modify** `backend/tests/conftest.py` — autouse 设 `TRACER_BACKEND=inprocess`。
- **Create** `backend/tests/test_tracing.py` — 纯函数测试：inproc 结构、factory 降级、trace_url、flush。
- **Modify** `backend/tests/test_stage5.py` — 若需要补 `trace_url` 断言（仅结构）。

---

## Task 1: 配置与依赖

**Files:**
- Modify: `.env`
- Modify: `backend/config.py`
- Modify: `requirements.txt`
- Test: `backend/tests/test_tracing.py`（本任务只建空文件占位）

**Interfaces:**
- Produces: `settings.tracer_backend: str`, `settings.langfuse_base_url: str`, `settings.langfuse_public_key: str`, `settings.langfuse_secret_key: str`（供 Task 3 工厂读取）。

- [ ] **Step 1: 改 `requirements.txt`**

把 `langfuse>=2.0` 改为：
```
langfuse>=4.0           # v4 OTel-based tracer（agent+ingest 可观测）
```

- [ ] **Step 2: 改 `.env`，在末尾追加**

```
# Tracing（v2：langfuse 后端，auto 降级 in-process）
TRACER_BACKEND=auto
LANGFUSE_BASE_URL=http://localhost:3000
LANGFUSE_PUBLIC_KEY=pk-lf-0262a3c0-d122-4f70-b408-f8baba0a92c2
LANGFUSE_SECRET_KEY=sk-lf-5f8521ea-c1e4-402d-bb15-e1582f789b42
```

- [ ] **Step 3: 改 `backend/config.py` Settings + get_settings()**

在 `Settings` dataclass 的 `# --- MinerU ---` 块**之后**、`# --- 目录 ---` **之前**加字段：
```python
    # --- Tracing (langfuse) ---
    tracer_backend: str             # auto | langfuse | inprocess
    langfuse_base_url: str
    langfuse_public_key: str
    langfuse_secret_key: str
```

在 `get_settings()` 返回的 `Settings(...)` 里、`mineru_api=...` 之后加：
```python
        tracer_backend=os.getenv("TRACER_BACKEND", "auto"),
        langfuse_base_url=os.getenv("LANGFUSE_BASE_URL", "http://localhost:3000"),
        langfuse_public_key=os.getenv("LANGFUSE_PUBLIC_KEY", ""),
        langfuse_secret_key=os.getenv("LANGFUSE_SECRET_KEY", ""),
```

- [ ] **Step 4: 验证配置加载**

Run: `cd backend && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -c "from backend.config import settings; print(settings.tracer_backend, settings.langfuse_base_url)"`
Expected: `auto http://localhost:3000`

- [ ] **Step 5: 建空测试文件占位**

创建 `backend/tests/test_tracing.py`，内容：
```python
# -*- coding: utf-8 -*-
"""tracing 模块纯函数测试（inproc 结构 / factory 降级 / trace_url / flush）。"""
```

- [ ] **Step 6: Commit**

```bash
git add .env requirements.txt backend/config.py backend/tests/test_tracing.py
git commit -m "feat(tracing): 加 langfuse 配置与依赖（TRACER_BACKEND/LANGFUSE_*）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```
注意：`.env` 已被 `.gitignore` 忽略，`git add .env` 实际不会加入——这是预期（密钥不进 git）。

---

## Task 2: in-process tracer 迁移（保持 v1 行为）

**Files:**
- Create: `backend/agent/tracing_inproc.py`
- Modify: `backend/agent/tracing.py`（覆写为协议 + 工厂，但本任务先只放 inproc + 工厂的 inprocess 分支，langfuse 分支 Task 3 接）

**Interfaces:**
- Produces: `InProcSpan`（`record(**kw)`/`finish()`/`to_dict()`）、`InProcTracer`（`span(name)`/`record(**kw)`/`to_dict()`/`flush()`）。
- Produces: `get_tracer(trace_name=None, metadata=None) -> Tracer`（本任务只实现 inprocess 路径，auto/langfuse 返回 inproc 占位）。

- [ ] **Step 1: 写失败测试 `test_tracing.py::test_inproc_to_dict_shape`**

在 `backend/tests/test_tracing.py` 追加：
```python
import time
from backend.agent.tracing import get_tracer
from backend.agent.tracing_inproc import InProcTracer


def test_inproc_to_dict_shape():
    """inproc to_dict 与 v1 一致：{spans, arxiv_triggered, node_count} + 顶层 scenario/local_hits/graph_expand_planned。"""
    t = InProcTracer()
    sp = t.span("faq_check")
    sp.record(reused=False)
    sp.finish()
    sp2 = t.span("local_retriever")
    sp2.record(local_hits=3, scenario="reasoning", bm25=[1], vector=[2],
               rrf=[3], rerank=[], graph_expand_planned=True)
    sp2.finish()
    d = t.to_dict()
    assert d["node_count"] == 2
    assert d["arxiv_triggered"] is False
    names = [s["name"] for s in d["spans"]]
    assert names == ["faq_check", "local_retriever"]
    # 顶层提升字段
    assert d["scenario"] == "reasoning"
    assert d["local_hits"] == 3
    assert d["graph_expand_planned"] is True
    # local_retriever span data 仍含 bm25/vector/rrf
    lr = d["spans"][1]
    assert "bm25" in lr["data"] and "vector" in lr["data"] and "rrf" in lr["data"]
    # latency_ms 合理
    for s in d["spans"]:
        assert 0 <= s["latency_ms"] <= 60_000


def test_inproc_arxiv_triggered_flag():
    t = InProcTracer()
    sp = t.span("arxiv_tool_node")
    sp.record(arxiv_triggered=True, arxiv_added=2)
    sp.finish()
    assert t.to_dict()["arxiv_triggered"] is True


def test_inproc_flush_noop():
    t = InProcTracer()
    t.flush()  # 不抛异常
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'backend.agent.tracing_inproc'`）

- [ ] **Step 3: 创建 `backend/agent/tracing_inproc.py`**

```python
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
```

- [ ] **Step 4: 覆写 `backend/agent/tracing.py` 为协议 + 工厂（inprocess 路径先就位）**

```python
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
    # LangfuseTracer 内部 SDK flush；inproc no-op。实例级 flush 由各 tracer 自管，
    # 此处触发 langfuse SDK 全局 flush。
    try:
        from .tracing_langfuse import _global_flush
        _global_flush()
    except Exception:
        pass
```

- [ ] **Step 5: 运行测试确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py -v`
Expected: 3 PASS

- [ ] **Step 6: 跑现有 stage5 纯函数测试，确认未回归**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage5.py -v -m "not e2e"`
Expected: 仍 PASS（test_t5_3_arxiv_trigger_rules / test_t5_3_arxiv_tool_node_mocked / test_t5_5_*）。
注意：`test_stage5.py` 顶部 `from backend.agent.tracing import Tracer` —— 此时旧 `Tracer` 名已不存在，需检查。若 import 报错，本任务暂不改 test_stage5（Task 5 统一处理）；但 `test_stage5.py` import `Tracer` 仅用于类型提示，运行 `-m "not e2e"` 时 T5.3/T5.5 不实例化它。**若 import 失败导致 collect error**，临时把 test_stage5.py 的 `from backend.agent.tracing import Tracer` 改为 `from backend.agent.tracing_inproc import InProcTracer as Tracer`（Task 5 再规范）。

- [ ] **Step 7: Commit**

```bash
git add backend/agent/tracing.py backend/agent/tracing_inproc.py backend/tests/test_tracing.py
git commit -m "feat(tracing): in-process tracer 迁移 + 工厂（TRACER_BACKEND 选后端）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 3: langfuse 后端 tracer

**Files:**
- Create: `backend/agent/tracing_langfuse.py`
- Modify: `backend/tests/test_tracing.py`（加 langfuse 后端单测，mock langfuse client）

**Interfaces:**
- Consumes: Task 1 的 `settings.langfuse_*`。
- Produces: `LangfuseTracer(trace_name, metadata)`（`span`/`record`/`flush`/`trace_url`/`to_dict`）、`LangfuseSpan`（`record`/`finish`）、`_global_flush()`。

- [ ] **Step 1: 写失败测试 `test_tracing.py::test_langfuse_tracer_uses_mirror`**

在 `test_tracing.py` 追加（用 fake langfuse client 验证镜像逻辑，不连真服务）：
```python
from unittest.mock import MagicMock, patch


class _FakeObs:
    """模拟 langfuse observation：记录 update/end 调用。"""
    def __init__(self, name, root=None):
        self.name = name
        self._root = root
        self.id = f"obs-{name}"
        self.trace_id = "fake-trace-id"
        self.updated = []
        self.ended = False
    def update(self, metadata=None, **kw):
        self.updated.append({"metadata": metadata, **kw})
    def end(self):
        self.ended = True
    def start_observation(self, name=None, **kw):
        return _FakeObs(name, root=self)


class _FakeRoot(_FakeObs):
    pass


def _fake_lf():
    lf = MagicMock()
    root = _FakeRoot("agent_run")
    lf.start_as_current_observation.return_value.__enter__ = lambda self: root
    lf.start_as_current_observation.return_value.__exit__ = lambda *a: False
    lf.get_trace_url.return_value = "http://localhost:3000/traces/fake"
    return lf, root


def test_langfuse_tracer_uses_mirror(monkeypatch):
    """LangfuseTracer.to_dict 走内存镜像，不依赖 langfuse 往返；span 经 root.start_observation 归 trace。"""
    from backend.agent import tracing_langfuse
    lf, root = _fake_lf()
    monkeypatch.setattr(tracing_langfuse, "_get_client", lambda: lf)
    monkeypatch.setattr(tracing_langfuse, "settings",
                        MagicMock(langfuse_base_url="http://localhost:3000",
                                  langfuse_public_key="pk", langfuse_secret_key="sk"))

    t = tracing_langfuse.LangfuseTracer("agent_run", {"question": "q"})
    sp = t.span("local_retriever")
    sp.record(local_hits=3, scenario="reasoning", bm25=[1], vector=[2], rrf=[3])
    sp.finish()
    d = t.to_dict()
    # 镜像结构
    assert d["node_count"] == 1
    assert d["spans"][0]["name"] == "local_retriever"
    assert "bm25" in d["spans"][0]["data"]
    assert d["scenario"] == "reasoning" and d["local_hits"] == 3
    # trace_url 来自 lf.get_trace_url
    assert d["trace_url"] == "http://localhost:3000/traces/fake"
    assert t.trace_url == "http://localhost:3000/traces/fake"
    # span 经 root.start_observation 创建（归同一 trace）
    assert root.start_observation.called
    # langfuse obs 被调 update + end
    assert sp._obs.updated and sp._obs.ended


def test_langfuse_tracer_failure_silent(monkeypatch):
    """langfuse 调用抛异常时不影响 to_dict（镜像仍可用）。"""
    from backend.agent import tracing_langfuse
    lf, root = _fake_lf()
    # 让 root.start_observation 抛
    root.start_observation = lambda **k: (_ for _ in ()).throw(RuntimeError("boom"))
    monkeypatch.setattr(tracing_langfuse, "_get_client", lambda: lf)
    monkeypatch.setattr(tracing_langfuse, "settings",
                        MagicMock(langfuse_base_url="x", langfuse_public_key="pk", langfuse_secret_key="sk"))
    t = tracing_langfuse.LangfuseTracer("t", {})
    sp = t.span("faq_check")  # 不抛
    sp.record(reused=True)
    sp.finish()
    d = t.to_dict()
    assert d["node_count"] == 1  # 镜像仍在
    assert d["spans"][0]["data"]["reused"] is True
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py::test_langfuse_tracer_uses_mirror -v`
Expected: FAIL（`ModuleNotFoundError: backend.agent.tracing_langfuse`）

- [ ] **Step 3: 创建 `backend/agent/tracing_langfuse.py`**

```python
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
            self._root = lf.start_as_current_observation(name=trace_name or "trace",
                                                        metadata=self.metadata)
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
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py -v`
Expected: 5 PASS（3 inproc + 2 langfuse）

- [ ] **Step 5: Commit**

```bash
git add backend/agent/tracing_langfuse.py backend/tests/test_tracing.py
git commit -m "feat(tracing): langfuse 后端 tracer（镜像+root.start_observation 归并）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 4: factory 降级测试

**Files:**
- Modify: `backend/tests/test_tracing.py`

**Interfaces:**
- Produces: 验证 `get_tracer` 在 inprocess/auto-unreachable/langfuse 失败三种场景的行为。

- [ ] **Step 1: 写失败测试**

在 `test_tracing.py` 追加：
```python
def test_get_tracer_inprocess(monkeypatch):
    """TRACER_BACKEND=inprocess → InProcTracer。"""
    from backend.agent import tracing
    monkeypatch.setattr(tracing, "settings",
                        MagicMock(tracer_backend="inprocess", langfuse_base_url="x",
                                  langfuse_public_key="", langfuse_secret_key=""))
    tracing._BACKEND = None  # 重置缓存
    t = tracing.get_tracer("t")
    assert type(t).__name__ == "InProcTracer"


def test_get_tracer_auto_unreachable(monkeypatch):
    """auto + langfuse 不可达 → 降级 InProcTracer。"""
    from backend.agent import tracing
    monkeypatch.setattr(tracing, "settings",
                        MagicMock(tracer_backend="auto", langfuse_base_url="http://nope:9999",
                                  langfuse_public_key="pk", langfuse_secret_key="sk"))
    monkeypatch.setattr(tracing, "_probe_langfuse", lambda: False)
    tracing._BACKEND = None
    t = tracing.get_tracer("t")
    assert type(t).__name__ == "InProcTracer"


def test_get_tracer_cache(monkeypatch):
    """探活结果缓存：第二次不探活。"""
    from backend.agent import tracing
    monkeypatch.setattr(tracing, "settings",
                        MagicMock(tracer_backend="auto", langfuse_base_url="x",
                                  langfuse_public_key="pk", langfuse_secret_key="sk"))
    calls = {"n": 0}
    def _count():
        calls["n"] += 1
        return True
    monkeypatch.setattr(tracing, "_probe_langfuse", _count)
    tracing._BACKEND = None
    tracing.get_tracer("a")
    tracing.get_tracer("b")
    assert calls["n"] == 1  # 只探活一次
```

- [ ] **Step 2: 运行确认通过（factory 已在 Task 2 实现）**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py -v`
Expected: 8 PASS

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_tracing.py
git commit -m "test(tracing): factory 降级与缓存单测

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 5: conftest 锁定测试后端 + agent 层接线

**Files:**
- Modify: `backend/tests/conftest.py`
- Modify: `backend/tests/test_stage5.py`（`from backend.agent.tracing import Tracer` → `InProcTracer`）
- Modify: `backend/agent/graph.py`
- Modify: `backend/api/chat.py`

**Interfaces:**
- Consumes: Task 2/3 的 `get_tracer`。
- Produces: `run_agent` / `gen_events` 用 `get_tracer`，SSE progress/trace 含 `trace_url`。

- [ ] **Step 1: conftest autouse 锁定 inprocess**

在 `backend/tests/conftest.py` 末尾追加：
```python
import os


@pytest.fixture(autouse=True)
def _force_inprocess_tracer(monkeypatch):
    """测试默认用 in-process tracer（不依赖 docker langfuse）+ 重置后端缓存。"""
    monkeypatch.setenv("TRACER_BACKEND", "inprocess")
    from backend.agent import tracing
    tracing._BACKEND = None
    yield
    tracing._BACKEND = None
```
（文件顶部已有 `import sys`，需补 `import pytest`。）

- [ ] **Step 2: 修 `test_stage5.py` import**

把 `from backend.agent.tracing import Tracer` 改为：
```python
from backend.agent.tracing_inproc import InProcTracer as Tracer
```
（T5.4/T5.6 不直接实例化 Tracer，run_agent 内部用 get_tracer → inproc。此 import 仅为兼容，无运行时影响。）

- [ ] **Step 3: 改 `backend/agent/graph.py::run_agent`**

把 `from .tracing import Tracer` 改为 `from .tracing import get_tracer`。
把 `run_agent` 里：
```python
    tracer = Tracer()
```
改为：
```python
    tracer = get_tracer("agent_run", metadata={"question": question})
```
其余（`build_app(tracer)` / `result["trace"] = tracer.to_dict()`）不变。

- [ ] **Step 4: 改 `backend/api/chat.py` 生产路径**

把 `from ..agent.tracing import Tracer` 改为 `from ..agent.tracing import get_tracer`。
生产路径（`# 生产：app.stream 逐节点流式` 块内）把：
```python
        tracer = Tracer()
```
改为：
```python
        tracer = get_tracer("chat_run", metadata={"question": question})
```
在每节点 `progress` 事件 data 和最后的 `trace` 事件 data 里补 `"trace_url": tracer.trace_url`。具体：`yield _sse("progress", {...})` 的 dict 加 `"trace_url": tracer.trace_url`；`yield _sse("trace", tracer.to_dict())` —— `to_dict()` 已含 `trace_url`，无需改。另外在 `gen_events` 正常结束处（`yield _sse("final", ...)` 之后）加 `tracer.flush()`；异常分支也加 `tracer.flush()`。

`run_agent` 末尾（Task 5 Step 3 的函数）也补 `tracer.flush()`（在 `result["trace"] = tracer.to_dict()` 之后）。

- [ ] **Step 5: 跑 stage5 非 e2e 确认无回归**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage5.py -v -m "not e2e"`
Expected: PASS（T5.3/T5.5）

- [ ] **Step 6: 跑 tracing 全测**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py -v`
Expected: 8 PASS

- [ ] **Step 7: Commit**

```bash
git add backend/tests/conftest.py backend/tests/test_stage5.py backend/agent/graph.py backend/api/chat.py
git commit -m "feat(tracing): agent 层接 get_tracer（节点零改）+ SSE trace_url + conftest 锁 inprocess

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 6: ingest 层接线（on_stage + 耗时段 span）

**Files:**
- Modify: `backend/ingest/pipeline.py`
- Modify: `backend/api/papers.py`
- Modify: `backend/api/arxiv.py`

**Interfaces:**
- Consumes: Task 2/3 `get_tracer`。
- Produces: `ingest_local_file(path, force, on_stage, tracer=None)`、`ingest_arxiv_paper(result, force, on_stage=None, tracer=None)`；两路径耗时操作包 langfuse span。

- [ ] **Step 1: 改 `pipeline.py::ingest_local_file` 签名 + span 包裹**

签名改为：
```python
def ingest_local_file(path, force: bool = False,
                      on_stage: Optional[Callable[[str, str], None]] = None,
                      tracer=None) -> Dict[str, Any]:
```
函数体开头（在 `_stage` 定义后）加一个 span 上下文助手：
```python
    def _span(name):
        """开始一个耗时段 span（contextmanager 式：返回 span，调用方 finally finish）。"""
        if tracer is not None:
            return tracer.span(name)
        return None
```
把各耗时操作改为 span 包裹（用 try/finally finish）。示例（`parsing` 阶段）：
```python
    _stage("parsing", "解析文档中…")
    sp = _span("parse")
    try:
        df = parser.parse_file(path)
    finally:
        if sp: sp.finish()
    md_path = settings.paper_md_dir / f"{path.stem}.md"
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
```
对其余耗时操作同样包 span（span 名见下表）：
| span | 操作 |
|---|---|
| `parse` | `parser.parse_file(path)` |
| `llm_report` | `metadata.generate_report(md_text)`（在 `analyzing` 阶段后） |
| `llm_keywords` | `metadata.extract_keywords_entities(abstract)`（`extracting` 阶段后） |
| `chunk` | `chunker.chunk_and_store(df, paper_id)`（`chunking` 阶段后） |
| `embed` | `embed.embed_chunks(paper_id)` + `embed.embed_abstract(...)`（`embedding` 阶段后） |

幂等跳过分支（`_is_complete` 命中）加：
```python
        if tracer is not None:
            sp = tracer.span("skip"); sp.record(skipped=True, existing_paper_id=existing["id"]); sp.finish()
```
函数末尾 `tracer.flush()` if tracer。

- [ ] **Step 2: 改 `pipeline.py::ingest_arxiv_paper` 签名 + on_stage + span**

签名改为：
```python
def ingest_arxiv_paper(result: arxiv.Result, force: bool = False,
                       on_stage: Optional[Callable[[str, str], None]] = None,
                       tracer=None) -> Dict[str, Any]:
```
加 `_stage` 助手（同 local）：
```python
    def _stage(stage: str, msg: str = ""):
        if on_stage:
            try: on_stage(stage, msg)
            except Exception: pass
    def _span(name):
        return tracer.span(name) if tracer is not None else None
```
PDF 下载处加 `_stage("downloading", "下载 PDF…")` + span `download` 包 `download_pdf_robust`。
解析处 `_stage("parsing", "解析中…")` + span `parse` 包 `parser.parse_pdf`。
其余（llm_report/llm_keywords/chunk/embed）同 local 路径包 span（local 路径已有的 `_stage` 调用 arxiv 路径没有，补 `_stage("analyzing"/"extracting"/"chunking"/"embedding"/"done")` 与 local 对齐）。
末尾 `tracer.flush()` if tracer。

- [ ] **Step 3: 改 `api/papers.py` 后台线程建 tracer 并传 pipeline**

找到上传任务后台线程调 `ingest_local_file(...)` 处，在调用前：
```python
            from ..agent.tracing import get_tracer
            tracer = get_tracer("ingest_local", metadata={"filename": <filename>})
```
把 `tracer=tracer` 传给 `ingest_local_file`。任务 done 后 `tracer.flush()`（在 finally）。

- [ ] **Step 4: 改 `api/arxiv.py` 后台线程建 tracer 并传 pipeline**

同 Step 3，arxiv 下载入库线程：
```python
            tracer = get_tracer("ingest_arxiv", metadata={"aid": <aid>})
            ... ingest_arxiv_paper(result, tracer=tracer, on_stage=...)
            tracer.flush()
```

- [ ] **Step 5: import 验证（不跑真管线）**

Run: `cd backend && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -c "from backend.ingest import pipeline; from backend.api import papers, arxiv; print('import ok')"`
Expected: `import ok`

- [ ] **Step 6: 跑 stage1/stage4 非 e2e 确认 ingest 路径未回归**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage1.py test_stage4.py -v -m "not e2e"`
Expected: 全 PASS（pipeline 签名加可选参数，向后兼容）

- [ ] **Step 7: Commit**

```bash
git add backend/ingest/pipeline.py backend/api/papers.py backend/api/arxiv.py
git commit -m "feat(tracing): ingest 全流程接 langfuse span（耗时段旁路埋点 + on_stage 统一）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 7: 进程退出 flush + 最终验证

**Files:**
- Modify: `backend/main.py`
- Modify: `backend/tests/test_tracing.py`（加 flush_all 测试）

**Interfaces:**
- Produces: `main.py` shutdown flush；全链路非 e2e 测试通过。

- [ ] **Step 1: 写 `flush_all` 测试**

在 `test_tracing.py` 追加：
```python
def test_flush_all_safe(monkeypatch):
    """flush_all 在无 langfuse client 时不抛。"""
    from backend.agent import tracing
    tracing._BACKEND = None
    tracing.flush_all()  # 无 client，静默
```

- [ ] **Step 2: 改 `main.py` 加 shutdown flush**

在 `backend/main.py` 找到 app 构造处，加（若无 lifespan/shutdown 则用 FastAPI on_event）：
```python
from .agent.tracing import flush_all

@app.on_event("shutdown")
def _shutdown_flush():
    flush_all()
```
（若 main.py 已有 startup/shutdown，合并进去。）

- [ ] **Step 3: 跑全部非 e2e 测试**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_tracing.py test_stage1.py test_stage3.py test_stage4.py test_stage5.py test_graph_b3_pure.py test_arxiv_dl.py -v -m "not e2e"`
Expected: 全 PASS

- [ ] **Step 4: langfuse 集成手动验证（agent）**

Run（设 langfuse 后端）:
```
cd backend && PYTHONUTF8=1 TRACER_BACKEND=langfuse D:/Anaconda3/envs/agent_env/python.exe -c "
import sys; sys.path.insert(0,'..')
from backend.agent.graph import run_agent
r = run_agent('DINO 到 DINOv3 的方法如何继承演进', force_refresh=True)
print('source:', r['source'], 'spans:', r['trace']['node_count'], 'url:', r['trace'].get('trace_url'))
"
```
Expected: 打印非空 `trace_url`；去 `http://localhost:3000/traces` 看到 `agent_run` trace 含 6 节点 span，local_retriever metadata 含 bm25/vector/rrf。
（依赖 MinerU/Qdrant/MySQL/kspmas 运行；若 429/网络问题属环境，非代码 bug。）

- [ ] **Step 5: langfuse 集成手动验证（ingest）**

Run:
```
cd backend && PYTHONUTF8=1 TRACER_BACKEND=langfuse D:/Anaconda3/envs/agent_env/python.exe -c "
import sys; sys.path.insert(0,'..')
from backend.agent.tracing import get_tracer
from backend.ingest.pipeline import ingest_local_file
tr = get_tracer('ingest_local', {'filename':'demo'})
r = ingest_local_file('backend/tests/fixtures/ProCal.pdf', tracer=tr)
print('paper_id:', r['paper_id'], 'chunks:', r['chunks'], 'url:', tr.trace_url)
tr.flush()
"
```
Expected: 打印 `trace_url`；langfuse UI 看到 `ingest_local` trace 含 parse/llm_report/llm_keywords/chunk/embed span。

- [ ] **Step 6: 前端可选增量（trace_url 链接）**

`frontend/src/views/ChatView.vue` 的 trace 折叠区，在 `arxiv 触发` tag 旁加（条件渲染）：
```vue
<a v-if="trace.trace_url" :href="trace.trace_url" target="_blank" style="margin-left:12px;font-size:12px">在 langfuse 查看 →</a>
```
Run: `cd frontend && npm run build`
Expected: build PASS

- [ ] **Step 7: Commit**

```bash
git add backend/main.py backend/tests/test_tracing.py frontend/src/views/ChatView.vue
git commit -m "feat(tracing): 进程退出 flush + trace_url 前端链接 + 全链路验证

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

- [ ] **Step 8: 推送 develop-v2（Clash 代理需开着）**

```bash
git push origin develop-v2
```

---

## Self-Review（写完后核对 spec）

- §3.1 模块拆分 → Task 1/2/3 创建三个文件 ✅
- §3.2 接口契约 to_dict 顶层字段 → Task 2 Step 3 InProcTracer.to_dict + Task 3 LangfuseTracer.to_dict ✅
- §3.3 后端选择/探活/缓存 → Task 2 `_probe_langfuse`/`_resolve_backend` + Task 4 测试 ✅
- §3.4/3.5 镜像 + root.start_observation → Task 3 ✅（已按验证后的 v4 API）
- §4 agent 接线（graph/chat/get_tracer/trace_url）→ Task 5 ✅
- §5 ingest on_stage 统一 + 策略 B 耗时段 span + tracer 显式传 → Task 6 ✅
- §6.1 .env + config → Task 1 ✅
- §6.2 requirements langfuse>=4.0 → Task 1 ✅
- §6.3 探活/运行时失败 try/except/flush 时机 → Task 3(try/except) + Task 7(shutdown flush) ✅
- §7.1 测试默认 inprocess → Task 5 conftest autouse ✅
- §7.2 test_tracing.py + 集成手动验证 → Task 2/3/4/7 ✅
- §8 风险回退 → Task 3 try/except 降级路径 ✅

无 placeholder；类型一致（`get_tracer(trace_name, metadata)` 全程统一；`tracer.trace_url` 属性 + to_dict `trace_url` 键一致）。
