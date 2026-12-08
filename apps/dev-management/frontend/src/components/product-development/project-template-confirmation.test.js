import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { CORE_TEMPLATE_TYPES, TEMPLATE_LIFECYCLE_PERIODS } from "./project-template-matrix.js";

const component = readFileSync(new URL("./ProjectTemplatesBoard.vue", import.meta.url), "utf8");
const formDialog = readFileSync(new URL("./CustomProductFormDialog.vue", import.meta.url), "utf8");
const confirmationDialog = readFileSync(new URL("../UnsavedChangesDialog.vue", import.meta.url), "utf8");
const api = readFileSync(new URL("../../api/dev-management.js", import.meta.url), "utf8");

test("project templates render a semantic five-period matrix", () => {
  assert.deepEqual(TEMPLATE_LIFECYCLE_PERIODS, [
    { value: "early", label: "前期" },
    { value: "early_middle", label: "前中期" },
    { value: "middle", label: "中期" },
    { value: "middle_late", label: "中后期" },
    { value: "late", label: "末期" },
  ]);
  assert.deepEqual(CORE_TEMPLATE_TYPES.map((item) => item.label), [
    "硬件优化修复",
    "硬件新开发",
    "软件优化修复",
    "软件新开发",
  ]);
  assert.match(component, /<table[\s\S]*?class="pd-template-matrix"/);
  assert.match(component, /<th v-for="period in lifecyclePeriods"[^>]*scope="col">/);
  assert.match(component, /<tr v-for="templateType in templateTypes"/);
  assert.match(component, /<th scope="row" class="pd-template-work-type-cell">/);
  assert.match(component, /按生命周期周期维护各项目模板的节点、任务和成果/);
  assert.match(component, /项目生命周期阶段与项目模板节点矩阵/);
  assert.match(component, /class="pd-template-work-type-heading">项目模板<\/th>/);
  assert.doesNotMatch(component, /工作类型/);
  assert.doesNotMatch(component, /pd-template-source-name/);
  assert.match(component, /aria-label="项目模板五周期矩阵，可横向和纵向滚动"/);
  assert.match(component, /\.pd-template-content \{[^}]*overflow: hidden/);
  assert.match(component, /\.pd-template-matrix-scroll \{[^}]*min-height: 0[^}]*flex: 1 1 auto[^}]*overflow: auto/);
  assert.match(component, /\.pd-template-matrix thead th \{[^}]*position: sticky[^}]*z-index: 4[^}]*top: 0[^}]*vertical-align: middle/);
  assert.match(component, /\.pd-template-matrix thead th:not\(:first-child\) \{[^}]*text-align: center/);
  assert.match(component, /\.pd-template-matrix thead \.pd-template-work-type-heading \{[^}]*z-index: 6/);
  assert.doesNotMatch(component, /\.pd-template-matrix thead th:not\(:first-child\) \{[^}]*border-top/);
  assert.doesNotMatch(component, /\.pd-template-matrix thead \.pd-template-work-type-heading \{[^}]*border-top/);
});

