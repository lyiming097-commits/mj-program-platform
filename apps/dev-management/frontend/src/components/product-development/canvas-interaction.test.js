import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const componentDirectory = path.dirname(fileURLToPath(import.meta.url));
const sourceDirectory = path.resolve(componentDirectory, "../..");

async function vueFlowMarkup(file) {
  const source = await readFile(path.join(componentDirectory, file), "utf8");
  return source.match(/<VueFlow[\s\S]*?>/)?.[0] || "";
}

test("all mind-map and version canvases share the contrasted canvas palette", async () => {
  const [styles, mindMap, loadingPlaceholder, requirementsBoard, customTrees, versionTree] = await Promise.all([
    readFile(path.join(sourceDirectory, "styles.css"), "utf8"),
    readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8"),
    readFile(path.join(componentDirectory, "RequirementMindMapLoadingPlaceholder.vue"), "utf8"),
    readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8"),
    readFile(path.join(componentDirectory, "CustomProductTreesWorkspace.vue"), "utf8"),
    readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8"),
  ]);

  assert.match(styles, /--pd-canvas-surface-color: #f1f1f1/);
  assert.match(styles, /--pd-canvas-grid-image: radial-gradient/);
  assert.match(styles, /:root\[data-pd-canvas-grid="hidden"\][\s\S]*--pd-canvas-grid-image: none/);
  for (const source of [mindMap, loadingPlaceholder, requirementsBoard, customTrees, versionTree]) {
    assert.match(source, /background-color: var\(--pd-canvas-surface-color\)/);
    assert.match(source, /background-image: var\(--pd-canvas-grid-image\)/);
  }
  assert.match(mindMap, /\.requirement-map-empty \{[^}]*var\(--pd-canvas-surface-color\)/);
});

for (const [label, file] of [["需求思维导图", "RequirementMindMapCanvas.vue"], ["版本树", "VersionTreeCanvas.vue"]]) {
  test(`${label}保留滚轮与触摸缩放手势`, async () => {
    const markup = await vueFlowMarkup(file);
    assert.match(markup, /:pan-on-scroll="true"/);
    assert.match(markup, /pan-on-scroll-mode="free"/);
    assert.match(markup, /:zoom-on-scroll="false"/);
    assert.match(markup, /zoom-activation-key-code="Control"/);
    assert.match(markup, /:zoom-on-pinch="true"/);
    assert.match(markup, /:prevent-scrolling="true"/);
  });
}

test("需求思维导图进入后自动聚焦并支持直接拖动", async () => {
  const source = await readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8");
  const markup = await vueFlowMarkup("RequirementMindMapCanvas.vue");

  assert.match(markup, /:pan-on-drag="true"/);
  assert.doesNotMatch(markup, /pan-activation-key-code/);
  assert.match(source, /shell\.value\?\.focus\(\{ preventScroll: true \}\)/);
  assert.match(source, /拖动空白区域可平移画板/);
  assert.doesNotMatch(source, /按住空格/);
  assert.match(source, /Shift 加滚轮左右平移/);
  assert.match(source, /Control 加滚轮缩放/);
});

test("需求卡片换行时阶段标签保持内容宽度", async () => {
  const card = await readFile(
    path.join(componentDirectory, "RequirementMindMapRequirementCard.vue"),
    "utf8",
  );

  assert.match(card, /\.requirement-map-requirement-stage \{[^}]*width: fit-content;[^}]*justify-self: start;[^}]*white-space: nowrap;/);
  assert.match(card, /data-wrapped="true"[^}]*\.requirement-map-requirement-head \{[^}]*grid-template-columns: max-content minmax\(0, 1fr\);/);
  assert.doesNotMatch(card, /data-wrapped="true"[^\n]*\.requirement-map-requirement-head b/);
});

test("需求思维导图默认停留在产品域总览", async () => {
  const board = await readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8");

  assert.doesNotMatch(board, /defaultProductDomainNodeIds|productExpansionInitialized/);
  assert.match(board, /function resetMindMapOverview\(\)[\s\S]*?restoreArchiveScopeExpansion\(\)/);
});

