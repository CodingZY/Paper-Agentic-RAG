# paper_agent 前端美化 + 首页 + 方法札记 · 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 paper_agent 前端从 Element Plus 默认壳升级为"科研小世界·私人"风格的研究者工作台：加首页、双主题样式系统、方法札记模块（含后端），并把 6 个内页统一重涂。

**Architecture:** 新建 `styles/theme.css`（CSS 变量双主题）+ `stores/theme.ts`（时辰自动 + 手动覆盖）驱动全局，Element Plus 通过 `--el-*` 变量映射跟随。首页 `HomeView.vue` 组合公共组件展示身份/入口/札记橱窗/动态。方法札记后端 `api/notes.py` 镜像现有 `outputs.py`（文件系统 + md front-matter，零新 DB 表），前端 `NotesView.vue` 为独立库页，首页橱窗与论文详情双向关联。

**Tech Stack:** Vue 3 (setup) · Vite 5 · TS · Element Plus 2.7 · ECharts 5 · marked · FastAPI（后端）· pytest（后端测试）

## Global Constraints

- 调性主线：科研小世界·私人（温暖、私密）
- 双主题：白天=苔藓花园（暖白`#F5F4EC`/苔藓绿`#5E7B4F`/墨绿`#2F3A30`），夜里=暮色书架（暖墨黑`#221E1A`/琥珀金`#D9A65A`/奶白`#EFE6D6`）
- 主题切换：6:00–18:00 白天、其余夜里，自动；顶栏 ☀️/🌙 手动覆盖存 localStorage
- 字体：正文无衬线（Inter / 思源黑体），宣言与标题衬线（Lora / 思源宋体）
- 首页内容（非占位）：署名"我的科研小世界"；标签 `开放词汇目标检测`·`Agent`·`待探索…`；宣言三行「做你想做的，直到被阻止。」「人生是一场消除模糊的比赛。」「一流的生活不是富有，而是觉知。」
- 方法札记：md 文件 + front-matter（title/tag/trigger_paper_id?/created），存 `notes/` 目录
- 不引入 Tailwind/其他 UI 框架；札记不做富文本；不做多用户/SSR
- 前端无测试框架（现状无 .test/.spec 文件），前端验收靠 `npm run build`（vue-tsc 类型检查）+ 人工走查；后端用 pytest
- 现处 git 分支 `develop-yuque-import`，独立仓；commit 前缀沿用 `feat:`/`style:`/`docs:`

## File Structure

**新建（前端）：**
- `frontend/src/styles/theme.css` — 双主题 CSS 变量 + Element Plus `--el-*` 映射
- `frontend/src/styles/base.css` — reset、字体、`.md-body`、公共类（卡片/chip/标签抬头）
- `frontend/src/stores/theme.ts` — 主题模式（auto/day/night）+ effective 计算 + 时辰监听
- `frontend/src/components/ThemeToggle.vue` — ☀️/🌙 切换按钮
- `frontend/src/components/PageShell.vue` — 页面外壳（标题+副标+操作区 slot）
- `frontend/src/components/WorldEntrance.vue` — 首页世界入口卡
- `frontend/src/components/StatCard.vue` — 数字卡
- `frontend/src/components/NoteCard.vue` — 札记卡（橱窗与库页共用）
- `frontend/src/components/CreedBlock.vue` — 宣言三行
- `frontend/src/views/HomeView.vue` — 首页
- `frontend/src/views/NotesView.vue` — 方法札记独立库页
- `frontend/src/api/notes.ts` — 札记 API 客户端

**新建（后端）：**
- `backend/api/notes.py` — 札记 CRUD（镜像 outputs.py + front-matter）
- `backend/tests/test_notes.py` — 札记 API 测试

**修改（前端）：**
- `frontend/index.html` — 加 Google Fonts（Inter + Lora）
- `frontend/src/main.ts` — 引入 theme.css/base.css；theme store init
- `frontend/src/App.vue` — 顶栏重涂 + 主题切换挂载 + 加导航项
- `frontend/src/router/index.ts` — 加 `/home`、`/notes` 路由
- `frontend/src/views/PapersView.vue` — 重涂 + 详情抽屉加"相关札记"
- `frontend/src/views/ArxivView.vue` — 重涂
- `frontend/src/views/YuqueView.vue` — 重涂
- `frontend/src/views/ChatView.vue` — 重涂 + 问答历史存 localStorage
- `frontend/src/views/GraphView.vue` — 重涂 + ECharts 主题跟随
- `frontend/src/views/OutputsView.vue` — 重涂

**修改（后端）：**
- `backend/config.py` — 加 `notes_dir` 配置
- `backend/main.py` — 注册 notes 路由
- `.gitignore` — 加 `notes/`

---

### Task 1: 双主题样式系统（CSS 变量 + Element Plus 映射）

**Files:**
- Create: `frontend/src/styles/theme.css`
- Create: `frontend/src/styles/base.css`
- Modify: `frontend/src/main.ts`
- Modify: `frontend/index.html`

**Interfaces:**
- Produces: 全局 CSS 变量 `--bg --surface --surface-2 --ink --ink-2 --muted --accent --accent-ink --border --border-dash --radius-card --radius-sm --shadow --font-sans --font-serif --danger`；`document.documentElement.dataset.theme` 由 theme store 驱动（Task 2）

- [ ] **Step 1: 写 theme.css（双主题变量 + Element Plus 映射）**

Create `frontend/src/styles/theme.css`:

```css
/* 双主题 token —— 苔藓花园(白天) / 暮色书架(夜里) */
:root[data-theme="day"] {
  --bg: #F5F4EC;
  --surface: #FBFCF6;
  --surface-2: #ECEFE4;
  --ink: #2F3A30;
  --ink-2: #5A5F50;
  --muted: #7A8678;
  --accent: #5E7B4F;
  --accent-ink: #3F5238;
  --border: #DCE3D2;
  --border-dash: #CDD6BF;
  --danger: #B8602F;
  --shadow: 0 6px 22px rgba(0, 0, 0, 0.10);
  /* Element Plus 映射 */
  --el-color-primary: #5E7B4F;
  --el-color-primary-light-3: #7E9B6F;
  --el-color-primary-light-5: #9EB58F;
  --el-color-primary-light-7: #BECFAF;
  --el-color-primary-light-8: #CEDFBE;
  --el-color-primary-light-9: #EEF2E4;
  --el-color-primary-dark-2: #4A633F;
  --el-bg-color: #FBFCF6;
  --el-bg-color-page: #F5F4EC;
  --el-bg-color-overlay: #FBFCF6;
  --el-text-color-primary: #2F3A30;
  --el-text-color-regular: #5A5F50;
  --el-text-color-secondary: #7A8678;
  --el-text-color-placeholder: #A8AE9E;
  --el-border-color: #DCE3D2;
  --el-border-color-light: #E4E9DA;
  --el-border-color-lighter: #ECEFDF;
  --el-border-color-extra-light: #F0F3E5;
  --el-fill-color: #ECEFE4;
  --el-fill-color-light: #F0F3E5;
  --el-fill-color-blank: #FBFCF6;
  --el-mask-color: rgba(47, 58, 48, 0.5);
}

:root[data-theme="night"] {
  --bg: #221E1A;
  --surface: #2C2722;
  --surface-2: #2C2722;
  --ink: #EFE6D6;
  --ink-2: #C9BDA6;
  --muted: #A89C86;
  --accent: #D9A65A;
  --accent-ink: #221E1A;
  --border: #3A332B;
  --border-dash: #4A4137;
  --danger: #E0925A;
  --shadow: 0 6px 22px rgba(0, 0, 0, 0.45);
  --el-color-primary: #D9A65A;
  --el-color-primary-light-3: #E2B77C;
  --el-color-primary-light-5: #E9C89D;
  --el-color-primary-light-7: #F0D9BE;
  --el-color-primary-light-8: #F4E2CF;
  --el-color-primary-light-9: #2C2722;
  --el-color-primary-dark-2: #B8884A;
  --el-bg-color: #2C2722;
  --el-bg-color-page: #221E1A;
  --el-bg-color-overlay: #2C2722;
  --el-text-color-primary: #EFE6D6;
  --el-text-color-regular: #C9BDA6;
  --el-text-color-secondary: #A89C86;
  --el-text-color-placeholder: #7A6E5A;
  --el-border-color: #3A332B;
  --el-border-color-light: #3A332B;
  --el-border-color-lighter: #332E27;
  --el-border-color-extra-light: #2C2722;
  --el-fill-color: #2C2722;
  --el-fill-color-light: #332E27;
  --el-fill-color-blank: #2C2722;
  --el-mask-color: rgba(0, 0, 0, 0.6);
}

:root {
  --radius-card: 10px;
  --radius-sm: 6px;
  --radius-pill: 99px;
  --font-sans: 'Inter', '思源黑体', 'Noto Sans SC', system-ui, -apple-system, sans-serif;
  --font-serif: 'Lora', '思源宋体', 'Noto Serif SC', Georgia, 'Times New Roman', serif;
}
```

