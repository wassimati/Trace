import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'
import globals from 'globals'
import tseslint from 'typescript-eslint'

// Layer rules (docs/architecture/frontend-architecture.md): ui <- widgets <- features <- app.
// A later block replaces `no-restricted-imports` for its files, so every block lists all patterns.
const MOCKS = {
  group: ['@/mocks', '@/mocks/*', '**/mocks', '**/mocks/*'],
  message: 'Import data through @/api/client; it serves mocks in mock mode.',
}
const MAPLIBRE = {
  name: 'maplibre-gl',
  message: 'Only src/ui/map/GeoMap.tsx imports the map library (lazy chunk); use @/ui/map.',
}
const restrict = (...patterns) => ['error', { patterns: [MOCKS, ...patterns], paths: [MAPLIBRE] }]
const NOT_APP = { group: ['@/app', '@/app/*'], message: 'Lower layers do not import the app shell.' }
const NOT_FEATURES = { group: ['@/features/*'], message: 'Lower layers do not import features (owner modules).' }
const NOT_WIDGETS = { group: ['@/widgets/*'], message: 'Shared UI does not import widgets.' }
const NOT_DATA = {
  group: ['@/api/*', '@/state/*', '!@/api/types'],
  message: 'Shared UI has no data access: pass data in as props.',
}

export default defineConfig([
  globalIgnores(['dist', 'coverage', 'playwright-report', 'test-results', 'src/api/generated']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: { ecmaVersion: 2023, globals: { ...globals.browser, ...globals.node } },
  },
  {
    // Screens get mock data only through src/api/client.ts (FE-02).
    files: ['src/**/*.{ts,tsx}'],
    ignores: [
      'src/api/client.ts',
      'src/mocks/**',
      'src/**/*.test.{ts,tsx}',
      'src/test/**',
      // Aya 2's dev-only fixture preview (separate HTML entry, never in the production build)
      // and her test helpers read the labelled fixtures directly.
      'src/features/graph/preview/**',
      'src/features/graph/testing/**',
    ],
    rules: { 'no-restricted-imports': restrict() },
  },
  {
    files: ['src/ui/**/*.{ts,tsx}'],
    ignores: ['src/ui/**/*.test.{ts,tsx}', 'src/ui/map/GeoMap.tsx'],
    rules: { 'no-restricted-imports': restrict(NOT_APP, NOT_FEATURES, NOT_WIDGETS, NOT_DATA) },
  },
  {
    // the one file that may import the map library
    files: ['src/ui/map/GeoMap.tsx'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [MOCKS, NOT_APP, NOT_FEATURES, NOT_WIDGETS, NOT_DATA] }],
    },
  },
  {
    files: ['src/widgets/**/*.{ts,tsx}'],
    ignores: ['src/widgets/**/*.test.{ts,tsx}'],
    rules: { 'no-restricted-imports': restrict(NOT_APP, NOT_FEATURES) },
  },
  {
    files: ['src/features/**/*.{ts,tsx}'],
    ignores: [
      'src/features/**/*.test.{ts,tsx}',
      'src/features/graph/preview/**',
      'src/features/graph/testing/**',
      // existing exception: reads the sign-in return key owned by the shell (to move into src/state)
      'src/features/account/PracticeSignIn.tsx',
    ],
    rules: { 'no-restricted-imports': restrict(NOT_APP) },
  },
  {
    // shadcn/ui primitives export variant helpers next to components by design.
    files: ['src/ui/primitives/**/*.tsx'],
    rules: { 'react-refresh/only-export-components': 'off' },
  },
])
