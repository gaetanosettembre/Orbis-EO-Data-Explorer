import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// During development the Vite dev server proxies API calls to the FastAPI backend.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
