<script setup lang="ts">
// 问答（/api/chat SSE：progress→[逐节点progress]→trace→chunk→final，T5.5）
import { ref, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import { askQuestion, type Trace, type Citation, type SseEvent } from '../api/chat'
import { saveOutput } from '../api/outputs'
import { renderMd } from '../utils/md'

const NODES = ['faq_check', 'query_analyzer', 'local_retriever', 'evaluator', 'arxiv_tool_node', 'generator'] as const
const NODE_LABEL: Record<string, string> = {
  faq_check: 'FAQ复用', query_analyzer: '意图分析', local_retriever: '本地检索',
  evaluator: '召回评估', arxiv_tool_node: 'arxiv补检', generator: '生成答案',
}

const question = ref('')
const asking = ref(false)
const forceRefresh = ref(false)
const progress = ref('')
const nodeSteps = ref<string[]>([])        // 已完成节点（逐节点流式）
const liveHits = ref<number | null>(null)
const trace = ref<Trace | null>(null)
const answer = ref('')
const citations = ref<Citation[]>([])
const source = ref('')
const error = ref('')
const hist = ref<{ q: string; a: string }[]>([])
let abort: AbortController | null = null
const bodyRef = ref<HTMLElement | null>(null)

async function send() {
  if (!question.value.trim() || asking.value) return
  const q = question.value.trim()
  asking.value = true; error.value = ''
  answer.value = ''; progress.value = ''; trace.value = null; citations.value = []
  nodeSteps.value = []; liveHits.value = null
  abort = new AbortController()
  try {
    await askQuestion(q, (e: SseEvent) => {
      const d = e.data || {}
      switch (e.event) {
        case 'progress':
          if (d.node && d.node !== 'start' && !nodeSteps.value.includes(d.node))
            nodeSteps.value.push(d.node)
          // arxiv 补检节点：展示「联网补检 N 篇元数据」进度
          if (d.node === 'arxiv_tool_node') {
            progress.value = d.arxiv_added != null
              ? `联网补检 ${d.arxiv_added} 篇元数据（不入库，秒级）`
              : '联网检索 arxiv 中…'
          } else {
            progress.value = d.msg || ''
          }
          if (d.local_hits != null) liveHits.value = d.local_hits
          if (d.source) source.value = d.source
          if (d.stage === 'error') error.value = d.msg || ''
          break
        case 'trace':
          trace.value = d || {}
          break
        case 'chunk':
          answer.value += d.text || ''
          nextTick(() => bodyRef.value?.scrollTo({ top: 1e9, behavior: 'smooth' }))
          break
        case 'final':
          answer.value = d.answer || answer.value
          citations.value = d.citations || []
          source.value = d.source || ''
          if (d.error) error.value = d.error
          break
      }
    }, abort.signal, forceRefresh.value)
    if (answer.value) {
      hist.value.push({ q, a: answer.value })
      // 持久化最近 50 条，供首页"最近问答"
      try {
        const prev = JSON.parse(localStorage.getItem('pa:chat:hist') || '[]') as { q: string; a: string }[]
        prev.push({ q, a: answer.value })
        localStorage.setItem('pa:chat:hist', JSON.stringify(prev.slice(-50)))
      } catch { /* 静默 */ }
    }
  } catch (e: any) {
    error.value = e?.message || String(e)
    ElMessage.error('问答失败：' + error.value)
  } finally { asking.value = false }
}

function stop() { abort?.abort(); asking.value = false }

function fill(q: string) { question.value = q }

const SUGGEST = [
  '近3年开放词汇目标检测顶会主流技术路线演化，分阶段总结里程碑',
  'DINO 到 DINOv3 的方法如何继承演进、各自借鉴了哪些思想',
  'DINOv2 的消融实验设计逻辑',
  '对比已入库的自监督视觉表征方法',
]

async function saveAsDoc() {
  if (!answer.value) return
  try {
    const r = await saveOutput(question.value.slice(0, 40), answer.value)
    ElMessage.success('已保存到「文档」：' + r.name)
  } catch (e: any) { ElMessage.error('保存失败：' + (e?.message || e)) }
}
</script>

<template>
  <div style="display:flex;flex-direction:column;height:100%">
    <div style="padding:12px;border-bottom:1px solid var(--border);background:var(--surface)">
      <div style="display:flex;gap:8px">
        <el-input v-model="question" type="textarea" :rows="2"
          placeholder="提问…（领域脉络 / 单篇拆解 / 多篇对比 / 推理继承）"
          @keydown.ctrl.enter="send" />
        <el-button v-if="!asking" type="primary" @click="send">发送</el-button>
        <el-button v-else type="danger" @click="stop">停止</el-button>
      </div>
      <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap;align-items:center">
        <el-tag v-for="(s,i) in SUGGEST" :key="i" class="clickable" @click="fill(s)"
          style="cursor:pointer">{{ s }}</el-tag>
        <el-checkbox v-model="forceRefresh" style="margin-left:auto" size="small">
          强制重新检索（不复用历史）
        </el-checkbox>
      </div>
    </div>

    <div ref="bodyRef" style="flex:1;overflow:auto;padding:16px">
      <!-- 逐节点实时进度（LangGraph app.stream） -->
      <div v-if="asking || nodeSteps.length" style="margin-bottom:10px">
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
          <span style="font-size:13px;color:var(--ink-2)">检索流程：</span>
          <el-tag v-for="n in NODES" :key="n" size="small"
            :type="nodeSteps.includes(n) ? (n==='generator'?'success':'primary') : 'info'"
            :effect="nodeSteps.includes(n) ? 'dark' : 'plain'">
            {{ NODE_LABEL[n] }}
          </el-tag>
          <span v-if="asking" style="color:var(--accent);font-size:13px">⏳ {{ progress }}</span>
          <el-tag v-if="liveHits != null" size="small" type="warning">本地命中 {{ liveHits }} 篇</el-tag>
        </div>
      </div>

      <!-- FAQ 复用标记 -->
      <el-alert v-if="source === 'faq' && !asking" type="success" :closable="false"
        style="margin-bottom:10px">
        ✅ 命中历史问答（FAQ 复用，已直接返回答案）。勾选「强制重新检索」可看完整检索过程。
      </el-alert>

      <!-- trace（T5.4 可观测） -->
      <el-collapse v-if="trace">
        <el-collapse-item title="检索 trace" name="t">
          <div style="font-size:13px;color:var(--ink-2)">
            场景：<el-tag size="small">{{ trace.scenario || '—' }}</el-tag>
            <span style="margin-left:12px">本地命中：{{ trace.local_hits ?? '—' }}</span>
            <span v-if="trace.arxiv_triggered!==undefined" style="margin-left:12px">
              arxiv 触发：<el-tag size="small" :type="trace.arxiv_triggered?'warning':'info'">{{ trace.arxiv_triggered }}</el-tag>
            </span>
            <span v-if="trace.graph_expand_planned!==undefined" style="margin-left:12px">
              图扩展：<el-tag size="small" :type="trace.graph_expand_planned?'success':'info'">{{ trace.graph_expand_planned }}</el-tag>
            </span>
            <a v-if="trace.trace_url" :href="trace.trace_url" target="_blank" style="margin-left:12px;font-size:12px">在 langfuse 查看 →</a>
          </div>
          <pre v-if="trace.spans?.length" style="font-size:11px;background:var(--surface-2);padding:8px;margin-top:8px;max-height:200px;overflow:auto">{{ JSON.stringify(trace.spans, null, 2) }}</pre>
        </el-collapse-item>
      </el-collapse>

      <!-- 答案 -->
      <div v-if="answer" class="md-body" v-html="renderMd(answer)" />
      <div v-if="error" style="color:var(--danger);margin-top:8px">⚠ {{ error }}</div>

      <!-- 引用块 -->
      <div v-if="citations.length" style="margin-top:16px;border-top:1px solid var(--border);padding-top:8px">
        <h4>引用</h4>
        <div v-for="c in citations" :key="c.paper_id" style="font-size:13px;margin:2px 0">
          [{{ c.paper_id }}] {{ c.title }} <span style="color:var(--muted)">({{ c.year || '—' }})</span>
        </div>
      </div>

      <div v-if="source" style="margin-top:12px;font-size:12px;color:var(--muted)">
        来源：{{ source }}<span v-if="answer" style="margin-left:12px">
          <el-button size="small" text type="primary" @click="saveAsDoc">保存为文档</el-button>
        </span>
      </div>

      <div v-if="!asking && !answer && hist.length===0" style="color:var(--muted);text-align:center;padding:60px">
        输入问题后发送，答案会流式显示在此。Ctrl+Enter 快速发送。
      </div>

      <!-- 历史问答 -->
      <div v-if="hist.length" style="margin-top:24px">
        <h4>历史</h4>
        <div v-for="(h,i) in hist" :key="i" style="margin-bottom:12px">
          <div style="color:var(--accent)">Q：{{ h.q }}</div>
          <div class="md-body" v-html="renderMd(h.a)" />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.md-body :deep(h1),
.md-body :deep(h2) { margin: 12px 0 8px; }
.md-body :deep(p) { line-height: 1.7; margin: 6px 0; }
.md-body :deep(code) { background: var(--surface-2); padding: 1px 4px; border-radius: 3px; font-size: 13px; }
.md-body :deep(pre) { background: var(--surface-2); padding: 8px; border-radius: 4px; overflow: auto; }
.md-body :deep(table) { border-collapse: collapse; }
.md-body :deep(td), .md-body :deep(th) { border: 1px solid var(--border); padding: 4px 8px; }
</style>
