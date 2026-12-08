import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { resolveInitialProjectType } from "./project-create-defaults.js";
import { projectDetailStageIndex } from "./project-detail-stage.js";
import { projectRequirementLinkable } from "./project-requirement-links.js";
import { projectStageDueError, projectStageDueRange } from "./project-stage-due-range.js";
import { taskDetailPreview } from "./task-detail-preview.js";

const dialog = readFileSync(new URL("./ProjectCreateDialog.vue", import.meta.url), "utf8");
const requirements = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
const projects = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
const schedule = readFileSync(new URL("./ScheduleBoard.vue", import.meta.url), "utf8");
const productPicker = readFileSync(new URL("./ProductCatalogCardPicker.vue", import.meta.url), "utf8");
const datePicker = readFileSync(new URL("./ProductDatePicker.vue", import.meta.url), "utf8");
const sourcePicker = readFileSync(new URL("./ConcreteProductSourcePicker.vue", import.meta.url), "utf8");
const api = readFileSync(new URL("../../api/dev-management.js", import.meta.url), "utf8");
const filterSelect = readFileSync(new URL("./ProductFilterSelect.vue", import.meta.url), "utf8");
const taskStatusTone = readFileSync(new URL("./task-status-tone.js", import.meta.url), "utf8");
const directories = readFileSync(new URL("../../data/useDevManagementDirectories.js", import.meta.url), "utf8");
const appStyles = readFileSync(new URL("../../styles.css", import.meta.url), "utf8");
const projectPayloadSource = api.match(/export function projectPayload[\s\S]*?\n}\n\nexport /)?.[0] || "";

test("project rollback toggle exposes its expanded state and cancel wording", () => {
  const toggle = projects.match(/<button v-if="!projectLifecycleLocked"[^>]*@click="rollbackOpen = !rollbackOpen">[\s\S]*?<\/button>/)?.[0] || "";
  const bar = projects.match(/<div v-if="!projectLifecycleLocked && rollbackOpen"[^>]*class="pd-rollback-bar">/)?.[0] || "";

  assert.match(projects, /const rollbackBarId = `pd-rollback-bar-\$\{useId\(\)\}`/);
  assert.match(toggle, /:disabled="saving \|\| selectedProject\.status === projectWorkflow\.pausedStatus \|\| selectedProject\.stageIndex <= 0"/);
  assert.match(toggle, /:aria-expanded="rollbackOpen" :aria-controls="rollbackBarId"/);
  assert.match(toggle, /<X v-if="rollbackOpen" :size="14"\s*\/><ArrowLeft v-else :size="14"\s*\/>/);
  assert.match(toggle, /\{\{ rollbackOpen \? "取消回退" : "回退节点" \}\}/);
  assert.match(bar, /:id="rollbackBarId"/);
  assert.match(projects, /async function rollbackProject\(\)[\s\S]*?await rollbackProjectApi\([\s\S]*?rollbackOpen\.value = false/);
});

test("project scheduling preserves manual milestones and refreshes the full project after date edits", () => {
  assert.match(api, /export async function autoScheduleProject\(id, \{ overwriteManual = false \} = \{\}\)/);
  assert.match(api, /projects\/\$\{id\}\/auto-schedule.*\{ overwriteManual \}/);
  assert.match(projects, /@change="changeProjectStart"/);
  assert.match(projects, /@change="changeProjectDue"/);
  assert.doesNotMatch(projects, /v-model="selectedProject\.due"/);
  assert.match(projects, /function requestAutoSchedule\(\)[\s\S]*plannedDueManual[\s\S]*autoScheduleConfirmOpen\.value = true/);
  assert.match(projects, /discard-text="保留手工日期"[\s\S]*confirm-text="覆盖手工日期"/);
  assert.match(projects, /:inert="autoScheduleConfirmOpen \|\| deleteConfirmOpen \|\| progressLogOpen \|\| taskCreateOpen \|\| templateSyncOpen[^\"]*"/);
  assert.match(projects, /selectedProject\.scheduleWarnings\?\.length[\s\S]*role="status"/);
  assert.match(projects, /:disabled="saving \|\| !selectedProject\.start \|\| !selectedProject\.due"[\s\S]*自动排期/);
});

test("supplementary task form uses its shared stage deadline rules", () => {
  assert.match(projects, /<ProjectTaskCreateDialog[\s\S]*:context="taskCreateContext"/);
});

test("manual stage due range excludes the start, includes the launch, and allows clearing", () => {
  assert.deepEqual(projectStageDueRange("2026-09-01", "2026-11-30"), {
    min: "2026-09-02", max: "2026-11-30", hint: "",
  });
  assert.equal(projectStageDueRange("2026-12-31", "2027-01-02").min, "2027-01-01");
  assert.equal(projectStageDueRange("2028-02-28", "2028-03-01").min, "2028-02-29");
  assert.equal(projectStageDueError("2026-09-01", "2026-11-30", "2026-09-02"), "");
  assert.equal(projectStageDueError("2026-09-01", "2026-11-30", "2026-11-30"), "");
  for (const value of ["2026-08-31", "2026-09-01", "2026-12-01"]) {
    assert.match(projectStageDueError("2026-09-01", "2026-11-30", value), /请先调整项目开始日期或正式上市日期/);
  }
  assert.match(projectStageDueRange("", "2026-11-30").hint, /先填写项目开始日期和正式上市日期/);
  assert.match(projectStageDueRange("2026-09-01", "").hint, /先填写项目开始日期和正式上市日期/);
  assert.match(projectStageDueRange("2026-09-01", "2026-09-01").hint, /先调整项目日期/);
  assert.equal(projectStageDueError("", "", ""), "");
});

test("project schedule disables new manual dates without boundaries and keeps legacy clear available", () => {
  assert.match(projects, /<span>需要完成时间<\/span><div class="pd-stage-date-input">/);
  assert.match(projects, /:min="stageDueRange\.min" :max="stageDueRange\.max"/);
  assert.match(projects, /:disabled="projectLocked \|\| saving \|\| Boolean\(stageDueRange\.hint\)"/);
  assert.match(projects, /v-if="stageDueRange\.hint && stage\.plannedDueManual && stage\.plannedDue && !projectLocked"/);
  assert.match(projects, /@click="saveStageField\(stage, 'plannedDue', '', '节点排期已清空'\)"/);
  assert.match(projects, /const dueError = field === "plannedDue" \? projectStageDueError\(project\.start, project\.due, value\)/);
  assert.match(projects, /id="pd-stage-due-range-hint"[\s\S]*role="status"/);
  assert.match(datePicker, /:aria-describedby="ariaDescribedby \|\| undefined"/);
});

test("date pickers retain their control size when automatic stage dates become empty", () => {
  const rootStyles = datePicker.match(/\.pd-date-picker \{[^}]*\}/)?.[0] || "";

  assert.match(projects, /:model-value="stage\.plannedDue \|\| ''"/);
  assert.match(datePicker, /\{\{ triggerLabel \|\| displayValue \|\| placeholder \}\}/);
  assert.match(datePicker, /\.pd-date-picker-control \{\s*display: flex;\s*width: 100%;\s*height: var\(--pd-date-control-height\);/);
  assert.match(datePicker, /\.pd-date-picker-control span \{[^}]*overflow: hidden;[^}]*text-overflow: ellipsis;/);
  assert.doesNotMatch(rootStyles, /container-type|contain:/);
});