- [ ] **Step 2: 写 base.css（reset + 字体 + 公共类）**

Create `frontend/src/styles/base.css`:

```css
html, body, #app { margin: 0; height: 100%; }
body {
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-sans);
  font-size: 14px;
  line-height: 1.7;
  transition: background-color 0.25s ease, color 0.25s ease;
}
h1, h2, h3, h4 { color: var(--ink); font-weight: 700; }

/* 公共：卡片 */
.pa-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow);
}
/* 公共：区块抬头 */
.pa-kicker {
  font-size: 10px;
  letter-spacing: 3px;
  text-transform: uppercase;
  color: var(--accent);
  font-weight: 700;
}
/* 公共：chip */
.pa-chip {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  background: var(--surface-2);
  color: var(--accent-ink);
  border: 1px solid var(--border);
}
.pa-chip.muted {
  background: transparent;
  border-style: dashed;
  color: var(--muted);
}
/* 宣言 */
.pa-creed { font-family: var(--font-serif); }
/* 区块标题衬线 */
.pa-title-serif { font-family: var(--font-serif); }

/* markdown 正文（问答/札记预览复用） */
.md-body { color: var(--ink); line-height: 1.7; }
.md-body :deep(h1), .md-body :deep(h2) { font-family: var(--font-serif); margin: 12px 0 8px; }
.md-body :deep(p) { margin: 6px 0; }
.md-body :deep(code) { background: var(--surface-2); padding: 1px 4px; border-radius: 3px; font-size: 13px; }
.md-body :deep(pre) { background: var(--surface-2); padding: 8px; border-radius: var(--radius-sm); overflow: auto; }
.md-body :deep(table) { border-collapse: collapse; }
.md-body :deep(td), .md-body :deep(th) { border: 1px solid var(--border); padding: 4px 8px; }

/* Element Plus 表格/抽屉细节跟随 */
.el-table { background: var(--surface) !important; }
.el-table tr, .el-table th.el-table__cell { background: var(--surface) !important; }
.el-table--border, .el-table--border .el-table__cell { border-color: var(--border) !important; }
.el-drawer { background: var(--surface) !important; }
.el-drawer__header { color: var(--ink) !important; }
```

- [ ] **Step 3: index.html 加 Google Fonts**

Replace `<title>...` 行后、`</head>` 前插入（Modify `frontend/index.html`），最终 head 为：

```html
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>我的科研小世界</title>
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=Lora:ital,wght@0,400;0,600;1,400&display=swap" rel="stylesheet" />
  </head>
```

- [ ] **Step 4: main.ts 引入样式**

Modify `frontend/src/main.ts`，在 `import 'element-plus/dist/index.css'` 之后加两行：

```ts
import 'element-plus/dist/index.css'
import './styles/theme.css'
import './styles/base.css'
```

- [ ] **Step 5: 类型检查 + 构建**

Run: `cd frontend && npm run build`
Expected: vue-tsc 与 vite build 均通过（无类型错误；运行时主题未接但样式已生效）

- [ ] **Step 6: Commit**

```bash
git add frontend/src/styles/ frontend/src/main.ts frontend/index.html
git commit -m "style(theme): 双主题 CSS 变量系统 + 字体加载"
```

---

### Task 2: 主题 store + ThemeToggle 切换组件

**Files:**
- Create: `frontend/src/stores/theme.ts`
- Create: `frontend/src/components/ThemeToggle.vue`

**Interfaces:**
- Produces: `useTheme()` → `{ mode, effective, setOverride }`；`mode`∈`'auto'|'day'|'night'`；`effective`∈`'day'|'night'`；副作用：写 `document.documentElement.dataset.theme`
- Consumes: 无

- [ ] **Step 1: 写 theme store**

Create `frontend/src/stores/theme.ts`:

```ts
// 主题：auto 按时辰自动（6:00-18:00 白天，其余夜里）；day/night 为手动覆盖，存 localStorage。
import { ref, computed, watch } from 'vue'

type Mode = 'auto' | 'day' | 'night'
type Eff = 'day' | 'night'

const LS_KEY = 'pa:theme:override'
const DAY_START = 6
const DAY_END = 18

const mode = ref<Mode>(localStorage.getItem(LS_KEY) as Mode || 'auto')
let timer: number | undefined

function hourNow(): number {
  // 直接 new Date() —— 浏览器侧无限制（脚本限制只在 workflow 里）
  return new Date().getHours()
}
function effByClock(): Eff {
  const h = hourNow()
  return h >= DAY_START && h < DAY_END ? 'day' : 'night'
}

const effective = computed<Eff>(() => {
  if (mode.value === 'auto') return effByClock()
  return mode.value
})

function apply() {
  document.documentElement.dataset.theme = effective.value
}

function setOverride(m: Mode) {
  mode.value = m
  localStorage.setItem(LS_KEY, m)
}

function scheduleNextCross() {
  // 每 10 分钟轮询一次时辰跨越（简单可靠）
  if (timer) window.clearInterval(timer)
  timer = window.setInterval(() => {
    if (mode.value === 'auto') apply()
  }, 10 * 60 * 1000)
}

export function useTheme() {
  return { mode, effective, setOverride }
}

export function initTheme() {
  apply()
  watch(effective, apply)
  scheduleNextCross()
}
```

- [ ] **Step 2: 写 ThemeToggle 组件**

Create `frontend/src/components/ThemeToggle.vue`:

```vue
<script setup lang="ts">
import { useTheme } from '../stores/theme'
const { mode, effective, setOverride } = useTheme()
function toggle() {
  // 在三态间切：auto → 强制当前反色 → 回 auto
  if (mode.value === 'auto') setOverride(effective.value === 'day' ? 'night' : 'day')
  else setOverride('auto')
}
</script>

<template>
  <el-tooltip :content="mode === 'auto' ? '按时辰自动（点击固定）' : `已固定${effective === 'day' ? '白天' : '夜里'}（点击恢复自动）`" placement="bottom">
    <el-button text @click="toggle" style="font-size: 16px; padding: 4px 8px">
      {{ effective === 'day' ? '☀️' : '🌙' }}
    </el-button>
  </el-tooltip>
</template>
```

