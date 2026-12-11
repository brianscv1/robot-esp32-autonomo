import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// En desarrollo (npm run dev) las llamadas /api van al gateway de docker compose.
export default defineConfig({
  plugins: [vue()],
  server: { proxy: { '/api': 'http://localhost:8088' } },
})
