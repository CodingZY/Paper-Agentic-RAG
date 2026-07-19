<template>
  <!-- 右上角悬浮按钮：进行中任务数角标 -->
  <el-badge :value="activeCount" :hidden="activeCount === 0" :max="99"
            style="position:fixed;right:16px;top:72px;z-index:2000">
    <el-button circle type="primary" @click="drawer = !drawer" aria-label="任务进度">
      <span style="font-size:18px">📋</span>
    </el-button>
  </el-badge>
  <!-- 右侧抽屉：包 TaskProgress 显示所有 kind 任务 -->
  <el-drawer v-model="drawer" title="任务进度" direction="rtl" size="400px" :close-on-click-modal="true">
    <TaskProgress :kinds="['yuque_import', 'upload', 'arxiv_download']" />
    <div v-if="!activeCount && !doneCount" style="color:var(--muted);text-align:center;padding:20px">
      暂无任务
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { useTasks } from '../stores/tasks'
import TaskProgress from './TaskProgress.vue'

const drawer = ref(false)
const tasks = useTasks()

// 进行中任务数（角标）
const activeCount = computed(() =>
  tasks.items.filter(t => t.status !== 'done' && t.status !== 'failed').length)
// 已完成任务数（用于「暂无任务」判定）
const doneCount = computed(() =>
  tasks.items.filter(t => t.status === 'done' || t.status === 'failed').length)
</script>
