在conda activate agent_env环境下完成测试和开发
# paper_agent 测试验证计划

> 配套文档：`README.md`（需求与设计）、`research_agent_db.sql`（建表）。
> 原则：每个模块先写「能否独立跑通」的验收用例（真实最小输入），再写断言单元测试。阶段自底向上，逐阶段可独立验证，避免「全做完才能测」。
> 阶段顺序：0 工程初始化 → 1 解析分块 → 2 向量化+元数据 → 3 知识图谱 → 4 混合检索 → 5 LangGraph agent → 6 API+前端 → 7 端到端验收。

约定：
- `K` = 检索 top-K，默认 `K=3`。
- `RRF k=60`，rerank 在 RRF 之后。
- 阈值：图谱连边（**B3 语义化**）`weight = α·paper_cos + (1-α)·entity_cos`，`α=0.5`、连边 `weight≥COS_THRESHOLD`（默认 `0.55`，case2 校准；**丢弃 `shared_count≥2` 计数门与「降级 keywords」路径**）；FAQ 复用 `score≥0.85`。
- embedding 维度 `4096`（`qwen3-embedding-8b`，须显式传 `dimensions=4096`），四 collection 均为 `Cosine`（新增 `entity_vectors`）。
- Qdrant 三个 payload 结构体：`paper_abstracts` = 论文级 **`ChunkMetadata`**（`paper_id/title/year/abstract/keywords/entities/deepseek_report`，`abstract_vector` 供图谱 `paper_cos` 复用，须可 `with_vectors=True` 取回）；`paper_chunks` = chunk 级 **`Chunk`**（`paper_id/chunk_index/path/type/content/tokens/connect_to/page_nums`）；`entity_vectors` = 实体级（payload `{name, type}`，**point_id 用确定性 UUID5** `uuid5(NAMESPACE_DNS, name.lower())`，按实体名幂等去重、跨论文复用）。
- **入库去重（幂等）**：上传/arxiv 下载入口先查 `arxiv_papers`（filename；arxiv 额外 title）；已有 → 跳过 arxiv_papers 存储、LLM 论文分析、chunk 分块、向量化、图谱，返回已有 paper_id。
- **contextual embedding**：chunk 向量 = `embed(f"{path}\n{content}")`，但 `Chunk.content` 存原文（向量带章节语境，payload 存原文）。
- 流程顺序：解析 →（本地上传提取 abstract 入 arxiv_papers）→ **调 LLM 生成 paper_analysis_reports 七字段** → 抽 keywords/entities → 向量化入 Qdrant → 图谱（LLM 报告在向量化前完成）。
- **arxiv 检索下载模块**（`src/arxiv/search_download.py`，README「arxiv 检索下载模块」）：`query` 由 LLM 把「用户提问+本地缺口」转写成 arxiv 高级检索式（`cat:`+`ti:`/`abs:`+`AND/OR`），**非用户原话直传**；`search_and_download(query, max_results=10, cutoff_years=3, output_dir)`；arxiv.Client `page_size=10`/`delay_seconds=3`/`num_retries=3`，按 `SubmittedDate` 倒序；`cutoff_date=now-cutoff_years*365天`，遇早于截止日即 `break`；文件名 `YYYY-MM_<safe_title[:100]>.pdf`；`download_pdf_robust` 流式 1MB 分块、伪装 UA、`verify=False`、指数退避重试 3 次、失败删残缺 PDF；`metadata` 6 字段（title/abstract/authors/date/pdf_url/filename，全由 arxiv API 返回）；`save_paper_metadata` 入 `arxiv_papers`（filename 唯一约束，重复触发 `IntegrityError` 跳过）；接入 paper_agent 时 `output_dir` 覆盖为 `paper_pdf/`。
- 测试夹具目录：`paper_agent/backend/tests/fixtures/`（ProCal.pdf、notes.md、golden 期望）；P0 脚本 `backend/tests/smoke_check.py`。

---

## 阶段 0 最小化测试检查（先做这一版，再优化）

> 目的：用最小代价确认「环境 + 核心假设」就绪，把风险前置。**只跑这 5 项即可判断能否进入正式开发。** 若全过，再按下面优先级表逐项推进；若任一失败，先解决再继续。
> 范围：不写完整 pytest，用一次性脚本/手测即可，快。

| # | 检查项 | 操作 | 通过判据 | 失败处置 |
|---|---|---|---|---|
| M1 | 依赖连通 | 跑 `smoke_check.py` 逐个 ping 6 依赖 | 6 依赖全通 | 查缺哪个服务（MinerU/Qdrant 常未起） |
| M2 | **embedding 维度=4096** | 调 `qwen3-embedding-8b` 对一句话求向量 | `len(vec)==4096` | **改 collection 维度重建**（维度建后不可改，最关键） |
| M3 | 建表 + 外键 | `smoke_check.py` 用 `CREATE TABLE IF NOT EXISTS` 补建缺失表；插非法 paper_id | 6 表存在 + 外键报错 | 修 DDL（⚠ `research_agent_db.sql` 含 DROP，勿整文件导入，会清已有 51 篇） |
| M4 | Qdrant 建 collection | 建 `paper_abstracts/paper_chunks/faqs/entity_vectors`，查 size/distance | `size==4096 && distance==Cosine`（4 collection） | M2 不通则重建 |
| M5 | 解析最小跑通 | MinerU 异步 `/tasks` 解析 1 篇 PDF（`backend/tests/fixtures/ProCal.pdf`） | 返回 DataFrame 含 content/path/page_nums/type 非空；md 落 `paper_md/` | 查 MinerU 服务/版本 |

