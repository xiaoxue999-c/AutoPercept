import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      // 只有 API 请求走代理，/login / /chat / 等 SPA 路由全由 Vite 自己 fallback 到 index.html
      '/api': 'http://127.0.0.1:7860',
    },
  },
})
