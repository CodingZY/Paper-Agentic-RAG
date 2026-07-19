# paper_agent 前端美化 + 首页 + 方法札记 · 设计文档

- 日期：2026-07-19
- 状态：待用户审阅
- 范围：`AAA_zy/paper_agent/frontend`（+ 后端新增 `api/notes.py` 一处薄改动）
- 调性主线：**科研小世界·私人**

---

## 1. 背景与现状

当前前端是 Vue 3 + Vite + TS + Element Plus + ECharts 的 SPA，6 个页面（论文库 / arxiv / 语雀导入 / 问答 / 图谱 / 文档），视觉基本是 Element Plus 默认皮——`#409eff` 蓝、纯白底、`#ebeef5` 边框、大量 inline style，无设计 token、无统一调性。功能可用但"千篇一律后台管理系统"感强，谈不上个人气质。

本轮目标：从默认壳升级为有个人气质的研究者工作台——**加首页、建双主题样式系统、加"方法札记"模块、把 6 个内页统一切到新风格**。

## 2. 已确认的关键决策（brainstorming 结论）

| 维度 | 决定 |
|---|---|
| 调性 | 科研小世界·私人（温暖、私密、被亲手打理过） |
| 双主题 | 白天 = **苔藓花园**（暖白 / 苔藓绿 / 墨绿）；夜里 = **暮色书架**（暖墨黑 / 琥珀金 / 奶白） |
| 主题切换 | 按本地时辰自动切（6:00–18:00 白天，其余夜里），顶栏 ☀️/🌙 可手动覆盖，存 localStorage |
| 字体 | 正文人文无衬线（思源黑体 / Inter），宣言与区块标题用衬线（思源宋体 / Lora） |
| 首页骨架 | A+B 合并：顶栏 → 英雄区 → 7 个世界入口 → 方法札记橱窗 3 条 → 最近动态 |
| 方法札记 | 首页"橱窗"预览 3 条 + 独立库页；后端复用文件系统 + md front-matter 存标签/触发论文 |
| 范围 | 全套一次做完 |

### 个人内容（用户提供，非占位）
- 署名：**我的科研小世界**
- 特质标签：`开放词汇目标检测` · `Agent` · `待探索…`（第三个用虚线 muted，诚实留白）
- 学习宣言（三行信条，虚线分隔）：
  1. 做你想做的，直到被阻止。
  2. 人生是一场消除模糊的比赛。
  3. 一流的生活不是富有，而是觉知。

## 3. 设计系统：双主题 Token

把散落各处的 inline 颜色收敛成一套 CSS 变量，挂在 `:root[data-theme="day"]` / `[data-theme="night"]` 上。`App.vue` 启动时按"localStorage 覆盖值 ?? 时辰"决定主题，并监听 `matchMedia` / 定时器在时辰跨越时切换（仅当用户未手动覆盖）。

### 3.1 白天 · 苔藓花园
| token | 值 | 用途 |
|---|---|---|
| `--bg` | `#F5F4EC` | 页面底 |
| `--surface` | `#FBFCF6` | 卡片底 |
| `--surface-2` | `#ECEFE4` | 次级面板/顶栏底 |
| `--ink` | `#2F3A30` | 主文字 |
| `--ink-2` | `#5A5F50` | 次文字 |
| `--muted` | `#7A8678` | 弱文字/副标 |
| `--accent` | `#5E7B4F` | 苔藓绿强调 |
| `--accent-ink` | `#3F5238` | 强调上的文字 |
| `--border` | `#DCE3D2` | 描边 |
| `--border-dash` | `#CDD6BF` | 虚线分隔 |

### 3.2 夜里 · 暮色书架
| token | 值 | 用途 |
|---|---|---|
| `--bg` | `#221E1A` | 页面底 |
| `--surface` | `#2C2722` | 卡片底 |
| `--surface-2` | `#2C2722` | 次级面板 |
| `--ink` | `#EFE6D6` | 主文字（奶白） |
| `--ink-2` | `#C9BDA6` | 次文字 |
| `--muted` | `#A89C86` | 弱文字 |
| `--accent` | `#D9A65A` | 琥珀金 |
| `--accent-ink` | `#221E1A` | 强调上的文字 |
| `--border` | `#3A332B` | 描边 |
| `--border-dash` | `#4A4137` | 虚线分隔 |

### 3.3 语义 token（与主题无关的命名，指向上面）
`--bg` `--surface` `--ink` `--muted` `--accent` `--border` 之外，定义：
- `--radius` = `10px`（卡片）/ `6px`（小元素）/ `99px`（chip）
- `--shadow` = 白天 `0 6px 22px rgba(0,0,0,.10)`，夜里 `0 6px 22px rgba(0,0,0,.45)`
- `--font-sans` = `'Inter', '思源黑体', system-ui, sans-serif`
- `--font-serif` = `Lora, '思源宋体', Georgia, serif`
- 行高：正文 `1.7`，宣言 `1.9`

