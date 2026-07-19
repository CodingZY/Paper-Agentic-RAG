# 语雀论文阅读记录导入 设计

- 日期：2026-07-19
- 分支：`develop-yuque-import`（基于 v2.1 `b1f354b`）
- 目标：从本地语雀 Lakebook 导出（`.lakebook`）批量导入论文阅读记录到 paper_agent，作为"论文"入库、进图谱、可检索。

## 1. 背景

用户在语雀写过一批论文阅读笔记（含研究动机/方法/实验板块）。语雀开放平台需会员，OAuth 路不可行。改为：用户把语雀知识库导出为 `.lakebook`（语雀 Lakebook 格式，tar 包）放到 `paper_agent/yueque/`，paper_agent 扫描并选择性导入。

### 1.1 .lakebook 实际结构（已验，`论文.lakebook` 12.9MB）

- tar 包，根目录 `<book_id>/`，含 `$meta.json` + 104 个 `<slug>.json`
- `$meta.json` → `meta`（JSON string）→ parse 后含 `book.tocYml`（目录树 YAML）+ `docs[]`：每文档有 `title`（论文原题）+ `slug`（= 文档 json 文件名）
- 文档 `<slug>.json` → `doc` dict → `body` 字段是**语雀 Lake HTML**（`<div class="lake-content">`），不是 markdown
- **板块标题不是 `<h>` 标签**，而是 `<p class="ne-p"><strong><span>思想方法</span></strong></p>`（整段只有加粗文本的段落）

### 1.2 试转验证（方案 A，已验）

写临时脚本转 RegionCLIP（slug=flgrbgwq5qsdnrv5）：纯加粗独占段落识别为 `#` 标题，准确识别"面临的挑战/思想方法/为什么要用对比学习"3 个真实板块；图片/链接/列表/加粗要点正确转 md。结论：方案 A + 纯结构识别可行。

## 2. 关键决策

1. **导入链路**：新管线 `ingest_yuque`，取 arxiv 元数据（不下载 PDF/不 MinerU）+ 语雀 md 当正文 + LLM 读语雀 md 生成七字段报告（arxiv abstract 补缺）。
2. **arxiv 元数据来源**：文档标题=论文题 → `arxiv_dl.search_top1(title)` 拿 abstract/authors/date/pdf_url。搜不到标记跳过。
3. **正文来源**：语雀 Lake HTML → md（`yuque_parser.py`）→ 复用 `parser.parse_md_txt` 切 section → `paper_chunks`（payload `source=yuque`）。
4. **七字段报告**：LLM 主体读语雀 md，笔记没写的字段用 arxiv abstract 补。
5. **进图谱**：`extract_keywords_entities(arxiv_abstract)` → graph_node → `build_graph` 连边（abstract 是 arxiv 真版，抽得准、能和现有论文连边）。
6. **标题识别规则**：纯结构 —— "整段只有加粗文本"的 `<p class="ne-p">` 段落识别为 `#` 标题。不靠硬编码关键词，尊重笔记实际写法。
7. **向量**：语雀 md chunk 入 `paper_chunks` collection（与现有统一，payload 标 source）；abstract 向量入 `paper_abstracts`。
8. **限流**：批量导入每篇 arxiv 搜元数据间隔 `ARXIV_SEARCH_INTERVAL` 秒（默认 3）+ `search_top1` 已有 503 退避。

## 3. 数据流（ingest_yuque）

```
语雀 Lake HTML（doc.body）
  │
  ├─① yuque_parser.html_to_md → 带板块 # 标题的 md
  │
  ├─② arxiv_dl.search_top1(title=文档标题) → 元数据(abstract/authors/date/pdf_url)
  │      搜不到 → 返回 {skipped, reason:"arxiv 未找到"}，不导入
  │
  ├─③ mysql.insert_paper(filename=slug, title, abstract, authors, date, pdf_url)
  │      （filename=slug，幂等去重）
  │
  ├─④ parser._md_txt_to_blocks(md_text) → _sections_from_blocks → DataFrame（按板块 # 切 section）
  │      chunker.chunk_and_store(df, paper_id) → paper_chunks（payload source=yuque）
  │      （直接处理 md 字符串，不落盘；复用 parser 现有内部函数，不写临时文件）
  │
  ├─⑤ embed.embed_chunks(paper_id) → paper_chunks collection 向量
  │      embed.build_chunk_metadata + embed.embed_abstract → paper_abstracts（abstract 来自 arxiv）
  │
  ├─⑥ metadata.generate_report(语雀 md + arxiv abstract 补缺) → store_report
  │      prompt 注入：主体语雀 md，笔记没写的字段用 arxiv abstract 补
  │
  ├─⑦ metadata.extract_keywords_entities(arxiv_abstract) → store_graph_node
  │      → build_graph(new_pid + 已有 graph_nodes) 连边
  │
  └─tracer：复用 v2.1 get_tracer，各阶段 span（parse/arxiv_search/embed/report/graph）
```

**与现有两条链关系**：
- `ingest_arxiv_paper`：arxiv 元数据 + 下载 PDF + MinerU + 报告读论文原文
- `ingest_local_file`：本地文件 + LLM 抽 abstract + 报告读本地 md
- **`ingest_yuque`（新）**：arxiv 元数据（不下载） + 报告读语雀 md + chunk 来自语雀 md
- 本质 = `ingest_arxiv_paper` 的元数据部分 + `ingest_local_file` 的"md 当正文"部分，**去掉 PDF/MinerU**。

## 4. 模块

