import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  normalizeRetentionConfig,
  retentionRiskMessage,
  validateRetentionConfig,
} from "./general-settings.js";
import { reorderCustomProductTrees } from "./tree-order.js";
import {
  applyCanvasAppearance,
  grayHex,
  normalizeCanvasAppearance,
} from "../data/canvas-appearance.js";

const directory = path.dirname(fileURLToPath(import.meta.url));
const componentSource = fs.readFileSync(path.join(directory, "GeneralSettingsBoard.vue"), "utf8");
const appSource = fs.readFileSync(path.join(directory, "..", "App.vue"), "utf8");
const apiSource = fs.readFileSync(path.join(directory, "..", "api", "dev-management.js"), "utf8");
const workspaceStackSource = fs.readFileSync(path.join(directory, "product-development", "WorkspacePageStack.vue"), "utf8");
const requirementsBoardSource = fs.readFileSync(path.join(directory, "product-development", "RequirementsBoard.vue"), "utf8");

test("normalizes the version attachment retention contract", () => {
  assert.deepEqual(normalizeRetentionConfig({}), {
    enabled: false,
    retainedVersionCount: 50,
  });
  assert.deepEqual(normalizeRetentionConfig({
    versionAttachmentRetention: {
      enabled: true,
      retainedVersionCount: 80,
      // An old server/client field must not leak into current form state.
      softDeleteDays: 60,
    },
  }), {
    enabled: true,
    retainedVersionCount: 80,
  });
});

test("validates configured bounds", () => {
  assert.equal(validateRetentionConfig({ retainedVersionCount: 1 }), "");
  assert.match(validateRetentionConfig({ retainedVersionCount: 0 }), /1 到 10000/);
  assert.match(validateRetentionConfig({ retainedVersionCount: 10001 }), /1 到 10000/);
  assert.match(validateRetentionConfig({ retainedVersionCount: 1.5 }), /整数/);
});

test("enable warning describes immediate updates and delayed permanent cleanup", () => {
  assert.match(retentionRiskMessage(), /启用后修改会立即生效/);
  assert.match(retentionRiskMessage(), /固定 60 天后永久删除/);
  assert.doesNotMatch(retentionRiskMessage(), /回收站/);
});

test("normalizes and applies per-user grayscale canvas appearance", () => {
  assert.deepEqual(normalizeCanvasAppearance({}), { backgroundGray: 241, showGrid: true });
  assert.deepEqual(normalizeCanvasAppearance({
    canvasAppearance: { backgroundGray: 0, showGrid: false },
  }), { backgroundGray: 0, showGrid: false });
  assert.deepEqual(normalizeCanvasAppearance({ backgroundGray: 999, showGrid: true }), {
    backgroundGray: 255,
    showGrid: true,
  });
  assert.equal(grayHex(0), "#000000");
  assert.equal(grayHex(255), "#FFFFFF");

  const values = new Map();
  const root = {
    dataset: {},
    style: { setProperty: (name, value) => values.set(name, value) },
  };
  applyCanvasAppearance({ backgroundGray: 32, showGrid: false }, root);
  assert.equal(values.get("--pd-canvas-surface-color"), "#202020");
  assert.equal(values.get("--pd-canvas-grid-color"), "#606060");
  assert.equal(root.dataset.pdCanvasGrid, "hidden");
  applyCanvasAppearance({ backgroundGray: 240, showGrid: true }, root);
  assert.equal(values.get("--pd-canvas-surface-color"), "#F0F0F0");
  assert.equal(root.dataset.pdCanvasGrid, undefined);
});

