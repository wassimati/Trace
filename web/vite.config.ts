/// <reference types="vitest/config" />
import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Backend target for the dev proxy. Same-origin in production (FastAPI serves dist/).
const apiTarget = process.env.TRACE_API_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, 'src') },
  },
  server: {
    port: 5173,
    strictPort: true, // fail loudly if 5173 is taken instead of silently moving
    proxy: {
      '/api': { target: apiTarget, changeOrigin: false },
    },
  },
  preview: { port: 4173, strictPort: true },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
    css: false,
    // GitHub's 2-vCPU Linux runners render the first jsdom test of a file far slower than a
    // laptop; the 5 s default timed out tests whose own waits are 5 s (see docs/decisions.md).
    testTimeout: 15_000,
  },
})
