import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  buildRequirementProductPreview,
  requirementProductPreviewStatus,
} from "./requirement-product-preview.js";
import { resolveRequirementCreatorDisplay } from "./requirement-creator-display.js";
import {
  expandedRequirementMindMapCardHeight,
  nextRequirementMindMapCardFit,
} from "./requirement-mind-map-card-fit.js";
import { requirementStageToneClass } from "./requirement-stage.js";

const componentDirectory = path.dirname(fileURLToPath(import.meta.url));

async function source(file) {
  return readFile(path.join(componentDirectory, file), "utf8");
}

test("requirement creator display preserves names and resolves identifier fallbacks", () => {
  assert.equal(resolveRequirementCreatorDisplay(
    { createdByUserId: "E001", createdBy: "历史姓名" },
    { userId: "E001", rawName: "当前姓名" },
  ), "历史姓名");
  assert.equal(resolveRequirementCreatorDisplay(
    { createdByUserId: "E002", createdBy: "E002" },
    { userId: "E002", rawName: "目录姓名" },
  ), "目录姓名");
  assert.equal(resolveRequirementCreatorDisplay(
    { createdByUserId: "E003", createdBy: "" },
    { userId: "E003", name: "备用姓名" },
  ), "备用姓名");
  assert.equal(resolveRequirementCreatorDisplay(
    { createdByUserId: "E004", createdBy: "E004" },
  ), "E004");
  assert.equal(resolveRequirementCreatorDisplay({}), "未知创建人");
});

test("requirement stages share semantic tones for canonical backend values", () => {
  assert.equal(requirementStageToneClass("待审核"), "is-review");
  assert.equal(requirementStageToneClass("未排期"), "is-review");
  assert.equal(requirementStageToneClass("待讨论"), "is-review");
  assert.equal(requirementStageToneClass("排期中"), "is-scheduled");
  assert.equal(requirementStageToneClass("暂停"), "is-paused");
  assert.equal(requirementStageToneClass("开发中"), "is-progress");
  assert.equal(requirementStageToneClass("已完成"), "is-done");
  assert.equal(requirementStageToneClass("未知阶段"), "is-cleared");
});

