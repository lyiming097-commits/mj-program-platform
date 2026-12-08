<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { ChevronDown, Columns3, EyeOff, GripVertical, Plus, Search, Settings2, Trash2, X } from '@lucide/vue';
import { PlatformDetailDrawer, PlatformTableFilterMenu } from '@platform-ui';

const props = defineProps({
  open: Boolean, views: { type: Array, default: () => [] }, editor: { type: Object, default: null },
  busy: Boolean, loading: Boolean, saveDisabled: Boolean, suspended: Boolean,
  error: { type: String, default: '' }, canManage: Boolean, canReload: Boolean,
  pendingRelease: Boolean, detailPendingRelease: Boolean, lifecycleSupported: Boolean,
});
const emit = defineEmits(['close', 'dirty', 'save', 'select', 'create', 'reload', 'reorder', 'delete']);
const id = useId();
const manager = ref(null), nameInput = ref(null), viewNav = ref(null), fieldScroll = ref(null), saveButton = ref(null);
const activeTab = ref('list'), draftName = ref(''), draftHidden = ref(false), initial = ref(null);
const listDraft = ref({ order: [], visibleKeys: [] }), detailDraft = ref({ order: [], visibleKeys: [] });
const nameError = ref(''), search = ref(''), filter = ref(''), announcement = ref('');
const collapsed = ref(new Set()), filteredCollapsed = ref(new Set());
const drag = ref(null), drop = ref(null), movedField = ref(''), movedView = ref('');
const scrollPositions = { list: 0, detail: 0 };
let fieldTimer, viewTimer, focusedEditor, suppressClick = false, checkboxPointer = false;
const tabs = [{ key: 'list', label: '列表字段' }, { key: 'detail', label: '详情字段' }];
const filterOptions = [{ value: '', label: '全部' }, { value: 'visible', label: '已显示' }, { value: 'hidden', label: '已隐藏' }];
const editedViewId = computed(() => props.editor?.view?.id);
const controlsDisabled = computed(() => props.busy || props.loading || props.suspended);
const fieldsDisabled = computed(() => controlsDisabled.value || !props.canManage);
const fieldEditingDisabled = computed(() => fieldsDisabled.value || (activeTab.value === 'detail' && props.detailPendingRelease));
const viewSortingDisabled = computed(() => fieldsDisabled.value || props.saveDisabled || !props.lifecycleSupported);
const activeDraft = computed(() => activeTab.value === 'list' ? listDraft.value : detailDraft.value);
const filtering = computed(() => Boolean(search.value.trim() || filter.value));
const lastVisible = computed(() => !props.editor?.view?.hidden && props.views.filter(view => !view.hidden).length === 1);
const listDirty = computed(() => JSON.stringify(listDraft.value) !== initial.value?.list);
const detailDirty = computed(() => JSON.stringify(detailDraft.value) !== initial.value?.detail);
const dirty = computed(() => Boolean(initial.value) && (draftName.value.trim() !== initial.value.name
  || draftHidden.value !== initial.value.hidden || listDirty.value || detailDirty.value));
const canSave = computed(() => dirty.value && !fieldsDisabled.value && !props.saveDisabled
  && !(props.detailPendingRelease && detailDirty.value));
