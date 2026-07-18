# v2-1 设计：把 tracer 改成 langfuse（agent + ingest 全流程）

- 日期：2026-07-18
- 分支：`develop-v2`（基于 v1.0 基线 `185d5a1`）
- 目标：将 paper_agent 的可观测 tracer 从轻量 in-process 实现换成 langfuse 后台上报，覆盖 agent（/chat 问答 LangGraph 5/6 节点）与 ingest（本地上传 / arxiv 下载入库全管线）两条路径，同时**保持前端实时 SSE trace 与现有测试不变**。

## 1. 背景与现状

### 1.1 当前 tracer（v1）

`backend/agent/tracing.py` 是轻量 in-process tracer，文件顶部注释已声明设计意图：

> 接口与 langfuse 一致（span(name)/record/finish），后续可替换为 langfuse client 不改调用方。

接口契约：

```python
Tracer()
tracer.span(name) -> Span        # 开始一个 span
tracer.record(**kw)               # 记录到当前 span
tracer.to_dict() -> {spans, arxiv_triggered, node_count}   # 同步喂 SSE
Span.record(**kw)                # 记录检索分数/标记
Span.finish()                    # 结束 span
Span.to_dict() -> {name, latency_ms, data}
```

### 1.2 调用方

- **agent 层**：`agent/graph.py::run_agent` 建 `Tracer()`，`build_app(tracer)` 用 `partial(fn, tracer=tracer)` 绑定到 6 个节点；`agent/nodes.py` 每节点 `span = tracer.span(name) if tracer else None` → `span.record(...)` → `span.finish()`。
- **SSE**：`api/chat.py` 生产路径用 `app.stream` 逐节点 yield，每节点 `progress` 事件带 `tracer.to_dict()`（trace-so-far），最后独立 `trace` 事件。**前端 ChatView 实时依赖 `to_dict()` 同步结构**。
- **ingest 层**：`ingest/pipeline.py::ingest_local_file` 有 `on_stage(stage, msg)` 回调（parsing/analyzing/extracting/chunking/embedding/done）；`ingest_arxiv_paper` 当前**无** on_stage。阶段进度经 `api/_tasks.py` 内存注册表 + 前端轮询（`TaskProgress` el-steps），**不是 tracer**。

### 1.3 测试断言（须保持）

`backend/tests/test_stage5.py`：
- T5.4（e2e）：`trace["spans"]` 含 `query_analyzer/local_retriever/generator`；`node_count>=5`；`arxiv_triggered` 在 trace；`local_retriever.data` 含 `bm25/vector/rrf`；每 span `latency_ms ∈ [0, 60000]`。
- T5.5：`fake_runner` 返回 `trace={"spans":[],"node_count":5}`；测 SSE 事件**结构顺序** progress→trace→chunk→final + final 含引用。**不依赖真实 span 内容**。

### 1.4 已确认的外部条件

- langfuse 本地 docker，`http://localhost:3000` 可达，密钥有效（`auth_check()=True` 已验证）。
- `langfuse` PyPI 包已声明于 `requirements.txt`（`>=2.0`），**实际安装版本 4.14.0**（v4，OTel-based，API 与 v2 不同）。
- `.env` 已在 `.gitignore`，密钥不会进 git。

## 2. 关键决策（brainstorming 已锁定）

1. **wrapper 适配**：写 `LangfuseTracer` 实现 `span/record/finish/to_dict` 接口，内部 langfuse 上报 + 内存镜像供 `to_dict` 喂 SSE。节点/前端/测试零改或最小改。
2. **范围 = agent + ingest 全流程**：两条热路径都接 langfuse。
3. **降级 = auto + 可强制**：`TRACER_BACKEND=auto|langfuse|inprocess`，启动 probe `/health`，不可达降级 in-process。
4. **v4 span 归 trace 用显式 `trace_context`**：不靠 OTel context 嵌套，保证节点/管线函数零改 + 跨线程安全。

## 3. 架构

### 3.1 模块拆分

```
backend/agent/tracing.py            # Tracer/Span 协议 + get_tracer() 工厂 + 探活/降级
backend/agent/tracing_inproc.py    # in-process 实现（现 Tracer 逻辑迁移更名）
backend/agent/tracing_langfuse.py  # LangfuseTracer：langfuse 后台 + 内存镜像
```

### 3.2 接口契约（保持兼容）

```python
tracer.span(name) -> Span
span.record(**kw)
span.finish()
tracer.to_dict() -> {spans, arxiv_triggered, node_count, scenario?, local_hits?, graph_expand_planned?}
tracer.flush()      # 显式上报（inproc 为 no-op）
```

`to_dict()` 顶层补 `scenario/local_hits/graph_expand_planned`（从 local_retriever span data 提升到顶层），顺带修 v1 遗留：前端 ChatView 期望这几个字段在顶层，但 v1 `to_dict` 只输出 `{spans, arxiv_triggered, node_count}`，导致前端这些标签一直显示"—"。T5.6 从 `span.data` 取 `graph_expand_planned` 的断言不受影响（仍从 span 取）。