test("catalog node bodies select requirement scope while one control expands all direct children", async () => {
  const canvas = await source("RequirementMindMapCanvas.vue");
  const stats = await source("RequirementMindMapStats.vue");
  const directoryTemplate = canvas.match(
    /<template #node-catalog-directory[\s\S]*?<\/template>/,
  )?.[0] || "";
  const rootTemplate = canvas.match(
    /<template #node-catalog-root[\s\S]*?<\/template>/,
  )?.[0] || "";
  const productTemplate = canvas.match(
    /<template #node-catalog-product[\s\S]*?<\/template>/,
  )?.[0] || "";

  assert.match(canvas, /"select-scope"/);
  assert.match(canvas, /"select-node"/);
  assert.match(canvas, /class="requirement-map-directory-action nodrag nopan"/);
  assert.equal(canvas.match(/@click="selectNode\(data, \$event\)"/g)?.length, 2);
  assert.match(canvas, /function selectNode\(data, event\)[\s\S]*canSelectScope\(data\)[\s\S]*selectScope\(data, event\)/);
  assert.match(canvas, /class="requirement-map-node-toggle requirement-map-directory-toggle nodrag nopan"/);
  assert.match(canvas, /:aria-expanded="data\.expandable \? data\.expanded : false"/);
  assert.doesNotMatch(canvas, /<span>本级需求<\/span>|<span>下级<\/span>|<FolderTree|<ChevronDown/);
  assert.equal(canvas.match(/class="requirement-map-toggle-icon"/g)?.length, 2);
  assert.match(canvas, /class="requirement-map-toggle-icon" :class="\{ 'is-expanded': data\.expanded \}"/);
  assert.equal(canvas.match(/@click="toggleNode\(data\.id\)"/g)?.length, 2);
  assert.doesNotMatch(canvas, /childView|childViews|showAllChildren|directoryBranchExpanded/);
  assert.match(canvas, /class="requirement-map-node-toggle requirement-map-product-toggle nodrag nopan"/);
  assert.equal(canvas.match(/class="requirement-map-product-state"/g)?.length, 1);
  assert.equal(canvas.match(/class="requirement-map-count requirement-map-count--/g)?.length, 2);
  assert.equal(canvas.match(/class="requirement-map-count-value"/g)?.length, 2);
  assert.equal(canvas.match(/'is-zero': (?:Number\(data\.proposalCount \|\| 0\)|displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\)) === 0/g)?.length, 2);
  assert.match(canvas, /function productRequirementCountIsCompact\(data\)[\s\S]*?>= 100/);
  assert.equal(canvas.match(/<RequirementMindMapStats/g)?.length, 2);
  assert.match(rootTemplate, /class="requirement-map-root-product-count">\{\{ data\.productCount \}\} 个产品/);
  assert.doesNotMatch(rootTemplate, /RequirementMindMapStats|data\.requirementCount|catalogCommentCount/);
  assert.match(productTemplate, /class="requirement-map-product-main nodrag nopan"[\s\S]*class="requirement-map-product-main requirement-map-product-main--static"[\s\S]*class="requirement-map-product-state"[\s\S]*class="requirement-map-node-toggle requirement-map-product-toggle/);
  assert.match(productTemplate, /:class="\{ 'is-compact-count': productRequirementCountIsCompact\(data\) \}"[\s\S]*:aria-label="productRequirementSummary\(data\)"/);
  assert.match(productTemplate, /requirement-map-count--proposal[\s\S]*\{\{ data\.proposalCount \|\| 0 \}\}[\s\S]*requirement-map-count-separator[\s\S]*requirement-map-count--requirement[\s\S]*displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\)[\s\S]*\{\{ displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\) \}\}/);
  assert.doesNotMatch(productTemplate, /productRequirementCardCount/);
  assert.match(canvas, /状态 \$\{productStatus\(data\.product\)\}，\$\{productRequirementSummary\(data\)\}/);
  assert.equal(canvas.match(/<ProductCatalogCardSummary\s+/g)?.length, 2);
  assert.equal(canvas.match(/@content-size-change="handleProductContentSizeChange\(data\.id, \$event\)"/g)?.length, 2);
  assert.match(canvas, /const PRODUCT_NODE_VERTICAL_CHROME = 12/);
  assert.match(canvas, /\.requirement-map-directory \{[^}]*grid-template-columns: minmax\(0, 1fr\) 42px/);
  assert.match(canvas, /\.requirement-map-product \{[^}]*grid-template-rows: 18px minmax\(42px, 1fr\)/);
  assert.match(canvas, /\.requirement-map-product-main \{[^}]*grid-row: 1 \/ -1[^}]*flex-direction: column[^}]*align-items: stretch/);
  assert.match(canvas, /\.requirement-map-product-state \{[^}]*display: flex;[^}]*grid-row: 1[^}]*white-space: nowrap;/);
  assert.match(canvas, /\.requirement-map-product-toggle \{ grid-row: 2; \}/);
  assert.match(canvas, /\.requirement-map-count \{ color: #c7255d; font-weight: 800; \}/);
  assert.match(canvas, /\.requirement-map-count--proposal \{ color: #15803d; \}/);
  assert.match(canvas, /\.requirement-map-count\.is-zero \{ color: #202938; \}/);
  assert.match(canvas, /\.requirement-map-count > \.requirement-map-count-value \{ color: inherit; font-size: 1em; font-variant-numeric: tabular-nums; line-height: 1; \}/);
  assert.match(canvas, /\.requirement-map-count-separator \{ color: #718096;[^}]*font-style: normal;/);
  assert.match(canvas, /\.requirement-map-product-state\.is-compact-count \{ gap: 0; \}/);
  assert.match(canvas, /\.requirement-map-product-state:not\(\.is-compact-count\) \.requirement-map-count-value \{ font-size: 1\.1em; \}/);
  assert.doesNotMatch(canvas, /requirement-map-count--root/);
  assert.match(canvas, /\.requirement-map-root-product-count \{[^}]*color: rgb\(255 255 255 \/ 78%\);[^}]*font-size: 10px/);
  assert.equal(directoryTemplate.match(/<RequirementMindMapStats/g)?.length, 2);
  assert.equal(directoryTemplate.match(/:proposal-count="data\.proposalCount"/g)?.length, 2);
  assert.equal(directoryTemplate.match(/class="requirement-map-directory-product-count">\{\{ data\.productCount \}\} 个产品/g)?.length, 2);
  assert.match(stats, /\{\{ proposalCount \}\}[\s\S]*条提议[\s\S]*\{\{ displayedRequirementCount \}\}[\s\S]*条\{\{ requirementLabel \}\}[\s\S]*\{\{ commentCount \}\}[\s\S]*条留言/);
  assert.match(canvas, /\.requirement-map-node-toggle \{[^}]*height: 100%/);
  assert.doesNotMatch(canvas, /\.requirement-map-product-toggle \{[^}]*flex-direction: column/);
  assert.match(canvas, /\.requirement-map-toggle-icon\.is-expanded \{ transform: rotate\(90deg\); \}/);
  assert.match(canvas, /@click="toggleNode\(data\.id\)"/);
  assert.match(canvas, /data\.kind === "root" \|\| data\.isHistorical/);
  assert.doesNotMatch(canvas, /"create-requirement"|createRequirementForProduct|为产品新建需求/);
  assert.doesNotMatch(canvas, /open-product(?:-detail)?|openProduct(?:Detail|Archive)|ProductArchiveReadonlyDrawer/);
  assert.doesNotMatch(canvas, /ListTree|目录导航|RequirementMindMapNavigationNode/);
});

test("inactive custom nodes remain selectable for maintenance without becoming requirement scope", async () => {
  const canvas = await source("RequirementMindMapCanvas.vue");
  const customWorkspace = await source("CustomProductTreesWorkspace.vue");

  assert.match(canvas, /function canSelectMaintenanceNode\(data\)[\s\S]*props\.canManageCatalog[\s\S]*data\?\.productSource === "custom"/);
  assert.match(canvas, /\["domain", "directory", "product"\]\.includes\(data\.kind\)/);
  assert.match(canvas, /function canSelectNode\(data\)[\s\S]*canSelectScope\(data\) \|\| canSelectMaintenanceNode\(data\)/);
  assert.match(canvas, /if \(!canSelectMaintenanceNode\(data\)\) return null;[\s\S]*emit\("select-node", \{ node: data, trigger: focusTarget \}\)/);
  assert.match(canvas, /选择维护\$\{data\.levelLabel \|\| nodeKindLabel\(data\.kind\)\}/);
  assert.match(canvas, /data\.sourceNode\?\.active === false \? "，已停用" : "，当前路径已停用"/);
  assert.equal(canvas.match(/v-if="canSelectNode\(data\)"/g)?.length, 2);
  assert.match(customWorkspace, /@select-node="selectContextNode"/);
  assert.match(customWorkspace, /function selectContextNode\(\{ node, scope, trigger \} = \{\}\)[\s\S]*props\.uiState\.selected\[selectedTreeId\.value\] = node\.id;[\s\S]*emit\("select-scope", null/);
});

test("mind-map nodes use compact heights while product content can still grow", async () => {
  const canvas = await source("RequirementMindMapCanvas.vue");
  const card = await source("RequirementMindMapRequirementCard.vue");
  const layout = await source("requirement-mind-map-layout.js");

  assert.match(layout, /rootHeight: 52/);
  assert.match(layout, /directoryHeight: 60/);
  assert.match(layout, /productHeight: 62/);
  assert.match(layout, /requirementHeight: 92/);
  assert.doesNotMatch(layout, /requirementMaxWidth/);
  assert.match(canvas, /\.requirement-map-requirement-action \{[^}]*justify-content: flex-start;[^}]*padding: 7px 11px;/);
  assert.match(canvas, /const PRODUCT_NODE_VERTICAL_CHROME = 12/);
  assert.match(canvas, /Math\.max\(\s*REQUIREMENT_MIND_MAP_METRICS\.productHeight,/);
  assert.match(card, /@click="activateCard"/);
  assert.match(card, /function activateCard\(event\)[\s\S]*emit\("open", event\)/);
  assert.match(card, /emit\("content-size-change", size\)/);
});

test("catalog update status is rendered beneath the Product Archive root node", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const canvas = await source("RequirementMindMapCanvas.vue");
  const rootTemplate = canvas.match(
    /<template #node-catalog-root="\{ data \}">[\s\S]*?<\/template>/,
  )?.[0] || "";

  assert.doesNotMatch(requirements, /class="product-catalog-status"/);
  assert.match(requirements, /:catalog-updated-at="formatCatalogTime\(productCatalogMeta\.fetchedAt\)"/);
  assert.match(requirements, /:catalog-refresh-error="productCatalogStatusError"/);
  assert.match(rootTemplate, /class="requirement-map-root-catalog-status nodrag nopan nowheel"/);
  assert.match(rootTemplate, /产品目录更新于 \{\{ catalogUpdatedAt \}\}/);
  assert.match(rootTemplate, /最近一次目录刷新失败：\{\{ catalogRefreshError \}\}。当前继续使用上次成功快照。/);
  assert.match(canvas, /\.requirement-map-root-catalog-status \{[^}]*position: absolute;[^}]*top: calc\(100% \+ 6px\);[^}]*width: 100%;/);
  assert.match(canvas, /\.requirement-map-root \{[^}]*overflow: visible;/);
});

test("view navigation is above the requirement filters", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const directoryFilter = await source("RequirementProductDirectoryFilter.vue");
  const toolbarIndex = requirements.indexOf('class="product-toolbar"');
  const tabsIndex = requirements.indexOf('class="product-view-tabs"');
  const toolbarActionsIndex = requirements.indexOf('class="product-toolbar-actions"');
  const filterToolbarIndex = requirements.indexOf('class="product-view-toolbar"');
  const filterGroupIndex = requirements.indexOf('class="product-view-filter-group"');
  const productFilterIndex = requirements.indexOf("<RequirementProductDirectoryFilter");
  const searchIndex = requirements.indexOf('class="product-search-field"');
  const requirementTypeFilterIndex = requirements.indexOf('class="product-requirement-type-filter"');
  const stageFilterIndex = requirements.indexOf('class="product-stage-filter"');

  assert(toolbarIndex >= 0);
  assert(toolbarIndex < tabsIndex);
  assert(tabsIndex < toolbarActionsIndex);
  assert(toolbarActionsIndex < filterToolbarIndex);
  assert(filterToolbarIndex < filterGroupIndex);
  assert(filterGroupIndex < productFilterIndex);
  assert(productFilterIndex < requirementTypeFilterIndex);
  assert(requirementTypeFilterIndex < stageFilterIndex);
  assert(stageFilterIndex < searchIndex);
  assert.doesNotMatch(requirements, /新建产品目录树|product-custom-tree-create/);
  assert.doesNotMatch(requirements, /class="product-(?:requirement-type|stage)-filter"[^>]*align-right/);
  assert.match(requirements, /<div class="product-search-tools"[^>]*>[\s\S]*?<label class="product-search-field">\s*<Search :size="15" aria-hidden="true" \/>\s*<input v-model="filters\.search" type="search" aria-label="搜索硬件需求"/);
  assert.match(requirements, /\.product-view-filter-group \{[^}]*display: grid;[^}]*flex: 1 1 720px;[^}]*grid-template-columns: minmax\(280px, 1\.45fr\) repeat\(2, minmax\(160px, 1fr\)\);/);
  assert.match(requirements, /\.product-search-field \{[^}]*width: 280px;[^}]*min-width: 200px;[^}]*flex: 1 1 280px;[^}]*margin-left: auto;/);
  assert.doesNotMatch(requirements, /@media \(max-width: 960px\) \{[\s\S]*?\.product-search-field \{[^}]*min-width: 160px;/);
  assert.match(requirements, /\.product-search-field > svg \{ flex: 0 0 auto; \}/);



  assert.match(directoryFilter, /\.product-directory-trigger \{[\s\S]*?width: 100%;[\s\S]*?height: 34px;/);


});

