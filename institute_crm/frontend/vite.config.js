import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  test: {
    environment: 'jsdom',
    globals: true,
    include: ['src/**/*.test.{js,jsx}'],
    // Avoid dependency-file contention and false test timeouts in this large MUI suite.
    maxWorkers: 1,
    minWorkers: 1,
    testTimeout: 15000,
  },
})
