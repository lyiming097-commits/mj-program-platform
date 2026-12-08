<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { Plus, X } from "@lucide/vue";

import { createProject, toErrorMessage } from "@/api/dev-management";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import ConcreteProductSourcePicker from "@/components/product-development/ConcreteProductSourcePicker.vue";
import ProjectProductsPicker from "./ProjectProductsPicker.vue";
import { projectProducts, projectMatchesRequirementScope } from "./project-products.js";
import ProductDatePicker from "@/components/product-development/ProductDatePicker.vue";
import ProductFilterSelect from "@/components/product-development/ProductFilterSelect.vue";
import { resolveInitialProjectType } from "@/components/product-development/project-create-defaults";
import { projectTemplateDueDate } from "./project-create-due-date.js";
import { PROJECT_CYCLE_OPTIONS, defaultProjectCycle } from "./project-cycle.js";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { dialogDraftSnapshot } from "@/data/dialog-draft-state";
import { useDevManagementDirectories } from "@/data/useDevManagementDirectories";
import { useDevManagementReferenceData } from "@/data/useDevManagementReferenceData";

const props = defineProps({
  open: { type: Boolean, default: false },
  session: { type: Object, default: null },
  zIndex: { type: [Number, String], default: 1450 },
  initialProjectType: { type: String, default: "" },
  initialProjectName: { type: String, default: "" },
  initialProduct: { type: Object, default: null },
  requirementScope: { type: Object, default: null },
});

const emit = defineEmits(["close", "created", "error", "busy-change"]);

const saving = reactive({ value: false });
watch(() => saving.value, (value) => emit("busy-change", value), { flush: "sync" });
const exitDialogOpen = reactive({ value: false });
const {
  defaults,
  loadMetadata,
  loadProjectTemplates,
  options,
  projectTemplates,
  projectTypeOptions} = useDevManagementReferenceData();
const priorityOptions = options.priorityOptions;
const projectDraft = reactive(createProjectDraft());
const initialDraftSnapshot = reactive({ value: "" });
const dueManuallyEdited = ref(false);
const cycleManuallyEdited = ref(false);
let initialProjectDraft = null;
let formGeneration = 0;
const {
  employeeOptionsFor,
  employeeSelectValue,
  employeeSelection,
  loadEmployees} = useDevManagementDirectories();
const projectOwnerOptions = computed(() => employeeOptionsFor(projectDraft.ownerUserId, projectDraft.owner));
const projectProductScopeValid = computed(() => !props.requirementScope || projectMatchesRequirementScope(
  props.requirementScope, projectDraft, { requireActive: true, allowUnassigned: true },
));
const projectProductHint = computed(() => {
  if (props.requirementScope) return "可不关联产品；选择时至少包含一个当前软件需求范围内的有效产品";
  return "可不关联产品，也可关联产品档案或自定义产品树中的具体产品";
});
let pendingLeaveAction = null;
let returnFocusTarget = null;
let pendingReturnFocusTarget = null;
const referenceReady = computed(() => (
  projectTypeOptions.length > 0
  && priorityOptions.length > 1
  && Boolean(projectTemplates[projectDraft.type]?.id)
  && projectProductScopeValid.value
));
const projectDraftValid = computed(() => Boolean(projectDraft.name.trim()) && referenceReady.value);
const projectDraftDirty = computed(() => (
  Boolean(initialDraftSnapshot.value)
  && dialogDraftSnapshot(projectDraft) !== initialDraftSnapshot.value
));