### 3.3 后端选择（`get_tracer(trace_name)` 工厂，读 `.env`）

- `TRACER_BACKEND=auto`（默认）：懒加载单例，首次调用 `GET {LANGFUSE_BASE_URL}/api/public/health`，2s 超时。200 + key 已配 → langfuse；否则 → inproc（`logger.warning`）。
- `=langfuse`：强制 langfuse（不探活，运行时失败仍降级到静默）。
- `=inprocess`：强制 inproc（CI/测试/无 docker）。

探活结果**缓存**（单例），不在每次 `/chat`/ingest 探活。

### 3.4 Span 协议扩展（langfuse 后端）

`Span` 同时是 langfuse observation 句柄 + 一份内存镜像。
- `span(name)`：`self._root.start_observation(name=name, as_type='span')`；镜像 append。
- `record(**kw)`：langfuse `obs.update(metadata=kw)` + 镜像 update。
- `finish()`：`obs.end()` + 镜像 freeze（记录 latency_ms）。
- `to_dict()`：**永远从内存镜像取**，不依赖 langfuse 往返 → 前端 SSE 实时性不受影响。镜像中 span 的 `latency_ms`：未 finish 时取 `time.time()-start`（同 v1），finish 后取 `end-start`。顶层 `scenario/local_hits/graph_expand_planned`：遍历 spans，从名为 `local_retriever` 的 span 的 `data` 提取（若不存在则省略该键，不报错）。

### 3.5 trace root 与子 span 归并

`LangfuseTracer.__init__(trace_name, metadata)`：
- `self._root = lf.start_as_current_observation(name=trace_name, metadata=metadata)`（在 with-block 内创建并取得句柄，句柄在 with 退出后仍可用于建子 observation；root 自身在结束时 `end()`）。
- 子 span（6 节点 / ingest 各耗时段）：`self._root.start_observation(name=...)` —— v4 SDK 在 root 句柄上建子 observation 自动归同一 trace，**无需显式 `trace_context`**（已用连通性脚本验证：`root.start_observation(name)` 创建的兄弟 observation 与 root 共享 `trace_id`）。
- `self._trace_id` = `root.trace_id`；`self._trace_url` 在 root context 内经 `lf.get_trace_url()` 记下，供 SSE `trace_url` 字段。
- 该模式不依赖 OTel thread-local context 传播（子 span 句柄显式持有 root 句柄），跨线程安全。

## 4. agent 层接线（最小改动）

1. `agent/graph.py::run_agent`：`tracer = Tracer()` → `tracer = get_tracer("agent_run", metadata={"question": question})`。`build_app(tracer)` 与 `result["trace"] = tracer.to_dict()` 不变。
2. `agent/nodes.py`：6 个节点的 `span = tracer.span(name) if tracer else None` / `span.record(...)` / `span.finish()` **完全不动**。
3. `api/chat.py`：生产路径 `tracer = Tracer()` → `get_tracer("chat_run", metadata={"question": question})`；`tracer.to_dict()` 调用不变（镜像同步）。SSE `trace` 事件与每节点 `progress` 事件**顺带补 `trace_url`**（langfuse 后端为 `http://localhost:3000/.../traces/<id>`，inproc 为 `null`），前端 ChatView 可选渲染"在 langfuse 查看"链接。
4. **降级无感**：inproc 后端时 `get_tracer` 返回的 tracer 行为与现 `Tracer()` 一致 → T5.4/T5.5 在 `TRACER_BACKEND=inprocess` 下原样通过。e2e 用例（T5.4/T5.6）若想验证 langfuse 上报，设 `TRACER_BACKEND=langfuse` 后跑，去 UI 核对 trace。

## 5. ingest 层接线（on_stage + langfuse span 双轨）

### 5.1 统一 on_stage 契约

`ingest_arxiv_paper` 补 `on_stage: Optional[Callable[[str,str],None]]=None` 参数，与 `ingest_local_file` 同构。统一阶段集合：

```
downloading(仅 arxiv) → parsing → analyzing → extracting → chunking → embedding → done
```

local 路径无 downloading；arxiv 路径在 PDF 下载处补 `downloading` 阶段；两路径其余 5 阶段一致。

### 5.2 span 策略 B：耗时段即 span

span 包住**耗时操作本身**而非阶段回调瞬间。`_stage(stage, msg)` 仍驱动 `_tasks` 状态机（前端轮询，**不动**）；langfuse span 是旁路额外埋点，包住各耗时操作：

| span name | 包住的耗时操作 | 来源 |
|---|---|---|
| `download` | `arxiv_dl.download_pdf_robust` | arxiv 路径 |
| `parse` | `parser.parse_pdf` / `parser.parse_file` | 两路径 |
| `llm_report` | `metadata.generate_report` | 两路径 |
| `llm_keywords` | `metadata.extract_keywords_entities` | 两路径 |
| `chunk` | `chunker.chunk_and_store` | 两路径 |
| `embed` | `embed.embed_chunks` + `embed.embed_abstract` | 两路径 |

