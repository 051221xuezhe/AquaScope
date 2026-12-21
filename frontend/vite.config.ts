import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

const apiBase = process.env.AQUASCOPE_API_BASE ?? 'http://127.0.0.1:8000'

const apiProxy = {
  '/api': {
    target: apiBase,
    changeOrigin: true,
  },
}

export default defineConfig({
  plugins: [vue()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: apiProxy,
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    strictPort: true,
    proxy: apiProxy,
  },
  test: {
    environment: 'jsdom',
    globals: true,
    include: ['src/**/*.test.ts'],
    setupFiles: ['src/test/setup.ts'],
  },
})
