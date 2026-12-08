<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { ChevronDown, ChevronRight, UserRound, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { inheritedDepartmentSelection, toggleDepartmentSelection, VIRTUAL_DEPARTMENTS } from "./task-departments.js";
import { departmentCoversOwner, normalizeDepartmentPeopleSelection } from "./task-department-owners.js";
import FilterCountBadge from "./FilterCountBadge.vue";

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  ownerValues: { type: Array, default: () => [] },
  ownerOptions: { type: Array, default: () => [] },
  index: { type: Object, required: true },
  counts: { type: Object, default: null },
  resultCount: { type: Number, default: null },
  countsLoading: Boolean, countsError: Boolean,
  loading: Boolean, error: { type: String, default: "" }, active: { type: Boolean, default: true },
});
const emit = defineEmits(["change", "retry"]);
const id = `task-departments-${useId()}`;
const root = ref(null), trigger = ref(null), menu = ref(null), search = ref(null);
function countId(kind, value, parent = "") { return `${id}-count-${kind}-${encodeURIComponent(parent)}-${encodeURIComponent(value)}`; }
function countFor(kind, value) { return props.counts ? props.counts[kind].get(value) || 0 : null; }
const open = ref(false), query = ref(""), draft = ref([]), expanded = ref(new Set()), style = ref({});
const ownerDraft = ref([]);
const knownLabels = new Map();
watch(() => props.index, (index) => index.rows.forEach((row) => knownLabels.set(row.value, row.label)), { immediate: true });
const selectedCount = computed(() => props.modelValue.length + props.ownerValues.length);
const selectedText = computed(() => selectedCount.value ? `已选 ${selectedCount.value} 项` : "全部可见部门及人员");
const selectionDescription = computed(() => selectedCount.value ? [...props.modelValue.map((value) =>
  props.index.byValue.get(value)?.label || VIRTUAL_DEPARTMENTS.find((row) => row.value === value)?.label
    || `${knownLabels.get(value) || value}（已失效）`), ...props.ownerValues.map((value) =>
  props.ownerOptions.find((row) => row.value === value)?.label || `负责人 ${value}（已失效）`)].join("、") : "全部可见部门及人员，包含下级部门");
