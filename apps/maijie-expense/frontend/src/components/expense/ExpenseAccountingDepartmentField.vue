<script setup>
import { computed, nextTick, ref, useId, useTemplateRef, watch } from "vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { expenseOwnershipValue, expenseOwnershipLabel, selectAccountingDepartments, selectedAccountingDepartments, selectExpenseOwnership, selectExpenseOwnershipPeople } from "@/utils/accountingDepartment";

const item = defineModel({ type: Object, required: true });
const props = defineProps({
  label: { type: String, default: "费用归属" }, disabled: Boolean, readonly: Boolean,
  defaultBearer: Object, required: Boolean, showRequiredErrors: Boolean, menuZIndex: { type: Number, default: 205 },
  size: { type: String, default: "filter" }, selectDepartments: Boolean, selectPeople: Boolean, stackedDepartments: Boolean, hideSummary: Boolean,
  departments: { type: Array, default: () => [] }, employees: { type: Array, default: () => [] },
});
const emit = defineEmits(["open-change"]);
const options = [{ value: "department", label: "部门费用" }, { value: "project", label: "项目费用" }];
const combinedOwnership = computed(() => props.selectDepartments && props.selectPeople);
const hintId = useId();
const departmentDescriptionId = useId();
const selection = computed(() => expenseOwnershipValue(item.value));
const selectedDepartments = computed(() => selectedAccountingDepartments(item.value, props.employees));
const availableDepartments = computed(() => props.departments.filter(row => row.expenseEnabled !== false));
const selectedIds = computed(() => selectedDepartments.value.map(row => row.id));
const selectedPeople = computed(() => item.value.accountingDepartment?.bearers || []);
const selectedPersonIds = computed(() => selectedPeople.value.map(person => person.id));
const selectedNames = computed(() => selectedDepartments.value.map(row => row.name || row.id).join("\n"));
const peoplePicker = useTemplateRef("peoplePicker");
const ownershipLevel = ref("category");
const peopleDepartmentId = ref("");
const peopleMenuOpen = computed(() => Boolean(peoplePicker.value?.open));
let switchingOwnershipLevel = false;
const departmentOptions = computed(() => {
  const available = new Map(availableDepartments.value.map(row => [row.id, row]));
  const historical = selectedDepartments.value.filter(row => !available.has(row.id));
  return [...available.values(), ...historical].map(row => ({
    value: row.id, label: row.name || row.id, description: row.path === row.name ? "" : row.path,
    searchText: row.path, pinyin: row.pinyin, pinyinInitials: row.pinyinInitials,
  }));
});
const peopleOptions = computed(() => {
  const teams = new Map(availableDepartments.value.map(row => [row.id, row]));
  const available = props.employees.filter(person => teams.has(person.departmentId));
  return [...available.map(person => {
    const team = teams.get(person.departmentId);
    return { value: person.id, label: person.name, description: team.name, searchText: `${team.name} ${team.id} ${person.id}`,
      pinyin: [person.pinyin, team.pinyin].filter(Boolean).join(" "),
      pinyinInitials: [person.pinyinInitials, team.pinyinInitials].filter(Boolean).join(" ") };
  }), ...selectedPeople.value.filter(person => !available.some(employee => employee.id === person.id))
    .map(person => ({ value: person.id, label: person.name, description: `${person.departmentName || ''} · 历史承担人` }))];
});
const peopleDepartment = computed(() => departmentOptions.value.find(row => row.value === peopleDepartmentId.value));
const departmentPeopleOptions = computed(() => {
  const ids = new Set(props.employees.filter(person => person.departmentId === peopleDepartmentId.value).map(person => person.id));
  for (const person of selectedPeople.value) {
    if (!props.employees.some(employee => employee.id === person.id) && person.departmentId === peopleDepartmentId.value) ids.add(person.id);
  }
  return peopleOptions.value.filter(person => ids.has(person.value));
});
const displayedDepartments = computed(() => props.selectPeople && peopleMenuOpen.value
  ? peopleDepartment.value ? `${peopleDepartment.value.label} · 选择员工` : ""
  : selection.value === "project" ? "项目费用"
    : combinedOwnership.value && selectedNames.value
      ? props.stackedDepartments ? selectedNames.value : `部门费用 / ${selectedNames.value.replaceAll("\n", "、")}`
      : selectedNames.value);
