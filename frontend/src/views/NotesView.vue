<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { fetchNotes, type Note } from '../api/notes'
const route = useRoute()
const notes = ref<Note[]>([])
onMounted(async () => { notes.value = (await fetchNotes()).notes })
</script>
<template>
  <div style="padding: 24px">
    <h3 class="pa-title-serif">💡 方法札记</h3>
    <div v-for="n in notes" :key="n.name">{{ n.title }}</div>
  </div>
</template>
