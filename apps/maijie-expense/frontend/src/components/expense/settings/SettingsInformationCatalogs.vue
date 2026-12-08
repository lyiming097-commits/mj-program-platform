<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue';
import { Plus, Search, RefreshCw } from '@lucide/vue';
import { apiGet, apiPut } from '@/api';
import { seedInformationCatalog, previewCategorySubjectLinks, previewExpenseCategoryGroups, categoryLinkChanges, mergeSavedCategoryLinks, subjectLeafCategories, addSubjectCategory, missingSubjectCategories, categoryCatalogChanged } from '@/utils/informationCatalogs';
import ExpenseSelect from '../ExpenseSelect.vue';
import ExpenseConfirmDialog from '../ExpenseConfirmDialog.vue';
import { useExpenseLeaveGuard } from '@/composables/useExpenseLeaveGuard';
import { useExpenseSettingsState } from '@/composables/useExpenseSettingsState';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';

const emit = defineEmits(['saved', 'error', 'dirty-change', 'busy-change']);
const kinds = [{ id: 'expense-categories', name: '费用分类' }, { id: 'accounting-subjects', name: '财务核算科目' }];
const params = new URLSearchParams(window.location.search);
const kind = 'accounting-subjects';
const groupId = ref(params.get('catalogGroup') || ''), query = ref(params.get('catalogSearch') || '');
const status = ref(['enabled', 'disabled'].includes(params.get('catalogStatus')) ? params.get('catalogStatus') : 'all');
const states = reactive(Object.fromEntries(kinds.map(row => [row.id, { data: { groups: [], items: [] }, snapshot: '', revision: 0, loaded: false, supported: false, conflict: false }])));
const state = computed(() => states[kind]);
const data = computed(() => state.value.data);
const loading = shallowRef(false), saving = shallowRef(false), error = ref(''), message = ref('');
const busy = computed(() => loading.value || saving.value);
const editor = ref(null), editorDialog = ref(null), editorError = ref(''), editorSnapshot = ref('');
const editorNameLabel = computed(() => editor.value?.level === 'group' ? '一级科目名称' : editor.value?.level === 'category' ? '费用分类名称' : '二级科目名称');
const confirm = ref(null), confirmDialog = ref(null);
const dataDirty = computed(() => kinds.some(row => states[row.id].loaded && JSON.stringify(states[row.id].data) !== states[row.id].snapshot));
const editorDirty = computed(() => editor.value && JSON.stringify(editor.value) !== editorSnapshot.value);
const dirty = computed(() => dataDirty.value || Boolean(editorDirty.value));
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(dirty, busy);
const editorGuard = useExpenseLeaveGuard(editorDirty, busy);
const group = computed(() => data.value.groups.find(row => row.id === groupId.value));
const groupItems = computed(() => data.value.items.filter(row => row.groupId === groupId.value));
const visible = computed(() => groupItems.value.filter(row => (!query.value || `${row.name} ${linkedCategories(row.id).join(' ')} ${automaticLeaf(row.id)} ${row.code || ''} ${row.description || ''}`.toLocaleLowerCase().includes(query.value.toLocaleLowerCase()))
  && (status.value === 'all' || (row.enabled && group.value?.enabled) === (status.value === 'enabled'))));
