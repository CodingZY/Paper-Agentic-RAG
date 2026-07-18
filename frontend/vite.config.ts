import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 后端 FastAPI（backend/main.py 默认 8001），dev 时代理 /api 与 /static
// target 用 127.0.0.1 而非 localhost：Windows 上 localhost 可能解析到 IPv6 ::1，
// 而后端监听 IPv4 0.0.0.0（无 ::1），会导致 vite 代理连接被拒 → 浏览器 "Failed to fetch"。
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8001', changeOrigin: true },
      '/static': { target: 'http://127.0.0.1:8001', changeOrigin: true },
    },
  },
})
