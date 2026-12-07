import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
// @ts-expect-error The shared preview helper is distributed as JavaScript.
import { frontendPreviewHmr } from '../../../scripts/frontend-preview-vite.mjs'

const sourcePath = (path: string) => fileURLToPath(new URL(path, import.meta.url))
const sharedUi = sourcePath('../../../packages/platform-ui/src')
const platformUi = process.env.MJ_PLATFORM_UI_PATH || (existsSync(sharedUi) ? sharedUi : '/platform-ui/src')

export default defineConfig({
  base: '/form-designer/',
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: {
      '@platform-ui': platformUi,
      '@lucide/vue': sourcePath('./node_modules/@lucide/vue/dist/esm/lucide-vue.mjs'),
      vue: sourcePath('./node_modules/vue/dist/vue.runtime.esm-bundler.js'),
    },
    dedupe: ['vue', '@lucide/vue'],
  },
  server: {
    host: '127.0.0.1',
    hmr: frontendPreviewHmr('form-designer'),
    fs: { allow: [sourcePath('../../..'), platformUi] },
  },
})