test("all entry points share the same dual-source project form", () => {
  assert.match(dialog, /import ProjectProductsPicker/);
  assert.match(dialog, /requirementScope/);
  assert.doesNotMatch(dialog, /productRequired/);
  assert.match(dialog, /<ProjectProductsPicker/);
  assert.match(dialog, /props\.requirementScope, projectDraft, \{ requireActive: true, allowUnassigned: true \}/);
  assert.match(dialog, /&& projectProductScopeValid\.value/);
  assert.match(dialog, /<ProjectProductsPicker/);

  assert.match(dialog, /<span>客户<\/span>/);
  assert.match(dialog, /loadEmployees\(\)/);
  assert.match(dialog, /:disabled="saving\.value \|\| !projectDraftValid"/);
  assert.match(dialog, /<UnsavedChangesDialog[\s\S]*discard-text="放弃创建"[\s\S]*:confirm-disabled="!projectDraftValid"/);
  assert.match(requirements, /<ProjectCreateDialog/);
  assert.doesNotMatch(requirements, /:requirement-scope="selectedRequirement"/);
  assert.match(requirements, /handleConvertProjectCreated[\s\S]*?selectedConvertProjectId\.value = String\(project\.id\)/);
  assert.match(requirements, /项目已创建，请确认关联当前硬件需求/);
});

test("requirement and project relations allow different products while software defects stay scoped", () => {
  const requirementMerge = projects.match(/function mergeRequirementPickerItems[\s\S]*?\n}/)?.[0] || "";
  const defectMerge = projects.match(/function mergeSoftwareDefectPickerItems[\s\S]*?\n}/)?.[0] || "";
  const requirementConversionFilter = requirements.match(/const filteredConvertProjectItems = computed[\s\S]*?\n}\);/)?.[0] || "";

  assert.doesNotMatch(requirementMerge, /requirementCoversProduct/);
  assert.match(requirementMerge, /fetchedRequirements[\s\S]*\.filter\(\(item\) => projectRequirementLinkable\(item, requirementWorkflow\)\)/);
  assert.match(defectMerge, /projectMatchesRequirementScope/);
  assert.doesNotMatch(requirementConversionFilter, /requirementCoversProduct/);
  assert.match(projects, /'暂无可关联硬件需求'/);
  assert.doesNotMatch(projects, />当前产品范围内暂无可关联硬件需求</);
});

