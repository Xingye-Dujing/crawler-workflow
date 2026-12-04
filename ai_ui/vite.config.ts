import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The built page is served by Flask at /ai2; assets keep the static prefix so one route is enough.
export default defineConfig({
  plugins: [react()],
  base: '/static/ai2/',
  build: {
    outDir: '../backend/static/ai2',
    emptyOutDir: true,
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:5000' },
  },
})
