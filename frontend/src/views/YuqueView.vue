<template>
  <div style="max-width:900px;margin:20px auto">
    <h2>语雀导入</h2>
    <el-button type="primary" :loading="scanning" @click="scan">扫描语雀导出</el-button>
    <div v-if="books.length" style="margin-top:16px">
      <el-checkbox v-model="checkAll" :indeterminate="indeterminate" @change="onCheckAll">全选</el-checkbox>
      <div v-for="b in books" :key="b.file" style="margin-top:12px;border:1px solid #eee;padding:12px">
        <div style="font-weight:bold">{{ b.file }}（{{ b.doc_count }} 篇）</div>
        <el-checkbox-group v-model="selected" style="margin-top:8px">
          <div v-for="d in b.docs" :key="d.slug" style="margin:4px 0">
            <el-checkbox :label="`${b.file}|${d.slug}`">{{ d.title }}</el-checkbox>
          </div>
        </el-checkbox-group>
      </div>
      <el-button type="success" style="margin-top:16px" :disabled="!selected.length" @click="doImport">
        导入选中（{{ selected.length }}）
      </el-button>
    </div>
    <TaskProgress :kinds="['yuque_import']" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { scanYuque, importYuque, type YuqueBook } from '../api/yuque'
import { trackTask, useTasks } from '../stores/tasks'
import TaskProgress from '../components/TaskProgress.vue'

const scanning = ref(false)
const books = ref<YuqueBook[]>([])
const selected = ref<string[]>([])
const tasks = useTasks()

const allKeys = computed(() => books.value.flatMap(b => b.docs.map(d => `${b.file}|${d.slug}`)))
const checkAll = ref(false)
const indeterminate = computed(() => selected.value.length > 0 && selected.value.length < allKeys.value.length)

function onCheckAll(val: any) {
  selected.value = val ? allKeys.value : []
}
watch(selected, () => { checkAll.value = selected.value.length === allKeys.value.length })

async function scan() {
  scanning.value = true
  try {
    const r = await scanYuque()
    books.value = r.books
    selected.value = []
    ElMessage.success(`扫描到 ${r.count} 个 lakebook`)
  } catch (e: any) {
    ElMessage.error('扫描失败：' + (e.message || e))
  } finally { scanning.value = false }
}

async function doImport() {
  const docs = selected.value.map(k => {
    const [file, slug] = k.split('|')
    return { file, slug }
  })
  try {
    const r = await importYuque(docs)
    trackTask(r.task_id, 'yuque_import', `${r.count} 篇语雀笔记`)
    ElMessage.success(`已提交导入 ${r.count} 篇`)
  } catch (e: any) {
    ElMessage.error('导入失败：' + (e.message || e))
  }
}
</script>