- 执行顺序：M1 → M2 → M3 → M4 → M5（M2 优先，决定 collection 维度）。
- 这 5 项通过后，正式按下方「测试优先级」推进；未通过不写任何业务代码。

---

## 阶段 0 — 工程初始化

### T0.1 建表与外键
- 操作：`smoke_check.py` 用 `CREATE TABLE IF NOT EXISTS` 补建缺失表（`paper_chunks/graph_nodes/graph_edges/faqs`），保留已有 `arxiv_papers`/`paper_analysis_reports` 不动；`SHOW TABLES`。
- 断言：
  - 存在 6 张表：`arxiv_papers / paper_analysis_reports / paper_chunks / graph_nodes / graph_edges / faqs`。
  - 向 `graph_nodes` 插入 `paper_id` 不存在的行 → 报外键约束错。
  - `graph_edges` 双外键生效：`src_paper_id`/`dst_paper_id` 任一不存在均报错。
- 判据：6 表存在 + 三处外键生效。⚠ `research_agent_db.sql` 含 `DROP TABLE IF EXISTS`，仅适用于全新空库；已有数据的库须用 `IF NOT EXISTS` 补建，勿整文件导入。

### T0.2 Qdrant collection 建集合
- 操作：脚本建 4 个 collection `paper_abstracts / paper_chunks / faqs / entity_vectors`（维度=4096）。
- 断言：每个 collection `config.params.vectors.size==4096`、`distance=="Cosine"`；payload index：`paper_abstracts` 建 `year`(integer)；`paper_chunks` 建 `type`(keyword)、`paper_id`(integer)；`entity_vectors` 按 `name`(keyword) 建索引（按名 retrieve 复用）。
- 判据：四 collection 参数正确，可过滤字段已建索引（对应三个 payload 结构体 `ChunkMetadata`/`Chunk`/`entity_vectors` 的过滤字段）。`entity_vectors` 的 `entity_vector` 与前三者同维 `Cosine`，供阶段3 `entity_cos` 计算。

### T0.3 连通性自检（smoke_check.py）
- 操作：逐个 ping MySQL / Qdrant / MinerU / LLM / embedding / rerank。
- 断言：6 依赖全部返回成功；embedding 返回向量长度==4096。
- 判据：6 依赖全通。**此用例直接验证 README 维度假设，最关键。**

---

## 阶段 1 — 解析 + 分块管线

夹具：`backend/tests/fixtures/ProCal.pdf`、`backend/tests/fixtures/notes.md`。

### T1.1 PDF 走 MinerU
- 操作：调 MinerU 异步 `/tasks`（`return_md`+`return_content_list`+`return_images`）解析 `ProCal.pdf`。
- 断言：返回 DataFrame 含 `content/path/page_nums/type` 四列且非空；`type` 取值 ⊆ {text,image,table}；md 落 `paper_md/ProCal.md`；图片物化落 `paper_md/ProCal/images/`（≥1 张非空）。

### T1.2 MD 跳过 MinerU
- 操作：解析 `notes.md`。
- 断言：未调用 MinerU（mock 计数==0），直接进入分块；`path` 非空（标题面包屑）。

### T1.3 面包屑分块入库（Chunk 结构）
- 操作：对解析结果做面包屑+父子分块，入 `paper_chunks`（MySQL）。
- 断言：
  - 同一 `paper_id` 下 `chunk_index` 连续且从 0 开始。
  - `path` 非空（面包屑），形如 `# 一级 / ## 二级`。
  - `tokens` 为 JSON 数组（非字符串，jieba 分词）。
  - `connect_to` 为 JSON 数组，其 `images/<hash>.jpg` 引用指向已物化真实文件（见 T1.5）。
  - `page_nums` 非空；`type` ∈ {text,image,table}。
  - `qdrant_point_id` 暂为空（阶段 2 回填）。

### T1.4 入库去重（幂等跳过，管线级）
- 操作：先把论文 A 完整入库（arxiv_papers + paper_analysis_reports + paper_chunks）；再以**同一 filename** 重新走入库入口（模拟重复上传/重复下载）。
- 断言：
  - 入口查重命中 `ix_arxiv_papers_url`（filename 唯一）；arxiv 来源额外按 `title` 命中。
  - **跳过整条管线**：`arxiv_papers` 不新增行；**不调 LLM**（`paper_analysis_reports` 行数不变）；**不分块**（`paper_chunks` 行数不变、`chunk_index` 不重置）。
  - 不产生重复 chunk；返回已有 `paper_id`。
- 安全网（可选断言）：强制重分块（绕过去重门直接调 `chunk_and_store`）时，入库前清旧 chunk、`chunk_index` 重置从 0——验证安全网存在但正常入口不触发。
- 判据：已存在论文重复入库 → 全部跳过、不重复消耗 token/算力、不产生重复 chunk。

### T1.5 图片物化 + connect_to 链真图
- 操作：T1.1 解析时 `return_images=True`，base64 解码落盘 `paper_md/<stem>/images/<hash>.jpg`。
- 断言：图片目录存在且文件非空（>100B）；chunk 的 `connect_to` 每个引用去掉 `images/` 前缀后指向真实文件。

### T1.6 本地上传提取 abstract/title（abstract 来源）
- 操作：对本地上传 PDF/MD/TXT，从解析 md 提取 `title`（首一级标题）+ `abstract`（「Abstract/摘要」段，至下一标题截断）。
- 断言：入 `arxiv_papers`（filename 唯一去重）；`title` 非空；`abstract` 非空（提取失败置空并标记）；`pdf_url` 形如 `local://<filename>`。
- 对比：arxiv 下载来源的 abstract 来自 API `summary`（不测提取，测已在 `arxiv_papers`）；arxiv 来源五字段（title/abstract/authors/date/pdf_url）的组装与下载见 T5.7。
- 判据：解析+分块+图片物化+去重+abstract 来源四条管线各自正确。注：本地上传与 arxiv 下载入口在入库前先经 T1.4 幂等去重门。