langfuse UI 可见 MinerU 6min / LLM 30s / embed 2min 等耗时瓶颈。`_tasks` 状态机与前端进度展示完全不受影响。

### 5.3 trace root 与句柄传递

- 每次 ingest = 一个 langfuse trace（name=`ingest_local` / `ingest_arxiv`，metadata: filename/paper_id/skipped）。
- 由 `api/papers.py` / `api/arxiv.py` 在后台线程启动时 `tracer = get_tracer(trace_name, metadata)` 创建，**显式传 `tracer` 给 pipeline 函数**（新增 `tracer=None` 参数），**不依赖 thread-local context**（daemon 线程跨线程安全）。
- pipeline 内 `_stage` 之外，各耗时操作用 `with tracer.span(name) as sp: sp.record(...)` 包裹（或 `span=tracer.span(name); try: ... finally: span.finish()`）。

### 5.4 幂等跳过

`_is_complete` 命中跳过时，trace 仍创建（name 不变），但只有一个 span `record(skipped=True, existing_paper_id=...)` 即 `finish`，不跑各耗时段。

## 6. 配置与依赖

### 6.1 `.env` 新增（按用户给定字段名）

```
TRACER_BACKEND=auto
LANGFUSE_BASE_URL=http://localhost:3000
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
```

`config.py::Settings` 加字段 + `get_settings()` 读取；`LANGFUSE_BASE_URL` 读取后映射给 langfuse SDK 的 `host=` 参数（SDK 用 `host`，env 用 `BASE_URL`，两者不冲突）。

### 6.2 依赖

`requirements.txt` 的 `langfuse>=2.0` 更新为 `langfuse>=4.0`（实际装 4.14.0，v4 OTel-based API）。已 `pip install langfuse` 到 `agent_env`。

### 6.3 探活与运行时失败

- 探活（auto）：`get_tracer` 首次调用 `GET {LANGFUSE_BASE_URL}/api/public/health`，2s 超时，结果缓存单例。
- 运行时上报失败：langfuse SDK 内部异步批量上报 + 本地缓冲，上报失败 SDK 静默；wrapper 额外 `try/except` 包 langfuse 调用，失败只 `logger.debug`，**绝不影响 agent/ingest 主流程**。
- `flush()` 时机：`gen_events` 结束、ingest done 后显式 `tracer.flush()`；`main.py` 加 FastAPI `shutdown` 事件 `get_tracer().flush()`（防 uvicorn 热重载丢 span，注：get_tracer 单例无 trace_name 时 flush 所有）；daemon 线程 ingest 结束后自己 flush。

## 7. 测试策略

### 7.1 保持不变

- `test_stage5.py` T5.1/T5.2/T5.3/T5.5：纯逻辑 / SSE 结构，`TRACER_BACKEND=inprocess` 默认下原样通过（factory 返回 inproc tracer，行为同 v1）。
- T5.4/T5.6（e2e）：断言从 `to_dict()` 镜像取，inproc 后端原样通过；若要验 langfuse 上报，设 `TRACER_BACKEND=langfuse` 跑后去 UI 核对。

### 7.2 新增

- `backend/tests/test_tracing.py`（纯函数，无外部依赖）：
  - inproc 后端 `to_dict()` 结构与 v1 完全一致（回归保护）。
  - factory：`TRACER_BACKEND=inprocess` → 返回 inproc；`auto` 下 langfuse 不可达 → 降级 inproc（mock 探活超时/连接拒绝）。
  - `trace_url`：inproc 为 None，langfuse 为非空 URL（mock lf）。
  - `flush()`：inproc no-op 不抛异常。
- langfuse 集成（手动，非 CI）：设 `TRACER_BACKEND=langfuse`，跑 `run_agent("DINO 到 DINOv3 的方法如何继承演进", force_refresh=True)`，去 `http://localhost:3000/traces` 核对 `agent_run` trace 含 6 节点 span + local_retriever metadata 含 bm25/vector/rrf。ingest 同理跑 `ingest_local_file` 核对 trace 含 download/parse/llm_report/llm_keywords/chunk/embed span。
- conftest 或 autouse：测试默认 `TRACER_BACKEND=inprocess`（避免测试依赖 docker langfuse）。

## 8. 风险与回退

- **v4 API 假设**：已用连通性脚本验证 `start_as_current_observation`（建 trace root）+ `root.start_observation(name=...)`（兄弟子 observation，自动归同一 trace）+ `get_trace_url()` / `root.trace_id` 可用。若 root 句柄跨线程/跨节点失效导致子 observation 归 trace 失败，回退方案：放弃兄弟归并，每个 span 自成独立 trace（可观测性下降但功能不损）。
- **密钥已暴露在对话**：建议用户在 langfuse UI 轮换 secret key。`.env` 不进 git。
- **性能**：langfuse SDK 异步上报，`start_observation` 本地建对象不阻塞；`to_dict()` 走内存镜像，无网络。主流程不增同步开销。
- **回退到 v1**：`TRACER_BACKEND=inprocess` 即恢复 v1 行为；代码上 wrapper 模块新增不影响 inproc 路径。

