# 语雀导入 v2：人工确认匹配 + 体验优化 设计

- 日期：2026-07-19
- 分支：`develop-yuque-import`（基于语雀导入 v1）
- 目标：修复语雀导入标题匹配错误（OV-DETR 被搜成 MDS-DETR），改两阶段导入 + 人工确认纠错；体验优化：按 lakebook 展示+已导入禁用、弹窗化进度。

## 1. 问题与背景

### 1.1 问题1：标题匹配错误（正确性 bug）

语雀笔记标题 `OV-DETR：Open-Vocabulary DETR with Conditional Matching`，用 `arxiv_dl.search_top1(title)` 做 arxiv 相关性检索 → 命中 `MDS-DETR: DETR with Masked Duplicate Suppressor`（aid 2605.23507）入库。**笔记是 OV-DETR，入库元数据/abstract 是 MDS-DETR**——张冠李戴。

根因：arxiv Relevance 检索不保证原论文 top-1，标题含冒号/中英文混排/短词时尤其易错。v1 盲目用 top-1 入库，无校验。

### 1.2 问题2/3：体验

- 扫描结果需按 `.lakebook` 级别展示（可折叠），已导入的文档（slug 在 arxiv_papers 且 `_is_complete`）checkbox 禁用 + 标"已导入"。
- 导入流较快，进度可视化改弹窗（el-dialog），不用页面内常驻 TaskProgress。

## 2. 方案 C：两阶段导入 + 人工确认纠错

### 2.1 阶段1：预检匹配（arxiv 搜，不入库）

用户勾选文档 → 点"预检匹配" → 弹窗。后端 `POST /api/yuque/precheck`：对每篇 `arxiv_dl.search_top1(title)` 拿候选，**标题相似度校验**（归一化 token 重叠率 ≥60% 算 matched），返回对比信息，**不入库**。弹窗逐篇列：✓匹配 / ⚠不符（红色）。

### 2.2 阶段2：人工确认 + 纠错 + 导入

- 匹配的：默认勾"导入"
- 不符的：每篇一个输入框，可填 **arxiv id 或名字** → 点"重搜" → `POST /api/yuque/recheck`（id 走 `search_by_id` 精确搜，名字走 `search_top1`）→ 更新该篇候选 → 重搜到满意再勾"导入"
- 点"确认导入" → `POST /api/yuque/import` 只对勾选的走 `ingest_yuque` 入库（用最终确认的 aid 精确搜 `search_by_id`）

### 2.3 关键决策

1. **标题相似度**：归一化（去标点/空格/大小写/冒号后内容）token 重叠率 ≥60% = matched。`OV-DETR：Open-Vocabulary DETR with Conditional Matching` vs `MDS-DETR: DETR with Masked Duplicate Suppressor` → 重叠低 → 不符。
2. **不符可手动纠错**：输入 arxiv id（精确搜 `search_by_id`）或名字（`search_top1`）重搜。
3. **导入用最终确认的 aid**：确认时每篇带最终 aid，`ingest_yuque` 用 `search_by_id(aid)` 精确取元数据（不再用标题搜，避免二次错配）。
4. **预检/重搜不入库、不 trace**：只读 arxiv 操作，弹窗内 loading，不走 `_tasks`/langfuse。只有"确认导入"走 `ingest_yuque` + langfuse trace + `_tasks`。

## 3. 模块改动

### 3.1 `backend/ingest/arxiv_dl.py` 加 `search_by_title_or_id`

复用现有 `search_top1`(名字) / `search_by_id`(id)，封装一个按"是 id 还是名字"分发的函数 + 标题相似度工具。新增：
- `normalize_title(t) -> str`：去标点/空格/大小写/冒号后内容，token 化。
- `title_match(a, b, threshold=0.6) -> bool`：归一化 token 重叠率 ≥ threshold。

### 3.2 `backend/api/yuque.py` 新增接口