---

## 阶段 2 — 元数据 + 向量化
> 流程顺序（README「元数据与结构化报告的流程顺序」）：解析后**先调 LLM 生成结构化报告，再向量化**。
> 实际执行序：T2.1（维度核对）→ T2.4（LLM 七字段入 paper_analysis_reports）→ T2.5（LLM 抽 keywords/entities 入 graph_nodes）→ T2.3（abstract 向量 + `ChunkMetadata` 入 paper_abstracts）→ T2.2（chunk contextual 向量 + `Chunk` 入 paper_chunks 并回填）。
> abstract 来源：arxiv 下载用 API `summary`（T1.6 不测提取）；本地上传从 md 提取（T1.6）。
> 两个 Qdrant payload：`paper_abstracts`=`ChunkMetadata`，`paper_chunks`=`Chunk`。

### T2.1 embedding 维度核对（最关键）
- 操作：对 1 个 chunk 调 embedding（请求带 `dimensions=4096`）。
- 断言：向量长度==4096。若不符，**阶段 0 的 collection 必须重建**（维度建后不可改）。

### T2.2 chunk 向量入 Qdrant（Chunk payload）并回填
- 操作：contextual embedding `embed(f"{path}\n{content}")`，向量入 `paper_chunks` collection，payload=`Chunk`{paper_id,chunk_index,path,type,content,tokens,connect_to,page_nums}，取 point uuid 回填 MySQL `paper_chunks.qdrant_point_id`。
- 断言：`qdrant_point_id` 非空；用该 id 在 Qdrant 取回同一 chunk，payload 含 `path/type/content/tokens/connect_to/page_nums`；**payload `content` 为原文**（非拼 path 版，向量化时才拼 path）。

### T2.3 论文级 abstract 向量入 paper_abstracts（ChunkMetadata payload）
- 操作：用 abstract 调 embedding 入 `paper_abstracts`，payload=`ChunkMetadata`{paper_id,title,year,abstract,keywords,entities,deepseek_report}。
- 断言：`paper_abstracts` 中该论文一条 point；payload `year` 为整数可过滤；`deepseek_report` 非空（来自 T2.4，须先完成）；`keywords`/`entities` 来自 T2.5；**`abstract_vector` 可 `with_vectors=True` 取回**（供阶段3 `paper_cos` 复用，point_id=论文 `paper_id`，零新增 embedding 成本）。

### T2.4 LLM 生成 paper_analysis_reports 七字段（向量化前完成）
- 操作：对 1 篇解析 md 跑 LLM 结构化分析（参考 `src/arxiv/deepseek_analyzer.py`）。
- 断言：返回 JSON 含 7 字段（`research_question/solved_problem/core_method/datasets_used/limitations/experimental_results/key_conclusions`）且非空；落 `paper_analysis_reports` 成功（`paper_id` 唯一，幂等）；其结果作为 `deepseek_report` 供 T2.3 的 `ChunkMetadata`。
- 判据：维度核对通过 + 双向 ID 关联 + 七字段齐全 + 两个 payload 结构正确。

### T2.5 LLM 抽 keywords/entities → graph_nodes + ChunkMetadata
- 操作：从 abstract 抽 `top_keywords`/`top_entities`（类型化实体）。
- 断言：落 `graph_nodes`（`top_keywords`/`top_entities`/`top_summary`=abstract，`paper_id` 唯一）；供 T2.3 `ChunkMetadata` 的 `keywords`/`entities` 与阶段 3 图谱。
- 判据：`graph_nodes` 一对一 + `ChunkMetadata` 的 keywords/entities 非空。

---

## 阶段 3 — 知识图谱构建（B3 语义化连边）

> 连边权重从「文本长度加权 Dice」改为**语义嵌入相似**（README「语义化连边 B3」）：`weight = α·paper_cos + (1-α)·entity_cos`，`α=0.5`、连边 `weight≥COS_THRESHOLD`（默认 `0.55`，case2 校准）。**丢弃 `shared_count≥2` 计数门与「降级 keywords」路径**——纯语义下无精确串交集。`paper_cos` 复用 `paper_abstracts.abstract_vector`（零新增 embedding）；`entity_cos` 用新 `entity_vectors` collection 缓存实体向量。`shared_entities` 字段从「精确共享串 list[str]」变为「top-3 语义实体对 `list[{a,b,cos}]`」。

夹具：3 篇主题相关（A/B/C 语义同源，措辞不同的同概念，如 DINO 家族）+ 1 篇无关 D（语义不相近）。

### T3.1 节点一对一
- 断言：每篇论文在 `graph_nodes` 恰好一条；`paper_id` 唯一索引生效。

### T3.2 语义连边阈值边界（核心 B3 行为）
- 操作：对 A/B/C/D 两两算 `paper_cos`（复用 `paper_abstracts.abstract_vector`，`with_vectors=True`）与 `entity_cos`（跨实体对 top-3 余弦均值），`weight = α·paper_cos + (1-α)·entity_cos`。
- 断言：A-B（语义同源、`weight≥COS_THRESHOLD`）有边；A-D（语义不相近、`weight<COS_THRESHOLD`）无边；**`shared_count` 不再作为门**（即便 A-B 精确串交集为 0，只要语义 `weight≥COS_THRESHOLD` 仍连边——这正是 B3 修正 DINO 家族「共享 1 项、Dice≈0.15 却不连边」的关键）；`weight` 字段值与 `α·paper_cos+(1-α)·entity_cos` 手算一致。

