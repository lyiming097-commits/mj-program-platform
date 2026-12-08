import { defineConfig } from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { frontendPreviewHmr } from "../../../scripts/frontend-preview-vite.mjs";
import { loginBuildConfigGuard } from "./scripts/login-build-config.mjs";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const dockerSharedUiPath = "/platform-ui/src";
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : dockerSharedUiPath;
const localNodeModulesPath = path.resolve(__dirname, "node_modules");

const pdfJsPath = path.resolve(localNodeModulesPath, "pdfjs-dist");
const pdfJsVersion = JSON.parse(fs.readFileSync(path.join(pdfJsPath, "package.json"), "utf8")).version;

function pdfSupportAssets() {
  return {
    name: "auth-pdf-support-assets",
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
  base: "/auth/",
  optimizeDeps: { exclude: ["pdfjs-dist"] },
  plugins: [loginBuildConfigGuard(), vue(), tailwindcss(), pdfSupportAssets()],
  build: {
    rollupOptions: {
      input: path.resolve(__dirname, "index.html"),
      output: {
        // The gateway serves .js workers with the JavaScript MIME type.
        assetFileNames: (asset) => (asset.names || [asset.name]).some((name) => name?.endsWith("pdf.worker.min.mjs"))
          ? "assets/[name]-[hash].js"
          : "assets/[name]-[hash][extname]",
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@platform-ui": platformUiPath,
      "pdfjs-dist": pdfJsPath,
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
    hmr: frontendPreviewHmr("auth", false),
    watch: {
      ignored: ["**/dist/**", "**/*.log"],
    },
    fs: {
      allow: [path.resolve(__dirname, "../../.."), "/platform-ui"],
    },
  },
});
