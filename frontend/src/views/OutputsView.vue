<script setup lang="ts">
// 输出文档管理（README「综述/创新/实验设计 md 存 output/，前端可视化管理」）
import { ref, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { fetchOutputs, fetchOutput, deleteOutput, type OutputDoc } from '../api/outputs'
import { renderMd } from '../utils/md'

const docs = ref<OutputDoc[]>([])
const loading = ref(false)
const current = ref<OutputDoc | null>(null)
const content = ref('')
const html = ref('')

async function load() {
  loading.value = true
  try { docs.value = (await fetchOutputs()).outputs }
  catch (e: any) { ElMessage.error('加载失败：' + (e?.message || e)) }
  finally { loading.value = false }
}
onMounted(load)
watch(content, c => { html.value = renderMd(c) })

async function open(d: OutputDoc) {
  current.value = d
  try {
    const r = await fetchOutput(d.name)
    content.value = r.content
  } catch (e: any) { ElMessage.error('读取失败：' + (e?.message || e)) }
}

async function onDel(d: OutputDoc) {
  try {
    await ElMessageBox.confirm(`删除「${d.title}」？`, '确认', { type: 'warning' })
    await deleteOutput(d.name)
    ElMessage.success('已删除')
    if (current.value?.name === d.name) { current.value = null; content.value = '' }
    load()
  } catch { /* 取消 */ }
}

const fmtTime = (t: number) => new Date(t * 1000).toLocaleString('zh-CN')
const fmtSize = (s: number) => s < 1024 ? `${s}B` : `${(s / 1024).toFixed(1)}KB`
</script>

<template>
  <div style="display:flex;height:100%">
    <div style="width:300px;border-right:1px solid var(--border);overflow:auto;padding:8px">
      <div style="display:flex;align-items:center;margin-bottom:8px">
        <h4 class="pa-title-serif" style="margin:0;flex:1">📄 文档</h4>
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
      </div>
      <div v-if="!docs.length && !loading" style="color:var(--muted);font-size:13px;padding:20px;text-align:center">
        暂无文档<br/><span style="font-size:12px">在「问答」页点「保存为文档」生成</span>
      </div>
      <div v-for="d in docs" :key="d.name"
        :style="{padding:'8px',cursor:'pointer',borderRadius:'4px',marginBottom:'4px',
          background: current?.name===d.name ? 'var(--surface-2)' : 'transparent'}"
        @click="open(d)">
        <div style="font-size:13px;font-weight:500">{{ d.title }}</div>
        <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--muted)">
          <span>{{ fmtTime(d.mtime) }}</span>
          <span>
            {{ fmtSize(d.size) }}
            <el-button text size="small" type="danger" @click.stop="onDel(d)">删</el-button>
          </span>
        </div>
      </div>
    </div>
    <div style="flex:1;overflow:auto;padding:20px">
      <div v-if="!current" style="color:var(--muted);text-align:center;padding:80px">
        选择左侧文档查看内容
      </div>
      <div v-else>
        <h2 class="pa-title-serif">{{ current.title }}</h2>
        <div class="md-body" v-html="html"></div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.md-body :deep(h1),.md-body :deep(h2){margin:12px 0 8px}
.md-body :deep(p){line-height:1.7;margin:6px 0}
.md-body :deep(code){background:var(--surface-2);padding:1px 4px;border-radius:3px}
.md-body :deep(pre){background:var(--surface-2);padding:8px;border-radius:4px;overflow:auto}
</style>