const groups = computed(() => {
  const definitions = new Map(((activeTab.value === 'list' ? props.editor?.columns : props.editor?.detailColumns) || []).map(field => [field.key, field]));
  const grouped = new Map();
  for (const key of activeDraft.value.order) {
    const field = definitions.get(key); if (!field) continue;
    const groupKey = activeTab.value === 'list' ? 'list' : field.groupKey || field.group || 'other';
    if (!grouped.has(groupKey)) grouped.set(groupKey, { key: groupKey, label: field.group || '其他字段', columns: [] });
    grouped.get(groupKey).columns.push(field);
  }
  return [...grouped.values()];
});
const shownGroups = computed(() => {
  const selected = new Set(activeDraft.value.visibleKeys);
  const query = search.value.trim().toLocaleLowerCase();
  return groups.value.map(group => ({
    ...group,
    visibleCount: group.columns.filter(field => selected.has(field.key)).length,
    matching: group.columns.filter(field => field.label.toLocaleLowerCase().includes(query)
      && (!filter.value || selected.has(field.key) === (filter.value === 'visible'))),
  })).filter(group => group.matching.length);
});
const matchCount = computed(() => shownGroups.value.reduce((count, group) => count + group.matching.length, 0));
const closedGroups = computed(() => filtering.value ? filteredCollapsed.value : collapsed.value);
function selection(columns, visible) {
  const order = [...new Set((columns || []).map(field => field.key))], selected = new Set(visible || []);
  return { order, visibleKeys: order.filter(key => selected.has(key)) };
}
function partition(selection) {
  const selected = new Set(selection.visibleKeys);
  return [...selection.order.filter(key => selected.has(key)), ...selection.order.filter(key => !selected.has(key))];
}
function payload() {
  return { name: draftName.value.trim(), hidden: draftHidden.value,
    columnOrder: partition(listDraft.value), visibleKeys: listDraft.value.order.filter(key => listDraft.value.visibleKeys.includes(key)), listDirty: listDirty.value,
    detailFieldOrder: detailDraft.value.order, detailVisibleKeys: detailDraft.value.order.filter(key => detailDraft.value.visibleKeys.includes(key)), detailDirty: detailDirty.value };
}
function resetFilters() { search.value = ''; filter.value = ''; filteredCollapsed.value = new Set(); clearDrag(); }
function clearFilters(event) {
  resetFilters(); if (fieldScroll.value) fieldScroll.value.scrollTop = 0;
  if (event?.detail === 0) manager.value?.querySelector('[role="tab"][aria-selected="true"]')?.focus({ preventScroll: true });
}
function focusNewViewName() {
  const editor = props.editor;
  if (!editor?.focusName || editor === focusedEditor || fieldsDisabled.value || !nameInput.value) return false;
  focusedEditor = editor;
  nameInput.value.focus({ preventScroll: true }); nameInput.value.select();
  return true;
}
watch([search, filter], () => { filteredCollapsed.value = new Set(); clearDrag(); if (fieldScroll.value) fieldScroll.value.scrollTop = 0; });
watch(() => props.editor, async (editor, previous) => {
  clearDrag(); if (!editor) return;
  const oldScroll = fieldScroll.value?.scrollTop || 0;
  draftName.value = editor.name; draftHidden.value = editor.view.hidden === true;
  listDraft.value = selection(editor.columns, editor.visibleKeys);
  detailDraft.value = selection(editor.detailColumns, editor.detailVisibleKeys);
  initial.value = { name: editor.name.trim(), hidden: draftHidden.value, list: JSON.stringify(listDraft.value), detail: JSON.stringify(detailDraft.value) };
  nameError.value = '';
  const changed = editor.view.id !== previous?.view?.id;
  if (changed) { activeTab.value = 'list'; resetFilters(); collapsed.value = new Set(); scrollPositions.list = 0; scrollPositions.detail = 0; }
  await nextTick();
  if (editor !== props.editor) return;
  if (fieldScroll.value) fieldScroll.value.scrollTop = changed ? 0 : oldScroll;
  focusNewViewName();
  if (changed) revealView(editor.view.id);
}, { immediate: true });
watch([() => props.open, dirty], ([open, value]) => emit('dirty', open && value), { immediate: true });
watch(() => props.busy, async (busy, wasBusy) => {
  if (!wasBusy || busy || !props.open) return;
  await nextTick();
  if (props.error) clearDrag();
  if (!props.error && focusNewViewName()) return;
  if (document.activeElement === document.body) {
    // Keep keyboard operations inside the drawer without entering a text field.
    (props.error && canSave.value ? saveButton.value : manager.value)?.focus({ preventScroll: true });
  }
});
watch(() => props.views.map(view => view.id).join('|'), async (order, previous) => {
  if (!previous || order === previous || !drag.value?.pendingView) return;
  const key = drag.value.pendingView; clearDrag(); await nextTick(); highlight('view', key); revealView(key);
  [...(viewNav.value?.querySelectorAll('[data-view-id]') || [])].find(row => row.dataset.viewId === key)?.querySelector('.pv-grip')?.focus({ preventScroll: true });
});
onBeforeUnmount(() => { clearTimeout(fieldTimer); clearTimeout(viewTimer); emit('dirty', false); });
function close() { if (!controlsDisabled.value) emit('close'); }
async function submit() {
  if (!props.open || !canSave.value) return;
  const name = draftName.value.trim();
  nameError.value = !name ? '请输入视图名称' : Array.from(name).length > 40 ? '视图名称最多 40 个字'
    : /[\p{Cc}\p{Cs}]/u.test(name) ? '视图名称包含无效字符'
      : props.views.some(view => view.id !== editedViewId.value && view.name.toLocaleLowerCase() === name.toLocaleLowerCase()) ? '已有同名视图，请换一个名称' : '';
  if (nameError.value) { await nextTick(); nameInput.value?.focus({ preventScroll: true }); return; }
  emit('save', payload());
}
function selectTab(key) {
  if (controlsDisabled.value || activeTab.value === key) return;
  scrollPositions[activeTab.value] = fieldScroll.value?.scrollTop || 0;
  activeTab.value = key; resetFilters();
  nextTick(() => { if (fieldScroll.value) fieldScroll.value.scrollTop = scrollPositions[key]; });
}
function tabKeys(event) {
  if (event.isComposing || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  selectTab(event.key === 'Home' ? 'list' : event.key === 'End' ? 'detail' : activeTab.value === 'list' ? 'detail' : 'list');
  nextTick(() => manager.value?.querySelector('[role="tab"][aria-selected="true"]')?.focus());
}
function toggleGroup(key) { const values = new Set(closedGroups.value); values.has(key) ? values.delete(key) : values.add(key); if (filtering.value) filteredCollapsed.value = values; else collapsed.value = values; }
function setFieldVisibility(keys, checked) {
  const selected = new Set(activeDraft.value.visibleKeys);
  for (const key of keys) {
    if (checked) selected.add(key);
    else selected.delete(key);
  }
  activeDraft.value.visibleKeys = activeDraft.value.order.filter(key => selected.has(key));
}
async function toggleField(key, checked) {
  const before = [...(fieldScroll.value?.querySelectorAll('tr[data-field-key]:not([hidden])') || [])].map(row => row.dataset.fieldKey);
  setFieldVisibility([key], checked);
  if (!filter.value) return;
  await nextTick();
  const rows = [...fieldScroll.value.querySelectorAll('tr[data-field-key]:not([hidden])')];
  const next = rows[Math.min(before.indexOf(key), rows.length - 1)];
  (next?.querySelector('input') || manager.value?.querySelector('[role="tab"][aria-selected="true"]'))?.focus({ preventScroll: true });
}
async function toggleGroupFields(group, input) {
  const hadFocus = document.activeElement === input;
  setFieldVisibility(group.columns.map(field => field.key), input.checked);
  if (!hadFocus || !filter.value) return;
  await nextTick();
  if (!input.isConnected && document.activeElement === document.body) {
    manager.value?.querySelector('[role="tab"][aria-selected="true"]')?.focus({ preventScroll: true });
  }
}
function highlight(kind, key) {
  if (kind === 'view') { clearTimeout(viewTimer); movedView.value = key; viewTimer = setTimeout(() => { movedView.value = ''; }, 500); }
  else { clearTimeout(fieldTimer); movedField.value = key; fieldTimer = setTimeout(() => { movedField.value = ''; }, 500); }
}
function revealView(key) {
  const row = [...(viewNav.value?.querySelectorAll('[data-view-id]') || [])].find(row => row.dataset.viewId === key);
  if (!row) return;
  const rect = row.getBoundingClientRect(), parent = viewNav.value.getBoundingClientRect();
  if (rect.top < parent.top) viewNav.value.scrollTop -= parent.top - rect.top;
  else if (rect.bottom > parent.bottom) viewNav.value.scrollTop += rect.bottom - parent.bottom;
}
async function moveField(group, key, to) {
  if (fieldEditingDisabled.value || filtering.value || to < 0 || to >= group.columns.length) return;
  const keys = group.columns.map(field => field.key), from = keys.indexOf(key);
  if (from < 0 || from === to) return;
  const slots = new Set(keys); keys.splice(from, 1); keys.splice(to, 0, key);
  let index = 0; activeDraft.value.order = activeDraft.value.order.map(value => slots.has(value) ? keys[index++] : value);
  highlight('field', key); announcement.value = `${group.columns[from].label}顺序已调整`;
  await nextTick();
  const row = [...fieldScroll.value.querySelectorAll('[data-field-key]')].find(row => row.dataset.fieldKey === key);
  if (!row) return;
  const rect = row.getBoundingClientRect(), parent = fieldScroll.value.getBoundingClientRect();
  const inset = fieldScroll.value.querySelector('thead').offsetHeight + (row.closest('tbody').querySelector('.pv-group')?.offsetHeight || 0);
  if (rect.top < parent.top + inset) fieldScroll.value.scrollTop -= parent.top + inset - rect.top;
  else if (rect.bottom > parent.bottom) fieldScroll.value.scrollTop += rect.bottom - parent.bottom;
  row.querySelector('button')?.focus({ preventScroll: true });
}
function moveView(key, to) {
  if (viewSortingDisabled.value || to < 0 || to >= props.views.length) return;
  const from = props.views.findIndex(view => view.id === key); if (from < 0 || from === to) return;
  drag.value = { pendingView: key }; emit('reorder', { id: key, destination: to });
}
function arrowMove(event, action) { if (!event.isComposing && ['ArrowUp', 'ArrowDown'].includes(event.key)) { event.preventDefault(); event.stopPropagation(); action(event.key === 'ArrowDown' ? 1 : -1); } }
function clearDrag() { drag.value = null; drop.value = null; }
function startDrag(event, kind, key, group = null) {
  const disabled = kind === 'field' ? fieldEditingDisabled.value || filtering.value || checkboxPointer : viewSortingDisabled.value;
  if (disabled || !event.dataTransfer) { event.preventDefault(); return; }
  suppressClick = true; drag.value = { kind, key, group: group?.key }; drop.value = null;
  event.dataTransfer.effectAllowed = 'move'; event.dataTransfer.setData('text/plain', key);
  const bounds = event.currentTarget.getBoundingClientRect(); event.dataTransfer.setDragImage(event.currentTarget, event.clientX - bounds.left, event.clientY - bounds.top);
}
function dragOver(event, kind, key, group = null) {
  drop.value = null;
  const disabled = kind === 'field' ? fieldEditingDisabled.value || filtering.value || drag.value?.group !== group?.key : viewSortingDisabled.value;
  if (disabled || drag.value?.kind !== kind || drag.value.key === key) return;
  event.preventDefault(); event.dataTransfer.dropEffect = 'move';
  const bounds = event.currentTarget.getBoundingClientRect(); drop.value = { kind, key, after: event.clientY >= bounds.top + bounds.height / 2 };
  const area = kind === 'view' ? viewNav.value : fieldScroll.value, rect = area.getBoundingClientRect();
  if (event.clientY < rect.top + (kind === 'field' ? 105 : 0) + 24) area.scrollTop -= 18;
  else if (event.clientY > rect.bottom - 24) area.scrollTop += 18;
}
function dropRow(event, kind, key, index, group = null) {
  if (drop.value?.key !== key || drag.value?.kind !== kind) { clearDrag(); return; }
  event.preventDefault(); const source = drag.value.key;
  const keys = kind === 'view' ? props.views.map(view => view.id) : group.columns.map(field => field.key);
  const from = keys.indexOf(source), target = index + Number(drop.value.after) - Number(from < index);
  clearDrag(); if (kind === 'view') moveView(source, target); else moveField(group, source, target);
}
function dragEnd() { drop.value = null; if (!drag.value?.pendingView) drag.value = null; }
function pointerDown(event) { suppressClick = false; checkboxPointer = Boolean(event.target.closest('label,input')); }
function captureClick(event) { if (suppressClick && event.detail > 0) { event.preventDefault(); event.stopPropagation(); } }
</script>

<template>
  <PlatformDetailDrawer :open="open" :labelled-by="`${id}-title`" :suspended="suspended" :close-on-backdrop="!controlsDisabled" :close-on-escape="!controlsDisabled" restore-focus-prevent-scroll @close="close">
    <div ref="manager" class="pv-manager" tabindex="-1" :aria-busy="busy || loading" @pointerdown.capture="pointerDown" @click.capture="captureClick">
      <header class="pv-header"><Settings2 :size="18" aria-hidden="true" /><h2 :id="`${id}-title`">视图管理</h2><button type="button" class="pv-icon" aria-label="关闭视图管理" :disabled="controlsDisabled" @click="close"><X :size="20" /></button></header>
      <div class="pv-layout">
        <aside class="pv-sidebar">
          <nav ref="viewNav" class="pv-nav" aria-label="产品视图">
            <div v-for="(view,index) in views" :key="view.id" :data-view-id="view.id" class="pv-view-row" :class="{active:editedViewId===view.id,moved:movedView===view.id,'drop-before':drop?.kind==='view'&&drop.key===view.id&&!drop.after,'drop-after':drop?.kind==='view'&&drop.key===view.id&&drop.after}" :draggable="!viewSortingDisabled" @dragstart="startDrag($event,'view',view.id)" @dragend="dragEnd" @dragover="dragOver($event,'view',view.id)" @drop="dropRow($event,'view',view.id,index)">
              <button type="button" class="pv-grip" :aria-label="`拖动排序：${view.name}`" title="整行可拖动排序，键盘 ↑ / ↓ 调整顺序" aria-keyshortcuts="ArrowUp ArrowDown" :disabled="viewSortingDisabled" @keydown="arrowMove($event, offset=>moveView(view.id,index+offset))"><GripVertical :size="14" aria-hidden="true" /></button>
              <button type="button" class="pv-view" :aria-pressed="editedViewId===view.id" :title="view.name" :disabled="fieldsDisabled" @click="emit('select',view.id)"><Columns3 :size="16" aria-hidden="true" /><span class="pv-view-name">{{ view.name }}</span><EyeOff v-if="view.hidden" :size="16" class="pv-eye" aria-label="已隐藏" /></button>
            </div>
          </nav>
          <button type="button" class="pv-new" :disabled="fieldsDisabled || !lifecycleSupported || saveDisabled" @click="emit('create')"><Plus :size="16" aria-hidden="true" />新增视图</button>
        </aside>
        <form class="pv-workspace" novalidate @submit.prevent="submit()">
          <div v-if="editor" class="pv-editor">
            <div class="pv-name-field">
              <div class="pv-name-heading"><label :for="`${id}-name`">视图名称</label><div class="pv-name-actions"><label><input v-model="draftHidden" type="checkbox" :true-value="false" :false-value="true" :disabled="fieldsDisabled || !lifecycleSupported || lastVisible" />显示视图</label><button type="button" class="pv-delete" :disabled="fieldsDisabled || !lifecycleSupported || lastVisible || saveDisabled" @click="emit('delete')"><Trash2 :size="14" aria-hidden="true" />删除视图</button></div></div>
              <input :id="`${id}-name`" ref="nameInput" v-model="draftName" class="pv-name" :disabled="fieldsDisabled" autocomplete="off" placeholder="输入视图名称" :aria-invalid="nameError?'true':undefined" :aria-describedby="nameError?`${id}-name-error`:undefined" @input="nameError=''" @keydown.enter.prevent="!$event.isComposing && submit()" />
              <p v-if="nameError" :id="`${id}-name-error`" class="pv-validation" role="alert">{{ nameError }}</p>
              <p v-if="lastVisible" class="pv-note">至少保留一个显示的视图</p>
              <p v-else-if="!draftHidden && !listDraft.visibleKeys.length" class="pv-note">当前视图没有显示的列表字段，显示视图前建议先配置字段。</p>
            </div>
            <div class="pv-field-heading"><div role="tablist" aria-label="视图字段" class="pv-tabs" @keydown="tabKeys"><button v-for="tab in tabs" :id="`${id}-${tab.key}-tab`" :key="tab.key" type="button" role="tab" :aria-selected="activeTab===tab.key" :aria-controls="`${id}-fields`" :tabindex="activeTab===tab.key?0:-1" :disabled="controlsDisabled" @click="selectTab(tab.key)">{{ tab.label }}<span class="pv-dirty-dot" :class="{dirty:tab.key==='list'?listDirty:detailDirty}" aria-hidden="true" /><span v-if="tab.key==='list'?listDirty:detailDirty" class="sr-only">有未保存的修改</span></button></div><div v-if="filtering" class="pv-filter-info"><span title="清除筛选后可调整顺序">清除筛选后可调整顺序</span><button type="button" :disabled="controlsDisabled" @click="clearFilters">清除筛选</button></div></div>
            <div :id="`${id}-fields`" ref="fieldScroll" class="pv-fields" role="tabpanel" :aria-labelledby="`${id}-${activeTab}-tab`">
              <table aria-label="字段显示与顺序"><colgroup><col style="width:74px" /><col /><col style="width:104px" /></colgroup><thead><tr><th scope="col"><div class="pv-number pv-number-heading"><span>序号</span></div></th><th scope="col">字段名称</th><th scope="col" class="pv-center">显示</th></tr><tr class="pv-filter-row"><th></th><th><label class="pv-search"><Search :size="14" aria-hidden="true" /><input v-model="search" type="search" aria-label="搜索字段名称" placeholder="搜索字段名称" :disabled="controlsDisabled" @keydown.esc="search && $event.stopPropagation()" /></label></th><th><div class="pv-filter"><PlatformTableFilterMenu v-model="filter" :options="filterOptions" aria-label="字段显示筛选" :clearable="false" :disabled="controlsDisabled" toggle-on-click menu-width="150" align-right /></div></th></tr></thead>
                <tbody v-for="group in shownGroups" :key="group.key" :data-group-key="group.key">
                  <tr v-if="activeTab==='detail'" class="pv-group">
                    <th colspan="2" scope="rowgroup"><button type="button" :aria-expanded="!closedGroups.has(group.key)" :disabled="controlsDisabled" @click="toggleGroup(group.key)"><ChevronDown :size="14" :class="{folded:closedGroups.has(group.key)}" aria-hidden="true" />{{ group.label }}<span>显示 {{ group.visibleCount }} / {{ group.columns.length }}</span></button></th>
                    <td class="pv-center">
                      <label class="pv-check-target">
                        <input type="checkbox"
                          :aria-label="`显示${group.label}全部字段`"
                          :checked="group.visibleCount === group.columns.length"
                          :indeterminate.prop="group.visibleCount > 0 && group.visibleCount < group.columns.length"
                          :disabled="fieldEditingDisabled"
                          @change="toggleGroupFields(group, $event.target)" />
                      </label>
                    </td>
                  </tr>
                  <tr v-for="field in group.matching" :key="field.key" :data-field-key="field.key" :hidden="activeTab==='detail'&&closedGroups.has(group.key)" class="pv-field-row" :class="{muted:!activeDraft.visibleKeys.includes(field.key),moved:movedField===field.key,'drop-before':drop?.kind==='field'&&drop.key===field.key&&!drop.after,'drop-after':drop?.kind==='field'&&drop.key===field.key&&drop.after}" :draggable="!fieldEditingDisabled&&!filtering" @dragstart="startDrag($event,'field',field.key,group)" @dragend="dragEnd" @dragover="dragOver($event,'field',field.key,group)" @drop="dropRow($event,'field',field.key,group.columns.indexOf(field),group)"><td><div class="pv-number"><button type="button" class="pv-grip" :aria-label="`拖动排序：${field.label}`" title="整行可拖动排序，键盘 ↑ / ↓ 调整顺序" aria-keyshortcuts="ArrowUp ArrowDown" :disabled="fieldEditingDisabled||filtering" @keydown="arrowMove($event,offset=>moveField(group,field.key,group.columns.indexOf(field)+offset))"><GripVertical :size="14" aria-hidden="true" /></button><span>{{ group.columns.indexOf(field)+1 }}</span></div></td><td>{{ field.label }}</td><td class="pv-center"><label class="pv-check-target" draggable="false"><input type="checkbox" :checked="activeDraft.visibleKeys.includes(field.key)" :aria-label="`显示${field.label}`" :disabled="fieldEditingDisabled" @change="toggleField(field.key,$event.target.checked)" /></label></td></tr>
                </tbody>
              </table><p v-if="!matchCount" class="pv-empty">{{ filtering?'没有符合条件的字段':'暂无可配置字段' }}</p>
            </div>
          </div>
          <p v-else class="pv-empty">{{ loading?'正在加载视图…':'请选择视图' }}</p>
          <div v-if="error" class="pv-error"><p role="alert">{{ error }}</p><button v-if="canReload" type="button" :disabled="controlsDisabled" @click="emit('reload')">加载最新配置</button></div>
          <p v-else-if="pendingRelease" class="pv-note pv-release" role="status">视图配置暂不可保存，相关服务尚未上线。</p>
          <p v-else-if="!lifecycleSupported" class="pv-note pv-release" role="status">隐藏、删除、排序及自动新增需配套服务上线；现有视图的名称和字段可保存。</p>
          <p v-if="detailPendingRelease && activeTab==='detail'" class="pv-note pv-release" role="status">详情字段配置暂不可保存，相关服务尚未上线。</p>
          <footer class="pv-footer"><span role="status">{{ filtering?`匹配 ${matchCount} 项 · `:'' }}显示 {{ activeDraft.visibleKeys.length }} / {{ activeDraft.order.length }}<span v-if="dirty"> · 未保存</span></span><button ref="saveButton" type="submit" class="pv-save" :disabled="!canSave">{{ busy?'正在保存…':'保存当前视图' }}</button></footer>
        </form>
      </div><span role="status" class="sr-only">{{ announcement }}</span>
    </div>
  </PlatformDetailDrawer>
</template>

<style scoped>
:global(.platform-detail-drawer-panel:has(> .pv-manager)) { width:90vw; max-width:680px; }
.pv-manager { display:flex; flex:1; min-height:0; flex-direction:column; background:var(--color-white); color:var(--color-slate-900); font-size:14px; outline:none; }
.pv-manager [hidden] { display:none!important; }
.pv-manager button { cursor:pointer; }
.pv-manager button:disabled { cursor:not-allowed; opacity:.45; }
.pv-manager input[type=checkbox] { width:15px; height:15px; accent-color:var(--color-blue-600); cursor:pointer; }
.pv-manager button:focus-visible,.pv-manager input:focus-visible { outline:2px solid var(--color-blue-600); outline-offset:2px; }
.pv-header { display:flex; flex:none; align-items:center; gap:10px; padding:14px 18px; border-bottom:1px solid var(--color-slate-200); }
.pv-header>svg { color:var(--color-blue-600); }
.pv-header h2 { flex:1; font-size:16px; font-weight:600; }
.pv-icon { display:grid; place-items:center; width:28px; height:28px; border-radius:4px; color:var(--color-slate-500); }
.pv-icon:hover { background:var(--color-blue-50); }
.pv-layout { display:grid; grid-template-columns:168px minmax(0,1fr); flex:1; min-height:0; }
.pv-sidebar { display:flex; flex-direction:column; min-height:0; background:var(--color-slate-50); border-right:1px solid var(--color-slate-200); padding:12px 8px; }
.pv-nav { display:flex; flex:1; min-height:0; flex-direction:column; gap:4px; overflow-y:auto; overscroll-behavior:contain; padding:2px; }
.pv-view-row { display:flex; flex:none; align-items:center; gap:6px; min-width:0; padding:0 4px; border-radius:6px; }
.pv-view-row[draggable=true],.pv-field-row[draggable=true] { cursor:grab; user-select:none; }
.pv-view-row.active,.pv-view-row:hover { background:var(--color-blue-50); }
.pv-view { display:flex; flex:1; min-width:0; align-items:center; gap:10px; padding:9px 4px; color:var(--color-slate-500); text-align:left; cursor:inherit!important; }
.pv-view[aria-pressed=true] { color:var(--color-blue-600); font-weight:500; }
.pv-view svg { flex:none; }
.pv-view-name { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.pv-eye { color:var(--color-slate-500); }
.pv-grip { display:grid; place-items:center; flex:none; width:20px; height:28px; color:var(--color-slate-500); border-radius:4px; cursor:grab!important; }
.pv-new { display:flex; flex:none; align-items:center; gap:8px; margin-top:8px; padding:9px 8px; color:var(--color-slate-500); text-align:left; border-radius:6px; }
.pv-new:enabled:hover { color:var(--color-blue-600); background:var(--color-blue-50); }
.pv-workspace,.pv-editor { display:flex; flex-direction:column; flex:1; min-height:0; min-width:0; }
.pv-editor { padding:18px 18px 0; }
.pv-name-field { display:grid; flex:none; gap:8px; margin-bottom:14px; }
.pv-name-heading,.pv-name-actions { display:flex; align-items:center; justify-content:space-between; gap:12px; }
.pv-name-heading>label,.pv-note { color:var(--color-slate-500); font-size:12px; }
.pv-name-actions label,.pv-delete { display:flex; align-items:center; gap:6px; white-space:nowrap; font-size:12px; }
.pv-delete { padding:4px 6px; color:var(--color-red-700); border-radius:6px; }
.pv-delete:enabled:hover { background:var(--color-red-50); }
.pv-name { width:100%; min-width:0; height:36px; padding:7px 10px; border:1px solid var(--color-slate-200); border-radius:6px; }
.pv-name[aria-invalid=true] { border-color:var(--color-red-600); }
.pv-validation { font-size:12px; color:var(--color-red-700); }
.pv-field-heading { display:flex; flex:none; align-items:stretch; min-width:0; height:36px; gap:12px; margin-bottom:6px; border-bottom:1px solid var(--color-slate-200); }
.pv-tabs { display:flex; flex:none; gap:6px; }
.pv-tabs button { display:flex; align-items:center; gap:6px; padding:0 12px; border-bottom:2px solid transparent; white-space:nowrap; color:var(--color-slate-500); }
.pv-tabs button[aria-selected=true] { border-color:var(--color-blue-600); color:var(--color-blue-600); font-weight:600; }
.pv-dirty-dot { width:6px; height:6px; border-radius:50%; background:var(--color-blue-600); visibility:hidden; }
.pv-dirty-dot.dirty { visibility:visible; }
.pv-filter-info { display:flex; flex:1; min-width:0; align-items:center; justify-content:flex-end; gap:10px; font-size:12px; color:var(--color-slate-500); }
.pv-filter-info>span { min-width:0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.pv-filter-info>button { flex:none; height:26px; padding:0 9px; white-space:nowrap; color:var(--color-amber-700); background:var(--color-amber-100); border:1px solid var(--color-amber-200); border-radius:6px; }
.pv-fields { flex:1; min-height:0; overflow:auto; overscroll-behavior:contain; scrollbar-gutter:stable; padding-bottom:12px; }
.pv-fields table { table-layout:fixed; border-collapse:separate; border-spacing:0; width:100%; }
.pv-fields th,.pv-fields td { padding:4px 7px; text-align:left; }
.pv-fields thead { position:sticky; top:0; z-index:10; background:var(--color-slate-50); }
.pv-fields thead th { height:28px; font-size:12px; font-weight:500; }
.pv-fields thead tr:first-child th { padding-top:6px; padding-bottom:0; }
.pv-fields .pv-filter-row th { height:38px; padding:2px 7px 5px; border-bottom:1px solid var(--color-slate-200); }
.pv-number { display:grid; grid-template-columns:20px 24px; gap:6px; justify-content:center; align-items:center; color:var(--color-slate-500); font-size:12px; font-variant-numeric:tabular-nums; }
.pv-number>span { text-align:center; }
.pv-number-heading { color:inherit; }
.pv-number-heading::before { content:''; }
.pv-center { text-align:center!important; }
.pv-search { display:block; position:relative; min-width:0; }
.pv-search>svg { position:absolute; left:8px; top:50%; transform:translateY(-50%); color:var(--color-slate-500); opacity:.65; pointer-events:none; }
.pv-search input { width:100%; min-width:0; height:30px; padding:0 8px 0 28px; font-size:12px; border:1px solid color-mix(in srgb,var(--color-slate-200) 45%,transparent); border-radius:6px; background:rgb(255 255 255 / 35%); }
.pv-search input::placeholder { color:var(--color-slate-500); opacity:.65; }
.pv-search input:hover { border-color:var(--color-slate-200); }
.pv-filter { width:80px; max-width:100%; margin:auto; }
.pv-filter :deep([data-platform-picker-frame]) { background:rgb(255 255 255 / 35%); border-color:color-mix(in srgb,var(--color-slate-200) 55%,transparent); }
.pv-field-row td { height:40px; border-bottom:1px solid color-mix(in srgb,var(--color-slate-200) 55%,white); overflow-wrap:anywhere; }
.pv-field-row:hover { background:var(--color-blue-50); }
.pv-field-row.muted { color:var(--color-slate-500); }
.pv-check-target { display:inline-flex; align-items:center; justify-content:center; min-width:32px; min-height:32px; }
.pv-group > th,.pv-group > td { position:sticky; top:66px; z-index:5; height:38px; padding:0; border-bottom:1px solid var(--color-slate-200); background:var(--color-white); }
.pv-group .pv-check-target { vertical-align:middle; }
.pv-group button { display:flex; align-items:center; width:100%; gap:10px; min-height:38px; padding:8px 7px; font-size:13px; font-weight:600; }
.pv-group button>span { font-size:12px; font-weight:400; color:var(--color-slate-500); }
.pv-group .folded { transform:rotate(-90deg); }
.drop-before { box-shadow:inset 0 2px var(--color-blue-600); }
.drop-after { box-shadow:inset 0 -2px var(--color-blue-600); }
.pv-field-row.moved,.pv-view-row.moved { background:color-mix(in srgb,var(--color-blue-600) 12%,var(--color-blue-50)); }
.pv-empty { padding:48px 12px; text-align:center; color:var(--color-slate-500); }
.pv-error { flex:none; margin:8px 18px; padding:8px 10px; border-radius:6px; color:var(--color-red-700); background:var(--color-red-50); font-size:12px; }
.pv-error>button { margin-top:4px; color:var(--color-blue-700); }
.pv-release { flex:none; padding:8px 18px; }
.pv-footer { display:grid; flex:none; grid-template-columns:minmax(0,1fr) auto minmax(0,1fr); align-items:center; gap:12px; padding:12px 18px; border-top:1px solid var(--color-slate-200); }
.pv-footer>span { font-size:12px; color:var(--color-slate-500); }
.pv-save { grid-column:2; min-height:36px; padding:7px 14px; border-radius:6px; color:white; background:var(--color-blue-600); white-space:nowrap; }
@media(max-width:900px) { .pv-editor { padding-left:12px; padding-right:12px; } .pv-tabs button { padding:0 8px; font-size:12px; } }
@media(width < 768px) { .pv-layout { grid-template-columns:180px minmax(0,1fr); } }
</style>
