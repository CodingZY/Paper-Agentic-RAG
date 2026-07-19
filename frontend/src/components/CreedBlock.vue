<script setup lang="ts">
// 学习宣言：白天三句信条，夜里三句"该睡觉了"的玩心。随主题切换。
import { computed } from 'vue'
import { useTheme } from '../stores/theme'
const { effective } = useTheme()

const dayLines = [
  '做你想做的，直到被阻止。',
  '人生是一场消除模糊的比赛。',
  '一流的生活不是富有，而是觉知。',
]
const nightLines = [
  '还不睡觉！',
  '快去睡觉',
  '除非你在看论文 or 学习',
]
const lines = computed(() => effective.value === 'night' ? nightLines : dayLines)
</script>

<template>
  <div class="creed pa-creed">
    <div v-for="(l, i) in lines" :key="i" class="line">{{ l }}</div>
  </div>
</template>

<style scoped>
.creed { max-width: 520px; margin: 0 auto; }
.line { font-size: 16px; color: var(--accent-ink); line-height: 1.9; font-style: italic; }
.line + .line { border-top: 1px dashed var(--border-dash); padding-top: 8px; margin-top: 8px; }
</style>