### T3.3 实体向量缓存幂等（`entity_vectors` collection）
- 操作：`build_edges` 建图前批量预热这批论文的所有实体名 → `get_or_upsert_entity`（retrieve 命中复用，否则 embed+upsert）；同一实体名跨 A/B 两篇论文；二次 `build_edges` 重建。
- 断言：`entity_vectors` 中同一 `name.lower()` 仅一个 point（**确定性 UUID5** `uuid5(NAMESPACE_DNS, name.lower())` 幂等去重），A/B 共享该 point；二次重建不重复 embed（embedding 调用次数不增，命中复用）；`entity_vectors.entity_vector` 维度==4096、`distance==Cosine`。

### T3.4 shared_entities 形状 + 缺实体/缺向量边界
- 操作：对 T3.2 的 A-B 连边读 `graph_edges.shared_entities`；另构造一篇缺 `top_entities` 的论文 E 与一篇缺 `abstract_vector`（未向量化）的论文 F。
- 断言：
  - `shared_entities` 为 top-3 语义实体对 `[{a, b, cos}, ...]`（非旧「精确共享串 list[str]」），供前端边 tooltip 渲染 `a ↔ b (cos)`。
  - E（缺 entities）：`entity_cos=0`，`weight = α·paper_cos`，**单凭论文级即可连边**（不再走 keywords 降级路径，无「降级 keywords」日志）。
  - F（缺 abstract 向量）：与 F 相关的对跳过、`weight=0` 不连边，记 warn（管线顺序保证「向量化→图谱」正常不触发）。
  - 实体对 <3 个时按实际数量 k 取均值。
- 判据：`shared_entities` 形状正确 + 缺实体走 `paper_cos` 单判 + 缺向量安全跳过。

### T3.5 级联删除（含 `entity_vectors` 全局性）
- 操作：删除论文 A。
- 断言：`arxiv_papers` A 消失；`graph_nodes` 中 A 的 node 消失；`graph_edges` 中含 A 的边消失；`paper_chunks`/`paper_analysis_reports` 中 A 相关行消失。
- **`entity_vectors` 不级联**：实体向量按实体名全局共享（UUID5 键），删 A 不删其曾引用的实体向量——他篇（如 B）可能复用同一实体名；`entity_vectors` 仅幂等复用，不做按论文级联清理。
- 判据：语义阈值边界、实体缓存幂等、`shared_entities` 形状、缺实体/缺向量边界、级联删除（含 `entity_vectors` 全局性）五处行为正确。

---

## 阶段 4 — 混合检索引擎（纯函数，最该写单测）

> ⚠️ **执行顺序（硬性前置门）：必须先把 case2 的 4 篇论文跑通完整入库管线，再做本阶段的开发与测试。** 没有真实落库数据，T4.1~T4.5 的检索输入（Qdrant point、BM25 tokens、真实 BGE 得分、真实 `graph_edges`）无从产生，纯函数单测就退回到 mock 抽象夹具，失去 case2 真实数据的意义。因此本阶段第一步是 **T4.0 数据入库（跑 case2）**，跑通并校验后才进入 T4.1。
> **用真实数据测试，对应 `TEST_CASE.md` 的 case2**：入库 = 让 case2 的 4 篇真实论文（`DINO` / `DINOv2` / `DINOv3` / `Generative Region-Language Pretraining for Open-Ended Object Detection`）走完整入库管线，即阶段 1→2→3 跑通：`paper_md/` 有解析 md，MySQL `arxiv_papers / paper_analysis_reports / graph_nodes / paper_chunks / graph_edges` 与 Qdrant `paper_abstracts / paper_chunks / entity_vectors` 均有真实数据，且 4 篇间已建真实 `graph_edges`（B3 语义连边：DINO 家族三篇语义同源 `self-supervised / knowledge distillation / ViT / self-distillation`，字面措辞各异、精确串交集稀薄，但 `weight≥COS_THRESHOLD` 应连边——这正是 B3 相对旧 Dice 的修正点）。入库完成后本阶段才不再是 mock 的 A/B/C/D 抽象夹具，而是对 case2 落库的真实数据跑检索。
> 4 篇论文年份分布（用于 T4.4 year 过滤）：DINO≈2021、DINOv2≈2023、DINOv3≈2025、Generative Region-Language≈2024。
> 仍以「纯函数 + 真实输入」方式写单测：RRF/rerank/路由函数本身无副作用，但其**输入 rank/score 来自对 case2 真实 Qdrant + 真实 BM25 + 真实 BGE rerank 的实跑结果**，输出再断言。

### T4.0 前置：先跑 case2 数据入库，再校验（开发/测试本阶段的前置门）

**T4.0.1 数据入库（跑 case2 4 篇经完整入库管线）**
- 操作：按 `TEST_CASE.md` case2 把 4 篇论文走完整入库管线 —— arxiv 下载落 `paper_pdf/` → 阶段1 解析（MinerU→md+图片物化）+ 分块入 `paper_chunks` → 阶段2 调 LLM 生成 `paper_analysis_reports` 七字段、抽 keywords/entities 入 `graph_nodes`、abstract 向量+`ChunkMetadata` 入 Qdrant `paper_abstracts`、chunk contextual 向量+`Chunk` 入 `paper_chunks` collection 并回填 → 阶段3 建 `graph_edges`（**B3 语义连边**：`weight = α·paper_cos+(1-α)·entity_cos`，`weight≥COS_THRESHOLD`，DINO 家族三篇语义同源应连边——修正旧 Dice 下「共享 1 项、weight≈0.15 不连边」的失真；实体向量预热入 `entity_vectors`）。
- arxiv 检索式（对齐 `search_download` 的 `cat:`+`ti:`/`abs:`+`AND/OR` 语法；`id:` 直查最稳，优先用）：

