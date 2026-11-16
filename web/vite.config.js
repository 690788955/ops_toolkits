import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  base: '/',
  plugins: [react()],
  build: {
    outDir: '../internal/server/web',
    emptyOutDir: true
  },
  server: {
    // 编辑器落地文件时会先在同目录建一个 .*.tmpdir 临时文件再原子替换。
    // 这些临时文件必须在 watch 之外：它们在 readdir 和 watch 之间就被换走，
    // Node 会抛 EBUSY，而 Vite 的 watcher 是 'error' 事件直接崩进程。
    watch: {
      ignored: ['**/*.tmpdir/**', '**/*.tmp', '**/.*.tmpdir/**']
    },
    proxy: {
      // 目标可用 VITE_API_PROXY 覆盖：本地 go 服务不一定跑在 8080。
      // token 由代理注入，前端代码里不需要出现任何口令。
      '/api': {
        target: process.env.VITE_API_PROXY || 'http://localhost:8080',
        changeOrigin: true,
        headers: {
          ...(process.env.VITE_API_TOKEN ? { 'X-Ops-Token': process.env.VITE_API_TOKEN } : {})
        }
      }
    }
  },
  test: {
    // 各测试文件用 `// @vitest-environment jsdom` 自行声明环境；
    // 这里只负责注入全局 setup，消除 React act() 告警噪声。
    setupFiles: ['./src/test/setup.js']
  }
})