test("project requirement links exclude review stages and preserve historical links", () => {
  assert.equal(projectRequirementLinkable({ stage: "待审核" }), false);
  assert.equal(projectRequirementLinkable({ stage: "已驳回" }), false);
  for (const stage of ["未排期", "排期中", "开发中", "暂停", "已完成", ""]) {
    assert.equal(projectRequirementLinkable({ stage }), true, stage || "missing stage");
  }
  assert.equal(projectRequirementLinkable(
    { stage: "pending" },
    { pendingReviewStage: "pending", rejectedStage: "rejected" },
  ), false);
  assert.match(projects, /const requirementWorkflow = workflows\.requirement/);
  assert.match(projects, /historical: !candidate/);
  assert.match(projects, /待审核或已驳回硬件需求需先完成审核流程，不能新增关联。/);
  assert.match(projects, /历史关联，可取消；取消后不能重新添加/);
});

test("project payload distinguishes unassigned, archive and custom products", () => {
  assert.match(
    projectPayloadSource,
    /values\.productSource === "custom"[\s\S]*productSource: "custom"[\s\S]*customProductId: Number\(values\.customProductId\) \|\| null/,
  );
  assert.match(projectPayloadSource, /includeEmptyProduct \? \{ productSource: null, productArchiveId: null, customProductId: null \} : \{\}/);
  assert.match(projectPayloadSource, /productSource: "archive", productArchiveId: Number\(values\.productArchiveId\) \|\| null, customProductId: null/);
  assert.match(api, /createProject\(values\)[\s\S]*projectPayload\(values\)/);
  assert.match(api, /updateProject\(id, values\)[\s\S]*projectPayload\(values, \{ includeProducts: false \}\)/);
});

test("project attributes use the shared optional dual-source product cards", () => {
  assert.match(projects, /import ConcreteProductSourcePicker/);
  assert.match(projects, /<ConcreteProductSourcePicker/);
  assert.match(projects, /:disabled="projectManagementLocked \|\| saving"/);
  assert.match(projects, /@change="changeProjectProductSelection"/);
  assert.match(projects, /changes\.productSource === "custom"/);
  assert.match(projects, /项目关联产品已更新/);
  assert.match(projects, /const previous = Object\.fromEntries[\s\S]*Object\.assign\(project, changes\)[\s\S]*catch \(error\) \{\s*Object\.assign\(project, previous\);\s*notify\(toErrorMessage\(error, "项目保存失败"\)\)/);
  assert.match(sourcePicker, /产品档案/);
  assert.match(sourcePicker, /自定义产品树/);
  assert.match(sourcePicker, /emit\("change", clearedSelection\("archive"\)\)/);
  assert.match(sourcePicker, /emit\("change", clearedSelection\("custom", id\)\)/);
  assert.match(sourcePicker, /allowEmpty && !requiredSource/);
  assert.match(productPicker, /<ProductCatalogCardFrame :product="product"/);
  assert.match(productPicker, /showSearch: \{ type: Boolean, default: true \}/);
  assert.match(productPicker, /v-if="showSearch" class="product-card-picker-search"/);
  assert.match(productPicker, /class="product-card-picker-card"/);
  assert.match(productPicker, /grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);

});

test("project details save only complete product selections", () => {
  assert.match(projects, /function hasCompleteProjectProductSelection\(changes\)/);
  assert.match(projects, /changes\.productSource == null/);
  assert.match(projects, /changes\.productSource === "archive"\) return Number\(changes\.productArchiveId\) > 0/);
  assert.match(projects, /changes\.productSource === "custom"\) return Number\(changes\.customProductId\) > 0/);
  assert.match(projects, /function changeProjectProductSelection\(changes\)[\s\S]*if \(!hasCompleteProjectProductSelection\(changes\)\) return;[\s\S]*changeProjectProducts/);
  assert.match(sourcePicker, /const selectedCustomTreeMatchesValue = computed/);
  assert.match(sourcePicker, /if \(!selectedCustomTreeMatchesValue\.value\) return null/);
  assert.match(sourcePicker, /:model-value="hierarchical \? \(customSelectionMatchesHierarchy \? value\?\.customProductId \|\| '' : ''\) : \(selectedCustomTreeMatchesValue \? value\?\.customProductId \|\| '' : ''\)"/);
});

test("project details expose the immutable project creator separately from the owner", () => {
  assert.match(api, /createdByUserId: item\.createdByUserId \|\| ""/);
  assert.match(api, /createdBy: item\.createdBy \|\| item\.createdByUserId \|\| ""/);
  assert.match(
    projects,
    /<span>项目创建人<\/span><strong class="pd-readonly-value">\{\{ selectedProject\.createdBy \|\| selectedProject\.createdByUserId \|\| "未记录" \}\}<\/strong>/,
  );
  assert.doesNotMatch(projects, /<span>项目创建人<\/span><ProductFilterSelect/);
});

