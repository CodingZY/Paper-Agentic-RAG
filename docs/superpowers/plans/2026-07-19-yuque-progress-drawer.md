# 语雀导入进度右侧抽屉 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把语雀导入进度从阻塞弹窗改为全局右侧可折叠抽屉，提交导入后用户可自由跳转，进度跨页保留持续更新。

**Architecture:** 复用现成 `stores/tasks` 模块级单例轮询（跨页保留，v1 已验）。`TaskProgress.vue` 加 `yuque_import` 阶段+入库清单；新 `TaskDrawer.vue`（右上角 fixed 按钮 + el-drawer）；`App.vue` 全局挂载；`YuqueView.vue` 删阻塞弹窗，提交即返回，`watch(tasks)` 监听 done 刷新 scan。

**Tech Stack:** Vue3 + Vite + Element Plus（el-drawer/el-badge/el-steps），TypeScript。

**分支：** `develop-yuque-import`（基于 `e5f0839`）。所有 commit 在此分支。

## Global Constraints

- 前端目录：`D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent/frontend`
- 验证：`cd frontend && npm run build`（vue-tsc --noEmit + vite build，类型错误即失败）。
- `stores/tasks.ts` 已有 `trackTask(task_id, 'yuque_import', label)`（kind 含 yuque_import）+ 模块级单例轮询，**不改它**。
- `TaskProgress.vue` 现有 `stages(kind)` 只认 `upload`/`arxiv_download`；本计划加 `yuque_import`。
- `TaskStatus` 类型（`api/papers.ts`）含 `stage/msg/status/paper_ids/results`。
- 无后端改动、无单测（纯前端 UI + 现有 store，手动 e2e 验证）。
- commit 末尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>`。
- 不自动展开抽屉（用户手动点按钮）；不移除 PapersView/ArxivView 页面内 TaskProgress（首版抽屉补充）。

---

## File Structure

- **Modify** `frontend/src/components/TaskProgress.vue` — 加 yuque_import 阶段 + 入库清单。
- **Create** `frontend/src/components/TaskDrawer.vue` — 右上角按钮 + el-drawer 包 TaskProgress。
- **Modify** `frontend/src/App.vue` — 全局挂载 `<TaskDrawer />`。
- **Modify** `frontend/src/views/YuqueView.vue` — 删阻塞进度弹窗，doImport 提交即返回，watch tasks done 刷新 scan。

---

## Task 1: TaskProgress 加 yuque_import 阶段 + 入库清单

**Files:**
- Modify: `frontend/src/components/TaskProgress.vue`

**Interfaces:**
- Consumes: `useTasks`/`clearTask`/`clearDone` from `stores/tasks`（已有）；`TaskStatus.results`（`[{slug,title,paper_id,skipped,chunks,reason,error}]`，由后端 `_run_import` 产出，语雀导入有 `slug/title`，与 arxiv 的 `filename/paper_id` 略不同）。
- Produces: `TaskProgress.vue` 能渲染 kind=`yuque_import` 的任务（阶段 el-steps + 入库清单 + skipped 标记）。

- [ ] **Step 1: 改 TaskProgress.vue 的 script 加 yuque 阶段 + yuque 入库清单辅助函数**

把现有 `<script setup>` 内容替换为（保留原 import，加 YUQUE_STAGES + yuque ingested 辅助）：

```typescript
import { computed } from 'vue'
import { useTasks, clearTask, clearDone } from '../stores/tasks'

const props = defineProps<{ kinds: string[]; compact?: boolean }>()
const emit = defineEmits<{ done: [] }>()

const tasks = useTasks()
const visible = computed(() =>
  tasks.items.filter(t => props.kinds.includes(t.kind)))