| 论文 | arxiv ID | LLM 风格检索式（cat+ti/abs） | 直查式（最稳复现） |
|---|---|---|---|
| DINO：Emerging Properties in Self-Supervised Vision Transformers | `2104.14294`（2021） | `cat:cs.CV AND ti:"Emerging Properties" AND abs:"self-supervised"` | `id:2104.14294` |
| DINOv2：Learning Robust Visual Features without Supervision | `2304.07193`（2023） | `cat:cs.CV AND ti:"Learning Robust Visual Features without Supervision"` | `id:2304.07193` |
| DINOv3：self-distillation with no labels | `2508.10104`（2025，实测确认 title="DINOv3"） | `cat:cs.CV AND ti:"DINOv3"` | `id:2508.10104` |
| Generative Region-Language Pretraining for Open-Ended Object Detection | `2403.10191`（2024，实测确认） | `cat:cs.CV AND ti:"Generative Region-Language" AND abs:"open-ended object detection"` | `id:2403.10191` |

  > 4 篇均属 `cs.CV`，年份跨 2021→2025，天然支撑 T4.4 year 过滤；DINO 家族三篇语义同源（`self-supervised / knowledge distillation / ViT / self-distillation`，字面措辞各异、精确串交集稀薄），经 B3 语义连边 `weight≥COS_THRESHOLD` 构成 T4.5 真实图边。DINOv3 与 Generative Region-Language 的 arxiv ID 若 API 返回不一致，以实测为准（标注「实测确认」字段可改）。
- 入库注意事项：4 篇均经 T1.4 幂等去重门（filename 唯一；arxiv 额外 title 兜底）；重复跑同一篇应跳过整条管线、不重复消耗 token、不产生重复 chunk。预期落库即 `TEST_CASE.md` case2 的预期输出：`paper_md/` 出现 md，MySQL `arxiv_papers / paper_analysis_reports / graph_nodes / paper_chunks / graph_edges` 插入数据。

**T4.0.2 数据就绪校验（入库后读库态，作为 T4.1~T4.5 固定夹具基线）**
- 操作：读 T4.0.1 入库后的真实库态，作为本阶段全部用例的固定夹具基线。
- 断言：`arxiv_papers` 至少 4 篇（DINO/DINOv2/DINOv3/Generative Region-Language）；`paper_chunks` 非空；`graph_nodes` 4 条；`graph_edges` 至少 1 条真实连边（B3 语义：DINO↔DINOv2/DINOv3 语义同源、`weight≥COS_THRESHOLD`，**这是 B3 的成功判据**——旧 Dice 下 DINO 家族仅共享 1 项 weight≈0.15 不连边，语义化后应连边）；Qdrant `paper_abstracts`/`paper_chunks`/`entity_vectors` 各有对应 point。记下真实 `paper_id` 与真实边的 `src/dst/weight` 供 T4.1/T4.5 用。
- 判据：**T4.0.1 入库完成 + T4.0.2 校验通过**，方可进入 T4.1 开发与测试；否则不得开始本阶段任何检索用例。

### T4.1 RRF 融合（真实 rank，数值对）
- 输入：对真实 query `self-distillation 在视觉表征学习中的作用`，对 case2 的 Qdrant `paper_chunks` 跑真实向量检索、对 `paper_chunks.tokens` 跑真实 BM25，各得 top-N 真实 rank（k=60）。
- 断言：把两路真实 rank 代入 RRF 公式 `score=1/(k+rank)` 求和重排，函数输出 == 用同一真实 rank 手算期望；DINO 系列三篇因语义相关应排在 Generative Region-Language 之前（顺序合理性）。两路排名存在差异时，融合后序与手算逐项一致。
- 判据：RRF 纯函数在真实 rank 上数值正确，融合顺序合理。

### T4.2 rerank 过滤（真实 BGE 分数，<0.3 丢弃）
- 输入：取 T4.1 RRF 融合后的 top-N 真实 chunk，跑真实 BGE rerank（非固定 mock 分数），记录每条真实得分。
- 断言：rerank 函数按真实得分过滤，得分 `<0.3` 的 chunk 被丢弃、`≥0.3` 保留并按分降序；过滤前后数量差 == 落在 `<0.3` 区间的真实条数。若该 query 下全部 chunk 真实得分均 `≥0.3`，则补一条人为低相关 chunk（如 case2 外的无关文本）验证 `<0.3` 确实被滤除。
- 判据：rerank 过滤阈值在真实得分上生效，无 mock 硬编码分数。

### T4.3 三场景路由（真实 query 命中真实 collection/字段）
| query（对 case2 真实数据） | 期望命中 collection / 字段 |
|---|---|
| "DINO 系列近几年的发展里程碑" | `paper_abstracts`（`ChunkMetadata`）+ year 过滤 |
| "DINOv2 的消融实验设计逻辑" | `paper_abstracts` 的 `deepseek_report`（`ChunkMetadata` 字段，case2 真实七字段报告） |
| "DINO 论文里自蒸馏公式的推导细节" | `paper_chunks`（`Chunk` content，case2 真实分块） |
- 断言：路由函数对三类真实 query 分别选对应 collection/字段，且**实际检索返回非空**（证明命中的真实数据存在，而非路由选对但查空）。
- 判据：三路由命中正确 + 对 case2 真实数据实际召回非空。

### T4.4 year 过滤（真实年份分布）
- 输入：query 含"2024"，对 case2 真实 `paper_abstracts` 加 `year` payload filter。
- 断言：只返回 DINOv3(2025)/Generative Region-Language(2024) 等 `year≥2024` 的论文；DINO(2021)/DINOv2(2023) 被滤除。再用"2021"过滤，断言仅 DINO 返回。
- 判据：year 过滤对 case2 真实跨年分布生效。