test("project detail drawer animates initial mount and defers detail-only cleanup until leave completes", () => {
  const closeProjectSource = projects.match(/function closeProject\(\) \{[\s\S]*?\n}\n\nfunction handleProjectDrawerAfterLeave/)?.[0] || "";

  assert.match(projects, /<DevManagementDetailDrawer[\s\S]*@after-leave="handleProjectDrawerAfterLeave"/);
  assert.match(projects, /data-dev-management-layer-panel/);
  assert.doesNotMatch(closeProjectSource, /emit\("close-detail"\)/);
  assert.match(
    projects,
    /function handleProjectDrawerAfterLeave\(\) \{\s*if \(projectDrawerOpen\.value\) return;[\s\S]*?selectedProjectId\.value = "";\s*projectDetailRecord\.value = null;\s*if \(detailOnly\) emit\("close-detail"\);[\s\S]*?\n}/,
  );
  assert.match(appStyles, /--dev-management-motion-drawer-duration: 220ms/);
  assert.match(appStyles, /\.dev-management-drawer-enter-active/);
  assert.match(appStyles, /@media \(prefers-reduced-motion: reduce\)[\s\S]*transition-duration: 1ms !important/);
  assert.doesNotMatch(projects, /pd-backdrop-enter|pd-drawer-enter|260ms/);
  assert.match(schedule, /<ProjectsBoard\s+v-if="detailProjectId"[\s\S]*?@close-detail="closeProjectDetails"/);
  assert.match(schedule, /function closeProjectDetails\(\) \{\s*detailProjectId\.value = "";\s*}/);
});

test("deleting a project from schedule closes its detail and removes its card without reviving stale data", () => {
  const deleteAction = projects.match(/async function confirmDeleteProject\(\) \{[\s\S]*?\n}/)?.[0] || "";
  const deleteHandler = schedule.match(/function handleProjectDeleted\(projectId\) \{[\s\S]*?\n}\n\nfunction replaceProject/)?.[0] || "";
  const refreshData = schedule.match(/async function refreshData\([^)]*\) \{[\s\S]*?\n}\n\nasync function attachSelectedToProject/)?.[0] || "";

  assert.match(projects, /defineEmits\(\[[^\]]*"project-deleted"[^\]]*\]\)/);
  assert.match(deleteAction, /await deleteProjectApi\(project\.id\)/);
  assert.match(deleteAction, /projectListResource\.invalidate\(\)/);
  assert.match(deleteAction, /state\.value\.projects = state\.value\.projects\.filter/);
  assert.doesNotMatch(deleteAction, /loadData/);
  assert.match(deleteAction, /if \(detailOnly\) \{[\s\S]*?emit\("project-deleted", project\.id\)/);
  assert.doesNotMatch(deleteAction.split("} catch (error)")[1] || "", /emit\("project-deleted"/);
  assert.match(schedule, /@project-deleted="handleProjectDeleted"/);
  assert.match(deleteHandler, /resources\.projects\.invalidate\(\)/);
  assert.match(deleteHandler, /state\.value\.projects = state\.value\.projects\.filter\(\(project\) => !sameId\(project\.id, projectId\)\)/);
  assert.match(deleteHandler, /selectedProjectId\.value = ""/);
  assert.match(deleteHandler, /detailProjectId\.value = ""/);
  assert.match(deleteHandler, /projectListHeadingRef\.value\?\.focus\(\)/);
  assert.match(schedule, /<h2 ref="projectListHeadingRef" tabindex="-1">当前项目列表<\/h2>/);
  assert.match(refreshData, /resources\[type\]\.load\(\), resources\.projects\.load\(\)/);
});