const unknown = computed(() => draft.value.filter((value) => !props.index.byValue.has(value) && !VIRTUAL_DEPARTMENTS.some((row) => row.value === value)));
const ownersByDepartment = computed(() => {
  const groups = new Map();
  props.ownerOptions.forEach((owner) => (owner.departmentValues || []).forEach((value) => {
    if (!groups.has(value)) groups.set(value, []);
    groups.get(value).push(owner);
  }));
  return groups;
});
const unknownOwners = computed(() => ownerDraft.value.filter((value) => !props.ownerOptions.find((row) => row.value === value)?.departmentValues?.length));
const matchingOwners = computed(() => new Set(props.ownerOptions.filter((owner) => (
  matchesDirectorySearchKeyword(query.value, owner.directorySearch || { names: [owner.label], ids: [owner.value] })
)).map((owner) => owner.value)));
const matchingDepartments = computed(() => new Set(props.index.rows.filter((row) => (
  matchesDirectorySearchKeyword(query.value, { names: [row.name, row.path], ids: [row.id], pinyin: [row.pinyin], pinyinInitials: [row.pinyinInitials] })
)).map((row) => row.value)));
const visibleRows = computed(() => {
  if (query.value.trim()) {
    const matches = new Set();
    const include = (value) => {
      const row = props.index.byValue.get(value);
      if (row) { matches.add(value); row.ancestors.forEach((ancestor) => matches.add(ancestor)); }
    };
    matchingDepartments.value.forEach(include);
    props.ownerOptions.filter((owner) => matchingOwners.value.has(owner.value)).forEach((owner) => (owner.departmentValues || []).forEach(include));
    return props.index.rows.filter((row) => matches.has(row.value));
  }
  return props.index.rows.filter((row) => row.ancestors.every((value) => expanded.value.has(value)));
});
function visibleOwners(value) {
  if (props.loading || props.error || (!query.value.trim() && !expanded.value.has(value))) return [];
  const departmentMatches = matchingDepartments.value.has(value)
    || VIRTUAL_DEPARTMENTS.some((row) => row.value === value && row.label.includes(query.value.trim()));
  return (ownersByDepartment.value.get(value) || []).filter((owner) => !query.value.trim() || departmentMatches || matchingOwners.value.has(owner.value));
}
function hasChildren(row) { return row.children?.length || ownersByDepartment.value.get(row.value)?.length; }
function ownerInherited(owner) { return departmentCoversOwner(owner, draft.value, props.index); }
function normalizeDraft() {
  const normalized = normalizeDepartmentPeopleSelection(draft.value, ownerDraft.value, props.index, props.ownerOptions);
  draft.value = normalized.departments; ownerDraft.value = normalized.owners;
}
function toggleOwner(owner) {
  if (ownerInherited(owner)) return;
  ownerDraft.value = ownerDraft.value.includes(owner.value) ? ownerDraft.value.filter((value) => value !== owner.value) : [...ownerDraft.value, owner.value];
}
function clearDraft() { draft.value = []; ownerDraft.value = []; }
function toggleExpanded(value) {
  const next = new Set(expanded.value);
  if (next.has(value)) next.delete(value); else next.add(value);
  expanded.value = next;
}
function inherited(value) { return inheritedDepartmentSelection(value, draft.value, props.index); }
function toggle(value) { draft.value = toggleDepartmentSelection(value, draft.value, props.index); normalizeDraft(); }
function position() {
  if (!open.value || !root.value || !menu.value) return;
  const rect = root.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const left = (viewport?.offsetLeft || 0) + 8, top = (viewport?.offsetTop || 0) + 8;
  const right = left + (viewport?.width || window.innerWidth) - 16;
  const bottom = top + (viewport?.height || window.innerHeight) - 16;
  const width = Math.min(360, right - left);
  const below = bottom - rect.bottom - 6, above = rect.top - top - 6;
  const upwards = below < 300 && above > below;
  const height = Math.max(0, Math.min(440, upwards ? above : below));
  style.value = { width: `${width}px`, maxHeight: `${height}px`, left: `${Math.max(left, Math.min(rect.left, right - width))}px`,
    top: `${upwards ? Math.max(top, rect.top - Math.min(menu.value.scrollHeight, height) - 6) : rect.bottom + 6}px` };
}
async function show() {
  if (open.value) { close(true, true); return; }
  draft.value = [...props.modelValue]; query.value = ""; open.value = true;
  ownerDraft.value = [...props.ownerValues];
  await nextTick(); position(); search.value?.focus({ preventScroll: true });
}
function close(apply = false, focus = false) {
  if (!open.value) return;
  if (apply) emit("change", { departments: [...draft.value], owners: [...ownerDraft.value] });
  open.value = false;
  if (focus) trigger.value?.focus({ preventScroll: true });
}
function outside(event) {
  if (open.value && !root.value?.contains(event.target) && !menu.value?.contains(event.target)) close(true);
}
function keyboard(event) {
  if (open.value && event.key === "Escape") {
    event.preventDefault(); event.stopImmediatePropagation(); close(false, true);
  }
}
function move(event) {
  const inputs = [...menu.value.querySelectorAll("input[type=checkbox]:not(:disabled)")];
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) || !inputs.length) return;
  event.preventDefault();
  const current = inputs.indexOf(document.activeElement);
  const index = event.key === "Home" ? 0 : event.key === "End" ? inputs.length - 1
    : current < 0 ? (event.key === "ArrowDown" ? 0 : inputs.length - 1)
      : (current + (event.key === "ArrowDown" ? 1 : -1) + inputs.length) % inputs.length;
  inputs[index].focus(); inputs[index].scrollIntoView({ block: "nearest" });
}
function reposition(event) { if (!menu.value?.contains(event?.target)) position(); }
watch(() => props.active, (active) => { if (!active) close(); });
watch([visibleRows, () => props.ownerOptions, expanded], () => { if (open.value) nextTick(position); });
onMounted(() => {
  document.addEventListener("pointerdown", outside, true); document.addEventListener("focusin", outside, true);
  window.addEventListener("keydown", keyboard, true); window.addEventListener("resize", position);
  window.addEventListener("scroll", reposition, true); window.visualViewport?.addEventListener("resize", position);
});
onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", outside, true); document.removeEventListener("focusin", outside, true);
  window.removeEventListener("keydown", keyboard, true); window.removeEventListener("resize", position);
  window.removeEventListener("scroll", reposition, true); window.visualViewport?.removeEventListener("resize", position);
});
</script>

