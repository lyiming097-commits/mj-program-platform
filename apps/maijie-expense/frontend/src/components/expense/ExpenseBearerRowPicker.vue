<script setup>
import { computed, nextTick, onMounted, ref, useId, useTemplateRef } from "vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";

const props = defineProps({
  departments: { type: Array, required: true },
  employees: { type: Array, required: true },
  selectedPeople: { type: Array, default: () => [] },
  initialDepartmentId: { type: String, default: "" },
  disabled: Boolean,
});
const emit = defineEmits(["select", "done"]);
const departmentId = ref(props.initialDepartmentId);
const namesId = useId();
const departmentPicker = useTemplateRef("departmentPicker");
const employeePicker = useTemplateRef("employeePicker");
const allowedDepartments = computed(() => new Map(props.departments.filter(row => row.expenseEnabled !== false).map(row => [row.id, row])));
const department = computed(() => allowedDepartments.value.get(departmentId.value));
const allowedEmployees = computed(() => props.employees.filter(person => allowedDepartments.value.has(person.departmentId)));
const departmentEmployees = computed(() => allowedEmployees.value.filter(person => person.departmentId === departmentId.value));
const selected = computed(() => props.selectedPeople.filter(person => person.departmentId === departmentId.value));
const selectedIds = computed(() => selected.value.map(person => person.id));
const selectedNames = computed(() => selected.value.map(person => person.name).join("、"));

function personOption(person) {
  return { value: person.id, label: person.name, description: person.id };
}

function matchesPerson(person, q) {
  const team = allowedDepartments.value.get(person.departmentId);
  return matchesDirectorySearchKeyword(q, { names: [person.name, team.name], ids: [person.id, team.id],
    pinyin: [person.pinyin, team.pinyin], pinyinInitials: [person.pinyinInitials, team.pinyinInitials] });
}

function search({ q }) {
  const teams = [...allowedDepartments.value.values()].filter(team => matchesDirectorySearchKeyword(q, {
    names: [team.name, team.path], ids: [team.id], pinyin: [team.pinyin], pinyinInitials: [team.pinyinInitials],
  })).map(team => ({ value: `department:${team.id}`, label: team.name, description: "部门 · 查看人员" }));
  const people = q.trim() ? allowedEmployees.value.filter(person => matchesDirectorySearchKeyword(q, {
    names: [person.name], ids: [person.id], pinyin: [person.pinyin], pinyinInitials: [person.pinyinInitials],
  })).map(person => ({ value: `person:${person.id}`, label: person.name,
    description: `${allowedDepartments.value.get(person.departmentId).name} · 员工` })) : [];
  return { items: [...teams, ...people], hasMore: false };
}

function searchDepartment({ q }) {
  const historical = selected.value.filter(person => !departmentEmployees.value.some(row => row.id === person.id));
  return { items: [...departmentEmployees.value, ...historical].filter(person => matchesPerson(person, q)).map(personOption), hasMore: false };
}

function focusDepartment() {
  departmentPicker.value?.$el.querySelector('[role="combobox"]')?.focus({ preventScroll: true });
}

onMounted(() => departmentId.value ? employeePicker.value?.openMenu() : focusDepartment());

async function openDepartment(id) {
  if (props.disabled || !allowedDepartments.value.has(id)) return;
  departmentId.value = id;
  await nextTick();
  await employeePicker.value?.openMenu();
}

async function backToDepartments() {
  departmentId.value = "";
  await nextTick();
  focusDepartment();
}

function chooseDepartment(value) {
  if (props.disabled) return;
  if (value.startsWith("department:")) {
    void openDepartment(value.slice("department:".length));
  } else {
    const person = allowedEmployees.value.find(person => `person:${person.id}` === value);
    if (!person) return;
    const ids = props.selectedPeople.filter(row => row.departmentId === person.departmentId).map(row => row.id);
    emit("select", { departmentId: person.departmentId, ids: [...new Set([...ids, person.id])] });
    void openDepartment(person.departmentId);
  }
}
function choosePeople(ids) {
  if (props.disabled || !department.value) return;
  if (ids.some(id => !departmentEmployees.value.some(person => person.id === id) && !selectedIds.value.includes(id))) return;
  emit("select", { departmentId: departmentId.value, ids });
}
</script>

<template>
  <div class="space-y-2">
    <p v-if="department" class="text-xs text-slate-600">{{ department.name }} · 可连续勾选多位承担人</p>
    <div class="flex min-w-0 items-center gap-2">
    <PlatformTableFilterMenu v-if="!departmentId" ref="departmentPicker" class="min-w-0 flex-1"
      :fetch-options="search" aria-label="选择承担部门" placeholder="选择部门"
      searchable commit-on-select size="filter" menu-width="320" :menu-z-index="205" :clearable="false"
      :disabled="disabled" search-placeholder="搜索部门、姓名、ID 或拼音"
      empty-text="未找到匹配的部门或员工" @update:model-value="chooseDepartment" />
    <div v-else class="expense-bearer-picker-selection min-w-0 flex-1">
    <PlatformTableFilterMenu ref="employeePicker" :model-value="selectedIds"
      :class="{ 'expense-bearer-picker-with-names': selectedNames }" :aria-describedby="selectedNames ? namesId : undefined"
      :fetch-options="searchDepartment" :fetch-key="departmentId" aria-label="选择费用承担人" :placeholder="`${department?.name || ''} · 选择员工`"
      multiple searchable commit-on-select size="filter" menu-width="320" :menu-z-index="205" :clearable="false"
      :disabled="disabled" search-placeholder="搜索本部门员工姓名、ID 或拼音"
      empty-text="当前部门暂无可选人员" @update:model-value="choosePeople">
      <template #footer>
        <div class="flex items-center justify-between">
        <button type="button" class="expense-bearer-picker-action px-2 py-1 text-xs text-blue-700" :disabled="disabled" @click="backToDepartments">返回部门</button>
        <button type="button" class="expense-bearer-picker-action px-2 py-1 text-xs text-blue-700" :disabled="disabled" @click="emit('done')">完成选择</button>
        </div>
      </template>
    </PlatformTableFilterMenu>
    <span v-if="selectedNames" :id="namesId" class="expense-bearer-picker-names">{{ selectedNames }}</span>
    </div>
    <button v-if="departmentId && !employeePicker?.open" type="button" class="expense-bearer-picker-action shrink-0 text-xs text-blue-700"
      :disabled="disabled" @click="backToDepartments">返回部门</button>
    <button v-if="!employeePicker?.open" type="button" class="expense-bearer-picker-action shrink-0 text-xs text-slate-600" :disabled="disabled" @click="emit('done')">完成选择</button>
    </div>
  </div>
</template>

<style scoped>
.expense-bearer-picker-selection { display: grid; }
.expense-bearer-picker-selection > * { grid-area: 1 / 1; }
.expense-bearer-picker-with-names { height: auto; }
.expense-bearer-picker-with-names :deep(.platform-picker-trigger) { align-self: stretch; height: auto; color: transparent; }
.expense-bearer-picker-names { align-self: center; z-index: 1; min-width: 0; margin-inline: 10px 34px; padding-block: 6px; pointer-events: none; font-size: var(--text-xs); line-height: var(--text-xs--line-height); overflow-wrap: anywhere; }
@media (min-width: 768px) {
  .expense-bearer-picker-action { font-size: var(--text-xs); line-height: var(--text-xs--line-height); }
}
</style>
