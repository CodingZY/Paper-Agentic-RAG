<script setup lang="ts">
defineProps<{ ico: string; name: string; sub?: string; to: string; isNew?: boolean }>()
</script>

<template>
  <router-link :to="to" class="ent pa-card" :class="{ new: isNew }">
    <div class="ico">{{ ico }}</div>
    <div class="nm">{{ name }}</div>
    <div class="sub" v-if="sub">{{ sub }}</div>
  </router-link>
</template>

<style scoped>
.ent {
  display: block;
  text-decoration: none;
  padding: 14px 6px;
  text-align: center;
  transition: transform 0.15s, box-shadow 0.15s;
}
.ent:hover { transform: translateY(-2px); }
.ent.new { border-style: dashed; border-color: var(--accent); background: var(--surface-2); }
.ico { font-size: 22px; }
.nm { font-size: 12px; color: var(--ink); margin-top: 4px; font-weight: 600; }
.sub { font-size: 9px; color: var(--muted); margin-top: 2px; }
</style>