const groupOptions = computed(() => data.value.groups.map(row => ({ value: row.id, label: row.name + (row.enabled ? '' : '（已停用）') })));
const statusOptions = [{ value: 'all', label: '全部状态' }, { value: 'enabled', label: '已启用' }, { value: 'disabled', label: '已停用' }];
const title = '财务核算科目';
const reverseLinksSupported = computed(() => states['accounting-subjects'].reverseLinkVersion >= 1);
const categoryCreateSupported = computed(() => states['accounting-subjects'].categoryCreateVersion >= 1);
const linkChanges = computed(() => categoryLinkChanges(states['expense-categories'].data, savedCategories.value));
const categoryDataChanged = computed(() => categoryCatalogChanged(states['expense-categories'].data, savedCategories.value));
const saveSupported = computed(() => state.value.supported && (categoryDataChanged.value ? categoryCreateSupported.value : (!linkChanges.value.length || reverseLinksSupported.value)));
const activeDirty = computed(() => JSON.stringify(data.value) !== state.value.snapshot || linkChanges.value.length > 0 || categoryDataChanged.value);
const savedCategories = computed(() => JSON.parse(states['expense-categories'].snapshot || '{"groups":[],"items":[]}'));
function subjectLabel(id, catalog = states['accounting-subjects'].data) {
  if (!id) return '未关联';
  const subject = catalog.items.find(row => row.id === id);
  return subject ? subject.name + (subject.enabled && catalog.groups.find(group => group.id === subject.groupId)?.enabled ? '' : '（已停用）') : '原关联科目已删除';
}
const automaticLeaves = computed(() => subjectLeafCategories(data.value, states['expense-categories'].data));
function automaticLeaf(id) { return automaticLeaves.value.find(row => row.subjectId === id)?.name || ''; }
function linkedCategories(id) {
  return states['expense-categories'].data.items.filter(row => row.accountingSubjectId === id).map(row => row.name
    + (row.enabled && states['expense-categories'].data.groups.find(group => group.id === row.groupId)?.enabled ? '' : '（已停用）'));
}
const categoryOptions = computed(() => {
  const draft = states['expense-categories'].data;
  return draft.items.map(row => {
    const originalGroup = draft.groups.find(group => group.id === row.groupId);
    const enabled = row.enabled && originalGroup?.enabled;
    return { value: row.id, label: row.name + (enabled ? '' : '（已停用）'),
      searchText: originalGroup?.name,
      disabled: !enabled && !editor.value?.categoryIds?.includes(row.id),
      previousSubject: row.accountingSubjectId && row.accountingSubjectId !== editor.value?.id ? subjectLabel(row.accountingSubjectId) : '' };
  });
});
const subjectOptions = computed(() => data.value.items.map(row => ({ value: row.id, label: row.name,
  searchText: data.value.groups.find(group => group.id === row.groupId)?.name,
  disabled: !row.enabled || !data.value.groups.some(group => group.id === row.groupId && group.enabled) })));
