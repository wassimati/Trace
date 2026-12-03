/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_TRACE_DATA_MODE?: 'api' | 'mock'
}
interface ImportMeta {
  readonly env: ImportMetaEnv
}