<template>
  <div ref="root" class="pd-task-department-filter" :class="{ selected: selectedCount }">
    <button ref="trigger" type="button" aria-label="任务部门筛选" aria-haspopup="dialog" :aria-expanded="open" :aria-controls="id" :aria-describedby="`${id}-selection ${id}-result-count`" :title="selectionDescription" @click="show">
      <span class="pd-task-department-label">部门 / 人员</span><span>{{ selectedText }}</span><FilterCountBadge :count="resultCount" :loading="loading || countsLoading" :error="!!error || countsError" :description-id="`${id}-result-count`" /><ChevronDown :size="14" aria-hidden="true" />
    </button>
    <span :id="`${id}-selection`" class="sr-only">{{ selectionDescription }}</span>
    <button v-if="selectedCount" type="button" class="pd-task-department-clear" aria-label="清除任务部门筛选" @click="close(); emit('change', { departments: [], owners: [] })"><X :size="13" aria-hidden="true" /></button>
    <Teleport to="body">
      <div v-if="open" :id="id" ref="menu" class="pd-task-department-menu" role="dialog" aria-label="任务部门筛选菜单" :style="style" :aria-busy="loading" @keydown="move">
        <input ref="search" v-model="query" type="search" aria-label="搜索部门" placeholder="搜索部门、人员、ID或拼音" />
        <div class="pd-task-department-tools"><span :id="`${id}-note`">部门包含下级 · 展开可选人员 · 混选取并集</span><button type="button" @click="clearDraft">清空</button></div>
        <div class="pd-task-department-options" role="group" aria-label="组织部门" :aria-describedby="`${id}-note`">
          <p v-if="loading" role="status">正在加载组织目录...</p>
          <div v-else-if="error" role="alert"><p>{{ error }}</p><button type="button" class="pd-text-button" @click="emit('retry')">重试加载组织目录</button></div>
          <template v-else>
            <template v-for="row in visibleRows" :key="row.value">
            <div class="pd-task-department-row" :style="{ '--department-depth': row.depth }">
              <button v-if="hasChildren(row)" type="button" class="pd-task-department-expand" :disabled="!!query.trim()" :aria-label="`${query.trim() || expanded.has(row.value) ? '收起' : '展开'}${row.label}`" :aria-expanded="query.trim() ? true : expanded.has(row.value)" @click="toggleExpanded(row.value)"><ChevronDown v-if="query.trim() || expanded.has(row.value)" :size="14" /><ChevronRight v-else :size="14" /></button>
              <span v-else class="pd-task-department-expand" aria-hidden="true"></span>
              <label :title="row.label"><input type="checkbox" :aria-label="row.label" :aria-describedby="counts ? countId('departments', row.value) : undefined" :checked="draft.includes(row.value) || inherited(row.value)" :disabled="inherited(row.value)" @change="toggle(row.value)" @keydown.enter.prevent="toggle(row.value)" /><span class="pd-task-department-name">{{ row.label }}</span><small v-if="inherited(row.value)">随上级选中</small><FilterCountBadge :loading="countsLoading" :error="countsError" :count="countFor('departments', row.value)" :description-id="countId('departments', row.value)" /></label>
            </div>
            <div v-for="owner in visibleOwners(row.value)" :key="`${row.value}:${owner.value}`" class="pd-task-department-row pd-task-person-row" :style="{ '--department-depth': row.depth + 1 }">
              <span class="pd-task-department-expand" aria-hidden="true"><UserRound :size="13" /></span>
              <label :title="owner.label"><input type="checkbox" :aria-label="`${row.label} / ${owner.label}`" :aria-describedby="counts ? countId('people', owner.value, row.value) : undefined" :checked="ownerDraft.includes(owner.value) || ownerInherited(owner)" :disabled="ownerInherited(owner)" @change="toggleOwner(owner)" @keydown.enter.prevent="toggleOwner(owner)" /><span class="pd-task-department-name">{{ owner.label }}</span><small v-if="ownerInherited(owner)">随部门选中</small><FilterCountBadge :loading="countsLoading" :error="countsError" :count="countFor('people', owner.value)" :description-id="countId('people', owner.value, row.value)" /></label>
            </div>
            </template>
            <p v-if="!visibleRows.length">{{ query ? '无匹配部门或人员' : '暂无可见部门' }}</p>
          </template>
          <label v-for="value in unknown" :key="value" class="pd-task-department-invalid"><input type="checkbox" checked :aria-describedby="counts ? countId('departments', value) : undefined" @change="toggle(value)" @keydown.enter.prevent="toggle(value)" /><span class="pd-task-department-name">{{ knownLabels.get(value) || `部门 ${value.replace(/^dept:/, '')}` }}（已失效，可移除）</span><FilterCountBadge :loading="countsLoading" :error="countsError" :count="countFor('departments', value)" :description-id="countId('departments', value)" /></label>
          <div class="pd-task-department-virtual" role="group" aria-label="其他人员范围">
            <template v-for="row in VIRTUAL_DEPARTMENTS" :key="row.value">
              <div class="pd-task-department-row"><button v-if="hasChildren(row)" type="button" class="pd-task-department-expand" :disabled="loading || !!error || !!query.trim()" :aria-label="`${query.trim() || expanded.has(row.value) ? '收起' : '展开'}${row.label}`" :aria-expanded="query.trim() ? true : expanded.has(row.value)" @click="toggleExpanded(row.value)"><ChevronDown v-if="query.trim() || expanded.has(row.value)" :size="14" /><ChevronRight v-else :size="14" /></button><span v-else class="pd-task-department-expand"></span><label><input type="checkbox" :aria-describedby="counts ? countId('departments', row.value) : undefined" :checked="draft.includes(row.value)" @change="toggle(row.value)" @keydown.enter.prevent="toggle(row.value)" /><span class="pd-task-department-name">{{ row.label }}</span><FilterCountBadge :loading="countsLoading" :error="countsError" :count="countFor('departments', row.value)" :description-id="countId('departments', row.value)" /></label></div>
              <div v-for="owner in visibleOwners(row.value)" :key="`${row.value}:${owner.value}`" class="pd-task-department-row pd-task-person-row" :style="{ '--department-depth': 1 }"><span class="pd-task-department-expand" aria-hidden="true"><UserRound :size="13" /></span><label :title="owner.label"><input type="checkbox" :aria-label="`${row.label} / ${owner.label}`" :aria-describedby="counts ? countId('people', owner.value, row.value) : undefined" :checked="ownerDraft.includes(owner.value) || ownerInherited(owner)" :disabled="ownerInherited(owner)" @change="toggleOwner(owner)" @keydown.enter.prevent="toggleOwner(owner)" /><span class="pd-task-department-name">{{ owner.label }}</span><small v-if="ownerInherited(owner)">随部门选中</small><FilterCountBadge :loading="countsLoading" :error="countsError" :count="countFor('people', owner.value)" :description-id="countId('people', owner.value, row.value)" /></label></div>
            </template>
          </div>
          <label v-for="value in unknownOwners" :key="`unknown-owner:${value}`" class="pd-task-department-invalid"><input type="checkbox" :aria-label="ownerOptions.find(row => row.value === value)?.label || `负责人 ${value}（已失效，可移除）`" :aria-describedby="counts ? countId('people', value) : undefined" :checked="ownerDraft.includes(value)" @change="ownerDraft = ownerDraft.filter(id => id !== value)" @keydown.enter.prevent="ownerDraft = ownerDraft.filter(id => id !== value)" /><span class="pd-task-department-name">{{ ownerOptions.find(row => row.value === value)?.label || `负责人 ${value}（已失效，可移除）` }}</span><FilterCountBadge :loading="countsLoading" :error="countsError" :count="countFor('people', value)" :description-id="countId('people', value)" /></label>
        </div>
        <footer><span aria-live="polite">{{ draft.length + ownerDraft.length ? `已选 ${draft.length} 个部门、${ownerDraft.length} 人` : '全部可见部门及人员' }}</span><button type="button" @click="close(false, true)">取消</button><button type="button" class="primary" @click="close(true, true)">完成</button></footer>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.pd-task-department-filter { display: flex; min-width: 0; height: 34px; border: 1px solid #cfd8e3; border-radius: 7px; background: #fff; color: #334155; }
.pd-task-department-filter.selected { border-color: #bfdbfe; background: #eff6ff; }
.pd-task-department-filter > button { display: flex; flex: 1; align-items: center; gap: 7px; border: 0; background: none; padding: 0 8px; font: inherit; font-size: 13px; color: inherit; cursor: pointer; white-space: nowrap; }
.pd-task-department-filter .pd-task-department-clear { flex: 0 0 22px; padding: 0 4px; }
.pd-task-department-label { color: #64748b; font-size: 12px; }
.pd-task-department-menu { --department-indent: 16px; position: fixed; z-index: var(--mj-layer-menu, 90); display: flex; flex-direction: column; box-sizing: border-box; padding: 8px; border: 1px solid #d8e0ea; border-radius: 8px; background: #fff; color: #334155; box-shadow: 0 12px 28px rgb(15 23 42 / 14%); font-size: 13px; }
.pd-task-department-menu > input { width: 100%; min-height: 32px; flex-shrink: 0; border: 1px solid #cbd5e1; border-radius: 6px; padding: 4px 8px; font: inherit; }
.pd-task-department-tools { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 0; font-size: 12px; color: #64748b; }
.pd-task-department-tools button { border: 0; background: none; color: #2563eb; cursor: pointer; white-space: nowrap; }
.pd-task-department-options { min-height: 0; overflow: auto; }
.pd-task-department-options p { padding: 8px; color: #64748b; }
.pd-task-department-row { display: flex; align-items: center; padding-left: calc(var(--department-depth) * var(--department-indent)); border-radius: 4px; }
.pd-task-department-row:hover { background: #eff6ff; }
.pd-task-department-expand { display: inline-flex; flex: 0 0 24px; width: 24px; height: 30px; align-items: center; justify-content: center; border: 0; padding: 0; background: none; color: #64748b; cursor: pointer; }
.pd-task-department-menu label { display: flex; flex: 1; align-items: center; gap: 6px; min-height: 32px; padding: 4px 2px; overflow-wrap: anywhere; cursor: pointer; }
.pd-task-department-menu label > .pd-task-department-name { flex: 1; min-width: 0; }
.pd-task-department-menu input[type=checkbox] { flex-shrink: 0; accent-color: #2563eb; }
.pd-task-department-menu small { flex-shrink: 0; font-size: 12px; color: #64748b; }
.pd-task-department-menu .pd-task-department-invalid { color: #b45309; }
.pd-task-person-row { color: #475569; }
.pd-task-department-virtual { border-top: 1px solid #e2e8f0; margin-top: 6px; }
.pd-task-department-menu footer { display: flex; flex-shrink: 0; align-items: center; gap: 8px; border-top: 1px solid #e2e8f0; padding-top: 8px; margin-top: 6px; }
.pd-task-department-menu footer span { flex: 1; font-size: 12px; color: #64748b; }
.pd-task-department-menu footer button { min-height: 30px; border: 1px solid #e2e8f0; border-radius: 6px; padding: 4px 12px; background: #fff; color: #334155; font: inherit; cursor: pointer; }
.pd-task-department-menu footer .primary { background: #2563eb; border-color: #2563eb; color: #fff; }
button:focus-visible, input:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
</style>
