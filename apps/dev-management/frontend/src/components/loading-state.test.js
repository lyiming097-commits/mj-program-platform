import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const componentsDirectory = path.dirname(fileURLToPath(import.meta.url));
const sourceDirectory = path.resolve(componentsDirectory, "..");
const loadingStatePath = path.join(componentsDirectory, "DevManagementLoadingState.vue");
const mindMapLoadingStatePath = path.join(
  componentsDirectory,
  "product-development",
  "RequirementMindMapLoadingPlaceholder.vue",
);
const mindMapCanvasPath = path.join(
  componentsDirectory,
  "product-development",
  "RequirementMindMapCanvas.vue",
);
const requirementsBoardPath = path.join(
  componentsDirectory,
  "product-development",
  "RequirementsBoard.vue",
);

async function sourceFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nested = await Promise.all(entries.map(async (entry) => {
    const entryPath = path.join(directory, entry.name);
    if (entry.isDirectory()) return sourceFiles(entryPath);
    return /\.(?:css|js|vue)$/.test(entry.name) && entryPath !== fileURLToPath(import.meta.url)
      ? [entryPath]
      : [];
  }));
  return nested.flat();
}

test("loading state is static, textual, and accessible", async () => {
  const source = await readFile(loadingStatePath, "utf8");

  assert.match(source, /role="status"/);
  assert.match(source, /aria-live="polite"/);
  assert.match(source, /aria-atomic="true"/);
  assert.doesNotMatch(source, /<svg|animation\s*:|transition\s*:|@keyframes/i);
});

test("requirement mind map uses an accessible motion-safe loading placeholder", async () => {
  const [placeholder, canvas, board] = await Promise.all([
    readFile(mindMapLoadingStatePath, "utf8"),
    readFile(mindMapCanvasPath, "utf8"),
    readFile(requirementsBoardPath, "utf8"),
  ]);

  assert.match(placeholder, /role="status"/);
  assert.match(placeholder, /aria-live="polite"/);
  assert.match(placeholder, /@keyframes requirement-map-loading-pulse/);
  assert.match(placeholder, /@media \(prefers-reduced-motion: reduce\)/);
  assert.doesNotMatch(placeholder, /<svg|animate-spin|linear-gradient/);
  assert.doesNotMatch(canvas, /#node-catalog-loading|retry-branch|data\.loadState/);
  assert.match(board, /productLoading\.value\s*&&\s*!productInitialLoaded\.value/);
  assert.match(board, /const requirementCatalog = useSharedProductCatalog\(\)/);
  assert.match(board, /v-else-if="!initialLoading && mindMapCatalogLoading"/);
  assert.match(board, /正在加载硬件需求思维导图/);
});

test("frontend source no longer contains the retired loading animation system", async () => {
  const files = await sourceFiles(sourceDirectory);
  const contents = await Promise.all(files.map(async (file) => ({
    file,
    source: await readFile(file, "utf8"),
  })));
  const forbidden = [
    /DevManagementPageLoading/,
    /components\/page-loading/,
    /PAGE_LOADING_/,
    /useInitialPageTransition/,
    /createInitialPageTransition/,
    /animate-spin/,
    /\bpd-spin\b/,
    /pd-filter-spin/,
    /archive-spin/,
    /attachment-preview-spin/,
    /pd-page-loading/,
  ];

  for (const { file, source } of contents) {
    for (const pattern of forbidden) {
      assert.doesNotMatch(source, pattern, `${path.relative(sourceDirectory, file)} contains ${pattern}`);
    }
  }
});
