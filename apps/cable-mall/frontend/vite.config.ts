import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const dockerSharedUiPath = "/platform-ui/src";
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : dockerSharedUiPath;
const localNodeModulesPath = path.resolve(__dirname, "node_modules");

export default defineConfig({
  base: "/cable-mall/",
  plugins: [vue(), tailwindcss()],
  build: {
    rollupOptions: {
      input: {
        main: path.resolve(__dirname, "index.html"),
        externalCableMall: path.resolve(__dirname, "external-cable-mall.html"),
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
  assetsInclude: ["**/*.svg", "**/*.csv"],
  server: {
    host: "0.0.0.0",
    port: 5610,
    strictPort: true,
    hmr: frontendPreviewHmr("cable-mall", false),
    watch: {
      ignored: ["**/dist/**", "**/*.log"],
    },
    fs: {
      allow: [path.resolve(__dirname, "../../.."), "/platform-ui"],
    },
  },
});