### 4.1 `backend/ingest/yuque_parser.py`（新）

Lake HTML → 带 `#` 标题的 md。BeautifulSoup 解析 `<div class="lake-content">`。

- **标题识别**：遍历 `ne-p` 段落，"整段只有加粗文本"（所有文本节点都在 `<strong>` 内）→ `# 文本`。纯结构规则，不靠关键词。
- **内容块转 md**：
  - `ne-p` 普通段落 → 纯文本（保留链接 `[text](href)`、加粗 `**text**`）
  - `ne-p` 含 `<img>` → `![alt](src)`（src 是语雀 CDN 外链，不下载）
  - `ne-ul/ol` → md 列表
  - `blockquote` → `> ` 引用
  - `table` → md 表格
  - 未识别块 → 纯文本兜底
- 边界：空 body、无 lake-content（用 soup 根）、嵌套加粗

### 4.2 `backend/ingest/yuque_lakebook.py`（新）

`.lakebook` tar 读取（内存解压，不落盘）。

- `read_meta(path) -> docs[]`：解压 tar 读 `$meta.json`，parse `meta`（JSON string）取 `docs`，返回 `[{title, slug}]`（仅元数据，快，供前端勾选）。
- `read_doc_md(path, slug) -> md_text`：取 `<slug>.json` 的 `doc.body` → `yuque_parser.html_to_md`。
- `list_lakebooks(dir) -> [{file, docs}]`：扫 `yueque/` 下所有 `.lakebook`。

### 4.3 `backend/ingest/pipeline.py::ingest_yuque`（新管线）

```python
def ingest_yuque(title: str, md_text: str, slug: str,
                 on_stage=None, tracer=None) -> Dict[str, Any]:
    """语雀笔记 → 论文入库（arxiv 元数据 + 语雀 md 正文，不下载 PDF/不 MinerU）。"""
```
步骤见 §3。幂等：filename=slug，`_is_complete` 适配（ingest_yuque 不下 PDF，幂等门改为"有 report + node + chunks + abstract_point"）。

### 4.4 `backend/api/yuque.py`（新）

- `POST /api/yuque/scan`：扫 `yueque/` 下 `.lakebook`，返回 `[{file, doc_count, docs:[{title, slug}]}]`（只读 meta，不转 md）。
- `POST /api/yuque/import`：body `{docs:[{file, slug}]}` → `_tasks.create_task("yuque_import")` → 后台线程逐篇 `read_doc_md` + `ingest_yuque` + 间隔 `ARXIV_SEARCH_INTERVAL`，`on_stage` 推状态机，复用 `TaskProgress`。

### 4.5 前端 `frontend/src/views/YuqueView.vue`（新）

三步：扫描（列 lakebook + 文档）→ 勾选 → 导入（TaskProgress 显示阶段 + 跳过标记）。导航加"语雀导入"。API `frontend/src/api/yuque.ts`。

## 5. 配置

`.env` + `config.py::Settings`：
```
YUQUE_DIR=yueque              # lakebook 导出目录（相对 project_root）
ARXIV_SEARCH_INTERVAL=3       # 批量导入每篇 arxiv 搜元数据间隔（秒）
```

## 6. 测试

- `test_yuque_parser.py`（纯函数，合成 Lake HTML）：
  - 纯加粗独占段 → `#`；普通段落/图片/列表/表格/引用正确转；边界（空 body、无 lake-content、嵌套加粗）
- `test_yuque_lakebook.py`（合成 tar）：
  - read_meta 返回 docs（title+slug）；read_doc_md 转 md；list_lakebooks 扫目录
- `test_yuque_ingest.py`（mock arxiv search_top1 + LLM）：
  - 搜到 → 全流程入库（arxiv_papers + chunks + report + node + 向量）；搜不到 → skipped
  - 幂等：重跑跳过
- e2e（手动）：导入真实 1-2 篇，langfuse UI 看 ingest_yuque trace + 检索验证命中 + 图谱连边

## 7. 风险

- **Lake HTML 结构变化**：语雀 Lake 格式版本差异 → 解析器未识别块走纯文本兜底（不崩）。试转已验当前结构。
- **arxiv 搜不到率高**：若大量笔记对应非 arxiv 论文 → 跳过多。导入前 scan 列出 title，用户可预判。
- **图片 CDN 外链**：转出 `![](https://cdn.nlark.com/...)` 是语雀外链。chunker 的 `extract_connect_to` 对外链图片：URL 直接存 connect_to，不下载（与 paper_md 本地图片不同）。embed 用 alt/文本。需确认 chunker 对外链处理不报错。
- **幂等门**：`_is_complete` 原检 abstract_point，ingest_yuque 不下 PDF 但有 abstract_point（arxiv abstract 向量化），可复用；slug=filename 去重。
- **图片占正文比例高**：你笔记含较多截图（方法图/实验图），md 转出大量 `![]()`。chunk 向量化时图片无文本 → chunk 内容可能很短或空。需在 chunker 侧确认空 chunk 不入库（现有 `flush` 的 `if content:` 守卫应已处理）。

## 8. 不做（YAGNI）

- 不做语雀 OAuth（需会员）。
- 不下载论文 PDF / 不跑 MinerU（设计明确）。
- 不做语雀增量同步（一次性导入，重复跑靠 slug 幂等跳过）。
- 不做笔记覆盖报告的复杂映射逻辑（§2 决策4：LLM 主体读语雀 md + arxiv 补缺，由 prompt 实现，不写结构化映射代码）。
