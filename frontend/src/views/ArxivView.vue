<script setup lang="ts">
// arxiv 联网检索下载（README「arxiv 检索下载模块」）
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { searchArxiv, downloadArxiv, type ArxivResult } from '../api/arxiv'
import { trackTask } from '../stores/tasks'
import TaskProgress from '../components/TaskProgress.vue'

const question = ref('')
const query = ref('')
const searching = ref(false)
const results = ref<ArxivResult[]>([])
const usedQuery = ref('')

async function doSearch() {
  if (!question.value.trim() && !query.value.trim()) {
    ElMessage.warning('请输入提问或检索式'); return
  }
  searching.value = true; results.value = []
  try {
    const r = await searchArxiv(question.value || undefined, query.value || undefined)
    results.value = r.results; usedQuery.value = r.query
    if (!r.count) ElMessage.info('cutoff 内无结果')
  } catch (e: any) {
    ElMessage.error('检索失败：' + (e?.message || e))
  } finally { searching.value = false }
}

async function downloadOne(r: ArxivResult) {
  await startDownload({ aid: r.aid })
}
async function downloadByQuery() {
  if (!usedQuery.value) { ElMessage.warning('请先检索'); return }
  await startDownload({ query: usedQuery.value })
}

async function startDownload(req: any) {
  try {
    const r = await downloadArxiv(req)
    ElMessage.success('已提交下载任务')
    trackTask(r.task_id, 'arxiv_download', req.aid || req.query || req.question || '')
  } catch (e: any) {
    ElMessage.error('提交失败：' + (e?.message || e))
  }
}
</script>

<template>
  <div style="padding:16px;overflow:auto;height:100%">
    <h3 class="pa-title-serif">🔍 arxiv 联网检索</h3>
    <p style="color:var(--muted);font-size:13px">
      提问会被 LLM 转成 arxiv 检索式（cat: + ti:/abs: + AND/OR），只检索近 3 年（cutoff）。
    </p>

    <el-input v-model="question" type="textarea" :rows="2"
      placeholder="例：近3年开放词汇目标检测顶会主流技术路线演化" style="margin-bottom:8px" />
    <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">
      <el-input v-model="query" placeholder="或直接填检索式：cat:cs.CV AND ti:&quot;object detection&quot;"
        style="flex:1" />
      <el-button type="primary" :loading="searching" @click="doSearch">检索预览</el-button>
      <el-button @click="downloadByQuery" :disabled="!usedQuery">按当前检索式下载入库</el-button>
    </div>
    <div v-if="usedQuery" style="font-size:12px;color:var(--muted);margin-bottom:12px">
      实际检索式：<code>{{ usedQuery }}</code>
    </div>

    <!-- 下载入库进度（全局，跨页保留；含入库清单 + 去论文库入口） -->
    <TaskProgress :kinds="['arxiv_download']" />

    <el-table v-if="results.length" :data="results" border max-height="60vh">
      <el-table-column label="标题" min-width="300">
        <template #default="{ row }">
          <el-link type="primary" :href="row.pdf_url" target="_blank">{{ row.title }}</el-link>
          <div style="font-size:12px;color:var(--muted)">{{ row.published }} · {{ row.aid }}</div>
        </template>
      </el-table-column>
      <el-table-column label="摘要" min-width="400">
        <template #default="{ row }">
          <span style="font-size:12px;color:var(--ink-2)">{{ row.abstract.slice(0,180) }}…</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="120">
        <template #default="{ row }">
          <el-button size="small" type="primary" @click="downloadOne(row)">下载入库</el-button>
        </template>
      </el-table-column>
    </el-table>
    <div v-else-if="!searching" style="color:var(--muted);padding:40px;text-align:center">
      输入提问后检索，结果会显示在此（仅近 3 年）
    </div>
  </div>
</template>