### T4.5 图扩展（推理类问题，case2 真实图边，最重要新增）
- 夹具：case2 真实数据 —— 以 DINO 为种子论文，其邻居 DINOv2/DINOv3 沿真实 `graph_edges`（B3 语义 `weight≥COS_THRESHOLD`）相连；Generative Region-Language 与 DINO 家族是否连边视真实语义 `graph_edges` 而定（有则纳入邻居，无则作语义不相近对照）。
- 操作 a（触发）：`query_type=reasoning`，真实 query `DINO 到 DINOv3 的方法如何继承演进、各自借鉴了哪些思想`，以 DINO 为种子，沿 case2 真实 `graph_edges` 做 1 跳扩展。
  - 断言：DINOv2/DINOv3（真实连边邻居）被召回，C 类无关论文（与 DINO 语义不相近、真实无边）不被召回；tracing 展示种子 DINO、邻居 DINOv2/DINOv3、各边真实 `weight`（语义 cosine）；仅 1 跳（DINOv3 的邻居不二次扩展）。
- 操作 b（不触发）：`query_type=lookup` 同 query，断言不启用图扩展，邻居 DINOv2/DINOv3 不出现在召回中。
- 断言：仅 `reasoning` 触发 1 跳扩展；扩展只走 case2 真实 `weight≥COS_THRESHOLD` 边；非推理类不扩展；仅 1 跳。
- 判据：图扩展在 case2 真实图边上对推理类问题生效，RRF/rerank 数值对 + 四路由命中正确 + year 过滤生效 + 图扩展仅推理类触发，全部基于 case2 真实数据。

---

## 阶段 5 — LangGraph agent

### T5.1 FAQ 复用（≥0.85）
- 操作：先问 Q1="近3年OVOD里程碑论文"得答案 A1 并落 FAQ；再问 Q2="近三年开放词汇目标检测有哪些里程碑"。
- 断言：Q1/Q2 的 RRF 融合分≥0.85 → 直接复用 A1，**不进入** agent 节点；tracing 标记 `source=faq`。

### T5.2 FAQ 不复用（<0.85）
- 操作：问一个不相关问题 Q3="今天天气如何"。
- 断言：与历史 FAQ 融合分<0.85 → 走 agent 流程，并将新 FAQ 回写。

### T5.3 arxiv 触发
- 操作：空库问新领域 Q4。
- 断言：`local_retriever` 命中<3 → `evaluator` 判定不足 → `need_arxiv=True` → `arxiv_tool_node` 执行（LLM 生成 query 调 `search_and_download`，模块机制见 T5.7）→ 新论文入库（下载后经 T1.4 去重门：与已存重名/title 者跳过）→ 复检命中≥3。
- 对比：库已满（≥3 篇）问相关问题 → `need_arxiv=False`，不触发下载。

### T5.4 tracing 完整
- 断言：trace 含 5 节点 span（faq_check/query_analyzer/local_retriever/evaluator/generator，命中<3 时插 arxiv_tool_node + 二次 local_retriever）；每路检索含 BM25 分/向量分/融合分；含 arxiv 是否触发标记；记录 tokens/耗时。
- 注：本环境无 langfuse 服务（`langfuse` 未装），`backend/agent/tracing.py` 为**轻量 in-process tracer**（span(name)/record/to_dict），产出与 langfuse 一致的可观测结构经 SSE `trace` 事件下发前端 tracing 抽屉；后续可替换为 langfuse client 不改调用方。

### T5.5 SSE 流式
- 断言：`/api/chat` 依次发 `progress → trace → chunk → final` 四类事件；`final` 含引用块。

### T5.6 图扩展端到端（推理类问题）
- 操作：库内有多篇 OVOD 论文且已建图边，问推理类问题 Q5="OVOD 中哪些方法借鉴了 CLIP 视觉-语言对齐思想"。
- 断言：`query_analyzer` 判 `query_type=reasoning`、`need_graph_expand=True`；经图扩展后召回论文数 ≥ 不扩展时的召回数；tracing 含种子论文、扩展邻居及边 weight；邻居论文为不含"CLIP"字面但概念相关者。
- 判据：FAQ 复用/不复用 + arxiv 触发/不触发 + trace 完整 + SSE 四事件 + 图扩展对推理问题生效。

### T5.7 arxiv 检索下载模块（search_and_download，模块级，可独立单测）
> 对应 README「arxiv 检索下载模块」。

**T5.7.1 LLM 生成 query（非原话直传）**
- 操作：`arxiv_tool_node` 输入「用户提问 + 本地召回缺口」调 LLM，断言输出为 arxiv 查询语法。
- 断言：生成 `query` 含 `cat:` 分类限定 + `ti:`/`abs:` 字段 + `AND/OR` 布尔组合（如 `cat:cs.CV AND (ti:"object detection" OR abs:"object detection")`）；**不等于**用户原始提问；与 `query_analyzer` 的 `year>=当前-3` 在 `cutoff_years=3` 上对齐。

**T5.7.2 search_and_download 参数 + 时间拦截**
- 操作：mock `client.results(search)` 返回按 `published` 倒序的 [新, 新, 旧(超 cutoff)]；调 `search_and_download(query, max_results=10, cutoff_years=3, output_dir=paper_pdf/)`。
- 断言：
  - `arxiv.Client` 以 `page_size=10`/`delay_seconds=3`/`num_retries=3` 构造；`arxiv.Search` 按 `SubmittedDate` 倒序。
  - `cutoff_date = now - 3*365天`；遇第 3 篇（早于截止日）即 `break`，仅前 2 篇进入下载流程，后续不再处理。