- [ ] **Step 3: 类型检查**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add frontend/src/stores/theme.ts frontend/src/components/ThemeToggle.vue
git commit -m "feat(theme): 主题 store(auto/手动覆盖) + ThemeToggle"
```

---

### Task 3: 顶栏重涂 + 主题切换挂载（App.vue）

**Files:**
- Modify: `frontend/src/App.vue`

**Interfaces:**
- Consumes: `initTheme()` from `stores/theme.ts`、`ThemeToggle`
- Produces: 统一的顶栏导航（含主题切换；首页/方法札记导航项的路由需 Task 4 先建路由，此处先留链接，路由在 Task 4 接）

- [ ] **Step 1: 重写 App.vue**

Replace entire `frontend/src/App.vue`:

```vue
<script setup lang="ts">
// 顶层布局壳：导航 + 路由出口 + 主题切换
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { initTheme } from './stores/theme'
import ThemeToggle from './components/ThemeToggle.vue'
import TaskDrawer from './components/TaskDrawer.vue'
const route = useRoute()
onMounted(initTheme)
</script>

<template>
  <el-container style="height: 100vh">
    <el-header class="topbar">
      <span class="brand">🌱 我的科研小世界</span>
      <el-tag class="brand-tag" effect="plain">个人研究助手</el-tag>
      <el-divider direction="vertical" />
      <router-link to="/home" class="nav" :class="{ active: route.path === '/home' }">首页</router-link>
      <router-link to="/papers" class="nav" :class="{ active: route.path.startsWith('/papers') }">📚 论文库</router-link>
      <router-link to="/arxiv" class="nav" :class="{ active: route.path.startsWith('/arxiv') }">🔍 arxiv</router-link>
      <router-link to="/yuque" class="nav" :class="{ active: route.path.startsWith('/yuque') }">📥 语雀</router-link>
      <router-link to="/chat" class="nav" :class="{ active: route.path.startsWith('/chat') }">💬 问答</router-link>
      <router-link to="/graph" class="nav" :class="{ active: route.path.startsWith('/graph') }">🕸️ 图谱</router-link>
      <router-link to="/notes" class="nav" :class="{ active: route.path.startsWith('/notes') }">💡 方法札记</router-link>
      <router-link to="/outputs" class="nav" :class="{ active: route.path.startsWith('/outputs') }">📄 文档</router-link>
      <span style="margin-left: auto; display: flex; align-items: center; gap: 10px">
        <ThemeToggle />
        <a href="http://localhost:8001/docs" target="_blank" class="nav">API 文档</a>
      </span>
    </el-header>
    <el-main style="padding: 0; background: var(--bg)">
      <router-view />
    </el-main>
    <TaskDrawer />
  </el-container>
</template>

<style scoped>
.topbar {
  display: flex;
  align-items: center;
  gap: 14px;
  border-bottom: 1px solid var(--border);
  background: var(--surface-2) !important;
}
.brand { font-family: var(--font-serif); font-weight: 700; font-size: 18px; color: var(--ink); }
.brand-tag { color: var(--accent) !important; border-color: var(--border) !important; }
.nav { text-decoration: none; color: var(--muted); font-size: 14px; padding: 4px 8px; border-radius: var(--radius-sm); transition: color 0.15s, background 0.15s; }
.nav:hover { color: var(--accent); }
.nav.active { color: var(--accent); background: var(--surface); font-weight: 600; }
</style>
```

- [ ] **Step 2: 类型检查**

Run: `cd frontend && npm run build`
Expected: PASS（`/home`、`/notes` 路由 Task 4 补，此步先因路由不存在 build 可能报错——若 vue-tsc 不校验路由懒加载则 PASS；若报错则先做 Task 4 Step 1 再回来 commit）

- [ ] **Step 3: Commit**

```bash
git add frontend/src/App.vue
git commit -m "style(app): 顶栏重涂 + 主题切换挂载 + 导航加首页/札记项"
```

---

### Task 4: 路由 + 首页（HomeView，先静态数据）

**Files:**
- Modify: `frontend/src/router/index.ts`
- Create: `frontend/src/views/HomeView.vue`
- Create: `frontend/src/components/WorldEntrance.vue`
- Create: `frontend/src/components/StatCard.vue`
- Create: `frontend/src/components/CreedBlock.vue`
- Create: `frontend/src/components/NoteCard.vue`

**Interfaces:**
- Consumes: `useTheme()` 间接（已挂全局）；Task 8 的 `fetchNotes({limit})`、Task 7 的 chat hist localStorage、`/api/papers`、`/api/graph` —— 本任务先用静态/真实 count 占位，札记橱窗先静态 3 条，后续任务接真数据
- Produces: `/home` 与 `/notes` 路由；公共组件 `WorldEntrance/StatCard/CreedBlock/NoteCard`

- [ ] **Step 1: 加路由**

Replace `frontend/src/router/index.ts` routes array：

```ts
  routes: [
    { path: '/', redirect: '/home' },
    { path: '/home', name: 'home', component: () => import('../views/HomeView.vue') },
    { path: '/notes', name: 'notes', component: () => import('../views/NotesView.vue') },
    { path: '/papers', name: 'papers', component: () => import('../views/PapersView.vue') },
    { path: '/arxiv', name: 'arxiv', component: () => import('../views/ArxivView.vue') },
    { path: '/yuque', name: 'yuque', component: () => import('../views/YuqueView.vue') },
    { path: '/chat', name: 'chat', component: () => import('../views/ChatView.vue') },
    { path: '/graph', name: 'graph', component: () => import('../views/GraphView.vue') },
    { path: '/outputs', name: 'outputs', component: () => import('../views/OutputsView.vue') },
  ],
```

- [ ] **Step 2: 写 WorldEntrance 组件**

Create `frontend/src/components/WorldEntrance.vue`:

```vue
<script setup lang="ts">
defineProps<{ ico: string; name: string; sub?: string; to: string; isNew?: boolean }>()
</script>

<template>
  <router-link :to="to" class="ent pa-card" :class="{ new: isNew }">
    <div class="ico">{{ ico }}</div>
    <div class="nm">{{ name }}</div>
    <div class="sub" v-if="sub">{{ sub }}</div>
  </router-link>
</template>

<style scoped>
.ent {
  display: block;
  text-decoration: none;
  padding: 14px 6px;
  text-align: center;
  transition: transform 0.15s, box-shadow 0.15s;
}
.ent:hover { transform: translateY(-2px); }
.ent.new { border-style: dashed; border-color: var(--accent); background: var(--surface-2); }
.ico { font-size: 22px; }
.nm { font-size: 12px; color: var(--ink); margin-top: 4px; font-weight: 600; }
.sub { font-size: 9px; color: var(--muted); margin-top: 2px; }
</style>
```

- [ ] **Step 3: 写 StatCard 组件**

Create `frontend/src/components/StatCard.vue`:

```vue
<script setup lang="ts">
defineProps<{ n: string | number; l: string }>()
</script>

<template>
  <div class="stat pa-card">
    <div class="n">{{ n }}</div>
    <div class="l">{{ l }}</div>
  </div>
</template>

