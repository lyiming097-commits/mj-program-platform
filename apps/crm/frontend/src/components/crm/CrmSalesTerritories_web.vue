<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { Search, ChevronRight, RefreshCw, Save, Users } from '@lucide/vue';
import { apiGet, apiPost } from '@/api';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { territoryDirectory, territoryStates, changeTerritory, territoryProvinceSummaries } from './sales-territories.js';
import { createDepartmentOrderMap, sortDepartmentsByOrder } from './department-order_web.js';

const props = defineProps({ initialUserId: { type: String, default: '' } });
const emit = defineEmits(['dirty-change', 'saved']);
const loading = ref(true), saving = ref(false), error = ref(''), success = ref('');
const data = ref(null), assignments = ref({}), baseline = ref('');
const peopleSearch = ref(''), selectedUser = ref(props.initialUserId);
const provinceCode = ref(''), cityCode = ref(''), districtCode = ref('');
const search = reactive({ province: '', city: '', district: '' });
const discardOpen = ref(false);
let afterDiscard = null;
const directory = computed(() => territoryDirectory(data.value?.regions || []));
const people = computed(() => data.value?.employees || []);
const dirty = computed(() => Boolean(data.value) && baseline.value !== JSON.stringify(assignments.value));
const currentPerson = computed(() => people.value.find(p => p.userId === selectedUser.value));
const codes = computed(() => assignments.value[selectedUser.value] || []);
const statesByPerson = computed(() => Object.fromEntries(people.value.map(person => [
  person.userId, territoryStates(assignments.value[person.userId] || [], directory.value),
])));
const provinceSummaries = computed(() => Object.fromEntries(people.value.map(person => [
  person.userId, territoryProvinceSummaries(assignments.value[person.userId] || [], directory.value, statesByPerson.value[person.userId]),
])));
const selectedProvince = computed(() => directory.value.byCode.get(provinceCode.value));
const selectedCity = computed(() => directory.value.byCode.get(cityCode.value));
const personGroupsAll = computed(() => {
  const result = new Map();
  for (const person of people.value) {
    for (const dept of person.departments?.length ? person.departments : [{}]) {
      const name = dept.name || '未分配部门', key = String(dept.deptId ?? dept.id ?? name);
      if (!result.has(key)) result.set(key, { ...dept, key, id: key, name, sortOrder: dept.sortOrder ?? 10_000_000, members: [] });
      const group = result.get(key);
      if (!group.members.some(row => row.person.userId === person.userId)) group.members.push({ person, department: dept });
    }
  }
  const groups = [...result.values()];
  const levelOrder = dept => Number(dept.memberLevelOrder ?? ({ '组长': 0, '副组长': 1, '组员': 2 }[dept.memberLevel] ?? 2));
  for (const group of groups) group.members.sort((a, b) => (
    levelOrder(a.department) - levelOrder(b.department)
    || Number(a.department.memberOrder ?? 0) - Number(b.department.memberOrder ?? 0)
    || a.person.name.localeCompare(b.person.name, 'zh-Hans-CN')
  ));
  return sortDepartmentsByOrder(groups, createDepartmentOrderMap(groups));
});
const personGroups = computed(() => personGroupsAll.value.map(group => ({
  ...group,
  members: group.members.filter(({ person, department }) => matchesDirectorySearchKeyword(peopleSearch.value, {
    names: [person.name, group.name, group.regionName], ids: [person.userId, group.key],
    pinyin: [person.pinyin, department.pinyin], pinyinInitials: [person.pinyinInitials, department.pinyinInitials],
  })),
})).filter(group => group.members.length));
const currentDepartments = computed(() => personGroupsAll.value
  .filter(group => group.members.some(row => row.person.userId === selectedUser.value))
  .map(group => [group.regionName, group.name].filter(Boolean).join(' / ')).join('、'));
