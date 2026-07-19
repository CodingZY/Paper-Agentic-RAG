# 语雀导入进度右侧抽屉 设计

- 日期：2026-07-19
- 分支：`develop-yuque-import`
- 目标：导入进度从"阻塞弹窗"改为"全局右侧可折叠抽屉"，用户提交导入后可自由跳转其他页面，进度跨页保留持续更新。

## 1. 问题与背景

### 1.1 现状问题
v2 语雀导入的"确认导入"用 `el-dialog`（`progDlg`，`show-close=false` + `close-on-click-modal=false`）显示进度，用户被锁在弹窗里，要么等完成要么卡住，**不能跳转其他页面**。

### 1.2 现成基础
项目已有跨页任务跟踪机制（v1 设计、v2 弃用后又需要）：
- `stores/tasks.ts`：模块级单例 `state.items` + 模块级 `Map<tid,Interval>` 轮询，组件销毁不丢（跨页保留）。`trackTask(task_id, 'yuque_import', label)` 已支持。
- `TaskProgress.vue`：按 kind 过滤全局任务，显示 el-steps 阶段 + 入库清单 + 清除按钮，跨页保留。但 `stages(kind)` 只认 `upload`/`arxiv_download`，无 `yuque_import` 阶段；样式是页面内 alert 块，非右侧面板。

## 2. 方案：全局右侧可折叠抽屉（复用 TaskProgress）

### 2.1 核心思路
导入提交后 `trackTask` 注册到全局 store（跨页单例轮询），进度展示在**全局右侧 el-drawer**（可折叠抽屉）。用户提交后立即关闭预检弹窗、可自由跳转，抽屉持续显示每篇文档导入阶段 + 入库清单。无任务时抽屉收起，右上角小按钮随时展开。

### 2.2 改动点

**1. `TaskProgress.vue` 加 `yuque_import` 支持**
- 加 `YUQUE_STAGES = ['queued','arxiv_search','chunking','embedding','reporting','extracting','graphing','done']`
- `stages(kind)`/`stageIndex(kind)` 加 yuque_import 分支
- 加 yuque_import 入库清单（仿 arxiv_download 的 `ingested` 块：`[paper_id] title · N chunks`，skipped 的标灰 + reason，"去论文库查看"链接）

**2. 新组件 `TaskDrawer.vue`（全局右侧抽屉）**
- el-drawer（`direction="rtl"` 右侧，`v-model` 控制开关，`size="380px"`，`:with-header="true"` 标题"任务进度"）
- 内部渲染 `<TaskProgress :kinds="['yuque_import','upload','arxiv_download']">`
- 抽屉开关：右上角 fixed 悬浮小按钮（`position:fixed;right:16px;top:72px`），点击 toggle 抽屉；有任务时按钮带 el-badge 角标（进行中任务数）；无任务时按钮仍在、抽屉收起
- 不自动展开：用户手动点按钮展开（首版；避免任务多时频繁弹）

**3. `App.vue` 挂载 `TaskDrawer` 全局**
- `<TaskDrawer />` 放 `<el-container>` 内、router-view 外，全局常驻
- 抽屉是 fixed 覆盖层，不挤占主内容布局

**4. `YuqueView.vue` 去阻塞**
- 删 `progDlg`/`taskStatus`/`pollTimer`/`finishImport`/`onUnmounted clearInterval` 及模板里 `<el-dialog>导入进度</el-dialog>` 块
- `doImport`：`trackTask(r.task_id, 'yuque_import', ...)` + `ElMessage.success('已提交，进度见右侧面板')` + 关闭预检弹窗 `checkDlg.value=false`，**不阻塞**
- 删 `stageIdx`/`STAGES`/`doneCount`（移到 TaskProgress）
- 导入完成刷新 scan：用 `watch(() => tasks.items)` 监听 yuque_import 任务变 done → 若 YuqueView 在则 `loadScan()`（跨页时 YuqueView 销毁不监听，回页 onMounted scan 已最新，因入库数据已在后端）

### 2.3 数据流
```
YuqueView 确认导入 → importYuque(aid) → trackTask('yuque_import') → 关闭预检弹窗，用户可跳转
                        ↓
       stores/tasks 模块级轮询 /api/tasks/{tid}（跨页不丢）
                        ↓
       TaskDrawer（全局右侧抽屉）渲染 TaskProgress → 显示每篇阶段 el-steps + 入库清单
                        ↓
       done → 抽屉显示"完成 N 篇"+清单；YuqueView 若在则 watch 触发 loadScan 刷新
```

## 3. 关键决策

1. **跨页保留**：复用 `stores/tasks` 模块级单例轮询（v1 已验），不重造。抽屉组件销毁（跳转）不影响轮询。
2. **不阻塞**：提交即关闭预检弹窗，不锁用户。进度异步在抽屉更新。
3. **抽屉而非固定面板**：用户选"可折叠抽屉"，无任务收起省空间，右上角按钮随时展开。
4. **三类任务统一**：yuque_import/upload/arxiv_download 都在右侧抽屉，体验一致。
5. **done 刷新 scan**：YuqueView 用 `watch(tasks.items)` 监听 yuque_import done → loadScan；跨页销毁时不监听（回页 onMounted scan 已最新，后端数据已落库）。

## 4. 测试

- 手动 e2e（subagent 跑不了浏览器）：
  1. /yuque 勾选 → 预检 → 确认导入 → 预检弹窗关闭，右上角按钮出现角标，抽屉可展开看进度
  2. 导入进行中跳转 /papers → 右上角按钮仍在、角标在，展开抽屉进度继续更新
  3. 回 /yuque → 已导入项刷新（变禁用 + 重新导入按钮）
  4. 多个任务（upload + yuque）同在抽屉，按 kind 各自显示阶段
- 无单测（纯前端 UI 组件 + 现有 store，无新逻辑可单测；store 轮询已有 v1 验证）

## 5. 风险

- **抽屉与现有 TaskProgress 嵌入点冲突**：PapersView/ArxivView 现在页面内嵌 `<TaskProgress>`（v1 用法）。改 TaskProgress 加 yuque 阶段不影响它们（kind 过滤）。但若全局抽屉也显示 upload/arxiv_download，可能与页面内嵌入的 TaskProgress 重复显示同一任务。
  - 处理：全局抽屉显示所有 kind（yuque+upload+arxiv）；页面内嵌入的 TaskProgress 可保留（局部上下文）或移除（统一到抽屉）。**首版保留页面内嵌入不动**（避免动 PapersView/ArxivView 引入风险），抽屉作为补充。重复显示同一任务可接受（两处都看得到进度，不冲突）。
- **watch tasks.items 刷新 scan 频繁**：watch 深监听整个 items 数组，每次轮询（2s）都触发。用 `watch(() => tasks.items.find(t => t.kind==='yuque_import' && t.status==='done'))` 精确监听 done 状态变化，避免频繁 loadScan。

## 6. 不做（YAGNI）

- 不做抽屉自动展开（首版手动点按钮展开；自动展开可作为后续优化，避免任务多时频繁弹）。
- 不移除 PapersView/ArxivView 的页面内 TaskProgress（避免引入风险，首版抽屉补充）。
- 不做任务历史持久化（store 内存级，刷新页面丢，与 v1 一致）。