const missing = computed(() => props.showRequiredErrors && !props.readonly && !selection.value);
const departmentsMissing = computed(() => props.showRequiredErrors && props.required && selection.value === "department" && !selectedIds.value.length);

function searchPeople({ q }) {
  if (!q.trim()) return { items: [], hasMore: false };
  const teams = new Map(availableDepartments.value.map(team => [team.id, team]));
  return { items: props.employees.filter(person => teams.has(person.departmentId) && matchesDirectorySearchKeyword(q, {
    names: [person.name], ids: [person.id], pinyin: [person.pinyin], pinyinInitials: [person.pinyinInitials],
  })).map(person => ({ value: `person:${person.id}`, label: person.name,
    description: `${teams.get(person.departmentId).name} · 员工` })), hasMore: false };
}

function changeDepartments(ids) {
  const directory = new Map([...selectedDepartments.value, ...availableDepartments.value].map(row => [row.id, row]));
  selectAccountingDepartments(item.value, ids.map(id => directory.get(id)).filter(Boolean), props.defaultBearer, props.employees);
}

watch(peopleMenuOpen, open => {
  emit("open-change", open);
  if (!open && !switchingOwnershipLevel) {
    ownershipLevel.value = "category";
    peopleDepartmentId.value = "";
  }
});

async function showOwnershipLevel(level, id = "") {
  if (props.disabled || (id && !departmentOptions.value.some(row => row.value === id))) return;
  switchingOwnershipLevel = true;
  try {
    // Let the single-select menu finish closing before changing its level.
    await nextTick();
    await peoplePicker.value?.closeMenu({ apply: ownershipLevel.value === "people", restoreFocus: true });
    ownershipLevel.value = level;
    peopleDepartmentId.value = id;
    await nextTick();
    await peoplePicker.value?.openMenu();
    if (level !== "people") peoplePicker.value?.$el?.querySelector('[role="combobox"]')?.focus({ preventScroll: true });
  } finally {
    switchingOwnershipLevel = false;
  }
}

function changePeople(value) {
  if (props.disabled) return;
  if (peopleDepartmentId.value) {
    // Keep a project selection until employees are actually confirmed. Merely
    // browsing departments or cancelling their menu must preserve the project.
    if (selection.value !== "department" && value.length) selectExpenseOwnership(item.value, "department");
    selectExpenseOwnershipPeople(item.value, value, props.departments, props.employees);
  } else if (ownershipLevel.value === "category") {
    if (value === "project") selectExpenseOwnership(item.value, "project");
    else if (value === "department") void showOwnershipLevel("department");
  } else if (value.startsWith("person:")) {
    const person = props.employees.find(person => `person:${person.id}` === value
      && availableDepartments.value.some(team => team.id === person.departmentId));
    if (!person) return;
    if (selection.value !== "department") selectExpenseOwnership(item.value, "department");
    selectExpenseOwnershipPeople(item.value, [...new Set([...selectedPersonIds.value, person.id])], props.departments, props.employees);
    void showOwnershipLevel("people", person.departmentId);
  } else void showOwnershipLevel("people", value);
}
</script>

