<script setup lang="ts">
// 顶层布局壳：导航 + 路由出口
import { useRoute } from 'vue-router'
import TaskDrawer from './components/TaskDrawer.vue'
const route = useRoute()
</script>

<template>
  <el-container style="height: 100vh">
    <el-header style="display:flex;align-items:center;gap:16px;border-bottom:1px solid #ebeef5;background:#fff">
      <span style="font-weight:700;font-size:18px">📄 paper_agent</span>
      <el-tag type="info" effect="plain">个人研究助手</el-tag>
      <el-divider direction="vertical" />
      <router-link to="/papers" class="nav" :class="{active: route.path.startsWith('/papers')}">📚 论文库</router-link>
      <router-link to="/arxiv" class="nav" :class="{active: route.path.startsWith('/arxiv')}">🔍 arxiv</router-link>
      <router-link to="/yuque" class="nav" :class="{active: route.path.startsWith('/yuque')}">📥 语雀导入</router-link>
      <router-link to="/chat" class="nav" :class="{active: route.path.startsWith('/chat')}">💬 问答</router-link>
      <router-link to="/graph" class="nav" :class="{active: route.path.startsWith('/graph')}">🕸️ 图谱</router-link>
      <router-link to="/outputs" class="nav" :class="{active: route.path.startsWith('/outputs')}">📄 文档</router-link>
      <a href="http://localhost:8001/docs" target="_blank" class="nav" style="margin-left:auto">API 文档</a>
    </el-header>
    <el-main style="padding:0">
      <router-view />
    </el-main>
    <TaskDrawer />
  </el-container>
</template>

<style scoped>
.nav { text-decoration: none; color: #606266; font-size: 14px; padding: 4px 8px; border-radius: 4px; }
.nav:hover { color: #409eff; }
.nav.active { color: #409eff; background: #ecf5ff; }
</style>

<style>
html, body, #app { margin: 0; height: 100%; }
</style>