<style scoped>
.stat { padding: 12px; text-align: center; }
.n { font-size: 22px; font-weight: 800; color: var(--accent); }
.l { font-size: 9px; color: var(--muted); letter-spacing: 1px; margin-top: 2px; }
</style>
```

- [ ] **Step 4: 写 CreedBlock 组件**

Create `frontend/src/components/CreedBlock.vue`:

```vue
<script setup lang="ts">
const lines = [
  '做你想做的，直到被阻止。',
  '人生是一场消除模糊的比赛。',
  '一流的生活不是富有，而是觉知。',
]
</script>

<template>
  <div class="creed pa-creed">
    <div v-for="(l, i) in lines" :key="i" class="line">{{ l }}</div>
  </div>
</template>

<style scoped>
.creed { max-width: 520px; margin: 0 auto; }
.line { font-size: 16px; color: var(--accent-ink); line-height: 1.9; font-style: italic; }
.line + .line { border-top: 1px dashed var(--border-dash); padding-top: 8px; margin-top: 8px; }
</style>
```

- [ ] **Step 5: 写 NoteCard 组件（橱窗与库页共用）**

Create `frontend/src/components/NoteCard.vue`:

```vue
<script setup lang="ts">
import type { Note } from '../api/notes'
defineProps<{ note: Note }>()
defineEmits<{ (e: 'open', name: string): void }>()
</script>

<template>
  <div class="method pa-card" @click="$emit('open', note.name)">
    <div class="tag pa-kicker">{{ note.tag }}</div>
    <h4 class="pa-title-serif">{{ note.title }}</h4>
    <p>{{ note.preview }}</p>
    <div class="foot" v-if="note.trigger_title">触发：{{ note.trigger_title }} · {{ note.created }}</div>
    <div class="foot" v-else>{{ note.created }}</div>
  </div>
</template>

<style scoped>
.method { padding: 14px; cursor: pointer; transition: transform 0.15s; }
.method:hover { transform: translateY(-2px); }
.tag { margin-bottom: 4px; }
h4 { margin: 4px 0 6px; font-size: 13px; }
p { font-size: 11px; color: var(--ink-2); line-height: 1.6; margin: 0; }
.foot { font-size: 9px; color: var(--muted); margin-top: 8px; }
</style>
```

- [ ] **Step 6: 写 HomeView（静态数据版，真数据接在后续任务）**

Create `frontend/src/views/HomeView.vue`:

```vue
<script setup lang="ts">
// 首页：英雄区 + 世界入口 + 方法札记橱窗 + 最近动态
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import CreedBlock from '../components/CreedBlock.vue'
import WorldEntrance from '../components/WorldEntrance.vue'
import StatCard from '../components/StatCard.vue'
import NoteCard from '../components/NoteCard.vue'
import { fetchNotes, type Note } from '../api/notes'
import { fetchPapers, type Paper } from '../api/papers'
import { getJson } from '../api/client'

const router = useRouter()
const papers = ref<Paper[]>([])
const graphNodes = ref<number | null>(null)
const notes = ref<Note[]>([])
const recentQA = ref<{ q: string; a: string }[]>([])

function go(name: string) { router.push(`/notes?open=${encodeURIComponent(name)}`) }

onMounted(async () => {
  try { papers.value = (await fetchPapers()).papers } catch (e: any) { ElMessage.error('论文加载失败') }
  try { graphNodes.value = (await getJson<{ count: { nodes: number } }>('/api/graph')).count.nodes } catch { /* 静默 */ }
  try { notes.value = (await fetchNotes({ limit: 3 })).notes } catch { /* 札记后端未就绪时空 */ }
  try {
    const raw = localStorage.getItem('pa:chat:hist')
    if (raw) recentQA.value = JSON.parse(raw).slice(-2).reverse()
  } catch { /* 静默 */ }
})

const recentPapers = () => papers.value.slice(0, 3)
const fmtDate = (d: string) => (d || '').slice(5) || '—'
</script>

<template>
  <div class="home">
    <!-- 英雄区 -->
    <section class="hero">
      <div class="pa-kicker">学 习 宣 言</div>
      <h1 class="pa-title-serif name">我的科研小世界</h1>
      <CreedBlock />
      <div class="chips">
        <span class="pa-chip">开放词汇目标检测</span>
        <span class="pa-chip">Agent</span>
        <span class="pa-chip muted">待探索…</span>
      </div>
    </section>

    <!-- 世界入口 -->
    <div class="sec-label">— 我的小世界入口 —</div>
    <div class="world">
      <WorldEntrance ico="📚" name="论文库" :sub="`${papers.length} 篇`" to="/papers" />
      <WorldEntrance ico="🔍" name="arxiv" sub="补检" to="/arxiv" />
      <WorldEntrance ico="📥" name="语雀" sub="导入" to="/yuque" />
      <WorldEntrance ico="💬" name="问答" sub="问答" to="/chat" />
      <WorldEntrance ico="🕸️" name="图谱" :sub="graphNodes != null ? `${graphNodes}` : '—'" to="/graph" />
      <WorldEntrance ico="📄" name="文档" sub="存档" to="/outputs" />
      <WorldEntrance ico="💡" name="方法札记" :sub="`${notes.length}`" to="/notes" isNew />
    </div>

    <!-- 方法札记橱窗 -->
    <section class="section">
      <div class="pa-kicker">💡 我的方法札记 · 近期</div>
      <div class="method-grid" v-if="notes.length">
        <NoteCard v-for="n in notes" :key="n.name" :note="n" @open="go" />
      </div>
      <div v-else class="empty" @click="router.push('/notes')">还没开始记，去写第一条 →</div>
    </section>

    <!-- 最近动态 -->
    <section class="section dash">
      <div class="pa-kicker">最近动态</div>
      <div class="stats">
        <StatCard :n="papers.length" l="论文在库" />
        <StatCard :n="graphNodes ?? '—'" l="图谱节点" />
        <StatCard :n="notes.length" l="方法札记" />
      </div>
      <div class="cols">
        <div class="panel pa-card">
          <h4 class="pa-title-serif">最近入库</h4>
          <div class="row" v-for="p in recentPapers()" :key="p.id">
            <span>{{ p.title }}</span><span class="m">{{ fmtDate(p.year as any) }}</span>
          </div>
          <div v-if="!recentPapers().length" class="row muted">—</div>
        </div>
        <div class="panel pa-card">
          <h4 class="pa-title-serif">最近问答</h4>
          <div class="qa" v-for="(h, i) in recentQA" :key="i"><span class="q">Q：</span>{{ h.q }}</div>
          <div v-if="!recentQA.length" class="row muted">还没有问答</div>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.home { max-width: 1100px; margin: 0 auto; padding: 24px 20px 40px; }
