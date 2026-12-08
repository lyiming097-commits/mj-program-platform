<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { GripVertical, Plus, Search } from '@lucide/vue';
import { PlatformTableFilterMenu } from '@platform-ui';
import { apiDelete, apiGet, apiPatch, apiPost } from '@/api';
import DevManagementDetailDrawer from './DevManagementDetailDrawer.vue';
import UnsavedChangesDialog from './UnsavedChangesDialog.vue';
import { accessMemberIds, memberSummary } from './material-permission-members.js';

const props = defineProps({ active: Boolean, identity: String, guard: Function, suspended: Boolean, parentBusy: Boolean, employees: { type: Array, default: () => [] } });
const emit = defineEmits(['dirty-change', 'busy-change', 'confirm-open-change', 'saved', 'snapshot', 'access']);
const endpoint = '/api/dev-management/material-definitions';
const rows = ref([]), catalogRevision = ref(0), canManage = ref(false), loading = ref(false), saving = ref(false);
const error = ref(''), message = ref(''), supported = ref(false), search = ref('');
const deleteSupported = ref(false);
const areas = ref([]), types = ref([]), statuses = ref(['active']);
const areaOptions = [{ value: 'production', label: '生产资料' }, { value: 'development', label: '开发资料' }];
const typeOptions = [{ value: 'main', label: '默认主干' }, { value: 'collection', label: '默认资料夹' }];
const statusOptions = [{ value: 'active', label: '启用' }, { value: 'inactive', label: '已停用' }];
const editor = ref(null), original = ref('');
const tableScroll = ref(null), dragged = ref(null), dropTarget = ref(null);
let scrollFrame = 0, pointerY = 0;
const handles = new Map();
const restoreHandleId = ref('');
const confirm = ref(null), nameInput = ref(null), conflicts = ref([]);
let epoch = 0, saveEpoch = 0, disposed = false, loaded = false;
const primary = 'inline-flex items-center justify-center gap-2 h-9 rounded-md bg-blue-600 px-3 text-sm text-white disabled:opacity-50';
const secondary = 'inline-flex items-center justify-center gap-2 h-9 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-700 disabled:opacity-50';
const inputClass = 'h-9 rounded-md border border-slate-300 bg-white px-2 text-sm';
const dirty = computed(() => Boolean(editor.value && JSON.stringify(editor.value) !== original.value));
const busy = computed(() => loading.value || saving.value || props.parentBusy);
const canSave = computed(() => supported.value && canManage.value && !busy.value && Boolean(editor.value?.name.trim()) && dirty.value);
const displayed = computed(() => rows.value.filter(row => (!statuses.value.length || statuses.value.includes(row.isActive ? 'active' : 'inactive'))
  && (!areas.value.length || areas.value.includes(row.materialArea)) && (!types.value.length || types.value.includes(row.kind))
  && row.name.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())));
