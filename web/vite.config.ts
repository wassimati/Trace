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
    alias: [
      // tests render routes synchronously: eager page registry instead of the lazy one (src/app/pages.ts)
      ...(process.env.VITEST
        ? [{ find: /^@\/app\/pages$/, replacement: path.resolve(import.meta.dirname, 'src/app/pages.eager.ts') }]
        : []),
      { find: '@', replacement: path.resolve(import.meta.dirname, 'src') },
    ],
  },
  server: {
    port: 5173,
    strictPort: true, // fail loudly if 5173 is taken instead of silently moving
    proxy: {
      '/api': { target: apiTarget, changeOrigin: false },
    },
  },
  preview: { port: 4173, strictPort: true },
  build: {
    rollupOptions: {
      output: {
        // Long-lived vendor code in its own chunks: React (every page), React Flow (graph only).
        // A chunk also takes in its package's dependencies. React Flow depends on zustand, which
        // the workspace store uses on every page, so zustand goes with React; otherwise every page
        // would have to load the React Flow chunk.
        manualChunks(id) {
          if (/[\\/]node_modules[\\/](react|react-dom|scheduler|zustand|use-sync-external-store)[\\/]/.test(id))
            return 'react'
          if (/[\\/]node_modules[\\/]@xyflow[\\/]/.test(id)) return 'react-flow'
        },
      },
    },
  },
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
