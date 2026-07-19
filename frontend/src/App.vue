<script setup lang="ts">
// 顶层布局壳：导航 + 路由出口 + 主题切换
import { onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { initTheme } from './stores/theme'
import ThemeToggle from './components/ThemeToggle.vue'
import TaskDrawer from './components/TaskDrawer.vue'
const route = useRoute()
onMounted(initTheme)
</script>

<template>
  <el-container style="height: 100vh">
    <el-header class="topbar">
      <span class="brand">🌱 我的科研小世界</span>
      <el-tag class="brand-tag" effect="plain">个人研究助手</el-tag>
      <el-divider direction="vertical" />
      <router-link to="/home" class="nav" :class="{ active: route.path === '/home' }">首页</router-link>
      <router-link to="/papers" class="nav" :class="{ active: route.path.startsWith('/papers') }">📚 论文库</router-link>
      <router-link to="/arxiv" class="nav" :class="{ active: route.path.startsWith('/arxiv') }">🔍 arxiv</router-link>
      <router-link to="/yuque" class="nav" :class="{ active: route.path.startsWith('/yuque') }">📥 语雀</router-link>
      <router-link to="/chat" class="nav" :class="{ active: route.path.startsWith('/chat') }">💬 问答</router-link>
      <router-link to="/graph" class="nav" :class="{ active: route.path.startsWith('/graph') }">🕸️ 图谱</router-link>
      <router-link to="/notes" class="nav" :class="{ active: route.path.startsWith('/notes') }">💡 方法札记</router-link>
      <router-link to="/outputs" class="nav" :class="{ active: route.path.startsWith('/outputs') }">📄 文档</router-link>
      <span style="margin-left: auto; display: flex; align-items: center; gap: 10px">
        <ThemeToggle />
        <a href="http://localhost:8001/docs" target="_blank" class="nav">API 文档</a>
      </span>
    </el-header>
    <el-main style="padding: 0; background: var(--bg)">
      <router-view />
    </el-main>
    <TaskDrawer />
  </el-container>
</template>

<style scoped>
.topbar {
  display: flex;
  align-items: center;
  gap: 14px;
  border-bottom: 1px solid var(--border);
  background: var(--surface-2) !important;
}
.brand { font-family: var(--font-serif); font-weight: 700; font-size: 18px; color: var(--ink); }
.brand-tag { color: var(--accent) !important; border-color: var(--border) !important; }
.nav { text-decoration: none; color: var(--muted); font-size: 14px; padding: 4px 8px; border-radius: var(--radius-sm); transition: color 0.15s, background 0.15s; }
.nav:hover { color: var(--accent); }
.nav.active { color: var(--accent); background: var(--surface); font-weight: 600; }
</style>
