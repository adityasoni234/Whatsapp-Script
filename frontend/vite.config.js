import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import fs from 'node:fs'
import path from 'node:path'

// Dev only: the backend token lives in ../data/.api_token and is attached by the proxy, so it never reaches git
// or the browser bundle. (In production the backend injects it into the page it serves.)
const tokenFile = path.resolve(__dirname, '../data/.api_token')
const readToken = () => {
  try { return process.env.WA_API_TOKEN || fs.readFileSync(tokenFile, 'utf8').trim() } catch { return '' }
}

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${process.env.WA_PORT || 8000}`,
        changeOrigin: false,
        configure: (proxy) => proxy.on('proxyReq', (req) => req.setHeader('X-API-Token', readToken())),
      },
    },
  },
  test: { include: ['../tests/frontend/**/*.test.js'], environment: 'node' },
})
