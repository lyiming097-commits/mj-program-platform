<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId } from "vue";
import { Plus, X } from "@lucide/vue";
import PlatformTableFilterMenu from "@platform-ui/PlatformTableFilterMenu.vue";
import PlatformPickerFrame from "@platform-ui/PlatformPickerFrame.vue";
import ExpenseBearerRowPicker from "./ExpenseBearerRowPicker.vue";
import { defaultSingleExpenseBearer, selectedAccountingDepartments, selectAccountingDepartments, selectDepartmentBearers } from "@/utils/accountingDepartment";

const item = defineModel({ type: Object, required: true });
const props = defineProps({ employees: Array, departments: Array, disabled: Boolean, pickerDisabled: Boolean,
  invalid: Boolean, errorId: String, hideAmounts: Boolean });
const id = useId();
const desktopMedia = window.matchMedia("(min-width: 768px)");
const desktop = ref(desktopMedia.matches);
const updateDesktop = () => { desktop.value = desktopMedia.matches; };
desktopMedia.addEventListener("change", updateDesktop);
onBeforeUnmount(() => desktopMedia.removeEventListener("change", updateDesktop));
const addButton = ref(null);
const adding = ref(false);
const pickerDepartmentId = ref("");
const pickerSequence = ref(0);
const people = computed(() => item.value.accountingDepartment?.bearers || []);
const teams = computed(() => selectedAccountingDepartments(item.value, props.employees));
const employeeById = computed(() => new Map(props.employees.map(person => [person.id, person])));
const teamId = person => employeeById.value.get(person.id)?.departmentId || person.departmentId || item.value.accountingDepartment?.id;
const groups = computed(() => teams.value.map(team => ({ ...team, people: people.value.filter(person => teamId(person) === team.id) })));
const outside = computed(() => people.value.filter(person => !teams.value.some(team => team.id === teamId(person))));
const departmentOptions = computed(() => {
  const available = props.departments.filter(team => team.expenseEnabled !== false);
  return [...available, ...teams.value.filter(team => !available.some(row => row.id === team.id))].map(team => ({
    value: team.id, label: team.name, description: team.path === team.name ? "" : team.path,
    searchText: team.path, pinyin: team.pinyin, pinyinInitials: team.pinyinInitials,
    disabled: !available.some(row => row.id === team.id),
  }));
});
const selectedPeople = computed(() => people.value.map(person => ({ ...person, departmentId: teamId(person) })));