test("requirement type filter combines with other filters and resets cleanly", async () => {
  const requirements = await source("RequirementsBoard.vue");

  assert.match(requirements, /const requirementTypeFilterOptions = computed\(\(\) => \[\s*\{ value: "", label: "全部硬件需求类型" \},\s*\.\.\.requirementTypeOptions\.map/);
  assert.match(requirements, /function requirementMatchesMindMapDimensions\(item\)[\s\S]*return matchesRequirementDimensions\(item\.requirementType, requirementStage\(item\), requirementDimensionSelections\.value\)[\s\S]*&& \(!mindMapContentEnabled\.value \|\| matchesRequirementMindMapContent/);
  assert.match(requirements, /requirementMatchesProductDirectory\(item, productDirectoryScope\.value\)[\s\S]*&& requirementMatchesMindMapDimensions\(item\)/);
  assert.match(requirements, /function resetFilters\(updateHistory = true\) \{[\s\S]*Object\.assign\(archiveDirectoryScope,[\s\S]*customDirectoryNodeId\.value = null;[\s\S]*resetRequirementDimensionFilters\(\);/);
  assert.match(requirements, /v-model="requirementTypeFilterValue"\s*:multiple="true"[\s\S]*class="product-requirement-type-filter"[\s\S]*label="硬件需求类型"[\s\S]*aria-label="按硬件需求类型筛选"/);
  assert.match(requirements, /\.product-requirement-type-filter,\s*\.product-stage-filter \{ width: 100%; min-width: 0; \}/);
});

test("filtered mind-map paths reveal the selected level and keep it collapsed", async () => {
  const requirements = await source("RequirementsBoard.vue");

  assert.match(requirements, /const mindMapFilterSignature = computed/);
  assert.match(requirements, /separateRequirementMindMapProposals\(\s*directoryRestrictedProductTree\.value,\s*requirementWorkflow\.pendingReviewStage/);

  assert.match(requirements, /const archiveScopeAncestorExpandedIds = computed\(\(\) => \(\s*requirementMindMapArchiveScopeAncestorIds\(productDirectoryScope\.value\)\s*\)\)/);
  assert.match(requirements, /const expandedProductNodeIds = computed\(\(\) => \[\.\.\.manualExpandedProductNodeIds\.value\]\)/);
  assert.match(requirements, /function restoreArchiveScopeExpansion\(\) \{\s*manualExpandedProductNodeIds\.value = new Set\(archiveScopeAncestorExpandedIds\.value\)/);
  assert.match(requirements, /productDirectorySelectedKey\.value,[\s\S]*mindMapProductSource\.value[\s\S]*restoreArchiveScopeExpansion,[\s\S]*\{ immediate: true \}/);
  assert.match(requirements, /function toggleProductNode\(key\)[\s\S]*const next = new Set\(manualExpandedProductNodeIds\.value\)[\s\S]*if \(next\.has\(key\)\) next\.delete\(key\)[\s\S]*else next\.add\(key\)/);
  assert.doesNotMatch(requirements, /automaticExpandedProductNodeIds|collapsedAutomaticProductNodeIds|collectRequirementMindMapExpandedIds/);
});

test("mind-map filters preserve the full catalog at every width", async () => {
  const requirements = await source("RequirementsBoard.vue");

  assert.match(requirements, /const mindMapDimensionRequirements = computed\(\(\) => requirements\.value\s*\.filter\(requirementMatchesMindMapDimensions\)/);

  assert.match(requirements, /filterRequirementMindMapCatalog\(\s*catalogProducts\.value,\s*requirements\.value,\s*requirementWorkflow\.rejectedStage/);
  assert.match(requirements, /filterRequirementMindMapTree\(\s*hardwareArchiveMindMapTree\.value, "", \{\s*preserveCatalog: true, requirementPredicate: requirementMatchesMindMapDimensions/);

  assert.match(requirements, /filterRequirementMindMapTree\(\s*classifiedProductTree\.value,\s*filters\.search,\s*\{ preserveCatalog: true \}/);
  assert.match(requirements, /const customMindMapRequirements = computed\(\(\) => mindMapDimensionRequirements\.value\.map/);
  assert.match(requirements, /:filter-signature="mindMapFilterSignature"/);
  assert.match(requirements, /:prune-empty="mindMapDimensionFiltersActive"/);
  assert.match(
    requirements,
    /source === REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE[\s\S]*filterSignature[\s\S]*!visibleIds\.has\(selectedScopeId\)[\s\S]*selectRequirementScope\(null\)/,
  );
  assert.match(requirements, /newRequirementLockedScopeId\.value === previousScopeId[\s\S]*newRequirementProductLocked\.value = false/);
});

test("top-right creation opens an unlocked picker without a selection and locks valid catalog scopes", async () => {
  const requirements = await source("RequirementsBoard.vue");

  assert.match(requirements, /@select-scope="selectRequirementScope"/);
  assert.doesNotMatch(requirements, /product-selected-scope/);
  assert.doesNotMatch(requirements, /productNodeChildViews|:child-views|:show-all-children/);
  assert.match(requirements, /function toggleProductNode\(key\)/);
  assert.match(requirements, /selectedRequirementScopeReady = computed\(\(\) => \(\s*isRequirementScopeComplete\(selectedRequirementScope\.value\)/);
  assert.match(requirements, /:disabled="saving"\s*:title="selectedRequirementScopeReady/);
  assert.match(requirements, /if \(!isRequirementScopeComplete\(scope\)\) \{\s*openNewRequirementDialog\(\{ event \}\);\s*return;/);
  assert.match(requirements, /const productLocked = isRequirementScopeComplete\(productScope\)/);
  assert.match(requirements, /newRequirementProductLocked\.value = productLocked/);
  assert.match(requirements, /productScopeLevel: scope\.productScopeLevel/);
  assert.match(requirements, /v-if="newRequirementProductLocked" class="product-locked-scope"/);
  assert.match(requirements, /requirementScopeLabel\(newDraft\.productScopeLevel\)/);
  assert.match(requirements, /requirementScopePath\(newDraft\)/);
  assert.match(requirements, /\["product", "customProduct"\]\.includes\(newDraft\.productScopeLevel\)/);
  assert.match(requirements, /newRequirementValid = computed\(\(\) => Boolean\([\s\S]*isRequirementScopeComplete\(newDraft\)/);
  assert.match(requirements, /!newRequirementProductLocked\.value\s*&& !productSelectionReady\(newDraft\)/);
  assert.match(requirements, /newRequirementProductLocked\.value \|\| newDraft\.productSource === "custom" \|\| \(!productLoading\.value && !productError\.value\)/);
});

test("locked concrete products render a static product card without entering the business draft", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const canvas = await source("RequirementMindMapCanvas.vue");
  const api = await source("../../api/dev-management.js");
  const lockedScope = requirements.match(
    /<div v-if="newRequirementProductLocked" class="product-locked-scope"[\s\S]*?(?=\n\s*<div v-else class="product-source-form")/,
  )?.[0] || "";
  const requirementPayload = api.match(/export function requirementPayload[\s\S]*?\n}\n/)?.[0] || "";

  assert.equal(canvas.match(/productSnapshot: data\.kind === "product" \? \{ \.\.\.product \} : null/g)?.length, 2);
  assert.match(requirements, /const newRequirementLockedProductSnapshot = ref\(null\)/);
  assert.match(requirements, /const \{ productSnapshot = null, \.\.\.draftProductScope \} = productScope \|\| \{\}/);
  assert.match(requirements, /newRequirementLockedProductSnapshot\.value = productLocked[\s\S]*?productSnapshot\s*: null/);
  assert.match(requirements, /productSnapshot: scope\.productSnapshot \|\| null/);
  assert.match(requirements, /customProduct: newDraft\.productSource === "custom" \? snapshot : null/);
  assert.match(requirements, /snapshot \? \[snapshot, \.\.\.catalogProducts\.value\] : catalogProducts\.value/);

  assert.match(lockedScope, /v-if="newRequirementLockedProductPreview"/);
  assert.match(lockedScope, /aria-labelledby="new-requirement-locked-product-label"/);
  assert.match(lockedScope, /<ProductCatalogCardSummary :product="newRequirementLockedProductPreview" \/>/);
  assert.match(lockedScope, /newRequirementLockedProductStatus/);
  assert.match(lockedScope, /newRequirementLockedProductPreview\.kingdeeCode \|\| "未编码"/);
  assert.doesNotMatch(lockedScope, /type="radio"|@click|@change|product-locked-scope-code/);
  assert.doesNotMatch(requirementPayload, /productSnapshot/);
  assert.match(requirements, /\.product-locked-product-card \{[^}]*width: min\(420px, 100%\)[^}]*border-radius: 4px/);
  assert.ok((requirements.match(/newRequirementLockedProductSnapshot\.value = null/g) || []).length >= 2);
});

test("custom product snapshots preserve complete locked-card information", () => {
  const preview = buildRequirementProductPreview({
    productSource: "custom",
    productScopeLevel: "customProduct",
    customTreeId: 7,
    customScopeNodeId: 73,
    product: "自定义产品全称",
    productKingdeeCode: "CUSTOM-73",
    customProduct: {
      customProductId: 73,
      name: "自定义产品全称",
      abbr: "自定义简称",
      model: "MODEL-CUSTOM",
      brand: "内部品牌",
      kingdeeCode: "CUSTOM-73",
      lifecycle: "试产",
      hasCoverImage: true,
      coverThumbnailUrl: "/cover/custom-73",
      isActive: true,
    },
  });

  assert.deepEqual({
    name: preview.name,
    abbr: preview.abbr,
    model: preview.model,
    brand: preview.brand,
    kingdeeCode: preview.kingdeeCode,
    lifecycle: preview.lifecycle,
    hasCoverImage: preview.hasCoverImage,
    coverThumbnailUrl: preview.coverThumbnailUrl,
    isActive: preview.isActive,
  }, {
    name: "自定义产品全称",
    abbr: "自定义简称",
    model: "MODEL-CUSTOM",
    brand: "内部品牌",
    kingdeeCode: "CUSTOM-73",
    lifecycle: "试产",
    hasCoverImage: true,
    coverThumbnailUrl: "/cover/custom-73",
    isActive: true,
  });
  assert.equal(requirementProductPreviewStatus(preview), "试产");
});

test("new requirement sections place content before scheduling and product ownership", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const fields = await source("RequirementCreateFields.vue");
  const modal = requirements.match(
    /<section class="product-new-modal" role="dialog" aria-modal="true" :aria-label="newRequirementCreatesSoftware[^>]*>([\s\S]*?)<footer class="product-modal-foot">/,
  )?.[1] || "";
  const headings = [...modal.matchAll(/<h3(?:\s[^>]*)?>([^<]+)/g)].map((match) => match[1].trim());

  assert.deepEqual(headings, ["产品归属"]);
  assert.match(modal, /<RequirementCreateFields[\s\S]*产品归属/);
  assert.deepEqual([...fields.matchAll(/<h3(?:\s[^>]*)?>([^<]+)/g)].map((match) => match[1].trim()), ["基础信息", "{{ label }}需求内容", "执行安排"]);
  assert.match(fields, /<RequirementRichTextEditor v-model="draft\.description"[\s\S]*<RequirementRichTextEditor v-model="draft\.expectedOutcome"/);
  assert.match(modal, /<section class="product-edit-card">\s*<header class="product-edit-card-head">\s*<h3>\s*产品归属\s*<em class="product-required-mark" aria-hidden="true">\*<\/em>\s*<span class="sr-only">（必填）<\/span>\s*<\/h3>/);
  assert.equal(requirements.match(/class="product-required-mark"/g)?.length, 2);
  assert.match(requirements, /\.product-form-field em, \.product-required-mark \{ color: #dc2626; font-style: normal; \}/);
  assert.doesNotMatch(modal, /product-edit-card--product-picker/);
});

test("new requirement dialog only closes from explicit controls or successful creation", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const modal = requirements.match(
    /<div v-if="newRequirementOpen && canCreateRequirements" class="product-modal-layer">[\s\S]*?(?=\n\s*<div v-if="convertProjectOpen)/,
  )?.[0] || "";
  const escapeHandler = requirements.match(
    /function handleBoardEscape\(event\) \{[\s\S]*?\n\}/,
  )?.[0] || "";
  const createHandler = requirements.match(
    /async function createRequirementItem\(\) \{[\s\S]*?\n\}/,
  )?.[0] || "";

  assert.ok(modal);
  assert.doesNotMatch(modal, /@click\.self="closeNewRequirement"/);
  assert.equal(modal.match(/@click="closeNewRequirement"/g)?.length, 2);
  assert.match(modal, /aria-label="关闭弹窗"[^>]*@click="closeNewRequirement"/);
  assert.match(modal, />取消<\/button>/);

  assert.match(escapeHandler, /newRequirementOpen\.value\) closeNewRequirement\(\)/);
  assert.match(escapeHandler, /event\.preventDefault\(\);\s*event\.stopImmediatePropagation\(\)/);
  assert.match(createHandler, /newRequirementOpen\.value = false/);
  assert.match(createHandler, /openDetail\(item\)/);
});

test("unlocked creation filters the full active snapshot locally and uses card choices", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const pickerWrapper = await source("RequirementProductCardPicker.vue");
  const picker = await source("ProductCatalogCardPicker.vue");
  const cardFrame = await source("ProductCatalogCardFrame.vue");

  assert.match(requirements, /import RequirementProductCardPicker/);
  assert.match(requirements, /items: catalogActiveProducts/);
  assert.match(requirements, /const requirementCatalog = useSharedProductCatalog\(\)/);
  assert.doesNotMatch(requirements, /loadProducts|loadCategoryB|getProductCatalogNodes/);
  assert.match(requirements, /changeNewRequirementProductScope\('categoryB', \$event\)/);
  assert.match(requirements, /<RequirementProductCardPicker/);
  assert.match(requirements, /:products="newProductChoices"/);
  assert.doesNotMatch(requirements, /retryNewRequirementProducts/);
  assert.match(requirements, /productScopeLevel: newDraft\.levelFour \? "levelFour" : "categoryB",\s*productArchiveId: null/);
  assert.match(requirements, /changeProductScope\(newDraft, "product", value\)/);
  assert.doesNotMatch(requirements, /:options="newProductOptions"/);

  assert.match(picker, /<ProductCatalogCardFrame :product="product"/);
  assert.match(cardFrame, /<ProductCatalogCardSummary :product="product"/);
  assert.doesNotMatch(cardFrame, /<ProductCatalogCardSummary[^>]*show-status/);
  assert.match(picker, /type="radio"/);
  assert.match(pickerWrapper, /当前产品分类共同硬件需求/);
  assert.match(picker, /product\.model/);
  assert.match(picker, /product\.kingdeeCode/);
  assert.match(picker, /正在加载产品/);
  assert.match(picker, /产品加载失败/);
  assert.match(pickerWrapper, /当前产品分类下暂无有效产品/);
  assert.match(picker, /grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
  assert.match(picker, /\.product-card-picker-card:focus-within \{ outline: 2px solid #002fa7; outline-offset: -2px; \}/);
  assert.match(picker, /\.product-card-picker-empty-choice:focus-within \{ outline: 2px solid #002fa7; outline-offset: 2px; \}/);

});

test("requirement product preview enriches active products from the current catalog", () => {
  const requirement = {
    productScopeLevel: "product",
    productArchiveId: 17,
    productIsActive: true,
    productDomain: "历史产品域",
    productCategoryA: "历史二级分类",
    productCategoryB: "历史产品分类",
    product: "历史产品名称",
    productKingdeeCode: "OLD-17",
  };
  const preview = buildRequirementProductPreview(requirement, [{
    productArchiveId: 17,
    productDomain: "当前产品域",
    categoryA: "当前二级分类",
    categoryB: "当前产品分类",
    name: "当前产品全称",
    abbr: "当前简称",
    model: "MODEL-17",
    brand: "品牌甲",
    kingdeeCode: "KD-17",
    lifecycle: "在售",
    hasCoverImage: true,
    isActive: true,
  }]);

  assert.deepEqual({
    name: preview.name,
    abbr: preview.abbr,
    model: preview.model,
    brand: preview.brand,
    kingdeeCode: preview.kingdeeCode,
    lifecycle: preview.lifecycle,
    hasCoverImage: preview.hasCoverImage,
    isActive: preview.isActive,
    isHistorical: preview.isHistorical,
  }, {
    name: "当前产品全称",
    abbr: "当前简称",
    model: "MODEL-17",
    brand: "品牌甲",
    kingdeeCode: "KD-17",
    lifecycle: "在售",
    hasCoverImage: true,
    isActive: true,
    isHistorical: false,
  });
  assert.equal(preview.productDomain, "当前产品域");
  assert.equal(preview.categoryA, "当前二级分类");
  assert.equal(preview.categoryB, "当前产品分类");
  assert.equal(requirementProductPreviewStatus(preview), "在售");
});

test("requirement product preview follows inactive products and falls back only when absent", () => {
  const snapshot = {
    productScopeLevel: "product",
    productArchiveId: 18,
    productDomain: "产品域",
    productCategoryA: "二级分类",
    productCategoryB: "产品分类",
    product: "快照产品",
    productKingdeeCode: "OLD-18",
  };
  const staleCatalogProduct = {
    productArchiveId: 18,
    name: "不应显示的缓存名称",
    abbr: "残留简称",
    model: "STALE",
    kingdeeCode: "STALE-18",
    lifecycle: "在售",
    hasCoverImage: true,
    isActive: true,
  };

  const inactive = buildRequirementProductPreview(
    { ...snapshot, productIsActive: false },
    [staleCatalogProduct],
  );
  assert.equal(inactive.name, staleCatalogProduct.name);
  assert.equal(inactive.kingdeeCode, "STALE-18");
  assert.equal(inactive.abbr, "残留简称");
  assert.equal(inactive.hasCoverImage, true);
  assert.equal(inactive.isHistorical, false);
  assert.equal(requirementProductPreviewStatus(inactive), "已淘汰");

  const historical = buildRequirementProductPreview(
    { ...snapshot, productIsActive: null },
    [],
  );
  assert.equal(historical.name, "快照产品");
  assert.equal(historical.kingdeeCode, "OLD-18");
  assert.equal(historical.isActive, null);
  assert.equal(historical.isHistorical, true);
  assert.equal(requirementProductPreviewStatus(historical), "历史");
});

test("requirement product preview excludes shared scopes and invalid product identities", () => {
  for (const productScopeLevel of ["productDomain", "categoryA", "categoryB"]) {
    assert.equal(buildRequirementProductPreview({ productScopeLevel, productArchiveId: 18 }), null);
  }
  assert.equal(buildRequirementProductPreview({ productArchiveId: 18 }), null);
  assert.equal(buildRequirementProductPreview({ productScopeLevel: "product", productArchiveId: null }), null);
  assert.equal(buildRequirementProductPreview({ productScopeLevel: "product", productArchiveId: "invalid" }), null);
});

test("read-only requirement details render a static shared product card without a duplicate code field", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const readOnlyDetail = requirements.match(
    /<div v-else class="product-drawer-body product-detail-body">[\s\S]*?<div v-if="!selectedMallPending" class="product-detail-callout">/,
  )?.[0] || "";

  assert.match(requirements, /import ProductCatalogCardSummary/);
  assert.match(requirements, /buildRequirementProductPreview/);
  assert.doesNotMatch(requirements, /loadRequirementProductPreview|requirementCatalog\.loadProducts/);
  assert.match(readOnlyDetail, /v-if="selectedRequirementProductPreview"/);
  assert.match(readOnlyDetail, /<ProductCatalogCardSummary :product="selectedRequirementProductPreview"/);
  assert.doesNotMatch(readOnlyDetail, /<ProductCatalogCardSummary[^>]*show-status/);
  assert.match(readOnlyDetail, /selectedRequirementProductStatus/);
  assert.match(readOnlyDetail, /selectedRequirementProductPreview\.kingdeeCode/);
  assert.doesNotMatch(readOnlyDetail, /<div><span>金蝶编码<\/span>/);
  const productPreview = readOnlyDetail.match(/<article[\s\S]*?<\/article>/)?.[0] || "";
  assert.doesNotMatch(productPreview, /<button|@click|href=/);
  assert.doesNotMatch(readOnlyDetail, /requirement\.change-product|更改产品归属/);
});

test("read-only requirement details group related attributes into semantic cards", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const drawerHeader = requirements.match(
    /<header class="product-drawer-head">[\s\S]*?<\/header>/,
  )?.[0] || "";
  const readOnlyDetail = requirements.match(
    /<div v-else class="product-drawer-body product-detail-body">[\s\S]*?<div v-if="!selectedMallPending" class="product-detail-callout">/,
  )?.[0] || "";
  const section = (name) => readOnlyDetail.match(
    new RegExp(`<section class="[^"]*product-detail-card[^"]*" data-detail-section="${name}"[\\s\\S]*?<\\/section>`),
  )?.[0] || "";

  assert.equal(readOnlyDetail.match(/data-detail-section=/g)?.length, 6);
  assert.equal(readOnlyDetail.match(/aria-labelledby="requirement-detail-[^"]+-heading"/g)?.length, 6);

  assert.match(drawerHeader, /<h2 v-else>{{ drawerEditing \? "编辑硬件需求" : "硬件需求详情" }}<\/h2>/);
  assert.doesNotMatch(drawerHeader, /product-status-tag|requirementStage\(selectedRequirement\)/);
  assert.match(readOnlyDetail, /<div class="product-detail-title-block">[\s\S]*?<section class="product-detail-card" data-detail-section="basic"/);

  const expectedHeadings = ["基础信息", "硬件需求内容", "产品归属", "执行安排", "关联项目", "附件"];
  let previousHeadingIndex = -1;
  for (const heading of expectedHeadings) {
    const headingIndex = readOnlyDetail.indexOf(`>${heading}</h3>`);
    assert.ok(headingIndex > previousHeadingIndex, `${heading} should appear in card order`);
    previousHeadingIndex = headingIndex;
  }

  const basicSection = section("basic");
  assert.match(
    basicSection,
    /<div class="product-detail-grid product-detail-basic-grid">[\s\S]*?>硬件需求类型<[\s\S]*?>硬件需求阶段<[\s\S]*?>提交日期<[\s\S]*?>创建人</,
  );
  assert.match(basicSection, /class="product-status-tag" :class="requirementStageToneClass\(requirementStage\(selectedRequirement\)\)"/);
  assert.match(basicSection, /requirementCreator\(selectedRequirement\)/);
  assert.doesNotMatch(basicSection, />归属层级|>执行月份/);
  assert.match(requirements, /\.product-detail-basic-grid \{ grid-template-columns: repeat\(2, minmax\(0, 1fr\)\); \}/);

  assert.match(section("product"), /aria-labelledby="requirement-detail-product-heading"/);
  assert.match(section("product"), /<div class="product-detail-grid">/);
  assert.doesNotMatch(section("product"), /product-detail-basic-grid/);
  assert.match(section("product"), />归属层级</);
  assert.match(section("product"), />归属路径</);
  assert.match(section("product"), /aria-label="具体产品"/);
  assert.match(section("product"), /class="product-detail-product-row"/);

  assert.match(section("schedule"), />执行月份</);

  assert.match(section("schedule"), /formatDevelopmentPeriod\(selectedRequirement\.targetMonth\) \|\| "未设置月份"/);

  assert.match(section("content"), />硬件需求描述</);
  assert.match(section("content"), />预期结果</);
  assert.match(section("projects"), /selectedRequirementProjects\.length/);
  assert.match(section("projects"), /该硬件需求当前未关联项目/);
  assert.match(section("attachments"), /selectedRequirement\.attachments\?\.length/);
  assert.match(section("attachments"), /暂无附件/);
  assert.doesNotMatch(readOnlyDetail, /product-detail-section|product-detail-product-card/);
});

test("dimension cards stay unchanged while mind-map cards move type and people metadata", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const canvas = await source("RequirementMindMapCanvas.vue");
  const card = await source("RequirementMindMapRequirementCard.vue");
  const footer = await source("RequirementMindMapCardFooter.vue");
  const layout = await source("requirement-mind-map-layout.js");
  const dimensionCards = requirements.match(
    /<article\s+v-for="item in section\.items"[\s\S]*?<\/article>/,
  )?.[0] || "";
  const mindMapCard = canvas.match(
    /<template #node-catalog-requirement="\{ data \}">[\s\S]*?<\/template>/,
  )?.[0] || "";

  assert.match(requirements, /function requirementCreator\(item\)/);
  assert.match(requirements, /resolveRequirementCreatorDisplay\([\s\S]*employeeById\(item\?\.createdByUserId\)/);
  assert.match(requirements, /requirementCreator\(item\),[\s\S]*item\.createdBy,[\s\S]*item\.createdByUserId,[\s\S]*item\.owner,/);
  assert.match(requirements, /createdBy: requirementCreator\(item\)/);
  assert.doesNotMatch(requirements, /mindMapStage/);
  assert.match(canvas, /return item\?\.stage \|\| "未指定阶段"/);
  assert.match(requirements, /const customMindMapRequirements = computed/);
  assert.match(requirements, /:requirements="customMindMapRequirements"/);
  assert.match(dimensionCards, /class="mini-requirement-product"[\s\S]*<b>关联产品：<\/b>[\s\S]*requirementCardProduct\(item, catalogProducts\)/);
  assert.doesNotMatch(dimensionCards, /创建人|负责人|requirementCreator\(item\)|item\.owner/);
  assert.match(mindMapCard, /<RequirementMindMapRequirementCard[\s\S]*:requirement-type="requirementType\(data\.item\)"[\s\S]*:priority="data\.item\.priority \|\| '未定级'"/);
  assert.doesNotMatch(mindMapCard, /class="requirement-map-requirement-meta"/);
  assert.match(mindMapCard, /:title="data\.item\.title \|\| '未命名硬件需求'"[\s\S]*:stage="requirementStage\(data\.item\)"[\s\S]*:target-month="formatDevelopmentPeriod\(data\.item\.targetMonth\)"[\s\S]*:creator="requirementCreator\(data\.item\)"[\s\S]*:owner="requirementOwner\(data\.item\)"/);
  assert.doesNotMatch(mindMapCard, /:requirement-no=/);
  assert.match(card, /class="requirement-map-requirement-stage"[\s\S]*:class="requirementStageToneClass\(stage\)"[\s\S]*\{\{ stage \}\}/);
  assert.doesNotMatch(card, /requirementNo/);
  assert.match(card, /class="requirement-map-requirement-head-tags"[\s\S]*class="requirement-map-requirement-type"[\s\S]*\{\{ requirementType \}\}[\s\S]*class="requirement-map-requirement-priority"/);
  assert.match(card, /<RequirementMindMapCardFooter[\s\S]*:target-month="targetMonth"[\s\S]*:creator="creator"[\s\S]*:owner="owner"/);
  assert.doesNotMatch(card, /<RequirementMindMapCardFooter[\s\S]*:stage=/);
  assert.match(canvas, /function requirementType\(item\)[\s\S]*"未指定类型"/);
  assert.match(canvas, /function requirementCreator\(item\)[\s\S]*"未知创建人"/);
  assert.match(canvas, /function requirementOwner\(item\)[\s\S]*"未指定负责人"/);
  assert.match(canvas, /function requirementCardAriaLabel\(item\)[\s\S]*formatDevelopmentPeriod\(item\?\.targetMonth\) \|\| "未设置月份"[\s\S]*\$\{item\?\.requirementNo \|\| item\?\.defectNo \|\| item\?\.id\}[\s\S]*\$\{label\}类型 \$\{requirementType\(item\)\}[\s\S]*\$\{label\}阶段 \$\{requirementStage\(item\)\}[\s\S]*执行月份 \$\{targetMonth\}[\s\S]*创建人 \$\{requirementCreator\(item\)\}\$\{ownerLabel\}/);
  assert.match(canvas, /const ownerLabel = props\.showRequirementOwner \? `，负责人 \$\{requirementOwner\(item\)\}` : ""/);
  assert.match(mindMapCard, /:aria-label="requirementCardAriaLabel\(data\.item\)"/);
  assert.deepEqual(
    [...footer.matchAll(/label: "([^"]+)"/g)].map((match) => match[1]),
    ["执行月份", "创建人", "负责人"],
  );
  assert.doesNotMatch(footer, /requirementType|需求类型|props\.stage/);
  assert.match(footer, /value: props\.targetMonth \|\| "待规划"/);
  assert.match(footer, /<b v-if="field\.showLabel !== false">/);
  assert.match(footer, /grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
  assert.match(footer, /:title="`\$\{field\.label\}：\$\{field\.value\}`"/);
  assert.match(card, /ResizeObserver/);
  assert.match(card, /document\.fonts\?\.ready/);
  assert.match(card, /window\.requestAnimationFrame\(measureCard\)/);
  assert.match(card, /\.requirement-map-requirement-type \{[^}]*background: #eaf1ff;[^}]*color: #315b91;/);
  assert.match(card, /\.requirement-map-requirement-priority\.is-p0 \{[^}]*color: #c7255d;/);
  assert.match(card, /\.requirement-map-requirement-priority\.is-p2 \{ background: #e9f0ff; color: #1f57c9; \}/);
  assert.match(requirements, /\.product-mini-tag\.is-p2 \{ background: #e9f0ff; color: #1f57c9; \}/);
  assert.match(requirements, /\.product-priority-mark\.is-p2 \{ background: #e9f0ff; color: #1f57c9; \}/);
  assert.match(layout, /requirementHeight: 92/);
  assert.doesNotMatch(layout, /requirementMaxWidth/);
});

test("mind-map requirement cards shrink before wrapping and only grow vertically", async () => {
  const card = await source("RequirementMindMapRequirementCard.vue");
  const footer = await source("RequirementMindMapCardFooter.vue");

  assert.equal(nextRequirementMindMapCardFit("normal"), "compact");
  assert.equal(nextRequirementMindMapCardFit("compact"), "dense");
  assert.equal(nextRequirementMindMapCardFit("dense"), "");
  assert.equal(nextRequirementMindMapCardFit("unknown"), "normal");
  assert.equal(expandedRequirementMindMapCardHeight({
    current: 92,
    available: 78,
    required: 124,
    minimum: 92,
  }), 138);

  assert.match(card, /const fit = ref\("normal"\)/);
  assert.match(card, /nextRequirementMindMapCardFit\(fit\.value\)/);
  assert.match(card, /if \(!wrapped\.value && overflowsHorizontally\)[\s\S]*nextRequirementMindMapCardFit\(fit\.value\)[\s\S]*wrapped\.value = true/);
  assert.match(card, /publishSize\(REQUIREMENT_MIND_MAP_METRICS\.requirementWidth, nextHeight\)/);
  assert.doesNotMatch(card, /expandedWidth|requirementMaxWidth/);
  assert.match(card, /data-fit="compact"[\s\S]*font-size: 11px[\s\S]*data-fit="dense"[\s\S]*font-size: 10px/);
  assert.match(card, /data-wrapped="true"[\s\S]*white-space: normal[\s\S]*overflow-wrap: anywhere/);
  assert.match(footer, /grid-template-columns: max-content max-content max-content/);
  assert.match(footer, /data-wrapped="true"[\s\S]*grid-template-columns: repeat\(3, minmax\(0, 1fr\)\)/);
  assert.doesNotMatch(card, /line-clamp|text-overflow|ellipsis|max-width: 74px/);
  assert.doesNotMatch(footer, /text-overflow|ellipsis|truncated/);
});

test("new requirement dialog restores focus and preserves the selected catalog path", async () => {
  const requirements = await source("RequirementsBoard.vue");

  assert.match(requirements, /ref="newRequirementNameInput"/);
  assert.match(requirements, /newRequirementNameInput\.value\?\.focus\?\.\(\)/);
  assert.match(requirements, /focusTarget\?\.isConnected/);
  assert.match(requirements, /window\.addEventListener\("keydown", handleBoardEscape\)/);
  assert.match(requirements, /window\.removeEventListener\("keydown", handleBoardEscape\)/);
  assert.match(requirements, /manualExpandedProductNodeIds\.value = new Set\(\[/);
  assert.doesNotMatch(requirements, /productNodeChildViews|\[scope\.id\]: "requirements"/);
  assert.match(requirements, /filters\.search = ""/);
  assert.match(requirements, /filters\.stage = visibleRequirementStageOptions\.value\[0\] \|\| ""/);
  assert.doesNotMatch(requirements, /ProductArchiveReadonlyDrawer|openProductDetail|selectedProductDetail/);
});

test("requirement API creates, updates, and approves with editable product scope fields", async () => {
  const api = await readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8");
  const contentPayload = api.match(/export function requirementContentPayload[\s\S]*?\n}\n\nexport /)?.[0] || "";
  const updatePayload = api.match(/export function requirementUpdatePayload[\s\S]*?\n}\n\nexport /)?.[0] || "";
  const reviewPayload = api.match(/export async function reviewMallRequirement[\s\S]*?\n}\n\nexport /)?.[0] || "";

  assert.match(api, /productScopeLevel: normalizedRequirementScopeLevel\(item\.productScopeLevel\)/);
  assert.match(api, /requirementType: item\.requirementType \?\? item\.source \?\? ""/);
  assert.match(api, /requirementType: values\.requirementType \|\| ""/);
  assert.doesNotMatch(api.match(/export function requirementPayload[\s\S]*?\n}\n/)?.[0] || "", /\n\s+source:/);
  assert.match(api, /productArchiveId: productScopeLevel === "product"/);
  assert.match(api, /createRequirement\(values\)[\s\S]*?requirementPayload\(values\)/);
  assert.match(updatePayload, /\.\.\.mutableValues/);
  assert.match(contentPayload, /\.\.\.requirementScopePayload\(values\)/);
  assert.match(reviewPayload, /decision: "approve",[\s\S]*?\.\.\.requirementScopePayload\(values\)/);
  assert.match(api, /updateRequirement\(id, values\)[\s\S]*?requirementUpdatePayload\(values\)/);
  assert.match(api, /isManual: Boolean\(item\.isManual\)/);
  assert.match(api, /isInherited: Boolean\(item\.isInherited\)/);
  assert.match(api, /isConversion: Boolean\(item\.isConversion\)/);
});

test("requirement type is required without a client default and uses the shared selector", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const referenceData = await readFile(new URL("../../data/useDevManagementReferenceData.js", import.meta.url), "utf8");
  const schedule = await source("ScheduleBoard.vue");
  const customTree = await source("custom-product-tree.js");
  const layout = await source("requirement-mind-map-layout.js");
  const fields = await source("RequirementCreateFields.vue");
  const validation = await source("requirement-create.js");
  const newModal = requirements.match(
    /<section class="product-new-modal" role="dialog" aria-modal="true" :aria-label="newRequirementCreatesSoftware[^>]*>[\s\S]*?<footer class="product-modal-foot">/,
  )?.[0] || "";

  assert.match(referenceData, /requirementTypeOptions: \[\]/);
  assert.match(referenceData, /requirements\?\.types \|\| data\?\.requirements\?\.sources/);
  assert.match(requirements, /requirementType: ""/);
  assert.match(requirements, /requirementCreateErrors\(newDraft/);
  assert.match(validation, /typeOptions\.includes\(draft\.requirementType\)/);
  assert.match(fields, /\{\{ label \}\}需求类型/);
  assert.match(fields, /v-model="draft\.requirementType"/);
  assert.match(fields, /:options="typeOptions"/);
  assert.match(fields, /:clearable="false"/);
  assert.match(newModal, /:type-options="requirementTypeOptions"/);
  assert.match(newModal, /newRequirementCreatesSoftware \? '软件' : '硬件'/);
  assert.match(requirements, /v-model="detailDraft\.requirementType"/);
  assert.match(requirements, /selectedRequirement\.requirementType \|\| "未指定类型"/);
  assert.doesNotMatch(requirements, /硬件需求类型：\{\{ item\.requirementType \|\| "未指定类型" \}\}/);
  assert.match(requirements, /v-if="requirementCardDescription\(item\)" class="mini-requirement-description"/);
  assert.match(schedule, /:requirement-label="activeTypeLabel.item"/);
  assert.match(await source("ScheduleRecordCard.vue"), /\{\{ requirementLabel \}\}类型：\{\{ item\.requirementType \|\| "未指定类型" \}\}/);
  assert.match(customTree, /item\.requirementType/);
  assert.match(layout, /item\?\.requirementType/);
  assert.doesNotMatch(requirements, /需求来源|未指定来源|sourceOptions|(?:newDraft|detailDraft|item|selectedRequirement)\.source\b/);
});

test("requirement editing exposes required product ownership immediately above related projects", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const editingDetail = requirements.match(
    /<div v-if="drawerEditing" class="product-drawer-body product-form-body">[\s\S]*?<div v-else class="product-drawer-body product-detail-body">/,
  )?.[0] || "";
  const readOnlyDetail = requirements.match(
    /<div v-else class="product-drawer-body product-detail-body">[\s\S]*?<footer class="product-drawer-foot">/,
  )?.[0] || "";

  const editingHeadings = [...editingDetail.matchAll(/<h3(?: [^>]*)?>([^<]+)<\/h3>/g)]
    .map((match) => match[1]);
  assert.deepEqual(editingHeadings, ["基础信息", "硬件需求内容", "执行安排", "附件", "关联项目"]);
  assert.match(
    editingDetail,
    /<h3>硬件需求内容<\/h3>[\s\S]*?<RequirementRichTextEditor v-model="detailDraft\.description"[\s\S]*?<RequirementRichTextEditor v-model="detailDraft\.expectedOutcome"/,
  );
  assert.match(editingDetail, />硬件需求阶段<[\s\S]*?v-model="detailDraft\.stage"[\s\S]*?:disabled="saving \|\| detailStageControlled/);
  assert.match(requirements, /const stageOptions = computed\(\(\) => \{[\s\S]*?manuallyTransitionableStages/);
  assert.match(requirements, /function requirementStage\(item\) \{\s*return String\(item\?\.stage \|\| ""\);/);
  assert.doesNotMatch(requirements, /stageByStatus|requirementStatusOptions/);
  assert.match(requirements, /const values = \{\s*\.\.\.detailDraft,[\s\S]*?await save\(selectedRequirement\.value\.id, productTransfer\s*\? withRequirementProductScope\(values, createDraft\(selectedRequirement\.value\)\)/);
  assert.match(editingDetail, /id="requirement-detail-product-edit-heading">[\s\S]*?产品归属[\s\S]*?product-required-mark/);
  assert.ok(
    editingDetail.indexOf('id="requirement-detail-product-edit-heading"')
      < editingDetail.indexOf('<h3>关联项目</h3>'),
  );

  assert.match(editingDetail, /<RequirementProductOwnershipPicker[\s\S]*@change="changeDetailProductOwnership"/);


  assert.match(readOnlyDetail, />归属层级</);
  assert.match(readOnlyDetail, />归属路径</);
  assert.match(readOnlyDetail, /v-if="selectedRequirementProductPreview"/);
  assert.match(requirements, /:disabled="saving(?: \|\| [^"]+)?"[^>]*@click="saveDetail"/);
  assert.match(requirements, /if \(!isRequirementScopeComplete\(detailDraft\)\) \{[\s\S]*请选择完整且有效的产品归属/);
  assert.match(requirements, /detailProductScopeChanged\.value[\s\S]*scheduleRequirementMindMapAfterScopeChange\(item\)/);
  assert.doesNotMatch(requirements, /await syncRequirementMindMapAfterScopeChange\(item/);
  assert.match(
    requirements,
    /customTreeId\.value = treeId;\s*customDirectoryNodeId\.value = null;[\s\S]*updateRequirementViewUrl\("product", \{ replace: true \}\)/,
  );
  assert.match(
    requirements,
    /mindMapProductSource\.value = REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE;[\s\S]*Object\.assign\(archiveDirectoryScope, \{\s*domain: "", categoryA: "", categoryB: "", levelFour: "", productId: null,/,
  );
  assert.doesNotMatch(requirements, /archiveDirectoryScopeFromRequirement/);
  assert.match(requirements, /需求已移动，但当前筛选下不可见/);
  assert.match(requirements, /updateRequirementViewUrl\("product", \{ replace: true \}\)/);
});

test("product ownership relocation is detached, bounded, and cancels stale navigation", async () => {
  const requirements = await source("RequirementsBoard.vue");
  const canvas = await source("RequirementMindMapCanvas.vue");

  assert.match(
    requirements,
    /function scheduleRequirementMindMapAfterScopeChange\(item\)[\s\S]*REQUIREMENT_MIND_MAP_NAVIGATION_TIMEOUT_MS[\s\S]*void Promise\.race\(/,
  );
  assert.match(
    requirements,
    /function requirementMindMapNavigationCurrent\(epoch, source, treeId = null\)[\s\S]*epoch !== requirementMindMapNavigationEpoch[\s\S]*!props\.active[\s\S]*activeView\.value !== "product"/,
  );
  assert.match(requirements, /function changeRequirementView[\s\S]*requirementMindMapNavigationEpoch \+= 1/);
  assert.match(requirements, /function selectProductDirectoryFilter[\s\S]*requirementMindMapNavigationEpoch \+= 1/);
  assert.match(requirements, /function handleRequirementViewPopState[\s\S]*requirementMindMapNavigationEpoch \+= 1/);
  assert.match(canvas, /REQUIREMENT_REVEAL_VIEWPORT_TIMEOUT_MS = 1_000/);
  assert.match(
    canvas,
    /runAutomaticViewportChange\([\s\S]*timeoutMs: REQUIREMENT_REVEAL_VIEWPORT_TIMEOUT_MS[\s\S]*AUTOMATIC_VIEWPORT_TIMEOUT/,
  );
});

test("project and version relation editors only expose explicit manual links", async () => {
  const projects = await source("ProjectsBoard.vue");
  const versions = await source("VersionsBoard.vue");

  assert.match(projects, /listRequirements\(\)/);
  assert.match(projects, /projectMatchesRequirementScope\(item, project, \{ requireActive: true \}\)/);
  assert.match(projects, /历史关联，可取消；取消后不能重新添加/);
  assert.match(projects, /保存关联/);
  assert.match(versions, /requirementCoversProduct\(requirement, selectedProduct\.value\)/);
  assert.match(versions, /id="version-relations-heading">关联硬件需求</);
  assert.match(versions, /历史关联，可取消/);
  assert.doesNotMatch(projects, /范围继承/);
  assert.doesNotMatch(versions, /范围继承/);
});

test("saved software associations classify archive creations and use the same transfer route", async () => {
  const requirements = await source("RequirementsBoard.vue");

  assert.match(requirements, /isSoftwareArchiveScope\(\{[\s\S]*productDomain: newDraft\.productDomain,[\s\S]*productCategoryA: newDraft\.productCategoryA/);
  assert.match(requirements, /const newRequirementCreatesSoftware = computed\(\(\) => isSoftwareArchiveScope/);
  assert.match(requirements, /function createRequirementItem\(\)[\s\S]*item\.recordKind === "software"[\s\S]*publishRequirementProductChange\(\{ kind: "software"/);
  assert.match(requirements, /detailDraft\.productSource === "custom"[\s\S]*isSoftwareArchiveScope\(\{/);
  assert.match(requirements, /productTransferSelection\(\s*detailDirectoryScope\(detailDraft\)/);
  assert.match(requirements, /readOnlySoftwareRequirementsForMindMap = computed/);
  assert.match(requirements, /productCatalogMeta\.softwareRequirementScopes/);
  assert.doesNotMatch(requirements, /isTeachingSoftwareArchive/);
});
