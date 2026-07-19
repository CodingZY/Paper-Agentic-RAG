<script setup lang="ts">
import type { Note } from '../api/notes'
defineProps<{ note: Note }>()
defineEmits<{ (e: 'open', name: string): void }>()
</script>

<template>
  <div class="method pa-card" @click="$emit('open', note.name)">
    <div class="tag pa-kicker">{{ note.tag }}</div>
    <h4 class="pa-title-serif">{{ note.title }}</h4>
    <p>{{ note.preview }}</p>
    <div class="foot" v-if="note.trigger_title">触发：{{ note.trigger_title }} · {{ note.created }}</div>
    <div class="foot" v-else>{{ note.created }}</div>
  </div>
</template>

<style scoped>
.method { padding: 14px; cursor: pointer; transition: transform 0.15s; }
.method:hover { transform: translateY(-2px); }
.tag { margin-bottom: 4px; }
h4 { margin: 4px 0 6px; font-size: 13px; }
p { font-size: 11px; color: var(--ink-2); line-height: 1.6; margin: 0; }
.foot { font-size: 9px; color: var(--muted); margin-top: 8px; }
</style>
