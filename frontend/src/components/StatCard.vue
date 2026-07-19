<script setup lang="ts">
defineProps<{ n: string | number; l: string }>()
</script>

<template>
  <div class="stat pa-card">
    <div class="n">{{ n }}</div>
    <div class="l">{{ l }}</div>
  </div>
</template>

<style scoped>
.stat { padding: 12px; text-align: center; }
.n { font-size: 22px; font-weight: 800; color: var(--accent); }
.l { font-size: 9px; color: var(--muted); letter-spacing: 1px; margin-top: 2px; }
</style>
