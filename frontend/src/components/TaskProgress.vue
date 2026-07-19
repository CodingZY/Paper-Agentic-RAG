<script setup lang="ts">
// 共享任务进度区：按 kind 过滤全局任务，跨页保留（stores/tasks）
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
// 阶段英文 → 中文短名（抽屉窄，短名一眼看全，不换行不截断）
const STAGE_LABEL: Record<string, string> = {
  queued: '排队', parsing: '解析', analyzing: '分析', extracting: '抽实体',
  chunking: '分块', embedding: '向量化', done: '完成',
  downloading: '下载', ingesting: '入库',
  arxiv_search: 'arxiv搜', reporting: '报告', graphing: '图谱',
}
function stageLabel(s: string) { return STAGE_LABEL[s] || s }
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
</script>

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
        <span v-if="t.label" style="font-size:12px;color:var(--muted);max-width:240px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ t.label }}</span>
        <span style="font-size:13px;color:var(--ink-2);flex:1">{{ t.msg || t.stage }}</span>
        <el-button text size="small" @click="clearTask(t.task_id)">清除</el-button>
      </div>
      <!-- 阶段步骤条：独立成行，中文短名，自适应抽屉宽度不截断 -->
      <el-steps v-if="!compact" :active="stageIndex(t.kind, t.stage)" align-center
        finish-status="success" :simple="true" style="margin-top:8px;width:100%">
        <el-step v-for="s in stages(t.kind).slice(1)" :key="s" :title="stageLabel(s)" />
      </el-steps>
      <!-- arxiv 下载入库清单 -->
      <div v-if="t.kind === 'arxiv_download' && t.status === 'done' && ingested(t).length"
        style="margin-top:8px;border-top:1px dashed var(--border);padding-top:6px">
        <div style="font-size:12px;color:var(--ink-2);margin-bottom:4px">
          已入库 {{ ingested(t).length }} 篇 →
          <router-link to="/papers" style="color:var(--accent)">去论文库查看</router-link>
        </div>
        <div v-for="(r, i) in ingested(t)" :key="i" style="font-size:12px;margin:2px 0;color:var(--ink)">
          <router-link :to="`/papers`" style="color:var(--accent)">[{{ r.paper_id }}]</router-link>
          {{ r.title || r.filename }}<span style="color:var(--muted)"> · {{ r.chunks ?? 0 }} chunks</span>
        </div>
      </div>
      <!-- yuque 导入清单（含 skipped/error） -->
      <div v-if="t.kind === 'yuque_import' && t.status === 'done' && yuqueResults(t).length"
        style="margin-top:8px;border-top:1px dashed var(--border);padding-top:6px">
        <div style="font-size:12px;color:var(--ink-2);margin-bottom:4px">
          处理 {{ yuqueResults(t).length }} 篇 →
          <router-link to="/papers" style="color:var(--accent)">去论文库查看</router-link>
        </div>
        <div v-for="(r, i) in yuqueResults(t)" :key="i" style="font-size:12px;margin:2px 0"
             :style="{color: r.paper_id ? 'var(--ink)' : 'var(--muted)'}">
          <span v-if="r.paper_id">
            <router-link :to="`/papers`" style="color:var(--accent)">[{{ r.paper_id }}]</router-link>
            {{ r.title }}<span style="color:var(--muted)"> · {{ r.chunks ?? 0 }} chunks</span>
          </span>
          <span v-else>
            ⏭ {{ r.title || r.slug }}
            <el-tag size="small" type="info" style="margin-left:4px">跳过</el-tag>
            <span style="color:var(--muted)">{{ r.reason || r.error }}</span>
          </span>
        </div>
      </div>
    </el-alert>
  </div>
</template>
