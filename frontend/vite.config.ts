import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { configDefaults, defineConfig } from 'vitest/config'

export default defineConfig(({ command, mode }) => {
  const simulation = command === 'serve' && mode === 'simulation'
  const env = simulation ? loadEnv(mode, process.cwd(), 'MEMORIA_API_TARGET') : process.env
  const target = env.MEMORIA_API_TARGET || 'http://127.0.0.1:8010'
  const archiveHeaders = { 'X-Memoria-Archive': 'required' }
  return {
    plugins: [
      react(),
      simulation && {
        name: 'verify-demo-archive',
        async configureServer() {
          const response = await fetch(new URL('/health', target), {
            headers: archiveHeaders,
            signal: AbortSignal.timeout(5000),
          }).catch(() => null)
          if (!response?.ok || response.headers.get('X-Memoria-Archive') !== 'active') {
            throw new Error(
              'Local demo requires an active archive. Set MEMORIA_SIMULATION_FILE on the backend and check MEMORIA_API_TARGET.',
            )
          }
        },
      },
    ],
    server: { proxy: { '/api': simulation ? { target, headers: archiveHeaders } : target } },
    test: {
      exclude: [...configDefaults.exclude, 'e2e/**'],
      coverage: {
        provider: 'v8',
        include: ['src/features/progress/**/*.{ts,tsx}', 'src/lib/httpApi.ts'],
        exclude: ['**/*.test.*'],
        reporter: ['text', 'json-summary'],
      },
      environment: 'happy-dom',
      environmentOptions: {
        happyDOM: { settings: { navigation: { disableChildPageNavigation: true } } },
      },
    },
  }
})
