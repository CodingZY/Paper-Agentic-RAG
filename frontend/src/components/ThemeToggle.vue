<script setup lang="ts">
import { useTheme } from '../stores/theme'
const { mode, effective, setOverride } = useTheme()
function toggle() {
  // 在三态间切：auto → 强制当前反色 → 回 auto
  if (mode.value === 'auto') setOverride(effective.value === 'day' ? 'night' : 'day')
  else setOverride('auto')
}
</script>

<template>
  <el-tooltip :content="mode === 'auto' ? '按时辰自动（点击固定）' : `已固定${effective === 'day' ? '白天' : '夜里'}（点击恢复自动）`" placement="bottom">
    <el-button text @click="toggle" style="font-size: 16px; padding: 4px 8px">
      {{ effective === 'day' ? '☀️' : '🌙' }}
    </el-button>
  </el-tooltip>
</template>