**T5.7.3 文件名规则 + PDF 落盘目录**
- 操作：对每篇 mock 论文（含特殊字符/超长标题）走下载流程。
- 断言：
  - 文件名 = `{aid}.pdf`（aid = arxiv id 去版本号，如 `2304.07193.pdf`）——后端约定，与 case2 入库 + T1.4 filename 去重一致（**非旧 `src/` 的 `YYYY-MM_<safe_title[:100]>.pdf`**，该约定已废弃，避免破坏已入库 case2 数据）。`to_metadata` 由 `aid` 派生 filename，`search_and_download` 据此落盘，`pipeline.ingest_arxiv_paper` 复用。
  - PDF 落 `paper_pdf/`（`settings.paper_pdf_dir`，非旧 `data/pdf/`）；`date` = `published` 的 `YYYY-MM`。

**T5.7.4 download_pdf_robust 鲁棒下载 + 残缺清理**
- 操作：mock `requests.get` 第 1 次抛 `ChunkedEncodingError`、第 2 次成功；另起一轮 3 次全失败。
- 断言：
  - 成功轮：流式 1MB 分块写入、UA 头为浏览器伪装、`verify=False`；指数退避（2→4→8s）；最终返回 `True`。
  - 全失败轮：返回 `False`；若盘上残留不完整 PDF → 自动 `os.remove` 删除（日志含「清理」），无残缺文件污染 `paper_pdf/`。

**T5.7.5 metadata 6 字段结构 + arxiv_papers 入库幂等**
- 操作：下载成功后组装 `metadata`，调 `save_paper_metadata` 入库；再以**同一 filename**（或 arxiv 额外同 title）重入。
- 断言：
  - `metadata` 含 6 字段且全部来自 arxiv API 字段：`title`=paper.title、`abstract`=summary 去换行、`authors`=作者名列表（入库序列化为 JSON 字符串）、`date`=YYYY-MM、`pdf_url`=https 化直链、`filename`=YYYY-MM_Title.pdf；无本地上传那种「从 md 提取」路径。
  - 首次入 `arxiv_papers` 成功；重复入触发 filename 唯一约束 → `IntegrityError` 回滚跳过（日志「已存在」），返回 `False`/已有 paper_id，不产生重复行（对齐 T1.4 入库去重门）。
- 判据：LLM 生成 query 为结构化检索式 + 时间拦截 break 生效 + 文件名规则正确 + 鲁棒下载重试与残缺清理 + metadata 6 字段齐全 + 入库幂等。

---

## 阶段 6 — API + 前端

### T6.1 API 契约（8 接口）
- 操作：curl/httpie 逐个打：`POST /api/papers/upload`、`GET /api/papers`、`DELETE /api/papers/{id}`、`POST /api/arxiv/search`、`POST /api/arxiv/download`、`POST /api/chat`、`GET /api/outputs`、`GET /api/outputs/{id}`。
- 断言：状态码符合预期 + 返回 schema 与契约一致。

### T6.2 上传四阶段进度
- 操作：上传 1 个 PDF。
- 断言：状态机推进 `queued→uploading→parsing→chunking→embedding→done`；每阶段后端有对应状态/日志。

### T6.3 前端级联删除
- 操作：前端删除一篇论文。
- 断言：其 chunks/reports/graph 节点与边全消失（复用 T3.4 后端逻辑）。

### T6.4 超时兜底
- 操作：mock 一个卡住的解析（不推进进度）。
- 断言：5 分钟无更新后前端提示「任务可能卡住，可重试」。

### T6.5 空态与错误
- 断言：tracing 数据为空时显示「本次为直答，未走检索」；接口错误统一 ElMessage。
- 判据：8 接口通 + 四阶段进度 + 级联删除 + 超时兜底 + 空态处理。

---

## 阶段 7 — 端到端验收（对应 README 4 类提问）

| 用例 | 输入 | 自动判据 | 人工判据 |
|---|---|---|---|
| 领域脉络 | "近3年OVOD顶会技术路线演化，分阶段总结里程碑" | 触发 year 过滤；输出落 `output/*.md` | 里程碑论文真实、分阶段合理 |
| 单篇拆解 | 上传1篇PDF + "生成论文分析报告" | 7 字段齐全落 `paper_analysis_reports` | 字段内容与论文相符 |
| 多篇对比 | "对比10篇轻量化LLM：压缩手段/精度/速度/部署" | 走 deepseek_report 汇总 | 对比表维度齐全 |
| 创新挖掘 | "OVOD现有缺陷+3种差异化创新方案" | 区分微/中/强创新 | 方案有差异化、可落地 |

- 执行方式：脚本驱动（4 条 query）+ 人工复核产出 md 与落库情况。
- 判据：4 用例自动判据全通过 + 人工判据达标。

---

## 测试优先级（先做最重要、最能暴露风险的）

> 分 P0/P1/P2 三档。P0 = 不通过则整个设计前提崩塌/无法进入开发，必须最先且全过；P1 = 核心功能正确性，开发对应模块时同步测；P2 = 完整性/体验，最后做。先做 P0 这一版，过则进入 P1。

### P0 — 地基与核心假设（阶段 0 最小化 + 维度）
| 用例 | 为什么最重要 |
|---|---|
| M1 连通性 | 任何模块都依赖 6 服务就绪 |
| M2/T2.1 embedding 维度=4096 | 维度错则 collection 全部重建，下游全废，**最高优先** |
| M3/T0.1 建表+外键 | 数据层基座 |
| M4/T0.2 Qdrant collection | 向量层基座，依赖 M2 |
| M5/T1.1 MinerU 解析跑通 | 入库管线入口，不通则无数据 |