const UPLOAD_STAGES = ['queued', 'parsing', 'analyzing', 'extracting', 'chunking', 'embedding', 'done']
const ARXIV_STAGES = ['queued', 'downloading', 'ingesting', 'done']
const YUQUE_STAGES = ['queued', 'arxiv_search', 'chunking', 'embedding', 'reporting', 'extracting', 'graphing', 'done']
function stages(kind: string) {
  if (kind === 'arxiv_download') return ARXIV_STAGES
  if (kind === 'yuque_import') return YUQUE_STAGES
  return UPLOAD_STAGES
}
function stageIndex(kind: string, s: string) {
  const arr = stages(kind)
  const i = arr.indexOf(s)
  return i < 0 ? 0 : i
}
function alertType(t: any) {
  if (t.status === 'failed') return 'error'
  if (t.status === 'done') return 'success'
  return 'info'
}
// arxiv 下载入库清单：results = [{filename, paper_id, title, skipped, chunks, error}]
function ingested(t: any) {
  return (t.results || []).filter((r: any) => r && r.paper_id)
}
// yuque 导入清单：含 skipped（arxiv 未找到 / 已完整入库）
function yuqueResults(t: any) {
  return t.results || []
}
```

- [ ] **Step 2: 改 TaskProgress.vue 的 template 加 yuque_import 标签 + yuque 入库清单**

把现有 `<template>` 内容替换为（保留原结构，加 yuque tag 分支 + yuque 清单块）：

```html
<template>
  <div v-if="visible.length" style="margin-bottom:12px">
    <div style="display:flex;justify-content:flex-end;margin-bottom:4px">
      <el-button text size="small" @click="clearDone">清除已完成</el-button>
    </div>
    <el-alert v-for="t in visible" :key="t.task_id" :type="alertType(t)" :closable="false"
      style="margin-bottom:8px">
      <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
        <el-tag size="small" :type="t.kind==='upload'?'primary':(t.kind==='arxiv_download'?'warning':'success')">
          {{ t.kind === 'upload' ? '📤 上传' : (t.kind === 'arxiv_download' ? '🔍 arxiv 下载' : '📥 语雀导入') }}
        </el-tag>
        <span v-if="t.label" style="font-size:12px;color:#909399;max-width:240px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ t.label }}</span>
        <el-steps v-if="!compact" :active="stageIndex(t.kind, t.stage)" align-center
          finish-status="success" style="min-width:420px" :simple="true">
          <el-step v-for="s in stages(t.kind).slice(1)" :key="s" :title="s" />
        </el-steps>
        <span style="font-size:13px;color:#606266;flex:1">{{ t.msg || t.stage }}</span>
        <el-button text size="small" @click="clearTask(t.task_id)">清除</el-button>
      </div>
      <!-- arxiv 下载入库清单 -->
      <div v-if="t.kind === 'arxiv_download' && t.status === 'done' && ingested(t).length"
        style="margin-top:8px;border-top:1px dashed #dcdfe6;padding-top:6px">
        <div style="font-size:12px;color:#606266;margin-bottom:4px">
          已入库 {{ ingested(t).length }} 篇 →
          <router-link to="/papers" style="color:#409eff">去论文库查看</router-link>
        </div>
        <div v-for="(r, i) in ingested(t)" :key="i" style="font-size:12px;margin:2px 0;color:#303133">
          <router-link :to="`/papers`" style="color:#409eff">[{{ r.paper_id }}]</router-link>
          {{ r.title || r.filename }}<span style="color:#909399"> · {{ r.chunks ?? 0 }} chunks</span>
        </div>
      </div>
      <!-- yuque 导入清单（含 skipped/error） -->
      <div v-if="t.kind === 'yuque_import' && t.status === 'done' && yuqueResults(t).length"
        style="margin-top:8px;border-top:1px dashed #dcdfe6;padding-top:6px">
        <div style="font-size:12px;color:#606266;margin-bottom:4px">
          处理 {{ yuqueResults(t).length }} 篇 →
          <router-link to="/papers" style="color:#409eff">去论文库查看</router-link>
        </div>
        <div v-for="(r, i) in yuqueResults(t)" :key="i" style="font-size:12px;margin:2px 0"
             :style="{color: r.paper_id ? '#303133' : '#909399'}">
          <span v-if="r.paper_id">
            <router-link :to="`/papers`" style="color:#409eff">[{{ r.paper_id }}]</router-link>
            {{ r.title }}<span style="color:#909399"> · {{ r.chunks ?? 0 }} chunks</span>
          </span>
          <span v-else>
            ⏭ {{ r.title || r.slug }}
            <el-tag size="small" type="info" style="margin-left:4px">跳过</el-tag>
            <span style="color:#c0c4cc">{{ r.reason || r.error }}</span>
          </span>
        </div>
      </div>
    </el-alert>
  </div>