test("general settings uses module cards and saves retention and canvas appearance independently", () => {
  assert.match(componentSource, /<h1>通用<\/h1>/);
  assert.match(componentSource, /\.general-settings \{[^}]*min-height: 0; flex: 1 1 auto; overflow: auto;/);
  assert.match(appSource, /label: "通用"/);
  assert.match(componentSource, /class="general-card"/);
  assert.match(componentSource, /\.general-settings__content \{[^}]*grid-template-columns: minmax\(0, 1fr\)/);
  assert.doesNotMatch(componentSource, /grid-template-columns: repeat\(auto-fit/);
  assert.match(componentSource, /画板外观/);
  assert.match(componentSource, /type="range"/);
  assert.match(componentSource, /min="0"/);
  assert.match(componentSource, /max="255"/);
  assert.match(componentSource, /画板颜色深浅/);
  assert.match(componentSource, /网格点/);
  assert.match(componentSource, /draftAppearance\.showGrid/);
  assert.match(componentSource, /getCanvasPreference/);
  assert.match(componentSource, /updateCanvasPreference/);
  assert.match(apiSource, /settings\/canvas-preference/);
  assert.match(appSource, /:can-manage-configuration="canManageConfiguration"/);
  assert.match(appSource, /:can-manage-custom-product-trees="canManageCustomProductTrees"/);
  assert.match(appSource, /@appearance-change="handleCanvasAppearanceChange"/);
  assert.match(appSource, /saveLoginSession\(nextSession, \{ broadcast: false \}\)/);
  assert.match(appSource, /canAccessBusiness\.value \? GENERAL_SETTINGS_PATH/);
  assert.doesNotMatch(componentSource, /管理全系统版本附件|按发布日期、创建时间|只统计实际存在|到期后由每小时|关闭策略会恢复|已删除版本的附件可查看/);
  assert.match(componentSource, /滑动保留附件数/);
  assert.doesNotMatch(componentSource, /延迟清理天数|softDeleteDays/);
  assert.match(componentSource, /type="checkbox"/);
  assert.match(componentSource, /type="number"/);
  assert.doesNotMatch(componentSource, /回收站|role="search"|永久删除附件|ProductAttachmentPreview/);
  assert.doesNotMatch(apiSource, /settings\/general\/version-attachments|listVersionAttachmentRecycleBin|restoreVersionAttachment|purgeVersionAttachment/);
  assert.match(componentSource, /UnsavedChangesDialog/);
  assert.match(componentSource, /修改后自动保存/);
  assert.match(componentSource, /正在更新/);
  assert.match(componentSource, /@change="persistEnabledChange"/);
  assert.match(componentSource, /@input="scheduleRetentionChange"/);
  assert.match(componentSource, /@blur="commitRetentionChange"/);
  assert.match(componentSource, /@keydown\.enter\.prevent="commitRetentionChange"/);
  assert.match(componentSource, /window\.setTimeout\([\s\S]*400\)/);
  assert.match(componentSource, /draftRetention\.value = previous/);
  assert.match(componentSource, /draftAppearance\.value = previous/);
  assert.match(componentSource, /REVISION_CONFLICT/);
  assert.match(componentSource, /当前页面已恢复为服务器最新配置/);
  assert.match(componentSource, /draftRetention\.value\.enabled && !savedRetention\.value\.enabled/);
  assert.match(componentSource, /function cancelRiskWarning\(\)[\s\S]*draftRetention\.value\.enabled = savedRetention\.value\.enabled/);
  assert.match(componentSource, /function confirmRiskWarning\(\)[\s\S]*void persistRetentionConfiguration\(\)/);
  assert.match(componentSource, /title="附件保留风险提示"/);
  assert.match(componentSource, /cancel-text="取消"/);
  assert.match(componentSource, /confirm-text="确认启用"/);
  assert.match(componentSource, /onDeactivated\(\(\) => \{\s*clearCustomTreeDrag\(\);\s*cancelRiskWarning\(\)/);
  assert.doesNotMatch(componentSource, /onActivated\(\(\) => \{\s*(?:showRiskWarning|riskWarningOpen\.value = true)/);
  assert.doesNotMatch(componentSource, /\bSave\b|requestSave|dirty-change|discardChanges|retentionChangeNeedsConfirmation|retentionChangeMessage/);
  assert.match(appSource, /\/dev-management\/settings\/general\//);
  assert.match(appSource, /CONFIGURATION_MANAGE/);
  assert.match(appSource, /@confirm-open-change="handleGeneralConfirmChange"/);
  assert.doesNotMatch(appSource, /generalDirty|handleGeneralDirtyChange|handleGeneralSaved/);
});

test("custom product tree creation is owned by general settings and keeps existing permissions", () => {
  assert.match(componentSource, /canManageCustomProductTrees: \{ type: Boolean, default: false \}/);
  assert.match(componentSource, /v-if="canManageCustomProductTrees" class="general-card"/);
  assert.match(componentSource, /<h2 id="custom-product-tree-heading">产品目录树<\/h2>/);
  assert.match(componentSource, /<button[\s\S]*aria-haspopup="dialog"[\s\S]*@click="openCustomTreeCreate"[\s\S]*新建产品目录树/);
  assert.match(componentSource, /await createCustomProductTree\(values\)/);
  assert.match(componentSource, /customTreeCreateOpen\.value = false;[\s\S]*notify\(tree \? "产品目录树已更新" : "产品目录树已创建"\)/);
  assert.match(componentSource, /customTreeCreateError\.value = toErrorMessage\(requestError, customTreeSelected\.value \? "产品目录树更新失败" : "产品目录树创建失败"\)/);
  assert.match(componentSource, /<CustomProductTreeDialog[\s\S]*ref="customTreeCreateDialogRef"[\s\S]*:open="customTreeCreateOpen"/);
  assert.match(componentSource, /defineExpose\(\{ hasPendingChanges, requestLeave \}\)/);
  assert.match(componentSource, /customTreeCreateDialogRef\.value\?\.requestLeave\?\.\(action\)/);
  assert.match(appSource, /APP_CAPABILITIES\.REQUIREMENT_EDIT/);
  assert.match(appSource, /ref="generalSettingsRef"/);
  assert.match(appSource, /currentPage\.value === "general"[\s\S]*generalSettingsRef\.value/);
  assert.match(appSource, /general: GENERAL_SETTINGS_PATH/);
});

test("a saved tree refreshes matching page caches without selecting it", () => {
  const submit = componentSource.match(/async function submitCustomTreeCreate\(values\) \{([\s\S]*?)\n\}\n\nfunction requestCustomTreeDelete/)?.[1];
  assert.ok(submit);
  assert.match(submit, /const savedTree = tree[\s\S]*updateCustomProductTree\(tree\.id, values\)[\s\S]*createCustomProductTree\(values\)/);
  assert.match(submit, /emit\("custom-tree-created", savedTree\);[\s\S]*await loadCustomTrees\(\)/);
  assert.match(submit, /catch \(requestError\) \{\s*customTreeCreateError\.value = toErrorMessage/);
  assert.doesNotMatch(submit, /changeMindMapProductSource|updateRequirementViewUrl/);
  assert.match(appSource, /const createdCustomTree = ref\(null\)/);
  assert.match(appSource, /function handleCustomTreeCreated\(tree\) \{\s*createdCustomTree\.value = tree/);
  assert.match(appSource, /@custom-tree-created="handleCustomTreeCreated"/);
  assert.match(appSource, /<WorkspacePageStack[\s\S]*:created-custom-tree="createdCustomTree"/);
  assert.match(workspaceStackSource, /createdCustomTree: \{ type: Object, default: null \}/);
  assert.match(workspaceStackSource, /<component :is="pageComponents.requirements"[^>]*:created-custom-tree="createdCustomTree"/);
  assert.match(appSource, /if \(nextIdentityKey !== currentIdentityKey\) createdCustomTree\.value = null/);
  assert.match(requirementsBoardSource, /watch\(\(\) => props\.createdCustomTree, \(tree\) => \{\s*if \(!detailOnly && tree\?\.id\) handleCustomTreeUpdated\(tree\);\s*\}, \{ immediate: true \}\)/);
});

test("general settings lists active and inactive trees and manages their metadata", () => {
  assert.match(componentSource, /listCustomProductTrees\(\{ includeInactive: "true" \}\)/);
  assert.match(componentSource, /customTrees\.value = trees;\s*customTreesLoaded\.value = true;/);
  assert.match(componentSource, /generation !== customTreeLoadGeneration/);
  assert.match(componentSource, /customTreesError\.value = toErrorMessage\(requestError, "产品目录树加载失败"\)/);
  assert.match(componentSource, /customTreesLoading && !customTreesLoaded[\s\S]*正在加载产品目录树/);
  assert.match(componentSource, /customTreesLoaded && !customTrees\.length[\s\S]*暂无自建产品目录树/);
  assert.match(componentSource, /v-if="customTreesError"[\s\S]*@click="loadCustomTrees"/);
  for (const label of ["名称", "说明", "类型", "排序值", "状态", "节点数", "操作"]) {
    assert.match(componentSource, new RegExp(`<th scope="col"(?: aria-sort="ascending")?>${label}</th>`));
  }
  assert.doesNotMatch(componentSource, /<th scope="col">业务引用<\/th>|data-label="业务引用"/);
  assert.doesNotMatch(componentSource, /<th scope="col">编号<\/th>|data-label="编号"|tree\.treeNo/);
  assert.match(componentSource, /<table class="general-tree-table">[\s\S]*v-for="tree in customTrees" :key="tree.id"/);
  assert.match(componentSource, /tree\.active \? "已启用" : "已停用"/);
  assert.match(componentSource, /openCustomTreeEdit\(tree\)[\s\S]*customTreeSelected\.value = tree/);
  assert.match(componentSource, /await updateCustomProductTree\(tree\.id, values\)/);
  assert.match(componentSource, /:tree="customTreeSelected"/);
  assert.match(componentSource, /customTreeCreateError\.value = toErrorMessage\(requestError,[^\n]*"产品目录树更新失败"/);
  assert.match(componentSource, /await loadCustomTrees\(\);\s*customTreeCreateOpen\.value = false;[\s\S]*notify\(tree \? "产品目录树已更新" : "产品目录树已创建"\)/);
  assert.match(componentSource, /\.general-tree-actions \{ display: flex; flex-wrap: wrap;/);
  assert.doesNotMatch(componentSource, /@media \(max-width: 1080px\)/);
});

test("tree delete explains historical preservation and server references remain authoritative", () => {
  assert.match(componentSource, /@click="requestCustomTreeDelete\(tree\)"/);
  assert.match(componentSource, /title="删除产品目录树？"[\s\S]*confirm-text="删除"[\s\S]*@confirm="confirmCustomTreeDelete"/);
  assert.match(componentSource, /未删除的需求、项目或版本线仍有引用时不能删除；仅有历史引用时保留历史归属/);
  assert.match(componentSource, /await deleteCustomProductTree\(tree\.id\)/);
  assert.match(componentSource, /customTrees\.value = customTrees\.value\.filter\(\(item\) => item\.id !== tree\.id\)/);
  assert.match(componentSource, /CUSTOM_PRODUCT_TREE_REFERENCED[\s\S]*请通过“管理节点”停用目录树/);
  assert.match(componentSource, /v-if="customTreeActionError"[^>]*role="alert"/);
  assert.match(componentSource, /:inert="Boolean\(pendingDeleteTree \|\| pendingActiveTree\) \|\| undefined"/);
  assert.match(componentSource, /watch\(\[riskWarningOpen, pendingDeleteTree, pendingActiveTree\],[\s\S]*emit\("confirm-open-change", riskOpen \|\| Boolean\(tree\) \|\| Boolean\(activeTree\)\)/);
  assert.match(componentSource, /onDeactivated\(\(\) => \{\s*clearCustomTreeDrag\(\);\s*cancelRiskWarning\(\);\s*cancelCustomTreeDelete\(\);\s*cancelCustomTreeDeactivate\(\)/);
  assert.match(componentSource, /fallback-focus-selector="\.general-card-action:not\(\[disabled\]\)"/);
  assert.doesNotMatch(componentSource, /requirementCount\s*===?\s*0[\s\S]*deleteCustomProductTree/);
  assert.match(apiSource, /function deleteCustomProductTree\(id\)[\s\S]*apiDelete/);
});

test("manage nodes navigates to the selected tree without bypassing leave protection or cached view state", () => {
  assert.match(componentSource, /@click="openCustomTreeNodes\(tree\)"/);
  assert.match(componentSource, /emit\("open-custom-tree", tree\)/);
  assert.match(appSource, /@open-custom-tree="openCustomProductTree"/);
  assert.match(appSource, /function openCustomProductTree\(tree\)[\s\S]*const targetPath = softwareTree \? SOFTWARE_DEFECTS_PATH : REQUIREMENTS_PATH[\s\S]*openSoftwareCustomProductTree/);
  assert.match(workspaceStackSource, /openCustomProductTree: \(treeId\) => callPageEditor\("requirements", "openCustomProductTree", treeId\)/);
  assert.match(requirementsBoardSource, /function openCustomProductTree\(treeId\)[\s\S]*changeRequirementView\("product", \{ updateHistory: false \}\);[\s\S]*changeMindMapProductSource\(REQUIREMENT_MIND_MAP_CUSTOM_SOURCE, \{ updateHistory: false, treeId: id \}\);[\s\S]*updateRequirementViewUrl\("product", \{ replace: true \}\);[\s\S]*loadCustomTreeNavigation\(\)/);
  assert.match(requirementsBoardSource, /function handleRequirementViewPopState\(event\)[\s\S]*parseRequirementDirectoryNavigation\(window\.location\.search\)/);
  assert.match(componentSource, /customTreeCreateSaving\.value \|\| customTreeDeleteSaving\.value \|\| customTreeActiveSaving\.value[\s\S]*pendingActiveTree\.value \|\| pendingDeleteTree\.value[\s\S]*customTreeCreateDialogRef\.value\?\.hasPendingChanges\?\.\(\)/);
});

test("tree order is stable, normalized by the server, and restricted to the desktop handle", () => {
  const trees = [{ id: 1 }, { id: 2 }, { id: 3 }];
  assert.deepEqual(reorderCustomProductTrees(trees, 1, 3, "after").map((item) => item.id), [2, 3, 1]);
  assert.deepEqual(reorderCustomProductTrees(trees, 3, 1).map((item) => item.id), [3, 1, 2]);
  assert.deepEqual(reorderCustomProductTrees(trees, 1, 2).map((item) => item.id), [1, 2, 3]);
  assert.deepEqual(reorderCustomProductTrees(trees, 1, 10).map((item) => item.id), [1, 2, 3]);
  assert.deepEqual(trees.map((item) => item.id), [1, 2, 3]);
  assert.match(componentSource, /<button[\s\S]*class="general-tree-drag-handle" :draggable="canReorderCustomTrees\(\)"[\s\S]*aria-keyshortcuts="ArrowUp ArrowDown"[\s\S]*@dragstart\.stop="startCustomTreeDrag\(tree, \$event\)"/);
  assert.match(componentSource, /@dragover="dragCustomTreeOver\(tree, \$event\)"[\s\S]*@drop="dropCustomTree\(tree, \$event\)"/);
  assert.doesNotMatch(componentSource, /min-width: 1081px/);
  assert.doesNotMatch(componentSource, /\.general-tree-drag-handle, \.general-tree-drag-placeholder \{ display: none; \}/);
  assert.match(componentSource, /expectedIds = previousTrees\.map/);
  assert.match(componentSource, /customTrees\.value = previousTrees/);
  assert.match(apiSource, /function reorderCustomProductTreeList\(treeIds, expectedTreeIds\)[\s\S]*custom-product-trees\/reorder/);
});

test("product archive catalog stays as a fixed non-editable row while custom trees remain editable", () => {
  const archiveRow = componentSource.match(/<tr class="general-tree-table__archive">([\s\S]*?)<\/tr>/)?.[1];
  assert.ok(archiveRow);
  assert.match(archiveRow, /data-label="名称"[\s\S]*general-tree-drag-placeholder" aria-hidden="true"[\s\S]*<span>产品档案<\/span>/);
  assert.match(archiveRow, /data-label="说明"[^>]*>来自产品档案<\/td>/);
  assert.match(archiveRow, /data-label="类型"[\s\S]*>硬件<\/span>/);
  assert.match(archiveRow, /data-label="排序值">固定/);
  assert.match(archiveRow, /data-label="状态"[\s\S]*class="general-tree-status">已启用<\/span>/);
  assert.doesNotMatch(componentSource, /general-tree-status--readonly|>只读<\/span>/);
  assert.match(archiveRow, /@click="openProductCatalog"[\s\S]*查看目录/);
  assert.doesNotMatch(archiveRow, /draggable|startCustomTreeDrag|openCustomTreeEdit|requestCustomTreeDelete/);
  assert.match(componentSource, /<tr class="general-tree-table__archive">[\s\S]*v-for="tree in customTrees"/);
  assert.match(componentSource, /class="general-tree-table__name-content"[\s\S]*class="general-tree-drag-handle"[\s\S]*<span>\{\{ tree\.name \}\}<\/span>/);
  assert.match(componentSource, /listCustomProductTrees\(\{ includeInactive: "true" \}\)/);
  assert.match(componentSource, /emit\("open-product-catalog"\)/);
  assert.match(appSource, /@open-product-catalog="openProductCatalog"/);
  assert.match(appSource, /function openProductCatalog\(\)[\s\S]*requestPermissionAction\(\(\) => \{\s*performNavigation\(\{ path: REQUIREMENTS_PATH[\s\S]*workspacePageStackRef\.value\?\.openProductCatalog\?\.\(\)/);
  assert.match(workspaceStackSource, /openProductCatalog: \(\) => callPageEditor\("requirements", "openProductCatalog"\)/);
  assert.match(requirementsBoardSource, /function openProductCatalog\(\)[\s\S]*changeRequirementView\("product", \{ updateHistory: false \}\);[\s\S]*changeMindMapProductSource\(REQUIREMENT_MIND_MAP_ARCHIVE_SOURCE, \{ updateHistory: false \}\);[\s\S]*updateRequirementViewUrl\("product", \{ replace: true \}\)/);
});

test("desktop tree columns align names and reserve space for four actions", () => {
  assert.match(componentSource, /\.general-tree-table \{[^}]*width: 100%; min-width: 1120px;[^}]*table-layout: fixed;/);
  const desktopColumns = componentSource;
  assert.ok(desktopColumns);
  assert.match(desktopColumns, /th:nth-child\(1\) \{ width: 18%; padding-left: 36px; \}/);
  assert.match(desktopColumns, /th:nth-child\(2\) \{ width: 18%; \}/);
  assert.match(desktopColumns, /th:nth-child\(3\) \{ width: 9%; \}/);
  assert.match(desktopColumns, /th:nth-child\(4\), \.general-tree-table th:nth-child\(5\), \.general-tree-table th:nth-child\(6\) \{ width: 8%; \}/);
  assert.match(desktopColumns, /th:nth-child\(7\) \{ width: 31%; \}/);
  assert.match(componentSource, /\.general-tree-drag-placeholder \{[^}]*width: 24px; height: 28px; flex: 0 0 24px;/);
  assert.match(componentSource, /\.general-tree-table td \{[^}]*overflow-wrap: anywhere;/);
  assert.doesNotMatch(componentSource, /@media \(max-width: 1080px\)/);
  assert.doesNotMatch(componentSource, /\.general-tree-table td::before/);
  assert.doesNotMatch(componentSource, /\.general-tree-drag-handle, \.general-tree-drag-placeholder \{ display: none; \}/);
});

test("tree active state uses a protected confirmation and existing API", () => {
  assert.match(componentSource, /tree\.active \? requestCustomTreeDeactivate\(tree\) : changeCustomTreeActive\(tree, true\)/);
  assert.match(componentSource, /tree\.active \? "停用" : "恢复"/);
  assert.match(componentSource, /title="停用产品目录树？"[\s\S]*confirm-text="确认停用"[\s\S]*@cancel="cancelCustomTreeDeactivate"[\s\S]*@confirm="changeCustomTreeActive\(pendingActiveTree, false\)"/);
  assert.match(componentSource, /不会删除目录树或历史引用/);
  assert.match(componentSource, /await setCustomProductTreeActive\(tree\.id, active\)/);
  assert.match(componentSource, /customTrees\.value = customTrees\.value\.map\(\(item\) => item\.id === tree\.id \? updated : item\)/);
  assert.match(componentSource, /customTreeActionError\.value = toErrorMessage\(requestError, active \? "产品目录树恢复失败" : "产品目录树停用失败"\)/);
  assert.match(apiSource, /function setCustomProductTreeActive\(id, active\)[\s\S]*reactivate" : "deactivate"/);
  assert.match(componentSource, /:disabled="customTreeOperationsLocked"/);
  assert.match(componentSource, /pendingActiveTree\.value \|\| pendingDeleteTree\.value\) return false/);
  assert.match(componentSource, /:restore-focus="false"[\s\S]*@cancel="cancelCustomTreeDeactivate"/);
  assert.match(componentSource, /restoreCustomTreeActiveFocus\(tree\.id\)/);
});

test("general settings no longer owns project stage tag management", () => {
  assert.doesNotMatch(componentSource, /项目节点标签|ProjectStageTag|projectStageTags|stageTag/);
  assert.doesNotMatch(componentSource, /canViewProjectStageTags|canManageProjectStageTags/);
  assert.doesNotMatch(appSource, /:can-view-project-stage-tags|:can-manage-project-stage-tags/);
  assert.doesNotMatch(apiSource, /project-stage-tags/);
});
