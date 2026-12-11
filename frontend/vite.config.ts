/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// `npm run build` writes into the Python package so `orbis serve` serves the UI itself.
// During development (`npm run dev`) the Vite server proxies API calls to FastAPI.
export default defineConfig({
  plugins: [react()],
  worker: { format: 'es' },
  build: {
    outDir: '../backend/src/orbis/static',
    emptyOutDir: true,
    chunkSizeWarningLimit: 1600, // MapLibre alone is ~1 MB
  },
  test: {
    include: ['src/**/*.test.ts'], // e2e/ belongs to Playwright
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
