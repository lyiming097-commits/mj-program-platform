import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { prototypePreviewRuntime } from './build/prototype-preview-runtime';
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");

// Babel's AST helpers run in the browser; these optional build flags are disabled.
const folderCompilerFlags = { 'process.env.BABEL_8_BREAKING': 'false', 'process.env.BABEL_TYPES_8_BREAKING': 'false', 'process.env.IS_PUBLISH': 'false' };
export default defineConfig({ define: folderCompilerFlags, worker: { format: 'es', plugins: () => [prototypePreviewRuntime(__dirname)] }, optimizeDeps: { esbuildOptions: { define: folderCompilerFlags } },
  base: "/prototype-management/",
  plugins: [vue(), tailwindcss(), prototypePreviewRuntime(__dirname)],
  resolve: {
    alias: [
      // assistant-ui's shared runtime uses the standalone hook shim in Vue.
      { find: /^react\/compiler-runtime$/, replacement: "@assistant-ui/tap/standalone-shim/compiler-runtime" },
      { find: /^react$/, replacement: "@assistant-ui/tap/standalone-shim" },
      { find: "@", replacement: path.resolve(__dirname, "./src") },
      { find: "@platform-ui", replacement: platformUiPath },
      { find: "@lucide/vue", replacement: path.resolve(localNodeModulesPath, "@lucide/vue/dist/esm/lucide-vue.mjs") },
      { find: "vue", replacement: path.resolve(localNodeModulesPath, "vue/dist/vue.runtime.esm-bundler.js") },
    ],
    dedupe: ["vue", "@lucide/vue"],
  },
  server: { host: "0.0.0.0", hmr: frontendPreviewHmr("prototype-management"),
    // Generated browser-test files must not exhaust the shared host's inotify budget.
    watch: { ignored: ["**/tests/**", "**/test-results/**", "**/playwright-report/**", "**/dist/**"] },
    proxy: process.env.MJ_FRONTEND_PREVIEW !== "1" && process.env.BACKEND_PROXY_TARGET ? {
      "/api/prototype-management": { target: process.env.BACKEND_PROXY_TARGET, changeOrigin: true },
      "/api/auth": { target: process.env.AUTH_PROXY_TARGET || process.env.BACKEND_PROXY_TARGET, changeOrigin: true },
    } : undefined, fs: { allow: [path.resolve(__dirname, "../../.."), "/platform-ui"] } },
});
