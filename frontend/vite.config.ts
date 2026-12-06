import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/devices': 'http://127.0.0.1:8001',
      '/analytics': 'http://127.0.0.1:8001',
      '/auth': 'http://127.0.0.1:8001',
    },
  },
})
