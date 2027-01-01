import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Fixed file names: web.py serves a fixed list and nothing else. `npm run dev` talks to a demo server (make demo).
const demo = process.env.DEMO ?? 'http://127.0.0.1:8801'
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, 'src') } },
  server: { host: '127.0.0.1', proxy: { '/api': { target: demo, changeOrigin: true } } },
  build: {
    outDir: '../oncall_agent/static', emptyOutDir: true, modulePreload: false, cssCodeSplit: false, assetsInlineLimit: 0,
    rollupOptions: { output: { entryFileNames: 'app.js', inlineDynamicImports: true, assetFileNames: a => (a.names?.[0]?.endsWith('.css') ? 'style.css' : '[name][extname]') } },
  },
})
