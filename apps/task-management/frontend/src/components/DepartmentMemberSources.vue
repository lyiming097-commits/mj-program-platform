<script setup>
import { computed, nextTick, ref, useId } from "vue";
import { Building2, ChevronDown, ChevronRight, Plus, Search, UserMinus, UserRound, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { directoryOptionFields, matchesDirectoryOption, useTaskDirectorySearch } from "@/useTaskDirectorySearch";

const props = defineProps({
  directory: Array, people: Array, personOptions: Array, managerId: String, disabled: Boolean, readOnly: Boolean,
});
const sources = defineModel("sources", { type: Array, required: true });
const memberIds = defineModel("memberIds", { type: Array, required: true });
const excludedIds = defineModel("excludedIds", { type: Array, required: true });

const sections = [
  { key: "department", label: "系统部门", action: "添加系统部门", icon: Building2 },
  { key: "person", label: "人员", action: "添加人员", icon: UserRound },
  { key: "excluded", label: "排除人员", action: "选择排除人员", icon: UserMinus },
];
const active = ref(null), keyword = ref(""), expanded = ref(new Set());
const dialog = ref(null), searchInput = ref(null), titleId = useId();
const departments = computed(() => new Map(props.directory.map(item => {
  const id = String(item.deptId);
  return [id, { ...directoryOptionFields(item, "department"), value: id, label: item.name,
    parent: String(item.parentDeptId ?? "") }];
})));
const sourceMap = computed(() => new Map(sources.value.map(rule => [rule.departmentId, rule])));
const personNames = computed(() => new Map(props.personOptions.map(p => [p.value, p.label])));
const chips = computed(() => ({
  department: sources.value.map(s => ({
    id: s.departmentId, label: departments.value.get(s.departmentId)?.label || s.departmentId,
    descendants: s.includeDescendants,
  })),
  person: memberIds.value.map(id => ({ id, label: personNames.value.get(id) || id })),
  excluded: excludedIds.value.map(id => ({ id, label: personNames.value.get(id) || id })),
}));

function walkParents(id, visit) {
  const visited = new Set();
  let node = departments.value.get(id);
  while (node && !visited.has(node.value)) {
    visited.add(node.value);
    visit(node.value);
    node = departments.value.get(node.parent);
  }
}
const counts = computed(() => {
  const result = new Map();
  for (const person of props.people) {
    const ancestors = new Set();
    for (const d of person.departments || []) walkParents(String(d.deptId ?? d.id), id => ancestors.add(id));
    for (const id of ancestors) result.set(id, (result.get(id) || 0) + 1);
  }
  return result;
});
const departmentRows = computed(() => {
  const children = new Map();
  const visible = new Set();
  const query = keyword.value.trim();
  for (const node of departments.value.values()) {
    const parent = departments.value.has(node.parent) ? node.parent : "";
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(node);
    if (query && matchesDirectoryOption(node, query)) walkParents(node.value, id => visible.add(id));
  }
  const result = [];
  function visit(node, depth) {
    if (query && !visible.has(node.value)) return;
    const nested = children.get(node.value) || [];
    const open = Boolean(query) || expanded.value.has(node.value);
    result.push({ ...node, depth, hasChildren: nested.length > 0, open });
    if (open) for (const child of nested) visit(child, depth + 1);
  }
  for (const root of children.get("") || []) visit(root, 0);
  return result;
});
const affiliations = computed(() => new Map(props.people.map(p => [String(p.userId),
  [...new Set((p.departments || []).map(d => departments.value.get(String(d.deptId ?? d.id))?.label || d.name).filter(Boolean))].join("、"),
])));
const peoplePicker = computed(() => active.value && active.value.key !== "department");
const { filteredOptions, loading, error, retry } = useTaskDirectorySearch({
  options: () => active.value?.key === "excluded" ? props.personOptions.filter(p => p.value !== props.managerId) : props.personOptions,
  query: () => peoplePicker.value ? keyword.value : "", enabled: () => Boolean(peoplePicker.value),
});

async function open(section) {
  if (props.disabled) return;
  active.value = section;
  keyword.value = "";
  if (section.key === "department") {
    const initial = new Set([...departments.value.values()].filter(d => !departments.value.has(d.parent)).map(d => d.value));
    for (const { departmentId } of sources.value) walkParents(departments.value.get(departmentId)?.parent, id => initial.add(id));
    expanded.value = initial;
  }
  await nextTick();
  dialog.value?.showModal();
  searchInput.value?.focus();
}
function close() { dialog.value?.close(); }
function selectDepartment(id, includeDescendants) {
  if (props.disabled) return;
  const existing = sourceMap.value.has(id);
  if (includeDescendants === undefined && existing) {
    sources.value = sources.value.filter(s => s.departmentId !== id);
    return;
  }
  const rule = { departmentId: id, includeDescendants: Boolean(includeDescendants) };
  sources.value = existing ? sources.value.map(s => s.departmentId === id ? rule : s) : [...sources.value, rule];
}
function togglePerson(key, id) {
  if (props.disabled) return;
  const ids = key === "excluded" ? excludedIds : memberIds;
  ids.value = ids.value.includes(id) ? ids.value.filter(value => value !== id) : [...ids.value, id];
}
</script>

<template>
  <section class="scope-group" aria-label="成员范围">
    <section v-for="section in sections" :key="section.key" class="scope-section" :aria-label="section.label">
      <header class="scope-heading">
        <h3><component :is="section.icon" :size="16" aria-hidden="true" />{{ section.label }}</h3>
        <button v-if="!readOnly" type="button" class="add" :disabled="disabled" :aria-label="section.action" aria-haspopup="dialog" @click="open(section)">
          <Plus :size="14" aria-hidden="true" />添加
        </button>
      </header>
      <div class="scope-content">
        <div v-if="chips[section.key].length" class="chips">
          <span v-for="chip in chips[section.key]" :key="chip.id" class="chip">
            <span class="chip-name">{{ chip.label }}</span>
            <small v-if="chip.descendants" class="descendant-badge border-amber-300 bg-amber-100 text-amber-800">含下级</small>
            <button v-if="!readOnly" type="button" :aria-label="'移除' + section.label + ' ' + chip.label" :disabled="disabled"
              @click="section.key === 'department' ? selectDepartment(chip.id) : togglePerson(section.key, chip.id)">
              <X :size="12" aria-hidden="true" />
            </button>
          </span>
        </div>
        <p v-else>{{ section.key === 'excluded' ? '未排除人员' : '未添加' + section.label }}</p>
      </div>
    </section>
    <Teleport to="body">
      <dialog v-if="active" ref="dialog" class="scope-mask" :aria-labelledby="titleId" v-backdrop-dismiss="close"
        @cancel.prevent="close" @close="active = null">
        <div class="scope-dialog" :class="{ 'is-people': peoplePicker }">
          <header><h2 :id="titleId">{{ active.action }}</h2>
            <button type="button" aria-label="关闭" @click="close"><X :size="18" /></button>
          </header>
          <div class="query"><label><Search :size="16" aria-hidden="true" />
            <input ref="searchInput" v-model="keyword" type="search" :aria-label="peoplePicker ? '搜索人员' : '搜索系统部门目录'"
              :placeholder="peoplePicker ? '搜索姓名或拼音首字母' : '搜索系统部门或拼音首字母'" /></label></div>
          <div class="choices">
            <table v-if="!peoplePicker" aria-label="系统部门目录">
              <thead><tr><th>系统部门</th><th class="scope-col">包含下级系统部门</th><th class="count-col">人数</th></tr></thead>
              <tbody><tr v-for="row in departmentRows" :key="row.value">
                <td><div class="branch" :style="{ paddingInlineStart: (Math.min(row.depth, 10) * 15) + 'px' }">
                  <input type="checkbox" :aria-label="'选择系统部门 ' + row.label" :checked="sourceMap.has(row.value)" :disabled="disabled" @change="selectDepartment(row.value)" />
                  <button v-if="row.hasChildren" type="button" :aria-expanded="row.open" :aria-label="(row.open ? '收起 ' : '展开 ') + row.label" :disabled="!!keyword.trim()"
                    @click="row.open ? expanded.delete(row.value) : expanded.add(row.value)">
                    <component :is="row.open ? ChevronDown : ChevronRight" :size="15" />
                  </button><span v-else class="branch-gap"></span>
                  <span>{{ row.label }}</span>
                </div></td>
                <td class="scope-col"><label><input type="checkbox" :aria-label="'包含下级系统部门 ' + row.label"
                  :checked="!!sourceMap.get(row.value)?.includeDescendants" :disabled="disabled" @change="selectDepartment(row.value, $event.target.checked)" />包含</label></td>
                <td class="count-col">{{ counts.get(row.value) || 0 }}人</td>
              </tr></tbody>
            </table>
            <table v-else aria-label="人员目录">
              <thead><tr><th>人员</th><th>钉钉部门</th></tr></thead>
              <tbody><tr v-for="person in filteredOptions" :key="person.value">
                <td><label><input type="checkbox" :aria-label="'选择人员 ' + person.label" :disabled="disabled"
                  :checked="(active.key === 'excluded' ? excludedIds : memberIds).includes(person.value)"
                  @change="togglePerson(active.key, person.value)" />{{ person.label }}</label></td>
                <td>{{ affiliations.get(person.value) || '—' }}</td>
              </tr></tbody>
            </table>
            <p v-if="peoplePicker && loading" role="status">正在搜索人员…</p>
            <p v-else-if="peoplePicker && error" role="alert">{{ error }} <button type="button" @click="retry">重试</button></p>
            <p v-else-if="!(peoplePicker ? filteredOptions : departmentRows).length" role="status">没有匹配结果</p>
          </div>
        </div>
      </dialog>
    </Teleport>
  </section>
</template>

<style scoped>
.scope-group, .choices, .query label { border: 1px solid var(--task-border); border-radius: 8px; }
.scope-group { --scope-inset: 12px; }
.scope-section + .scope-section { border-top: 1px solid var(--task-border); }
.scope-heading, .scope-dialog header { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.scope-heading {
  min-height: 56px;
  padding: 10px var(--scope-inset);
  background: var(--task-surface-soft);
}
.scope-section:first-child .scope-heading { border-radius: 7px 7px 0 0; }
.scope-heading h3, .add, .chip, .branch, .choices label, .query label { display: flex; align-items: center; gap: 6px; }
.scope-heading h3 { font-size: 14px; font-weight: 700; color: var(--task-text); }
.scope-heading h3 svg { flex: none; color: var(--task-muted); }
.scope-content { min-height: 74px; padding: 12px var(--scope-inset); }
.scope-content p { margin: 0; padding-block: 8px; font-size: 13px; color: var(--task-muted); }
.scope-group button, .scope-mask button, .choices input { cursor: pointer; }
.scope-group button:disabled, .scope-mask button:disabled { cursor: not-allowed; }
.add {
  flex: none;
  min-height: 36px;
  padding-inline: 10px;
  border-radius: 6px;
  background: var(--task-primary);
  color: var(--task-surface);
  font-size: 13px;
  font-weight: 600;
}
.add:hover:not(:disabled) { background: var(--task-primary-strong); }
.add:disabled { background: var(--task-border); color: var(--task-muted); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  max-width: 100%;
  min-height: 44px;
  gap: 8px;
  padding: 6px 10px;
  border: 1px solid var(--task-border);
  border-radius: 6px;
  background: var(--task-surface-soft);
  color: var(--task-text);
  font-size: 13px;
  font-weight: 600;
}
.chip-name { min-width: 0; overflow-wrap: anywhere; }
.descendant-badge {
  flex: none;
  padding: 2px 5px;
  border-width: 1px;
  border-radius: 4px;
  font-size: 11px;
  line-height: 1;
}
.chip button {
  display: grid;
  flex: none;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: 4px;
  color: var(--task-muted);
}
.chip button:hover:not(:disabled) { background: var(--task-danger-soft); color: var(--task-danger); }
.scope-mask[open] { display: grid; place-items: center; }
.scope-mask { inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; padding: 16px; background: transparent; color: var(--task-text); }
.scope-mask::backdrop { background: rgb(15 23 42 / 40%); }
.scope-dialog { display: flex; flex-direction: column; width: min(760px, 100%); height: min(640px, calc(100dvh - 48px)); min-height: 0; border-radius: 8px; background: var(--task-surface); box-shadow: 0 16px 42px rgb(15 23 42 / 20%); }
.scope-dialog.is-people { width: min(560px, 100%); height: min(560px, calc(100dvh - 48px)); }
.scope-dialog header, .query { padding: 12px 16px; border-bottom: 1px solid var(--task-border); }
.scope-dialog h2 { font-size: 16px; font-weight: 650; }
.scope-dialog header button, .branch button { display: grid; place-items: center; color: var(--task-muted); }
.scope-dialog header button { width: 28px; height: 28px; }
.query label { padding: 0 10px; color: var(--task-muted); }
.query input { height: 38px; min-width: 0; flex: 1; outline: 0; font-size: 14px; color: var(--task-text); }
.query label:focus-within, button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: 1px; }
.choices { flex: 1; min-height: 0; overflow: auto; margin: 12px; font-size: 13px; }
.choices table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
.choices th, .choices td { padding: 8px 12px; border-bottom: 1px solid var(--task-border); text-align: left; overflow-wrap: anywhere; }
.choices th { position: sticky; top: 0; background: var(--task-surface-soft); font-size: 12px; color: var(--task-muted); }
.choices tbody tr:hover { background: var(--task-primary-soft); }
.choices input { flex: none; accent-color: var(--task-primary); }
.branch button, .branch-gap { width: 16px; flex: none; }
.choices .scope-col { width: 104px; text-align: center; }
.scope-col label { justify-content: center; cursor: pointer; }
.choices .count-col { width: 68px; text-align: right; color: var(--task-muted); }
.choices p { padding: 20px; text-align: center; color: var(--task-muted); }
</style>
