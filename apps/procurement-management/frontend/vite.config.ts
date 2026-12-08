import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");
const previewHmr = frontendPreviewHmr("procurement-management");

export default defineConfig({
  base: "/procurement-management/",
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
    host: "0.0.0.0",
    watch: process.env.MJ_FRONTEND_PREVIEW === "1"
      ? { usePolling: true, interval: 1000 }
      : undefined,
    // Derive the external protocol and port from the browser URL, rather than
    // the gateway's internal HTTP connection that first starts this preview.
    hmr: previewHmr ? { ...previewHmr, clientPort: undefined, protocol: undefined } : undefined,
    fs: { allow: [path.resolve(__dirname, "../../.."), "/platform-ui"] },
  },
});