.hero { text-align: center; padding: 30px 20px 24px; position: relative; }
.hero::before { content: ""; position: absolute; inset: 0; background: radial-gradient(ellipse at 50% 0%, color-mix(in srgb, var(--accent) 12%, transparent), transparent 60%); pointer-events: none; }
.name { font-size: 28px; margin: 8px 0 14px; letter-spacing: 1px; }
.chips { display: flex; gap: 6px; justify-content: center; flex-wrap: wrap; margin-top: 16px; }
.sec-label { font-size: 10px; letter-spacing: 3px; color: var(--muted); text-transform: uppercase; text-align: center; margin: 4px 0 12px; }
.world { display: grid; grid-template-columns: repeat(7, 1fr); gap: 10px; margin-bottom: 28px; }
@media (max-width: 900px) { .world { grid-template-columns: repeat(3, 1fr); } }
.section { margin-top: 28px; }
.method-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-top: 12px; }
@media (max-width: 900px) { .method-grid { grid-template-columns: 1fr; } }
.empty { color: var(--muted); font-size: 13px; cursor: pointer; padding: 20px; text-align: center; border: 1px dashed var(--border-dash); border-radius: var(--radius-card); }
.dash { margin-top: 36px; }
.stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 12px 0 14px; }
.cols { display: grid; grid-template-columns: 1.4fr 1fr; gap: 14px; }
.panel { padding: 12px; }
.panel h4 { margin: 0 0 6px; font-size: 13px; }
.row { display: flex; justify-content: space-between; font-size: 12px; padding: 4px 0; border-bottom: 1px dotted var(--border-dash); color: var(--ink); }
.row .m { color: var(--muted); }
.muted { color: var(--muted); }
.qa { font-size: 12px; color: var(--ink); padding: 4px 0; border-bottom: 1px dotted var(--border-dash); }
.qa .q { color: var(--accent); }
</style>
```

- [ ] **Step 7: 类型检查（此时 `NotesView.vue` 与 `api/notes.ts` 尚不存在，会报错——先建空壳让 build 过）**

Create `frontend/src/api/notes.ts`（占位，Task 6 细化）：

```ts
import { getJson, postJson, delJson } from './client'

export type NoteTag = '方法' | '心得' | '复现' | '灵感'
export interface Note {
  name: string; title: string; tag: string;
  trigger_paper_id?: number; trigger_title?: string;
  created: string; preview: string;
}
export interface NoteDetail extends Note { content: string }

export const fetchNotes = (q?: { limit?: number }) =>
  getJson<{ notes: Note[]; count: number }>('/api/notes' + (q?.limit ? `?limit=${q.limit}` : ''))
export const fetchNote = (name: string) => getJson<NoteDetail>(`/api/notes/${encodeURIComponent(name)}`)
export const saveNote = (body: { title: string; tag: string; content: string; trigger_paper_id?: number }) =>
  postJson<{ name: string }>('/api/notes', body)
export const deleteNote = (name: string) => delJson<{ deleted: boolean }>(`/api/notes/${encodeURIComponent(name)}`)
```

Create `frontend/src/views/NotesView.vue`（占位，Task 6 细化）：

```vue
<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { fetchNotes, type Note } from '../api/notes'
const route = useRoute()
const notes = ref<Note[]>([])
onMounted(async () => { notes.value = (await fetchNotes()).notes })
</script>
<template>
  <div style="padding: 24px">
    <h3 class="pa-title-serif">💡 方法札记</h3>
    <div v-for="n in notes" :key="n.name">{{ n.title }}</div>
  </div>
</template>
```

- [ ] **Step 8: 构建**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 9: Commit**

```bash
git add frontend/src/router/index.ts frontend/src/views/HomeView.vue frontend/src/views/NotesView.vue frontend/src/api/notes.ts frontend/src/components/WorldEntrance.vue frontend/src/components/StatCard.vue frontend/src/components/CreedBlock.vue frontend/src/components/NoteCard.vue
git commit -m "feat(home): 首页骨架(英雄/入口/橱窗/动态) + 公共组件 + 路由"
```

---

### Task 5: 方法札记后端（api/notes.py + 配置 + 注册）

**Files:**
- Modify: `backend/config.py:28-70,82-112`
- Create: `backend/api/notes.py`
- Modify: `backend/main.py`（加 include_router）
- Modify: `.gitignore`
- Test: `backend/tests/test_notes.py`

**Interfaces:**
- Consumes: `settings`（新增 `notes_dir`）、`mysql.get_paper(pid)`（已存在，返回 `SELECT *` 含 `title`，用于札记关联标题）
- Produces: `GET /api/notes[?limit]` → `{notes:[{name,title,tag,trigger_paper_id?,trigger_title?,created,preview}], count}`；`GET /api/notes/{name}` → `{name,title,tag,trigger_paper_id?,created,content}`；`POST /api/notes` `{title,tag,trigger_paper_id?,content}` → `{name}`；`DELETE /api/notes/{name}` → `{deleted,name}`

- [ ] **Step 1: 写失败的测试**

Create `backend/tests/test_notes.py`:

```python
# -*- coding: utf-8 -*-
"""方法札记 API 测试：文件系统 + front-matter。用 tmp 覆盖 notes_dir。"""
import time
import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app


@pytest.fixture
def notes_dir(tmp_path, monkeypatch):
    d = tmp_path / "notes"
    d.mkdir()
    monkeypatch.setattr(config.settings, "notes_dir", d)
    return d


@pytest.fixture
def client():
    return TestClient(app)


def test_list_empty(notes_dir, client):
    r = client.get("/api/notes")
    assert r.status_code == 200
    assert r.json() == {"notes": [], "count": 0}


def test_save_and_list(notes_dir, client):
    r = client.post("/api/notes", json={
        "title": "消除模糊三步法",
        "tag": "方法",
        "content": "先定位、再锚定、最后复述。",
    })
    assert r.status_code == 200
    name = r.json()["name"]
    assert name.endswith(".md")

    r = client.get("/api/notes")
    notes = r.json()["notes"]
    assert len(notes) == 1
    assert notes[0]["title"] == "消除模糊三步法"
    assert notes[0]["tag"] == "方法"
    assert notes[0]["preview"].startswith("先定位")
    assert notes[0]["created"]  # YYYY-MM-DD


def test_get_detail(notes_dir, client):
    client.post("/api/notes", json={"title": "把论文当人深交", "tag": "心得", "content": "先读 intro。"})
    r = client.get("/api/notes")
    name = r.json()["notes"][0]["name"]
    r = client.get(f"/api/notes/{name}")
    assert r.json()["content"] == "先读 intro。"
    assert r.json()["tag"] == "心得"


def test_delete(notes_dir, client):
    client.post("/api/notes", json={"title": "删我", "tag": "灵感", "content": "x"})
    name = client.get("/api/notes").json()["notes"][0]["name"]
    r = client.delete(f"/api/notes/{name}")
    assert r.json()["deleted"] is True
    assert client.get("/api/notes").json()["count"] == 0


def test_limit(notes_dir, client):
    for i in range(5):
        client.post("/api/notes", json={"title": f"n{i}", "tag": "方法", "content": "c"})
        time.sleep(0.01)
    r = client.get("/api/notes?limit=3")
    assert len(r.json()["notes"]) == 3


def test_safe_name_no_traversal(notes_dir, client):
    r = client.post("/api/notes", json={"title": "../../etc/passwd", "tag": "方法", "content": "x"})
    name = r.json()["name"]
    assert "/" not in name and ".." not in name
```

- [ ] **Step 2: 运行测试，确认失败**

Run: `cd "D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent" && python -m pytest backend/tests/test_notes.py -v`
Expected: FAIL（ImportError / 路由不存在 / `notes_dir` 配置缺失）

- [ ] **Step 3: config 加 notes_dir**

Modify `backend/config.py`：在 `output_dir: Path` 行后加字段（约 line 68 后）：

```python
    output_dir: Path               # 生成的综述/创新/实验设计 md
    notes_dir: Path                # 方法札记 md（front-matter + body）
```

在 `get_settings` 的 `output_dir=root / "output",` 行后加（约 line 111 后）：

```python
        output_dir=root / "output",
        notes_dir=root / "notes",
