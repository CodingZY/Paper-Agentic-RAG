<template>
  <div style="max-width:900px;margin:20px auto">
    <h2>语雀导入</h2>
    <div v-if="scanLoading" style="color:#888">加载语雀导出…</div>
    <el-collapse v-else v-model="activeBook" style="margin-top:12px">
      <el-collapse-item v-for="b in books" :key="b.file" :name="b.file">
        <template #title><b>{{ b.file }}</b>（{{ b.doc_count }} 篇）</template>
        <el-checkbox-group v-model="selected">
          <div v-for="d in b.docs" :key="d.slug" style="margin:4px 0">
            <el-checkbox :label="`${b.file}|${d.slug}`" :disabled="d.imported">
              {{ d.title }}
              <el-tag v-if="d.imported" size="small" type="info" style="margin-left:8px">已导入</el-tag>
              <el-button v-if="d.imported" link type="warning" size="small" style="margin-left:8px"
                         :loading="d._reimporting" @click.prevent="reimport(b.file, d)">重新导入</el-button>
            </el-checkbox>
          </div>
        </el-checkbox-group>
      </el-collapse-item>
    </el-collapse>
    <el-button type="primary" style="margin-top:16px" :disabled="!selected.length" :loading="prechecking"
               @click="doPrecheck">预检匹配（{{ selected.length }}）</el-button>

    <!-- 预检 + 确认弹窗 -->
    <el-dialog v-model="checkDlg" title="匹配确认" width="780px" :close-on-click-modal="false">
      <div v-if="prechecking" style="text-align:center;color:#888;padding:20px">arxiv 检索中…</div>
      <div v-else>
        <div v-for="(it, idx) in checkItems" :key="it.slug" style="margin:12px 0;border:1px solid #eee;padding:10px">
          <div>
            <el-tag :type="it.matched ? 'success' : 'danger'" size="small">{{ it.matched ? '✓匹配' : '⚠不符' }}</el-tag>
            <span style="margin-left:8px">语雀：{{ it.yuque_title }}</span>
          </div>
          <div style="margin-top:6px;color:#666">arxiv 命中：{{ it.arxiv_title || '（未找到）' }} <span v-if="it.aid">[{{ it.aid }}]</span></div>
          <!-- 不符时纠错 -->
          <div v-if="!it.matched" style="margin-top:8px">
            <el-input v-model="it._query" placeholder="输入 arxiv id 或论文标题重搜" style="width:360px" />
            <el-button size="small" :loading="it._reloading" @click="recheckOne(idx, false)">按名字重搜</el-button>
            <el-button size="small" :loading="it._reloading" @click="recheckOne(idx, true)">按 id 重搜</el-button>
          </div>
          <div style="margin-top:8px">
            <el-checkbox v-model="it._import">导入此篇</el-checkbox>
            <span v-if="it._import && it.aid" style="margin-left:8px;color:#67c23a">将用 aid={{ it.aid }} 精确入库</span>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="checkDlg = false">取消</el-button>
        <el-button type="success" :disabled="!importableCount" :loading="importing"
                   @click="doImport">确认导入（{{ importableCount }}）</el-button>
      </template>
    </el-dialog>

    <!-- 导入进度 -->
    <el-dialog v-model="progDlg" title="导入进度" width="560px" :close-on-click-modal="false" :show-close="false">
      <div v-if="taskStatus">
        <el-steps :active="stageIdx(taskStatus.stage)" finish-status="success">
          <el-step title="arxiv搜" /><el-step title="分块" /><el-step title="向量化" />
          <el-step title="报告" /><el-step title="图谱" />
        </el-steps>
        <div style="margin-top:12px;color:#666">{{ taskStatus.msg }}</div>
        <div v-if="taskStatus.status === 'done'" style="margin-top:8px;color:#67c23a">
          完成：{{ doneCount }} 篇入库</div>
      </div>
      <template #footer>
        <el-button v-if="taskStatus && taskStatus.status === 'done'" type="primary" @click="finishImport">完成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { scanYuque, precheckYuque, recheckYuque, importYuque, type YuqueBook, type YuqueDoc, type PrecheckItem } from '../api/yuque'
import { trackTask, useTasks } from '../stores/tasks'
import { pollTask, deletePaper, type TaskStatus } from '../api/papers'

const books = ref<YuqueBook[]>([])
const activeBook = ref<string[]>([])
const selected = ref<string[]>([])
const scanLoading = ref(true)

const checkDlg = ref(false)
const prechecking = ref(false)
interface CheckRow extends PrecheckItem { _query: string; _reloading: boolean; _import: boolean }
const checkItems = ref<CheckRow[]>([])

