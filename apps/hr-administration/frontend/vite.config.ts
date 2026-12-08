import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import { pathToFileURL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");
const previewHmrModule = pathToFileURL(path.resolve(__dirname, "../../../scripts/frontend-preview-vite.mjs"));
const appBase = "/hr-administration/";
const workspacePreview = process.env.MJ_FRONTEND_PREVIEW === "1";

export default defineConfig(async () => ({
  base: appBase,
  plugins: [vue(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@platform-ui": platformUiPath,
      "@lucide/vue": path.resolve(localNodeModulesPath, "@lucide/vue/dist/esm/lucide-vue.mjs"),
      "vue": path.resolve(localNodeModulesPath, "vue/dist/vue.runtime.esm-bundler.js"),
    },
    dedupe: ["vue", "@lucide/vue"],
  },
  server: {
    host: "127.0.0.1",
    hmr: workspacePreview
      ? (await import(previewHmrModule.href)).frontendPreviewHmr("hr-administration")
      : undefined,
    fs: { allow: [__dirname, platformUiPath] },
  },
}));