### 3.4 Element Plus 主题适配
Element Plus 用 CSS 变量驱动（`--el-color-primary` 等）。在 `main.ts` 入口/`App.vue` 里把 `--el-color-primary`、`--el-bg-color`、`--el-text-color-primary`、`--el-border-color` 等映射到上面的语义 token，使 el-button/el-table/el-drawer/el-tag 自动跟随主题。`el-table` 的 `border`、斑马纹、hover 都需重映射到 `--border`/`--surface-2`。

## 4. 首页（HomeView.vue）设计

新路由 `/` → `/home`（保留 `/` redirect 到 `/home`），加入导航。结构自上而下：

### 4.1 顶栏（全局，非首页独有）
- 左：品牌 `🌱 我的科研小世界`
- 中：导航链接（首页 / 论文库 / arxiv / 语雀 / 问答 / 图谱 / 文档 / 方法札记），active 用 `--accent`
- 右：主题切换 ☀️/🌙（点击切换并存 localStorage，覆盖时辰自动）

### 4.2 英雄区
- 抬头 `学 习 宣 言`（`--accent`，letter-spacing 拉开）
- 名字 `我的科研小世界`（衬线，大号，`--ink`）
- 宣言三行，行间虚线分隔（`--border-dash`），衬线斜体
- 特质标签三枚，第三枚 `待探索…` 用虚线 muted 样式

### 4.3 世界入口（7 个）
grid 布局，每张卡 = 图标 + 名 + 小副标（论文库 51 篇 / 问答 128 条 / 图谱 2.3k / 方法札记 12 条…）。副标数字来自各资源接口的 count。`方法札记` 用虚线 accent 边标记"新"。点击路由到对应页。

### 4.4 方法札记 · 橱窗
取最近 3 条札记（`GET /api/notes?limit=3`），每张卡：tag（方法/心得）、标题、摘要、`触发：<论文标题>`、日期。点击进独立札记页或单条详情。空态：一句"还没开始记，去写第一条 →"。

### 4.5 最近动态
- 3 个数字卡：**论文在库 / 图谱节点数 / 方法札记数**——均来自现有/新增接口（`GET /api/papers` count、`GET /api/graph` 节点数、`GET /api/notes` count），都有真实数据源，不造数。
- 最近入库 3 篇（`GET /api/papers` 取最新）
- 最近问答 2 条：来自 **ChatView 持久化到 localStorage**（新增小改动，见 §6 ChatView）：每次 `send()` 成功后把 `{q, a, ts}` push 到 `localStorage['pa:chat:hist']`（保留最近 50 条），首页读 top-2。纯前端、零后端。

## 5. 方法札记模块（新功能）

### 5.1 数据模型
一条札记 = `notes/<safe-name>.md` 文件，body 为 markdown，头部 front-matter：

```yaml
---
title: 消除模糊三步法
tag: 方法        # 方法 | 心得 | 复现 | 灵感
trigger_paper_id: 12   # 可选，关联论文库某篇
created: 2026-07-16
---
正文 markdown……
```

### 5.2 后端 `backend/api/notes.py`（镜像 `outputs.py`，薄改动）
- `GET /api/notes` → 扫 `notes_dir`，解析 front-matter，返回 `{notes: [{name, title, tag, trigger_paper_id, trigger_title?, created, preview}], count}`，按 created 倒序。`trigger_title` 通过 `trigger_paper_id` join 论文标题（复用 `api/papers` 的查询）。
- `GET /api/notes/{name}` → `{name, title, tag, trigger_paper_id, created, content}`
- `POST /api/notes` → `{title, tag, trigger_paper_id?, content}`，写文件（front-matter + body），同名加时间戳
- `DELETE /api/notes/{name}`
- `notes_dir` = `settings` 新增配置（默认 `<repo>/notes`），`.gitignore` 加 `notes/`（与 `output/` 一致处理）
- front-matter 解析用轻量正则或 `python-frontmatter`（若不想加依赖，手写 YAML 头解析，字段固定 4 个）

在 `main.py` `include_router(notes_api.router)` 注册。

### 5.3 前端
- `api/notes.ts`：`fetchNotes/list/get/save/del`，走 `client.ts`
- `views/NotesView.vue`（独立库页）：左侧列表（按 tag 过滤）、右侧编辑器/预览（marked 渲染，复用 `utils/md.ts`）。新建/编辑/删除。可挂触发论文（下拉选论文库）。
- `views/HomeView.vue` 橱窗区调 `fetchNotes({limit:3})`
- `components/TaskDrawer.vue` 无关，不动
- 路由 `/notes`，导航加项