<template>
  <div class="expense-accounting-department min-w-0">
    <span v-if="readonly" class="block whitespace-pre-line wrap-anywhere">{{ expenseOwnershipLabel(item, employees) || '未填写' }}</span>
    <PlatformTableFilterMenu v-else-if="!combinedOwnership" :model-value="selection" :options="options" :aria-label="label"
      placeholder="未填写" :size="size" mode="search" commit-on-select :clearable="false"
      :disabled="disabled" :required="required" :invalid="missing" :aria-describedby="missing ? hintId : undefined"
      :menu-z-index="menuZIndex" @update:model-value="selectExpenseOwnership(item, $event, selectPeople ? null : defaultBearer)" />
    <template v-if="!readonly && selectDepartments && (combinedOwnership || selection === 'department')">
      <div class="expense-department-selection" :class="{ 'mt-1': !combinedOwnership }">
        <PlatformTableFilterMenu v-if="selectPeople" :key="`${ownershipLevel}:${peopleDepartmentId}`" ref="peoplePicker"
          :class="{ 'expense-department-selection-with-names': displayedDepartments && !hideSummary, 'expense-department-selection-hidden': hideSummary && !peopleMenuOpen }"
          :model-value="peopleDepartmentId ? selectedPersonIds : ownershipLevel === 'category' ? selection : ''"
          :options="peopleDepartmentId ? departmentPeopleOptions : ownershipLevel === 'department' ? departmentOptions : options"
          :fetch-options="ownershipLevel === 'department' ? searchPeople : null"
          :aria-label="peopleDepartmentId ? '选择费用归属人员' : ownershipLevel === 'department' ? '选择费用归属部门' : '选择费用归属'"
          :aria-describedby="missing ? hintId : displayedDepartments || departmentsMissing ? departmentDescriptionId : undefined"
          :placeholder="peopleDepartmentId ? `${peopleDepartment?.label || ''} · 选择员工` : ownershipLevel === 'department' ? '请选择具体部门' : '请选择费用类型'"
          :size="size" :multiple="Boolean(peopleDepartmentId)" searchable :commit-on-select="!peopleDepartmentId" :clearable="false"
          :search-placeholder="peopleDepartmentId ? '搜索本部门员工姓名、ID 或拼音' : ownershipLevel === 'department' ? '搜索部门、姓名、ID 或拼音' : '搜索费用类型'"
          :empty-text="peopleDepartmentId ? '当前部门暂无匹配的可选员工' : ownershipLevel === 'department' ? '暂无匹配的部门或员工' : '暂无匹配的费用类型'"
          :disabled="disabled" :required="required" :invalid="missing || departmentsMissing" :menu-z-index="menuZIndex"
          @update:model-value="changePeople">
          <template v-if="ownershipLevel !== 'category'" #footer>
            <button type="button" class="px-2 py-1 text-xs text-blue-700" :disabled="disabled"
              @click="showOwnershipLevel(peopleDepartmentId ? 'department' : 'category')">{{ peopleDepartmentId ? '返回部门' : '返回费用类型' }}</button>
          </template>
        </PlatformTableFilterMenu>
        <PlatformTableFilterMenu v-else :class="{ 'expense-department-selection-with-names': selectedNames }"
          :model-value="selectedIds" :options="departmentOptions" :aria-label="label + '部门'"
          :aria-describedby="selectedNames || departmentsMissing ? departmentDescriptionId : undefined"
          placeholder="请选择归属部门" :size="size" multiple searchable :clearable="false"
          :disabled="disabled" :required="required" :invalid="departmentsMissing" :menu-z-index="menuZIndex"
          @update:model-value="changeDepartments" />
        <span v-if="displayedDepartments" :id="departmentDescriptionId" :class="hideSummary ? 'sr-only' : 'expense-department-selection-names'">{{ displayedDepartments }}</span>
      </div>
      <small v-if="departmentsMissing" :id="departmentDescriptionId" class="block text-xs text-rose-600" role="alert">请选择归属部门</small>
    </template>
    <small v-if="missing" :id="hintId" class="block text-xs text-rose-600" role="alert">请选择费用归属</small>
  </div>
</template>

<style scoped>
.expense-department-selection {
  display: grid;
  min-width: 0;
}
.expense-department-selection > * {
  grid-area: 1 / 1;
}
.expense-department-selection-with-names {
  height: auto;
}
.expense-department-selection-with-names :deep(.platform-picker-trigger) {
  align-self: stretch;
  height: auto;
  color: transparent;
}
.expense-department-selection-hidden :deep(.platform-picker-trigger) {
  color: transparent;
}
.expense-department-selection-names {
  align-self: center;
  z-index: 1;
  min-width: 0;
  margin-inline: 10px 34px;
  padding-block: 6px;
  pointer-events: none;
  font-size: 13px;
  line-height: 1.45;
  overflow-wrap: anywhere;
  white-space: pre-line;
}
</style>