- `POST /api/yuque/precheck`：body `{docs:[{file,slug}]}` → **同步阻塞**对每篇 `search_top1(yuque_title)` → 返回 `{items:[{slug,yuque_title,arxiv_title,aid,abstract,matched}]}`。多篇较慢，前端弹窗显示 loading（接口内对每篇 arxiv 搜加 `ARXIV_SEARCH_INTERVAL` 间隔防 429）。
- `POST /api/yuque/recheck`：body `{query, is_id}` → `search_by_id(query)`(is_id=True) 或 `search_top1(query)`(is_id=False) → 返回 `{arxiv_title,aid,abstract}`（前端用原 yuque_title 调 `title_match` 算 matched，故后端不返回 matched）。搜不到返回 `{arxiv_title:"",aid:"",abstract:""}`。
- `POST /api/yuque/import` 改：body `{docs:[{file,slug,aid}]}`（带最终 aid）→ `_run_import` 用 `arxiv_dl.search_by_id(aid)` 精确取元数据（不再用标题搜）。
- `POST /api/yuque/scan` 改：返回每个 doc 附 `imported: bool`（slug 在 arxiv_papers 且 `_is_complete`）。

### 3.3 `backend/ingest/pipeline.py::ingest_yuque` 改

签名加 `aid: Optional[str]`：优先用 `search_by_id(aid)` 精确取元数据；aid 为 None 时回退 `search_top1(title)`（兼容）。其余流程不变。

### 3.4 前端 `YuqueView.vue` 改

- **去掉"扫描语雀导出"按钮**：页面加载即调 `/api/yuque/scan`，默认按 `.lakebook` 层级展示。
- `.lakebook` 列表（el-collapse 或左侧列表）：点某个 lakebook → 展开其下所有文档（title + checkbox）。`imported` 的 doc checkbox 禁用 + 标"已导入"。
- 勾选未导入的 → 点"预检匹配" → el-dialog 弹窗：
  - 阶段1 loading → 列出每篇对比（yuque_title vs arxiv_title，✓/⚠）
  - 不符的每篇输入框 + "重搜"按钮（调 recheck 更新候选）
  - checkbox 勾选要导入的（匹配默认勾，不符默认不勾）
  - "确认导入" → 调 import（带 aid）→ 弹窗内显示导入进度 → 完成关闭
- 不再用页面内 TaskProgress（弹窗内显示进度）。

## 4. 数据流

```
页面加载即 scan（带 imported 标记）→ 按 .lakebook 层级展示
  → 点 lakebook 展开文档 → 勾选未导入的
  → 预检（precheck：search_top1 标题搜 + title_match 校验，不入库）
  → 弹窗确认：
      匹配 → 默认勾导入
      不符 → 输入 id/名字重搜（recheck）→ 满意后勾导入
  → 确认导入（import：search_by_id(aid) 精确取元数据 → ingest_yuque 全流程）
```

## 5. 测试

- `test_arxiv_title_match`（纯函数）：`normalize_title`/`title_match`：OV-DETR vs MDS-DETR → False；同论文不同措辞 → True；边界（空/纯标点）。
- `test_yuque_precheck`（mock search_top1）：precheck 返回 items 含 matched 标记；搜不到 matched=False。
- `test_yuque_recheck`（mock）：is_id=True 走 search_by_id；is_id=False 走 search_top1。
- `test_yuque_import_with_aid`（mock）：import 带 aid → ingest_yuque 用 search_by_id（mock 验证调用）；aid=None 回退 search_top1。
- `test_yuque_scan_imported_mark`（mock mysql）：已导入的 doc scan 返回 imported=True。

## 6. 风险

- **预检慢**：N 篇 × arxiv 搜（每篇几秒 + 429 风险）。弹窗 loading + arxiv 间隔。多篇可考虑后台 task，但首版同步+loading 足够（你笔记 ~100 篇，分批勾选）。
- **title_match 阈值**：60% 可能误判（标题措辞差异大但同一论文）。不符时可手动纠错兜底，故阈值偏严（多标不符让你确认）可接受。
- **search_by_id 失败**：用户填错 id → 返回 None → 弹窗提示"该 id 未找到"。
- **已导入判定**：`_is_complete` 检 report+node+chunks+abstract_point；语雀导入的论文有这些，故 imported 判定准确。

## 7. 不做（YAGNI）

- 不做自动 arxiv 链接解析（笔记正文里的 arxiv url 提取）—— 手动输入 id 已够。
- 不做预检的后台 task 化（首版同步+弹窗 loading）。
- 不做批量重搜（逐篇重搜，简单）。