</template>
```

- [ ] **Step 3: build 验证**

Run: `cd frontend && npm run build`
Expected: build PASS（vue-tsc 通过；YUQUE_STAGES/yuqueResults 用到，无未用变量）

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/TaskProgress.vue
git commit -m "feat(yuque-drawer): TaskProgress 加 yuque_import 阶段 + 入库清单

- YUQUE_STAGES = arxiv_search/chunking/embedding/reporting/extracting/graphing/done
- yuque 导入清单含 skipped（arxiv未找到/已入库）+ 成功入库 paper_id 链接
- kind 标签三分支（upload/arxiv_download/yuque_import）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 2: TaskDrawer 右上角按钮 + el-drawer

**Files:**
- Create: `frontend/src/components/TaskDrawer.vue`

**Interfaces:**
- Consumes: `useTasks` from `stores/tasks`（取进行中任务数算角标）；`TaskProgress`（Task 1 产物，渲染所有 kind 任务）。
- Produces: `TaskDrawer.vue` 全局组件，右上角 fixed 按钮 toggle el-drawer，角标显示进行中任务数。

- [ ] **Step 1: 创建 `frontend/src/components/TaskDrawer.vue`**

```vue
<template>
  <!-- 右上角悬浮按钮：进行中任务数角标 -->
  <el-badge :value="activeCount" :hidden="activeCount === 0" :max="99"
            style="position:fixed;right:16px;top:72px;z-index:2000">
    <el-button circle type="primary" @click="drawer = !drawer" aria-label="任务进度">
      <span style="font-size:18px">📋</span>
    </el-button>
  </el-badge>
  <!-- 右侧抽屉：包 TaskProgress 显示所有 kind 任务 -->
  <el-drawer v-model="drawer" title="任务进度" direction="rtl" size="400px" :close-on-click-modal="true">
    <TaskProgress :kinds="['yuque_import', 'upload', 'arxiv_download']" />
    <div v-if="!activeCount && !doneCount" style="color:#909399;text-align:center;padding:20px">
      暂无任务
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useTasks } from '../stores/tasks'
import TaskProgress from './TaskProgress.vue'

const drawer = ref(false)
const tasks = useTasks()

// 进行中任务数（角标）
const activeCount = computed(() =>
  tasks.items.filter(t => t.status !== 'done' && t.status !== 'failed').length)
// 已完成任务数（用于"暂无任务"判定）
const doneCount = computed(() =>
  tasks.items.filter(t => t.status === 'done' || t.status === 'failed').length)
</script>
```

- [ ] **Step 2: build 验证（TaskDrawer 创建但未挂载，vue-tsc 应通过；未用 import 会报错——确保都用到）**

Run: `cd frontend && npm run build`
Expected: build PASS（TaskDrawer 自包含，import 都用到）

- [ ] **Step 3: Commit**

```bash
git add frontend/src/components/TaskDrawer.vue
git commit -m "feat(yuque-drawer): 全局右侧任务进度抽屉 TaskDrawer

右上角 fixed 按钮 + el-drawer，角标显示进行中任务数；
抽屉内 TaskProgress 渲染 yuque/upload/arxiv 三类任务，无任务显示「暂无任务」。

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 3: App.vue 全局挂载 TaskDrawer + YuqueView 去阻塞

**Files:**
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/views/YuqueView.vue`

**Interfaces:**
- Consumes: `TaskDrawer`（Task 2 产物）；`trackTask`/`useTasks`（已有）。
- Produces: 全局 TaskDrawer 常驻；YuqueView 提交导入即返回（不阻塞），watch tasks done 刷新 scan。

- [ ] **Step 1: App.vue 挂载 TaskDrawer**

在 `frontend/src/App.vue` 的 `<script setup>` 加 import：
```typescript
import TaskDrawer from './components/TaskDrawer.vue'
```
在 `<el-main>` 之后、`</el-container>` 之前加（`<router-view />` 保持原位）：
```html
    <el-main style="padding:0">
      <router-view />
    </el-main>
    <TaskDrawer />
  </el-container>
