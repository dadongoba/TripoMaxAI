import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 产物直接落到 Python 包的 web/dist，由 AssetServer 以 127.0.0.1 提供。
// emptyOutDir 必须为 false：构建清理会触发本环境的文件删除守卫。
export default defineConfig({
  plugins: [vue()],
  base: '/',
  build: {
    outDir: fileURLToPath(new URL('../src/tripo_max_ai/ui/web/dist', import.meta.url)),
    emptyOutDir: false,
    assetsInlineLimit: 4096,
    chunkSizeWarningLimit: 600,
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
  },
})
