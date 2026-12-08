import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const accessSource = readFileSync(new URL("../access.js", import.meta.url), "utf8");
const apiSource = readFileSync(new URL("../api/dev-management.js", import.meta.url), "utf8");
const appSource = readFileSync(new URL("../App.vue", import.meta.url), "utf8");
const permissionsSource = readFileSync(new URL("./AdminPermissionSettings.vue", import.meta.url), "utf8");
const projectsSource = readFileSync(new URL("./product-development/ProjectsBoard.vue", import.meta.url), "utf8");
const requirementsSource = readFileSync(new URL("./product-development/RequirementsBoard.vue", import.meta.url), "utf8");
const requirementMindMapSource = readFileSync(new URL("./product-development/RequirementMindMapCanvas.vue", import.meta.url), "utf8");
const scheduleSource = readFileSync(new URL("./product-development/ScheduleBoard.vue", import.meta.url), "utf8");
const requirementContentPayloadSource = apiSource.match(/export function requirementContentPayload[\s\S]*?\n}\n\nexport /)?.[0] || "";
const requirementUpdatePayloadSource = apiSource.match(/export function requirementUpdatePayload[\s\S]*?\n}\n\nexport /)?.[0] || "";

test("permission UI describes derived project management without global role assignment", () => {
  assert.match(permissionsSource, /permission\.assignable !== false/);
  assert.match(permissionsSource, /由项目成员关系或任务指派产生/);
  assert.match(permissionsSource, /v-if="activePermissionAssignable"/);
  assert.match(permissionsSource, /项目参与者无需在此分配/);
  assert.match(permissionsSource, /任务指派不会写入手动成员名单/);
  assert.match(permissionsSource, /最后一个任务被改派、清空或删除后重新计算/);
  assert.match(projectsSource, /下方为手动成员名单；任务指派也会自动带来本项目参与权限/);
});

test("project updates use object management permission while retaining content payload compatibility", () => {
  assert.match(apiSource, /export function projectContentPayload/);
  assert.match(projectsSource, /updateProjectContent/);
  assert.match(projectsSource, /projectManagementLocked/);
  assert.match(projectsSource, /projectLifecycleLocked/);
  assert.match(projectsSource, /canManageSelectedParticipants/);
  assert.match(projectsSource, /v-if="!projectManagementLocked"[^>]*[\s\S]*?管理关联/);
});

test("requirement editors submit product scope while the backend enforces visible targets", () => {
  assert.match(requirementUpdatePayloadSource, /\.\.\.mutableValues/);
  assert.match(requirementContentPayloadSource, /\.\.\.requirementScopePayload\(values\)/);
  assert.match(apiSource, /updateRequirement\(id, values\)[\s\S]*?requirementUpdatePayload\(values\)/);
  assert.match(requirementsSource, /if \(!isRequirementScopeComplete\(detailDraft\)\)/);
  assert.match(requirementsSource, /changeDetailProductOwnership/);
  assert.doesNotMatch(apiSource, /createOwnRequirement/);
});

test("participant views do not expose global requirement association actions", () => {
  assert.match(scheduleSource, /if \(!canManageProjects\.value \|\| busy\.value \|\| newProjectOpen\.value\) return/);
  assert.match(scheduleSource, /const busy = computed\(\(\) => saving\.value \|\| projectCreationSaving\.value\)/);
  const cardSource = readFileSync(new URL("./product-development/ScheduleRecordCard.vue", import.meta.url), "utf8");
  assert.match(scheduleSource, /:manageable="canManageProjects"/);
  assert.match(cardSource, /v-if="manageable" class="pd-schedule-checkbox"/);
  assert.match(cardSource, /v-if="manageable" class="pd-project-actions"/);
});

test("participant navigation exposes personal general settings and version writes follow capabilities", () => {
  assert.match(appSource, /canViewSettings/);
  assert.match(appSource, /canAccessBusiness\.value[\s\S]*?GENERAL_SETTINGS_PATH/);
  assert.match(appSource, /TEMPLATE_VIEW/);
  assert.match(accessSource, /VERSION_MANAGE/);
  assert.doesNotMatch(accessSource, /requester|executor|task\.execute\.own/);
});

test("app gates the workspace behind permission bootstrap and explains participant access", () => {
  const noAccessIndex = appSource.indexOf('v-else-if="bootstrapped && !canAccessBusiness"');
  const workspaceIndex = appSource.indexOf('<WorkspacePageStack');

  assert.ok(noAccessIndex < workspaceIndex);
  assert.match(appSource, /暂无开发管理访问权限/);
  assert.match(appSource, /当前账号或所属部门尚未分配开发管理权限/);
  assert.match(appSource, /aria-labelledby="dev-management-no-access-title"/);
  assert.match(appSource, /<PanelsTopLeft class="h-6 w-6" aria-hidden="true" \/>/);
  assert.doesNotMatch(appSource, /返回平台首页|returnToPortal/);
  assert.doesNotMatch(appSource, /canWarmInitialPage/);
  assert.match(appSource, /title="项目参与者权限说明"/);
  assert.match(appSource, /:show-cancel="false"/);
  assert.match(appSource, /confirm-text="我知道了"/);
  assert.match(appSource, /syncParticipantPermissionNotice\(nextSession\)/);
});

test("requirements rely on background catalog refresh without a manual refresh control", () => {
  assert.doesNotMatch(requirementsSource, /获取最新信息|refreshRequirementCatalog|canRefreshProductCatalog|product-catalog-refresh/);
  assert.match(requirementMindMapSource, /产品目录更新于/);
  assert.match(requirementMindMapSource, /最近一次目录刷新失败/);
});

test("project views do not request templates without template access", () => {
  assert.match(projectsSource, /const canViewTemplates = computed\([\s\S]*?TEMPLATE_VIEW/);
  assert.match(projectsSource, /if \(canViewTemplates\.value\) void retryProjectTemplates\(\)/);
  assert.match(scheduleSource, /<RequirementsBoard\s+v-if="detailRequirementId"/);
  assert.match(scheduleSource, /<ProjectsBoard\s+v-if="detailProjectId"/);
});
