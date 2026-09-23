在conda activate agent_env环境下完成测试和开发
# 效果展示
<img width="2864" height="1536" alt="5c36741d3714cf66b623481e776ee15f" src="https://github.com/user-attachments/assets/7b3c8c96-5aa4-4d07-a174-28f4eda302a7" />

<img width="2864" height="1536" alt="689c129456155c404a0970f0c49ce21a" src="https://github.com/user-attachments/assets/5452de8d-b653-47d8-a9d0-9dd9fa05b07e" />

<img width="2864" height="1536" alt="cb6a364cddfa550299eb7387c3e2b5d3" src="https://github.com/user-attachments/assets/637a3106-ae43-45d5-9128-2d15d24ffd8a" />

<img width="2864" height="1536" alt="8e1d615dae48d3d5a4a00fd33f16b8a7" src="https://github.com/user-attachments/assets/0af2efb5-cf15-4755-86e4-1e944f35ee34" />

<img width="2864" height="1536" alt="9f3351ba4beaf99e6f37aa8e33ea80a5" src="https://github.com/user-attachments/assets/144b09cd-9fa0-49d7-8f23-1b40c22a1d0f" />

<img width="2864" height="1536" alt="b12c066703e9e9683f4daa8a6f213586" src="https://github.com/user-attachments/assets/5160b299-5eeb-4da6-aeeb-462b8736dd59" />

<img width="2864" height="1536" alt="3149ebde1c8c93178e9f58ead8c15e9f" src="https://github.com/user-attachments/assets/3cb574d2-fa9c-48aa-885e-e006c16971e6" />

<img width="2864" height="1536" alt="e8c8692958d91302f30fb8eb20dcc328" src="https://github.com/user-attachments/assets/5eda8c92-55c0-4b2a-98ae-004f7a536c43" />

<img width="2864" height="1536" alt="9df472e9bc0374745dda58efcc4d12f1" src="https://github.com/user-attachments/assets/71b8086c-baf9-4dce-ab99-d062b22664de" />




# paper agent
在AAA_zy\paper_agent实现个人研究助手(单用户)
知识库检索、联网检索顶会arxiv。实现领域脉络、复现指导、创新点挖掘、实验设计，生成的综述/创新方案/实验设计保存为md文档存储在AAA_zy\paper_agent\output，可在前界面可视化管理。
可视化界面Vue3实现本地文件上传（可批量）。
调用arxiv 检索的论文下载到AAA_zy\paper_agent\paper_pdf，可在前界面可视化管理。

# paper agent回答什么问题
## 选项与领域调研类
- 梳理领域发展脉络，找到空白点和研究缺口
例子：近3年【开放词汇目标检测】顶会主流技术路线演化，分阶段总结里程碑论文
该领域从 2023 到 2026，解决了哪些核心痛点，还遗留哪些未解决开放问题
结合本地我存的 15 篇相关文献，结合最新 arxiv 检索，找出 3 个可落地创新缺口
- 赛道可行性和热度分析
例子：【开放词汇目标检测】近三年顶会顶刊录用率、每年投稿体量、热门子方向
- 数据集
【开放词汇目标检测】通用公开数据集清单，各数据集规模、适用任务

## 文献解读、对比、归纳类
- 单篇论文深度拆解（本地导入 PDF 提问）
例子：生成论文分析报告
'''
- research_question: 研究问题
- solved_problem: 解决什么问题
- core_method: 核心方法
- datasets_used: 使用的数据集
- limitations: 局限性
- experimental_results: 实验结果
- key_conclusions: 关键结论
'''
ablation study 设计逻辑是什么
这篇论文的实验存在哪些隐藏缺陷
- 多篇文献横向对比（批量导入本地文献）
例子：
对比同赛道论文：创新差异、适用场景、性能开销、缺陷、适用任务
现有所有【开放词汇目标检测】方法分哪几大类，每类代表论文、核心算法、鲁棒性优劣对比表
本地 10 篇轻量化 LLM 论文统一归纳：压缩手段、精度损失、推理速度、部署限制
- 文献归纳综述类提问
例子：
基于我本地所有相关论文 + 最新检索，输出一篇该细分方向迷你综述（分算法分类、挑战、未来方向）
整理该领域标准评价指标，每个指标计算公式、衡量维度、适用场景
梳理领域通用实验设置：训练轮次、优化器、学习率、对比基线模型清单


## 创新点
- 创新点生成与优化
现有 XX 算法存在 XX 缺陷，结合 【AAAI + CVPR + ICLR + NeurIPS】近三年论文，给出 3 种差异化创新方案，区分微创新 / 中度创新 / 强创新
我的初步思路：XXX，请从审稿人视角指出创新不足，并提供改进思路提升 novelty

## 实验设计、复现、结果分析类
- 针对我的算法，设计完整实验体系：基线对比、消融实验
- 复现 XX 论文代码环境配置步骤


## 数据库表结构和示例数据
```
-- ----------------------------
-- Table structure for arxiv_papers
-- ----------------------------
DROP TABLE IF EXISTS `arxiv_papers`;
CREATE TABLE `arxiv_papers`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `filename` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
  `title` varchar(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL,
  `abstract` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
  `authors` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL,
  `date` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL,
  `pdf_url` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT NULL,
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_arxiv_papers_url`(`filename`) USING BTREE,
  INDEX `ix_arxiv_papers_date`(`date`) USING BTREE
) ENGINE = InnoDB AUTO_INCREMENT = 100 CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for paper_analysis_reports
-- ----------------------------
DROP TABLE IF EXISTS `paper_analysis_reports`;
CREATE TABLE `paper_analysis_reports`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL,
  `research_question` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '研究问题',
  `solved_problem` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '解决什么问题',
  `core_method` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '核心方法',
  `datasets_used` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '使用的数据集',
  `limitations` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '局限性',
  `experimental_results` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '实验结果',
  `key_conclusions` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '关键结论',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_paper_analysis_reports_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `paper_analysis_reports_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB AUTO_INCREMENT = 54 CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for paper_chunks （chunk 富文本与分词；向量另存 Qdrant paper_chunks collection）
-- ----------------------------
DROP TABLE IF EXISTS `paper_chunks`;
CREATE TABLE `paper_chunks`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL COMMENT '所属论文，外键 arxiv_papers.id',
  `chunk_index` int(0) NOT NULL COMMENT '论文内分块序号',
  `path` varchar(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '树形层级路径（面包屑）',
  `type` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT 'text' COMMENT 'text/image/table',
  `content` mediumtext CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '分块核心内容富文本',
  `page_nums` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '块所在页码',
  `tokens` json NULL COMMENT '中文分词数组，供 BM25 检索',
  `connect_to` json NULL COMMENT '块间局部关联（如 [images/image-1.png] 占位符指向）',
  `qdrant_point_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT 'Qdrant paper_chunks collection 中对应 point 的 uuid',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_paper_chunks_paper_chunk`(`paper_id`, `chunk_index`) USING BTREE,
  INDEX `ix_paper_chunks_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `paper_chunks_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for graph_nodes （整篇论文级节点，与 arxiv_papers 一对一）
-- ----------------------------
DROP TABLE IF EXISTS `graph_nodes`;
CREATE TABLE `graph_nodes`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL COMMENT '所属论文，外键 arxiv_papers.id（一对一）',
  `top_keywords` json NULL COMMENT '从摘要抽取的 top 关键词数组',
  `top_entities` json NULL COMMENT '从摘要抽取的 top 类型化实体数组',
  `top_summary` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '完整摘要，作为节点 summary',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_graph_nodes_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `graph_nodes_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for graph_edges （跨文档论文间关联）
