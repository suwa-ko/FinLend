import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// FinLend Web 前端构建配置
export default defineConfig(({ mode }) => ({
  base: mode === 'android' ? process.env.VITE_ANDROID_ASSET_BASE || '/mobile/' : '/',
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.VITE_API_TARGET || `http://127.0.0.1:${mode === 'mock' ? 8301 : 8000}`,
        changeOrigin: true
      }
    }
  },
  build: {
    outDir: 'dist',
    target: mode === 'android' ? 'chrome80' : undefined,
    rolldownOptions: mode === 'android' ? { output: { codeSplitting: false } } : undefined,
    chunkSizeWarningLimit: 1500
  }
}))