const hasFilters = computed(() => Boolean(search.value || areas.value.length || types.value.length || statuses.value.length !== 1 || statuses.value[0] !== 'active'));
const canReorder = computed(() => props.active && supported.value && canManage.value && !busy.value && !editor.value && !confirm.value && !props.suspended);
function resetFilters() { search.value = ''; areas.value = []; types.value = []; statuses.value = ['active']; }
const areaName = value => value === 'production' ? '生产资料' : '开发资料';
function guarded(action) { if (props.guard) props.guard(action); else action(); }
function current(stamp) { return !disposed && props.active && stamp === epoch; }
function discardChanges() { editor.value = null; confirm.value = null; error.value = ''; conflicts.value = []; }
async function load() {
  const stamp = ++epoch; loading.value = true; error.value = ''; conflicts.value = [];
  try {
    const data = await apiGet(endpoint);
    if (!current(stamp)) return;
    rows.value = data.items; catalogRevision.value = data.catalogRevision; canManage.value = data.canManageDefinitions === true;
    supported.value = true; loaded = true; emit('snapshot', data);
    deleteSupported.value = data.capabilities?.delete === true;
    return true;
  } catch (reason) {
    if (!current(stamp)) return;
    supported.value = false; emit('snapshot', { management: null });
    error.value = reason.status === 404 ? '统一默认项管理服务尚未发布，新增、修改和排序暂不可用。请刷新重试。' : reason.message || '默认项加载失败，请重试';
    canManage.value = false; deleteSupported.value = false;
    return false;
  } finally { if (stamp === epoch) loading.value = false; }
}
function edit(row = null) {
  if (!canManage.value || busy.value) return;
  guarded(async () => {
    discardChanges();
    editor.value = { id: row?.id || '', revision: row?.revision, kind: row?.kind || 'main', name: row?.name || '', materialArea: row?.materialArea || 'production', isActive: row?.isActive ?? true, productCount: row?.productCount || 0 };
    original.value = JSON.stringify(editor.value);
    await nextTick(); nameInput.value?.focus();
  });
}
async function perform(action) {
  if (busy.value || !canManage.value) return;
  const stamp = epoch, operation = ++saveEpoch; saving.value = true; error.value = ''; conflicts.value = []; message.value = '';
  try {
    await action();
    if (!current(stamp)) return;
    discardChanges(); message.value = '配置已保存，关联产品已同步';
    await load(); emit('saved');
  } catch (reason) {
    if (!current(stamp)) return;
    error.value = reason.status === 409 ? `${reason.message || '配置冲突'}。输入已保留，请重新加载并核对后再保存。` : reason.message || '保存失败，输入已保留';
    conflicts.value = reason.data?.conflicts || [];
    confirm.value = null;
  } finally { if (operation === saveEpoch) saving.value = false; }
}
function save() {
  if (!canSave.value) return;
  const draft = { ...editor.value, name: editor.value.name.trim() };
  if (!draft.name || draft.name.length > 255 || /[\\/:*?"<>|\u0000-\u001f]/.test(draft.name) || ['.', '..'].includes(draft.name) || draft.name.endsWith('.')) {
    error.value = '名称须为 1–255 个字符，不能包含路径或特殊字符，也不能以句点结尾'; nameInput.value?.focus(); return;
  }
  const action = () => perform(() => draft.id ? apiPatch(`${endpoint}/${draft.id}`, { revision: draft.revision, name: draft.name, kind: draft.kind, materialArea: draft.materialArea, isActive: draft.isActive, confirmed: true })
    : apiPost(endpoint, { catalogRevision: catalogRevision.value, name: draft.name, kind: draft.kind, materialArea: draft.materialArea }));
  if (!draft.id) action();
  else confirm.value = { title: '确认同步默认项', text: `本次修改将同步 ${draft.productCount} 个已有产品。名称为“${draft.name}”，归属${areaName(draft.materialArea)}，状态为${draft.isActive ? '启用' : '停用'}。版本、文件及关联全部保留；停用后只读查看。`, action };
}
function requestDelete(row) {
  if (!supported.value || !canManage.value || busy.value || props.suspended) return;
  if (!deleteSupported.value) { error.value = '默认项删除服务尚未发布，暂时无法删除。'; return; }
  guarded(() => {
    clearDrag(); discardChanges(); message.value = '';
    confirm.value = { kind: 'delete', title: '确认删除默认项', id: row.id, revision: row.revision,
      catalogRevision: catalogRevision.value, name: row.name,
      text: `删除“${row.name}”将同步移除 ${row.productCount} 个产品中的空入口，后续产品不再自动创建此项。存在版本、分支、目录或文件时拒绝删除；历史审计保留。`, action: remove };
  });
}
async function remove() {
  const target = confirm.value;
  if (target?.kind !== 'delete' || busy.value || !canManage.value || !deleteSupported.value) return;
  const stamp = epoch, operation = ++saveEpoch;
  saving.value = true; error.value = ''; target.error = '';
  try {
    await apiDelete(`${endpoint}/${target.id}`, { body: { revision: target.revision, catalogRevision: target.catalogRevision, confirmed: true } });
    if (!current(stamp)) return;
    confirm.value = null; message.value = `已删除“${target.name}”，关联产品的空入口已同步移除`;
    const refreshStamp = epoch + 1;
    await load();
    if (!current(refreshStamp) || operation !== saveEpoch) return;
    emit('saved');
    await nextTick(); tableScroll.value?.focus({ preventScroll: true });
  } catch (reason) {
    if (!current(stamp)) return;
    if (reason.status === 403) {
      confirm.value = null; canManage.value = false;
      error.value = reason.message || '删除权限已被撤销，请刷新核对。';
      emit('saved');
    } else if (reason.status === 409 && reason.data?.code !== 'MATERIAL_DEFINITION_NOT_EMPTY') {
      confirm.value = null;
      await load();
      if (current(epoch) && operation === saveEpoch) error.value = '配置已变化，列表已刷新。请核对后重新选择删除。';
    } else {
      const details = (reason.data?.conflicts || []).map(item => `产品 ${item.productArchiveId}：${item.branchCount || 0} 个分支、${item.versionCount || 0} 条版本、${item.folderCount || 0} 个目录、${item.fileCount || 0} 个文件`).join('；');
      target.error = [reason.status === 404 || reason.status === 405 ? '默认项已不存在，或删除服务尚未发布，请刷新核对。' : reason.message || '删除失败，请重试', details].filter(Boolean).join('。');
    }
  } finally { if (operation === saveEpoch) saving.value = false; }
}
function clearDrag() {
  dragged.value = null; dropTarget.value = null;
  cancelAnimationFrame(scrollFrame); scrollFrame = 0;
}
function dragEscape(event) {
  if (event.key !== 'Escape' || !dragged.value) return;
  const id = dragged.value.id;
  event.preventDefault(); event.stopPropagation(); clearDrag();
  handles.get(id)?.focus({ preventScroll: true });
}
function startDrag(row, event) {
  if (!canReorder.value) { event.preventDefault(); return; }
  dragged.value = row; dropTarget.value = null;
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', row.id);
  const element = event.currentTarget.closest('tr');
  if (element) event.dataTransfer.setDragImage(element, 24, element.offsetHeight / 2);
}
function markTarget(row, event) {
  if (!canReorder.value || !dragged.value || dragged.value.materialArea !== row.materialArea || dragged.value.id === row.id) {
    dropTarget.value = null;
    if (dragged.value && event.dataTransfer) event.dataTransfer.dropEffect = 'none';
    return;
  }
  event.preventDefault();
  event.dataTransfer.dropEffect = 'move';
  const bounds = event.currentTarget.getBoundingClientRect();
  dropTarget.value = { id: row.id, placement: event.clientY < bounds.top + bounds.height / 2 ? 'before' : 'after' };
}
function scrollDrag(event) {
  if (!dragged.value || !canReorder.value) return;
  pointerY = event.clientY;
  if (scrollFrame) return;
  const tick = () => {
    scrollFrame = 0;
    const element = tableScroll.value;
    if (!dragged.value || !canReorder.value || !element) return;
    const bounds = element.getBoundingClientRect();
    const edge = 48, step = 12;
    const delta = pointerY < bounds.top + edge ? -step : pointerY > bounds.bottom - edge ? step : 0;
    if (pointerY < bounds.top || pointerY > bounds.bottom) { dropTarget.value = null; return; }
    if (delta) { element.scrollTop += delta; dropTarget.value = null; }
    scrollFrame = requestAnimationFrame(tick);
  };
  scrollFrame = requestAnimationFrame(tick);
}
function stopScroll() { cancelAnimationFrame(scrollFrame); scrollFrame = 0; dropTarget.value = null; }
async function place(row, target, placement) {
  if (!canReorder.value || !target || target.materialArea !== row.materialArea || row.id === target.id) return;
  const siblings = rows.value.filter(item => item.materialArea === row.materialArea).sort((a,b) => a.sortOrder-b.sortOrder || a.id.localeCompare(b.id));
  const next = siblings.filter(item => item.id !== row.id);
  next.splice(next.findIndex(item => item.id === target.id) + (placement === 'after' ? 1 : 0), 0, row);
  if (next.every((item, index) => item.id === siblings[index].id)) return;
  const previous = rows.value, stamp = epoch, operation = ++saveEpoch;
  const order = new Map(next.map((item, index) => [item.id, index]));
  rows.value = rows.value.map(item => order.has(item.id) ? { ...item, sortOrder: order.get(item.id) } : item)
    .sort((a,b) => b.materialArea.localeCompare(a.materialArea) || a.sortOrder-b.sortOrder);
  saving.value = true; error.value = ''; message.value = `正在保存“${row.name}”的顺序…`;
  try {
    const data = await apiPost(`${endpoint}/reorder`, { catalogRevision: catalogRevision.value, materialArea: row.materialArea, ids: next.map(item => item.id) });
    if (!current(stamp)) return;
    rows.value = data.items; catalogRevision.value = data.catalogRevision; canManage.value = data.canManageDefinitions === true; emit('snapshot', data);
    message.value = `已将“${row.name}”移至${areaName(row.materialArea)}第 ${order.get(row.id) + 1} 项`;
    emit('saved');
  } catch (reason) {
    if (!current(stamp)) return;
    rows.value = previous; message.value = '';
    if (reason.status === 409) {
      await load();
      if (current(epoch) && operation === saveEpoch) error.value = supported.value ? '配置顺序已变化，列表已刷新，请核对后重新排序。' : '配置顺序已变化，刷新失败，请重新加载后再排序。';
    } else error.value = reason.message || '排序保存失败，已恢复原顺序';
  } finally {
    if (operation === saveEpoch) {
      saving.value = false;
      restoreHandleId.value = row.id;
    }
  }
}
function drop(row, event) {
  const source = dragged.value, target = dropTarget.value;
  clearDrag();
  if (!source || !canReorder.value || source.materialArea !== row.materialArea) return;
  event.preventDefault();
  // Recompute placement after edge scrolling, which deliberately clears stale targets.
  const bounds = event.currentTarget.getBoundingClientRect();
  const placement = target?.id === row.id ? target.placement : event.clientY < bounds.top + bounds.height/2 ? 'before' : 'after';
  void place(source, row, placement);
}
function orderKey(row, event) {
  if (!['ArrowUp', 'ArrowDown'].includes(event.key) || !canReorder.value) return;
  event.preventDefault();
  const visible = displayed.value.filter(item => item.materialArea === row.materialArea);
  const target = visible[visible.findIndex(item => item.id === row.id) + (event.key === 'ArrowUp' ? -1 : 1)];
  if (target) void place(row, target, event.key === 'ArrowUp' ? 'before' : 'after');
}
onMounted(() => document.addEventListener('keydown', dragEscape, true));
watch([busy, restoreHandleId], async ([locked, id]) => {
  if (locked || !id) return;
  await nextTick();
  if (!disposed && props.active && !busy.value) handles.get(id)?.focus({ preventScroll: true });
  restoreHandleId.value = '';
});
watch(dirty, value => emit('dirty-change', value), { immediate: true });
watch(busy, value => emit('busy-change', value), { immediate: true });
watch(confirm, value => emit('confirm-open-change', Boolean(value)), { immediate: true });
watch(() => props.active, value => { if (value && !loaded) void load(); if (!value) { clearDrag(); epoch++; loading.value = false; loaded = false; } }, { immediate: true });
watch(() => props.identity, () => { clearDrag(); restoreHandleId.value = ''; resetFilters(); supported.value = false; deleteSupported.value = false; epoch++; saveEpoch++; saving.value = false; loading.value = false; loaded = false; rows.value = []; canManage.value = false; discardChanges(); if (props.active) void load(); });
onBeforeUnmount(() => { disposed = true; epoch++; clearDrag(); handles.clear(); document.removeEventListener('keydown', dragEscape, true); });
defineExpose({ dirty, busy, canSave, save, discardChanges, refresh: load });
</script>

<template>
  <section class="flex min-h-0 flex-1 flex-col gap-3" aria-label="管理主干和资料夹" :aria-busy="busy">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <p class="text-xs leading-5 text-slate-500">仅产品档案共用默认配置，各产品内容独立。拖动手柄调整同资料区内顺序。</p>
      <div class="flex max-w-full flex-wrap items-center gap-2">
        <slot name="toolbar" />
        <button v-if="hasFilters" type="button" :class="secondary" :disabled="busy" @click="resetFilters">重置筛选</button>
        <button v-if="supported && canManage" type="button" :class="primary" :disabled="busy" @click="edit()"><Plus :size="16" />新增默认项</button>
      </div>
    </div>
    <p v-if="loading" role="status" class="text-sm text-slate-500">正在加载默认项…</p>
    <p v-if="message" role="status" class="text-sm text-emerald-700">{{ message }}</p>
    <p v-if="error && !editor" role="alert" class="rounded bg-red-50 p-3 text-sm text-red-700">{{ error }}</p>
    <div v-if="supported" ref="tableScroll" class="min-h-0 flex-1 overflow-auto border-t border-slate-200" role="region" aria-label="默认项列表，可横向和纵向滚动" tabindex="0" @dragover="scrollDrag" @dragleave="event => { if (!event.currentTarget.contains(event.relatedTarget)) stopScroll(); }">
      <table class="definition-table w-full text-left text-sm" aria-label="默认主干和资料夹">
        <thead class="sticky top-0 z-10 bg-slate-50 text-xs text-slate-500"><tr>
          <th v-if="canManage" scope="col" class="w-10"><span class="sr-only">拖动排序</span></th>
          <th scope="col" class="w-44">
            <label class="flex flex-col gap-2"><span>名称</span><span class="relative"><Search :size="14" class="pointer-events-none absolute left-2 top-2 text-slate-400" /><input v-model="search" type="search" aria-label="筛选名称" placeholder="搜索名称" class="h-8 w-full min-w-0 rounded-md border border-slate-200 bg-white pl-7 pr-2 text-xs font-normal text-slate-700 focus:border-blue-500 focus:outline-none" :disabled="busy || Boolean(dragged)" /></span></label>
          </th>
          <th scope="col"><span class="mb-2 block">类型</span><PlatformTableFilterMenu v-if="active" v-model="types" :options="typeOptions" multiple commit-on-select placeholder="全部类型" aria-label="筛选类型" :disabled="busy || Boolean(dragged)" :menu-width="220" /></th>
          <th scope="col"><span class="mb-2 block">资料区</span><PlatformTableFilterMenu v-if="active" v-model="areas" :options="areaOptions" multiple commit-on-select placeholder="全部资料区" aria-label="筛选资料区" :disabled="busy || Boolean(dragged)" :menu-width="220" /></th>
          <th scope="col" class="w-14">顺序</th>
          <th scope="col"><span class="mb-2 block">状态</span><PlatformTableFilterMenu v-if="active" v-model="statuses" :options="statusOptions" multiple commit-on-select placeholder="全部状态" aria-label="筛选状态" :disabled="busy || Boolean(dragged)" :menu-width="200" /></th>
          <th scope="col" class="w-20">关联产品</th><th scope="col" class="w-60">读写权限</th><th scope="col" class="w-28">操作</th>
        </tr></thead>
        <tbody><tr v-for="row in displayed" :key="row.id" :data-definition-id="row.id" class="border-b border-slate-100 hover:bg-blue-50/40" :class="{ 'opacity-40': dragged?.id === row.id, 'definition-drop-before': dropTarget?.id === row.id && dropTarget.placement === 'before', 'definition-drop-after': dropTarget?.id === row.id && dropTarget.placement === 'after' }" @dragover="markTarget(row, $event)" @drop="drop(row, $event)">
          <td v-if="canManage"><button :ref="element => { if (element) handles.set(row.id, element); else handles.delete(row.id); }" type="button" class="definition-drag-handle inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 focus-visible:outline-2 focus-visible:outline-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :draggable="canReorder" :disabled="!canReorder" :aria-label="`调整${row.name}顺序`" aria-keyshortcuts="ArrowUp ArrowDown" title="拖动排序，或使用上下方向键" @dragstart.stop="startDrag(row, $event)" @dragend="clearDrag" @keydown="orderKey(row, $event)"><GripVertical :size="16" /></button></td>
          <td class="break-words font-medium text-slate-900">{{ row.name }}</td><td>{{ row.kind === 'main' ? '默认主干' : '默认资料夹' }}</td><td>{{ areaName(row.materialArea) }}</td><td class="tabular-nums text-slate-500">{{ row.sortOrder + 1 }}</td><td><span class="inline-flex rounded px-2 py-1 text-xs" :class="row.isActive ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'">{{ row.isActive ? '启用' : '已停用' }}</span></td><td class="tabular-nums">{{ row.productCount }}</td>
          <td class="definition-access-cell"><button type="button" class="flex w-full flex-col gap-1 rounded-md px-2 py-2 text-left text-xs leading-5 text-slate-600 hover:bg-blue-50 focus-visible:outline-2 focus-visible:outline-blue-600 disabled:opacity-50" :aria-label="`查看${row.name}读写权限`" :disabled="busy" @click="emit('access', row)"><span class="break-words"><span class="text-slate-400">读取：</span>{{ memberSummary(accessMemberIds(row, 'readers'), employees) }}</span><span class="break-words"><span class="text-slate-400">写入：</span>{{ memberSummary(accessMemberIds(row, 'writers'), employees) }}</span></button></td>
          <td><div v-if="canManage" class="flex items-center gap-1"><button type="button" class="rounded px-2 py-1 text-blue-600 hover:bg-blue-50 disabled:opacity-50" :disabled="busy" @click="edit(row)">编辑</button><button type="button" class="rounded px-2 py-1 text-red-600 hover:bg-red-50 disabled:opacity-50" :disabled="busy" @click="requestDelete(row)">删除</button></div><span v-else class="text-xs text-slate-400">只读</span></td>
        </tr></tbody>
      </table>
      <div v-if="!displayed.length" role="status" class="flex flex-col items-center gap-3 p-8 text-sm text-slate-400"><p>暂无符合条件的默认项</p><button v-if="hasFilters" type="button" class="text-blue-600" :disabled="busy" @click="resetFilters">重置筛选</button></div>
    </div>
    <DevManagementDetailDrawer :open="Boolean(editor) && active" presentation="dialog" aria-label="默认项维护" :suspended="Boolean(confirm) || suspended" :close-on-backdrop="false" :close-on-escape="!confirm && !busy" :z-index="170" @close="guarded(discardChanges)">
      <form class="flex max-h-full w-[600px] max-w-full flex-col gap-4 overflow-auto rounded-lg border border-slate-200 bg-white p-5 text-sm shadow-xl" data-dev-management-layer-panel @submit.prevent="save">
        <h2 class="text-base font-semibold">{{ editor?.id ? '编辑默认项' : '新增默认项' }}</h2>
        <template v-if="editor">
          <label class="flex flex-col gap-2">名称 <input ref="nameInput" v-model="editor.name" aria-label="名称" :class="inputClass" maxlength="255" required :disabled="busy" :aria-invalid="Boolean(error)" /></label>
          <label class="flex flex-col gap-2">类型 <select v-model="editor.kind" aria-label="类型" :class="inputClass" :disabled="Boolean(editor.id) || busy"><option value="main">默认主干</option><option value="collection">默认资料夹</option></select></label>
          <label class="flex flex-col gap-2">所属资料区 <select v-model="editor.materialArea" aria-label="所属资料区" :class="inputClass" :disabled="busy"><option value="production">生产资料</option><option value="development">开发资料</option></select></label>
          <label v-if="editor.id" class="flex items-center gap-2"><input v-model="editor.isActive" type="checkbox" :disabled="busy" />启用此默认项</label>
          <p class="text-xs leading-5 text-slate-500">{{ editor.id ? `影响 ${editor.productCount} 个关联产品，修改将统一同步。` : '创建后补齐现有产品，初始读写名单为空。请点击列表的读写权限单元格授权。' }}停用保留内容；删除仅限没有版本、分支、目录和文件的默认项。</p>
        </template>
        <p v-if="error" role="alert" class="rounded bg-red-50 p-3 text-red-700">{{ error }}</p>
        <ul v-if="conflicts.length" class="text-xs text-red-700"><li v-for="item in conflicts" :key="`${item.productArchiveId}:${item.name}`">产品 {{ item.productArchiveId }}：{{ item.name }}</li></ul>
        <footer class="flex justify-end gap-2"><button type="button" :class="secondary" :disabled="busy" @click="guarded(discardChanges)">取消</button><button type="submit" :class="primary" :disabled="!canSave">{{ saving ? '保存中…' : '保存' }}</button></footer>
      </form>
    </DevManagementDetailDrawer>
    <UnsavedChangesDialog :open="Boolean(confirm) && active" :title="confirm?.title" :message="confirm?.text" :error-message="confirm?.error || ''" :confirm-text="confirm?.kind === 'delete' ? '确认删除' : '确认同步'" :cancel-text="confirm?.kind === 'delete' ? '取消' : '继续编辑'" fallback-focus-selector="[aria-label='默认项列表，可横向和纵向滚动']" :busy="saving" :z-index="220" @cancel="confirm = null" @confirm="confirm?.action()" />
  </section>
</template>

<style scoped>
.definition-table { min-width: 1100px; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
.definition-table th { padding: 12px 8px; vertical-align: bottom; font-weight: 500; }
.definition-table td { padding: 10px 8px; border-bottom: 1px solid var(--mj-border, #e2e8f0); }
.definition-table td.definition-access-cell { padding: 0; }
.definition-drag-handle { cursor: grab; }
.definition-drag-handle:active { cursor: grabbing; }
.definition-drop-before td { box-shadow: inset 0 2px var(--mj-primary, #2563eb); }
.definition-drop-after td { box-shadow: inset 0 -2px var(--mj-primary, #2563eb); }
</style>