test("筛选后的需求思维导图恢复为当前结果总览且保留筛选", async () => {
  const [board, customTrees] = await Promise.all([
    readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8"),
    readFile(path.join(componentDirectory, "CustomProductTreesWorkspace.vue"), "utf8"),
  ]);
  const archiveReset = board.match(/function resetMindMapOverview\(\) \{[\s\S]*?\n\}/)?.[0] || "";
  const customReset = customTrees.match(/function resetOverview\(\) \{[\s\S]*?\n\}/)?.[0] || "";

  assert.match(archiveReset, /restoreArchiveScopeExpansion\(\)/);
  assert.match(archiveReset, /mindMapCanvas\.value\?\.fitView\?\.\(\)/);
  assert.doesNotMatch(archiveReset, /filters\.|updateRequirementViewUrl/);
  assert.match(customReset, /restoreCustomScopeExpansion\(\)/);
  assert.doesNotMatch(customReset, /emit\("select-scope"|filterSignature/);
});

test("需求思维导图展开状态仅保留在当前页面内存", async () => {
  const board = await readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8");

  assert.match(board, /manualExpandedProductNodeIds = ref\(new Set\(\)\)/);
  assert.doesNotMatch(board, /loadRequirementMindMapExpansion|saveRequirementMindMapExpansion/);
  assert.match(board, /function resetMindMapOverview\(\)[\s\S]*?restoreArchiveScopeExpansion\(\)/);
  assert.doesNotMatch(board, /restoreExpandedProductCatalogBranches|getProductCatalogNodes|loadCategoryB|loadProducts/);
});

test("需求思维导图位置和缩放仅保留在当前需求页面内存", async () => {
  const [source, board, customTrees] = await Promise.all([
    readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8"),
    readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8"),
    readFile(path.join(componentDirectory, "CustomProductTreesWorkspace.vue"), "utf8"),
  ]);

  assert.match(source, /preferredZoom = ref\(null\)/);
  assert.doesNotMatch(source, /localStorage|loadRequirementMindMapViewport|saveRequirementMindMapViewport/);
  assert.match(source, /@viewport-change-start="handleViewportChangeStart"/);
  assert.match(source, /@viewport-change-end="handleViewportChangeEnd"/);
  assert.match(source, /async function zoomCanvas\(factor\)/);
  assert.match(source, /async function panCanvas\(deltaX, deltaY\)/);
  assert.match(source, /@click="zoomCanvas\(1 \/ 1\.2\)"/);
  assert.match(source, /@click="zoomCanvas\(1\.2\)"/);
  assert.match(source, /applyFitView\(\{ restorePreferredZoom: true, duration, revision \}\)/);
  assert.match(source, /zoomTo\(preferredZoom\.value, \{ duration: 0 \}\)/);
  assert.match(source, /async function resetView\(\)[\s\S]*?preferredZoom\.value = null/);
  assert.match(source, /function handleNodesInitialized\(\)[\s\S]*?!normalizedInitialViewport\(\)[\s\S]*?scheduleFit/);
  assert.match(source, /onBeforeUnmount\(\(\) => \{\s*if \(initialized\) emit\("viewport-change", \{ \.\.\.currentViewport\.value \}\)/);
  assert.match(board, /archiveMindMapViewport = ref\(null\)/);
  assert.match(board, /:initial-viewport="archiveMindMapViewport"/);
  assert.match(board, /@viewport-change="rememberArchiveMindMapViewport"/);
  assert.match(customTrees, /uiState\.viewports\[selectedTreeId\.value\] = viewport/);
  assert.match(customTrees, /:initial-viewport="uiState\.viewports\?\.\[selectedTree\.id\]"/);
});

test("硬件需求与软件需求思维导图隔离实例并只在可见时自动定位", async () => {
  const [requirementCanvas, softwareDefectCanvas] = await Promise.all([
    readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8"),
    readFile(path.join(componentDirectory, "SoftwareDefectMindMapCanvas.vue"), "utf8"),
  ]);

  assert.match(requirementCanvas, /id="requirement-product-mind-map"/);
  assert.match(softwareDefectCanvas, /id="software-defect-product-mind-map"/);
  assert.doesNotMatch(softwareDefectCanvas, /id="requirement-product-mind-map"/);
  for (const source of [requirementCanvas, softwareDefectCanvas]) {
    assert.match(source, /function canvasIsMeasurable\(\)[\s\S]*?!props\.active[\s\S]*?bounds\.width > 0 && bounds\.height > 0/);
    assert.match(source, /function cancelScheduledFit\(\)[\s\S]*?viewportRevision \+= 1[\s\S]*?clearTimeout\(fitTimer\)/);
    assert.match(source, /watch\(\(\) => props\.active[\s\S]*?preservedViewport = initialized[\s\S]*?cancelScheduledFit\(\)[\s\S]*?restoreActiveViewport\(\)/);
    assert.match(source, /setViewport\(viewport, \{ duration: 0 \}\)/);
    assert.match(source, /fitView\(\{[\s\S]*?duration,[\s\S]*?\}\)/);
    assert.match(source, /'is-viewport-ready': viewportReady/);
    assert.match(source, /\.requirement-mind-map-flow:not\(\.is-viewport-ready\) \{ opacity: 0; pointer-events: none; \}/);
    assert.doesNotMatch(source, /not\(\.is-viewport-ready\)[^{]*\.vue-flow__transformationpane[^}]*visibility: hidden/);
  }
});

test("适应全部属于临时视图，不覆盖需求思维导图缩放偏好", async () => {
  const source = await readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8");

  assert.match(source, /async function fitView\(\{ restorePreferredZoom = false \} = \{\}\)/);
  assert.match(source, /automaticViewportChangeDepth === 0/);
  assert.match(source, /@click="fitView"/);
});

test("桌面需求筛选保持视口，目录导航与手工展开保留主动定位", async () => {
  for (const name of ["RequirementMindMapCanvas.vue", "SoftwareDefectMindMapCanvas.vue"]) {
    const source = await readFile(path.join(componentDirectory, name), "utf8");
    assert.match(source, /preserveCatalog: \{ type: Boolean, default: false \}/);
    assert.match(source, /watch\(\(\) => props\.filterSignature,[\s\S]*?if \(props\.preserveCatalog\) pendingAnchor = null;\s*if \(!props\.preserveCatalog\) scheduleFit\(\)/);
    assert.match(source, /watch\(\(\) => props\.navigationSignature,[\s\S]*?if \(props\.preserveCatalog\)[\s\S]*?scheduleFit\(\)/);
    assert.equal((source.match(/if \(!props\.preserveCatalog && !pendingAnchor && initialized\)/g) || []).length, 2, "measuring filtered cards cannot create a new viewport anchor");
    assert.match(source, /function toggleNode\(nodeId\) \{\s*rememberAnchor\(nodeId\)/);
    assert.match(source, /await nextTick\(\);\s*if \(pendingAnchor !== anchor\) return;/);
  }
});

test("需求思维导图在视图内无论焦点位置均响应 Control 加滚轮", async () => {
  const source = await readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8");

  assert.match(source, /window\.addEventListener\("wheel", handleGlobalCtrlWheel, \{ capture: true, passive: false \}\)/);
  assert.match(source, /window\.removeEventListener\("wheel", handleGlobalCtrlWheel, true\)/);
  assert.match(source, /function handleGlobalCtrlWheel\(event\)[\s\S]*?!event\.ctrlKey/);
  assert.match(source, /!props\.active \|\| !event\.ctrlKey/);
  assert.match(source, /event\.preventDefault\(\)/);
  assert.match(source, /event\.stopPropagation\(\)/);
  assert.match(source, /requirementMindMapWheelViewport\(/);
  assert.match(source, /preferredZoom\.value = nextViewport\.zoom/);
});

test("版本树支持直接拖动画板并持久化画板位置", async () => {
  const source = await readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8");
  const markup = await vueFlowMarkup("VersionTreeCanvas.vue");

  assert.match(markup, /:pan-on-drag="true"/);
  assert.doesNotMatch(markup, /pan-activation-key-code/);
  assert.match(source, /@viewport-change-end="handleViewportChangeEnd"/);
  assert.match(source, /saveStored\(VIEWPORT_STORAGE_KEY/);
  assert.match(source, /saveStored\(NODE_POSITION_STORAGE_KEY/);
});

test("版本树切换画板时无动画恢复视口并避免跨画板自动定位", async () => {
  const source = await readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8");
  const state = await readFile(path.join(componentDirectory, "version-state.js"), "utf8");

  assert.match(source, /setViewport\(saved, \{ duration: 0 \}\)/);
  assert.match(source, /fitView\(\{ padding: 0\.16, minZoom: 0\.35, maxZoom: 1, duration: 0 \}\)/);
  assert.match(source, /'is-viewport-ready': viewportReady/);
  assert.match(source, /shouldRevealVersionTreeAddition\(\{/);
  assert.match(state, /workspaceKey === previousWorkspaceKey/);
  assert.match(state, /workspaceKey === initializedWorkspaceKey/);
});

test("版本管理界面无论焦点位置均响应 Control 加滚轮", async () => {
  const source = await readFile(path.join(componentDirectory, "VersionTreeCanvas.vue"), "utf8");

  assert.match(source, /ref="shell" class="pd-version-canvas-shell"/);
  assert.match(source, /window\.addEventListener\("wheel", handleGlobalCtrlWheel, \{ capture: true, passive: false \}\)/);
  assert.match(source, /window\.removeEventListener\("wheel", handleGlobalCtrlWheel, true\)/);
  assert.match(source, /function handleGlobalCtrlWheel\(event\)[\s\S]*?!event\.ctrlKey/);
  assert.match(source, /!props\.active \|\| !event\.ctrlKey/);
  assert.match(source, /canvasWheelViewport\(/);
  assert.match(source, /event\.preventDefault\(\)/);
  assert.match(source, /event\.stopPropagation\(\)/);
  assert.match(source, /saveStored\(VIEWPORT_STORAGE_KEY, nextViewport\)/);
});

test("桌面资料管理标题位于满高产品目录面板", async () => {
  const source = await readFile(path.join(componentDirectory, "VersionsBoard.vue"), "utf8");

  assert.match(source, /<header class="pd-panel-head pd-catalog-head"><div><h2>资料管理<\/h2>/);
  assert.doesNotMatch(source, /class="pd-version-toolbar"/);
  assert.match(source, /<div class="pd-catalog-source">[\s\S]*?<div class="pd-catalog-actions">\s*<button[^>]*aria-label="[^"]*刷新版本和产品目录[^"]*"/);
  assert.doesNotMatch(source, /<div class="pd-catalog-actions">\s*<label class="pd-inactive-toggle">/);
  assert.match(source, /<div v-if="selectedProduct" class="pd-main-toolbar">[\s\S]*?<div class="pd-main-tabs" role="tablist" aria-label="产品主干与资料夹">[\s\S]*?<div class="pd-main-filter">[\s\S]*?<label class="pd-inactive-toggle">/);
  assert.match(source, /\.pd-main-tabs \{[^}]*min-width: 0;[^}]*flex: 1 1 auto;[^}]*overflow-x: auto;/);
  assert.match(source, /\.pd-main-filter \{[^}]*flex: 0 0 auto;/);
  assert.match(source, /\.pd-versions-board \{[^}]*width: 100%;[^}]*height: 100%;/);
  assert.match(source, /\.pd-version-layout \{[^}]*width: 100%;[^}]*flex: 1 1 auto;/);
});

test("打开需求详情不会改变画板视口或选中状态", async () => {
  const canvas = await readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8");
  const board = await readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8");
  const markup = await vueFlowMarkup("RequirementMindMapCanvas.vue");

  assert.match(markup, /:elements-selectable="false"/);
  assert.doesNotMatch(canvas, /const selectedRequirementId\s*=\s*ref/);
  assert.doesNotMatch(canvas, /locateNode\(nodeId/);
  assert.doesNotMatch(canvas, /requirement-mind-map-canvas:focus-visible/);
  assert.doesNotMatch(board, /:selected-requirement-id\s*=/);
});

test("需求思维导图选中节点不会淡化其他节点或连线", async () => {
  const canvas = await readFile(path.join(componentDirectory, "RequirementMindMapCanvas.vue"), "utf8");
  const layout = await readFile(path.join(componentDirectory, "requirement-mind-map-layout.js"), "utf8");

  assert.doesNotMatch(canvas, /is-dimmed|data\.dimmed/);
  assert.doesNotMatch(layout, /dimmed|hasSelection/);
  assert.doesNotMatch(layout, /opacity:/);
});

test("需求分栏在独立滚动视口内按最高内容等高拉伸", async () => {
  const source = await readFile(path.join(componentDirectory, "RequirementsBoard.vue"), "utf8");

  assert.match(source, /class="product-requirement-list dimension-board"[\s\S]*?:role="\['month', 'stage', 'self-made'\]\.includes\(activeView\) \? 'region' : undefined"[\s\S]*?:tabindex="\['month', 'stage', 'self-made'\]\.includes\(activeView\) \? 0 : undefined"[\s\S]*?>\s*<RequirementMonthLayout/);
  assert.match(source, /:fixed-unplanned="activeView === 'month'"[\s\S]*scroll-label="硬件需求执行月份分栏，可左右滚动"/);
  assert.match(source, /"self-made": "产品系列"/);
  assert.match(source, /\.dimension-board \{[^}]*min-width: 0;[^}]*overflow: auto;/);
  assert.match(source, /\.dimension-board-track \{[^}]*min-width: 100%;[^}]*min-height: 100%;[^}]*align-items: stretch;/);
  assert.match(source, /\.dimension-board-track\.month-board \{[^}]*display: flex;[^}]*align-items: stretch;/);
  assert.match(source, /\.lane \{[^}]*grid-template-rows: auto minmax\(min-content, 1fr\);/);
  assert.doesNotMatch(source, /\.lane \{[^}]*min-height: 100%;/);
  assert.match(source, /\.dimension-board-track\.is-priority-columns \{ grid-template-columns: repeat\(4,/);
  assert.match(source, /const laneGridStyle = computed\([\s\S]*?--stage-lane-count[\s\S]*?--self-made-lane-count[\s\S]*?groupedRequirements\.value\.length/);
  assert.match(source, /:style="laneGridStyle"/);
  assert.match(source, /\.dimension-board-track\.is-stage-columns \{ grid-template-columns: repeat\(var\(--stage-lane-count, 1\), minmax\(220px, 1fr\)\); \}/);
  assert.doesNotMatch(source, /\.dimension-board-track\.is-stage-columns \{[^}]*repeat\(5,/);
  assert.match(source, /\.dimension-board-track\.is-self-made-columns \{ grid-template-columns: repeat\(var\(--self-made-lane-count, 1\), minmax\(220px, 1fr\)\); \}/);

  assert.match(source, /\.dimension-board-track\.is-type-columns \{ grid-template-columns: repeat\(3, minmax\(0, 1fr\)\); \}/);
  assert.match(source, /\.dimension-board-track\.is-type-columns\.has-other-type-lane \{ grid-template-columns: repeat\(4, minmax\(0, 1fr\)\); \}/);
});

test("版本节点仍可直接拖动", async () => {
  const markup = await vueFlowMarkup("VersionTreeCanvas.vue");

  assert.match(markup, /:nodes-draggable="true"/);
});