const progDlg = ref(false)
const importing = ref(false)
const taskStatus = ref<TaskStatus | null>(null)
let pollTimer: ReturnType<typeof setInterval> | null = null

const importableCount = computed(() => checkItems.value.filter(it => it._import && it.aid).length)
const doneCount = computed(() => taskStatus.value?.paper_ids?.length ?? 0)

const STAGES = ['arxiv_search', 'chunking', 'embedding', 'reporting', 'graphing', 'extracting']
function stageIdx(s: string) { return Math.max(0, STAGES.indexOf(s)) }

async function loadScan() {
  scanLoading.value = true
  try {
    const r = await scanYuque()
    books.value = r.books
    if (books.value.length) activeBook.value = [books.value[0].file]
  } catch (e: any) { ElMessage.error('加载失败：' + (e.message || e)) }
  finally { scanLoading.value = false }
}
onMounted(loadScan)

async function reimport(file: string, d: any) {
  const pid = d.imported_paper_id
  if (!pid) { ElMessage.warning('缺少 paper_id，无法删除'); return }
  try {
    await ElMessageBox.confirm(
      `确认删除已导入的「${d.title}」并重新导入？将先从论文库删除该论文（含 chunks/报告/图谱连边/向量），再可重新预检导入。`,
      '重新导入', { type: 'warning', confirmButtonText: '删除并重新导入', cancelButtonText: '取消' })
  } catch { return }
  d._reimporting = true
  try {
    await deletePaper(pid)
    ElMessage.success('已删除，可重新导入该篇')
    await loadScan()   // 刷新后该 slug 不再 imported → 可勾选
  } catch (e: any) { ElMessage.error('删除失败：' + (e.message || e)) }
  finally { d._reimporting = false }
}

async function doPrecheck() {
  prechecking.value = true
  checkDlg.value = true
  const docs = selected.value.map(k => { const [file, slug] = k.split('|'); return { file, slug } })
  try {
    const r = await precheckYuque(docs)
    checkItems.value = r.items.map(it => ({ ...it, _query: '', _reloading: false, _import: it.matched }))
  } catch (e: any) { ElMessage.error('预检失败：' + (e.message || e)) }
  finally { prechecking.value = false }
}

async function recheckOne(idx: number, is_id: boolean) {
  const it = checkItems.value[idx]
  if (!it._query.trim()) { ElMessage.warning('请输入 arxiv id 或标题'); return }
  it._reloading = true
  try {
    const r = await recheckYuque(it._query.trim(), is_id)
    it.arxiv_title = r.arxiv_title; it.aid = r.aid; it.abstract = r.abstract
    it.matched = r.arxiv_title ? matchTitle(it.yuque_title, r.arxiv_title) : false
    if (!r.arxiv_title) ElMessage.warning('未搜到，请换 id/标题')
  } catch (e: any) { ElMessage.error('重搜失败：' + (e.message || e)) }
  finally { it._reloading = false }
}
// 前端简单匹配判定（与后端 title_match 一致逻辑，仅用于显示）
function matchTitle(a: string, b: string): boolean {
  const ta = new Set((a.match(/[A-Za-z]+/g) || []).filter(w => w.length >= 2).map(w => w.toLowerCase()))
  const tb = new Set((b.match(/[A-Za-z]+/g) || []).filter(w => w.length >= 2).map(w => w.toLowerCase()))
  if (!ta.size || !tb.size) return false
  return (ta.size && tb.size && [...ta].filter(x => tb.has(x)).length / new Set([...ta, ...tb]).size) >= 0.6
}

async function doImport() {
  importing.value = true
  const docs = checkItems.value.filter(it => it._import && it.aid).map(it => {
    const file = selected.value.find(k => k.endsWith('|' + it.slug))?.split('|')[0] || ''
    return { file, slug: it.slug, aid: it.aid }
  })
  try {
    const r = await importYuque(docs)
    trackTask(r.task_id, 'yuque_import', `${r.count} 篇`)
    checkDlg.value = false
    progDlg.value = true
    pollTask(r.task_id).then(t => { taskStatus.value = t })  // 初始
    pollTimer = setInterval(async () => {
      const t = await pollTask(r.task_id)
      taskStatus.value = t
      if (t.status === 'done' || t.status === 'failed') {
        if (pollTimer) { clearInterval(pollTimer); pollTimer = null }
        if (t.status === 'done') { await loadScan(); selected.value = [] }
      }
    }, 2000)
  } catch (e: any) { ElMessage.error('导入失败：' + (e.message || e)); importing.value = false }
}

function finishImport() {
  progDlg.value = false; importing.value = false; taskStatus.value = null
}
onUnmounted(() => { if (pollTimer) clearInterval(pollTimer) })
</script>
