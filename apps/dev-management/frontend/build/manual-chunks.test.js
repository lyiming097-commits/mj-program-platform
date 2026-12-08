import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createManualChunks, normalizeModuleId } from "./manual-chunks.js";

const buildDirectory = path.dirname(fileURLToPath(import.meta.url));
const frontendDirectory = path.resolve(buildDirectory, "..");

test("module ids are normalized across build environments", () => {
  assert.equal(
    normalizeModuleId("C:\\workspace\\src\\components\\Board.vue?vue&type=style"),
    "C:/workspace/src/components/Board.vue",
  );
  assert.equal(normalizeModuleId("/app/src/App.vue"), "/app/src/App.vue");
});

test("workspace and settings entry modules have stable chunks", () => {
  const expectedChunks = new Map([
    ["product-development/RequirementsBoard.vue", "workspace-requirements"],
    ["product-development/ProjectsBoard.vue", "workspace-projects"],
    ["product-development/TasksBoard.vue", "workspace-tasks"],
    ["product-development/VersionsBoard.vue", "workspace-versions"],
    ["product-development/ScheduleBoard.vue", "workspace-schedule"],
    ["product-development/ProjectTemplatesBoard.vue", "workspace-templates"],
    ["GeneralSettingsBoard.vue", "settings-general"],
    ["AdminPermissionSettings.vue", "settings-permissions"],
    ["AuditLogBoard.vue", "settings-audit"],
    ["MallStatisticsBoard.vue", "statistics"],
  ]);

  for (const [sourcePath, chunkName] of expectedChunks) {
    assert.equal(
      createManualChunks(`C:\\workspace\\src\\components\\${sourcePath.replaceAll("/", "\\")}?vue&type=script`),
      chunkName,
    );
  }

  assert.equal(
    createManualChunks("/app/src/components/product-development/ProductFilterSelect.vue"),
    undefined,
  );
});

test("framework, canvas, icons, and DOCX dependencies are partitioned", () => {
  const expectedChunks = new Map([
    ["vue/dist/vue.runtime.esm-bundler.js", "vendor-vue"],
    ["@vue/runtime-core/dist/runtime-core.esm-bundler.js", "vendor-vue"],
    ["vue-demi/lib/index.mjs", "vendor-vue"],
    ["@vue-flow/core/dist/vue-flow.mjs", "vendor-canvas"],
    ["@vueuse/core/index.mjs", "vendor-canvas"],
    ["d3-zoom/src/index.js", "vendor-canvas"],
    ["@lucide/vue/dist/esm/lucide-vue.mjs", "vendor-icons"],
    ["mammoth/lib/index.js", "preview-docx"],
    ["jszip/lib/index.js", "preview-docx-archive"],
    ["readable-stream/readable-browser.js", "preview-docx-archive"],
    ["@xmldom/xmldom/lib/dom-parser.js", "preview-docx-support"],
    ["underscore/modules/index-all.js", "preview-docx-support"],
  ]);

  for (const [packagePath, chunkName] of expectedChunks) {
    assert.equal(createManualChunks(`/app/node_modules/${packagePath}`), chunkName);
  }
});

test("CSV and Excel preview libraries keep their automatic dynamic chunks", () => {
  assert.equal(createManualChunks("/app/node_modules/papaparse/papaparse.js"), undefined);
  assert.equal(createManualChunks("/app/node_modules/read-excel-file/browser/index.js"), undefined);
});

test("workspace pages, statistics and document previews load on demand", async () => {
  const [appSource, stackSource, previewSource, viteSource] = await Promise.all([
    readFile(path.join(frontendDirectory, "src/App.vue"), "utf8"),
    readFile(path.join(frontendDirectory, "src/components/product-development/WorkspacePageStack.vue"), "utf8"),
    readFile(path.join(frontendDirectory, "src/components/product-development/ProductAttachmentPreview.vue"), "utf8"),
    readFile(path.join(frontendDirectory, "vite.config.ts"), "utf8"),
  ]);

  assert.match(appSource, /import WorkspacePageStack from/);
  assert.match(appSource, /const MallStatisticsBoard = defineAsyncComponent\(\(\) => import\("@\/components\/MallStatisticsBoard.vue"\)\)/);
  assert.doesNotMatch(appSource, /import MallStatisticsBoard from/);
  assert.match(appSource, /const PersonnelBoard = defineAsyncComponent\(\(\) => import\("@\/components\/PersonnelBoard.vue"\)\)/);
  assert.equal((appSource.match(/= defineAsyncComponent/g) || []).length, 2);
  assert.match(stackSource, /requirements: \(\) => import\("@\/components\/product-development\/RequirementsBoard.vue"\)/);
  assert.doesNotMatch(stackSource, /import RequirementsBoard from/);
  assert.match(stackSource, /v-show="currentPage === 'requirements'"/);
  assert.doesNotMatch(stackSource, /defineAsyncComponent/);
  assert.match(previewSource, /import\("mammoth"\)/);
  assert.match(previewSource, /import\("papaparse"\)/);
  assert.match(previewSource, /import\("read-excel-file\/browser"\)/);
  assert.doesNotMatch(viteSource, /chunkSizeWarningLimit/);
});
