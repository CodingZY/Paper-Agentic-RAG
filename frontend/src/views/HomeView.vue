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
            <span>{{ p.title }}</span><span class="m">{{ p.year || '—' }}</span>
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