```

- [ ] **Step 4: 写 api/notes.py**

Create `backend/api/notes.py`:

```python
# -*- coding: utf-8 -*-
"""api/notes.py：方法札记 md 管理（文件系统 + front-matter）。

- GET  /api/notes[?limit]   列 notes/*.md（解析 front-matter，按 created 倒序）
- GET  /api/notes/{name}    单篇 {title,tag,trigger_paper_id?,created,content}
- POST /api/notes           {title,tag,trigger_paper_id?,content} → 写文件
- DELETE /api/notes/{name}

front-matter 字段：title / tag / trigger_paper_id? / created。
trigger_title 通过 trigger_paper_id 查 arxiv_papers.title（复用 mysql）。
"""
import re
import time
from datetime import date
from typing import Any, Dict, List, Optional

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..db import mysql

router = APIRouter(prefix="/api/notes", tags=["notes"])


def _safe_name(title: str) -> str:
    base = (title or "").strip().replace(".md", "")
    base = re.sub(r"[^\w一-鿿\-]+", "_", base)[:80] or "note"
    return base + ".md"


_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def _parse(text: str) -> tuple[Dict[str, Any], str]:
    m = _FM_RE.match(text)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except Exception:
        meta = {}
    return meta, m.group(2)


def _build_front_matter(meta: Dict[str, Any]) -> str:
    return "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n"


def _trigger_title(pid: Optional[int]) -> Optional[str]:
    if not pid:
        return None
    try:
        row = mysql.get_paper(pid)  # 已存在：SELECT * FROM arxiv_papers，含 title
        return row.get("title") if row else None
    except Exception:
        return None


def _preview(body: str) -> str:
    # 取首段非空、去 markdown 标记
    for line in body.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            return s[:80]
    return ""


@router.get("")
def list_notes(limit: int = 0) -> Dict[str, Any]:
    d = settings.notes_dir
    d.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    for p in d.glob("*.md"):
        meta, body = _parse(p.read_text(encoding="utf-8"))
        rows.append({
            "name": p.name,
            "title": meta.get("title", p.stem),
            "tag": meta.get("tag", ""),
            "trigger_paper_id": meta.get("trigger_paper_id"),
            "trigger_title": _trigger_title(meta.get("trigger_paper_id")),
            "created": str(meta.get("created", "")),
            "preview": _preview(body),
        })
    rows.sort(key=lambda r: r["created"], reverse=True)
    if limit > 0:
        rows = rows[:limit]
    return {"notes": rows, "count": len(rows)}


@router.get("/{name}")
def get_note(name: str) -> Dict[str, Any]:
    p = settings.notes_dir / _safe_name(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"札记 {name} 不存在")
    meta, body = _parse(p.read_text(encoding="utf-8"))
    return {
        "name": p.name,
        "title": meta.get("title", p.stem),
        "tag": meta.get("tag", ""),
        "trigger_paper_id": meta.get("trigger_paper_id"),
        "trigger_title": _trigger_title(meta.get("trigger_paper_id")),
        "created": str(meta.get("created", "")),
        "content": body,
    }


class SaveReq(BaseModel):
    title: str
    tag: str
    content: str
    trigger_paper_id: Optional[int] = None


@router.post("")
def save_note(req: SaveReq) -> Dict[str, Any]:
    settings.notes_dir.mkdir(parents=True, exist_ok=True)
    name = _safe_name(req.title)
    p = settings.notes_dir / name
    if p.exists():
        name = f"{p.stem}_{int(time.time())}.md"
        p = settings.notes_dir / name
    meta = {
        "title": req.title,
        "tag": req.tag,
        "trigger_paper_id": req.trigger_paper_id,
        "created": date.today().isoformat(),
    }
    p.write_text(_build_front_matter(meta) + (req.content or ""), encoding="utf-8")
    return {"name": p.name}


@router.delete("/{name}")
def delete_note(name: str) -> Dict[str, Any]:
    p = settings.notes_dir / _safe_name(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"札记 {name} 不存在")
    p.unlink()
    return {"deleted": True, "name": p.name}
```

- [ ] **Step 5: main.py 注册路由**

Modify `backend/main.py`，在 `app.include_router(yuque_api.router)` 后加：

```python
from backend.api import notes as notes_api
app.include_router(notes_api.router)
```

（若文件顶部已有 `from backend.api import ... as yuque_api` 模式，照其风格在同一 import 语句追加 `notes as notes_api`）

- [ ] **Step 6: .gitignore 加 notes/**

Modify `.gitignore`，在 `output/` 相关行附近加：

```
notes/
```

- [ ] **Step 7: 确认 PyYAML 可用**

Run: `cd "D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent" && python -c "import yaml; print('ok')"`
- 已验证 6.0.3 已安装，但 `requirements.txt` 未列；把 `pyyaml` 加到 `requirements.txt` 末尾：
  - 编辑 `requirements.txt`，末尾加一行 `pyyaml`

- [ ] **Step 8: 运行测试，确认通过**

Run: `cd "D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent" && python -m pytest backend/tests/test_notes.py -v`
Expected: 6 个测试全 PASS

- [ ] **Step 9: Commit**

```bash
git add backend/api/notes.py backend/config.py backend/main.py backend/tests/test_notes.py .gitignore requirements.txt
git commit -m "feat(notes): 方法札记后端(文件系统+front-matter) + 配置 + 测试"
```

---

### Task 6: 方法札记前端（NotesView 独立库页 + 首页橱窗接真数据）

**Files:**
- Modify: `frontend/src/views/NotesView.vue`（替换占位）
- Verify: `frontend/src/views/HomeView.vue`（Task 4 已接 `fetchNotes({limit:3})`，本任务确认数据流通）
- Verify: `frontend/src/api/notes.ts`（Task 4 占位已完整，无需改）

**Interfaces:**
- Consumes: `fetchNotes/fetchNote/saveNote/deleteNote`、`fetchPapers`（选触发论文下拉）、`utils/md.ts`
- Produces: 完整札记库页（列表 + tag 过滤 + 编辑器 + 预览 + 触发论文关联 + 删除）；URL 查询 `?open=<name>` 自动打开详情

- [ ] **Step 1: 写完整 NotesView**

Replace `frontend/src/views/NotesView.vue`:

```vue
<script setup lang="ts">
// 方法札记：左侧列表(tag 过滤) + 右侧编辑/预览。?open=<name> 自动载入。
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchNotes, fetchNote, saveNote, deleteNote, type Note, type NoteDetail } from '../api/notes'
import { fetchPapers, type Paper } from '../api/papers'
import { renderMd } from '../utils/md'

const route = useRoute()
const router = useRouter()
const notes = ref<Note[]>([])
const papers = ref<Paper[]>([])
const filterTag = ref('')
const TAGS = ['方法', '心得', '复现', '灵感']

// 编辑态
const editing = ref(false)
const title = ref('')
const tag = ref('方法')
const content = ref('')
const triggerPaperId = ref<number | undefined>(undefined)
const detail = ref<NoteDetail | null>(null)

const filtered = computed(() => filterTag.value ? notes.value.filter(n => n.tag === filterTag.value) : notes.value)

async function load() {
  notes.value = (await fetchNotes()).notes
  papers.value = (await fetchPapers()).papers
}

async function open(name: string) {
  detail.value = await fetchNote(name)
  title.value = detail.value.title
  tag.value = detail.value.tag || '方法'
  content.value = detail.value.content
  triggerPaperId.value = detail.value.trigger_paper_id
  editing.value = true
  router.replace({ path: '/notes' })
}