### P1 — 核心功能正确性（开发模块时同步测）
| 用例 | 为什么 |
|---|---|
| T4.0 case2 数据入库+就绪校验（先入库再开发/测试） | 阶段4硬性前置门：先跑 case2 4 篇经完整入库管线落真实数据，无真实数据则 T4.1~T4.5 退回 mock、失去意义 |
| T4.1 RRF 数值（基于 case2 真实数据） | 检索核心，纯函数可单测，错了全检索失效 |
| T4.2 rerank 过滤(<0.3)（基于 case2 真实数据） | 过滤阈值错了召回噪声/漏召 |
| T4.3 三场景路由（基于 case2 真实数据） | 路由错则查错 collection/字段，且真实召回非空 |
| T4.4 year 过滤（基于 case2 真实数据） | 时间类问题依赖，4 篇跨 2021→2025 |
| T4.5 图扩展(推理类)（基于 case2 真实数据） | 新增核心，错了推理问题漏召回，走 DINO 家族真实语义图边 |
| T2.4 LLM 七字段 → paper_analysis_reports | 拆解/对比/创新场景的数据源（deepseek_report） |
| T2.5 keywords/entities → graph_nodes | 图谱节点 + ChunkMetadata，错了图谱无节点 |
| T1.6 本地上传 abstract/title 提取 | 本地管线入口，无 abstract 则 year/graph 全废 |
| T1.4 入库去重（幂等跳过） | 上传/arxiv 下载必经，错了会重复消耗 token/重复 chunk |
| T5.7.5 arxiv metadata 6 字段 + 入库幂等 | arxiv 下载入库路径，与 T1.4 同一去重门 |
| T5.7.1 LLM 生成 query + T5.7.2 时间拦截 | query 错则 arxiv 召回偏移；cutoff 错则拉入过期论文 |
| T3.2 语义连边阈值 + T3.3 实体向量缓存 + T3.5 级联删除 | B3 图谱语义正确性与缓存幂等（DINO 家族语义同源应连边） |
| T5.3 arxiv 触发/不触发 | 召回不足闭环，错了会乱下载或漏补 |

### P2 — 完整性与体验（最后做，可优化多轮）
| 用例 | 为什么 |
|---|---|
| T5.1/T5.2 FAQ 复用/不复用 | 性能优化，非正确性必需 |
| T5.4 tracing 完整 | 可观测性 |
| T5.5 SSE 流式 / T6.x 前端 | 体验，最后联调 |
| T5.6 图扩展端到端 | P1 的 T4.5 已验证逻辑，此处是集成确认 |
| T1.5 图片物化/connect_to / T3.4 shared_entities 形状+缺实体/缺向量边界 / T6.4 超时 / T6.5 空态 | 边界健壮性 |
| T5.7.3 文件名规则 / T5.7.4 鲁棒下载+残缺清理 | arxiv 模块边界健壮性，mock 即可测 |
| 阶段 7 端到端 4 用例 | 全链路，最后做，人工判据为主 |

## 阶段间依赖关系

```
0 ──┬─► 1 ──► 2 ──┬─► 3 ──┬─► 4 ──► 5 ──► 6 ──► 7
    │             │      │
    └─────────────┴──────┴─► (2 产出向量化与元数据，3/4 依赖)
```
> **阶段 4 的硬性前置**：4 不仅依赖 1→2→3 的代码就绪，还要求**先把 case2 的 4 篇论文经完整入库管线真实落库**（T4.0.1），校验通过（T4.0.2）后才开发/测试 T4.1~T4.5。即「代码可跑」≠「有数据可测」——必须实跑 case2 入库产真实 Qdrant/BM25/图边，否则检索用例退回 mock。

## 验收通过标准
- **先过 P0**：M1~M5 全通，方可进入开发（M2 embedding 维度最关键）。
- 单元测试：**阶段 4 须先完成 T4.0 数据入库（跑 case2）+ 校验**，再对 T4.1~T4.5（含 T4.5 图扩展）真实数据断言通过；其余阶段验收用例通过。
- 阶段 2 顺序：LLM 七字段（T2.4）+ keywords/entities（T2.5）→ abstract 向量入 `paper_abstracts`（`ChunkMetadata`，T2.3）→ chunk contextual 向量入 `paper_chunks`（`Chunk`，T2.2，回填）。两 payload 结构须校验。
- 阶段 3 连边（**B3 语义化**）：`weight = α·paper_cos+(1-α)·entity_cos`（`α=0.5`）、`weight≥COS_THRESHOLD`（默认 `0.55`，case2 校准）；DINO 家族三篇语义同源**应连边**为 B3 成功判据（修正旧 Dice「共享 1 项 weight≈0.15 不连边」的失真）；`shared_entities` 为 top-3 语义对 `[{a,b,cos}]`；`entity_vectors` 确定性 UUID5 缓存幂等；缺实体走 `paper_cos` 单判、缺 abstract 向量安全跳过；`entity_vectors` 不随论文级联删（按名全局共享）。
- 集成：阶段 5 agent 五条路径（FAQ 复用/不复用、arxiv 触发/不触发、图扩展推理）通过；arxiv 检索下载模块机制（T5.7：LLM query 生成 + 时间拦截 + 文件名规则 + 鲁棒下载 + metadata 入库幂等）通过；SSE 四事件 progress→trace→chunk→final（T5.5）；tracing 5 节点 span（T5.4，轻量 in-process tracer）。`test_stage5.py` 8/8 通过。
- 端到端：阶段 7 四用例自动判据全通过 + 人工判据达标。
- 任一阶段不通过，不进入下一阶段。