function changeDepartments(ids) {
  if (props.pickerDisabled) return;
  const directory = new Map([...teams.value, ...props.departments.filter(team => team.expenseEnabled !== false)].map(team => [team.id, team]));
  item.value.expenseAttribution = "department";
  selectAccountingDepartments(item.value, [...new Set(ids)].map(id => directory.get(id)).filter(Boolean), null, props.employees);
}
function openPeople(departmentId = "") {
  if (props.pickerDisabled) return;
  pickerDepartmentId.value = departmentId;
  pickerSequence.value += 1;
  adding.value = true;
}
function changeDepartment(group, value) {
  if (props.pickerDisabled || !props.departments.some(team => team.id === value && team.expenseEnabled !== false)) return;
  if (value !== group.id) changeDepartments(teams.value.map(team => team.id === group.id ? value : team.id));
  openPeople(value);
}
function options(group, current) {
  const department = props.departments.find(row => row.id === group.id && row.expenseEnabled !== false);
  const rows = department ? props.employees.filter(person => person.departmentId === group.id).map(person => ({
    value: person.id, label: person.name, description: group.name, searchText: `${group.name} ${group.id} ${person.id}`,
    pinyin: [person.pinyin, department.pinyin].filter(Boolean).join(" "),
    pinyinInitials: [person.pinyinInitials, department.pinyinInitials].filter(Boolean).join(" "),
    disabled: people.value.some(row => row.id === person.id && row.id !== current?.id),
  })) : [];
  return [...rows, ...group.people.filter(person => !rows.some(row => row.value === person.id))
    .map(person => ({ value: person.id, label: person.name, description: "历史承担人" }))];
}
function choose(group, current, value) {
  if (props.pickerDisabled || value && people.value.some(row => row.id === value && row.id !== current?.id)) return;
  const ids = group.people.filter(person => person.id !== current?.id).map(person => person.id);
  if (value) ids.push(value);
  selectDepartmentBearers(item.value, group.id, ids, props.departments, props.employees);
}
function selectPeople({ departmentId, ids }) {
  if (props.pickerDisabled) return;
  const team = props.departments.find(row => row.id === departmentId && row.expenseEnabled !== false);
  if (!team || ids.some(id => employeeById.value.get(id)?.departmentId !== team.id
    && !people.value.some(person => person.id === id && teamId(person) === team.id))) return;
  if (!ids.length && !teams.value.some(row => row.id === team.id)) return;
  if (!teams.value.some(row => row.id === team.id)) changeDepartments([...teams.value.map(row => row.id), team.id]);
  selectDepartmentBearers(item.value, team.id, ids, props.departments, props.employees);
}
async function cancelAdding() {
  adding.value = false;
  await nextTick();
  addButton.value?.focus({ preventScroll: true });
}
function removeDepartment(group) {
  changeDepartments(teams.value.filter(team => team.id !== group.id).map(team => team.id));
}
function removeOutside(person) {
  if (props.disabled) return;
  const previousIds = people.value.map(row => row.id);
  item.value.accountingDepartment = { ...item.value.accountingDepartment,
    bearers: people.value.filter(row => row.id !== person.id) };
  defaultSingleExpenseBearer(item.value, previousIds);
}
</script>

