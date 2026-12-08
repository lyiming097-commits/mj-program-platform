import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  buildCustomRequirementSourceTree,
  collectCustomExpandedIds,
  customScopeFromNode,
} from "./custom-product-tree.js";
import { buildProductDirectoryPickerItems } from "./requirement-product-directory-filter.js";
import {
  buildRequirementMindMapSearch,
  parseRequirementMindMapNavigation,
} from "./requirement-mind-map-navigation.js";
import {
  CUSTOM_PRODUCT_COVER_MAX_BYTES,
  customProductKindLabel,
  customProductPreview,
  formatCustomProductFileSize,
  validateCustomProductCover,
} from "./custom-product-form.js";

const requirementsBoardSource = readFileSync(
  new URL("./RequirementsBoard.vue", import.meta.url),
  "utf8",
);
const generalSettingsSource = readFileSync(
  new URL("../GeneralSettingsBoard.vue", import.meta.url),
  "utf8",
);
const customTreeWorkspaceSource = readFileSync(
  new URL("./CustomProductTreesWorkspace.vue", import.meta.url),
  "utf8",
);
const requirementMindMapCanvasSource = readFileSync(
  new URL("./RequirementMindMapCanvas.vue", import.meta.url),
  "utf8",
);
const customTreeMaintenanceSource = customTreeWorkspaceSource.match(
  /<div\s+v-if="selectedTree && canManage"[\s\S]*?data-custom-tree-maintenance[\s\S]*?<CustomProductFormDialog/,
)?.[0] || "";
const productFilterSelectSource = readFileSync(
  new URL("./ProductFilterSelect.vue", import.meta.url),
  "utf8",
);
const productDirectoryFilterSource = readFileSync(
  new URL("./RequirementProductDirectoryFilter.vue", import.meta.url),
  "utf8",
);
const customTreeDialogSource = readFileSync(
  new URL("./CustomProductTreeDialog.vue", import.meta.url),
  "utf8",
);
const customProductFormDialogSource = readFileSync(
  new URL("./CustomProductFormDialog.vue", import.meta.url),
  "utf8",
);

const tree = {
  id: 7,
  name: "教学产品线",
  productCount: 1,
  nodes: [
    { id: 10, treeId: 7, parentId: null, kind: "domain", name: "教学终端", depth: 0, sortOrder: 0, effectiveActive: true, path: [{ id: 10, name: "教学终端", kind: "domain" }] },
    { id: 11, treeId: 7, parentId: 10, kind: "directory", name: "讲台", levelLabel: "产品系列", depth: 1, sortOrder: 0, effectiveActive: true, path: [{ id: 10, name: "教学终端", kind: "domain" }, { id: 11, name: "讲台", kind: "directory" }] },
    { id: 12, treeId: 7, parentId: 11, kind: "directory", name: "尊贵款", levelLabel: "产品分组", depth: 2, sortOrder: 0, effectiveActive: true, path: [{ id: 10, name: "教学终端", kind: "domain" }, { id: 11, name: "讲台", kind: "directory" }, { id: 12, name: "尊贵款", kind: "directory" }] },
    { id: 13, treeId: 7, parentId: 12, kind: "product", name: "尊贵款讲台-001", abbreviation: "讲台-001", model: "T001", internalCode: "CUSTOM-001", depth: 3, sortOrder: 0, effectiveActive: true, path: [{ id: 10, name: "教学终端", kind: "domain" }, { id: 11, name: "讲台", kind: "directory" }, { id: 12, name: "尊贵款", kind: "directory" }, { id: 13, name: "尊贵款讲台-001", kind: "product" }] },
  ],
};

const requirements = [
  { id: 101, title: "系列共同需求", requirementNo: "R-101", createdByUserId: "creator-101", createdBy: "创建甲", productSource: "custom", customTreeId: 7, customScopeNodeId: 11 },
  { id: 102, title: "具体产品需求", requirementNo: "R-102", productSource: "custom", customTreeId: 7, customScopeNodeId: 13 },
  { id: 103, title: "其他树需求", requirementNo: "R-103", productSource: "custom", customTreeId: 8, customScopeNodeId: 11 },
];

function findCatalogNode(node, rawNodeId) {
  if (node.rawNodeId === rawNodeId) return node;
  for (const child of node.catalogChildren || []) {
    const match = findCatalogNode(child, rawNodeId);
    if (match) return match;
  }
  return null;
}

test("custom tree preserves arbitrary depth and mixes direct requirements before child nodes", () => {
  const result = buildCustomRequirementSourceTree(tree, requirements);
  const directory = findCatalogNode(result, 11);
  const product = findCatalogNode(result, 13);

  assert.equal(result.kind, "root");
  assert.equal(directory.catalogChildren[0].rawNodeId, 12);
  assert.equal(directory.children[0].kind, "requirement");
  assert.equal(directory.children[0].item.id, 101);
  assert.equal(directory.children[1].rawNodeId, 12);
  assert.equal(product.children[0].item.id, 102);
  assert.equal(result.requirementCount, 2);
  assert.equal(directory.levelLabel, "产品系列 · 一级目录");
  assert.equal(directory.catalogChildren[0].levelLabel, "产品分组 · 二级目录");
  assert.match(requirementsBoardSource, /customProductNodeOptionLabel\(node\)/);
  assert.match(requirementMindMapCanvasSource, /data\.levelLabel \|\| nodeKindLabel\(data\.kind\)/);
});

