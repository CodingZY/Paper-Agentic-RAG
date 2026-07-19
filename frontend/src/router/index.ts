import { createRouter, createWebHistory } from 'vue-router'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/home' },
    { path: '/home', name: 'home', component: () => import('../views/HomeView.vue') },
    { path: '/notes', name: 'notes', component: () => import('../views/NotesView.vue') },
    { path: '/papers', name: 'papers', component: () => import('../views/PapersView.vue') },
    { path: '/arxiv', name: 'arxiv', component: () => import('../views/ArxivView.vue') },
    { path: '/yuque', name: 'yuque', component: () => import('../views/YuqueView.vue') },
    { path: '/chat', name: 'chat', component: () => import('../views/ChatView.vue') },
    { path: '/graph', name: 'graph', component: () => import('../views/GraphView.vue') },
    { path: '/outputs', name: 'outputs', component: () => import('../views/OutputsView.vue') },
  ],
})
