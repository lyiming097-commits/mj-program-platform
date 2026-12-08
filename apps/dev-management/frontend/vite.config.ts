import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";

import { createManualChunks } from "./build/manual-chunks.js";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");

export default defineConfig({
  base: "/dev-management/",
  // Fixture servers can rebuild the default cache while the unified preview is running.
  cacheDir: process.env.MJ_FRONTEND_PREVIEW === "1"
    ? path.resolve(localNodeModulesPath, ".vite-preview")
    : undefined,
  plugins: [vue(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: createManualChunks,
        onlyExplicitManualChunks: true,
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@platform-ui": platformUiPath,
      "@lucide/vue": path.resolve(localNodeModulesPath, "@lucide/vue/dist/esm/lucide-vue.mjs"),
      "vue": path.resolve(localNodeModulesPath, "vue/dist/vue.runtime.esm-bundler.js"),
    },
    dedupe: ["vue", "@lucide/vue"],
  },
  server: { host: "0.0.0.0", hmr: frontendPreviewHmr("dev-management"), fs: { allow: [path.resolve(__dirname, "../../.."), "/platform-ui"] } },
});