test("project deletion replaces archive actions and preserves confirmation and upload guards", () => {
  assert.doesNotMatch(projects, /archiveConfirm|archivedStatus|projectArchived|project\.detail\.archive|归档项目/);
  assert.match(projects, /v-if="canDeleteSelectedProject" class="pd-project-detail-sidebar-actions"/);
  assert.match(projects, /data-ai-action="project\.detail\.delete"/);
  assert.match(projects, /:suspended="autoScheduleConfirmOpen \|\| deleteConfirmOpen \|\| progressLogOpen \|\| taskCreateOpen \|\| templateSyncOpen[^\"]*"/);
  assert.match(projects, /requestLeave\(\(\) => requestDeleteProject\(\)\)/);
  assert.match(projects, /:open="deleteConfirmOpen"[\s\S]*:busy="saving"/);
  assert.doesNotMatch(projects, /projectWorkflowReady = computed\([\s\S]*?archivedStatus/);
});

test("task project details select the linked stage and fall back to the current stage", () => {
  const project = {
    stages: [{ id: 11 }, { id: 12 }, { id: 13 }],
    currentStageId: 12,
    stageIndex: 0,
  };
  assert.equal(projectDetailStageIndex(project, 13), 2);
  assert.equal(projectDetailStageIndex(project, "11"), 0);
  assert.equal(projectDetailStageIndex(project, 99), 1);
  assert.equal(projectDetailStageIndex(project, ""), 1);
  assert.equal(projectDetailStageIndex({ ...project, currentStageId: null, stageIndex: 2 }, 99), 2);
  assert.equal(projectDetailStageIndex({ ...project, stages: [], stageIndex: 2 }, 99), 0);
  assert.match(projects, /detailStageId: \{ type: \[String, Number\], default: "" \}/);
  assert.match(projects, /selectedStageIndex\.value = detailOnly\s*\? projectDetailStageIndex\(project, targetStageId\)/);
  assert.match(projects, /selectedStageIndex\.value = projectDetailStageIndex\(freshProject, targetStageId\)/);
  assert.match(projects, /const requestIsCurrent = \(\) => !disposed && props\.active[\s\S]*?requestId === projectOpenRequestId && writeRevision === projectWriteRevision[\s\S]*?sameId\(props\.detailProjectId, project\.id\)[\s\S]*?String\(props\.detailStageId\) === String\(targetStageId\)/);
  assert.match(projects, /if \(!requestIsCurrent\(\)\) return;[\s\S]*?replaceProject\(freshProject, \{ fromRead: true \}\)/);
  assert.match(projects, /\[\(\) => props\.detailProjectId, \(\) => props\.detailStageId, \(\) => state\.value\.projects\]/);
});

test("project attributes hide archive codes and edit the optional start date", () => {
  const attributes = projects.match(
    /<section v-else-if="projectDetailTab === 'attributes'"[\s\S]*?<section v-else class="pd-progress-detail">/,
  )?.[0] || "";

  assert.ok(attributes, "project attributes section should exist");
  assert.doesNotMatch(attributes, />金蝶编码</);
  assert.match(
    attributes,
    /field === 'internalCode' && selectedProject\.productSource === 'custom' && projectProducts\(selectedProject\)\.length <= 1/,
  );
  assert.match(
    attributes,
    /<span>开始日期<\/span><ProductDatePicker :model-value="selectedProject\.start \|\| ''" :disabled="projectLocked \|\| saving" aria-label="选择项目开始日期" control-height="36px" @change="changeProjectStart" \/>/,
  );
  assert.match(
    projects,
    /async function saveProjectContentChanges\(changes, message\)[\s\S]*const previous = Object\.fromEntries[\s\S]*canManageSelectedProject\.value \? updateProject : updateProjectContent[\s\S]*Object\.assign\(project, previous\)/,
  );
  assert.match(projects, /function changeProjectStart\(value\) \{\s*saveProjectContentChanges\(\{ start: value \|\| "" \}, "项目开始日期已更新"\);\s*\}/);
  assert.match(projectPayloadSource, /start: values\.start \|\| null/);
  assert.match(api, /export function projectContentPayload[\s\S]*start: values\.start \|\| null/);
});

test("project task status selects use semantic surfaces in the table", () => {
  assert.match(projects, /import \{ taskStatusHighlightedSurface, taskStatusToneClass \} from/);
  assert.match(taskStatusTone, /未开始: "pd-task-status-tone--pending"/);
  assert.match(taskStatusTone, /进行中: "pd-task-status-tone--active"/);
  assert.match(taskStatusTone, /完成: "pd-task-status-tone--done"/);
  assert.match(taskStatusTone, /待评审: "pd-task-status-tone--review"/);
  assert.match(taskStatusTone, /阻塞: "pd-task-status-tone--blocked"/);
  assert.match(
    projects,
    /class="pd-table-select-control pd-task-status-select pd-task-tone-control" :class="taskStatusToneClass\(task\.status \|\| defaults\.task\.status\)"/,
  );
  assert.doesNotMatch(projects, /v-model="taskDraft\.status"/);
  assert.match(projects, /\.pd-task-tone-control :deep\(\.pd-searchable-filter-control\)/);
  assert.match(projects, /\.pd-task-tone-control :deep\(input\)/);
  assert.match(projects, /\.pd-task-tone-control :deep\(\.pd-searchable-filter-chevron\)/);
  assert.doesNotMatch(
    projects.match(/\.pd-task-tone-control \{[\s\S]*?\.pd-table-input::placeholder/)?.[0] || "",
    /pd-searchable-filter-option/,
  );
});

test("project list creation defaults to the selected active project type", () => {
  assert.equal(resolveInitialProjectType("硬件开发", ["软件开发", "硬件开发"]), "硬件开发");
  assert.equal(resolveInitialProjectType("已停用类型", ["软件开发", "硬件开发"]), "软件开发");
  assert.equal(resolveInitialProjectType("", ["软件开发", "硬件开发"]), "软件开发");
  assert.equal(resolveInitialProjectType("硬件开发", []), "");

  assert.match(dialog, /initialProjectType: \{ type: String, default: "" \}/);
  assert.match(dialog, /type: resolveInitialProjectType\(props\.initialProjectType, projectTypeOptions\)/);
  assert.match(dialog, /watch\(\(\) => props\.open,[\s\S]*resetDraft\(\)[\s\S]*loadProjectTemplates\(\)[\s\S]*const initializedDraft = createProjectDraft\(\)/);
  assert.match(dialog, /initialDraftSnapshot\.value = dialogDraftSnapshot\(initializedDraft\)/);
  assert.match(projects, /<ProjectCreateDialog[\s\S]*:initial-project-type="typeView"[\s\S]*@created="handleProjectCreated"/);
  assert.match(projects, /handleProjectCreated\(project\)[\s\S]*typeView\.value = project\.type/);
  assert.doesNotMatch(requirements, /initial-project-type/);
  assert.match(schedule, /:initial-project-type="projectCreationContext\?\.initialProjectType \|\| ''"/);
  assert.match(schedule, /function openProjectCreation\(\)[\s\S]*?projectCreationContext\.value = null/);
});

test("project detail task table adds an equal-width detail column", () => {
  const taskTable = projects.match(/<table class="pd-task-table">[\s\S]*?<\/table>/)?.[0] || "";

  assert.ok(taskTable, "project detail task table should exist");
  assert.match(
    taskTable,
    /<th>任务标题<\/th><th>任务详情<\/th><th>进展情况<\/th><th>负责人<\/th><th>截止日期<\/th><th>状态<\/th><th>风险<\/th><th>完成日期<\/th><th>操作<\/th>/,
  );
  assert.match(
    taskTable,
    /class="pd-task-detail-trigger"[\s\S]*class="pd-task-detail-trigger pd-task-progress-trigger"[\s\S]*:aria-label="taskProgressActionLabel\(task\)"[\s\S]*aria-label="选择任务负责人"/,
  );
  assert.match(projects, /\.pd-task-table \{[\s\S]*?min-width: 1360px;/);
  assert.match(projects, /\.pd-task-table th:nth-child\(1\) \{ width: 18%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(2\) \{ width: 15%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(3\) \{ width: 15%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(4\) \{ width: 10%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(5\) \{ width: 11%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(6\) \{ width: 10%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(7\) \{ width: 7%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(8\) \{ width: 9%; \}/);
  assert.match(projects, /\.pd-task-table th:nth-child\(9\) \{ width: 5%; \}/);
  assert.match(projects, /\.pd-task-detail-trigger \{[\s\S]*?height: 30px;/);
  assert.match(projects, /\.pd-task-detail-trigger \{[\s\S]*?appearance: none;[\s\S]*?margin: 0;[\s\S]*?vertical-align: middle;/);
  assert.doesNotMatch(taskTable, /pd-task-detail-link/);
});

test("project detail task owners can be cleared to an unassigned persisted value", () => {
  const taskTable = projects.match(/<table class="pd-task-table">[\s\S]*?<\/table>/)?.[0] || "";
  const ownerControl = taskTable.match(/<ProductFilterSelect[^>]*aria-label="选择任务负责人"[^>]*\/>/)?.[0] || "";

  assert.match(ownerControl, /:model-value="employeeSelectValue\(task\.assigneeUserId, task\.owner\)"/);
  assert.match(ownerControl, /:clearable="true"/);
  assert.match(ownerControl, /:disabled="projectLocked \|\| saving"/);
  assert.match(ownerControl, /clear-value="" placeholder="未指定"/);
  assert.match(ownerControl, /@change="updateTaskOwner\(task, \$event\)"/);
  assert.match(filterSelect, /props\.clearable && !props\.disabled && \(props\.multiple\s*\? selectedValues\.value\.length > 0 : selectedValue\.value !== normalizedClearValue\.value\)/);
  assert.match(filterSelect, /<button\s+v-if="canClear"\s+type="button"[\s\S]*?:aria-label="`清除\$\{ariaLabel\}`"[\s\S]*?@click\.stop="clearSelection"/);
  assert.match(filterSelect, /function clearSelection\(\) \{[\s\S]*?const next = props\.multiple \? \[\] : props\.clearValue;[\s\S]*?emit\("change", next\)/);
  assert.match(directories, /function employeeSelection\(userId\) \{[\s\S]*?: \{ userId: "", name: "" \}/);
  assert.match(projects, /function updateTaskOwner\(task, userId\) \{\s*const employee = employeeSelection\(userId\);\s*updateTaskField\(task, "owner", employee\.name, \{ assigneeUserId: employee\.userId, assignee: employee\.name \}\);/);
  assert.match(projects, /async function updateTaskField\(task, field, value, extraValues = \{\}\) \{[\s\S]*?const proposed = \{ \.\.\.task, \[field\]: value, \.\.\.extraValues \};[\s\S]*?const saved = await persistTask\(proposed, project\);[\s\S]*?catch \(error\) \{\s*Object\.assign\(task, previous\)/);
  assert.match(api, /assigneeUserId: values\.assigneeUserId \|\| "",\s*assignee: values\.owner \|\| values\.assignee \|\| ""/);
  assert.match(api, /export function mapTask\(item = \{\}, stages = \[\]\) \{[\s\S]*?owner: item\.assignee \|\| ""/);
});

test("project task detail and progress previews use black text only when populated on desktop", () => {
  const taskTable = projects.match(/<table class="pd-task-table">[\s\S]*?<\/table>/)?.[0] || "";
  const desktopColors = projects;

  assert.match(taskTable, /<span :class="\{ 'is-empty': !taskDetailSummary\(task\)\.hasContent \}">\{\{ taskDetailSummary\(task\)\.text \}\}<\/span>/);
  assert.match(taskTable, /<span :class="\{ 'is-empty': !taskProgressSummary\(task\)\.hasContent \}">\{\{ taskProgressSummary\(task\)\.text \}\}<\/span>/);
  assert.match(desktopColors, /\.pd-task-detail-trigger > span \{ color: #000; \}/);
  assert.match(desktopColors, /\.pd-task-detail-trigger > span\.is-empty \{ color: #687386; \}/);
  assert.match(projects, /\.pd-task-detail-trigger:hover \{[^}]*color: #1f57c9;[^}]*\}/);
  assert.match(projects, /\.pd-task-detail-trigger:focus-visible \{[^}]*box-shadow:[^}]*\}/);
  assert.match(projects, /\.pd-task-detail-trigger > em \{[^}]*color: #246bfe;[^}]*\}/);
  assert.match(projects, /\.pd-rich-editor \{[^}]*color: #334155;[^}]*\}/);
});

test("desktop project detail drawer fills the workspace without covering the sidebar", () => {
  assert.match(appStyles, /--app-desktop-sidebar-width:\s*216px;/);
  assert.match(
    appStyles,
    /\.app-main \{[\s\S]*?padding-left:\s*var\(--app-desktop-sidebar-width\);/,
  );
  assert.match(
    projects,
    /\.pd-project-drawer \{[\s\S]*?width:\s*calc\(var\(--platform-layout-width, 100vw\) - var\(--app-desktop-sidebar-width\)\);/,
  );
  assert.doesNotMatch(projects, /\.pd-project-drawer \{[\s\S]*?left:\s*var\(--app-desktop-sidebar-width\)/);

});

test("task detail summaries preserve complete accessible text", () => {
  assert.deepEqual(taskDetailPreview("  第一行\n第二行  "), {
    text: "第一行 第二行",
    fullText: "第一行 第二行",
    hasContent: true,
    hasRichMedia: false,
  });
  assert.deepEqual(
    taskDetailPreview("<p>第一段</p><p>第二段</p>", () => ({ text: "第一段  第二段", hasRichMedia: false })),
    { text: "第一段 第二段", fullText: "第一段 第二段", hasContent: true, hasRichMedia: false },
  );
  const longText = "很长的任务详情".repeat(80);
  assert.equal(taskDetailPreview(longText).fullText, longText);
  assert.equal(taskDetailPreview("").text, "暂无任务详情");
  assert.deepEqual(
    taskDetailPreview("<figure><img src=\"preview.png\"></figure>", () => ({ text: "", hasRichMedia: true })),
    { text: "包含图文详情", fullText: "包含图文详情", hasContent: true, hasRichMedia: true },
  );
});

test("task detail preview opens accessibly and exposes attachments only when present", () => {
  const taskTable = projects.match(/<table class="pd-task-table">[\s\S]*?<\/table>/)?.[0] || "";

  assert.match(taskTable, /class="pd-task-detail-trigger" aria-haspopup="dialog" aria-keyshortcuts="Enter Space"/);
  assert.match(taskTable, /@pointerdown="rememberTaskDetailPointer"/);
  assert.match(taskTable, /@click="openTaskDetailFromClick\(task, \$event\)"/);
  assert.match(taskTable, /@dblclick\.prevent="openTaskDetailFromDoubleClick\(task, \$event\)"/);
  assert.match(taskTable, /<em v-if="taskAttachmentCount\(task\)"[\s\S]*<Paperclip[\s\S]*\{\{ taskAttachmentCount\(task\) \}\}/);
  assert.match(projects, /event\?\.detail === 0 \|\| \(pointerType && pointerType !== "mouse"\)/);
  assert.match(projects, /function closeTask\(\)[\s\S]*restoreProjectDialogFocus\(trigger\)/);
});

test("task dialog isolates title, detail and progress modes while keeping detail attachments", () => {
  const taskDialog = projects.match(/<section class="pd-modal pd-task-modal"[\s\S]*?<\/section>/)?.[0] || "";
  const saveTaskSource = projects.match(/async function saveTask\(\) \{[\s\S]*?\n}\n/)?.[0] || "";

  assert.ok(taskDialog, "task dialog should exist");
  assert.match(taskDialog, /:aria-label="taskModalText\.title"/);
  assert.match(taskDialog, /v-if="taskModalMode === 'title'" ref="taskTitleInputRef"[\s\S]*maxlength="255"/);
  assert.doesNotMatch(taskDialog, /selectedTask\?\.(name|status|taskNo|fixed)/);
  assert.doesNotMatch(taskDialog, /pd-task-modal-state/);
  assert.doesNotMatch(taskDialog, />固定任务</);
  assert.match(taskDialog, /ref="taskDetailEditorRef"[\s\S]*:contenteditable="projectLocked \? 'false' : 'true'"/);
  assert.match(taskDialog, /<ProductAttachmentPicker v-if="!projectLocked"/);
  assert.match(taskDialog, /<ProductAttachmentLink :attachment="attachment"/);
  assert.match(taskDialog, /<button v-if="!projectLocked"[\s\S]*解除附件关联/);
  assert.match(taskDialog, /taskModalText\.save/);
  assert.match(taskDialog, /class="pd-task-detail-actions"[\s\S]*关闭[\s\S]*taskModalText\.save/);
  assert.match(projects, /\.pd-task-detail-actions \{ display: inline-flex; align-items: center; gap: 8px; \}/);
  assert.doesNotMatch(taskDialog, /v-model="taskDraft\.(assigneeUserId|owner|due|status|risk)"/);
  assert.doesNotMatch(taskDialog, /删除任务/);
  assert.match(saveTaskSource, /updateTaskDetail\(task\.id, nextDetail, project\.stages \|\| \[\]\)/);
  assert.match(saveTaskSource, /if \(taskModalMode\.value === "title"\) \{[\s\S]*if \(task\.fixed\) return[\s\S]*if \(!nextName\)[\s\S]*updateTaskTitle\(task\.id, nextName, project\.stages \|\| \[\]\)/);
  assert.match(api, /export async function updateTaskTitle\(id, name, stages = \[\]\) \{\s*return mapTask\(await apiPatch\(`\$\{API_ROOT\}\/tasks\/\$\{id\}`, \{ name: String\(name \|\| ""\)\.trim\(\) \}\), stages\);\s*}/);
  assert.match(saveTaskSource, /taskDetailError\.value = toErrorMessage/);
  assert.match(api, /export async function updateTaskDetail\(id, detail, stages = \[\]\) \{\s*return mapTask\(await apiPatch\(`\$\{API_ROOT\}\/tasks\/\$\{id\}`, \{ detail: String\(detail \|\| ""\) \}\), stages\);\s*\}/);
});

test("project task titles open by double click, touch or keyboard and fixed tasks stay read only", () => {
  const taskTable = projects.match(/<table class="pd-task-table">[\s\S]*?<\/table>/)?.[0] || "";

  assert.match(taskTable, /v-if="!task\.fixed && !projectLocked"[\s\S]*class="pd-task-title-trigger"/);
  assert.match(taskTable, /aria-haspopup="dialog" aria-keyshortcuts="Enter Space"/);
  assert.match(taskTable, /@pointerdown="rememberTaskTitlePointer"/);
  assert.match(taskTable, /@click="openTaskTitleFromClick\(task, \$event\)"/);
  assert.match(taskTable, /@dblclick\.prevent="openTaskTitleFromDoubleClick\(task, \$event\)"/);
  assert.match(taskTable, /<strong v-else :class="\{ done: completed\(task\) \}">\{\{ task\.name \}\}<\/strong>/);
  assert.doesNotMatch(taskTable, /pd-task-name-input/);
  assert.match(projects, /async function openTask\(task, mode = "detail"[\s\S]*mode === "title" && \(task\.fixed \|\| projectLocked\.value\)/);
  assert.match(projects, /function closeTask\(\)[\s\S]*restoreProjectDialogFocus\(trigger\)/);
  assert.match(projects, /\.pd-task-title-trigger \{[\s\S]*?height: 30px;[\s\S]*?border: 1px solid #c7d2dc;[\s\S]*?border-radius: 6px;[\s\S]*?background: #fff;[\s\S]*?padding: 0 8px;[\s\S]*?\}/);
  assert.match(projects, /\.pd-task-title-trigger:not\(:disabled\):hover \{ border-color: #a9c2ff; background: #f8fbff; color: #1f57c9; \}/);
  assert.match(projects, /\.pd-task-title-trigger:focus-visible \{ border-color: #246bfe; outline: 0; box-shadow: 0 0 0 3px rgb\(36 107 254 \/ 12%\); \}/);
});

test("supplementary tasks always use the full guarded dialog", () => {
  assert.match(projects, /function toggleAddTaskComposer\(\)[\s\S]*taskCreateContext\.value =/);
  assert.match(projects, /<ProjectTaskCreateDialog[\s\S]*@created="handleSupplementaryTaskCreated"/);
  assert.match(projects, /taskCreateDialogRef\.value\?\.requestLeave\(action\)/);
  assert.doesNotMatch(projects, /newTaskName|addTaskOpen|async function addTask\(/);
});