test("custom tree search keeps the complete matching ancestor path", () => {
  const result = buildCustomRequirementSourceTree(tree, requirements, { searchQuery: "CUSTOM-001" });
  assert.equal(result.catalogChildren[0].rawNodeId, 10);
  assert.equal(result.catalogChildren[0].catalogChildren[0].rawNodeId, 11);
  assert.equal(findCatalogNode(result, 13).product.kingdeeCode, "CUSTOM-001");
  assert.deepEqual([result.requirementCount, result.productCount], [0, 1]);
  assert.deepEqual([...collectCustomExpandedIds(result)], ["custom:10", "custom:11", "custom:12"]);
});

test("custom tree requirement search includes creator name and user id", () => {
  const byName = buildCustomRequirementSourceTree(tree, requirements, { searchQuery: "创建甲" });
  const byId = buildCustomRequirementSourceTree(tree, requirements, { searchQuery: "creator-101" });

  assert.equal(findCatalogNode(byName, 11).requirementChildren[0].item.id, 101);
  assert.equal(findCatalogNode(byId, 11).requirementChildren[0].item.id, 101);
});

test("custom title count uses the canvas projection for scope, search, and filtered requirements", () => {
  const count = (items, options) => buildCustomRequirementSourceTree(tree, items, options)?.requirementCount ?? null;
  assert.equal(count(requirements, {}), 2);
  assert.equal(count(requirements, { scopeNodeId: 12 }), 1);
  assert.equal(count(requirements, { searchQuery: "具体产品需求" }), 1);
  assert.equal(count(requirements, { searchQuery: "无匹配", pruneEmpty: true }), 0);
  assert.equal(count([requirements[0]], { pruneEmpty: true }), 1);
  assert.equal(count([], { pruneEmpty: true }), 0);
  assert.equal(buildCustomRequirementSourceTree(null, requirements), null);

  assert.match(requirementsBoardSource, /const customMindMapSourceTree = computed\(\(\) => buildCustomRequirementSourceTree\([\s\S]*?selectedCustomDirectoryTree\.value,[\s\S]*?customMindMapRequirements\.value,[\s\S]*?searchQuery: filters\.search,[\s\S]*?pruneEmpty: mindMapDimensionFiltersActive\.value,[\s\S]*?scopeNodeId: customDirectoryNodeId\.value/);
  assert.match(requirementsBoardSource, /customMindMapSourceTree\.value\?\.requirementCount \?\? null/);
  assert.match(requirementsBoardSource, /activeView\.value === "self-made" && !productInitialLoaded\.value\) return null/);
  assert.match(requirementsBoardSource, /function handleCustomTreeUnavailable\(treeId\) \{\s*customTreeDetailCache\.delete\(Number\(treeId\)\)/);
  assert.match(customTreeWorkspaceSource, /const sourceTree = computed\(\(\) => buildCustomRequirementSourceTree\([\s\S]*?props\.searchQuery,[\s\S]*?props\.pruneEmpty,[\s\S]*?props\.scopeNodeId/);
});

test("custom dimension pruning supports arbitrary depth and recomputes every visible count", () => {
  const filtered = buildCustomRequirementSourceTree(tree, [requirements[1]], { pruneEmpty: true });
  const domain = findCatalogNode(filtered, 10);
  const firstDirectory = findCatalogNode(filtered, 11);
  const nestedDirectory = findCatalogNode(filtered, 12);
  const product = findCatalogNode(filtered, 13);

  assert.deepEqual(
    [filtered.requirementCount, filtered.productCount, domain.requirementCount, domain.productCount],
    [1, 1, 1, 1],
  );
  assert.deepEqual(
    [firstDirectory.requirementCount, nestedDirectory.requirementCount, product.requirementCount],
    [1, 1, 1],
  );
  assert.deepEqual([...collectCustomExpandedIds(filtered)], ["custom:10", "custom:11", "custom:12", "custom:13"]);
});

test("custom pruning keeps direct directory requirements and removes unrelated descendants", () => {
  const filtered = buildCustomRequirementSourceTree(tree, [requirements[0]], { pruneEmpty: true });
  const directory = findCatalogNode(filtered, 11);

  assert.equal(filtered.requirementCount, 1);
  assert.equal(filtered.productCount, 0);
  assert.deepEqual(directory.requirementChildren.map((child) => child.item.id), [101]);
  assert.deepEqual(directory.catalogChildren, []);
  assert.equal(findCatalogNode(filtered, 13), null);
});

test("custom search cannot restore a branch removed by dimension pruning", () => {
  const filtered = buildCustomRequirementSourceTree(tree, [requirements[0]], {
    searchQuery: "CUSTOM-001",
    pruneEmpty: true,
  });

  assert.deepEqual(filtered.catalogChildren, []);
  assert.equal(filtered.requirementCount, 0);
  assert.equal(filtered.productCount, 0);
});

test("custom workspace preserves desktop expansion during requirement filters and restores navigation ancestors", () => {
  assert.match(customTreeWorkspaceSource, /filterSignature: \{ type: String, default: "" \}/);
  assert.match(customTreeWorkspaceSource, /pruneEmpty: \{ type: Boolean, default: false \}/);
  assert.match(
    customTreeWorkspaceSource,
    /buildCustomRequirementSourceTree\([\s\S]*searchQuery: props\.searchQuery,[\s\S]*pruneEmpty: props\.pruneEmpty/,
  );
  assert.match(
    customTreeWorkspaceSource,
    /const expandedIds = computed\(\(\) => \[\.\.\.manualExpanded\.value\]\)/,
  );
  assert.match(
    customTreeWorkspaceSource,
    /const customScopeAncestorExpandedIds = computed\(\(\) => \(\s*requirementMindMapCustomScopeAncestorIds\(selectedTree\.value\?\.nodes, props\.scopeNodeId\)\s*\)\)/,
  );
  assert.match(
    customTreeWorkspaceSource,
    /function toggleNode\(nodeId\)[\s\S]*const next = new Set\(manualExpanded\.value\)[\s\S]*if \(next\.has\(nodeId\)\) next\.delete\(nodeId\)[\s\S]*else next\.add\(nodeId\)[\s\S]*setExpanded\(next\)/,
  );
  assert.match(customTreeWorkspaceSource, /function restoreCustomScopeExpansion\(\)[\s\S]*setExpanded\(customScopeAncestorExpandedIds\.value\)/);
  assert.match(customTreeWorkspaceSource, /props\.preserveCatalog \? props\.scopeNodeId : props\.filterSignature,[\s\S]*selectedTreeId\.value[\s\S]*restoreCustomScopeExpansion\(\);[\s\S]*\{ immediate: true \}/);
  assert.match(customTreeWorkspaceSource, /:preserve-catalog="preserveCatalog"[\s\S]*:navigation-signature="String\(scopeNodeId \|\| ''\)"/);
  assert.doesNotMatch(customTreeWorkspaceSource, /automaticExpanded|collapsedAutomaticIds|collectCustomExpandedIds/);
  assert.match(customTreeWorkspaceSource, /function sourceTreeContainsNode\(source, nodeId\)/);
  assert.match(
    customTreeWorkspaceSource,
    /if \(sourceTreeContainsNode\(currentSourceTree, nodeId\)\) return;[\s\S]*props\.uiState\.selected\[selectedTreeId\.value\] = "";[\s\S]*emit\("select-scope", null\)/,
  );
  assert.match(customTreeWorkspaceSource, /:filter-signature="filterSignature"/);
  assert.match(requirementMindMapCanvasSource, /filterSignature: \{ type: String, default: "" \}/);
  assert.match(requirementMindMapCanvasSource, /if \(props\.filterSignature\) return "没有匹配的硬件需求";/);
  assert.match(
    requirementMindMapCanvasSource,
    /watch\(\(\) => props\.filterSignature, \(\) => \{\s*closeNodeContextMenu\(\);\s*if \(props\.preserveCatalog\) pendingAnchor = null;\s*if \(!props\.preserveCatalog\) scheduleFit\(\);/,
  );
  assert.match(requirementMindMapCanvasSource, /watch\(visibleProductNodeIds,[\s\S]*?ids\.includes\(commentPopover\.value\.target\?\.nodeId\)[\s\S]*?closeProductComments\(\{ restoreFocus: false \}\)/);
  assert.match(customTreeWorkspaceSource, /:draft-identity="draftIdentity"/);
});

test("selected custom product produces a locked custom scope", () => {
  const result = buildCustomRequirementSourceTree(tree, requirements);
  const product = findCatalogNode(result, 13);
  assert.deepEqual(customScopeFromNode(product), {
    id: "custom:13",
    kind: "product",
    productSource: "custom",
    customTreeId: 7,
    customScopeNodeId: 13,
    productScopeLevel: "customProduct",
    productArchiveId: null,
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: "尊贵款讲台-001",
    productKingdeeCode: "CUSTOM-001",
    productPath: tree.nodes[3].path,
    path: ["教学终端", "讲台", "尊贵款", "尊贵款讲台-001"],
  });
});

test("every requirement view shares the Product Archive and custom directory cascade", () => {
  assert.match(
    requirementsBoardSource,
    /displayRequirementViews = computed\(\(\) => requirementViews\.filter\(\(view\) => view\.id !== "custom"\)\)/,
  );
  assert.doesNotMatch(
    requirementsBoardSource,
    /\{ id: "custom", label: "自定义产品树" \}/,
  );

  assert.doesNotMatch(requirementsBoardSource, /data-action="toggle-custom-product-tree"/);
  assert.doesNotMatch(requirementsBoardSource, /RequirementMindMapCatalogNav|data-mind-map-catalog-navigation/);
  assert.match(
    requirementsBoardSource,
    /<RequirementProductDirectoryFilter[\s\S]*:items="productDirectoryPickerItems"[\s\S]*:selected-key="productDirectorySelectedKey"[\s\S]*@select="selectProductDirectoryFilter"/,
  );
  assert.doesNotMatch(requirementsBoardSource, /label="产品树"|filters\.productDomain/);
  assert.match(productDirectoryFilterSource, /ownershipMode \? '产品归属' : '产品目录'/);
  assert.doesNotMatch(productDirectoryFilterSource, /v-for="level in levels"|ProductFilterSelect/);
  assert.match(
    requirementsBoardSource,
    /v-if="mindMapProductSource === 'archive'"[\s\S]*<CustomProductTreesWorkspace[\s\S]*v-else-if="customTreeId"/,
  );
});

test("the searchable tree selector carries loading, retry, and inactive tree states", () => {
  assert.match(requirementsBoardSource, /const productDirectoryPickerItems = computed/);
  assert.match(requirementsBoardSource, /buildProductDirectoryPickerItems/);
  assert.match(requirementsBoardSource, /:loading="customTreeNavigationLoading"[\s\S]*:error="customTreeNavigationError"/);
  assert.match(requirementsBoardSource, /@expand-tree="loadCustomTreeDetail"/);
  assert.match(requirementsBoardSource, /@retry-tree="retryProductDirectoryTree"/);
  assert.match(requirementsBoardSource, /@retry-roots="loadCustomTreeNavigation"/);
  assert.match(productDirectoryFilterSource, /aria-haspopup="tree"/);
  assert.match(productDirectoryFilterSource, /role="tree"/);
  assert.match(productDirectoryFilterSource, /role="treeitem"/);
  assert.match(productDirectoryFilterSource, /event\.key === "ArrowDown"/);
  assert.match(productDirectoryFilterSource, /event\.key === "ArrowUp"/);
  assert.match(productDirectoryFilterSource, /event\.key === "ArrowRight"/);
  assert.match(productDirectoryFilterSource, /event\.key === "ArrowLeft"/);
  assert.match(productDirectoryFilterSource, /event\.key === "Escape"/);
  assert.match(productDirectoryFilterSource, /const canClear = computed\(\(\) => Boolean\([\s\S]*exactSelectedNode\.value\.key !== selectedRootNode\.value\.key/);
  assert.match(productDirectoryFilterSource, /function clearSelection\(\)[\s\S]*emit\("select", selectedRootNode\.value\.scope\)[\s\S]*closeMenu\(\{ restoreFocus: true \}\)/);
  assert.match(productDirectoryFilterSource, /<\/button>\s*<button\s+v-if="canClear"[\s\S]*title="清除产品目录筛选"[\s\S]*aria-label="清除产品目录筛选"[\s\S]*@click\.stop="clearSelection"/);
  assert.match(productDirectoryFilterSource, /\.product-directory-clear \{[\s\S]*width: 22px;[\s\S]*height: 22px;/);
  assert.doesNotMatch(requirementsBoardSource, /新建产品目录树|product-custom-tree-create/);
  assert.match(
    requirementsBoardSource,
    /class="product-view-filter-group"[\s\S]*?<RequirementProductDirectoryFilter[\s\S]*?class="product-requirement-type-filter"[\s\S]*?class="product-stage-filter"[\s\S]*?<\/div>\s*<div class="product-search-tools"[^>]*>[\s\S]*?<label class="product-search-field">/,
  );
});

test("custom tree navigation and URL ownership stay in the requirements board", () => {
  assert.match(requirementsBoardSource, /:tree-id="customTreeId"/);
  assert.match(requirementsBoardSource, /@select="selectProductDirectoryFilter"/);
  assert.match(requirementsBoardSource, /function selectProductDirectoryFilter\(scope\)[\s\S]*createProductDirectoryScope\(scope\)[\s\S]*customDirectoryNodeId\.value =/);
  assert.match(requirementsBoardSource, /@tree-updated="handleCustomTreeUpdated"/);
  assert.match(requirementsBoardSource, /@tree-deleted="handleCustomTreeDeleted"/);
  assert.match(requirementsBoardSource, /@tree-unavailable="handleCustomTreeUnavailable"/);
  assert.match(customTreeWorkspaceSource, /treeId: \{ type: \[String, Number\], default: null \}/);
  assert.match(customTreeWorkspaceSource, /"tree-updated"/);
  assert.match(customTreeWorkspaceSource, /"tree-deleted"/);
  assert.match(customTreeWorkspaceSource, /"tree-unavailable"/);
  assert.doesNotMatch(customTreeWorkspaceSource, /addEventListener\("popstate"/);
  assert.doesNotMatch(customTreeWorkspaceSource, /history\.(?:pushState|replaceState)/);
  assert.match(requirementsBoardSource, /devManagementRequirementView: view/);
  assert.match(requirementsBoardSource, /event\?\.state\?\.devManagementRequirementView/);
  assert.match(requirementsBoardSource, /Number\(requestError\?\.status\) === 404/);
  assert.match(requirementsBoardSource, /changeMindMapProductSource\(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, \{ updateHistory: false \}\)/);
});

test("created empty trees appear in the picker without changing the selected tree or URL", () => {
  const roots = buildProductDirectoryPickerItems({
    customTrees: [
      { id: 7, name: "已有目录", sortOrder: 1, active: true },
      { id: 9, name: "新建空目录", sortOrder: 2, active: true, nodes: [] },
      { id: 10, name: "历史目录", sortOrder: 3, active: false },
    ],
  });
  assert.deepEqual(roots.map((item) => item.label), ["产品档案", "已有目录", "新建空目录", "历史目录（已停用）"]);
  assert.equal(roots[2].scope.treeId, 9);
  assert.deepEqual(roots[2].children, []);
  const updated = requirementsBoardSource.match(/function handleCustomTreeUpdated\(tree\) \{([\s\S]*?)\n\}/)?.[1];
  assert.ok(updated);
  assert.match(updated, /upsertCustomTree\(tree\)/);
  assert.match(updated, /loadCustomTreeNavigation\(\{ reconcile: false \}\)/);
  assert.doesNotMatch(updated, /changeMindMapProductSource|updateRequirementViewUrl/);
  assert.match(requirementsBoardSource, /function upsertCustomTree\(tree\) \{[\s\S]*findIndex\(\(item\) => Number\(item\.id\) === Number\(tree\.id\)\)[\s\S]*splice\(index, 1, tree\)[\s\S]*push\(tree\)/);
  assert.match(requirementsBoardSource, /const customTreeNavigationItems = computed\(\(\) => \{[\s\S]*return rows\.sort\(\(left, right\) => \(\s*Number\(left\.sortOrder \|\| 0\) - Number\(right\.sortOrder \|\| 0\)/);
  assert.match(requirementsBoardSource, /const customTreeSelectOptions = computed\(\(\) => customTreeOptions\.value\s*\.filter\(\(tree\) => tree\.active !== false\)/);
});

test("an older navigation response cannot overwrite a new tree and return refresh keeps it on failure", () => {
  const load = requirementsBoardSource.match(/async function loadCustomTreeNavigation\(\{ reconcile = true \} = \{\}\) \{([\s\S]*?)\n\}\n\nasync function loadCustomTreeChoices/)?.[1];
  assert.ok(load);
  assert.match(load, /const requestId = \+\+customTreeNavigationRequestId/);
  assert.match(load, /if \(requestId !== customTreeNavigationRequestId\) return false;\s*customTreeOptions\.value = trees/);
  assert.match(load, /catch \(requestError\) \{\s*if \(requestId !== customTreeNavigationRequestId\) return false;\s*customTreeNavigationError\.value =/);
  assert.doesNotMatch(load.match(/catch \(requestError\) \{([\s\S]*?)\n  \} finally/)?.[1] || "", /customTreeOptions\.value =/);
  assert.match(requirementsBoardSource, /watch\(\(\) => props\.active, \(active\) => \{[\s\S]*if \(active && customTreeNavigationLoaded\.value && !detailOnly\) \{\s*void loadCustomTreeNavigation\(\{ reconcile: false \}\);/);
  assert.match(requirementsBoardSource, /useRequirementPagePolling\([\s\S]*initialRefresh: async \(\) => \{[\s\S]*loadCustomTreeNavigation\(\)/);
});

test("tree maintenance lives on the selected canvas and there is no tree list page", () => {
  assert.doesNotMatch(customTreeWorkspaceSource, /自定义产品树列表/);
  assert.doesNotMatch(customTreeWorkspaceSource, /返回树列表/);
  assert.doesNotMatch(customTreeWorkspaceSource, /custom-tree-card/);
  assert.match(customTreeWorkspaceSource, /data-custom-tree-maintenance/);
  assert.match(customTreeWorkspaceSource, /Pencil/);
  assert.match(customTreeMaintenanceSource, /class="custom-board-tools-toggle"/);
  assert.match(customTreeMaintenanceSource, /:aria-expanded="maintenanceExpanded"/);
  assert.match(customTreeMaintenanceSource, /:aria-controls="maintenanceActionsId"/);
  assert.match(customTreeMaintenanceSource, /v-show="maintenanceExpanded"/);
  assert.match(customTreeMaintenanceSource, /role="group"/);
  assert.match(customTreeMaintenanceSource, /@click="editTreeFromMaintenance"[\s\S]*修改目录树/);
  assert.match(customTreeMaintenanceSource, /CircleSlash2[\s\S]*停用目录树/);
  assert.match(customTreeMaintenanceSource, /RotateCcw[\s\S]*恢复目录树/);
  assert.match(customTreeMaintenanceSource, /Trash2[\s\S]*删除目录树/);
  assert.match(customTreeMaintenanceSource, /role="separator" aria-orientation="vertical"[\s\S]*@click="editNodeFromMaintenance"[\s\S]*修改当前\{\{ customProductKindLabel\(selectedNode\.kind\) \}\}/);
  assert.match(customTreeMaintenanceSource, /CircleSlash2[\s\S]*停用节点/);
  assert.match(customTreeMaintenanceSource, /Trash2[\s\S]*删除节点/);
  assert.match(customTreeMaintenanceSource, /custom-text-button is-danger/);
  assert.doesNotMatch(customTreeMaintenanceSource, /node-create|新增产品域|移动节点/);
  assert.match(customTreeWorkspaceSource, /:can-manage-catalog="canManage && !catalogMutationsBlocked"/);
  assert.match(customTreeWorkspaceSource, /payload\.actionId === "edit-tree"[\s\S]*openTreeForm\(payload\.trigger\)/);
  assert.match(customTreeWorkspaceSource, /payload\.actionId === "edit-node"[\s\S]*openNodeForm\("node-edit"/);
  assert.match(customTreeWorkspaceSource, /@select-node="selectContextNode"/);
  assert.match(customTreeWorkspaceSource, /\.custom-board-tools \{[^}]*top: 12px;[^}]*left: 12px;[^}]*max-width: calc\(100% - 260px\)[^}]*overflow: hidden/);
  assert.match(customTreeWorkspaceSource, /\.custom-board-tools-actions \{[^}]*overflow-x: auto/);

});

test("custom tree maintenance disclosure survives canvas focus changes and restores focus", () => {
  assert.match(customTreeWorkspaceSource, /const maintenanceExpanded = ref\(false\)/);
  assert.match(customTreeWorkspaceSource, /function toggleMaintenanceTools\(\)[\s\S]*maintenanceExpanded\.value = !maintenanceExpanded\.value/);
  assert.match(customTreeWorkspaceSource, /<section ref="workspaceRef" class="custom-tree-workspace"/);
  assert.match(customTreeWorkspaceSource, /function handleMaintenancePointerDown\(event\)[\s\S]*workspaceRef\.value\?\.contains\(event\.target\)[\s\S]*closeMaintenanceTools\(\)/);
  assert.doesNotMatch(customTreeWorkspaceSource, /maintenanceToolsRef/);
  assert.match(customTreeWorkspaceSource, /function handleMaintenanceKeydown\(event\)[\s\S]*event\.key !== "Escape"[\s\S]*closeMaintenanceTools\(\{ restoreFocus: true \}\)/);
  assert.match(customTreeWorkspaceSource, /document\.addEventListener\("pointerdown", handleMaintenancePointerDown, true\)/);
  assert.match(customTreeWorkspaceSource, /window\.addEventListener\("keydown", handleMaintenanceKeydown, true\)/);
  assert.match(customTreeWorkspaceSource, /document\.removeEventListener\("pointerdown", handleMaintenancePointerDown, true\)/);
  assert.match(customTreeWorkspaceSource, /window\.removeEventListener\("keydown", handleMaintenanceKeydown, true\)/);
  assert.match(customTreeWorkspaceSource, /watch\(\s*\(\) => \[props\.active, props\.canManage, loading\.value, error\.value\][\s\S]*closeMaintenanceTools\(\)/);
  assert.match(customTreeWorkspaceSource, /function editTreeFromMaintenance\(\)[\s\S]*closeMaintenanceTools\(\);[\s\S]*openTreeForm\(trigger\)/);
  assert.match(customTreeWorkspaceSource, /function editNodeFromMaintenance\(\)[\s\S]*openNodeForm\("node-edit", node, null, \{ trigger \}\)/);
  assert.match(customTreeWorkspaceSource, /fallback-focus-selector="\.custom-board-tools-toggle:not\(\[disabled\]\), \.product-directory-filter-root input"/);
});

test("custom tree deletions use the shared confirmation dialog", () => {
  assert.doesNotMatch(customTreeWorkspaceSource, /window\.confirm/);
  assert.match(customTreeWorkspaceSource, /const pendingDelete = ref\(null\)/);
  assert.match(customTreeWorkspaceSource, /function requestRemoveTree\(tree\)[\s\S]*kind: "tree"/);
  assert.match(customTreeWorkspaceSource, /function requestRemoveNode\(node\)[\s\S]*kind: "node"/);
  assert.match(customTreeWorkspaceSource, /async function confirmPendingDelete\(\)[\s\S]*await deleteCustomProductTree\(action\.target\.id\)[\s\S]*await deleteCustomProductNode\(action\.target\.id\)/);
  assert.match(customTreeWorkspaceSource, /catch \(requestError\)[\s\S]*action\.kind === "tree" \? "产品树删除失败" : "节点删除失败"[\s\S]*finally \{\s*saving\.value = false;/);
  assert.match(
    customTreeWorkspaceSource,
    /<UnsavedChangesDialog\s+:open="Boolean\(pendingDelete\)"[\s\S]*confirm-text="删除"[\s\S]*confirm-tone="danger"[\s\S]*:busy="saving"[\s\S]*@cancel="cancelPendingDelete"[\s\S]*@confirm="confirmPendingDelete"/,
  );
  assert.match(customTreeWorkspaceSource, /function removeTreeFromMaintenance\(\)[\s\S]*trigger\?\.focus\?\.\(\);[\s\S]*requestRemoveTree\(tree\)/);
  assert.match(customTreeWorkspaceSource, /function removeNodeFromMaintenance\(\)[\s\S]*trigger\?\.focus\?\.\(\);[\s\S]*requestRemoveNode\(node\)/);
  assert.match(customTreeWorkspaceSource, /@click="removeTreeFromMaintenance"/);
  assert.match(customTreeWorkspaceSource, /@click="removeNodeFromMaintenance"/);
});

test("new and edit tree flows share the same protected tree dialog", () => {
  assert.match(generalSettingsSource, /<CustomProductTreeDialog[\s\S]*:open="customTreeCreateOpen"/);
  assert.match(customTreeWorkspaceSource, /<CustomProductTreeDialog[\s\S]*:tree="treeFormCreate \? null : selectedTree"/);
  assert.match(generalSettingsSource, /await createCustomProductTree\(values\)/);
  assert.doesNotMatch(generalSettingsSource, /changeMindMapProductSource|treeId: createdTree\.id/);
  assert.match(customTreeDialogSource, /<UnsavedChangesDialog/);
  assert.match(customTreeDialogSource, /data-custom-product-tree-dialog/);
  assert.match(customTreeDialogSource, /<CustomProductFormDialog/);
  assert.match(customTreeWorkspaceSource, /<CustomProductFormDialog/);
  assert.match(generalSettingsSource, /ref="customTreeCreateDialogRef"/);
  assert.match(generalSettingsSource, /customTreeCreateDialogRef\.value\?\.requestLeave\?\./);
  assert.doesNotMatch(requirementsBoardSource, /CustomProductTreeDialog|createCustomProductTree/);
  assert.match(requirementsBoardSource, /useRequirementPagePolling\([\s\S]*initialRefresh:[\s\S]*Promise\.all\(\[[\s\S]*loadData\([\s\S]*loadCustomTreeNavigation\(\)/);
});

test("custom product maintenance forms use one semantic dialog and contextual node controls", () => {
  assert.match(customProductFormDialogSource, /role="dialog"/);
  assert.match(customProductFormDialogSource, /<form class="custom-product-form"/);
  assert.match(customTreeWorkspaceSource, /<div data-custom-product-form>\s*<section class="custom-product-form-section">/);
  assert.doesNotMatch(customTreeWorkspaceSource, /<div data-custom-product-form>\s*<template>/);
  assert.match(customProductFormDialogSource, /window\.addEventListener\("keydown", handleKeydown\)/);
  assert.match(customProductFormDialogSource, /initialFocusSelector/);
  assert.match(customProductFormDialogSource, /element\.tabIndex >= 0/);
  assert.match(customProductFormDialogSource, /data-ai-action="custom-product-form\.close"/);
  assert.match(customProductFormDialogSource, /--custom-product-form-focus-border: #60a5fa/);
  assert.match(customProductFormDialogSource, /--custom-product-form-focus-ring: 0 0 0 3px rgb\(96 165 250 \/ 13%\)/);
  assert.doesNotMatch(customProductFormDialogSource, /--pd-filter-focus-(?:border|ring|outline):/);
  assert.doesNotMatch(customProductFormDialogSource, /--pd-filter-(?:highlighted|selected)-(?:surface|text):/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-layer \{[\s\S]*background: rgb\(15 23 42 \/ 28%\)/);
  assert.match(customProductFormDialogSource, /class="pd-api-state offline custom-product-form-api-error"/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-body \{[^}]*gap: 17px;[^}]*background: #f4f7fa;[^}]*padding: 22px 20px;/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-body > \[data-custom-product-form\] \{[^}]*gap: 17px;/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-section \{[^}]*border: 1px solid #dbe5ef;[^}]*border-radius: 8px;[^}]*background: #fff;[^}]*padding: 14px;/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-section-head \{[^}]*border-bottom: 1px solid #eef2f7;[^}]*padding-bottom: 9px;/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-grid \{[^}]*gap: 15px 12px;/);
  assert.match(customTreeDialogSource, /<section class="custom-product-form-section" data-custom-product-tree-dialog>[\s\S]*<header class="custom-product-form-section-head"><h3>基本信息<\/h3><\/header>/);
  assert.match(customTreeWorkspaceSource, /<CustomProductNodeMoveDialog/);
  assert.match(customTreeWorkspaceSource, /await moveCustomProductNode\(source\.id/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-foot \{[^}]*gap: 10px;[^}]*background: #fbfdff;/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-field > input:focus/);
  assert.doesNotMatch(customProductFormDialogSource, /\.custom-product-form-dialog input:focus-visible/);
  assert.doesNotMatch(customTreeWorkspaceSource, /button:focus-visible, input:focus-visible/);
  assert.doesNotMatch(customProductFormDialogSource, /\.custom-product-form-dialog button:focus-visible/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-button \{[^}]*border: 1px solid #dbe5ef;[^}]*color: #475569;[^}]*font-weight: 750;/);
  assert.match(customProductFormDialogSource, /class="custom-product-form-button custom-product-form-button--quiet"/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-button--quiet \{ background: #f8fafc; \}/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-button--primary \{[^}]*border-color: #2563eb;[^}]*background: #2563eb;[^}]*rgb\(37 99 235 \/ 18%\)/);
  assert.match(customTreeWorkspaceSource, /formDialogContext/);
  assert.match(customTreeWorkspaceSource, /type="radio" value="directory"/);
  assert.match(customTreeWorkspaceSource, /type="radio" value="product"/);
  assert.doesNotMatch(customTreeWorkspaceSource, /aria-label="选择目标父节点"/);
  assert.match(customTreeWorkspaceSource, /<ProductCatalogCardSummary :product="productPreview" show-status/);
  assert.match(customTreeWorkspaceSource, /label\.is-selected \{[^}]*border-color: var\(--custom-product-form-selected-border\);[^}]*background: var\(--custom-product-form-selected-surface\);[^}]*color: var\(--custom-product-form-selected-text\);[^}]*\}/);
  assert.match(customTreeWorkspaceSource, /box-shadow: inset 3px 0 0 var\(--custom-product-form-focus-border\)/);
  assert.match(customTreeWorkspaceSource, /accent-color: var\(--custom-product-form-focus-border\)/);
  assert.match(customTreeWorkspaceSource, /\.custom-product-cover-button \{[^}]*border: 1px solid #dbe5ef;[^}]*color: #475569;[^}]*font-size: 12px;[^}]*font-weight: 750;/);
  assert.match(customTreeWorkspaceSource, /\.custom-product-cover-button:hover:not\(:disabled\) \{ border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; \}/);
  assert.match(productFilterSelectSource, /var\(--pd-filter-focus-border, #246bfe\)/);
  assert.match(productFilterSelectSource, /var\(--pd-filter-focus-ring, 0 0 0 3px rgb\(36 107 254 \/ 12%\)\)/);
  assert.match(productFilterSelectSource, /const teleportedThemeVariables = \[/);
  assert.match(productFilterSelectSource, /syncTeleportedMenuTheme\(\);\s*open\.value = true/);
  assert.match(productFilterSelectSource, /var\(--pd-filter-selected-surface, #eef4ff\)/);
  assert.match(productFilterSelectSource, /var\(--pd-filter-selected-text, #246bfe\)/);
  assert.match(customTreeWorkspaceSource, /class="custom-product-cover-input"[\s\S]*tabindex="-1"/);
  for (const fieldName of [
    "customProductNodeName",
    "customProductNodeLevelLabel",
    "customProductNodeAbbreviation",
    "customProductNodeSortOrder",
    "customProductNodeModel",
    "customProductNodeInternalCode",
    "customProductNodeBrand",
    "customProductNodeLifecycle",
  ]) {
    assert.match(customTreeWorkspaceSource, new RegExp(`name="${fieldName}"`));
  }
});

test("desktop product forms opt into body scrolling while other dialogs keep their layout", () => {
  const softwareWorkspace = readFileSync(new URL("./SoftwareDefectCustomTreesWorkspace.vue", import.meta.url), "utf8");
  assert.match(customProductFormDialogSource, /bodyScrollOnly: \{ type: Boolean, default: false \}/);
  for (const source of [customTreeWorkspaceSource, softwareWorkspace]) {
    assert.match(source, /:body-scroll-only="form\.kind === 'product'"/);
  }
  assert.doesNotMatch(customTreeDialogSource, /body-scroll-only/);
  assert.match(customProductFormDialogSource, /\.custom-product-form-layer\.is-body-scroll-only \{ overflow: hidden; overscroll-behavior: contain; \}/);
  assert.match(customProductFormDialogSource, /\.is-body-scroll-only \.custom-product-form-dialog \{ min-height: 0; max-height: 100%; \}/);
  assert.match(customProductFormDialogSource, /\.is-body-scroll-only \.custom-product-form-body \{ overscroll-behavior-y: contain; \}/);
});

test("custom product cover drafts validate type and size before upload", () => {
  assert.equal(customProductKindLabel("domain"), "产品域");
  assert.equal(customProductKindLabel("directory"), "目录");
  assert.equal(customProductKindLabel("product"), "产品");
  assert.equal(formatCustomProductFileSize(1536), "2 KB");
  assert.equal(formatCustomProductFileSize(2.5 * 1024 * 1024), "2.5 MB");
  assert.equal(validateCustomProductCover({ name: "cover.webp", type: "image/webp", size: 100 }), "");
  assert.equal(validateCustomProductCover({ name: "cover.png", type: "", size: 100 }), "");
  assert.equal(
    validateCustomProductCover({ name: "cover.svg", type: "image/svg+xml", size: 100 }),
    "产品封面必须是 JPEG、PNG、WEBP 或 GIF 图片",
  );
  assert.equal(
    validateCustomProductCover({ name: "cover.jpg", type: "image/jpeg", size: CUSTOM_PRODUCT_COVER_MAX_BYTES + 1 }),
    "产品封面不能超过30MB",
  );
});

test("custom product form preview follows the product draft and cover state", () => {
  assert.deepEqual(customProductPreview({
    name: " 尊贵款讲台-001 ",
    abbreviation: " 讲台-001 ",
    model: " T001 ",
    internalCode: " CUSTOM-001 ",
    brand: " MJ ",
    lifecycle: " 在售 ",
  }, { id: 13, active: true, effectiveActive: true }, "blob:cover"), {
    productSource: "custom",
    customProductId: 13,
    name: "尊贵款讲台-001",
    abbr: "讲台-001",
    model: "T001",
    kingdeeCode: "CUSTOM-001",
    brand: "MJ",
    lifecycle: "在售",
    isActive: true,
    isHistorical: false,
    hasCoverImage: true,
    coverThumbnailUrl: "blob:cover",
  });
});

test("cover removal is deferred until save and partial cover failures switch create to edit", () => {
  assert.match(customTreeWorkspaceSource, /if \(!file\) \{[\s\S]*event\.target\.value = "";[\s\S]*return;/);
  assert.doesNotMatch(customTreeWorkspaceSource, /if \(validationError\) \{\s*revokeCoverObjectUrl\(\)/);
  assert.match(customTreeWorkspaceSource, /function markCoverForRemoval\(\)[\s\S]*coverIntent\.value = "remove"/);
  assert.doesNotMatch(customTreeWorkspaceSource, /async function removeCover\(/);
  assert.match(customTreeWorkspaceSource, /coverIntent\.value === "remove"[\s\S]*await deleteCustomProductCover\(saved\.id\)/);
  assert.match(customTreeWorkspaceSource, /catch \(coverRequestError\)[\s\S]*formMode\.value = "node-edit"/);
  assert.match(customTreeWorkspaceSource, /formSnapshotValue\(\{ intent: "keep", file: null \}\)/);
  assert.match(customTreeWorkspaceSource, /onBeforeUnmount\(revokeCoverObjectUrl\)/);
});

test("mind map navigation parses legacy URLs and writes the canonical product source format", () => {
  assert.deepEqual(parseRequirementMindMapNavigation("?view=custom&treeId=7"), {
    view: "product",
    source: "custom",
    treeId: 7,
    needsNormalization: true,
  });
  assert.deepEqual(parseRequirementMindMapNavigation("?view=product&source=custom&treeId=7"), {
    view: "product",
    source: "custom",
    treeId: 7,
    needsNormalization: false,
  });
  assert.deepEqual(parseRequirementMindMapNavigation("?view=product&source=unknown&treeId=7"), {
    view: "product",
    source: "archive",
    treeId: null,
    needsNormalization: true,
  });
  assert.equal(
    buildRequirementMindMapSearch("?from=share&view=custom&treeId=2", { source: "custom", treeId: 7 }),
    "from=share&view=product&source=custom&treeId=7",
  );
  assert.equal(
    buildRequirementMindMapSearch("?from=share&source=custom&treeId=7", { source: "archive" }),
    "from=share&view=product",
  );
});