const columns = computed(() => [
  { level: 'province', title: '省份', rows: directory.value.children.get('') || [], active: provinceCode.value, empty: '暂无省份' },
  { level: 'city', title: selectedProvince.value ? `${selectedProvince.value.name} · 城市` : '城市', rows: provinceCode.value ? directory.value.children.get(provinceCode.value) || [] : [], active: cityCode.value, empty: selectedProvince.value ? '暂无市级区域' : '请先选择省份' },
  { level: 'district', title: selectedCity.value ? `${selectedCity.value.name} · 区县` : '区县', rows: cityCode.value ? directory.value.children.get(cityCode.value) || [] : [], active: districtCode.value, empty: selectedCity.value ? '暂无区县' : '请先选择城市' },
].map(column => {
  const allRows = column.rows;
  const allState = allRows.length && allRows.every(row => state(row.code) === 'full')
    ? 'full' : allRows.some(row => state(row.code) !== 'empty') ? 'partial' : 'empty';
  return { ...column, allRows, allState, allLabel: column.level === 'province' ? '全选省份'
    : column.level === 'city' ? `全选${selectedProvince.value?.name || ''}的城市` : `全选${selectedCity.value?.name || ''}的区县`,
  rows: allRows.filter(row => matchesDirectorySearchKeyword(search[column.level], { names: row.name, ids: row.code, pinyin: row.pinyin, pinyinInitials: row.pinyinInitials })) };
}));
function state(code) { return statesByPerson.value[selectedUser.value]?.get(code) || 'empty'; }
function openRegion(row) {
  if (row.level === 'province') {
    provinceCode.value = row.code;
    const cities = directory.value.children.get(row.code) || [];
    cityCode.value = (cities.find(city => state(city.code) !== 'empty') || cities[0])?.code || '';
    districtCode.value = ''; search.city = ''; search.district = '';
  }
  else if (row.level === 'city') { cityCode.value = row.code; districtCode.value = ''; search.district = ''; }
  else districtCode.value = row.code;
}
function change(code, checked) {
  if (saving.value || !currentPerson.value) return;
  assignments.value = { ...assignments.value, [selectedUser.value]: changeTerritory(codes.value, code, checked, directory.value) };
  success.value = '';
}
function changeAll(column, checked) {
  if (saving.value || !currentPerson.value || !column.allRows.length) return;
  if (column.level !== 'province') {
    change(column.level === 'city' ? provinceCode.value : cityCode.value, checked);
    return;
  }
  const selected = column.allRows.reduce((selected, row) => changeTerritory(selected, row.code, checked, directory.value), codes.value);
  assignments.value = { ...assignments.value, [selectedUser.value]: selected };
  success.value = '';
}
function focusPersonRegion() {
  const code = provinceSummaries.value[selectedUser.value]?.[0]?.code || provinceCode.value;
  const province = directory.value.byCode.get(code) || directory.value.children.get('')?.[0];
  if (province) openRegion(province);
}
function choosePerson(id) {
  if (saving.value) return;
  const changed = selectedUser.value !== id;
  selectedUser.value = id;
  if (changed) { search.province = ''; focusPersonRegion(); }
}
function accept(response) {
  data.value = response;
  assignments.value = Object.fromEntries(response.items.map(row => [row.userId, [...row.regionCodes].sort()]));
  baseline.value = JSON.stringify(assignments.value);
  if (!people.value.some(p => p.userId === selectedUser.value)) selectedUser.value = personGroupsAll.value[0]?.members[0]?.person.userId || '';
  if (!directory.value.byCode.has(provinceCode.value)) provinceCode.value = '';
  if (!directory.value.byCode.has(cityCode.value)) cityCode.value = '';
  if (!directory.value.byCode.has(districtCode.value)) districtCode.value = '';
  if (!provinceCode.value) focusPersonRegion();
}
async function load() {
  loading.value = true; error.value = ''; success.value = '';
  try { accept(await apiGet('/api/crm/sales-territories')); }
  catch (e) { error.value = e.message || '区域分配加载失败'; }
  finally { loading.value = false; }
}
function requestReload() {
  if (saving.value) return;
  if (dirty.value) { afterDiscard = load; discardOpen.value = true; }
  else load();
}
function discard() { discardOpen.value = false; const action = afterDiscard; afterDiscard = null; action?.(); }
async function save() {
  if (saving.value || !dirty.value) return;
  saving.value = true; error.value = ''; success.value = '';
  try {
    const initial = JSON.parse(baseline.value);
    const items = Object.entries(assignments.value).filter(([uid, value]) => JSON.stringify(value) !== JSON.stringify(initial[uid] || [])).map(([userId, regionCodes]) => ({ userId, regionCodes }));
    accept(await apiPost('/api/crm/sales-territories', { items, revision: data.value.revision, salesOrgRevision: data.value.salesOrgRevision, orgRevision: data.value.orgRevision, regionRevision: data.value.regionRevision }));
    success.value = '区域分配已保存'; emit('saved');
  } catch (e) { error.value = e.message || '保存失败，修改内容已保留'; }
  finally { saving.value = false; }
}
function beforeUnload(event) { if (dirty.value || saving.value) { event.preventDefault(); event.returnValue = ''; } }
watch(dirty, value => emit('dirty-change', value));
onMounted(() => { load(); window.addEventListener('beforeunload', beforeUnload); });
onBeforeUnmount(() => { window.removeEventListener('beforeunload', beforeUnload); emit('dirty-change', false); });
defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => saving.value });
</script>

