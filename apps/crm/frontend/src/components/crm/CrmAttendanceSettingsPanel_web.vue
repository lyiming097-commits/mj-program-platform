<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Plus, X, Users, ChevronLeft, ChevronRight, Settings, Pencil, RotateCcw } from '@lucide/vue';
import { apiGet, apiPost } from '@/api';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import PlatformConfirmDialog from '@platform-ui/PlatformConfirmDialog.vue';
import CrmAttendanceDialog from './CrmAttendanceDialog_web.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import CrmInlineSearchFilter from './CrmInlineSearchFilter_web.vue';
import { matchesEmployeeSearch } from './employee-search.js';
import { withAttendanceGroupPreview } from './attendance-groups_web.js';

const props = defineProps({ groupManagement: Boolean, titleId: { type: String, default: '' } });
const emit = defineEmits(['open-settings', 'close-settings', 'saved', 'overlay-change', 'busy-change']);
const componentId = useId();
const editorTitleId = `${componentId}-editor-title`, editorFormId = `${componentId}-editor-form`;
const state = ref({ items: [], groups: [], departments: [], canEdit: false });
const loading = ref(false), saving = ref(false), error = ref(''), success = ref('');
const groupId = ref('all'), query = ref(''), department = ref(''), selected = ref([]);
const rowDrafts = ref({}), rowErrors = ref({});
const monthMode = computed(() => !props.groupManagement), month = ref('');
const year = computed(() => Number(month.value.slice(0, 4)) || new Date().getFullYear());
const years = Array.from({ length: 101 }, (_, index) => 2000 + index);
const drawer = ref(''), form = ref({}), initial = ref(''), formError = ref('');
const returnToGroups = ref(false);
const discard = ref(false), confirmation = ref(null);
let requestNumber = 0, pendingLeave = null;
const rowKey = row => `${row.departmentId}:${row.userId}`;
const dirty = computed(() => Object.keys(rowDrafts.value).length > 0 || (Boolean(drawer.value) && drawer.value !== 'groups' && JSON.stringify(form.value) !== initial.value));
const activeGroup = computed(() => state.value.groups.find(g => g.id === groupId.value));
const currentMonth = computed(() => state.value.currentMonth || '');
const nextMonth = computed(() => {
  const [year, m] = currentMonth.value.split('-').map(Number);
  return `${year + (m === 12 ? 1 : 0)}-${String(m % 12 + 1).padStart(2, '0')}`;
});
const visible = computed(() => state.value.items.filter(row => {
  const currentGroupId = props.groupManagement ? rowSettings(row).groupId : row.attendanceGroupId;
  return (groupId.value === 'all' || (groupId.value === 'legacy' ? !currentGroupId : currentGroupId === groupId.value))
    && (!department.value || row.departmentId === department.value)
    && matchesEmployeeSearch(query.value, row);
}));
const tableRows = computed(() => {
  if (!monthMode.value) return visible.value.map(row => ({ row, departmentRowSpan: 1 }));
  const groups = new Map();
  for (const row of visible.value) {
    const key = String(row.departmentId || row.department || '');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return [...groups.values()].flatMap(rows => rows.map((row, index) => ({
    row, departmentRowSpan: index === 0 ? rows.length : 0,
  })));
});
const picked = computed(() => state.value.items.filter(row => selected.value.includes(rowKey(row))));
const visibleSelectedCount = computed(() => visible.value.filter(row => selected.value.includes(rowKey(row))).length);
const allSelected = computed(() => visible.value.length > 0 && visibleSelectedCount.value === visible.value.length);
const someSelected = computed(() => visibleSelectedCount.value > 0 && !allSelected.value);
const departmentOptions = computed(() => state.value.departments.map(d => ({ value: String(d.deptId || d.id), label: d.name, ...d })));
const groupOptions = computed(() => state.value.groups.map(g => ({ value: g.id, label: g.name, disabled: Boolean(g.isPreview) })));
const editableGroupOptions = computed(() => [...groupOptions.value.filter(group => !group.disabled), { value: '', label: '自拟配置' }]);
const groupFilterOptions = computed(() => [...groupOptions.value, { value: 'legacy', label: '自拟配置' }]);
const groupFilter = computed({
  get: () => groupId.value === 'all' ? '' : groupId.value,
  set: value => { groupId.value = value || 'all'; },
});
const hasFilters = computed(() => Boolean(query.value || department.value || (props.groupManagement && groupFilter.value)));
const tableColumnCount = computed(() => (monthMode.value ? 6 : 8) + Number(state.value.canEdit));
const monthOptions = computed(() => Array.from({ length: 12 }, (_, i) => {
  const record = (state.value.months || []).find(row => row.month === i + 1);
  return { month: i + 1, ...(record || {}) };
}));
const sourceLabel = row => ({ manual: monthMode.value ? '本月调整' : '个人设置', group: '已套用分组', legacy: monthMode.value ? '原月度设置' : '个人设置', snapshot: '月初快照', settings: row.configured ? '考勤设置快照' : '考勤设置预览', personal: '个人设置', default: '默认分组', carryover: '原月度设置' }[row.source] || (row.attendanceGroupId ? '已套用分组' : '个人设置'));
const canAdjustMonth = computed(() => month.value <= nextMonth.value);
const isMonthlyCustom = row => row.source === 'manual';
const attendanceRuleName = row => row.isCustom || !row.attendanceGroupId ? '自拟配置' : row.attendanceGroupName;
const rangesLabel = value => value ? value.split(';').join(' / ') : '无';
const parseRanges = value => {
  if (!value) return [];
  const ranges = value.split(';').filter(Boolean).map(x => { const [start, end] = x.split('-'); return { start, end }; });
  if (!ranges.length) return [];
  return [{ start: ranges.map(r => r.start).sort()[0], end: ranges.map(r => r.end).sort().at(-1) }];
};
const packRanges = ranges => ranges.map(r => `${r.start}-${r.end}`).join(';');
const selectedPeople = () => picked.value.map(r => ({ departmentId: r.departmentId, userId: r.userId }));

function rowSettings(row) {
  return rowDrafts.value[rowKey(row)] || {
    groupId: row.attendanceGroupId || '', attendanceRanges: parseRanges(row.attendanceTime),
    requiredVisitCount: row.requiredVisitCount,
  };
}
function updateRow(row, changes, custom = true) {
  if (!state.value.canEdit || saving.value || loading.value) return;
  const key = rowKey(row);
  rowDrafts.value[key] = { ...rowSettings(row), ...changes, ...(custom ? { groupId: '' } : {}) };
  if (!selected.value.includes(key)) selected.value = [...selected.value, key];
  delete rowErrors.value[key]; error.value = ''; success.value = '';
}
function chooseRowGroup(row, value) {
  if (value === '') { updateRow(row, {}); return; }
  const group = state.value.groups.find(item => item.id === value && !item.isPreview);
  if (!group) return;
  updateRow(row, { groupId: group.id, attendanceRanges: parseRanges(group.attendanceTime),
    requiredVisitCount: group.requiredVisitCount }, false);
}
function changeRowTime(row, index, field, value) {
  const ranges = rowSettings(row).attendanceRanges.map(range => ({ ...range }));
  ranges[index][field] = value;
  updateRow(row, { attendanceRanges: ranges });
}
function addRowTime(row) { if (!rowSettings(row).attendanceRanges.length) updateRow(row, { attendanceRanges: [{ start: '', end: '' }] }); }
function removeRowTime(row, index) { updateRow(row, { attendanceRanges: rowSettings(row).attendanceRanges.filter((_, i) => i !== index) }); }
function clearRowDrafts() { rowDrafts.value = {}; rowErrors.value = {}; selected.value = []; }
function requestReload() { guarded(() => { clearRowDrafts(); void load(); }); }
async function applyRowSettings(effectiveMonth) {
  if (!state.value.canEdit || !picked.value.length || saving.value || loading.value) return;
  const rows = picked.value.map(row => {
    const draft = rowSettings(row), count = Number(draft.requiredVisitCount);
    const invalidTime = draft.attendanceRanges.some(r => !/^\d{2}:\d{2}$/.test(r.start) || !/^\d{2}:\d{2}$/.test(r.end) || r.end <= r.start);
    if (invalidTime) rowErrors.value[rowKey(row)] = { field: 'time', message: '请补全时段，结束时间须晚于开始时间' };
    else if (draft.requiredVisitCount === '' || !Number.isInteger(count) || count < 0 || count > 999) rowErrors.value[rowKey(row)] = { field: 'count', message: '拜访次数须为 0–999 的整数' };
    else delete rowErrors.value[rowKey(row)];
    return { departmentId: row.departmentId, userId: row.userId, groupId: draft.groupId,
      attendanceTime: packRanges(draft.attendanceRanges), nonAttendanceTime: '', requiredVisitCount: count };
  });
  const invalid = picked.value.find(row => rowErrors.value[rowKey(row)]);
  if (invalid) {
    error.value = `请完善${invalid.businessperson}的考勤设置后再应用`;
    query.value = ''; department.value = ''; groupId.value = 'all';
    await nextTick();
    const element = document.getElementById(`${componentId}-person-${rowKey(invalid)}`);
    element?.scrollIntoView({ block: 'center' }); element?.querySelector('[aria-invalid="true"]')?.focus();
    return;
  }
  if (!state.value.batchSettingsSupported) {
    error.value = '批量应用接口待统一发布后启用，本页修改已保留。';
    return;
  }
  await mutate({ action: 'batch_settings', effectiveMonth, rows });
}

async function load(targetMonth) {
  const sequence = ++requestNumber;
  const requestedMonth = typeof targetMonth === 'string' ? targetMonth : month.value;
  loading.value = true; error.value = '';
  try {
    const data = await apiGet('/api/crm/attendance-management', { ...(requestedMonth ? { month: requestedMonth } : {}), overview: monthMode.value ? 1 : 0 });
    if (sequence !== requestNumber) return;
    state.value = { ...data, groups: withAttendanceGroupPreview(data.groups || []) }; month.value = data.month;
    if (groupId.value !== 'all' && groupId.value !== 'legacy' && !data.groups.some(g => g.id === groupId.value)) groupId.value = 'all';
    selected.value = [];
  } catch (e) { if (sequence === requestNumber) error.value = e.message || '考勤设置加载失败'; }
  finally { if (sequence === requestNumber) loading.value = false; }
}

function guarded(action) {
  if (saving.value) return;
  if (dirty.value) { pendingLeave = () => { clearRowDrafts(); action(); }; discard.value = true; }
  else action();
}
function closeDrawer() { guarded(() => {
  drawer.value = returnToGroups.value ? 'groups' : '';
  returnToGroups.value = false; form.value = {}; initial.value = ''; formError.value = '';
}); }
function discardChanges() { discard.value = false; const action = pendingLeave; pendingLeave = null; action?.(); }
function openEditor(type, row = null) {
  guarded(() => {
    const targetGroup = type === 'group' ? (row || activeGroup.value) : null;
    const person = type === 'person' ? row : null;
    const source = targetGroup?.pendingRule || targetGroup || person || {};
    returnToGroups.value = drawer.value === 'groups';
    form.value = {
      groupId: targetGroup?.id || '',
      name: source.name || '', requiredVisitCount: source.requiredVisitCount ?? 0,
      attendanceRanges: parseRanges(source.attendanceTime),
      effectiveMonth: type === 'person' ? month.value : type === 'new' ? currentMonth.value : nextMonth.value,
      people: person ? [{ departmentId: person.departmentId, userId: person.userId }] : selectedPeople(),
      personName: person?.businessperson || '',
    };
    if (targetGroup?.pendingMonth) form.value.effectiveMonth = targetGroup.pendingMonth;
    initial.value = JSON.stringify(form.value); drawer.value = type; formError.value = ''; success.value = '';
  });
}
function newGroup() {
  openEditor('new');
}
function openGroupManager() {
  guarded(() => { drawer.value = 'groups'; returnToGroups.value = false; formError.value = ''; success.value = ''; });
}
function resetFilters() {
  query.value = ''; department.value = '';
  if (props.groupManagement) groupId.value = 'all';
}
function toggleAll(checked) {
  if (!state.value.canEdit || loading.value || saving.value) return;
  const keys = new Set(visible.value.map(rowKey));
  selected.value = checked
    ? [...new Set([...selected.value, ...keys])]
    : selected.value.filter(key => !keys.has(key));
}
function togglePerson(row) {
  const key = rowKey(row);
  selected.value = selected.value.includes(key) ? selected.value.filter(x => x !== key) : [...selected.value, key];
}
async function changePeriod(nextYear, nextMonth = Number(month.value.slice(5))) {
  if (loading.value || !month.value || nextYear < 2000 || nextYear > 2100) return;
  await load(`${nextYear}-${String(nextMonth).padStart(2, '0')}`);
}
async function changeYear(event) {
  await changePeriod(Number(event.target.value));
  event.target.value = String(year.value);
}
async function mutate(payload) {
  if (saving.value) return false;
  const clockSpanRule = ['batch_settings', 'save_group', 'month_override'].includes(payload.action);
  if (clockSpanRule && !state.value.clockSpanRuleSupported) {
    const message = '打卡满9小时的新规则需随后台统一发布后才能保存，当前修改已保留。';
    if (drawer.value) formError.value = message; else error.value = message;
    return false;
  }
  saving.value = true; formError.value = ''; error.value = '';
  try {
    const result = await apiPost('/api/crm/attendance-management', {
      ...payload, viewMonth: month.value, revision: state.value.revision, groupRevision: state.value.groupRevision,
      ...(clockSpanRule ? { clockSpanRule: true } : {}),
      includeMonths: monthMode.value,
    });
    if (payload.action === 'batch_settings') {
      for (const row of payload.rows) { delete rowDrafts.value[rowKey(row)]; delete rowErrors.value[rowKey(row)]; }
    }
    state.value = { ...result, groups: withAttendanceGroupPreview(result.groups || []) }; drawer.value = drawer.value === 'groups' || returnToGroups.value ? 'groups' : '';
    returnToGroups.value = false; form.value = {}; initial.value = ''; selected.value = []; confirmation.value = null;
    success.value = payload.action === 'batch_settings' ? `已保存 ${payload.rows.length} 人的考勤设置，${payload.effectiveMonth} 起应用` : '已保存';
    if (groupId.value !== 'all' && groupId.value !== 'legacy' && !result.groups.some(g => g.id === groupId.value)) groupId.value = 'all';
    emit('saved');
    return true;
  } catch (e) {
    const message = e.message || '保存失败，请重试';
    if (drawer.value) formError.value = message; else error.value = message;
    if (confirmation.value) confirmation.value = { ...confirmation.value, error: message };
    return false;
  } finally { saving.value = false; }
}
async function saveForm() {
  const f = form.value;
  if (drawer.value !== 'person' && !f.name.trim()) { formError.value = '请填写分组名称'; return; }
  if (f.attendanceRanges.some(r => !r.start || !r.end || r.end <= r.start)) {
    formError.value = '请填写完整的时间段，结束时间须晚于开始时间'; return;
  }
  if (f.requiredVisitCount === '' || !Number.isInteger(Number(f.requiredVisitCount)) || Number(f.requiredVisitCount) < 0 || Number(f.requiredVisitCount) > 999) {
    formError.value = '要求拜访次数须为 0–999 的整数'; return;
  }
  await mutate({ action: drawer.value === 'person' ? 'month_override' : 'save_group',
    groupId: f.groupId, name: f.name, people: f.people, effectiveMonth: f.effectiveMonth,
    attendanceTime: packRanges(f.attendanceRanges), nonAttendanceTime: '', requiredVisitCount: Number(f.requiredVisitCount) });
}
function deleteGroup(group) {
  confirmation.value = { title: '删除考勤分组', message: `确认删除“${group.name}”？有成员正在使用或待生效的分组不能删除。`, confirmText: '确认删除', payload: { action: 'delete_group', groupId: group.id } };
}
function setDefault(group) {
  if (group.isPreview) return;
  confirmation.value = { title: '设置默认分组', message: `首次或重新进入考勤名单的人员将使用“${group.name}”。现有人员已保存的月度配置保持不变。`, confirmText: '确认设置', payload: { action: 'set_default', groupId: group.id } };
}
watch([groupId, query, department], () => { if (monthMode.value) selected.value = []; });
watch(() => Boolean(drawer.value || discard.value || confirmation.value), value => emit('overlay-change', value), { immediate: true });
watch(saving, value => emit('busy-change', value));
function beforeUnload(event) { if (dirty.value || saving.value) { event.preventDefault(); event.returnValue = ''; } }
onMounted(() => { load(); window.addEventListener('beforeunload', beforeUnload); });
onBeforeUnmount(() => { requestNumber++; window.removeEventListener('beforeunload', beforeUnload); });
defineExpose({ hasPendingChanges: () => dirty.value || saving.value, isBusy: () => saving.value, reload: requestReload, requestLeave: guarded });
</script>

<template>
  <section class="attendance-page" :class="{ 'group-management': groupManagement }" :aria-label="monthMode ? '月度考勤记录' : '考勤设置'">
    <header class="attendance-toolbar">
      <div class="page-heading"><Users :size="18" /><h2 :id="titleId || undefined">{{ monthMode ? '月度记录' : '考勤设置' }}</h2><span class="muted">{{ groupManagement ? visible.length : state.items.length }} 人</span><span v-if="groupManagement && selected.length" class="selection-count">已选 {{ selected.length }} 人</span></div>
      <div class="toolbar-actions">
        <button v-if="monthMode && hasFilters" class="text-button" @click="resetFilters">重置筛选</button>
        <button v-if="monthMode" class="button" :disabled="loading" @click="emit('open-settings')"><Settings :size="15" />考勤设置</button>
        <button class="button" :disabled="loading || saving" @click="requestReload"><RotateCcw :size="15" />刷新</button>
        <button v-if="state.canEdit && !monthMode" class="button primary" :disabled="loading || saving" @click="openGroupManager"><Settings :size="15" />分组管理</button>
        <button v-if="!monthMode" class="icon-button" :disabled="saving" aria-label="关闭考勤设置" @click="emit('close-settings')"><X :size="20" /></button>
      </div>
    </header>
    <div v-if="error" class="message error" role="alert">{{ error }}<button class="text-button" :disabled="saving" @click="requestReload">重新加载</button></div>
    <div v-if="success" class="message success" role="status">{{ success }}</div>
    <div class="attendance-body" :aria-busy="loading">
      <aside v-if="monthMode" class="month-sidebar" aria-label="考勤年月">
        <div class="year-control">
          <button class="year-step" aria-label="上一年" :disabled="loading || !month || year <= 2000" @click="changePeriod(year - 1)"><ChevronLeft :size="16" /></button>
          <select :value="year" aria-label="记录年份" :disabled="loading || !month" @change="changeYear"><option v-for="option in years" :key="option" :value="option">{{ option }}年</option></select>
          <button class="year-step" aria-label="下一年" :disabled="loading || !month || year >= 2100" @click="changePeriod(year + 1)"><ChevronRight :size="16" /></button>
        </div>
        <nav class="month-list" aria-label="年度月份">
          <button v-for="record in monthOptions" :key="record.month" class="month-option" :class="{ active: Number(month.slice(5)) === record.month }" :aria-pressed="Number(month.slice(5)) === record.month" :disabled="loading || !month" @click="changePeriod(year, record.month)"><b>{{ record.month }}月</b><small>{{ record.configured ? `${record.configuredCount} 人已记录` : '未生成记录' }}</small></button>
        </nav>
      </aside>
      <main class="members-panel">
        <div v-if="activeGroup" class="rule-summary">
          <div class="summary-title"><h3>{{ activeGroup.name }}</h3><span v-if="activeGroup.isBuiltin" class="badge">系统内置 · 不可修改</span>
            <div v-if="state.canEdit && !monthMode" class="summary-actions">
              <button v-if="!activeGroup.isDefault && !activeGroup.isPreview" class="text-button" @click="setDefault(activeGroup)">设为默认</button>
              <button v-if="!activeGroup.isBuiltin" class="text-button" @click="openEditor('group')"><Pencil :size="14" />编辑规则</button>
              <button v-if="!activeGroup.isBuiltin && !activeGroup.isDefault" class="text-button danger" @click="deleteGroup(activeGroup)">删除分组</button>
            </div>
          </div>
          <p v-if="activeGroup.isBuiltin" class="muted">{{ activeGroup.excludeFromVisitStats ? '无需考勤，不在拜访视图和本月拜访中展示或统计。' : '无需考勤，无拜访次数要求。' }}{{ activeGroup.isPreview ? '统一发布后可分配人员。' : '可将人员移入或移出此分组。' }}</p>
          <div v-else class="rule-values"><span>考勤时段 <b>{{ rangesLabel(activeGroup.attendanceTime) }}</b></span><span>每月要求拜访 <b>{{ activeGroup.requiredVisitCount }} 次</b></span></div>
          <p v-if="activeGroup.pendingMonth" class="pending">{{ activeGroup.pendingMonth }} 起使用已修改的规则：{{ rangesLabel(activeGroup.pendingRule.attendanceTime) }}，每月拜访 {{ activeGroup.pendingRule.requiredVisitCount }} 次</p>
        </div>
        <div v-if="groupManagement && hasFilters" class="members-toolbar">
          <button class="text-button" @click="resetFilters">重置筛选</button>
        </div>
        <div class="table-scroll" tabindex="0" aria-label="考勤人员表格滚动区域">
          <table class="member-table" aria-label="考勤人员">
            <thead>
              <tr>
                <th v-if="monthMode" scope="col">部门</th>
                <th v-if="groupManagement" class="sequence-column" rowspan="2" scope="col">序号</th>
                <th v-if="groupManagement && state.canEdit" class="check-column" rowspan="2" scope="col"><label class="selection-toggle"><input type="checkbox" aria-label="全选当前筛选人员" :checked="allSelected" :indeterminate="someSelected" :disabled="loading || saving || !visible.length" @change="toggleAll($event.target.checked)" /></label></th>
                <th class="identity-column" rowspan="2" scope="col">身份</th>
                <th scope="col">姓名</th><th v-if="groupManagement" scope="col">部门</th><th v-if="groupManagement" scope="col">考勤分组</th><th scope="col">考勤时段</th><th scope="col">要求拜访</th><th scope="col">{{ monthMode ? '规则来源' : '生效情况' }}</th><th v-if="monthMode && state.canEdit" scope="col">操作</th>
              </tr>
              <tr class="filter-row">
                <td v-if="monthMode"><CrmSearchableSelect v-model="department" class="select-filter" :class="{ 'has-value': department }" :options="departmentOptions" placeholder="" aria-label="筛选部门" search-placeholder="搜索部门" :show-arrow="false" directory-search /></td>
                <td><input v-model="query" type="search" class="name-filter" :class="{ 'has-value': query }" aria-label="搜索考勤人员" title="支持姓名、拼音、员工 ID 搜索" placeholder=" " /></td>
                <td v-if="groupManagement"><CrmSearchableSelect v-model="department" class="select-filter" :class="{ 'has-value': department }" :options="departmentOptions" placeholder="" aria-label="筛选部门" search-placeholder="搜索部门" :show-arrow="false" directory-search /></td>
                <td v-if="groupManagement"><CrmSearchableSelect v-model="groupFilter" class="select-filter" :class="{ 'has-value': groupFilter }" :options="groupFilterOptions" placeholder="" aria-label="筛选考勤分组" search-placeholder="搜索考勤分组" :show-arrow="false" /></td>
                <td colspan="3"></td><td v-if="monthMode && state.canEdit"></td>
              </tr>
            </thead>
            <tbody>
              <tr v-if="loading"><td :colspan="tableColumnCount" class="empty">正在加载考勤设置…</td></tr>
              <tr v-else-if="!visible.length"><td :colspan="tableColumnCount" class="empty">{{ hasFilters ? '没有符合筛选条件的人员' : '此分组暂无人员' }}</td></tr>
              <template v-else><tr v-for="({ row, departmentRowSpan }, index) in tableRows" :id="`${componentId}-person-${rowKey(row)}`" :key="rowKey(row)" :class="{ selected: selected.includes(rowKey(row)) }">
                <td v-if="monthMode && departmentRowSpan" :rowspan="departmentRowSpan" class="department-cell">{{ row.department }}</td>
                <td v-if="groupManagement" class="sequence-column">{{ index + 1 }}</td>
                <td v-if="groupManagement && state.canEdit" class="check-column"><label class="selection-toggle"><input type="checkbox" :aria-label="`选择${row.businessperson}`" :disabled="saving" :checked="selected.includes(rowKey(row))" @change="togglePerson(row)" /></label></td>
                <td class="identity-column"><small v-if="row.isDepartmentManager" class="badge blue">主管</small></td>
                <td class="person-name">{{ row.businessperson }}</td><td v-if="groupManagement">{{ row.department }}</td>
                <td v-if="groupManagement">
                  <CrmInlineSearchFilter v-if="state.canEdit" class="row-group-select" :class="{ 'is-custom': !rowSettings(row).groupId }" :model-value="rowSettings(row).groupId" :options="editableGroupOptions" :label="`${row.businessperson}考勤分组`" :disabled="saving || loading" @update:model-value="chooseRowGroup(row, $event)" />
                  <span v-else class="badge" :class="row.isCustom || !row.attendanceGroupId ? 'orange' : row.attendanceGroupName === '无考勤' ? '' : 'blue'">{{ attendanceRuleName(row) }}</span>
                </td>
                <td class="time-cell">
                  <div v-if="groupManagement && state.canEdit" class="row-time-editor">
                    <div v-for="(range, i) in rowSettings(row).attendanceRanges" :key="i" class="row-time-range">
                      <input type="time" :value="range.start" :aria-label="`${row.businessperson}考勤时段${i + 1}开始`" :aria-invalid="rowErrors[rowKey(row)]?.field === 'time'" :disabled="saving" @input="changeRowTime(row, i, 'start', $event.target.value)" /><span>–</span>
                      <input type="time" :value="range.end" :aria-label="`${row.businessperson}考勤时段${i + 1}结束`" :aria-invalid="rowErrors[rowKey(row)]?.field === 'time'" :disabled="saving" @input="changeRowTime(row, i, 'end', $event.target.value)" />
                      <button type="button" class="row-time-action" :aria-label="`移除${row.businessperson}考勤时段${i + 1}`" :disabled="saving" @click="removeRowTime(row, i)"><X :size="13" /></button>
                    </div>
                    <button v-if="!rowSettings(row).attendanceRanges.length" type="button" class="text-button row-time-add" :aria-label="`新增${row.businessperson}考勤时段`" :disabled="saving" @click="addRowTime(row)"><Plus :size="13" />设置时段</button>
                  </div>
                  <span v-else>{{ rangesLabel(row.attendanceTime) }}</span>
                </td>
                <td><div v-if="groupManagement && state.canEdit" class="row-visit-count"><input type="number" min="0" max="999" step="1" :value="rowSettings(row).requiredVisitCount" :aria-label="`${row.businessperson}要求拜访次数`" :aria-invalid="rowErrors[rowKey(row)]?.field === 'count'" :disabled="saving" @input="updateRow(row, { requiredVisitCount: $event.target.value })" /><span>次</span></div><span v-else>{{ row.requiredVisitCount }} 次</span></td>
                <td v-if="groupManagement"><small v-if="rowErrors[rowKey(row)]" class="row-error" role="alert">{{ rowErrors[rowKey(row)].message }}</small><span v-else-if="rowDrafts[rowKey(row)]" class="badge orange">未应用</span><span v-else class="badge" :class="row.source === 'manual' ? 'orange' : ''">{{ sourceLabel(row) }}</span><small v-if="row.pendingMonth" class="pending block">{{ row.pendingMonth }} 起：{{ row.pendingRule ? attendanceRuleName(row.pendingRule) : row.pendingGroupName }}<template v-if="row.pendingRequiredVisitCount != null"> · {{ row.pendingRequiredVisitCount }} 次</template></small></td>
                <td v-if="monthMode"><span class="badge" :class="isMonthlyCustom(row) ? 'orange' : 'blue'">{{ isMonthlyCustom(row) ? '本月自拟' : attendanceRuleName(row) }}</span></td>
                <td v-if="monthMode && state.canEdit"><button v-if="canAdjustMonth" type="button" class="button month-adjust" @click="openEditor('person', row)">调整本月</button></td>
              </tr></template>
            </tbody>
          </table>
        </div>
      </main>
    </div>

    <footer v-if="state.canEdit && !monthMode" class="attendance-actions" role="group" aria-label="批量应用考勤分组">
      <button type="button" class="button batch-assign" aria-label="本月开始应用" :class="{ primary: selected.length > 0 }" :disabled="!selected.length || !currentMonth || loading || saving" @click="applyRowSettings(currentMonth)">{{ saving ? '应用中…' : '本月开始应用' }}</button>
      <button type="button" class="button batch-assign" aria-label="下月开始应用" :class="{ primary: selected.length > 0 }" :disabled="!selected.length || !currentMonth || loading || saving" @click="applyRowSettings(nextMonth)">{{ saving ? '应用中…' : '下月开始应用' }}</button>
    </footer>

    <component :is="drawer === 'person' ? CrmAttendanceDialog : PlatformDetailDrawer" :open="Boolean(drawer)" :suspended="discard || Boolean(confirmation)" :close-on-backdrop="!saving" :close-on-escape="!saving" :labelled-by="editorTitleId" @close="closeDrawer">
      <div class="attendance-editor">
        <header class="editor-header"><div><h2 :id="editorTitleId">{{ drawer === 'groups' ? '分组管理' : drawer === 'person' ? `${form.personName} · 调整本月` : drawer === 'new' ? '新增考勤分组' : '编辑考勤规则' }}</h2><p class="muted">{{ drawer === 'groups' ? `共 ${state.groups.length} 个分组` : drawer === 'person' ? '仅调整所选月份，不改变个人考勤设置' : '分组仅用于套用，不自动修改个人考勤设置' }}</p></div><div class="toolbar-actions"><button v-if="drawer === 'groups' && state.canEdit" class="button primary" @click="newGroup"><Plus :size="15" />新增分组</button><button class="icon-button" :disabled="saving" :aria-label="drawer === 'groups' ? '关闭分组管理' : '关闭考勤编辑'" @click="closeDrawer"><X :size="20" /></button></div></header>
        <div v-if="drawer === 'groups'" class="editor-content">
          <div class="group-catalog-scroll" tabindex="0" aria-label="分组管理表格滚动区域">
            <table class="group-catalog" aria-label="考勤分组清单">
              <thead><tr><th scope="col">分组名称</th><th scope="col">人数</th><th scope="col">考勤时段</th><th scope="col">要求拜访</th><th scope="col">操作</th></tr></thead>
              <tbody>
                <tr v-for="group in state.groups" :key="group.id">
                  <td><strong>{{ group.name }}</strong><div class="group-labels"><span v-if="group.isBuiltin" class="badge">系统内置</span><span v-if="group.isDefault" class="badge blue">默认</span><span v-if="group.isPreview" class="badge">待发布</span></div><small v-if="group.excludeFromVisitStats" class="block muted">不在拜访视图和本月拜访中展示、统计</small><small v-if="group.pendingMonth" class="pending">{{ group.pendingMonth }} 起有新规则</small></td>
                  <td>{{ group.memberCount }}</td>
                  <td class="catalog-time">{{ rangesLabel(group.attendanceTime) }}</td>
                  <td>{{ group.requiredVisitCount }} 次</td>
                  <td><div class="catalog-actions"><button v-if="!group.isBuiltin" class="text-button" @click="openEditor('group', group)">编辑</button><button v-if="!group.isDefault && !group.isPreview" class="text-button" @click="setDefault(group)">设为默认</button><button v-if="!group.isBuiltin && !group.isDefault" class="text-button danger" @click="deleteGroup(group)">删除</button><span v-if="group.isPreview" class="muted">统一发布后可分配</span><span v-else-if="group.isBuiltin && group.isDefault" class="muted">系统内置，只读</span></div></td>
                </tr>
                <tr v-if="!state.groups.length"><td colspan="5" class="empty">暂无考勤分组</td></tr>
              </tbody>
            </table>
          </div>
        </div>
        <form v-else :id="editorFormId" class="editor-content" @submit.prevent="saveForm">
          <fieldset :disabled="saving" class="editor-section">
            <label v-if="drawer !== 'person'">分组名称<span class="required">*</span><input v-model="form.name" aria-label="分组名称" maxlength="64" /></label>
            <label v-if="drawer === 'person'">调整月份<input :value="form.effectiveMonth" readonly aria-label="调整月份" /></label>
            <fieldset v-else-if="drawer !== 'new'" class="effective-month-options"><legend>生效时间</legend>
              <label :class="{ chosen: form.effectiveMonth === currentMonth }"><input v-model="form.effectiveMonth" type="radio" :name="`${componentId}-effective-month`" :value="currentMonth" />本月开始<span>{{ currentMonth }}</span></label>
              <label :class="{ chosen: form.effectiveMonth === nextMonth }"><input v-model="form.effectiveMonth" type="radio" :name="`${componentId}-effective-month`" :value="nextMonth" />次月开始<span>{{ nextMonth }}</span></label>
            </fieldset>
            <p v-if="drawer === 'group'" class="notice">只修改分组规则；需要调整人员时，请在考勤设置表格选择分组，再点击底部按钮应用。</p>
          </fieldset>
          <fieldset :disabled="saving" class="editor-section">
            <div class="time-editor">
              <div class="section-title"><h3>考勤时间段</h3><button v-if="!form.attendanceRanges?.length" type="button" class="text-button" @click="form.attendanceRanges = [{ start: '', end: '' }]"><Plus :size="14" />设置时段</button></div>
              <p v-if="!form.attendanceRanges?.length" class="muted">未设置考勤时间段</p>
              <div v-for="(range, i) in form.attendanceRanges" :key="i" class="range-row"><input v-model="range.start" type="time" :aria-label="`考勤时间段${i + 1}开始`" /><span>至</span><input v-model="range.end" type="time" :aria-label="`考勤时间段${i + 1}结束`" /><button type="button" class="icon-button danger" :aria-label="`删除考勤时间段${i + 1}`" @click="form.attendanceRanges.splice(i, 1)"><X :size="16" /></button></div>
            </div>
            <label>每月要求拜访次数<input v-model.number="form.requiredVisitCount" type="number" min="0" max="999" step="1" aria-label="每月要求拜访次数" /></label>
          </fieldset>
        </form>
        <div v-if="formError" class="message error" role="alert">{{ formError }}</div>
        <footer v-if="drawer !== 'groups'" class="editor-footer"><button class="button" :disabled="saving" @click="closeDrawer">取消</button><button class="button primary" type="submit" :form="editorFormId" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button></footer>
      </div>
    </component>
    <PlatformUnsavedChangesDialog :open="discard" @cancel="discard = false; pendingLeave = null" @confirm="discardChanges" />
    <PlatformConfirmDialog :open="Boolean(confirmation)" :title="confirmation?.title || ''" :message="confirmation?.message || ''" :confirm-text="confirmation?.confirmText || '确认'" :error="confirmation?.error || ''" :busy="saving" @cancel="confirmation = null" @confirm="mutate(confirmation.payload)" />
  </section>
</template>

<style scoped>
.attendance-page,.attendance-editor{--attn-space:12px;--attn-border:var(--mj-border,#e2e8f0);--attn-muted:var(--mj-muted,#64748b);--attn-primary:var(--mj-primary,#2563eb);font-size:13px;color:var(--mj-text,#0f172a)}
.attendance-page{height:100%;min-height:0;display:flex;flex-direction:column;border:1px solid var(--attn-border);border-radius:8px;background:#fff;overflow:hidden}
.attendance-toolbar,.members-toolbar,.summary-title,.toolbar-actions,.page-heading,.summary-actions,.section-title,.range-row{display:flex;align-items:center;gap:8px}
.attendance-toolbar{padding:var(--attn-space);border-bottom:1px solid var(--attn-border);justify-content:space-between;flex-wrap:wrap;flex-shrink:0}
h2,h3,p{margin:0}h2{font-size:16px;font-weight:650}h3{font-size:14px;font-weight:600}
.muted{color:var(--attn-muted);font-size:12px}
.button,.icon-button{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:34px;border:1px solid var(--attn-border);border-radius:8px;background:#fff;padding:0 12px;white-space:nowrap;font-size:12px;font-weight:600}
.button:hover:enabled{background:#f8fafc;border-color:#94a3b8}
.button.primary{background:var(--attn-primary);border-color:var(--attn-primary);color:#fff}
.button.primary:hover:enabled{background:var(--attn-primary);border-color:var(--attn-primary)}
.button.month-adjust{height:var(--mj-choice-height,26px);padding:0 var(--mj-choice-padding,10px);border-radius:var(--mj-choice-radius,6px);border-color:var(--attn-primary);background:var(--attn-primary);color:#fff;font-weight:500}
.button.month-adjust:hover:enabled{background:var(--mj-primary-hover,#1d4ed8);border-color:var(--mj-primary-hover,#1d4ed8)}
.button.month-adjust:active:enabled{background:var(--color-blue-800,#1e40af);border-color:var(--color-blue-800,#1e40af)}
.button:disabled,.icon-button:disabled{opacity:.5;cursor:not-allowed}
.batch-assign:disabled{background:#f1f5f9;border-color:#e2e8f0;color:#94a3b8;opacity:1}
.icon-button{width:34px;padding:0}
.text-button{display:inline-flex;align-items:center;gap:4px;color:var(--attn-primary);font-size:12px;background:transparent;border:0;white-space:nowrap}
.danger{color:#dc2626}
.attendance-body{display:flex;flex:1;min-height:0;min-width:0}
.attendance-actions{display:flex;flex-shrink:0;justify-content:center;align-items:center;gap:var(--attn-space);padding:var(--attn-space);border-top:1px solid var(--attn-border);background:#fff}
.month-sidebar{width:172px;flex-shrink:0;display:flex;flex-direction:column;min-height:0;background:#f8fafc;border-right:1px solid var(--attn-border)}
.year-control{display:flex;align-items:center;gap:4px;padding:12px 8px;border-bottom:1px solid var(--attn-border);flex-shrink:0}
.year-control select{height:32px;min-width:0;flex:1;background:#fff;border:1px solid var(--attn-border);border-radius:6px;padding:0 4px;color:#0f172a;font-size:13px;font-weight:600}
.year-step{display:flex;align-items:center;justify-content:center;width:24px;height:32px;border-radius:6px;color:#64748b;flex-shrink:0}
.year-step:hover:enabled{background:#e2e8f0}.year-step:disabled{opacity:.4;cursor:not-allowed}
.month-list{display:flex;flex-direction:column;gap:4px;padding:8px;overflow:auto;min-height:0;scrollbar-width:thin}
.month-option{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-shrink:0;min-height:44px;padding:8px;border:1px solid transparent;border-radius:6px;color:#475569;text-align:left}
.month-option small{color:var(--attn-muted);font-size:11px;white-space:nowrap}
.month-option:hover:enabled{background:#eef3f9}.month-option.active{background:#eff6ff;border-color:#bfdbfe;color:#1d4ed8}.month-option.active small{color:#2563eb}
.badge{display:inline-flex;align-items:center;border:1px solid var(--attn-border);background:#f8fafc;color:#64748b;border-radius:5px;padding:2px 6px;font-size:11px;white-space:nowrap;font-weight:500}
.badge.blue{color:#1d4ed8;background:#eff6ff;border-color:#bfdbfe}
.badge.orange,.row-group-select.is-custom :deep(.crm-filter-trigger){color:#b45309;background:#fffbeb;border-color:#fde68a}
.members-panel{display:flex;flex-direction:column;flex:1;min-width:0;min-height:0}
.rule-summary{padding:16px;border-bottom:1px solid var(--attn-border);background:#f8fafc}
.summary-actions{margin-left:auto}
.rule-values{display:flex;gap:12px 24px;flex-wrap:wrap;color:var(--attn-muted);font-size:12px;margin-top:12px}
.rule-values b{color:#334155;font-weight:500;margin-left:6px}
.rule-summary p{margin-top:8px}
.pending{color:#b45309;font-size:12px;line-height:1.6}
.block{display:block;margin-top:4px}
.members-toolbar{padding:12px;flex-wrap:wrap}
.selection-count{color:#1d4ed8;font-size:12px}
.table-scroll{flex:1;min-height:0;overflow:auto;scrollbar-width:thin}
.member-table{width:100%;border-collapse:separate;border-spacing:0;font-size:13px;text-align:left}
.member-table thead{position:sticky;top:0;z-index:1;background:#fff}
.member-table th{background:#f1f5f9;color:#475569;font-size:13px;font-weight:600;white-space:nowrap}
.member-table th,.member-table td{padding:10px 12px;border-bottom:1px solid #e5edf6;vertical-align:middle;text-align:center}
.member-table tr:nth-child(even) td{background:#fafcff}
.member-table tr:hover td,.member-table tr.selected td{background:#eff6ff}
.member-table td.department-cell{background:var(--mj-surface,#fff);border-right:1px solid var(--attn-border);font-weight:500;white-space:nowrap}
.member-table .check-column{width:36px;padding:0 4px}
.selection-toggle{display:flex;align-items:center;justify-content:center;width:100%;min-width:28px;min-height:32px;cursor:pointer;border-radius:6px}
.selection-toggle:hover{background:var(--mj-primary-soft,#eff6ff)}
.member-table .identity-column{width:56px;min-width:56px;padding-inline:6px}
.member-table .sequence-column{width:48px;min-width:48px;text-align:center;color:var(--attn-muted);font-variant-numeric:tabular-nums}
.member-table input[type=checkbox]{width:15px;height:15px;accent-color:var(--attn-primary);vertical-align:middle}
.person-name{font-weight:600;white-space:nowrap}
.time-cell{max-width:240px;min-width:140px;line-height:1.6;font-variant-numeric:tabular-nums}
.row-group-select{min-width:120px}
.row-time-editor{display:flex;flex-direction:column;align-items:center;gap:4px;min-width:222px}
.row-time-range,.row-visit-count{display:flex;align-items:center;justify-content:center;gap:4px}
.row-time-range input,.row-visit-count input{height:30px;border:1px solid var(--attn-border);border-radius:6px;background:#fff;color:var(--mj-text,#0f172a);font:inherit;padding:0 4px}
.row-time-range input{width:91px;min-width:0}
.row-visit-count input{width:64px;text-align:center}
.row-time-action{display:grid;place-items:center;width:22px;height:26px;border-radius:4px;color:var(--attn-muted)}
.row-time-action:hover:enabled{background:var(--mj-primary-soft,#eff6ff);color:var(--attn-primary)}
.row-time-add{align-self:flex-end;min-height:22px}
.row-time-editor input:disabled,.row-visit-count input:disabled{background:#f8fafc;color:var(--attn-muted)}
.row-time-editor [aria-invalid=true],.row-visit-count [aria-invalid=true]{border-color:#dc2626}
.row-error{display:block;color:#dc2626;font-size:12px;line-height:1.5;min-width:110px}
.empty{text-align:center;color:var(--attn-muted);height:120px}
.message{padding:10px 12px;font-size:12px;display:flex;gap:12px;flex-shrink:0}
.message.error{color:#be123c;background:#fff1f2}
.message.success{color:#047857;background:#ecfdf5}
.group-management{border:0;border-radius:0}
.group-management .member-table{min-width:800px}
.group-management .member-table th,.group-management .member-table td{text-align:center}
.group-management .name-filter,.group-management .select-filter :deep(.crm-searchable-select__input){text-align:center}
.attendance-editor{height:100%;min-height:0;display:flex;flex-direction:column}
.editor-header{display:flex;align-items:center;justify-content:space-between;padding:16px;background:#fff;border-bottom:1px solid var(--attn-border)}
.editor-header p{margin-top:5px}
.editor-content{padding:16px;overflow:auto;flex:1;min-height:0}
.group-catalog-scroll{overflow:auto;border:1px solid var(--attn-border);border-radius:8px;background:#fff}
.group-catalog{width:100%;min-width:600px;border-collapse:collapse;font-size:13px;text-align:left}
.group-catalog th,.group-catalog td{padding:12px;border-bottom:1px solid var(--attn-border);vertical-align:middle}
.group-catalog th{background:#f8fafc;color:#64748b;font-size:12px;white-space:nowrap}
.group-catalog tbody tr:last-child td{border-bottom:0}
.group-catalog strong{font-weight:600;white-space:nowrap}
.group-labels{display:flex;gap:4px;margin-top:4px}
.catalog-time{min-width:140px;max-width:220px;line-height:1.6}
.catalog-actions{display:flex;gap:10px;flex-wrap:wrap;min-width:110px}
.editor-section{display:flex;flex-direction:column;gap:16px;padding:16px;background:#fff;border:1px solid var(--attn-border);border-radius:8px;margin-bottom:12px;min-width:0}
.editor-section label{display:block;color:#475569;font-size:12px;font-weight:600}
.editor-section label>input,.editor-section label>select{display:block;width:100%;height:36px;border:1px solid #cbd5e1;border-radius:8px;padding:0 10px;margin-top:8px;background:#fff;color:#0f172a;font-size:14px;font-weight:400}
.editor-section label>div{margin-top:8px}
.required{color:#dc2626;margin-left:4px}
.notice{padding:10px 12px;background:#eff6ff;color:#1d4ed8;border:1px solid #bfdbfe;border-radius:8px;font-size:12px;line-height:1.7}
.effective-month-options{border:0;padding:0;display:flex;gap:8px;min-width:0}
.effective-month-options legend{font-size:12px;font-weight:600;color:#475569;margin-bottom:8px}
.effective-month-options label{display:flex;flex:1;align-items:center;gap:6px;flex-wrap:wrap;padding:10px;border:1px solid var(--attn-border);border-radius:8px;cursor:pointer}
.effective-month-options label.chosen{border-color:#93c5fd;background:#eff6ff;color:#1d4ed8}
.effective-month-options label span{font-weight:400;color:var(--attn-muted);font-size:11px}
.editor-section .effective-month-options input,.editor-section .follow-group input{display:inline-block;width:14px;height:14px;margin:0;padding:0;accent-color:var(--attn-primary)}
.editor-section label.follow-group{display:flex;align-items:center;gap:6px}
.section-title{justify-content:space-between;margin-bottom:10px}
.range-row{margin:8px 0}
.range-row input{height:36px;min-width:0;width:120px;border:1px solid var(--attn-border);border-radius:6px;padding:0 8px}
.editor-footer{padding:12px;background:#fff;border-top:1px solid var(--attn-border);display:flex;gap:12px;justify-content:center}
.editor-footer .button{min-width:80px}button:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid #60a5fa;outline-offset:2px}
.member-table .filter-row td{padding:4px 10px;background:#fff;border-right:1px solid var(--attn-border)}
.name-filter,.select-filter{width:100%;min-width:120px}
.name-filter,.select-filter :deep(.crm-searchable-select__control){height:30px;border:1px solid #d8e2ee;border-radius:8px;background:linear-gradient(180deg,#fff 0%,#f8fafc 100%);box-shadow:inset 0 1px 0 #fff,0 1px 2px rgb(15 23 42 / 4%);color:#475569;font-size:12px}
.name-filter{padding:0 8px;outline:none}
.select-filter :deep(.crm-searchable-select__input){padding-left:8px;font-size:12px;font-weight:500}
.name-filter.has-value,.select-filter.has-value :deep(.crm-searchable-select__control){border-color:#60a5fa;background:linear-gradient(180deg,#eff6ff 0%,#dbeafe 100%);color:#1d4ed8}
.name-filter:focus{border-color:#93c5fd;box-shadow:0 0 0 2px #dbeafe}
@media(max-width:1100px){.member-table th,.member-table td{padding:10px 8px}.summary-title{flex-wrap:wrap}.toolbar-actions{flex-wrap:wrap}}
</style>