const reassignedCategories = computed(() => categoryOptions.value.filter(row => editor.value?.categoryIds?.includes(row.value) && row.previousSubject));
let disposed = false, focusReturn = null;
watch([groupId, query, status], () => {
  const url = new URL(window.location.href);
  for (const [key, value] of [['catalog', kind], ['catalogGroup', groupId.value], ['catalogSearch', query.value], ['catalogStatus', status.value === 'all' ? '' : status.value]]) {
    if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  window.history.replaceState(window.history.state, '', url);
}, { immediate: true });
function chooseGroup(id) { groupId.value = id; query.value = ''; }
function selectFirst() { if (!data.value.groups.some(row => row.id === groupId.value)) groupId.value = data.value.groups[0]?.id || ''; }
async function load() {
  if (busy.value || disposed) return;
  const target = kind;
  loading.value = true; error.value = ''; message.value = '';
  try {
    const responses = await Promise.all(kinds.map(async ({ id }) => {
    let response;
    try { response = await apiGet(`/api/maijie-expense/settings/information-catalogs/${id}`); }
    catch (reason) {
      if (reason.status !== 404) throw reason;
      // Authorized preview against the old backend; never simulate persistence.
      const existing = await apiGet('/api/maijie-expense/settings/config/expense-categories');
      response = { data: seedInformationCatalog(id, existing.data), informationCatalogVersion: 0, revision: existing.revision ?? 0 };
    }
    if (!Array.isArray(response.data?.groups) || !Array.isArray(response.data?.items)) throw new Error('信息分类数据格式异常，请重新加载');
    return [id, response];
    }));
    if (disposed) return;
    const responsesByKind = Object.fromEntries(responses);
    for (const [id, response] of responses) {
      const entry = states[id];
      if (id !== target && entry.loaded && JSON.stringify(entry.data) !== entry.snapshot) continue;
      let nextData = id === 'expense-categories' && (!(response.expenseCategorySubjectVersion >= 1) || response.revision === 0)
        ? previewCategorySubjectLinks(response.data, responsesByKind['accounting-subjects'].data, response) : response.data;
      if (id === 'expense-categories') nextData = previewExpenseCategoryGroups(nextData, response.revision);
      Object.assign(entry, { data: nextData, snapshot: JSON.stringify(nextData), revision: response.revision, loaded: true,
        supported: response.informationCatalogVersion >= 1, linkVersion: response.expenseCategorySubjectVersion || 0, reverseLinkVersion: response.subjectCategoryEditVersion || 0, categoryCreateVersion: response.subjectCategoryCreateVersion || 0, conflict: false });
    }
    selectFirst();
  } catch (reason) { if (!disposed) error.value = reason.message || '加载失败，请重试'; }
  finally { if (!disposed) loading.value = false; }
}
function reload() {
  requestLeave(() => {
    for (const row of kinds) { const entry = states[row.id]; if (entry.loaded) entry.data = JSON.parse(entry.snapshot); }
    void load();
  });
}
async function save() {
  if (busy.value || !state.value.loaded || !saveSupported.value || state.value.conflict) return;
  const missing = missingSubjectCategories(data.value, states['expense-categories'].data);
  if (missing.length) { error.value = `二级科目“${missing[0].name}”至少需要一个费用分类，请新增或关联费用分类`; return; }
  saving.value = true; error.value = ''; message.value = '';
  try {
    const categoryCatalog = categoryDataChanged.value ? { revision: states['expense-categories'].revision, data: states['expense-categories'].data } : null;
    const categoryLinks = !categoryCatalog && linkChanges.value.length
      ? { revision: states['expense-categories'].revision, items: linkChanges.value } : null;
    const response = await apiPut(`/api/maijie-expense/settings/information-catalogs/${kind}`, {
      data: state.value.data, revision: state.value.revision, ...(categoryCatalog ? { categoryCatalog } : categoryLinks ? { categoryLinks } : {}) });
    if (disposed) return;
    state.value.data = response.data; state.value.revision = response.revision; state.value.snapshot = JSON.stringify(response.data);
    if (response.categoryCatalog) {
      const categories = states['expense-categories'];
      categories.data = categoryCatalog ? response.categoryCatalog.data : mergeSavedCategoryLinks(categories.data, response.categoryCatalog.data);
      categories.snapshot = JSON.stringify(response.categoryCatalog.data); categories.revision = response.categoryCatalog.revision;
    }
    message.value = '';
  } catch (reason) {
    if (!disposed) { error.value = reason.message || '保存失败，修改内容已保留'; state.value.conflict = reason.status === 409; }
  } finally { if (!disposed) saving.value = false; }
}
async function openEditor(level, row) {
  if (busy.value || !state.value.loaded) return;
  focusReturn = document.activeElement;
  editor.value = { level, id: row?.id || '', name: row?.name || '', enabled: row?.enabled ?? true,
    ...(level === 'category' ? { subjectId: groupItems.value.find(item => item.enabled && group.value?.enabled)?.id || '' } : {}),
    ...(level === 'item' ? { groupId: row?.groupId || groupId.value,
      categoryIds: categoryOptions.value.filter(option => states['expense-categories'].data.items.some(item => item.id === option.value && item.accountingSubjectId === row?.id)).map(option => option.value) } : {}) };
  editorSnapshot.value = JSON.stringify(editor.value); editorError.value = '';
  await nextTick(); editorDialog.value.showModal();
}
function finishEditor() { editorDialog.value?.close(); editor.value = null; nextTick(() => focusReturn?.focus()); }
watch(editorGuard.confirmOpen, async open => {
  if (open) editorDialog.value?.close();
  else { await nextTick(); if (editor.value && editorDialog.value && !editorDialog.value.open) editorDialog.value.showModal(); }
});
function closeEditor() { editorGuard.requestLeave(finishEditor); }
function acceptEditor() {
  if (editor.value.level === 'category') {
    try {
      const id = `category-${crypto.randomUUID()}`;
      const categories = addSubjectCategory(JSON.parse(JSON.stringify(states['expense-categories'].data)), data.value,
        editor.value.subjectId, editor.value.name, id);
      states['expense-categories'].data = categories;
      groupId.value = data.value.items.find(row => row.id === editor.value.subjectId).groupId;
      query.value = ''; finishEditor();
    } catch (reason) { editorError.value = reason.message; }
    return;
  }
  const { level, categoryIds, ...row } = editor.value;
  row.name = row.name.trim();
  const collection = level === 'group' ? data.value.groups : data.value.items;
  if (!row.name || collection.some(entry => entry.id !== row.id && entry.name === row.name)) { editorError.value = '名称不能为空或重复'; return; }
  if (level === 'item' && !row.groupId) { editorError.value = '请选择一级科目'; return; }
  if (level === 'item' && categoryIds.some(id =>
    !states['expense-categories'].data.items.some(item => item.id === id && item.accountingSubjectId === row.id))
    && (!row.enabled || !data.value.groups.some(group => group.id === row.groupId && group.enabled))) {
    editorError.value = '请先启用二级科目及其一级科目，再关联费用分类'; return;
  }
  const creating = !row.id;
  if (creating) row.id = `${level}-${crypto.randomUUID()}`;
  const subjects = JSON.parse(JSON.stringify(data.value));
  const target = level === 'group' ? subjects.groups : subjects.items;
  if (creating) target.push(row); else target.splice(target.findIndex(entry => entry.id === row.id), 1, row);
  let categories = JSON.parse(JSON.stringify(states['expense-categories'].data));
  if (level === 'item') {
    if (creating) {
      const leaf = subjectLeafCategories(subjects, categories).find(leaf => leaf.subjectId === row.id);
      if (!leaf) { editorError.value = '无法生成默认费用分类，请确认一级科目已启用，并使用不重复且末级名称不超过 64 字的科目名称'; return; }
      try { categories = addSubjectCategory(categories, subjects, row.id, leaf.name, `category-${crypto.randomUUID()}`); }
      catch (reason) { editorError.value = reason.message; return; }
    } else {
      const selected = new Set(categoryIds);
      const editableIds = new Set(categoryOptions.value.map(option => option.value));
      for (const category of categories.items) {
        if (!editableIds.has(category.id)) continue;
        if (selected.has(category.id)) category.accountingSubjectId = row.id;
        else if (category.accountingSubjectId === row.id) category.accountingSubjectId = '';
      }
    }
  }
  const missing = missingSubjectCategories(subjects, categories);
  if (missing.length) { editorError.value = `二级科目“${missing[0].name}”至少需要一个费用分类，请保留关联或先新增费用分类`; return; }
  state.value.data = subjects; states['expense-categories'].data = categories;
  if (level === 'group') groupId.value = row.id;
  else groupId.value = row.groupId;
  message.value = ''; finishEditor();
}
async function ask(action, level, row) {
  if (busy.value) return;
  if (action === 'toggle' && !row.enabled) { row.enabled = true; message.value = ''; return; }
  focusReturn = document.activeElement;
  confirm.value = { action, level, row };
  await nextTick(); confirmDialog.value.showModal();
}
function closeConfirm() { confirmDialog.value?.close(); confirm.value = null; nextTick(() => focusReturn?.focus()); }
function applyAction() {
  const { action, level, row } = confirm.value;
  if (action === 'toggle') row.enabled = false;
  else if (level === 'group') {
    data.value.groups = data.value.groups.filter(entry => entry.id !== row.id);
    data.value.items = data.value.items.filter(entry => entry.groupId !== row.id);
    selectFirst();
  } else data.value.items = data.value.items.filter(entry => entry.id !== row.id);
  if (action === 'delete') {
    const remaining = new Set(data.value.items.map(row => row.id));
    const persisted = new Set(savedCategories.value.items.map(row => row.id));
    states['expense-categories'].data.items = states['expense-categories'].data.items.filter(category =>
      persisted.has(category.id) || remaining.has(category.accountingSubjectId));
  }
  message.value = ''; closeConfirm();
}
onMounted(load);
onBeforeUnmount(() => { disposed = true; });
</script>

<template>
  <section class="flex h-full min-h-0 flex-col rounded-lg border border-slate-200 bg-white" aria-label="信息分类管理">
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
      <h2 class="text-sm font-semibold text-slate-900">财务核算科目<span v-if="activeDirty" aria-label="未保存"> ·</span></h2>
      <div class="flex items-center gap-2"><span class="text-xs text-slate-500" role="status">{{ saving ? '保存中…' : message ? message + (dirty ? '，另有未保存的修改' : '') : dirty ? '有未保存的修改' : '已加载的配置可在此维护' }}</span>
        <button class="expense-button-secondary" :disabled="busy" @click="reload"><RefreshCw class="h-4 w-4" />重新加载</button>
        <button class="expense-button-primary" :disabled="busy || !state.loaded || !saveSupported || state.conflict || !activeDirty" @click="save">保存{{ title }}</button>
      </div>
    </header>
    <p v-if="loading" class="px-4 py-3 text-sm text-slate-500" role="status">正在加载{{ title }}…</p>
    <p v-if="error" class="border-b border-rose-100 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">{{ error }}</p>
    <p v-if="state.loaded && !state.supported" class="border-b border-amber-100 bg-amber-50 px-4 py-2 text-xs text-amber-800" role="status">科目管理预览中，可体验编辑；配套后端发布后可保存。</p>
    <p v-if="state.loaded && !reverseLinksSupported" class="border-b border-amber-100 bg-amber-50 px-4 py-2 text-xs text-amber-800" role="status">费用分类关联可预览编辑，配套后端发布后可一起保存。</p>
    <p v-if="state.loaded && categoryDataChanged && !categoryCreateSupported" class="border-b border-amber-100 bg-amber-50 px-4 py-2 text-xs text-amber-800" role="status">新增科目及费用分类已保留在当前草稿中，配套后端发布后可一起保存。</p>
    <div v-if="state.loaded" class="catalog-columns grid min-h-0 flex-1" :inert="busy">
      <aside class="flex min-h-0 flex-col border-r border-slate-200 bg-slate-50/60" aria-label="一级科目">
        <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-3 py-3"><h2 class="whitespace-nowrap text-sm font-semibold text-slate-800">一级科目 <span class="font-normal text-slate-500">{{ data.groups.length }}</span></h2><button class="expense-button-secondary h-8 min-h-8 shrink-0 whitespace-nowrap px-2 text-xs" @click="openEditor('group')"><Plus class="h-3.5 w-3.5" />新增一级科目</button></div>
        <div class="min-h-0 flex-1 overflow-y-auto p-2">
          <button v-for="entry in data.groups" :key="entry.id" type="button" class="mb-1 flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm hover:bg-slate-100" :class="entry.id === groupId ? 'bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200' : 'text-slate-700'" :aria-pressed="entry.id === groupId" @click="chooseGroup(entry.id)"><span class="min-w-0 flex-1 break-words">{{ entry.name }}</span><span v-if="!entry.enabled" class="text-xs text-slate-500">停用</span><span class="text-xs tabular-nums text-slate-500">{{ data.items.filter(row => row.groupId === entry.id).length }}</span></button>
          <p v-if="!data.groups.length" class="px-3 py-6 text-sm text-slate-500">暂无一级科目，请先新增一级科目。</p>
        </div>
      </aside>
      <div class="flex min-h-0 min-w-0 flex-col">
        <template v-if="group">
          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
            <div class="min-w-0"><h2 class="text-base font-semibold text-slate-900">{{ group.name }} <span class="text-xs font-normal" :class="group.enabled ? 'text-emerald-700' : 'text-slate-500'">{{ group.enabled ? '已启用' : '已停用' }}</span></h2><p class="mt-1 text-xs text-slate-500">二级科目 · {{ groupItems.length }} 项</p></div>
            <div class="flex flex-wrap gap-2"><button class="expense-button-secondary" @click="openEditor('item')"><Plus class="h-4 w-4" />新增科目</button><button class="expense-button-primary" :disabled="!subjectOptions.some(row => !row.disabled)" @click="openEditor('category')"><Plus class="h-4 w-4" />新增分类</button></div>
          </div>
          <div class="flex items-center gap-3 px-4 py-3"><label class="relative min-w-0 flex-1"><Search class="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input v-model="query" class="expense-input pl-9!" aria-label="搜索二级科目" placeholder="搜索二级科目或费用分类" /></label><div class="w-36 shrink-0"><ExpenseSelect v-model="status" :options="statusOptions" aria-label="二级科目状态" /></div><span class="shrink-0 text-xs text-slate-500">{{ visible.length }} 项</span></div>
          <p v-if="!group.enabled" class="mx-4 mb-3 rounded-md bg-slate-100 px-3 py-2 text-xs text-slate-600">该一级科目已停用，下属所有二级科目均不可新增选用；重新启用一级科目后，按各科目原状态恢复。</p>
          <div class="min-h-0 flex-1 overflow-auto px-4 pb-4">
            <table class="w-full min-w-[680px] table-fixed border-collapse text-left text-sm" :aria-label="`${group.name}的二级科目`">
              <thead class="sticky top-0 bg-slate-50 text-xs text-slate-500"><tr><th class="px-3 py-2.5 font-medium">二级科目</th><th class="w-44 px-3 py-2.5 font-medium">费用分类</th><th class="w-20 px-3 py-2.5 font-medium">状态</th><th class="w-40 px-3 py-2.5 font-medium">操作</th></tr></thead>
              <tbody><tr v-for="row in visible" :key="row.id" class="border-b border-slate-100 hover:bg-slate-50"><td class="px-3 py-3"><div class="break-words font-medium text-slate-800">{{ row.name }}</div><p v-if="row.code || row.description" class="mt-1 break-words text-xs text-slate-500">{{ row.code }}<template v-if="row.description"> · {{ row.description }}</template></p></td><td class="px-3 py-3 text-xs text-slate-600"><p v-for="name in linkedCategories(row.id)" :key="name" class="break-words">{{ name }}</p><span v-if="!linkedCategories(row.id).length" :class="automaticLeaf(row.id) ? '' : 'text-slate-400'">{{ automaticLeaf(row.id) || '—' }}</span></td><td class="px-3 py-3 text-xs" :class="row.enabled && group.enabled ? 'text-emerald-700' : 'text-slate-500'">{{ !group.enabled ? '随一级科目停用' : row.enabled ? '已启用' : '已停用' }}</td><td class="px-3 py-3"><div class="flex gap-3 text-xs"><button class="text-blue-700 hover:underline" :aria-label="`编辑${row.name}`" @click="openEditor('item', row)">编辑</button><button class="text-slate-600 hover:underline" :aria-label="`${row.enabled ? '停用' : '启用'}${row.name}`" @click="ask('toggle', 'item', row)">{{ row.enabled ? '停用' : '启用' }}</button><button class="text-rose-600 hover:underline" :aria-label="`删除${row.name}`" @click="ask('delete', 'item', row)">删除</button></div></td></tr></tbody>
            </table><p v-if="!visible.length" class="py-12 text-center text-sm text-slate-500">{{ groupItems.length ? '没有匹配的二级科目，请调整搜索或筛选。' : '该一级科目暂无二级科目，点击“新增科目”添加。' }}</p>
          </div>
        </template><p v-else class="p-8 text-sm text-slate-500">选择或新增一级科目后，在此维护二级科目。</p>
      </div>
    </div>
    <Teleport to="body">
      <dialog v-if="editor" ref="editorDialog" class="catalog-dialog" aria-label="信息分类编辑" v-backdrop-dismiss="closeEditor" @cancel.prevent="closeEditor">
        <form class="w-full max-w-lg rounded-xl bg-white p-5 shadow-xl" aria-label="信息分类编辑" @submit.prevent="acceptEditor">
          <h2 class="text-base font-semibold text-slate-900">{{ editor.id ? '编辑' : '新增' }}{{ editor.level === 'group' ? '一级科目' : editor.level === 'category' ? '费用分类' : '二级科目' }}</h2>
          <div class="mt-4 grid gap-4">
            <label v-if="editor.level === 'item'" class="expense-field"><span>所属一级科目 <i>*</i></span><ExpenseSelect :teleport-disabled="true" v-model="editor.groupId" :options="groupOptions" aria-label="所属一级科目" /></label>
            <label v-if="editor.level === 'category'" class="expense-field"><span>所属二级科目 <i>*</i></span><ExpenseSelect :teleport-disabled="true" v-model="editor.subjectId" :options="subjectOptions" aria-label="所属二级科目" placeholder="请选择二级科目" clear-label="清空选择" grouped-label="二级科目" search-placeholder="搜索二级科目或一级科目" /></label>
            <label class="expense-field"><span>{{ editorNameLabel }} <i>*</i></span><input v-model="editor.name" autofocus required :maxlength="editor.level === 'item' ? 255 : 64" class="expense-input" :aria-label="editorNameLabel" /></label>
            <template v-if="editor.level === 'item'">
              <div v-if="editor.id" class="expense-field">
                <span>费用分类</span>
                <ExpenseSelect :teleport-disabled="true" v-model="editor.categoryIds" :options="categoryOptions" multiple wrap-label
                  clear-label="清空关联" grouped-label="费用分类" aria-label="费用分类" placeholder="请选择费用分类（可多选）" search-placeholder="搜索费用分类名称" :max-menu-height="320">
                  <template #option="{ option }"><span>{{ option.label }}<small v-if="option.previousSubject" class="block text-slate-500">当前科目：{{ option.previousSubject }}</small></span></template>
                </ExpenseSelect>
                <small>可选择多个已有费用分类；至少保留一个分类，或使用可生成的默认分类。新建分类请使用页面上的“新增分类”。</small>
                <p v-if="reassignedCategories.length" class="text-xs text-amber-700">{{ reassignedCategories.map(row => row.label).join('、') }}将改为关联当前科目。</p>
              </div>
              <p v-if="!editor.id" class="text-xs text-slate-500">仅新增二级科目，并自动建立同名默认费用分类；科目名称包含层级时使用末级名称。其他分类通过“新增分类”补充。</p>
            </template>
            <p v-if="editor.level === 'category'" class="text-xs text-slate-500">仅为选定二级科目新增费用分类，已有科目及默认分类保留。</p>
            <label v-if="editor.level === 'group' || editor.id" class="flex items-center gap-2 text-sm text-slate-600"><input v-model="editor.enabled" type="checkbox" />启用</label><p v-if="editor.level === 'group'" class="text-xs text-slate-500">停用一级科目后，下属二级科目将全部不可新增选用。</p>
          </div>
          <p v-if="editorError" class="mt-3 text-sm text-rose-600" role="alert">{{ editorError }}</p><p class="mt-3 text-xs text-slate-500">确定后，请点击页面右上角的保存按钮生效。</p>
          <footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="closeEditor">取消</button><button type="submit" class="expense-button-primary">确定</button></footer>
        </form>
      </dialog>
      <dialog v-if="confirm" ref="confirmDialog" class="catalog-dialog" aria-labelledby="catalog-confirm-title" v-backdrop-dismiss="closeConfirm" @cancel.prevent="closeConfirm">
        <section class="w-full max-w-md rounded-xl bg-white p-5 shadow-xl" aria-labelledby="catalog-confirm-title"><h2 id="catalog-confirm-title" class="text-base font-semibold text-slate-900">{{ confirm.action === 'delete' ? '删除' : '停用' }}{{ confirm.row.name }}？</h2><p class="mt-3 text-sm leading-6 text-slate-600"><template v-if="confirm.level === 'group'">将同时{{ confirm.action === 'delete' ? '删除' : '停用' }}下属 {{ data.items.filter(row => row.groupId === confirm.row.id).length }} 个二级科目。</template>保存后不再提供新增选择，已有报销单保留原来的名称。</p><footer class="mt-5 flex justify-end gap-2"><button class="expense-button-secondary" autofocus @click="closeConfirm">取消</button><button class="expense-button-warning" @click="applyAction">确认{{ confirm.action === 'delete' ? '删除' : '停用' }}</button></footer></section>
      </dialog>
    </Teleport>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
    <ExpenseConfirmDialog :open="editorGuard.confirmOpen.value" @cancel="editorGuard.cancelLeave" @confirm="editorGuard.discardLeave" />
  </section>
</template>
<style scoped>
.catalog-columns { grid-template-columns: minmax(180px, 22%) minmax(0, 1fr); }
.catalog-dialog { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; border: 0; padding: 16px; background: transparent; color: var(--color-slate-900); }
.catalog-dialog[open] { display: flex; align-items: center; justify-content: center; }
.catalog-dialog::backdrop { background: rgb(15 23 42 / 35%); }
.catalog-dialog > form, .catalog-dialog > section { max-height: 100%; overflow-y: auto; }
</style>