<template>
  <div class="territories" :aria-busy="loading || saving" :inert="discardOpen || undefined">
    <header class="territory-header">
      <div class="territory-actions">
        <span v-if="dirty" class="text-amber-700 text-xs" role="status">有未保存的修改</span>
        <span v-else-if="success" class="text-emerald-700 text-xs" role="status">{{ success }}</span>
        <button type="button" class="territory-action" :disabled="loading || saving" @click="requestReload"><RefreshCw :size="16" />刷新</button>
        <button type="button" class="territory-action primary" :disabled="loading || saving || !dirty" @click="save"><Save :size="16" />{{ saving ? '保存中…' : '保存' }}</button>
      </div>
    </header>
    <div v-if="error" role="alert" class="territory-error">{{ error }}<button type="button" :disabled="saving" @click="requestReload">重新加载</button></div>
    <div v-if="loading" role="status" class="territory-empty">正在加载人员与区域…</div>
    <div v-else-if="data" class="territory-layout">
      <aside class="territory-people" aria-label="业务员列表">
        <div class="territory-people-title"><div class="territory-people-heading"><Users :size="16" /><h3>业务员</h3><span>{{ people.length }} 人</span></div><div class="territory-search"><Search :size="14" /><input v-model="peopleSearch" aria-label="搜索业务员或部门" placeholder="搜索姓名、部门或拼音" :disabled="saving" /></div></div>
        <div class="territory-scroll">
          <table class="territory-people-table" aria-label="按组织顺序排列的业务员">
            <colgroup><col class="territory-department-column" /><col class="territory-name-column" /><col /></colgroup>
            <thead><tr><th scope="col">部门</th><th scope="col">姓名</th><th scope="col">负责省份</th></tr></thead>
            <tbody v-for="group in personGroups" :key="group.key" :aria-label="group.name">
              <tr v-for="({ person }, index) in group.members" :key="person.userId" :class="{ 'person-selected': selectedUser === person.userId }" @click="choosePerson(person.userId)">
                <th v-if="index === 0" scope="rowgroup" :rowspan="group.members.length" class="territory-department">
                  <span>{{ group.name }}</span><small>({{ group.members.length }}人)</small>
                </th>
                <td><button type="button" :aria-label="`配置${person.name}的区域`" :aria-pressed="selectedUser === person.userId" :disabled="saving" class="territory-person" @click="choosePerson(person.userId)">
                  <span>{{ person.name }}</span>
                </button></td>
                <td class="territory-person-provinces"><div class="territory-province-labels"><span v-for="province in provinceSummaries[person.userId]" :key="province.code" class="territory-province-label" :title="province.description">{{ province.label }}</span><span v-if="!provinceSummaries[person.userId]?.length" class="text-slate-400">—</span></div></td>
              </tr>
            </tbody>
            <tbody v-if="!personGroups.length"><tr><td colspan="3" class="territory-empty">没有匹配的业务员</td></tr></tbody>
          </table>
        </div>
      </aside>
      <section class="territory-editor" aria-label="人员负责区域">
        <div class="territory-editor-title"><h3>{{ currentPerson ? `${currentPerson.name}的负责区域` : '暂无可配置人员' }}</h3><p v-if="currentDepartments" class="territory-current-department">{{ currentDepartments }}</p></div>
        <div class="territory-columns">
          <section v-for="column in columns" :key="column.level" class="territory-column" :aria-label="column.title">
            <div class="territory-column-header"><h4>{{ column.title }}</h4><div class="territory-search"><Search :size="14" /><input v-model="search[column.level]" :aria-label="`搜索${column.level === 'province' ? '省份' : column.level === 'city' ? '城市' : '区县'}`" placeholder="搜索名称、代码或拼音" :disabled="saving" /></div>
            </div>
            <label class="territory-region territory-select-all" :title="search[column.level] ? '全选包含本列搜索隐藏的区域' : undefined">
              <input type="checkbox" :aria-label="column.allLabel" :checked="column.allState === 'full'" :indeterminate="column.allState === 'partial'" :disabled="saving || !currentPerson || !column.allRows.length" @change="changeAll(column, $event.target.checked)" />
              <span>全选</span>
            </label>
            <div class="territory-options">
              <div v-for="row in column.rows" :key="row.code" class="territory-region" :class="{ active: column.active === row.code }">
                <input type="checkbox" :aria-label="`负责${row.path}${row.level === 'province' ? '全省' : row.level === 'city' ? '全市' : ''}`" :checked="state(row.code) === 'full'" :indeterminate="state(row.code) === 'partial'" :disabled="saving || !currentPerson" @change="change(row.code, $event.target.checked); openRegion(row)" />
                <button type="button" :aria-label="`查看${row.path}`" :aria-pressed="column.active === row.code" :disabled="saving" @click="openRegion(row)"><span>{{ row.name }}</span><ChevronRight v-if="row.level !== 'district'" :size="14" /></button>
              </div>
              <p v-if="!column.rows.length" class="territory-empty">{{ search[column.level] ? '无匹配区域' : column.empty }}</p>
            </div>
          </section>
        </div>
      </section>
    </div>
  </div>
  <PlatformUnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false; afterDiscard = null" @confirm="discard" />