```

- [ ] **Step 2: YuqueView.vue 删阻塞进度弹窗**

在 `frontend/src/views/YuqueView.vue`：
1. 删模板里 `<!-- 导入进度 -->` 整个 `<el-dialog v-model="progDlg" ...>...</el-dialog>` 块（约 52-66 行）。
2. script 里删这些：`progDlg` ref、`taskStatus` ref、`pollTimer` 变量、`STAGES`/`stageIdx`/`doneCount`、`finishImport` 函数、`onUnmounted` 里的 `clearInterval(pollTimer)`、import 里的 `onUnmounted`（若不再用）。
3. `doImport` 改为提交即返回（删 pollTimer/pollTask，改用 watch）：
```typescript
async function doImport() {
  importing.value = true
  const docs = checkItems.value.filter(it => it._import && it.aid).map(it => {
    const file = selected.value.find(k => k.endsWith('|' + it.slug))?.split('|')[0] || ''
    return { file, slug: it.slug, aid: it.aid }
  })
  try {
    const r = await importYuque(docs)
    trackTask(r.task_id, 'yuque_import', `${r.count} 篇`)
    checkDlg.value = false          // 关闭预检弹窗，不阻塞
    ElMessage.success('已提交导入，进度见右侧任务面板')
    selected.value = []
  } catch (e: any) { ElMessage.error('导入失败：' + (e.message || e)) }
  finally { importing.value = false }
}
```
4. 加 watch 监听 yuque_import done 刷新 scan（替代原 pollTimer done 里的 loadScan）。在 script 顶部 import 加 `watch`，并在 `onMounted(loadScan)` 后加：
```typescript
import { ref, computed, onMounted, watch } from 'vue'
// ...（其余 import 不变）
watch(() => tasks.items.find(t => t.kind === 'yuque_import' && t.status === 'done'),
  (doneItem, prev) => {
    // done 状态从无→有（或换 task_id）时刷新 scan
    if (doneItem && (!prev || prev.task_id !== doneItem.task_id)) {
      loadScan()
    }
  })
```
（`tasks` 来自 `useTasks()`，已有 import。`pollTask` 若不再用则从 import 删除。）

- [ ] **Step 3: build 验证**

Run: `cd frontend && npm run build`
Expected: build PASS（vue-tsc：无未用 import、无引用已删变量；TaskDrawer 挂载、YuqueView 去阻塞后类型正确）

- [ ] **Step 4: Commit**

```bash
git add frontend/src/App.vue frontend/src/views/YuqueView.vue
git commit -m "feat(yuque-drawer): App 全局挂载 TaskDrawer + YuqueView 去阻塞弹窗

- App.vue 全局挂载 TaskDrawer（右上角按钮+右侧抽屉常驻）
- YuqueView 删阻塞进度 el-dialog + pollTimer，doImport 提交即返回
- watch tasks.items yuque_import done → loadScan 刷新（跨页时回页 onMounted scan 已最新）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 4: 端到端验证 + push

**Files:** 无（验证 + push）

- [ ] **Step 1: 全量 build + 后端测试回归**

Run: `cd frontend && npm run build`
Expected: build PASS

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_api.py test_yuque_ingest.py test_arxiv_title_match.py -q`
Expected: 全 PASS（前端改动不影响后端，确认无回归）

- [ ] **Step 2: 手动 e2e（浏览器，subagent 跑不了，需你或我启动服务后验证）**

```
后端: cd paper_agent && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m uvicorn backend.main:app --port 8001
前端: cd frontend && npm run dev
```
浏览器 http://localhost:5173 → 「语雀导入」→ 勾选 → 预检 → 确认导入：
1. 预检弹窗关闭，右上角出现 📋 按钮（进行中角标），点开右侧抽屉看 el-steps 进度
2. 导入进行中跳转 /papers → 右上角按钮仍在，展开抽屉进度继续更新（跨页保留）
3. 回 /yuque → 已导入项刷新（变禁用 + 重新导入按钮）；右上角按钮角标消失，抽屉可看入库清单
Expected: 不阻塞、跨页进度保留、抽屉可折叠、三类任务统一显示。

- [ ] **Step 3: push develop-yuque-import（Clash 代理需开）**

```bash
git push origin develop-yuque-import
```

---

## Self-Review

- §2.2 TaskProgress 加 yuque_import 阶段+清单 → Task 1 ✅
- §2.2 TaskDrawer 右上角按钮+el-drawer → Task 2 ✅
- §2.2 App.vue 挂载 → Task 3 Step 1 ✅
- §2.2 YuqueView 去阻塞 + watch done 刷新 → Task 3 Step 2 ✅
- §2.3 数据流（trackTask→store 轮询→TaskDrawer 渲染→done 刷新）→ Task 1/2/3 ✅
- §3 决策1 跨页复用 store → 不改 stores/tasks，Task 3 用现有 trackTask ✅
- §3 决策3 抽屉可折叠 → Task 2 el-drawer v-model ✅
- §3 决策5 watch 精确监听 done → Task 3 watch `find(done)` 避免频繁 loadScan ✅
- §5 风险（与页面内 TaskProgress 重复）→ 不移除页面内嵌入，抽屉补充 ✅
- §6 不做（自动展开/移除页面内/持久化）→ Task 2 不自动展开、不动 PapersView/ArxivView ✅

无 placeholder；类型一致（`trackTask('yuque_import',...)`、`TaskProgress kinds[]`、`TaskStatus.results[].paper_id/skipped/reason` 全程一致）。
