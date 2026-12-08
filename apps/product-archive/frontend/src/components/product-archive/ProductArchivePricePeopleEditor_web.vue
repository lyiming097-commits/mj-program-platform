<script setup>
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { ChevronDown, Plus, RotateCcw, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { flattenPriceDepartments, inheritedPriceDepartmentIds, priceDepartmentTree, resolvePriceScopeMembers } from "./priceWorkflowScopes.js";
import SourcePicker from "./PricePeopleSourcePicker_web.vue";

const props = defineProps({ modelValue: { type: Object, required: true }, directory: { type: Object, default: () => ({}) }, disabled: Boolean,
  readonly: Boolean, members: { type: Array, default: () => [] }, peopleLabel: { type: String, default: "负责人" },
  pickerMode: { type: String, default: "inline" }, pickerLayer: Object, suspended: Boolean });
const emit = defineEmits(["update:modelValue", "picker-open"]);
const departmentPicker = ref(false), employeePicker = ref(false);
const dialogMode = computed(() => props.pickerMode === "dialog");
const pickerReturnFocus = shallowRef(null);
watch(() => dialogMode.value && (departmentPicker.value || employeePicker.value), open => emit("picker-open", open), { flush: "sync" });
onBeforeUnmount(() => emit("picker-open", false));
const departmentSearch = ref(""), employeeSearch = ref("");
const departmentInput = ref(null), employeeInput = ref(null);
const expanded = ref(new Set());
const tree = computed(() => priceDepartmentTree(props.directory.departments));
const departments = computed(() => flattenPriceDepartments(tree.value));
const inherited = computed(() => inheritedPriceDepartmentIds(props.modelValue, departments.value));
const effective = computed(() => props.readonly ? props.members : resolvePriceScopeMembers(props.modelValue, props.directory));
const searchMatch = (row, keyword) => matchesDirectorySearchKeyword(keyword, {
  names: [row.name, row.rawName, row.path], ids: [row.userId || row.id || row.deptId], pinyin: [row.pinyin], pinyinInitials: [row.pinyinInitials],
});
const visibleDepartments = computed(() => {
  const keyword = departmentSearch.value.trim();
  function rows(nodes, ancestorMatched = false) {
    return nodes.flatMap(row => {
      const matched = ancestorMatched || Boolean(keyword && searchMatch(row, keyword));
      const children = rows(row.children, matched);
      if (keyword && !matched && !children.length) return [];
      return [row, ...(keyword || expanded.value.has(row.id) ? children : [])];
    });
  }
  return rows(tree.value);
});
const employeeOptions = computed(() => {
  const rows = (props.directory.employees || []).filter(row => searchMatch(row, employeeSearch.value));
  if (!dialogMode.value) return rows;
  const selected = new Set(props.modelValue.employees.map(row => row.id));
  return rows.sort((a, b) => Number(selected.has(String(b.userId || b.id))) - Number(selected.has(String(a.userId || a.id)))
    || String(a.name || a.userId || a.id).localeCompare(String(b.name || b.userId || b.id), "zh-CN"));
});
function update(change) {
  if (props.disabled || props.readonly) return;
  const next = JSON.parse(JSON.stringify(props.modelValue));
  change(next); emit("update:modelValue", next);
}
function openPicker(kind, event) {
  if (props.disabled || props.readonly) return;
  if (dialogMode.value) {
    pickerReturnFocus.value = event.currentTarget;
    departmentSearch.value = ""; employeeSearch.value = "";
    if (kind === "departments") {
      const next = new Set(tree.value.map(row => row.id));
      for (const row of departments.value) {
        if (props.modelValue.departments.some(source => source.id === row.id || row.childIds.includes(source.id))) next.add(row.id);
      }
      expanded.value = next;
    }
  }
  if (kind === "departments") departmentPicker.value = !departmentPicker.value;
  else employeePicker.value = !employeePicker.value;
  if (!dialogMode.value) nextTick(() => (kind === "departments" ? departmentInput : employeeInput).value?.focus());
}
function closePicker() { if (!props.disabled && !props.suspended) { departmentPicker.value = false; employeePicker.value = false; } }
function toggleExpanded(id) { const next = new Set(expanded.value); next.has(id) ? next.delete(id) : next.add(id); expanded.value = next; }
function selectedDepartment(id) { return props.modelValue.departments.find(row => row.id === id); }
function toggleDepartment(row, checked, includeChildren = null) {
  if (inherited.value.has(row.id)) return;
  update(next => {
    const old = next.departments.find(item => item.id === row.id);
    next.departments = next.departments.filter(item => item.id !== row.id);
    if (checked) next.departments.push({ id: row.id, name: row.name, includeSubDepartments: includeChildren ?? Boolean(old?.includeSubDepartments) });
    const forced = inheritedPriceDepartmentIds(next, departments.value);
    next.departments = next.departments.filter(item => !forced.has(item.id));
  });
}
function toggleEmployee(row, checked) {
  const id = String(row.userId || row.id);
  update(next => {
    next.employees = next.employees.filter(item => item.id !== id);
    if (checked) {
      next.employees.push({ id, name: row.name || row.userName || id });
      next.excludedEmployees = next.excludedEmployees.filter(item => item.id !== id);
    }
  });
}
function removeSource(key, id) { update(next => { next[key] = next[key].filter(row => row.id !== id); }); }
function exclude(row) { update(next => { if (!next.excludedEmployees.some(item => item.id === row.id)) next.excludedEmployees.push({ id: row.id, name: row.name }); }); }
function departmentCount(row) {
  const ids = new Set([row.id, ...(selectedDepartment(row.id)?.includeSubDepartments || inherited.value.has(row.id) ? row.childIds : [])]);
  return (props.directory.employees || []).filter(employee => [...(employee.departmentIds || []).map(String), ...(employee.departments || []).map(dept => String(dept.deptId || dept.id))].some(id => ids.has(id))).length;
}
</script>

<template>
  <div class="price-people-editor" :class="{ 'price-people-editor-dialog': dialogMode }">
    <div class="price-people-columns">
      <section class="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="人员配置来源">
        <h3 class="border-b border-slate-200 px-3 py-3 text-sm font-semibold text-slate-900">人员配置</h3>
        <section v-for="section in [{ key: 'departments', label: '部门' }, { key: 'employees', label: '指定人员' }]" :key="section.key" class="border-b border-slate-100">
          <header class="flex items-center justify-between gap-2 bg-slate-50 px-3 py-2">
            <h4 class="text-xs font-semibold text-slate-700">{{ section.label }}</h4>
            <button v-if="!readonly" type="button" class="people-button text-blue-700" :disabled="disabled" :aria-label="section.key === 'departments' ? '添加部门' : '添加人员'" :aria-haspopup="dialogMode ? 'dialog' : undefined" :aria-expanded="section.key === 'departments' ? departmentPicker : employeePicker" @click="openPicker(section.key, $event)"><Plus class="h-3.5 w-3.5" />添加</button>
          </header>
          <div class="flex flex-wrap gap-2 p-3">
            <span v-for="row in modelValue[section.key]" :key="row.id" class="inline-flex max-w-full items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-700">
              <span class="truncate" :title="row.name || row.id">{{ row.name || row.id }}</span>
              <span v-if="row.includeSubDepartments" class="shrink-0 text-amber-700">含下级</span>
              <button v-if="!readonly" type="button" class="rounded p-0.5 text-slate-400 hover:bg-red-50 hover:text-red-600" :aria-label="`移除${section.label}${row.name || row.id}`" :disabled="disabled" @click="removeSource(section.key, row.id)"><X class="h-3.5 w-3.5" /></button>
            </span>
            <p v-if="!modelValue[section.key].length" class="py-1 text-xs text-slate-400">{{ section.key === 'departments' ? '未选择部门' : '未指定人员' }}</p>
          </div>
          <SourcePicker v-if="!readonly && (section.key === 'departments' ? departmentPicker : employeePicker)" :modal="dialogMode" :kind="section.key" :disabled="disabled" :suspended="suspended" :layer-binding="pickerLayer" :return-focus="pickerReturnFocus" @close="closePicker">
            <template #search>
              <input v-if="section.key === 'departments'" :ref="element => { departmentInput = element; }" v-model="departmentSearch" type="search" aria-label="搜索配置部门" placeholder="搜索部门、编号或拼音" class="people-search" :disabled="disabled" />
              <input v-else :ref="element => { employeeInput = element; }" v-model="employeeSearch" type="search" :aria-label="dialogMode ? `搜索${peopleLabel}` : peopleLabel === '发版通知人' ? '搜索发版通知人' : '搜索价格阶段负责人'" placeholder="搜索姓名、工号、全拼或首字母" class="people-search" :disabled="disabled" />
            </template>
            <div v-if="section.key === 'departments'" :class="dialogMode ? 'people-dialog-options' : 'mt-2 max-h-72 overflow-auto'" :role="dialogMode ? 'table' : 'group'" aria-label="部门候选">
              <div class="department-row border-b border-slate-100 py-2 text-xs text-slate-500" :role="dialogMode ? 'row' : undefined"><span :role="dialogMode ? 'columnheader' : undefined">部门</span><span :role="dialogMode ? 'columnheader' : undefined" class="text-center">{{ dialogMode ? '包含子部门' : '含子部门' }}</span><span :role="dialogMode ? 'columnheader' : undefined" class="text-right">人数</span></div>
              <div v-for="row in visibleDepartments" :key="row.id" class="department-row border-b border-slate-100 py-2 last:border-0" :role="dialogMode ? 'row' : undefined" :class="{ 'text-slate-400': inherited.has(row.id) }">
                <div class="flex min-w-0 items-center gap-1" :role="dialogMode ? 'cell' : undefined" :style="{ paddingLeft: `${Math.min(row.depth, 6) * (dialogMode ? 18 : 12)}px` }">
                  <input type="checkbox" data-people-option class="h-4 w-4 shrink-0 accent-blue-600" :aria-label="`选择部门${row.name}`" :checked="Boolean(selectedDepartment(row.id)) || inherited.has(row.id)" :disabled="disabled || inherited.has(row.id)" @change="toggleDepartment(row, $event.target.checked)" />
                  <button v-if="row.children.length" type="button" class="shrink-0 rounded p-0.5 hover:bg-slate-100" :aria-label="`${expanded.has(row.id) ? '收起' : '展开'}${row.name}`" :aria-expanded="Boolean(departmentSearch) || expanded.has(row.id)" :disabled="disabled" @click="toggleExpanded(row.id)"><ChevronDown class="h-3.5 w-3.5" :class="{ '-rotate-90': !departmentSearch && !expanded.has(row.id) }" /></button>
                  <span class="min-w-0" :title="row.path"><span class="block truncate text-xs font-medium">{{ row.name }}</span><span v-if="!dialogMode" class="block truncate text-[11px] text-slate-400">{{ row.id }}</span></span>
                </div>
                <div :role="dialogMode ? 'cell' : undefined"><label class="flex items-center justify-center gap-1.5 text-xs text-slate-500"><input type="checkbox" class="h-4 w-4 accent-blue-600" :aria-label="`${row.name}包含子部门`" :checked="Boolean(selectedDepartment(row.id)?.includeSubDepartments) || inherited.has(row.id)" :disabled="disabled || inherited.has(row.id)" @change="toggleDepartment(row, true, $event.target.checked)" /><span v-if="dialogMode">包含</span></label></div>
                <span class="text-right text-xs text-slate-400" :role="dialogMode ? 'cell' : undefined">{{ departmentCount(row) }}</span>
              </div>
              <p v-if="!visibleDepartments.length" class="py-6 text-center text-xs text-slate-400">暂无匹配部门</p>
            </div>
            <div v-else :class="dialogMode ? 'people-dialog-options' : 'mt-2 max-h-72 overflow-auto'" :role="dialogMode ? 'table' : 'group'" aria-label="人员候选">
              <div v-if="dialogMode" class="people-employee-row people-options-heading" role="row"><span role="columnheader">姓名</span><span class="text-right" role="columnheader">部门</span></div>
              <label v-for="row in employeeOptions" :key="row.userId || row.id" class="people-employee-row cursor-pointer border-b border-slate-100 px-1 py-2 last:border-0 hover:bg-slate-50" :role="dialogMode ? 'row' : undefined" :class="dialogMode ? { 'people-option-selected': modelValue.employees.some(item => item.id === String(row.userId || row.id)) } : 'flex items-center gap-2'">
                <span class="flex min-w-0 items-center gap-2" :role="dialogMode ? 'cell' : undefined"><input type="checkbox" data-people-option class="h-4 w-4 shrink-0 accent-blue-600" :aria-label="`选择${row.name || row.userId || row.id}`" :checked="modelValue.employees.some(item => item.id === String(row.userId || row.id))" :disabled="disabled" @change="toggleEmployee(row, $event.target.checked)" />
                <span class="min-w-0 text-xs text-slate-700"><span class="block truncate" :title="row.name || row.userId || row.id">{{ row.name || row.userId || row.id }}<template v-if="!dialogMode"> · {{ row.userId || row.id }}</template></span><span v-if="!dialogMode" class="block truncate text-slate-400">{{ (row.departments || []).map(item => item.name).join(' / ') }}</span></span></span>
                <span v-if="dialogMode" class="truncate text-right text-xs text-slate-400" role="cell" :title="(row.departments || []).map(item => item.name).join(' / ')">{{ (row.departments || []).map(item => item.name).join(' / ') || '—' }}</span>
              </label>
              <p v-if="!employeeOptions.length" class="py-6 text-center text-xs text-slate-400">暂无匹配人员</p>
            </div>
          </SourcePicker>
        </section>
        <section v-if="modelValue.excludedEmployees.length">
          <h4 class="bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700">已剔除人员</h4>
          <div class="flex flex-wrap gap-2 p-3">
            <span v-for="row in modelValue.excludedEmployees" :key="row.id" class="inline-flex max-w-full items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-400"><span class="truncate line-through">{{ row.name || row.id }}</span><button v-if="!readonly" type="button" class="rounded p-0.5 text-blue-600 hover:bg-blue-50" :aria-label="`恢复${row.name || row.id}`" :disabled="disabled" @click="removeSource('excludedEmployees', row.id)"><RotateCcw class="h-3.5 w-3.5" /></button></span>
          </div>
        </section>
      </section>
      <section class="min-w-0 overflow-hidden rounded-lg border border-slate-200 bg-white" aria-label="最终生效人员">
        <header class="flex items-center justify-between border-b border-slate-200 px-3 py-3"><h3 class="text-sm font-semibold text-slate-900">具体人员</h3><span class="text-xs text-slate-500">{{ effective.length }} 人</span></header>
        <table class="w-full table-fixed border-collapse text-xs" aria-label="最终生效人员明细">
          <thead class="bg-slate-50 text-slate-500"><tr><th class="px-2 py-2 text-left font-medium">姓名 / 部门</th><th class="px-2 py-2 text-left font-medium">来源</th><th v-if="!readonly" class="w-14 px-1 py-2 font-medium">操作</th></tr></thead>
          <tbody><tr v-for="row in effective" :key="row.id" class="border-t border-slate-100 hover:bg-slate-50"><td class="px-2 py-2"><span class="block truncate font-medium text-slate-800" :title="`${row.name} · ${row.id}`">{{ row.name }}</span><span class="block truncate text-slate-400" :title="row.departments.join(' / ')">{{ row.departments.join(' / ') || '—' }}</span></td><td class="break-words px-2 py-2 leading-5 text-slate-500">{{ row.sources.join('、') }}</td><td v-if="!readonly" class="px-1 py-2 text-center"><button type="button" class="rounded px-1 py-1 text-red-600 hover:bg-red-50 disabled:opacity-50" :aria-label="`剔除${row.name}`" :disabled="disabled" @click="exclude(row)">剔除</button></td></tr></tbody>
        </table>
        <p v-if="!effective.length" class="px-3 py-8 text-center text-xs text-slate-400">暂无生效人员</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.price-people-editor { container-type: inline-size; }
.price-people-columns { display: grid; gap: 0.75rem; align-items: start; }
@container (min-width: 640px) { .price-people-columns { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); } }
.people-button { display: inline-flex; align-items: center; gap: 0.25rem; border: 1px solid #e2e8f0; border-radius: 0.375rem; background: white; padding: 0.25rem 0.5rem; font-size: 0.75rem; }
.people-button:disabled { opacity: 0.5; cursor: not-allowed; }
.people-search { height: 2.25rem; width: 100%; min-width: 0; border: 1px solid #e2e8f0; border-radius: 0.375rem; padding: 0 0.5rem; font-size: 0.75rem; outline: none; }
.people-search:focus { border-color: #2563eb; }
.department-row { display: grid; grid-template-columns: minmax(0, 1fr) 4rem 2rem; align-items: center; gap: 0.25rem; }
.price-people-editor-dialog .people-button { min-height: 28px; border-color: #2563eb; background: #2563eb; color: white; }
.price-people-editor-dialog .people-button:hover { background: #1d4ed8; }
.people-dialog-options { --people-option-inset: 12px; --people-department-sub-width: 132px; --people-department-count-width: 72px; --people-employee-dept-width: 200px; min-height: 100%; border: 1px solid #e2e8f0; border-radius: 6px; }
.people-dialog-options .department-row { grid-template-columns: minmax(0, 1fr) var(--people-department-sub-width) var(--people-department-count-width); min-height: 40px; padding-inline: var(--people-option-inset); gap: 8px; }
.people-dialog-options .department-row:first-child, .people-options-heading { position: sticky; top: 0; z-index: 1; background: #f8fafc; border-bottom: 1px solid #e2e8f0; font-size: 12px; color: #64748b; }
.people-dialog-options .department-row:not(:first-child):hover { background: #eff6ff; }
.people-dialog-options .department-row .font-medium, .people-dialog-options .people-employee-row .text-slate-700 { font-size: 14px; }
.people-dialog-options .people-employee-row { display: grid; grid-template-columns: minmax(0, 1fr) var(--people-employee-dept-width); align-items: center; gap: 12px; padding: 10px var(--people-option-inset); min-height: 48px; }
.people-dialog-options .people-options-heading { min-height: 36px; padding-block: 8px; }
.people-dialog-options .people-option-selected { background: #eff6ff; }
</style>