</template>

<style scoped>
.territories { --territory-sidebar: clamp(360px,42%,720px); --territory-department-width:96px; --territory-name-width:88px; display:flex; flex-direction:column; gap:12px; height:100%; min-height:0; color:var(--mj-text,#0f172a); font-size:13px; }
.territory-header,.territory-actions,.territory-editor-title { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.territory-header { flex-shrink:0; flex-wrap:wrap; justify-content:flex-end; } h3 { font-size:15px; font-weight:600; } h4 { font-size:13px; font-weight:600; }
.territory-current-department { color:var(--mj-muted,#64748b); font-size:12px; }
.territory-action { display:inline-flex; align-items:center; justify-content:center; gap:6px; height:36px; padding:0 12px; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; }
.territory-action.primary { background:var(--mj-primary,#2563eb); border-color:var(--mj-primary,#2563eb); color:white; }
button:disabled,input:disabled { opacity:.5; cursor:not-allowed; } button:focus-visible,input:focus-visible { outline:2px solid var(--mj-primary,#2563eb); outline-offset:2px; }
.territory-layout { flex:1; display:grid; grid-template-columns:var(--territory-sidebar) minmax(0,1fr); gap:12px; min-height:0; }
.territory-people,.territory-editor { min-width:0; min-height:0; border:1px solid var(--mj-border,#e2e8f0); border-radius:8px; background:white; display:flex; flex-direction:column; overflow:hidden; }
.territory-search { display:flex; align-items:center; gap:6px; min-width:0; color:#94a3b8; padding:0 8px; border:1px solid #e2e8f0; border-radius:4px; background:white; }.territory-search input { min-width:0; width:100%; color:#334155; background:transparent; font-size:12px; height:28px; }
.territory-scroll { overflow:auto; min-height:0; flex:1; }
.territory-people-title { display:flex; align-items:center; justify-content:space-between; gap:12px; min-height:48px; padding:8px 12px; border-bottom:1px solid #e2e8f0; flex-shrink:0; }.territory-people-heading { display:flex; align-items:center; gap:8px; flex-shrink:0; }.territory-people-heading svg { color:#2563eb; }.territory-people-heading h3 { font-size:14px; }.territory-people-heading>span { color:#64748b; font-size:12px; }.territory-people-title .territory-search { width:220px; }
.territory-people-table { width:100%; table-layout:fixed; border-collapse:separate; border-spacing:0; font-size:13px; }.territory-department-column { width:var(--territory-department-width); }.territory-name-column { width:var(--territory-name-width); }.territory-people-table th,.territory-people-table td { border-bottom:1px solid #e2e8f0; border-right:1px solid #e2e8f0; text-align:center; }.territory-people-table tr>:last-child { border-right:0; }.territory-people-table thead th { position:sticky; top:0; z-index:1; height:36px; background:#f8fafc; color:#475569; font-weight:600; }.territory-people-table tbody+tbody tr:first-child>* { border-top:1px solid #cbd5e1; }.territory-people-table .territory-department { padding:10px 8px; vertical-align:middle; color:#334155; font-weight:500; overflow-wrap:anywhere; }.territory-department span,.territory-department small { display:block; }.territory-department small { margin-top:4px; font-size:12px; color:#64748b; font-weight:400; }
.territory-people-table tbody tr { cursor:pointer; }.territory-people-table tbody tr:hover td { background:#f8fafc; }.territory-people-table tbody tr.person-selected td { background:#eff6ff; }.territory-person { display:flex; justify-content:center; align-items:center; width:100%; min-height:40px; padding:8px; border-left:3px solid transparent; overflow-wrap:anywhere; }.territory-person span { font-weight:500; }.territory-person[aria-pressed=true] { color:#2563eb; border-left-color:#2563eb; }.territory-person:focus-visible { outline-offset:-2px; }
.territory-person-provinces { padding:6px 10px; }.territory-province-labels { display:flex; align-items:center; flex-wrap:wrap; gap:4px 6px; text-align:left; }.territory-province-label { padding:2px 6px; border-radius:4px; background:#f1f5f9; color:#475569; font-size:12px; line-height:20px; overflow-wrap:anywhere; }.person-selected .territory-province-label { background:#dbeafe; color:#1d4ed8; }
.territory-editor-title { justify-content:flex-start; flex-wrap:wrap; min-height:48px; padding:8px 14px; border-bottom:1px solid #e2e8f0; flex-shrink:0; }.territory-editor-title h3 { font-size:14px; }
.territory-columns { flex:1; min-height:0; display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); overflow:hidden; }.territory-column { display:flex; flex-direction:column; min-width:0; min-height:0; border-right:1px solid #e2e8f0; }.territory-column:last-child { border-right:0; }.territory-column-header { display:flex; flex-direction:column; align-items:stretch; gap:8px; padding:10px; background:#f8fafc; border-bottom:1px solid #e2e8f0; flex-shrink:0; }.territory-column-header h4 { min-height:20px; overflow-wrap:anywhere; }.territory-column-header .territory-search { width:100%; }
.territory-select-all { min-height:36px; flex-shrink:0; background:white; color:#334155; cursor:pointer; font-weight:500; }
.territory-options { flex:1; min-height:0; overflow:auto; }.territory-options>.territory-empty { padding:16px 10px; }
.territory-region { display:flex; align-items:center; gap:8px; padding:0 10px; border-bottom:1px solid #e5edf6; }.territory-region:hover { background:#f8fafc; }.territory-region.active { background:#eff6ff; }.territory-region input { width:14px; height:14px; flex-shrink:0; accent-color:#2563eb; }.territory-region button { display:flex; align-items:center; gap:4px; flex:1; min-width:0; min-height:36px; padding:7px 0; text-align:left; font-size:13px; }.territory-region button>span { flex:1; min-width:0; overflow-wrap:anywhere; }.territory-region button svg { flex-shrink:0; }
.territory-empty { padding:24px 12px; color:#94a3b8; text-align:center; font-size:13px; }.territory-error { padding:10px 12px; border:1px solid #fecaca; border-radius:8px; background:#fef2f2; color:#b91c1c; }.territory-error button { margin-left:12px; text-decoration:underline; }
@media(max-width:1100px) { .territories { --territory-sidebar:340px; --territory-department-width:80px; --territory-name-width:72px; }.territory-people-title { gap:8px; padding:8px; }.territory-people-title .territory-search { flex:1; }.territory-column-header { padding:8px; }.territory-current-department { width:100%; } }
</style>