-- ----------------------------
DROP TABLE IF EXISTS `graph_edges`;
CREATE TABLE `graph_edges`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `src_paper_id` int(0) NOT NULL,
  `dst_paper_id` int(0) NOT NULL,
  `shared_entities` json NULL COMMENT '共享实体集合',
  `weight` decimal(10,4) NULL COMMENT '连边得分（按实体/关键词文本长度加权重合度）',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_graph_edges_pair`(`src_paper_id`, `dst_paper_id`) USING BTREE,
  INDEX `ix_graph_edges_dst`(`dst_paper_id`) USING BTREE,
  CONSTRAINT `graph_edges_ibfk_1` FOREIGN KEY (`src_paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT `graph_edges_ibfk_2` FOREIGN KEY (`dst_paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

-- ----------------------------
-- Table structure for faqs （用户问答历史持久化，用于后续相似问题回答）
-- ----------------------------
DROP TABLE IF EXISTS `faqs`;
CREATE TABLE `faqs`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `question` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '用户提问原文',
  `answer` mediumtext CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '历史回答',
  `question_tokens` json NULL COMMENT '提问分词数组，供 BM25 检索',
  `qdrant_point_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT 'Qdrant faqs collection 中对应 point 的 uuid',
  `created_at` datetime NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  FULLTEXT INDEX `ft_faqs_question`(`question`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;

SET FOREIGN_KEY_CHECKS = 1;

```


## 根据AAA_zy\knowhere-main优化逻辑
当一个文件（如 PDF, DOCX 等）进入解析服务后，Knowhere 会根据文件类型调用不同的解析器。这些解析器完成文本提取、表格识别、图片 OCR 之后，会内部构建并维护一个 Pandas DataFrame。
这个 DataFrame 包含了各个分块的基础信息列：
• content: 分块的核心内容。
• token：分词后用于BM25关键词检索的
• path: 树形层级路径（如 Chapter 1 / 1.1 / ...），由版面分析模型或文档原生的 TOC 生成。
• page_nums: PDF 等格式提取的当前块所在页码。
• type: 标记是 text, image 还是 table。
• connect_to：如果content中解析到了[Image]，就关联对应的image存储地址

## 向量数据库 (Qdrant)
**采用分集合（而非单集合 named vectors），按粒度分三个 collection**——abstract 向量在论文级、content 向量在 chunk 级、question 向量在 FAQ 级，避免无意义的空向量浪费：

| collection | 一个 point 代表 | 向量字段 | 维度/度量 | payload（结构体） | 适用场景 |
|---|---|---|---|---|---|
| `paper_abstracts` | 一篇论文 | `abstract_vector` | `size=4096`, `Cosine` | **`ChunkMetadata`**（论文级）：`{paper_id, title, year, abstract, keywords, entities, deepseek_report}` | 找论文 / 领域脉络 / 年份过滤 / 单篇拆解·对比·创新 |
| `paper_chunks` | 一个 chunk | `content_vector` | `size=4096`, `Cosine` | **`Chunk`**（chunk 级）：`{paper_id, chunk_index, path, type, content, tokens, connect_to, page_nums}` | 找细节 |
| `faqs` | 一条历史问答 | `question_vector` | `size=4096`, `Cosine` | `{faq_id, question}` | 相似问题复用 |

> `qwen3-embedding-8b` 输出维度为 4096，三个 collection 统一该维度。payload 中 `year`/`type` 等可过滤字段建议在 Qdrant 建对应 payload index。
> `paper_abstracts` 存论文级 `ChunkMetadata`、`paper_chunks` 存 chunk 级 `Chunk`，二者一一对应关系：`ChunkMetadata` 描述「整篇论文有什么」，`Chunk` 描述「这个块里是什么」。检索时按场景路由到对应 collection 取用。

- **检索策略**: 采用 **RRF (Reciprocal Rank Fusion)**（超参数 `k=60`）对 BM25 关键词检索和向量语义检索进行融合。**重排 (Rerank)** 操作放在 RRF 融合**之后**进行，用于过滤和提纯：rerank 得分 `< 0.3` 的结果直接丢弃。

## Qdrant Payload 结构：ChunkMetadata 与 Chunk
两个 collection 分别承载两个结构体——论文级 `ChunkMetadata`（入 `paper_abstracts`）与 chunk 级 `Chunk`（入 `paper_chunks`）。`paper_id` 贯穿两者，回链 MySQL。

**`ChunkMetadata`（论文级，一篇一份，存 `paper_abstracts` 的 payload）** —— 论文级字段在阶段2 抽取一次：
```python
metadata: ChunkMetadata = {
    "paper_id": 论文id,                       # 回链 arxiv_papers
    # ---- 论文级（一篇一次，阶段2 metadata.py 抽取）----
    "abstract": 摘要,                 # = top_summary，论文摘要
    "year": 年份,                       # 发表年份（年份过滤用）
    "title": 标题,
    "keywords": _safe_split_keywords(...),   # 分号分隔→数组，供图谱节点
    "entities": _safe_parse_entities(...),   # 类型化实体 JSON，供图谱节点/连边
    "deepseek_report": 论文阅读后的报告,        # 对应 paper_analysis_reports 七字段，深度拆解/对比/创新用
}
```

**`Chunk`（chunk 级，按块一份，存 `paper_chunks` 的 payload）** —— chunk 级字段在阶段1 chunker 产出：
```python
chunk: Chunk = {
    "paper_id": 论文id,
    "chunk_index": 块序号,              # 同篇内连续从 0 起，回链 paper_chunks
    "content": 分块富文本原文,            # 检索返回的片段（向量生成时会拼 path，但此字段存原文）
    # ---- chunk 级（按块填，阶段1 chunker 产出）----
    "tokens": _safe_parse_tokens(...),         # jieba 分词数组，供 BM25
    "connect_to": 块内 images/<hash>.jpg 列表,  # 指向已物化的图片文件（见「图片存储布局」）
    "path": 面包屑 "# 一级 / ## 二级",
    "type": "text|image|table",
    "page_nums": 块所在页码,
}
```
> `deepseek_report` 是对单篇论文生成的结构化分析报告（对应 `paper_analysis_reports` 表七字段），用于"单篇深度拆解 / 多篇横向对比 / 创新挖掘"场景。`abstract`/`keywords`/`entities` 同步落 `graph_nodes` 的 `top_summary`/`top_keywords`/`top_entities`（见「知识图谱」）。

## abstract 来源与 arxiv_papers 入库
`abstract`（即 `top_summary`）按论文来源分两条路径入 `arxiv_papers`：
- **arxiv 下载**：arxiv API 已返回 `summary`(abstract)、`title`、`authors`、`published`(→date, YYYY-MM)、`pdf_url` → 直接入 `arxiv_papers`（参考 `src/arxiv/search_download.py`）。PDF 落 `paper_pdf/`，文件名 `YYYY-MM_Title.pdf`。
- **本地上传 PDF/MD/TXT**：arxiv API 不可用，`abstract`/`title` 须从解析结果提取：
  - `title` 取 md 首个一级标题；`abstract` 从「Abstract / 摘要」段提取（首段标题匹配 + 至下一标题截断）；
  - 提取失败时 `abstract` 置空并标记，`authors`/`date` 缺省（`authors='["Unknown"]'`、`date` 留空或从文件名 `YYYY-MM_` 前缀解析）；
  - 入 `arxiv_papers`（filename 唯一去重）。
- `pdf_url`：arxiv 来源存真实 URL；本地上传存 `local://<filename>`。

## arxiv 检索下载模块（src/arxiv/search_download.py）
当本地知识库召回不足以回答用户问题（命中 `< K=3` 或 `evaluator` 判定不足）时，`arxiv_tool_node` 触发联网补检。**检索表达式 `query` 并非用户原始提问，而是由 LLM 根据用户提问 + 本地召回缺口生成的 arxiv 高级检索式**——如把「近3年开放词汇目标检测顶会主流技术」转写为 `cat:cs.CV AND (ti:"open vocabulary object detection" OR abs:"open vocabulary object detection")`。用 LLM 生成结构化查询语法而非把自然语言直接丢给 arxiv，可命中领域相关、术语精准的最新论文，避免召回偏移。

核心函数签名：
```python
def search_and_download(query: str, max_results: int = 10, cutoff_years: int = 3, output_dir: str = "data/pdf"):
    """
    根据给定的检索词 (query) 查询 Arxiv 论文并下载 PDF。
    :param query: 检索表达式，比如 'cat:cs.CV AND ti:"object detection"'（由 LLM 生成）
    :param max_results: 最大检索返回数量
    :param cutoff_years: 时间拦截机制：拦截距今超过 N 年的论文
    :param output_dir: PDF 保存目录（paper_agent 内覆盖为 paper_pdf/）
    """
```
检索与下载流程：
1. **LLM 生成 query**：`arxiv_tool_node` 调用大模型，把用户问题 + 本地缺口转写成 arxiv 查询语法（`cat:` 分类限定 + `ti:`/`abs:` 标题/摘要关键词 + `AND/OR` 布尔组合）。
2. **arxiv.Client 检索**：`page_size=10`、`delay_seconds=3`（遵守 arXiv 礼仪）、`num_retries=3`；按 `SubmittedDate` 倒序取最新论文。
3. **时间拦截**：`cutoff_date = now - cutoff_years*365 天`。结果按时间倒序，一旦遇到早于截止日的论文即 `break`，后续不再处理（`arxiv_tool_node` 默认 `cutoff_years=3`，对齐 `query_analyzer` 的 `year >= 当前年份-3`）。
4. **文件名规则**：`YYYY-MM_<safe_title[:100]>.pdf`（标题仅保留字母数字空格，限长 100 防止路径过长）。
5. **鲁棒下载**：`download_pdf_robust` 流式 1MB 分块、伪装 UA、`verify=False` 抗代理 SSL 截断，指数退避（2→4→8s）重试 3 次；下载失败自动删除残缺 PDF 防止污染知识库。
6. **元数据提取 + 入库**：下载成功后组装 `metadata` 字典并调 `save_paper_metadata` 入 `arxiv_papers`（filename 唯一约束，重复触发 `IntegrityError` 跳过，幂等）。

下载论文的元数据结构（`metadata` 字典，对应 `arxiv_papers` 表字段，均由 arxiv API 直接返回）：
```python
metadata = {
    "title": paper.title,                                  # 论文标题
    "abstract": paper.summary.replace('\n', ' '),          # 摘要（去换行），即 top_summary 来源
    "authors": [author.name for author in paper.authors],  # 作者列表，入库时序列化为 JSON 字符串
    "date": date_str,                                      # YYYY-MM，由 published 截断，年份过滤/排序用
    "pdf_url": secure_pdf_url,                             # https 化的 PDF 直链
    "filename": filename                                   # YYYY-MM_Title.pdf，filename 唯一去重键
}
```
> arxiv 来源的 `title`/`abstract`/`authors`/`date`/`pdf_url` 均由 arxiv API 直接返回（`paper.summary`/`paper.title`/`paper.authors`/`paper.published`/`paper.pdf_url`），无需额外解析；与本地上传 PDF/MD/TXT 需从解析 md 提取 abstract/title 的路径不同（见「abstract 来源与 arxiv_papers 入库」）。
> `src/arxiv` 原始脚本 `output_dir` 默认 `data/pdf`；接入 paper_agent 时覆盖为 `paper_pdf/`，落盘后在资料管理页（/upload）可视化。

## 入库去重（幂等）
本地上传与 arxiv 下载在管线入口都先做幂等去重，避免对已入库论文重复解析/分析/分块（省 token、省算力、不产生重复 chunk）：
1. **查重**：按 `filename` 查 `arxiv_papers`（命中 `ix_arxiv_papers_url` 唯一约束）；arxiv 下载额外按 `title` 兜底（防同一篇以不同日期文件名重复入库）。
2. **已存在** → **跳过整条入库管线**：不重复写 `arxiv_papers`、**不调 LLM 做 paper_analysis_reports**、**不分块（不删/不重建 chunk）**、不向量化、不重建图谱；直接返回已有 `paper_id`。前端列表直接引用已有记录。
3. **不存在** → 走完整管线（解析 → 入 arxiv_papers → LLM 七字段 → 分块 → 向量化 → 图谱）。
> `chunk_and_store` 内部仍保留「入库前清旧 chunk、chunk_index 重置从 0」作为强制重分块时的安全网；但正常入口因去重门已跳过，不会触发重分块。

## 元数据与结构化报告的流程顺序
入库管线按下列顺序（入口**先幂等去重**，解析后**先调 LLM 生成结构化报告**，再向量化）：
0. **幂等去重**：查 `arxiv_papers`（filename / arxiv 额外 title）；已有则跳过整条管线返回已有 `paper_id`（见「入库去重（幂等）」）。
1. **解析**：PDF→MinerU→md（落 `paper_md/<stem>.md` + 图片物化）；MD/TXT 直读。→ DataFrame(content/path/page_nums/type)。
2. **本地上传提取 abstract/title** → 入 `arxiv_papers`（arxiv 来源则在下载时已入）。
3. **调 LLM 生成 `paper_analysis_reports` 七字段**（research_question/solved_problem/core_method/datasets_used/limitations/experimental_results/key_conclusions，参考 `src/arxiv/deepseek_analyzer.py`）→ 得到结果后入 `paper_analysis_reports` 表（`paper_id` 唯一，幂等）。
4. **LLM 抽 `keywords`/`entities`**（供 `ChunkMetadata` 与图谱节点）。
5. **向量化 + 入 Qdrant**：abstract 向量（+ChunkMetadata）入 `paper_abstracts`；chunk 向量（contextual path + Chunk）入 `paper_chunks` 并回填 `paper_chunks.qdrant_point_id`。
6. **知识图谱**：`graph_nodes`（top_keywords/top_entities/top_summary）+ `graph_edges`（B3 语义连边 `weight≥COS_THRESHOLD`，详见「语义化连边 B3」）。

## 图片存储布局
MinerU 解析时传 `return_images=True`，结果块带 `images` dict（`{裸文件名: "data:image/jpeg;base64,..."}`）。content_list 的 image/table 块 `img_path` 形如 `images/<hash>.jpg`。落地约定：
- 物化到 `paper_agent/paper_md/<stem>/images/<hash>.jpg`（一篇一个子目录，md 仍平铺在 `paper_md/<stem>.md`）；
- `img_path` 去掉 `images/` 前缀即为 `images` dict 的 key；
- chunk 的 `content` 内 `![](images/xxx.jpg)` 与 `connect_to` 都指向该相对路径；前端用 FastAPI `StaticFiles` 挂 `paper_md/` 即可显示，未来多模态检索也可加载。

## Contextual Embedding（向量带章节语境）
向量化 chunk 时，把 `path` 面包屑拼在 content 前面再求 `content_vector`：`embed(f"{path}\n{content}")`。让向量携带章节语境，提升语义检索精度（阶段2 `embed.py` 实现）。注意：拼了 path 的文本只用于**生成向量**，`paper_chunks.content` / Qdrant payload 的 `content` 仍存原文。

## 知识图谱（论文级）
• **图谱节点 (Node)**：严格按照**整篇文档级别**构造（无单独的实体节点）。每篇论文作为一个独立节点，系统会从**论文摘要 (Abstract)** 中提取出 `top_keywords` 和 `top_entities`，并将完整摘要作为 `top_summary`，统一存入该文档节点的属性中（即 MySQL `graph_nodes` 表，与 `arxiv_papers` 一对一）。
• **图谱连边 (Edge)**：建立跨文档（论文与论文之间）的边。条件：共享实体数量 >= `min_entity_overlap` (设为 2)，且连边得分（按实体/关键词文本长度加权计算重合度） >= `0.8` (阈值)。如果双方缺乏 entity，则降级为 keywords 重合度匹配。
• **图谱在检索阶段的用途**：支持需要**跨论文推理**的问题。推理类问题（如「OVOD 中哪些方法借鉴了 CLIP 视觉-语言对齐思想」「A 相比 B 在思想上如何继承/分歧」）依赖概念关联而非字面匹配——BM25/向量会漏掉不含查询词但概念相关的论文，而共享实体的图边恰好补上这部分。检索时从种子论文沿边做 1 跳扩展召回邻居论文（详见「图谱增强检索（推理类问题）」）。

### 语义化连边（B3：语义嵌入相似替代精确串重合）

> 上述「文本长度加权 Dice」基线的缺陷：它度量的是**实体字符串表面的加权重合度**，对方法族系列论文系统性失真——DINO/DINOv2/DINOv3 三篇摘要对同一核心概念用了不同字面（"self-supervised ViT" / "robust visual features without supervision" / "self-distillation with no labels"），精确串交集仅 1 项、weighted Dice ≈0.02-0.15；而共享短专名（如库名）的工具论文反可拿到 0.8 高分。**度量方向反了：论文描述越丰富越难连边**。B3 用**语义嵌入相似度**替代精确串重合，从根上解决"同概念不同措辞"的失真。

**权重公式（完全替换 `_weighted_dice`，纯语义）**：

```
entity_cos = mean of top-min(3, |A|·|B|) cross-entity pairwise cosine
paper_cos  = cosine(abstract_vector_A, abstract_vector_B)   # 复用 paper_abstracts.abstract_vector
weight     = α · paper_cos + (1-α) · entity_cos             # α 默认 0.5
连边 iff    weight >= COS_THRESHOLD                          # 默认 0.55，需 case2 校准
shared_entities = top-3 cross-entity pairs [{a, b, cos}, ...]   # 落 graph_edges，供前端边 tooltip
```

- **两路语义信号**：论文级 `paper_cos` **零新增 embedding 成本**（`paper_abstracts` 集合已有每篇 4096 维 abstract 向量，取 `with_vectors=True` 直接算 cosine）；实体级 `entity_cos` 直接对应"self-supervised ViT" ≈ "robust features without supervision"这类概念同义、字面不同的实体对，但需对每个实体名 embed 一次并缓存。
- **实体对聚合：top-k 均值**：算 A×B 全部实体对 cosine，取最高的 `min(3, n)` 个求均值得 `entity_cos`；这 top-3 对同时即 `shared_entities` tooltip 内容，一份计算两用（不用匈牙利匹配——收益边际、且 tooltip 仍需全矩阵）。
- **默认值与校准**：`α=0.5`、`COS_THRESHOLD=0.55` 为起点。在 case2 语料上对 `α ∈ {0.3,0.5,0.7}` × `阈值 ∈ {0.45,0.55,0.65}` 网格搜索——**已知正样本** DINO(2104.14294)↔DINOv2(2304.07193)↔DINOv3(2508.10104) 必须连边；**已知负样本**（与系列无关论文）不应连边。两常量写在 `ingest/graph.py`（沿用 `OPERATIONAL_*` 模式，可调）。

**组件改动（`backend/`）**：

- `ingest/embed.py`：新增 `embed_entities(names: list[str]) -> list[vec]`，批量复用 `embed_texts`（显式透传 `dimensions=4096`，与 collection 维度一致）。
- `db/qdrant.py`：新增第 4 个 collection `entity_vectors`（向量字段 `entity_vector`，4096 Cosine，payload `{name, type}`）。**point_id 用确定性 UUID5**（`uuid.uuid5(NAMESPACE_DNS, name.lower())`）→ 按实体名幂等去重，跨论文/跨重建复用，避免重复 embed。新增 `get_or_upsert_entity(name, type)`（retrieve 命中则复用，否则 embed+upsert）与 `get_entity_vectors(names)`（批量取）。`get_abstract_point` 增 `with_vectors` 参数（或新增 `get_abstract_vectors(paper_ids) -> {pid: vec}`），`with_vectors=True` 供 `paper_cos` 取向量。
- `ingest/graph.py`：核心重写。保留 `_names_from_entities`（枚举实体对仍需实体名集合）；删 `_weighted_dice`、删 `mode`/'entities'/'keywords'/'combined' 与「降级 keywords」降级路径；新增 `_pairwise_entity_cos(ents_a, ents_b)`（全矩阵 + top-k）与 `_aggregate_entity_cos`；`pair_overlap` 重写返回 `{weight, shared_entities(top3 pairs), paper_cos, entity_cos}`；`evaluate_pair` 连边门改为 `weight >= COS_THRESHOLD`（**去掉 `shared_count >= MIN_ENTITY_OVERLAP` 计数门**）；`build_edges` 建图前批量预热这批论文涉及的所有实体向量（`get_or_upsert_entity`），再两两算；`get_neighbors` 阈值参数语义从 Dice 切到 cosine，默认 `COS_THRESHOLD`。

**数据流**：

```
build_edges(paper_ids)
 ├─ 取 graph_nodes（top_entities, paper_id）
 ├─ 预热实体向量：所有实体名 → get_or_upsert_entity → Qdrant entity_vectors（命中复用）
 ├─ 取这批 paper 的 abstract_vector（paper_abstracts, with_vectors=True）
 └─ 两两 i<j：
       paper_cos  = cosine(abs_vec_i, abs_vec_j)
       entity_cos = top-k mean(实体对 cosine)        # 实体向量来自缓存
       weight     = α·paper_cos + (1-α)·entity_cos
       若 weight >= COS_THRESHOLD → upsert_graph_edge(shared=top3 pairs, weight)
```

**边界与错误处理**：

- **论文缺 entities**：`entity_cos=0`，`weight = α·paper_cos`，仍可单凭论文级连边。**不再需要 keywords 降级路径**（语义模式下 paper 向量恒在，无"双方缺 entity"特例）。
- **论文缺 abstract 向量**（未向量化）：该对跳过、`weight=0`；管线顺序保证「向量化→图谱」，正常不触发，仅记 warn。
- **实体对 < 3 个**：用实际数量 k 取均值。
- **embedding 网关失败**：`embed_entities` 抛错时该论文实体跳过（`entity_cos=0`），不阻断整次建图；记 warn。

**`shared_entities` 字段形状变更（前端连带）**：

`graph_edges.shared_entities` 从「精确共享串 list[str]」变为「top-3 语义对 `list[{a, b, cos}]`」。`GET /api/graph` 返回该字段供前端边 tooltip 渲染——**前端 `GraphView.vue` 边 tooltip 须同步改为展示 `a ↔ b (cos)`**，本节「知识图谱页」边描述一并跟进。

**对现有测试的影响（落地阶段承担，非 P0）**：

- `test_stage3.py` 的 **T3.2（0.8 阈值边界）、T3.3（keywords 降级「降级 keywords」标记）** 断言的是 Dice/降级行为，全替换后失效，需重写为 cosine 版（正/负样本边界：相关对连边、无关对不连边）。T3.1（节点一对一）、T3.4（级联删除）不受影响。
- `test_stage4.py` 纯函数测试里 `graph_expand`/`get_neighbors` 若断言了 Dice weight 值，需同步改 cosine 语义。


## 关系型数据库 (MySQL)
- `arxiv_papers`：论文主表（filename 唯一）。
- `paper_analysis_reports`：单篇论文结构化分析报告（7 字段，`deepseek_report` 的关系库镜像），保留供离线查阅与外键级联。与 `arxiv_papers` 一对一。
- `paper_chunks` 表：存储每个 chunk 的完整富文本内容、分词 tokens、面包屑 path、块间关联；向量另存 Qdrant `paper_chunks` collection，`qdrant_point_id` 关联。
- `graph_nodes` 表：仅存储**整篇文档（论文）级别**的节点（`paper_id` 唯一外键到 `arxiv_papers`，一对一）。记录由摘要提取出的 `top_keywords`、`top_entities`，并将完整摘要作为 `top_summary`。
- `graph_edges` 表：存储跨文档（论文间）的关联关系，记录共享实体及其计算出的权重分。
- `faqs` 表：持久化用户问答历史；向量另存 Qdrant `faqs` collection。**相似问题复用走混合检索**：对新提问同时做 BM25（基于 `question_tokens`/`ft_faqs_question`）和向量检索（Qdrant `faqs` collection 的 `question_vector`），RRF 融合后取 top-1，分数 >= `0.85` 阈值则复用历史答案，否则正常走 agent 流程并回写 FAQ。

## 图谱增强检索（推理类问题）
普通查找类问题走 RRF+rerank 即可；**推理 / 跨论文关联类问题**额外启用图扩展，提升「概念相关但字面不匹配」论文的召回：

1. **意图判定**：`query_analyzer` 判定 `query_type ∈ {lookup, deepdive, detail, reasoning}`，推理类置 `need_graph_expand=True`。
2. **种子召回**：`local_retriever` 先按常规三场景路由做 RRF+rerank，得到种子论文 top-N（默认 N=5）。
3. **1 跳图扩展**：从种子论文沿 `graph_edges` 找邻居（仅 `weight≥COS_THRESHOLD` 的边），按 weight 取每篇种子的 top-5 邻居，合并去重为扩展候选。
   - **仅 1 跳**：2 跳引入噪声，不采用。
   - 邻居论文取其 `deepseek_report`/`abstract` 作为扩展上下文（推理问题需要论文级语义，非 chunk 细节）。
4. **二次 rerank**：种子 + 扩展候选合并后过 BGE rerank（得分 `< 0.3` 丢弃），得到最终 context。
5. **闭环**：扩展后仍不足（命中 `< K=3` 或 LLM 判定不足）则走 `arxiv_tool_node`。

> 图扩展只在推理类问题启用，查找/细节类问题关闭，避免为简单查询引入噪声邻居。tracing 中需展示种子论文、扩展邻居及各边 weight。

#### 3. LangGraph 图结构设计 (大模型工作流引擎)
- **State Schema**:
  ```python
  class AgentState(TypedDict):
      messages: List[BaseMessage]
      query_plan: dict         # 解析出的过滤条件（如年份范围、关键词）
      query_type: str          # lookup/deepdive/detail/reasoning
      need_graph_expand: bool  # 推理类问题启用 1 跳图扩展
      local_context: List[str] # 召回的本地上下文（Chunk + Graph 扩展）
      need_arxiv: bool         # 标记是否需要触发 arxiv 检索
  ```
- **Nodes & Edges**:
  1. `query_analyzer`: 大模型意图识别。提取时间条件 → `year >= 当前年份-3` 过滤；判定 `query_type ∈ {lookup, deepdive, detail, reasoning}`，推理类置 `need_graph_expand=True`。
  2. `local_retriever`: 本地混合检索（三场景路由 + RRF + rerank）。若 `need_graph_expand=True`，在 rerank 后从种子论文沿 `graph_edges` 做 1 跳图扩展召回邻居论文，二次 rerank 合并入 context（详见「图谱增强检索」）。
  3. `evaluator`: 核心评估节点。输入本地检索到的 top-k 内容，大模型判断是否足以回答问题，输出 `need_arxiv` 布尔值。**触发 arxiv 补充检索的判定**：本地 RRF 融合后命中论文数 **少于 top-K（默认 K=3）**，或 LLM 检查召回片段后判定不足以回答 → `need_arxiv=True`。
  4. `arxiv_tool_node`: 当 `need_arxiv=True` 时进入，自动调用 arXiv API 补充检索与下载入库。**检索式 `query` 由 LLM 根据用户提问 + 本地召回缺口生成**（非用户原话直传，详见「arxiv 检索下载模块」）。**默认拉取条数 `max_results=10`、`cutoff_years=3`**（参考 `AAA_zy/src/arxiv/search_download.py`）。**入库前去重**：filename 已有唯一约束；若 arxiv 返回论文的元数据与本地已存论文重名（title 相同或 filename 已存在），则跳过该论文不重复入库，其余按正常管线解析入库后回到 `local_retriever` 复检。
  5. `generator`: 收集所有 Context，结合 Prompt 进行最终综述/挖掘点生成。

#### 4. 常见任务适用场景
- **找论文 / 领域脉络 / 年份过滤**: 大模型在 `query_analyzer` 提取时间条件。基于 `title`, `abstract_vector` 和 `year` 过滤，执行 RRF。
- **单篇深度拆解 / 多篇横向对比 / 创新挖掘**: 侧重于调用 `deepseek_report` 字段或汇总大量 chunk 摘要给长文本模型。
- **找细节**: 基于 `content`, `content_vector`，用 BM25 和语义向量做 RRF 检索。
- **推理 / 跨论文关联**: `query_type=reasoning`。先按 abstract/`deepseek_report` RRF+rerank 得种子论文 top-N，再沿 `graph_edges` 1 跳扩展召回概念相关邻居（B3 语义连边、`weight≥COS_THRESHOLD`），二次 rerank 合并入 context。适用于「哪些方法借鉴了 X 思想」「A 与 B 的思想继承/分歧」这类需概念关联而非字面匹配的问题。

## 后端工程目录结构
```
paper_agent/
├── README.md / TEST_PLAN.md / research_agent_db.sql / .env
├── output/                     # 生成的综述/创新/实验设计 md
├── paper_pdf/                  # 下载的 arxiv PDF
├── frontend/                   # Vue3 前端：src/{api,components,views,stores,router}
└── backend/
    ├── main.py                 # FastAPI 入口
    ├── config.py               # 加载 .env
    ├── db/
    │   ├── mysql.py            # MySQL 连接 + 6 表 CRUD
    │   └── qdrant.py           # Qdrant 3 collection 管理与建索引
    ├── ingest/
    │   ├── parser.py           # PDF→MinerU(md+图片物化) / MD·TXT 直读；本地上传提取 abstract/title
    │   ├── chunker.py          # 面包屑+父子分块（参考 src/chunk）→ Chunk 入 paper_chunks
    │   ├── embed.py            # embedding（4096，contextual path）；入 Qdrant + 回填 qdrant_point_id
    │   ├── metadata.py         # LLM 生成 paper_analysis_reports 七字段 + 抽 keywords/entities → ChunkMetadata
    │   └── graph.py            # graph_nodes / graph_edges 构建
    ├── retrieve/
    │   ├── bm25.py / vector.py # BM25 关键词 / 向量语义检索
    │   ├── rrf.py              # RRF 融合（k=60）
    │   ├── rerank.py           # BGE rerank（得分<0.3 丢弃）
    │   ├── router.py           # 四场景路由（abstracts/deepseek_report/content/reasoning）
    │   ├── graph_expand.py    # 图扩展：种子论文沿 graph_edges 1 跳召回邻居（推理类）
    │   └── faq.py              # FAQ 混合检索（≥0.85 复用）
    ├── agent/
    │   ├── graph.py            # LangGraph 5 节点编排
    │   ├── nodes.py            # query_analyzer/local_retriever/evaluator/arxiv_tool_node/generator
    │   ├── tools.py            # arxiv 检索工具（top10 + 去重）
    │   └── state.py            # AgentState
    ├── api/
    │   ├── papers.py           # upload / list / delete
    │   ├── arxiv.py            # search / download
    │   ├── chat.py             # SSE 流式（progress/trace/chunk/final）
    │   ├── graph.py            # 知识图谱数据（nodes + edges）/ 1跳邻居，供前端可视化
    │   └── outputs.py          # 成果列表 / 正文
    ├── arxiv/                  # 复用 AAA_zy/src/arxiv 检索下载逻辑
    ├── tracing.py             # langfuse 集成
    └── tests/
        ├── fixtures/           # 测试用 PDF/MD、golden 期望
        └── ...                 # 对应 TEST_PLAN.md 各阶段用例
```

## 完整流程图
```mermaid
flowchart TD
    %% ===== 数据入库管线 =====
    A0([用户本地上传 PDF/MD/TXT<br/>或 arxiv 下载落库]) --> D0
    D0{MySQL 已有同论文?<br/>按 filename / arxiv 额外 title} -->|是 已存在| Dskip[跳过整条管线<br/>不存 arxiv_papers / 不调 LLM / 不分块<br/>返回已有 paper_id]
    D0 -->|否 新论文| A1
    A1{文件类型?} -->|PDF| A2[MinerU 异步 /tasks 解析<br/>return_md + return_content_list + return_images]
    A1 -->|MD/TXT 笔记| A3[跳过 MinerU 直读]
    A2 --> A4[DataFrame<br/>content/path/page_nums/type<br/>md 落 paper_md/ + 图片物化]
    A3 --> A4
    A4 --> A5[面包屑+父子分块<br/>参考 src/chunk]
    A5 --> A6[(paper_chunks MySQL<br/>富文本+tokens+connect_to)]
    A4 --> A9[(arxiv_papers:<br/>title/abstract/year/authors/date)]
    A9 -.abstract 来源.-> A9n{来源?}
    A9n -->|arxiv 下载| A9y[API summary 直取]
    A9n -->|本地上传| A9x[从 md 提取 Abstract 段]
    A9y --> A9
    A9x --> A9
    A9 --> A10[LLM 生成 deepseek_report 七字段<br/>+ 抽 keywords/entities<br/>参考 src/arxiv/deepseek_analyzer.py]
    A10 --> A11[(paper_analysis_reports<br/>paper_id 唯一幂等)]
    A10 --> A12[知识图谱构建<br/>graph_nodes + graph_edges<br/>B3 语义 weight≥0.55]
    A12 --> A13[(graph_nodes / graph_edges)]
    A9 --> A9b[abstract embedding 4096<br/>+ ChunkMetadata]
    A9b --> A9c[(Qdrant paper_abstracts<br/>abstract_vector + ChunkMetadata)]
    A6 --> A7[chunk contextual embedding 4096<br/>embed(f"{path}\n{content}") + Chunk]
    A7 --> A8[(Qdrant paper_chunks<br/>content_vector + Chunk)]
    A8 -.回填.-> A8b[(paper_chunks.qdrant_point_id)]

    %% ===== 问答管线 =====
    Q0([用户提问]) --> Q1[FAQ 混合检索<br/>BM25 + 向量 RRF]
    Q1 --> Q2{融合分 ≥ 0.85?}
    Q2 -->|是 复用| Q3[直接返回历史答案]
    Q2 -->|否| Q4[query_analyzer<br/>意图识别 + query_type + year 过滤]
    Q4 --> Q5[local_retriever<br/>四场景路由 RRF 融合]
    Q5 --> Q6[rerank BGE<br/>得分 < 0.3 丢弃]
    Q6 --> Q6b{need_graph_expand?<br/>query_type=reasoning}
    Q6b -->|是| Q6c[图扩展: 种子沿 graph_edges 1跳<br/>取 weight≥0.55 邻居 top5]
    Q6c --> Q6d[二次 rerank 合并入 context]
    Q6d --> Q7[evaluator<br/>评估召回是否充分]
    Q6b -->|否| Q7
    Q7 --> Q8{命中 < K=3<br/>或 LLM 判定不足?}
    Q8 -->|是 need_arxiv| Q9[arxiv_tool_node<br/>检索 top10 + 重名跳过]
    Q9 --> Q10[下载入库 paper_pdf/<br/>回到入库管线]
    Q10 --> A4
    Q8 -->|否| Q11[generator 生成<br/>综述/创新/实验设计]
    Q3 --> Q12[保存 output/*.md]
    Q11 --> Q12
    Q11 --> Q13w[回写 FAQ<br/>faqs 表 + Qdrant faqs collection]
    Q12 --> Q14([前端可视化<br/>进度条 + tracing 抽屉])
    Q14 -.langfuse.-> Q15[(langfuse trace)]
```
> 流程顺序（关键改动）：**解析→提取 abstract 入 arxiv_papers→调 LLM 生成 paper_analysis_reports→抽 keywords/entities→向量化入 Qdrant→图谱**。LLM 结构化报告在向量化之前完成（报告内容作为 `deepseek_report` 落入 `paper_abstracts` 的 `ChunkMetadata`）。
> 数据入库管线（A 链）与问答管线（Q 链）通过 `arxiv_tool_node` 在召回不足时闭环：补检论文经入库管线解析入库后回到 `local_retriever` 复检。

## paper agent实现细节说明
1.分块逻辑参考AAA_zy\src\chunk的面包屑和父子分片逻辑
2.还要实现根据用户提问如果数据库已有的论文不够支撑回答（本地 RRF 命中论文少于 top-K（默认 K=3）+ llm 检查召回片段是否能回答用户问题），需要自己调用arxiv api进行搜索下载和入库，可参考AAA_zy\src\arxiv
3.模型API 明文 key 已移至 .env
4.Qdrant在本地docker启动的
5.minerU在本地部署的：通过fast api访问 mineru-api --host 0.0.0.0 --port 8000
6.MySQL 密码：见 .env。
7.前端需要展示耗时的进度条。
8.检索过程的tracing可视化，可以用langfuse实现
9.将用户的提问以FAQ的形式持久化存储，用于后续相似问题回答
10.本地 PDF 走与 arxiv 相同管线；笔记（.md/.txt）跳过 MinerU，直接分块+向量化。下载的 arxiv PDF 落 `AAA_zy/paper_agent/paper_pdf/`，解析 md 落 `paper_md/<stem>.md`、图片物化落 `paper_md/<stem>/images/`。
11.arxiv 自动补检默认 `max_results=10`、`cutoff_years=3`；**检索式 `query` 由 LLM 根据用户提问 + 本地缺口生成**（见「arxiv 检索下载模块」）；下载入库前查重（filename / arxiv 额外 title），与本地已存论文直接跳过，不重复入库。
12.**入库去重（幂等）**：本地上传与 arxiv 下载入口都先查 `arxiv_papers`（filename；arxiv 额外 title）。已有 → 跳过 `arxiv_papers` 存储、LLM 论文分析（`paper_analysis_reports`）、chunk 分块、向量化、图谱，直接返回已有 `paper_id`（不重复消耗 token/算力、不产生重复 chunk）；不存在 → 走完整管线。
13.**abstract 来源**：arxiv 下载用 API `summary`/`title`/`authors`/`published`/`pdf_url` 直接入 `arxiv_papers`；本地上传 PDF/MD/TXT 从解析 md 提取 title(首标题)+abstract(Abstract/摘要 段)，缺省字段留空，入 `arxiv_papers`。
14.**流程顺序**：①幂等去重→②解析→（本地上传提取 abstract 入 arxiv_papers）→③**调 LLM 生成 paper_analysis_reports 七字段并入库**→④抽 keywords/entities→⑤向量化入 Qdrant→⑥图谱。LLM 结构化报告在向量化之前完成。
15.Qdrant：`paper_abstracts` payload = 论文级 `ChunkMetadata`，`paper_chunks` payload = chunk 级 `Chunk`；chunk 向量化用 contextual embedding（`embed(f"{path}\n{content}")`），但 `Chunk.content` 存原文。


## A. 配置与密钥（安全）
【决策】所有密钥移入 `.env`。


# 前端实现规格
前端采用 Vue3 + Vite + TypeScript + Pinia + Vue Router，UI 使用 Element Plus（上传/表格/树/进度原生支持）；Markdown 渲染用 `markdown-it` + `highlight.js`；PDF 预览用 `vue-pdf-embed`。目录结构 `paper_agent/frontend/{src,api,components,views,stores,router}`。

## 页面与路由
| 路由 | 页面 | 说明 |
|---|---|---|
| `/upload` | 资料管理 | 本地 PDF/MD/TXT 批量上传 + arxiv 检索下载 + 已入库论文列表 |
| `/chat` | 研究对话 | 主问答界面，左侧会话列表，右侧问答 + tracing 抽屉 |
| `/output` | 成果管理 | 综述/创新方案/实验设计 md 文档列表与预览 |
| `/graph` | 知识图谱 | 跨文档论文关系可视化（论文级节点 + 跨文档连边，**前端可视化展示，必需**） |

## 资料管理页（/upload）
- 本地上传：拖拽 + 点击，批量，支持 `.pdf/.md/.txt`。每个文件独立进度条，四阶段：上传 → 解析 → 分块 → 向量化。状态机 `queued→uploading→parsing→chunking→embedding→done/failed`。
- arxiv 检索下载：输入关键词/标题调 arxiv 搜索；结果列表勾选 → 一键下载入库，落 `paper_pdf/`，文件名规则 `YYYY-MM_Title.pdf`。
- 论文列表：表格列 = filename / title / date / 来源（本地/arxiv）/ 状态 / 操作（查看报告、删除）。删除走级联（SQL 已有 `ON DELETE CASCADE`）。

## 研究对话页（/chat）
- 输入：富文本框，支持 @指定论文（从已入库选）。
- 输出：Markdown 流式渲染；回答末尾附引用块（命中论文 title + chunk 定位，可跳转 PDF 页）。
- 进度条：每条提问顶部一条总进度条，展示当前阶段 `理解意图 → 检索(本地) → [补充检索(arxiv)] → 重排 → 生成 → 保存`。
- Tracing 抽屉：点击回答旁"检索过程"展开，展示：路由判定（走哪条检索路径 + 理由）、每路检索 top-k 命中（论文、chunk 片段、BM25分、向量分、融合分）、rerank 后排序、arxiv 是否触发及检索词与下载入库情况、tokens / 耗时。

## 成果管理页（/output）
- 列表展示 `paper_agent/output/*.md`，列 = 类型（综述/创新/实验设计）/ 生成时间 / 关联提问 / 操作（预览、下载 .md、删除）。
- 预览：分屏，左侧目录（锚点），右侧正文。

## 知识图谱页（/graph）
> **要求：知识图谱必须在前端可视化展示。** 入库管线已在 `graph_nodes`（论文级节点）+ `graph_edges`（跨文档连边）落库，前端须读取这两张表渲染可交互的力导向图，把"论文与论文之间的概念关联"直观呈现给用户，而不只是数据库里的一张表。

- **渲染方案**：Vue3 下用 ECharts（`vue-echarts`）`graph` 系列 或 AntV G6 力导向图（force layout）；节点数量按已入库论文规模，支持画布缩放、拖拽平移、节点拖动。
- **节点（Node）**：每篇论文一个节点，取自 `graph_nodes`（与 `arxiv_papers` 一对一）。
  - 节点主标签显示论文 `title`（过长截断）；节点大小/颜色可按 `top_keywords`/`top_entities` 数量或年份编码。
  - 悬浮/点击节点弹出详情卡：`top_keywords`、`top_entities`（类型化实体）、`top_summary`（完整摘要），并提供"跳转论文报告""在对话页 @该论文"入口。
- **连边（Edge）**：取自 `graph_edges`，仅展示满足建边阈值的边（B3 语义 `weight ≥ 0.55`，详见「语义化连边 B3」）。
  - 边粗细按 `weight` 映射；悬浮边显示 `shared_entities`（top-3 语义实体对，形如 `a ↔ b (cos)`）与 `weight` 得分。
- **交互与检索联动**：
  - 选中一篇种子论文，高亮其 1 跳邻居（沿 `weight ≥ 0.55` 的边），对应"图谱增强检索（推理类问题）"中的图扩展逻辑，让用户直观看到推理类问题沿哪些概念关联扩召回。
  - 支持按关键词/实体/年份过滤子图；无连边的孤立论文以散点节点展示，不隐藏。
  - 图谱页与 `/chat` tracing 抽屉联动：推理类问题命中时，在 tracing 中可一键跳转 `/graph` 并高亮"种子论文 + 扩展邻居 + 命中边"。
- **空态**：未入库任何论文或尚未建边时，提示"暂无图谱数据，请先上传/检索论文"。

## 前后端 API 契约（建议，需后端对齐）
```
POST /api/papers/upload          本地上传（multipart，可批量）
GET  /api/papers                 论文列表
DELETE /api/papers/{id}          删除（级联）
POST /api/arxiv/search           arxiv 检索
POST /api/arxiv/download         下载入库
POST /api/chat                   问答（SSE 流式：progress/trace/chunk/final 四类事件）
GET  /api/outputs                成果列表
GET  /api/outputs/{id}           成果正文
GET  /api/graph                  知识图谱数据（论文级 nodes + 跨文档 edges，供前端力导向图渲染）
GET  /api/graph/neighbors/{id}   某论文的 1 跳邻居（weight≥0.55，用于推理类图扩展可视化/高亮）
```
> `/api/graph` 返回 `{ nodes: [{paper_id, title, year, top_keywords, top_entities, top_summary}], edges: [{src_paper_id, dst_paper_id, shared_entities, weight}] }`，其中 `shared_entities` 为 top-3 语义实体对 `[{a,b,cos}]`（B3）；前端按 `weight≥0.55` 过滤展示。
进度 + tracing 走 SSE（`/api/chat` 流式回 `event: progress|trace|chunk|final`），比轮询简单，契合 LangGraph streaming。

## 非功能
- 大文件上传分片 + 断点续传（Element Plus `el-upload` 手动模式 + 自定义切片）。
- 长任务超时兜底：进度条 5 分钟无更新提示"任务可能卡住，可重试"。
- 错误统一用 ElMessage；tracing 数据为空时显示"本次为直答，未走检索"。
