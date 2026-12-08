<script setup>
import { computed, nextTick, shallowRef, useTemplateRef, watch } from "vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import { apiGet } from "@/api";
import { projectBearers, selectEngineeringProject } from "@/utils/projectSettings";
import { EXPENSE_ATTRIBUTION_OPTIONS, departmentExpenseLabel, expenseAttributionLabel } from "@/utils/expenseAttribution";

const props = defineProps({
  fieldId: { type: String, required: true },
  label: { type: String, default: "费用归属" },
  showRequiredErrors: Boolean,
  projectSearchKey: { type: String, default: "" },
  applicantDepartment: { type: String, default: "" },
  departmentManager: { type: String, default: "" },
  readonly: Boolean,
  compact: Boolean,
  combineSelection: Boolean,
  disabled: Boolean,
  wrapLabel: Boolean,
  projectOnly: Boolean,
  menuZIndex: { type: Number, default: undefined },
});
const item = defineModel({ type: Object, required: true });
const projects = new Map();
const attributionPicker = useTemplateRef("attributionPicker");
const projectPicker = useTemplateRef("projectPicker");
const editingProject = shallowRef(false);
const combined = computed(() => !props.projectOnly && (props.compact || props.combineSelection));
const attribution = computed(() => item.value.expenseAttribution || "");
const isProject = computed(() => attribution.value === "project");
const projectDisabled = computed(() => props.disabled || !isProject.value);
const showProjectPicker = computed(() => isProject.value && (!combined.value || !item.value.projectId || editingProject.value));
function focusAttribution() {
  attributionPicker.value?.$el.querySelector('[role="combobox"]')?.focus({ preventScroll: true });
}

watch(() => projectPicker.value?.open, async (open, wasOpen) => {
  if (!wasOpen || open !== false || !editingProject.value) return;
  editingProject.value = false;
  await nextTick();
  if (document.activeElement === document.body) focusAttribution();
});
const projectPlaceholder = computed(() => isProject.value ? "请选择工程项目" : "请先选择项目费用");
const projectMissing = computed(() => isProject.value && props.showRequiredErrors && !item.value.projectId);
const attributionOptions = computed(() => EXPENSE_ATTRIBUTION_OPTIONS.map(option => ({
  ...option,
  label: option.value === "department"
    ? combined.value ? departmentExpenseLabel(props.applicantDepartment, props.departmentManager)
      : [option.label, props.applicantDepartment || "未分配部门"].join(" · ")
    : option.label,
  description: combined.value && option.value === "project" && item.value.projectId ? "更换工程项目" : undefined,
})));
const selectedLabel = computed(() => combined.value && isProject.value
  ? expenseAttributionLabel(item.value)
  : attributionOptions.value.find(option => option.value === attribution.value)?.label || "");
async function fetchProjects({ q = "", page = 1, pageSize = 50 }) {
  const params = new URLSearchParams({ q, page: String(page), pageSize: String(pageSize) });
  let payload;
  try { payload = await apiGet(`/api/maijie-expense/projects?${params}`); }
  catch (reason) { if (reason?.status === 404) throw new Error("工程项目服务尚未启用，请更新服务后重试"); throw reason; }
  if (!Array.isArray(payload.items)) throw new Error("项目列表暂时无法加载，请重试");
  const items = payload.items.filter(project => project.id && project.name && !project.deleted && !project.deletedAt).map(project => {
    const option = { value: String(project.id), label: String(project.name), description: [project.year, project.bearerName].filter(Boolean).join(" · ") };
    projects.set(option.value, { id: String(project.id), name: String(project.name), bearers: projectBearers(project) });
    return option;
  });
  return {
    items: items.length || page > 1 ? items : [{ value: "project-empty", label: "暂无已转换的工程项目，请联系报销管理员", disabled: true }],
    total: payload.total,
    hasMore: Boolean(payload.hasNext),
  };
}
async function selectProject(value) {
  if (props.readonly || projectDisabled.value) return;
  if (!value) {
    item.value = selectEngineeringProject(item.value, null);
    return;
  }
  const project = projects.get(String(value));
  if (!project) return;
  item.value = { ...selectEngineeringProject(item.value, project), expenseAttribution: "project" };
  if (combined.value) {
    editingProject.value = false;
    await nextTick();
    focusAttribution();
  }
}
async function clearProject() {
  await selectProject("");
  await projectPicker.value?.closeMenu({ restoreFocus: true });
}

function selectAttribution(value) {
  if (props.readonly || props.disabled || !EXPENSE_ATTRIBUTION_OPTIONS.some(option => option.value === value)) return;
  if (value !== attribution.value) item.value = { ...selectEngineeringProject(item.value, null), expenseAttribution: value };
  if (combined.value && value === "project") {
    editingProject.value = true;
    requestAnimationFrame(() => {
      projectPicker.value?.$el.querySelector('[role="combobox"]')?.focus({ preventScroll: true });
    });
  }
}
</script>

