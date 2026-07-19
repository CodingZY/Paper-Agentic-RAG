<script setup lang="ts">
// 方法札记：左侧列表(tag 过滤) + 右侧编辑/预览。?open=<name> 自动载入。
import { ref, computed, onMounted } from 'vue'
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
    await saveNote({ title: title.value, tag: tag.value, content: content.value, trigger_paper_id: triggerPaperId.value || undefined })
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
