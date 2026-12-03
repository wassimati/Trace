/**
 * DEV-ONLY preview of Aya 2's workspace panels on labelled FIXTURE data.
 * Open http://localhost:5173/src/features/graph/preview/preview.html with `npm run dev`.
 * Not part of the production build (Vite builds index.html only) and never the demo.
 */
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@/styles/index.css'
import { PreviewApp } from './PreviewApp'

const root = document.getElementById('root')
if (root) {
  createRoot(root).render(
    <StrictMode>
      <PreviewApp />
    </StrictMode>,
  )
}
