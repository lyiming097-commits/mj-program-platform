import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");
const pdfJsPath = path.resolve(localNodeModulesPath, "pdfjs-dist");
const pdfJsVersion = JSON.parse(fs.readFileSync(path.join(pdfJsPath, "package.json"), "utf8")).version;

function pdfSupportAssets() {
  return {
    name: "expense-pdf-support-assets",
    generateBundle() {
      for (const directory of ["cmaps", "standard_fonts"]) {
        for (const filename of fs.readdirSync(path.join(pdfJsPath, directory))) {
          this.emitFile({ type: "asset", fileName: `assets/pdfjs-${pdfJsVersion}/${directory}/${filename}`,
            source: fs.readFileSync(path.join(pdfJsPath, directory, filename)) });
        }
      }
    },
  };
}

export default defineConfig({
  base: "/maijie-expense/",
  plugins: [vue(), tailwindcss(), pdfSupportAssets()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@platform-ui": platformUiPath,
      "@lucide/vue": path.resolve(localNodeModulesPath, "@lucide/vue/dist/esm/lucide-vue.mjs"),
      "lucide-vue-next": path.resolve(localNodeModulesPath, "lucide-vue-next/dist/esm/lucide-vue-next.js"),
      "vue": path.resolve(localNodeModulesPath, "vue/dist/vue.runtime.esm-bundler.js"),
    },
    dedupe: ["vue", "lucide-vue-next"],
  },
  server: { host: "0.0.0.0", hmr: frontendPreviewHmr("maijie-expense"), fs: { allow: [path.resolve(__dirname, "../../.."), "/platform-ui"] } },
});