function todayDateString() {
  const date = new Date();
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function createProjectDraft() {
  const draft = {
    type: resolveInitialProjectType(props.initialProjectType, projectTypeOptions),
    ownerUserId: "",
    owner: "",
    customer: "",
    priority: defaults.project.priority || "",
    cycle: "",
    start: todayDateString(),
    due: "",
    summary: "",
    productSource: null,
    productArchiveId: null,
    customTreeId: null,
    customProductId: null,
    customProduct: null,
    productPath: [],
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: "",
    productKingdeeCode: "",
    ...(props.initialProduct || {}),
    name: props.initialProjectName || props.initialProduct?.name || "",
    products: projectProducts(props.initialProduct || {}),
  };
  if (!Object.hasOwn(props.initialProduct || {}, "cycle")) draft.cycle = defaultProjectCycle(draft.type);
  if (!draft.due) {
    draft.due = projectTemplateDueDate(draft.start, projectTemplates[draft.type]);
  }
  return draft;
}

function resetDraft() {
  dueManuallyEdited.value = Boolean(props.initialProduct?.due);
  cycleManuallyEdited.value = Object.hasOwn(props.initialProduct || {}, "cycle");
  initialProjectDraft = createProjectDraft();
  Object.assign(projectDraft, initialProjectDraft);
  exitDialogOpen.value = false;
}

function syncAutomaticDue() {
  if (!props.open || saving.value) return;
  if (!projectDraft.type) projectDraft.type = resolveInitialProjectType(props.initialProjectType, projectTypeOptions);
  if (initialProjectDraft && !initialProjectDraft.type) {
    initialProjectDraft.type = resolveInitialProjectType(props.initialProjectType, projectTypeOptions);
  }
  if (!dueManuallyEdited.value) {
    projectDraft.due = projectTemplateDueDate(projectDraft.start, projectTemplates[projectDraft.type]);
  }
  // Update only the default date; user changes to other fields must remain dirty.
  if (initialProjectDraft && !props.initialProduct?.due) {
    initialProjectDraft.due = projectTemplateDueDate(initialProjectDraft.start, projectTemplates[initialProjectDraft.type]);
    initialDraftSnapshot.value = dialogDraftSnapshot(initialProjectDraft);
  }
}

function changeProjectDue(value) {
  if (saving.value) return;
  dueManuallyEdited.value = true;
  projectDraft.due = value || "";
}

function syncAutomaticCycle() {
  if (!props.open || saving.value) return;
  if (!projectDraft.type) projectDraft.type = resolveInitialProjectType(props.initialProjectType, projectTypeOptions);
  if (!cycleManuallyEdited.value) projectDraft.cycle = defaultProjectCycle(projectDraft.type);
  if (initialProjectDraft) {
    if (!initialProjectDraft.type) initialProjectDraft.type = resolveInitialProjectType(props.initialProjectType, projectTypeOptions);
    if (!Object.hasOwn(props.initialProduct || {}, "cycle")) initialProjectDraft.cycle = defaultProjectCycle(initialProjectDraft.type);
    initialDraftSnapshot.value = dialogDraftSnapshot(initialProjectDraft);
  }
}

function changeProjectCycle(value) {
  if (saving.value) return;
  cycleManuallyEdited.value = true;
  projectDraft.cycle = value || "";
}

function changeProjectOwner(userId) {
  const employee = employeeSelection(userId);
  projectDraft.ownerUserId = employee.userId;
  projectDraft.owner = employee.name;
}

function requestClose() {
  if (saving.value || exitDialogOpen.value) return;
  if (projectDraftDirty.value) exitDialogOpen.value = true;
  else discardCreation();
}

function continueCreating() {
  exitDialogOpen.value = false;
  pendingLeaveAction = null;
}

function discardCreation() {
  formGeneration += 1;
  const leaveAction = pendingLeaveAction;
  const focusTarget = returnFocusTarget;
  pendingLeaveAction = null;
  returnFocusTarget = null;
  exitDialogOpen.value = false;
  emit("close");
  if (typeof leaveAction === "function") leaveAction();
  else pendingReturnFocusTarget = focusTarget;
}

function handleAfterLeave() {
  if (props.open) return;
  const focusTarget = pendingReturnFocusTarget;
  pendingReturnFocusTarget = null;
  if (focusTarget?.isConnected) focusTarget.focus?.({ preventScroll: true });
}

function requestLeave(action) {
  if (!props.open) return false;
  if (saving.value || exitDialogOpen.value) return true;
  pendingLeaveAction = action;
  requestClose();
  return true;
}

async function submitProject() {
  if (!projectDraft.name.trim()) {
    emit("error", "请填写项目名称");
    return;
  }
  const template = projectTemplates[projectDraft.type];
  if (!template?.id) {
    emit("error", "没有可用的后端项目模板，请先配置项目模板");
    return;
  }
  if (saving.value) return;
  saving.value = true;
  try {
    const project = await createProject({
      name: projectDraft.name.trim(),
      type: projectDraft.type,
      priority: projectDraft.priority,
      cycle: projectDraft.cycle,
      customer: projectDraft.customer.trim(),
      ownerUserId: projectDraft.ownerUserId,
      owner: projectDraft.owner.trim(),
      start: projectDraft.start,
      due: projectDraft.due,
      summary: projectDraft.summary.trim(),
      products: projectDraft.products,
      templateId: template.id,
    });
    const leaveAction = pendingLeaveAction;
    pendingLeaveAction = null;
    returnFocusTarget = null;
    exitDialogOpen.value = false;
    emit("created", project);
    if (typeof leaveAction === "function") leaveAction();
  } catch (error) {
    emit("error", toErrorMessage(error, "项目创建失败"));
  } finally {
    saving.value = false;
  }
}

function handleKeydown(event) {
  if (!props.open || event.key !== "Escape" || event.defaultPrevented) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  requestClose();
}

watch([
  () => projectTypeOptions.length,
  () => projectDraft.type,
  () => projectDraft.start,
  () => projectTemplateDueDate(projectDraft.start, projectTemplates[projectDraft.type]),
], syncAutomaticDue);

watch([() => projectTypeOptions.length, () => projectDraft.type], syncAutomaticCycle, { flush: "sync" });

watch(() => props.open, async (open) => {
  const generation = ++formGeneration;
  if (open) {
    pendingReturnFocusTarget = null;
    returnFocusTarget = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
    resetDraft();
    initialDraftSnapshot.value = dialogDraftSnapshot(projectDraft);
    const results = await Promise.allSettled([
      loadEmployees(),
      loadMetadata(),
      loadProjectTemplates(),
    ]);
    if (!props.open || generation !== formGeneration || saving.value) return;
    if (results.some((result) => result.status === "rejected")) {
      emit("error", "项目表单数据加载失败，请重试");
    }
    const initializedDraft = createProjectDraft();
    initializedDraft.start = initialProjectDraft.start;

    if (!projectDraft.type) projectDraft.type = initializedDraft.type;
    if (!projectDraft.priority) projectDraft.priority = initializedDraft.priority;
    initialProjectDraft = initializedDraft;
    initialDraftSnapshot.value = dialogDraftSnapshot(initializedDraft);
    syncAutomaticDue();
    syncAutomaticCycle();
  }
  else {
    exitDialogOpen.value = false;
    initialDraftSnapshot.value = "";
    initialProjectDraft = null;
    pendingLeaveAction = null;
    if (!pendingReturnFocusTarget) pendingReturnFocusTarget = returnFocusTarget;
    returnFocusTarget = null;
  }
}, { immediate: true });

window.addEventListener("keydown", handleKeydown);

defineExpose({
  hasPendingChanges: () => saving.value || projectDraftDirty.value,
  requestLeave,
});
onBeforeUnmount(() => {
  formGeneration += 1;
  window.removeEventListener("keydown", handleKeydown);

});
</script>

<template>
  <Teleport to="body">
    <DevManagementLayerTransition kind="dialog" @after-leave="handleAfterLeave">
      <div v-if="open" class="project-create-layer" :style="{ zIndex }">
      <section class="project-create-modal" role="dialog" aria-modal="true" aria-label="新增项目" :aria-busy="saving.value" data-dev-management-layer-panel>
        <header class="project-create-head">
          <h2>新增项目</h2>
          <button type="button" class="project-create-icon-button" title="关闭弹窗" aria-label="关闭弹窗" :disabled="saving.value" @click="requestClose"><X :size="18" /></button>
        </header>

        <div class="project-create-body">
          <section class="project-create-card">
            <header class="project-create-card-head"><h3>基础信息</h3></header>
            <div class="project-create-grid">
              <label class="project-create-field project-create-field--wide"><span>项目名称 <em>*</em></span><input v-model="projectDraft.name" :disabled="saving.value" type="text" placeholder="例如：星河客户-智慧教室 V3" /></label>
              <p v-if="initialProjectType && projectTypeOptions.length && !projectTypeOptions.includes(initialProjectType)" class="project-create-type-hint" role="status">“{{ initialProjectType }}”不可用，已沿用现有默认项目类型，请核对。</p>
              <div class="project-create-field"><span>项目类型</span><ProductFilterSelect v-model="projectDraft.type" :options="projectTypeOptions" :searchable="false" :clearable="false" :disabled="saving.value || !projectTypeOptions.length" :clear-value="projectTypeOptions[0] || ''" aria-label="选择项目类型" control-height="35px" teleport-menu /></div>
              <div class="project-create-field"><span>优先级</span><ProductFilterSelect v-model="projectDraft.priority" :options="priorityOptions.slice(1)" :searchable="false" :clearable="false" :disabled="saving.value || priorityOptions.length < 2" :clear-value="defaults.project.priority || ''" aria-label="选择项目优先级" control-height="35px" teleport-menu /></div>
              <label class="project-create-field" :class="{ 'project-create-field--wide': false }"><span>客户</span><input v-model="projectDraft.customer" :disabled="saving.value" type="text" placeholder="填写客户名称" /></label>
              <div  class="project-create-field"><span>项目周期</span><ProductFilterSelect :model-value="projectDraft.cycle" :options="PROJECT_CYCLE_OPTIONS" :searchable="false" :disabled="saving.value" clear-value="" placeholder="未设置" aria-label="选择项目周期" control-height="35px" teleport-menu @update:model-value="changeProjectCycle" /></div>
            </div>
          </section>

          <section class="project-create-card">
            <header class="project-create-card-head">
              <div><h3>所属产品</h3><p>{{ projectProductHint }}</p></div>
            </header>

            <ProjectProductsPicker  :products="projectDraft.products" :disabled="saving.value" :readonly="false" label="项目产品" @change="projectDraft.products = $event" />

            <p v-if="requirementScope && projectDraft.products.length && !projectProductScopeValid" role="alert">至少需要一个有效产品属于当前软件需求范围</p>
          </section>

          <section class="project-create-card">
            <header class="project-create-card-head"><h3>执行安排</h3></header>
            <div class="project-create-grid">
              <div class="project-create-field project-create-field--wide"><span>负责人</span><ProductFilterSelect :model-value="employeeSelectValue(projectDraft.ownerUserId, projectDraft.owner)" :options="projectOwnerOptions" :disabled="saving.value" clear-value="" placeholder="待补充" search-placeholder="搜索姓名、工号或部门" aria-label="选择项目负责人" control-height="35px" teleport-menu @change="changeProjectOwner" /></div>
              <div class="project-create-field"><span>开始日期</span><ProductDatePicker v-model="projectDraft.start" :disabled="saving.value" aria-label="选择项目开始日期" control-height="35px" /></div>
              <div class="project-create-field"><span>截止日期</span><ProductDatePicker :model-value="projectDraft.due" :disabled="saving.value" aria-label="选择项目截止日期" control-height="35px" @change="changeProjectDue" /></div>
            </div>
          </section>

          <section class="project-create-card">
            <header class="project-create-card-head"><h3>项目说明</h3></header>
            <label class="project-create-field project-create-field--wide"><span>项目说明</span><textarea v-model="projectDraft.summary" :disabled="saving.value" rows="4" placeholder="记录项目范围、目标和关键依赖" /></label>
          </section>
        </div>

        <footer class="project-create-foot">
          <button type="button" class="project-create-button" :disabled="saving.value" @click="requestClose">取消</button>
          <button type="button" class="project-create-button project-create-button--primary" :disabled="saving.value || !projectDraftValid" @click="submitProject"><Plus :size="15" />创建项目</button>
        </footer>
      </section>
      </div>
    </DevManagementLayerTransition>
  </Teleport>

  <UnsavedChangesDialog
    :open="exitDialogOpen.value"
    title="创建项目前确认"
    message="新增项目表单中有未提交的内容。可以创建项目、放弃草稿或继续填写。"
    cancel-text="继续填写"
    discard-text="放弃创建"
    confirm-text="创建项目"
    confirm-tone="primary"
    :confirm-disabled="!projectDraftValid"
    :busy="saving.value"
    :z-index="2300"
    @cancel="continueCreating"
    @discard="discardCreation"
    @confirm="submitProject"
  />
</template>

<style scoped>
.project-create-layer {
  position: fixed;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow-y: auto;
  background: rgb(15 23 42 / 28%);
  padding: 68px 16px 24px;
}

.project-create-modal {
  display: flex;
  width: min(680px, calc(var(--platform-layout-width, 100vw) - 32px));
  max-height: calc(100dvh - 92px);
  flex-direction: column;
  overflow: hidden;
  border: 1px solid #dbe5ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 22px 60px rgb(15 23 42 / 22%);
}

.project-create-head {
  display: flex;
  min-height: 76px;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid #e2e8f0;
  padding: 16px 20px;
}

.project-create-head h2 { margin: 3px 0 0; color: #0f172a; font-size: 18px; font-weight: 800; line-height: 24px; }
.project-create-icon-button { display: inline-flex; width: 32px; height: 32px; align-items: center; justify-content: center; border: 1px solid transparent; border-radius: 6px; background: transparent; color: #64748b; cursor: pointer; }
.project-create-icon-button:hover:not(:disabled) { border-color: #dbe5ef; background: #f8fafc; color: #0f172a; }
.project-create-icon-button:disabled { cursor: not-allowed; opacity: .55; }

.project-create-body { display: flex; min-height: 0; flex: 1; flex-direction: column; gap: 12px; overflow-y: auto; background: #f4f7fa; padding: 20px; }
.project-create-card { display: grid; gap: 13px; border: 1px solid #dbe5ef; border-radius: 8px; background: #fff; padding: 14px; box-shadow: 0 1px 2px rgb(15 23 42 / 4%); }
.project-create-card-head { display: flex; min-height: 24px; align-items: center; border-bottom: 1px solid #eef2f7; padding-bottom: 9px; }
.project-create-card-head h3 { margin: 0; color: #334155; font-size: 13px; font-weight: 800; line-height: 20px; }
.project-create-card-head p { margin: 2px 0 0; color: #718096; font-size: 10px; line-height: 16px; overflow-wrap: anywhere; }
.project-create-api-error { border: 1px solid #fecaca; border-radius: 6px; background: #fff7f7; padding: 8px 10px; color: #b42318; font-size: 11px; line-height: 17px; }
.project-create-type-hint { grid-column: 1 / -1; margin: 0; color: #64748b; font-size: 12px; line-height: 18px; overflow-wrap: anywhere; }
.project-create-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px 12px; }
.project-create-field { display: flex; min-width: 0; flex-direction: column; gap: 6px; }
.project-create-field--wide { width: 100%; grid-column: 1 / -1; }
.project-create-field > span { color: #475569; font-size: 11px; font-weight: 750; }
.project-create-field em { color: #dc2626; font-style: normal; }
.project-create-field input,
.project-create-field textarea { width: 100%; border: 1px solid #dbe5ef; border-radius: 6px; outline: 0; background: #fff; padding: 8px 10px; color: #334155; font-size: 12px; font-weight: 600; }
.project-create-field input { height: 35px; }
.project-create-field textarea { resize: vertical; line-height: 19px; }
.project-create-field input:focus,
.project-create-field textarea:focus { border-color: #246bfe; box-shadow: 0 0 0 3px rgb(36 107 254 / 12%); }
.project-create-field input:disabled,
.project-create-field textarea:disabled { background: #f1f5f9; color: #94a3b8; cursor: not-allowed; }

.project-create-foot { display: flex; min-height: 66px; flex-shrink: 0; align-items: center; justify-content: flex-end; gap: 8px; border-top: 1px solid #e2e8f0; background: #fbfdff; padding: 12px 20px; }
.project-create-button { display: inline-flex; min-height: 33px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #c7d2dc; border-radius: 6px; background: #fff; padding: 0 12px; color: #425064; cursor: pointer; font-size: 12px; font-weight: 700; }
.project-create-button:hover:not(:disabled) { border-color: #93c5fd; background: #f8fbff; color: #1d4ed8; }
.project-create-button--primary { border-color: #246bfe; background: #246bfe; color: #fff; }
.project-create-button--primary:hover:not(:disabled) { border-color: #174ed9; background: #174ed9; color: #fff; }
.project-create-button:disabled { cursor: not-allowed; opacity: .55; }
</style>