<template>
  <div class="expense-attribution-fields" :class="{ 'is-project': !projectOnly && showProjectPicker, 'is-compact': compact, 'expense-finance-wrap': wrapLabel }">
    <div v-if="!projectOnly" class="expense-field expense-attribution-choice">
      <label :class="{ 'sr-only': compact }" :for="`${fieldId}-attribution`">{{ label }}</label>
      <input v-if="readonly" :id="`${fieldId}-attribution`" class="expense-input" :value="selectedLabel || '未填写'" :title="selectedLabel" readonly />
      <PlatformTableFilterMenu v-else ref="attributionPicker" :menu-z-index="menuZIndex" :disabled="disabled" :input-id="`${fieldId}-attribution`" :selected-label="selectedLabel" :model-value="attribution" :options="attributionOptions" :searchable="false" :aria-label="label" :placeholder="`请选择${label}`" :size="compact ? 'compact' : 'field'" mode="search" commit-on-select :clearable="false" :aria-describedby="attribution === 'department' ? `${fieldId}-attribution-hint` : undefined" @update:model-value="selectAttribution" />
      <small :class="{ 'sr-only': compact }" v-if="!readonly && attribution === 'department'" :id="`${fieldId}-attribution-hint`">部门自动使用申报人所在部门，不可修改</small>
    </div>
    <div v-if="showProjectPicker || projectOnly" class="expense-field">
      <label :class="{ 'sr-only': compact }" :for="`${fieldId}-project`"><i v-if="!readonly && isProject">*</i> {{ label }}</label>
      <input v-if="readonly" :id="`${fieldId}-project`" class="expense-input" :value="item.projectName || ''" :title="item.projectName" placeholder="未填写" readonly />
      <PlatformTableFilterMenu v-else ref="projectPicker" :disabled="projectDisabled" :input-id="`${fieldId}-project`" :model-value="isProject ? item.projectId || '' : ''" :selected-label="isProject ? item.projectName || '' : ''" :fetch-options="fetchProjects" :fetch-key="projectSearchKey" :aria-label="label" :menu-z-index="menuZIndex" :data-expense-picker-label="wrapLabel ? item.projectName || projectPlaceholder : undefined" :placeholder="projectPlaceholder" search-placeholder="搜索项目名称、编号或年份" empty-text="暂无已转换的工程项目" :size="compact ? 'compact' : 'field'" mode="search" searchable commit-on-select :required="isProject" :invalid="projectMissing" :aria-describedby="`${fieldId}-project-hint`" :clearable="!projectOnly" :clear-button-label="`清空${label}`" @update:model-value="selectProject">
        <template v-if="projectOnly && isProject && item.projectId" #footer>
          <div class="flex justify-end px-1">
            <button type="button" class="rounded px-1.5 py-1 text-blue-700 hover:bg-blue-50" :disabled="disabled" @click="clearProject">清空工程项目</button>
          </div>
        </template>
      </PlatformTableFilterMenu>
      <small :class="{ 'sr-only': compact && !projectMissing }" v-if="!readonly" :id="`${fieldId}-project-hint`" :role="projectMissing ? 'alert' : undefined">{{ projectMissing ? '请选择项目名称' : isProject ? '从项目设置中已转换的工程项目中选择' : '请先选择项目费用' }}</small>
    </div>
  </div>
</template>

<style scoped>
.expense-attribution-fields { min-width: 0; display: grid; gap: 12px; align-items: start; }
.expense-attribution-fields.is-project { grid-column: 1 / -1; }
.expense-field { min-width: 0; }
@container (min-width: 540px) { .expense-attribution-fields.is-project { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.expense-field small[role="alert"] { color: var(--color-rose-600); }
.expense-field > label i { color: var(--color-rose-600); font-style: normal; }
.expense-field :deep(.platform-picker-control) { --mj-control-height: 40px; font-weight: 500; }
.expense-attribution-fields.is-compact { display: flex; flex-direction: column; gap: 4px; }
.is-compact .expense-field { width: 100%; }
.is-compact :deep(.platform-picker-control) { --mj-filter-compact-height: 30px; font-size: 12px; }
@media (min-width: 768px) {
  .is-compact .expense-attribution-choice :deep(.platform-picker-control) { height: auto; }
  .is-compact .expense-attribution-choice :deep(button.platform-picker-trigger) { min-height: 28px; padding: 5px 4px; font-size: 12px; line-height: 1.5; white-space: normal; overflow-wrap: anywhere; text-overflow: clip; }
  .is-compact .expense-attribution-choice :deep(.platform-picker-chevron) { display: none; }
}
@media (min-width: 768px) {
  .expense-finance-wrap :deep(button.platform-picker-trigger) { white-space: normal; overflow-wrap: anywhere; text-overflow: clip; height: auto; min-height: 30px; padding-block: 5px; }
}
</style>
