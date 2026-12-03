import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'
import globals from 'globals'
import tseslint from 'typescript-eslint'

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
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['@/mocks', '@/mocks/*', '**/mocks', '**/mocks/*'],
              message: 'Import data through @/api/client; it serves mocks in mock mode.',
            },
          ],
        },
      ],
    },
  },
  {
    // shadcn/ui primitives export variant helpers next to components by design.
    files: ['src/ui/primitives/**/*.tsx'],
    rules: { 'react-refresh/only-export-components': 'off' },
  },
])