test("project template page uses the shared settings visual tokens", () => {
  const workspaceStyle = component.match(/\.pd-template-workspace \{[\s\S]*?\n\}/)?.[0] || "";
  const contentStyle = component.match(/\.pd-template-content \{[^}]*\}/)?.[0] || "";
  const matrixScrollStyle = component.match(/\.pd-template-matrix-scroll \{[^}]*\}/)?.[0] || "";

  assert.match(workspaceStyle, /--template-accent: #246bdb/);
  assert.match(workspaceStyle, /--template-accent-soft: #eff6ff/);
  assert.match(workspaceStyle, /--template-border: #dbe2ea/);
  assert.match(workspaceStyle, /--template-text: #182230/);
  assert.match(workspaceStyle, /--template-text-muted: #667085/);
  assert.match(workspaceStyle, /background: var\(--template-surface-muted\)/);
  assert.doesNotMatch(component, /Helvetica Neue/);
  assert.match(component, /\.pd-template-page-head \{[\s\S]*?min-height: 78px[\s\S]*?padding: 16px 22px/);
  assert.match(contentStyle, /padding: 20px 22px/);
  assert.match(matrixScrollStyle, /border: 1px solid var\(--template-border\)/);
  assert.match(matrixScrollStyle, /border-radius: 7px/);
  assert.match(matrixScrollStyle, /background: var\(--template-surface\)/);
  assert.match(component, /\.pd-template-workspace \.pd-api-state\.offline \{[\s\S]*?background: #fff1f1/);
  assert.match(component, /\.pd-template-workspace \.pd-text-button:hover:not\(:disabled\) \{[\s\S]*?background: #ffe4e4/);
  assert.match(component, /--template-border-vertical: #98a2b3/);
  assert.match(component, /--template-border-horizontal: #cbd5df/);

});

test("destructive template actions use the shared danger confirmation", () => {
  assert.doesNotMatch(component, /window\.confirm/);
  assert.match(component, /import UnsavedChangesDialog from "@\/components\/UnsavedChangesDialog\.vue"/);
  assert.match(component, /requestRemoveStage\(selectedNode\.templateType, nodeDraft, \$event\.currentTarget\)/);
  assert.match(component, /requestDeleteType\(editingTemplateType, \$event\.currentTarget\)/);
  assert.match(component, /确认删除工作节点/);
  assert.match(component, /该节点下的任务和成果也会一并删除/);
  assert.match(component, /确认删除项目模板/);
  assert.match(component, /确认永久删除项目模板/);
  assert.match(component, /及其全部节点、任务和成果定义/);
  assert.match(component, /删除后无法恢复，已有项目的节点、任务和成果内容不受影响/);
  assert.match(component, /当前未保存的名称和说明修改将被放弃/);
  assert.match(component, /confirm-text="确认删除"/);
  assert.match(component, /notify\("项目模板已删除"\)/);
  assert.match(component, /toErrorMessage\(error, "项目模板删除失败"\)/);
  assert.doesNotMatch(component, /停用项目模板|项目模板已停用|项目模板停用失败/);
  assert.match(component, /confirm-tone="danger"/);
  assert.match(component, /appearance="dev-management"/);
  assert.match(component, /@confirm="confirmPendingAction"/);
  const editAction = component.match(/<template #footer-start>\s*<button\s+v-if="editingType"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(editAction, /data-ai-action="template\.delete"/);
  assert.match(editAction, /<Trash2 :size="14" aria-hidden="true" \/>删除项目模板/);
  assert.match(component, /await deleteTemplate\(template\.id\)/);
  assert.match(api, /export async function deleteTemplate\(id\) \{\s*return apiDelete\(`\$\{API_ROOT\}\/templates\/\$\{id\}`\);\s*\}/);
  const matrixMarkup = component.match(/<table[\s\S]*?<\/table>/)?.[0] || "";
  assert.doesNotMatch(matrixMarkup, /删除项目模板|requestDeleteType/);
  assert.match(component, /:suspended="newTypeExitConfirmOpen \|\| pendingConfirmation\?\.type === 'delete-type'"/);
  assert.match(component, /if \(!canManageTemplates\.value \|\| isRowSaving\(templateType\)\) return/);
  assert.doesNotMatch(component, /isCoreTemplateType/);
});

test("project template creation uses the shared app form dialog and project-template wording", () => {
  assert.equal(component.match(/新增项目模板/g)?.length, 3);
  assert.match(component, /aria-haspopup="dialog"[\s\S]*data-ai-action="template\.type\.create\.open"/);
  assert.match(component, /<CustomProductFormDialog[\s\S]*:title="templateFormTitle"[\s\S]*:submit-label="templateFormSubmitLabel"/);
  assert.match(component, /<span>模板名称 <em>\*<\/em><\/span>/);
  assert.match(component, /<span>模板说明<\/span>/);
  assert.match(component, /项目模板已新增/);
  assert.match(component, /项目模板创建失败/);
  assert.match(component, /该项目模板已经存在/);
  assert.doesNotMatch(component, /class="pd-modal/);
});

test("template metadata editing uses a narrow patch and stable-key focus recovery", () => {
  assert.match(component, /function openEditType\(templateType, event\)/);
  assert.match(component, /editingTemplateKey\.value = template\.key \|\| template\.templateKey/);
  assert.match(component, /await updateTemplateMetadata\(current\.id, \{ projectType: name, description \}\)/);
  assert.match(component, /replaceSharedTemplate\(saved\)/);
  assert.match(component, /focusTemplateEditButton\(templateKey, trigger\)/);
  assert.match(component, /项目模板信息已保存/);
  assert.match(component, /项目模板修改失败/);
  const metadataUpdate = api.match(/export async function updateTemplateMetadata[\s\S]*?\n}\n/)?.[0] || "";
  assert.match(metadataUpdate, /apiPatch/);
  assert.match(metadataUpdate, /projectType:/);
  assert.match(metadataUpdate, /description:/);
  assert.doesNotMatch(metadataUpdate, /stages:/);
});

test("template summaries omit aggregate, revision, and activation metadata", () => {
  const pageHeader = component.match(/<header class="pd-template-page-head">[\s\S]*?<\/header>/)?.[0] || "";
  const workTypeCell = component.match(/<th scope="row" class="pd-template-work-type-cell">[\s\S]*?<\/th>/)?.[0] || "";

  assert.doesNotMatch(component, /const totalNodeCount/);
  assert.doesNotMatch(pageHeader, /类工作|totalNodeCount/);
  assert.match(pageHeader, /v-if="!initialLoading" class="pd-template-page-actions"/);
  assert.match(pageHeader, /<button\s+v-if="canManageTemplates"[\s\S]*?新增项目模板[\s\S]*?<\/button>/);
  assert.doesNotMatch(workTypeCell, /修订|projectTemplates\[templateType\]\?\.isActive/);
  assert.match(workTypeCell, /class="pd-template-work-type-title"[\s\S]*?class="pd-template-work-type-title-meta"[\s\S]*?projectTemplates\[templateType\]\?\.stages\?\.length \|\| 0 \}\} 个节点/);
  assert.match(workTypeCell, /class="pd-template-work-type-title-meta"[\s\S]*?v-if="isRowSaving\(templateType\)" role="status">保存中<\/span>/);
  assert.doesNotMatch(workTypeCell, /projectTemplates\[templateType\]\?\.description/);
  assert.doesNotMatch(component, /pd-template-work-type-meta/);

});

test("whole node cards drag within their work-type row and expose keyboard alternatives", () => {
  assert.match(component, /draggedStage\.value\?\.templateType !== templateType/);
  assert.match(component, /class="pd-template-node-card"[\s\S]*?:draggable="canManageTemplates && !isRowSaving\(templateType\)"/);
  assert.match(component, /class="pd-template-node-card"[\s\S]*?@dragstart\.stop="startStageDrag\(templateType, stage, \$event\)"/);
  assert.match(component, /@dragend="finishStageDrag\(templateType, stage\)"/);
  assert.match(component, /@drop="dropOnCell\(templateType, period\.value, \$event\)"/);
  assert.match(component, /:aria-keyshortcuts="canManageTemplates \? 'ArrowLeft ArrowRight Control\+ArrowLeft Control\+ArrowRight Meta\+ArrowLeft Meta\+ArrowRight' : undefined"/);
  assert.match(component, /@keydown="handleNodeCardKeydown\(templateType, stage, \$event\)"/);
  assert.match(component, /event\.ctrlKey \|\| event\.metaKey/);
  assert.match(component, /requestStageMove\(templateType, stage, direction, \{ restoreFocus: true \}\)/);
  assert.match(component, /if \(moved && restoreFocus\) focusNodeCard\(templateType, stage\.stageKey\)/);
  assert.match(component, /suppressedNodeClickKey === nodeKey/);
  assert.match(component, /event\.clientX < bounds\.left \+ bounds\.width \/ 2/);
  assert.match(component, /await updateTemplate\(current\.id, optimistic\)/);
  assert.match(component, /projectTemplates\[templateType\] = previous/);
  assert.match(component, /role="status" aria-live="polite">\{\{ orderAnnouncement \}\}/);
  assert.doesNotMatch(component, /class="pd-template-node-tools"/);
  assert.doesNotMatch(component, /class="pd-template-drag-handle"/);
});

test("node deletion is available only from the existing editable node dialog", () => {
  assert.match(component, /v-if="canManageTemplates && selectedNode && !selectedNode\.isNew && nodeDraft"[\s\S]*data-ai-action="template\.node\.delete"/);
  assert.equal(component.match(/data-ai-action="template\.node\.delete"/g)?.length, 1);
  const matrixMarkup = component.match(/<table[\s\S]*?<\/table>/)?.[0] || "";
  assert.doesNotMatch(matrixMarkup, /删除节点/);
  assert.doesNotMatch(matrixMarkup, /requestRemoveStage/);
  assert.match(component, /function focusNodeFallback\(templateType\)[\s\S]*?element\.dataset\.templateType === templateType[\s\S]*?target\?\.focus/);
  assert.match(component, /function cancelConfirmation\(\)[\s\S]*?action\?\.type === "remove-stage"[\s\S]*?closeNodeEditor\(\{ restoreFocus: false \}\)[\s\S]*?focusNodeFallback\(action\.templateType\)/);
  assert.match(component, /pendingConfirmation\.value = null;\s*focusNodeFallback\(action\.templateType\);\s*return;/);
});

test("period cells use one horizontal track with strong column and subtle row separators", () => {
  assert.match(component, /templatePeriodColumnWidths\(projectTemplates, templateTypes\.value\)/);
  assert.match(component, /<colgroup>/);
  assert.match(component, /class="pd-template-node-track"/);
  assert.match(component, /"--template-node-card-min-height": `\$\{TEMPLATE_MATRIX_METRICS\.nodeCardMinHeight\}px`/);
  assert.match(component, /"--template-period-cell-padding": `\$\{TEMPLATE_MATRIX_METRICS\.periodCellPadding\}px`/);
  assert.match(component, /\.pd-template-node-track \{[^}]*flex-wrap: nowrap/);
  assert.match(component, /\.pd-template-node-shell \{[^}]*flex: 0 0 var\(--template-node-card-width\)/);
  assert.match(component, /\.pd-template-period-cell \{[^}]*min-height: calc\(var\(--template-node-card-min-height\) \+ var\(--template-period-cell-padding\) \+ var\(--template-period-cell-padding\)\)[^}]*padding: var\(--template-period-cell-padding\)/);
  assert.match(component, /\.pd-template-node-card \{[^}]*min-height: var\(--template-node-card-min-height\)/);
  assert.match(component, /\.pd-template-empty-cell \{[^}]*min-height: var\(--template-node-card-min-height\)/);
  assert.match(component, /\.pd-template-matrix th,\s*\.pd-template-matrix td \{ border-right: 2px solid var\(--template-border-vertical\); border-bottom: 1px solid var\(--template-border-horizontal\); \}/);
  assert.match(component, /\.pd-template-matrix tbody tr:not\(:last-child\) > \* \{ border-bottom: 1px solid var\(--template-border-horizontal\); \}/);
  assert.doesNotMatch(component, /\.pd-template-matrix tbody tr:not\(:last-child\) > \* \{ border-bottom: 2px solid var\(--template-border-strong\); \}/);
  assert.doesNotMatch(component, /\.pd-template-node-track \{[^}]*overflow/);
  assert.doesNotMatch(component, /min-height: (?:176|134)px/);
});

test("each template row exposes paired metadata and node actions", () => {
  const matrixMarkup = component.match(/<table[\s\S]*?<\/table>/)?.[0] || "";
  const workTypeCell = matrixMarkup.match(/<th scope="row" class="pd-template-work-type-cell">[\s\S]*?<\/th>/)?.[0] || "";
  const periodCell = matrixMarkup.match(/<td\s+v-for="period in lifecyclePeriods"[\s\S]*?<\/td>/)?.[0] || "";

  assert.match(workTypeCell, /class="pd-template-row-actions"/);
  assert.match(workTypeCell, /data-template-edit/);
  assert.match(workTypeCell, /data-ai-action="template\.metadata\.edit\.open"/);
  assert.match(workTypeCell, /@click="openEditType\(templateType, \$event\)"/);
  assert.match(workTypeCell, />\s*修改模板\s*<\/button>/);
  assert.match(workTypeCell, /data-template-add-node/);
  assert.match(workTypeCell, /@click="addNode\(templateType, \$event\)"/);
  assert.match(workTypeCell, /:disabled="isRowSaving\(templateType\)"/);
  assert.doesNotMatch(periodCell, /data-template-add-node|新增节点/);
  assert.doesNotMatch(matrixMarkup, /data-lifecycle-period/);
  assert.match(component, /\.pd-template-row-actions \{[^}]*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);
  assert.doesNotMatch(component, /pd-template-row-add-node|pd-template-add-node/);
});

test("node dialog maintains nodes with required task and output names", () => {
  assert.match(component, /<CustomProductFormDialog[\s\S]*?:title="nodeDialogTitle"/);
  assert.match(component, /class="pd-template-node-form"/);
  assert.match(component, /return "新增工作节点"/);
  assert.match(component, /"修改工作节点" : "查看工作节点"/);
  assert.match(component, /context-label="所属模板与周期"/);
  assert.match(component, /width="1080px"/);
  assert.match(component, /<ProductFilterSelect[\s\S]*?v-model="nodeDraft\.lifecyclePeriod"[\s\S]*?:options="lifecyclePeriods"[\s\S]*?:searchable="false"[\s\S]*?:clearable="false"[\s\S]*?aria-label="选择生命周期周期（必填）"[\s\S]*?control-height="38px"[\s\S]*?teleport-menu/);
  assert.doesNotMatch(component, /<select v-model="nodeDraft\.lifecyclePeriod"/);
  assert.match(component, /lifecyclePeriods\.value\.some\(\(period\) => period\.value === nodeDraft\.value\?\.lifecyclePeriod\)/);
  assert.match(component, /function addNode\(templateType, event\)[\s\S]*?stage\.lifecyclePeriod = ""/);
  assert.match(component, /if \(!period\) return "周期待选择"/);
  assert.doesNotMatch(component, /nodeDraft\.tagId|管理标签|ProjectStageTagManager/);
  assert.match(component, /v-model\.number="nodeDraft\.dueDays"/);
  assert.doesNotMatch(component, /启用节点|templateNodeActive|nodeDraft\?\.isActive|stage\.isActive/);
  assert.match(component, /delete normalized\.isActive/);
  assert.match(component, /v-model="task\.name"/);
  assert.match(component, /v-model="output\.name"/);
  assert.doesNotMatch(component, /任务说明|固定任务|必需成果/);
  assert.doesNotMatch(component, /v-model="(?:task\.description|task\.required|output\.required)"/);
  assert.match(component, /delete normalized\.description/);
  assert.match(component, /delete normalized\.required/);
  assert.match(component, /reorderTemplateLine/);
  assert.match(component, /const draggedDetailLine = ref\(null\)/);
  assert.match(component, /GripVertical/);
  assert.match(component, /class="pd-template-line-drag-handle"/);
  assert.match(component, /:draggable="canManageTemplates && !isRowSaving\(selectedNode\.templateType\)"/);
  assert.match(component, /aria-keyshortcuts="ArrowUp ArrowDown"/);
  assert.match(component, /@dragstart\.stop="startDraftLineDrag\('tasks', task, \$event\)"/);
  assert.match(component, /@dragover="dragOverDraftLine\('tasks', task, \$event\)"/);
  assert.match(component, /@drop="dropDraftLine\('tasks', task, \$event\)"/);
  assert.match(component, /@keydown="handleDraftLineKeydown\('tasks', task, \$event\)"/);
  assert.match(component, /@dragstart\.stop="startDraftLineDrag\('outputs', output, \$event\)"/);
  assert.match(component, /@keydown="handleDraftLineKeydown\('outputs', output, \$event\)"/);
  assert.match(component, /data-template-line-kind="tasks"/);
  assert.match(component, /data-template-line-kind="outputs"/);
  assert.match(component, /function focusDraftLineHandle\(kind, lineKey\)/);
  assert.match(component, /function handleDraftLineKeydown\(kind, line, event\)/);
  assert.match(component, /const moved = moveDraftLine\(kind, index, event\.key === "ArrowUp" \? -1 : 1\)/);
  assert.match(component, /return true;/);
  assert.doesNotMatch(component, /ChevronUp|ChevronDown/);
  const taskRowOpening = component.match(/<li\s+v-for="\(task, index\) in nodeDraft\.tasks"[\s\S]*?>/)?.[0] || "";
  const outputRowOpening = component.match(/<li\s+v-for="\(output, index\) in nodeDraft\.outputs"[\s\S]*?>/)?.[0] || "";
  assert.doesNotMatch(taskRowOpening, /:draggable=/);
  assert.doesNotMatch(outputRowOpening, /:draggable=/);
  assert.match(component, /\.pd-template-detail-list > li\.is-drop-before::before/);

  assert.match(component, /当前节点未配置成果/);
  assert.doesNotMatch(component, /成果附件/);
  assert.doesNotMatch(component, /class="pd-template-node-editor"/);
});

test("node dialog controls share the app form surfaces and focus treatment", () => {
  const nodeFormStyles = component.match(/\.pd-template-node-form \{[\s\S]*?\n\}/)?.[0] || "";
  const periodSelectMarkup = component.match(/<ProductFilterSelect\s+v-model="nodeDraft\.lifecyclePeriod"[\s\S]*?\/>/)?.[0] || "";

  assert.match(nodeFormStyles, /--template-border-strong: #cbd5df/);
  assert.match(nodeFormStyles, /--template-text: #182230/);
  assert.match(nodeFormStyles, /--template-text-muted: #667085/);
  assert.match(nodeFormStyles, /--template-form-focus-border: var\(--custom-product-form-focus-border, #60a5fa\)/);
  assert.match(nodeFormStyles, /--template-form-focus-ring: var\(--custom-product-form-focus-ring, 0 0 0 3px rgb\(96 165 250 \/ 13%\)\)/);
  assert.match(nodeFormStyles, /--pd-filter-highlighted-surface: var\(--custom-product-form-hover-surface, #f8fbff\)/);
  assert.match(nodeFormStyles, /--pd-filter-selected-surface: var\(--custom-product-form-selected-surface, #eff6ff\)/);
  assert.match(nodeFormStyles, /--pd-filter-selected-text: var\(--custom-product-form-selected-text, #2563eb\)/);
  assert.match(periodSelectMarkup, /control-height="38px"/);
  assert.match(periodSelectMarkup, /teleport-menu/);
  assert.match(periodSelectMarkup, /生命周期周期（必填）/);
  assert.match(component, /\.pd-template-node-form :deep\(\.pd-searchable-filter-control\) \{[^}]*border-color: var\(--template-border-strong\);[^}]*border-radius: 5px/);
  assert.match(component, /\.pd-template-node-fields input:focus,[\s\S]*?box-shadow: var\(--template-form-focus-ring\)/);
  assert.match(component, /\.pd-template-list-head > button:focus-visible \{[^}]*border-color: var\(--template-form-focus-border\);[^}]*box-shadow: var\(--template-form-focus-ring\)/);
  assert.match(component, /custom-product-form-dialog:has\(\.pd-template-node-form\)[\s\S]*?custom-product-form-button:focus-visible/);
  assert.match(component, /\.pd-template-detail-list > li \{[^}]*align-items: end;[^}]*border-top: 1px solid #eef2f7/);
});

test("template payload persists lifecycle period and ordered child records", () => {
  const templatePayload = api.match(/export function templatePayload[\s\S]*?\n}\n\nexport /)?.[0] || "";

  assert.match(templatePayload, /sequenceNo: index \+ 1/);
  assert.match(templatePayload, /lifecyclePeriod: stage\.lifecyclePeriod \|\| "early"/);
  assert.match(templatePayload, /isActive: true/);
  assert.doesNotMatch(templatePayload, /isActive: stage\.isActive/);
  assert.match(templatePayload, /tasks: \(stage\.tasks \|\| \[\]\)\.map\(\(task, taskIndex\) =>/);
  assert.match(templatePayload, /description: ""/);
  assert.match(templatePayload, /isFixed: true/);
  assert.match(templatePayload, /sortOrder: taskIndex/);
  assert.match(templatePayload, /outputs: \(stage\.outputs \|\| \[\]\)\.map\(\(output, outputIndex\) =>/);
  assert.match(templatePayload, /isRequired: true/);
  assert.match(templatePayload, /sortOrder: outputIndex/);
  assert.doesNotMatch(templatePayload, /_uiKey/);
});

test("read-only users can inspect matrix details without maintenance controls", () => {
  assert.match(component, /v-if="!initialLoading" class="pd-template-page-actions"/);
  assert.doesNotMatch(component, /data-ai-action="template\.tags\.manage\.open"/);
  assert.match(component, /<button\s+v-if="canManageTemplates"[\s\S]*?data-ai-action="template\.type\.create\.open"/);
  assert.match(component, /<fieldset class="custom-product-form-section pd-template-node-fields" :disabled="!canManageTemplates/);
  assert.match(component, /:cancel-label="canManageTemplates \? '取消' : '关闭'"/);
  assert.match(component, /:show-submit="canManageTemplates"/);
  assert.match(component, /v-if="canManageTemplates"[\s\S]*>新增任务<\/button>/);
  assert.match(component, /v-if="canManageTemplates"[\s\S]*>新增成果<\/button>/);
  assert.match(component, /当前账号仅可查看项目模板/);
  assert.match(component, /hasAppCapability\(props\.session, APP_CAPABILITIES\.TEMPLATE_MANAGE\)/);
});

test("unsaved node edits guard navigation and related matrix actions", () => {
  assert.match(component, /const nodeDirty = computed/);
  assert.match(component, /function requestLeave\(action\)/);
  assert.match(component, /nodeExitConfirmOpen\.value = true/);
  assert.match(component, /title="保存节点修改？"/);
  assert.match(component, /@discard="discardNodeChanges"/);
  assert.match(component, /@confirm="saveNodeBeforeLeaving"/);
  assert.match(component, /const nodeDialogSuspended = computed/);
  assert.match(component, /:suspended="nodeDialogSuspended"/);
  assert.match(component, /hasPendingChanges: \(\) => \([\s\S]*?nodeDirty\.value[\s\S]*?newTypeDirty\.value/);
});

test("shared form and confirmation dialogs expose scoped app-style variants", () => {
  assert.match(formDialog, /cancelLabel: \{ type: String, default: "取消" \}/);
  assert.match(formDialog, /showSubmit: \{ type: Boolean, default: true \}/);
  assert.match(formDialog, /<slot name="footer-start" \/>/);
  assert.match(formDialog, /v-if="showSubmit"/);
  assert.match(formDialog, /target\?\.matches\?\.\(":disabled"\)/);
  assert.match(confirmationDialog, /appearance: \{ type: String, default: "default" \}/);
  assert.match(confirmationDialog, /unsaved-changes-dialog--dev-management/);
  assert.match(confirmationDialog, /background: #fbfdff/);
});
