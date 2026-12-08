import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");

export default defineConfig({
  define: {
    "import.meta.env.VITE_PRODUCT_ARCHIVE_PRICE_PREVIEW": JSON.stringify(process.env.MJ_FRONTEND_PREVIEW === "1"),
  },
  base: "/product-archive/",
  plugins: [vue(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          "icons-vendor": ["@lucide/vue"],
          "vue-vendor": ["vue"],
        },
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
  server: {
    host: "0.0.0.0",
    port: 5620,
    strictPort: true,
    hmr: frontendPreviewHmr("product-archive", false),
    fs: {
      allow: [path.resolve(__dirname, "../../.."), "/platform-ui"],
    },
  },
});
