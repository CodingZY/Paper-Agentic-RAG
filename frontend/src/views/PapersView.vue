<script setup lang="ts">
// 论文库管理（README「资料管理页 /upload」+ TEST_PLAN T6.2/T6.3/T6.4）
import { ref, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  fetchPapers, fetchPaperDetail, deletePaper, uploadPapers,
  type Paper, type PaperDetail,
} from '../api/papers'
import { fetchNotes, type Note } from '../api/notes'
import { trackTask, useTasks } from '../stores/tasks'
import TaskProgress from '../components/TaskProgress.vue'

const papers = ref<Paper[]>([])
const loading = ref(false)
const kw = ref('')
const detail = ref<PaperDetail | null>(null)
const detailOpen = ref(false)
const relatedNotes = ref<Note[]>([])
const tasks = useTasks()

// 任一上传/arxiv 任务完成 → 刷新论文列表（含跨页回来时）
watch(() => tasks.items.map(t => `${t.task_id}:${t.status}`).join(','),
  () => {
    if (tasks.items.some(t => t.status === 'done' || t.status === 'failed')) load()
  })

async function load() {
  loading.value = true
  try {
    const r = await fetchPapers()
    papers.value = r.papers
  } catch (e: any) {
    ElMessage.error('加载失败：' + (e?.message || e))
  } finally { loading.value = false }
}
onMounted(load)

const filtered = () => {
  const k = kw.value.trim().toLowerCase()
  if (!k) return papers.value
  return papers.value.filter(p =>
    (p.title + p.filename + (p.year ?? '')).toLowerCase().includes(k))
}

function beforeUpload(file: File) {
  const ok = /\.(pdf|md|txt|markdown)$/i.test(file.name)
  if (!ok) ElMessage.warning('仅支持 PDF/MD/TXT')
  return ok
}

async function onUploadChange(_file: any, files: { raw: File }[]) {
  const valid = files.map(f => f.raw).filter(beforeUpload)
  if (!valid.length) return
  try {
    const r = await uploadPapers(valid)
    ElMessage.success(`已提交 ${r.uploaded} 个文件${r.skipped ? `，跳过 ${r.skipped} 个已入库` : ''}`)
    if (r.task_id) trackTask(r.task_id, 'upload', valid.map(f => f.name).join(','))
  } catch (e: any) {
    ElMessage.error('上传失败：' + (e?.message || e))
  }
}

async function onDel(p: Paper) {
  try {
    await ElMessageBox.confirm(
      `删除「${p.title}」？其 chunks/报告/图节点与边将一并删除（级联）。`, '确认删除',
      { type: 'warning' })
    await deletePaper(p.id)
    ElMessage.success('已删除')
    load()
    if (detail.value?.id === p.id) detailOpen.value = false
  } catch { /* 取消 */ }
}

async function openDetail(p: Paper) {
  relatedNotes.value = []
  try {
    detail.value = await fetchPaperDetail(p.id)
    detailOpen.value = true
  } catch (e: any) {
    ElMessage.error('详情加载失败：' + (e?.message || e))
  }
  try {
    relatedNotes.value = (await fetchNotes()).notes.filter(n => n.trigger_paper_id === p.id)
  } catch { relatedNotes.value = [] }
}

const fmtDate = (d: string | null) => d || '—'
</script>

<template>
  <div style="display:flex;height:100%">
    <div style="flex:1;padding:16px;overflow:auto">
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:12px">
        <h3 class="pa-title-serif" style="margin:0">📚 论文库</h3>
        <el-tag type="info">共 {{ papers.length }} 篇</el-tag>
        <el-input v-model="kw" placeholder="按标题/文件名/年份过滤" clearable style="width:260px" />
        <el-button :loading="loading" @click="load">刷新</el-button>
        <el-upload
          :show-file-list="false" :multiple="true" :auto-upload="false"
          accept=".pdf,.md,.txt,.markdown"
          :on-change="onUploadChange">
          <el-button type="primary">上传论文（可批量）</el-button>
        </el-upload>
      </div>

      <!-- 上传/arxiv 下载进度（全局，跨页保留） -->
      <TaskProgress :kinds="['upload', 'arxiv_download']" />

      <el-table :data="filtered()" border style="width:100%" v-loading="loading" max-height="70vh">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column label="标题" min-width="280">
          <template #default="{ row }">
            <el-link type="primary" @click="openDetail(row)">{{ row.title || '(无标题)' }}</el-link>
            <div style="font-size:12px;color:var(--muted)">{{ row.filename }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="year" label="年份" width="80" />
        <el-table-column prop="chunks" label="chunks" width="90" />
        <el-table-column label="报告" width="70">
          <template #default="{ row }"><el-tag :type="row.has_report?'success':'info'" size="small">{{ row.has_report?'有':'—' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="图节点" width="80">
          <template #default="{ row }"><el-tag :type="row.has_node?'success':'info'" size="small">{{ row.has_node?'有':'—' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="来源" width="80">
          <template #default="{ row }"><el-tag size="small">{{ row.source }}</el-tag></template>
        </el-table-column>
        <el-table-column label="操作" width="160">
          <template #default="{ row }">
            <el-link v-if="row.pdf_url" type="primary" :href="row.pdf_url" target="_blank" style="margin-right:8px">PDF</el-link>
            <el-button size="small" type="danger" @click="onDel(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailOpen" :title="detail?.title" size="480px" direction="rtl">
      <template v-if="detail">
        <p style="color:var(--muted)">{{ detail.year ?? '—' }} · {{ detail.source }} · {{ detail.chunks }} chunks</p>
        <h4>摘要</h4>
        <p style="font-size:13px;line-height:1.6">{{ detail.abstract || '—' }}</p>
        <h4>关键词</h4>
        <el-tag v-for="k in detail.top_keywords" :key="k" style="margin:2px">{{ k }}</el-tag>
        <h4 style="margin-top:12px">类型化实体</h4>
        <el-tag v-for="(e,i) in detail.top_entities" :key="i" type="info" style="margin:2px">
          {{ e.name }}<span style="opacity:.6"> · {{ e.type }}</span>
        </el-tag>
        <h4 style="margin-top:12px">LLM 七字段报告</h4>
        <el-descriptions v-if="detail.report && Object.keys(detail.report).length" :column="1" border size="small">
          <el-descriptions-item v-for="(v,k) in detail.report" :key="k" :label="String(k)">
            <span style="font-size:12px;white-space:pre-wrap">{{ typeof v==='string'?v:JSON.stringify(v) }}</span>
          </el-descriptions-item>
        </el-descriptions>
        <p v-else style="color:var(--muted);font-size:13px">无报告</p>
        <h4 style="margin-top:12px">相关札记</h4>
        <div v-if="relatedNotes.length">
          <router-link v-for="n in relatedNotes" :key="n.name" :to="`/notes?open=${encodeURIComponent(n.name)}`"
            class="pa-chip" style="margin:2px">{{ n.title }}</router-link>
        </div>
        <p v-else style="color:var(--muted);font-size:13px">无关联札记</p>
      </template>
    </el-drawer>
  </div>
</template>