function newNote() {
  detail.value = null
  title.value = ''; tag.value = '方法'; content.value = ''; triggerPaperId.value = undefined
  editing.value = true
}

async function save() {
  if (!title.value.trim()) { ElMessage.warning('请填标题'); return }
  try {
    await saveNote({ title: title.value, tag: tag.value, content: content.value, trigger_paper_id: triggerPaperId.value })
    ElMessage.success('已保存')
    editing.value = false; detail.value = null
    await load()
  } catch (e: any) { ElMessage.error('保存失败：' + (e?.message || e)) }
}

async function del(n: Note) {
  try {
    await ElMessageBox.confirm(`删除「${n.title}」？`, '确认删除', { type: 'warning' })
    await deleteNote(n.name)
    ElMessage.success('已删除')
    if (detail.value?.name === n.name) { editing.value = false; detail.value = null }
    await load()
  } catch { /* 取消 */ }
}

onMounted(async () => {
  await load()
  if (route.query.open) open(String(route.query.open))
})
</script>

<template>
  <div class="notes-layout">
    <!-- 左：列表 -->
    <aside class="list">
      <div class="list-head">
        <h3 class="pa-title-serif">💡 方法札记</h3>
        <el-button type="primary" size="small" @click="newNote">+ 新建</el-button>
      </div>
      <div class="filters">
        <el-tag v-for="t in TAGS" :key="t" size="small" :effect="filterTag === t ? 'dark' : 'plain'"
          :type="filterTag === t ? 'primary' : 'info'" style="cursor: pointer" @click="filterTag = filterTag === t ? '' : t">{{ t }}</el-tag>
        <el-tag v-if="filterTag" size="small" type="info" closable @close="filterTag = ''">清除</el-tag>
      </div>
      <div class="item" v-for="n in filtered" :key="n.name" :class="{ active: detail?.name === n.name }" @click="open(n.name)">
        <div class="pa-kicker">{{ n.tag }}</div>
        <div class="it-title">{{ n.title }}</div>
        <div class="it-foot">{{ n.trigger_title ? '触发：' + n.trigger_title : n.created }}</div>
        <el-button class="del" text size="small" type="danger" @click.stop="del(n)">删</el-button>
      </div>
      <div v-if="!filtered.length" class="empty muted">还没有札记，点「+ 新建」</div>
    </aside>

    <!-- 右：编辑/预览 -->
    <section class="editor">
      <div v-if="!editing" class="placeholder muted">选择左侧一条札记，或点「+ 新建」</div>
      <div v-else class="edit-form">
        <el-input v-model="title" placeholder="标题" class="pa-title-serif" />
        <div class="meta-row">
          <el-select v-model="tag" size="small" style="width: 120px">
            <el-option v-for="t in TAGS" :key="t" :label="t" :value="t" />
          </el-select>
          <el-select v-model="triggerPaperId" size="small" placeholder="触发论文（可选）" clearable filterable style="flex: 1">
            <el-option v-for="p in papers" :key="p.id" :label="p.title" :value="p.id" />
          </el-select>
          <el-button type="primary" size="small" @click="save">保存</el-button>
          <el-button size="small" @click="editing = false">取消</el-button>
        </div>
        <el-input v-model="content" type="textarea" :rows="14" placeholder="用 markdown 记下你的方法或心得……" />
        <div class="preview pa-card">
          <h4 class="pa-title-serif">预览</h4>
          <div class="md-body" v-html="renderMd(content)" />
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.notes-layout { display: flex; height: 100%; gap: 1px; background: var(--border); }
.list { width: 320px; background: var(--surface); padding: 16px; overflow: auto; }
.list-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }
.list-head h3 { margin: 0; font-size: 16px; }
.filters { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
.item { position: relative; padding: 10px; border: 1px solid var(--border); border-radius: var(--radius-sm); margin-bottom: 8px; cursor: pointer; }
.item:hover { background: var(--surface-2); }
.item.active { border-color: var(--accent); background: var(--surface-2); }
.it-title { font-size: 13px; color: var(--ink); font-weight: 600; margin: 2px 0; }
.it-foot { font-size: 10px; color: var(--muted); }
.del { position: absolute; top: 8px; right: 6px; }
.empty { padding: 30px 10px; text-align: center; font-size: 12px; }
.editor { flex: 1; background: var(--bg); padding: 20px; overflow: auto; }
.placeholder { text-align: center; padding: 80px 0; font-size: 14px; }
.edit-form { max-width: 760px; margin: 0 auto; display: flex; flex-direction: column; gap: 12px; }
.meta-row { display: flex; gap: 8px; align-items: center; }
.preview { padding: 14px; margin-top: 4px; }
.preview h4 { margin: 0 0 8px; }
.muted { color: var(--muted); }
</style>
```

- [ ] **Step 2: 确认 utils/md.ts 导出 renderMd**

Run: `grep -n "renderMd" frontend/src/utils/md.ts`
- 若导出存在：继续
- 若不存在：检查实际导出名并替换上面 `import { renderMd }` 为正确名（ChatView 已用 `import { renderMd } from '../utils/md'`，故应存在）

- [ ] **Step 3: 构建 + 类型检查**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add frontend/src/views/NotesView.vue
git commit -m "feat(notes): 方法札记库页(列表/过滤/编辑/预览/触发论文)"
```

---

### Task 7: ChatView 重涂 + 问答历史存 localStorage

**Files:**
- Modify: `frontend/src/views/ChatView.vue`

**Interfaces:**
- Consumes: token（已全局）、localStorage `pa:chat:hist`
- Produces: ChatView 视觉统一 + 成功问答持久化到 localStorage（最近 50 条），供首页读

- [ ] **Step 1: ChatView 加持久化 + 重涂关键样式**

Modify `frontend/src/views/ChatView.vue`。在 `send()` 成功分支（`if (answer.value) hist.value.push(...)` 处，约 line 71）扩展为同时写 localStorage：

```ts
    if (answer.value) {
      hist.value.push({ q, a: answer.value })
      // 持久化最近 50 条，供首页"最近问答"
      try {
        const prev = JSON.parse(localStorage.getItem('pa:chat:hist') || '[]') as { q: string; a: string }[]
        prev.push({ q, a: answer.value })
        localStorage.setItem('pa:chat:hist', JSON.stringify(prev.slice(-50)))
      } catch { /* 静默 */ }
    }
```

- [ ] **Step 2: 重涂 ChatView 关键 inline 色值**

在 `ChatView.vue` template 内做最小替换（用 Edit）：
- `border-bottom:1px solid #ebeef5` → `border-bottom:1px solid var(--border)`
- `background:#f5f7fa`（trace pre）→ `background:var(--surface-2)`
- 颜色 `#606266` → `var(--ink-2)`、`#909399` → `var(--muted)`、`#409eff` → `var(--accent)`、`#f56c6c` → `var(--danger)`、`#c0c4cc` → `var(--muted)`
- `border-top:1px solid #ebeef5` → `border-top:1px solid var(--border)`
- `border:1px solid #ebeef5`（表格 td/th 在 `<style>`）→ `border:1px solid var(--border)`
- 节点 tag `type` 逻辑保留，视觉由 Element Plus 映射自动跟随
- 顶部提问区容器加 `background:var(--surface)`

- [ ] **Step 3: 构建**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add frontend/src/views/ChatView.vue
git commit -m "style(chat): 重涂主题色 + 问答历史持久化到 localStorage"
```

---

### Task 8: 论文详情"相关札记"双向关联

**Files:**
- Modify: `frontend/src/views/PapersView.vue`

**Interfaces:**
- Consumes: `fetchNotes()` 全量（前端按 `trigger_paper_id === p.id` 过滤，札记量小，不另开接口）
- Produces: 论文详情抽屉底部"相关札记"区；点击跳 `/notes?open=<name>`

- [ ] **Step 1: PapersView 详情抽屉加相关札记**

Modify `frontend/src/views/PapersView.vue`。`<script setup>` 顶部加 import 与状态：

```ts
import { fetchNotes, type Note } from '../api/notes'
const relatedNotes = ref<Note[]>([])
```

在 `openDetail` 函数末尾（`detailOpen.value = true` 后）追加：

```ts
  try {
    relatedNotes.value = (await fetchNotes()).notes.filter(n => n.trigger_paper_id === p.id)
  } catch { relatedNotes.value = [] }
```

- [ ] **Step 2: 抽屉模板加区块**

在 `PapersView.vue` 详情抽屉内（`无报告` 的 `<p v-else ...>` 之后、`</template>` 之前）加：

```html
        <h4 style="margin-top:12px">相关札记</h4>
        <div v-if="relatedNotes.length">
          <router-link v-for="n in relatedNotes" :key="n.name" :to="`/notes?open=${encodeURIComponent(n.name)}`"
            class="pa-chip" style="margin:2px">{{ n.title }}</router-link>
        </div>
        <p v-else style="color:#909399;font-size:13px">无关联札记</p>
```

- [ ] **Step 3: 构建**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add frontend/src/views/PapersView.vue
git commit -m "feat(papers): 论文详情关联相关札记(双向)"
```

---

### Task 9: 其余 5 个内页重涂（Papers/Arxiv/Yuque/Outputs + Graph ECharts 主题）

**Files:**
- Modify: `frontend/src/views/PapersView.vue`（列表区重涂，详情已在 Task 8）
- Modify: `frontend/src/views/ArxivView.vue`
- Modify: `frontend/src/views/YuqueView.vue`
- Modify: `frontend/src/views/OutputsView.vue`
- Modify: `frontend/src/views/GraphView.vue`（含 ECharts option 跟随主题）

**Interfaces:**
- Consumes: token + `useTheme().effective`（GraphView 监听）
- Produces: 5 页视觉统一；GraphView ECharts 配色随主题切换重渲

- [ ] **Step 1: 通用重涂规则（适用于 Papers/Arxiv/Yuque/Outputs）**

对每页 template 内 inline 色值统一替换（用 Edit 逐处）：
- `#409eff` → `var(--accent)`
- `#909399` → `var(--muted)`
- `#606266` → `var(--ink-2)`
- `#c0c4cc` → `var(--muted)`
- `#f56c6c` → `var(--danger)`
- `#fff`（作为背景的）→ `var(--surface)`
- `#ebeef5` / `#f5f7fa` → `var(--border)` / `var(--surface-2)`
- 页面标题 `<h3>` 加 `class="pa-title-serif"`
- el-table 的 `border` 视觉由 theme.css 已处理，无需改 prop

逐页执行后 `npm run build` 验证。

- [ ] **Step 2: GraphView ECharts 主题跟随**

Modify `frontend/src/views/GraphView.vue`。`<script setup>` 加：

```ts
import { useTheme } from '../stores/theme'
const { effective } = useTheme()
```

把图表 option 里的固定色（节点/边/背景/文字）改为依赖 `effective` 的计算值。在构造 option 处：

```ts
const isNight = computed(() => effective.value === 'night')
const chartOption = computed(() => ({
  backgroundColor: isNight.value ? '#221E1A' : '#F5F4EC',
  series: [{
    type: 'graph',
    label: { color: isNight.value ? '#EFE6D6' : '#2F3A30' },
    lineStyle: { color: isNight.value ? '#4A4137' : '#CDD6BF' },
    itemStyle: { color: isNight.value ? '#D9A65A' : '#5E7B4F' },
    // ...其余保留原 option 字段
  }],
}))
```

并 `watch(effective, () => chartRef.value?.setOption(chartOption.value))`（或重新 init）。需 `import { computed, watch }`。

- [ ] **Step 3: 逐页构建验证**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 4: grep 验证无残留硬编码色值**

Run: `cd frontend && grep -rn "#409eff\|#909399\|#ebeef5\|#f5f7fa\|#c0c4cc\|#606266" src/ || echo "CLEAN"`
Expected: 输出 `CLEAN`（或仅剩 theme.css 的注释/非色值命中——theme.css 不含这些值，故应 CLEAN）

- [ ] **Step 5: Commit**

```bash
git add frontend/src/views/PapersView.vue frontend/src/views/ArxivView.vue frontend/src/views/YuqueView.vue frontend/src/views/OutputsView.vue frontend/src/views/GraphView.vue
git commit -m "style(views): 5 个内页统一主题色 + ECharts 跟随主题"
```

---

### Task 10: 走查与收尾

**Files:**
- Verify: 全前端

- [ ] **Step 1: 启动前后端，人工走查**

Run（两个终端）:
- 后端：`cd "D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent" && python -m uvicorn backend.main:app --port 8001 --reload`
- 前端：`cd frontend && npm run dev`

走查清单：
- [ ] 首页：英雄区三行宣言、7 入口、橱窗 3 条札记、3 数字卡、最近入库/问答
- [ ] 顶栏 ☀️/🌙 切换：点一下变夜里、再点回 auto；刷新保持；改系统时间跨 18:00 验证自动切换（可选）
- [ ] 方法札记：新建一条（带触发论文）、列表出现、首页橱窗出现、对应论文详情"相关札记"出现该条
- [ ] 论文库/问答/图谱：配色统一、夜模式可读、ECharts 跟随
- [ ] 问答发一条后回首页"最近问答"出现

- [ ] **Step 2: 全量构建**

Run: `cd frontend && npm run build`
Expected: PASS

- [ ] **Step 3: 后端测试全绿**

Run: `cd "D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent" && python -m pytest backend/tests/test_notes.py -v`
Expected: 6 PASS

- [ ] **Step 4: 最终 commit（如有走查微调）**

```bash
git add -A
git commit -m "style: 前端美化走查微调收尾" || echo "无改动"
```

---

## Self-Review 记录

- **Spec 覆盖**：§3 token→Task1；§4.2-4.5 首页→Task4；§5 札记后端→Task5、前端→Task6、双向关联→Task8；§6 内页→Task7/9；§7 公共组件→Task4；§8 切换逻辑→Task2；§9 字体→Task1；§10 错误空态→Task4 empty/Task6 empty；§11 YAGNI 边界已守；§12 验收→Task10。全覆盖。
- **占位符**：无 TBD/TODO；每步含真实代码或确切命令。
- **类型一致**：`Note/NoteDetail`（api/notes.ts）与 NoteCard/NotesView/HomeView 用法一致；`useTheme().{mode,effective,setOverride}` 与 ThemeToggle 一致；`fetchNotes({limit})` 调用点签名一致。
- **依赖顺序**：Task1→2→3（App 用 ThemeToggle）；Task4 占位依赖 Task5 后端（HomeView 的 fetchNotes 在后端未就绪时静默 catch，可独立 build）；Task5 后端独立；Task6 依赖 Task4 占位 + Task5 后端；Task7 独立；Task8 依赖 Task5；Task9 独立（GraphView 依赖 Task2）。可按序执行。
