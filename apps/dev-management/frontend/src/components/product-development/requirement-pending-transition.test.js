import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  missingRequirementPlanningFields,
  missingRequirementPlanningFieldsFromError,
  pendingRequirementFieldsMessage,
  REQUIREMENT_PENDING_FIELDS_ERROR_CODE,
} from "./requirement-pending-transition.js";

const options = {
  requirementTypes: ["产品优化", "新产品开发", "问题修复"],
  priorities: ["P0", "P1", "P2", "P3"],
};

const boardSource = () => readFile(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
const apiSource = () => readFile(new URL("../../api/dev-management.js", import.meta.url), "utf8");

test("Mall review actions require both permissions and use the review endpoint", async () => {
  const board = await boardSource();
  const api = await apiSource();
  assert.match(board, /selectedMallPending = computed\([\s\S]*originApp === "maijie-mall"[\s\S]*pendingReviewStage/);
  assert.match(board, /canEditSelectedMall = computed\([\s\S]*selectedMallPending\.value && canEditRequirement\(selectedRequirement\.value\)/);
  assert.match(board, /canReviewSelectedMall = computed\([\s\S]*canReviewRequirements\.value && canManageSelectedRequirement\.value/);
  assert.match(board, /v-if="selectedMallPending" class="product-drawer-actions"[\s\S]*data-ai-action="requirement\.mall-pending\.reject"[^>]*@click="requestMallRejection"[\s\S]*data-ai-action="requirement\.mall-pending\.edit"[^>]*@click="startMallPendingEdit"[\s\S]*data-ai-action="requirement\.mall-pending\.approve\.open"[^>]*@click="startMallApproval"/);
  assert.match(api, /export async function reviewMallRequirement\(id, values\)[\s\S]*apiPost\(`\$\{API_ROOT\}\/requirements\/\$\{id\}\/review`, payload\)/);
  assert.match(api, /decision: "reject", reason: String\(values\.reason \|\| ""\)\.trim\(\)/);
  const review = api.match(/export async function reviewMallRequirement\(id, values\) \{[\s\S]*?\n\}\n/)?.[0] || "";
  assert.match(review, /decision: "approve"[\s\S]*requirementType: values\.requirementType[\s\S]*priority: values\.priority[\s\S]*ownerUserId: values\.ownerUserId[\s\S]*requirementDevelopmentPeriodPayload\(values\)/);
  assert.doesNotMatch(review, /\.\.\.period/);
});

test("Mall pending edits save separately while approval remains one atomic review", async () => {
  const board = await boardSource();
  const save = board.match(/async function saveDetail\([^\n]*\) \{[\s\S]*?\nfunction cancelDetailEdit\(/)?.[0] || "";
  const approve = board.match(/async function approveMallRequirement\([^\n]*\) \{[\s\S]*?\n}\n\nasync function saveDetail/)?.[0] || "";
  assert.match(board, /selectedMallPending\.value \|\| planningStageValues\.value\.includes\(detailDraft\.stage\)/);
  assert.match(board, /v-if="canManageSelectedRequirement && !selectedMallPending"[^>]*>[\s\S]*?<span>硬件需求阶段<\/span>/);
  for (const label of ["硬件需求类型", "优先级"]) {
    assert.match(board, new RegExp(`${label} <em v-if="detailPlanningTransitionRequired">\\*<\\/em>`));
  }
  assert.match(board, /执行月份 <em v-if="detailMonthRequired">\*<\/em>/);
  assert.match(board, /标 \* 项仅在通过并排期或转软件时必填；仅通过进入未排期，保存修改仍为待审核。/);
  assert.match(board, /data-ai-action="requirement\.mall-pending\.save"[^>]*@click="saveDetail"/);
  assert.match(board, /data-ai-action="requirement\.mall-pending\.approve"[^>]*@click="approveMallRequirement"/);
  assert.match(approve, /mallApprovalValidationRequested\.value = schedule/);
  assert.match(approve, /detailMissingPlanningFields\.value\.length[\s\S]*reviewMallRequirement\([\s\S]*decision: "approve"/);
  assert.match(save, /const savingMallPending = selectedMallPending\.value/);
  assert.match(save, /if \(!savingMallPending && detailMissingPlanningFields\.value\.length\)/);
  assert.match(save, /const save = canManageSelectedRequirement\.value \? updateRequirement : updateOwnRequirement/);
  assert.match(save, /"需求修改已保存，仍为待审核"/);
  assert.doesNotMatch(save, /reviewMallRequirement/);
  assert.match(save, /catch \(error\) \{[\s\S]*detailFormError\.value = toErrorMessage\(error, "硬件需求保存失败"\)/);
  assert.match(board, /reviewedRequirementOverrides\.set\(String\(item\.id\), item\)/);
  assert.match(board, /drawerEditing\.value && selectedMallPending\.value\s*&& detail\.stage !== requirementWorkflow\.pendingReviewStage[\s\S]*applyLatestMallRequirement\(detail\)/);
  assert.match(board, /function applyLatestMallRequirement\(detail,[\s\S]*drawerEditing\.value = false;[\s\S]*clearPendingPlanningTransition\(\);/);
  assert.match(board, /drawerEditing\.value && selectedMallPending\.value[\s\S]*!listItem[\s\S]*closeDetail\(\{ restoreFocus: false \}\)[\s\S]*listItem\.stage !== requirementWorkflow\.pendingReviewStage[\s\S]*const detail = await getRequirement\(selectedId\);[\s\S]*if \(!detailIsCurrent\(\)\) return false;[\s\S]*applyLatestMallRequirement\(detail\)/);
});

test("Mall pending edit actions remain available at every width", async () => {
  const board = await boardSource();
  const actions = board.match(/<div v-if="selectedMallPending" class="product-drawer-actions product-drawer-actions--edit product-mall-pending-desktop-actions">[\s\S]*?<\/div>/)?.[0] || "";
  for (const action of ["reject","save","approve"]) assert.match(actions, new RegExp('requirement\\.mall-pending\\.'+action));
  assert.match(actions, /requestCancelDetailEdit/);
  assert.doesNotMatch(board, /product-mall-pending-mobile-actions/);
});

test("Mall approval priority shows 未选择 only while empty and remains required", async () => {
  const board = await boardSource();
  const select = await readFile(new URL("./ProductFilterSelect.vue", import.meta.url), "utf8");
  const priorityField = board.match(/<ProductFilterSelect v-model="detailDraft\.priority"[^>]*\/>/)?.[0] || "";
  assert.match(priorityField, /:options="priorityOptions\.slice\(1\)"/);
  assert.match(priorityField, /:placeholder="selectedMallPending \? '未选择' : '全部'"/);
  assert.match(priorityField, /:aria-invalid="planningFieldMissing\('优先级'\)"/);
  assert.match(select, /placeholder: \{ type: String, default: "全部" \}/);
  assert.match(select, /selectedOption\.value\?\.selectedLabel \|\| selectedValue\.value \|\| props\.placeholder/);
  assert.equal(missingRequirementPlanningFields({ priority: "" }, options).includes("优先级"), true);
  assert.equal(missingRequirementPlanningFields({ priority: "P1" }, options).includes("优先级"), false);
});

test("rejection dialog retains errors and focus and rejected stage is excluded from boards", async () => {
  const board = await boardSource();
  assert.match(board, /visibleRequirementStageOptions = computed\([\s\S]*rejectedStage/);
  assert.match(board, /:options="countedRequirementStageOptions"/);
  assert.match(board, /const stages = visibleRequirementStageOptions\.value\.slice\(1\);\s*return groupRequirementsByStage\(filteredRequirements\.value, orderRequirementStageLanes\(stages, requirementWorkflow\)\)/);
  assert.match(board, /laneKey !== requirementWorkflow\.unscheduledStage\s*\) return false/);
  assert.match(board, /openDetail\(original, \{ currentTarget: trigger \}\);\s*startMallApproval\(\);\s*return;/);
  assert.match(board, /function requestMallRejection\(event\) \{[\s\S]*drawerEditing\.value && detailEditDirty\.value[\s\S]*"请先保存或取消当前修改后再驳回"[\s\S]*openRejectDialog\(event\)/);
  assert.match(board, /role="dialog" aria-modal="true" aria-labelledby="requirement-reject-title"/);
  assert.match(board, /id="requirement-reject-reason"[^>]*required[^>]*:aria-invalid="Boolean\(rejectError\)"/);
  assert.match(board, /if \(!reason\) \{\s*rejectError\.value = "请填写驳回原因";\s*rejectReasonInput\.value\?\.focus\(\)/);
  assert.match(board, /catch \(error\) \{\s*rejectError\.value = toErrorMessage\(error, "硬件需求驳回失败"\)/);
  assert.match(board, /event\.key === "Escape" && !saving\.value[\s\S]*closeRejectDialog\(\)/);
  assert.match(board, /const trigger = rejectTrigger;[\s\S]*trigger\?\.isConnected\) nextTick\(\(\) => trigger\.focus\(\)\)/);
  assert.match(board, /reviewedRequirementOverrides\.set\(String\(id\), null\)/);
});

test("desktop rejection quick reply replaces the draft without submitting", async () => {
  const board = await boardSource();
  const dialog = board.match(/<div v-if="rejectDialogOpen"[\s\S]*?<\/Teleport>/)?.[0] || "";
  const footer = dialog.match(/<footer class="product-modal-foot">[\s\S]*?<\/footer>/)?.[0] || "";
  const fill = board.match(/function fillRejectQuickReply\(\) \{[\s\S]*?\n\}/)?.[0] || "";

  assert.match(board, /const duplicateRequirementRejectionReason = "该硬件需求已有登记，故驳回不再重复登记，感谢提议。";/);
  assert.match(fill, /if \(!rejectDialogOpen\.value \|\| saving\.value\) return;\s*rejectReason\.value = duplicateRequirementRejectionReason;\s*rejectError\.value = "";\s*nextTick\(\(\) => rejectReasonInput\.value\?\.focus\(\)\);/);
  assert.doesNotMatch(fill, /submitMallRejection|reviewMallRequirement/);
  assert.match(footer, /class="product-button product-button--quiet product-reject-quick-reply" :disabled="saving" @click="fillRejectQuickReply"[\s\S]*?快速回复<\/button>[\s\S]*?@click="closeRejectDialog\(\)">取消<\/button>[\s\S]*?@click="submitMallRejection"[\s\S]*?确认驳回/);
  assert.match(board, /\.product-reject-quick-reply \{ margin-right: auto; \}/);

});

test("resubmitted Mall proposals show the previous rejection separately from the new reason", async () => {
  const board = await boardSource();
  const dialog = board.match(/<div v-if="rejectDialogOpen"[\s\S]*?<\/Teleport>/)?.[0] || "";
  assert.match(board, /previousRejectionReason = computed\([\s\S]*?selectedMallPending\.value \? String\(selectedRequirement\.value\?\.rejectionReason \|\| ""\)\.trim\(\) : ""/);
  assert.match(dialog, /v-if="previousRejectionReason"[\s\S]*?上次驳回原因[\s\S]*?\{\{ previousRejectionReason \}\}[\s\S]*?驳回原因 <em>\*<\/em>[\s\S]*?v-model="rejectReason"/);
  assert.match(board, /function openRejectDialog\(event\) \{[\s\S]*?rejectReason\.value = "";[\s\S]*?rejectDialogOpen\.value = true/);
  assert.match(board, /function openDetail\(item, event = null\) \{\s*if \(rejectDialogOpen\.value\) \{\s*if \(saving\.value\) return;\s*closeRejectDialog\(\{ restoreFocus: false \}\);/);
  assert.match(board, /function closeRejectDialog[\s\S]*?rejectReason\.value = "";[\s\S]*?rejectError\.value = "";/);
  assert.match(board, /async function submitMallRejection\(\) \{[\s\S]*?const reason = rejectReason\.value\.trim\(\);[\s\S]*?reviewMallRequirement\(id, \{ decision: "reject", reason \}\)/);
  assert.match(board, /\.product-reject-previous p \{[^}]*white-space: pre-wrap; overflow-wrap: anywhere;/);
});

test("pending requirement planning validation requires type and priority but allows no owner and unplanned", () => {
  assert.deepEqual(missingRequirementPlanningFields({}, options), [
    "硬件需求类型",
    "优先级",
  ]);
  assert.deepEqual(missingRequirementPlanningFields({
    requirementType: "产品优化",
    priority: "P1",
    targetMonth: "2026-10",
  }, options), []);
});

test("unknown type and priority stay invalid regardless of owner", () => {
  assert.deepEqual(missingRequirementPlanningFields({
    requirementType: "历史类型",
    priority: "历史优先级",
    owner: "张三",
    targetMonth: "2026-10",
  }, options), ["硬件需求类型", "优先级"]);
});

test("pending transition messages and backend errors preserve readable missing fields", () => {
  assert.equal(
    pendingRequirementFieldsMessage("排期中", ["负责人", "执行月份"]),
    "进入“排期中”前请补充以下必填信息：负责人、执行月份",
  );
  assert.deepEqual(missingRequirementPlanningFieldsFromError({
    code: REQUIREMENT_PENDING_FIELDS_ERROR_CODE,
    message: "待审核硬件需求进入排期流程前请补充：硬件需求类型、负责人",
  }), ["硬件需求类型", "负责人"]);
  assert.deepEqual(missingRequirementPlanningFieldsFromError({ code: "OTHER" }), []);
});