<template>
  <div class="expense-department-bearer-rows">
    <p v-if="!groups.length" class="text-xs text-slate-500">暂无承担人，点击下方“新增承担人”选择。</p>
    <div v-if="groups.length" class="expense-department-bearer-heading text-xs text-slate-600" aria-hidden="true">
      <span>部门</span><span class="expense-department-bearer-person" :class="{ 'is-selection-only': hideAmounts }"><span>费用承担人</span><span v-if="!hideAmounts">承担金额（元）</span></span><span />
    </div>
    <div v-for="(group, index) in groups" :key="group.id" role="group" :aria-labelledby="`${id}-${index}`"
      data-department-row class="expense-department-bearer-row">
      <div class="min-w-0">
        <span :id="`${id}-${index}`" class="sr-only">{{ group.name }}</span>
        <PlatformTableFilterMenu :model-value="group.id" :selected-label="group.name" :options="departmentOptions"
          :aria-label="`修改${group.name}承担部门`" searchable commit-on-select :clearable="false" :size="desktop ? 'form' : 'filter'"
          menu-width="320" :menu-z-index="205" :disabled="pickerDisabled" placeholder="选择部门"
          search-placeholder="搜索部门名称、ID 或拼音" empty-text="暂无可选部门"
          @update:model-value="changeDepartment(group, $event)" />
      </div>
      <div class="min-w-0 space-y-2">
        <div v-for="person in group.people.length ? group.people : [null]" :key="person?.id || 'empty'" :data-bearer-id="person?.id || ''"
          class="expense-department-bearer-person" :class="{ 'is-selection-only': hideAmounts }">
          <PlatformTableFilterMenu :model-value="person?.id || ''" :selected-label="person?.name || ''" :options="options(group, person)"
            :aria-label="person ? `${group.name}承担人${person.name}` : `${group.name}选择费用承担人`" placeholder="选择承担人"
            searchable commit-on-select :size="desktop ? 'form' : 'filter'" menu-width="320" :menu-z-index="205"
            :clear-button-label="person ? '移除承担人' + person.name : ''" :disabled="pickerDisabled"
            :invalid="invalid && !group.people.length" :aria-describedby="invalid ? errorId : undefined"
            search-placeholder="搜索本部门姓名、部门、ID 或拼音" empty-text="本部门暂无可选人员"
            @update:model-value="choose(group, person, $event)" />
          <PlatformPickerFrame v-if="person && !hideAmounts && desktop" size="form" class="expense-department-bearer-amount" :invalid="invalid" :disabled="disabled">
            <input v-model.number="person.amount" data-bearer-amount class="platform-picker-trigger" type="number" inputmode="decimal"
              min="0" max="9999999999.99" step="0.01" :aria-label="person.name + '的承担金额'" :disabled="disabled"
              :aria-invalid="invalid || undefined" :aria-describedby="invalid ? errorId : undefined" />
          </PlatformPickerFrame>
          <input v-else-if="person && !hideAmounts" v-model.number="person.amount" data-bearer-amount class="expense-input" type="number" inputmode="decimal"
            min="0" max="9999999999.99" step="0.01" :aria-label="person.name + '的承担金额'" :disabled="disabled"
            :aria-invalid="invalid || undefined" :aria-describedby="invalid ? errorId : undefined" />
        </div>
      </div>
      <button type="button" class="expense-icon-button expense-department-bearer-remove text-slate-500"
        :aria-label="'移除' + group.name + '及全部承担人'" :title="'移除' + group.name + '及全部承担人'"
        :disabled="pickerDisabled" @click="removeDepartment(group)"><X class="size-3.5" /></button>
    </div>
    <div v-for="person in outside" :key="person.id" class="flex items-center justify-between gap-2 text-xs text-rose-600">
      <span>{{ person.name }}未归属所选部门，请重新选择。</span>
      <button type="button" :aria-label="'移除' + person.name" :disabled="disabled" @click="removeOutside(person)">移除</button>
    </div>
    <div class="expense-department-bearer-actions">
      <ExpenseBearerRowPicker v-if="adding" :key="pickerSequence" :departments="departments" :employees="employees"
        :selected-people="selectedPeople" :initial-department-id="pickerDepartmentId"
        :disabled="pickerDisabled" @select="selectPeople" @done="cancelAdding" />
      <button v-else ref="addButton" type="button" class="expense-department-bearer-add text-xs text-blue-700"
        :disabled="pickerDisabled" @click="openPeople()"><Plus class="size-3.5" aria-hidden="true" />新增承担人</button>
    </div>
  </div>
</template>

<style scoped>
.expense-department-bearer-rows { --department-width: 108px; --amount-width: 106px; --remove-width: 28px; --row-gap: 8px; }
.expense-department-bearer-heading, .expense-department-bearer-row { display: grid; grid-template-columns: var(--department-width) minmax(0, 1fr) var(--remove-width); gap: var(--row-gap); }
.expense-department-bearer-heading { padding-block: 12px 8px; }
.expense-department-bearer-row { padding-block: 12px; border-top: 1px solid var(--color-slate-200); }
.expense-department-bearer-person { display: grid; grid-template-columns: minmax(0, 1fr) var(--amount-width); gap: var(--row-gap); align-items: center; }
.expense-department-bearer-person.is-selection-only { grid-template-columns: minmax(0, 1fr); }
.expense-department-bearer-person .expense-input { min-width: 0; width: 100%; }
.expense-department-bearer-remove { width: var(--remove-width); height: 36px; }
.expense-department-bearer-actions { margin-top: var(--row-gap); }
.expense-department-bearer-add { display: inline-flex; align-items: center; gap: var(--row-gap); font-size: var(--text-xs); line-height: var(--text-xs--line-height); padding-block: var(--row-gap); }
@media (min-width: 768px) {
  .expense-department-bearer-row { font-weight: 500; }
  .expense-department-bearer-row .expense-department-bearer-person { align-items: start; }
  .expense-department-bearer-amount { --picker-tail-width: 9px; }
}
</style>