### 5.4 与论文库的关联
札记卡/详情显示 `触发：<论文标题>`，点击跳 `/papers` 并打开该论文详情。论文详情抽屉（`PapersView` 现有 `el-drawer`）底部加"相关札记"区，列出 `trigger_paper_id` 命中本篇的札记——双向关联。

## 6. 6 个内页统一改造（按 token 重涂，不改结构）

逐页把 inline `#409eff`/`#ebeef5`/`#fff`/`#909399` 等替换为 token；统一卡片、表格、tag、抽屉、空态样式；标题改衬线、正文无衬线。每页保留现有逻辑与 API 调用不动。

- **PapersView**：表格 → 卡片化或保留表格但重涂；详情抽屉标题衬线；底部加"相关札记"区。
- **ArxivView / YuqueView**：表单与结果卡重涂；进度用 accent。
- **ChatView**：问答流式区背景 `--surface`，节点进度 tag 用 accent，md-body 字体与 token 对齐；建议问题 chip 重涂。**新增**：`send()` 成功后持久化 `{q,a,ts}` 到 `localStorage['pa:chat:hist']`（最近 50 条），供首页"最近问答"与入口副标计数读取。
- **GraphView**：ECharts 图谱配色映射到当前主题（节点/边/背景跟随 `--accent`/`--ink`/`--bg`），主题切换时重渲。
- **OutputsView**：文档列表卡重涂。

## 7. 组件抽取（避免 6 页重复样式）

新增 `components/`：
- `PageShell.vue`：统一页面外壳（标题 + 副标 + 操作区 slot）
- `StatCard.vue`、`WorldEntrance.vue`、`NoteCard.vue`、`CreedBlock.vue`（宣言三行）
- `ThemeToggle.vue`：☀️/🌙 切换 + 时辰逻辑
样式集中在 `styles/theme.css`（token + Element Plus 变量映射）与 `styles/base.css`（ resets、字体、md-body），`main.ts` 引入。

## 8. 主题切换逻辑（ThemeToggle + store）

- `stores/theme.ts`：`mode`（'auto'|'day'|'night'）、`effective`（计算后实际主题）。`init()` 读 localStorage → 无覆盖则按 `new Date().getHours()` 判时辰。`setOverride(mode)` 存 localStorage。监听时辰跨越（每 10 分钟轮询或 `setTimeout` 到下一个 6:00/18:00）。
- `App.vue` 挂载时 `theme.init()`，把 `effective` 写到 `document.documentElement.dataset.theme`。
- 主题切换 → CSS 变量自动变 → Element Plus 变量自动变 → ECharts 图谱监听 `effective` 重设 option。

## 9. 字体加载

`index.html` 引入 Google Fonts（Inter + Lora）或本地 `@fontsource`（更稳，离线可用）。衬线只用在宣言/区块标题/卡片标题，控制加载量。中文衬线用思源宋体（如 `@fontsource/source-han-serif` 或回退系统宋体）。

## 10. 错误与空态
- 各页 `loading` 用 accent 色骨架；错误用 `--danger`（新增 token，白天 `#B8602F` / 夜里 `#E0925A`，统一砖红系）
- 首页 count 接口失败 → 数字位显示 `—`，不阻断渲染
- 札记空态见 4.4

## 11. 不做的事（YAGNI）
- 不引入 Tailwind / 其他 UI 框架，继续用 Element Plus + 自定义 CSS
- 不做札记的富文本编辑器，markdown + 预览即可
- 不做用户系统/多用户，札记仍是单机文件
- 不做 SSR / SEO，SPA 即可

## 12. 验收
- 白天/夜里切换无刷新即时生效，刷新后保持；时辰自动切换在未手动覆盖时生效
- 首页 7 入口均可跳转；橱窗 3 条札记与库页数据一致
- 札记增删改后首页橱窗与论文详情"相关札记"同步
- 6 内页视觉统一，无残留 `#409eff`/`#fff` 硬编码（grep 验证）
- ECharts 图谱在两主题下可读

## 13. 实现顺序（供 writing-plans 拆解）
1. 建样式系统：`styles/theme.css` + `base.css` + Element Plus 变量映射 + `stores/theme.ts` + `ThemeToggle.vue`，在 App.vue 接顶栏
2. 抽公共组件 `PageShell`/`StatCard`/`WorldEntrance`/`NoteCard`/`CreedBlock`
3. 首页 `HomeView.vue`（先静态占位数据，接 count）
4. 后端 `api/notes.py` + 注册 + `notes_dir` 配置
5. 前端 `api/notes.ts` + `NotesView.vue` + 首页橱窗接真数据
6. 论文详情"相关札记"双向关联
7. 6 内页逐页重涂 + ECharts 主题
8. 字体加载收尾 + grep 硬编码验证 + 双主题走查
