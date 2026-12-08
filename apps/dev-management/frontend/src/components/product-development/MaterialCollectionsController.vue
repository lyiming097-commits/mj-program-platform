<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { Pencil, Trash2 } from '@lucide/vue';
import { listMaterialCollections, createMaterialCollection, renameMaterialCollection, deleteMaterialCollection } from '@/api/dev-management';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import NameEditDialog from '@/components/NameEditDialog.vue';
import './product-catalog-context-menu.css';
import './development-materials.css';

const props = defineProps({
  scope: { type: Object, default: null }, active: Boolean, canView: Boolean, canManage: Boolean,
  canCreate: Boolean,
  readOnly: Boolean, sessionIdentity: String, guard: Function,
});
const emit = defineEmits(['created', 'renamed', 'deleted', 'notify']);
const items = ref([]), loading = ref(false), supported = ref(false), error = ref(''), busy = ref(false);
const capabilities = ref({}), editor = ref(null), name = ref(''), editorError = ref('');
const nameEditor = ref(null), deletion = ref(null), deleteDialog = ref(null);
const discard = ref(false), menu = ref(null), menuRef = ref(null);
const identity = computed(() => JSON.stringify([props.scope?.productSource, props.scope?.productArchiveId, props.scope?.customProductId, props.scope?.materialArea, props.scope?.includeInactive, props.sessionIdentity]));
const writable = computed(() => supported.value && props.canManage && !props.readOnly && capabilities.value.write === true);
const creatable = computed(() => writable.value && props.canCreate && props.scope?.productSource === 'custom');
const dirty = computed(() => editor.value && name.value !== editor.value.original);
let epoch = 0, readSerial = 0, disposed = false, pendingLeave = null, trigger = null;
function valid(stamp) { return !disposed && props.active && stamp === epoch; }
async function refresh() {
  if (!props.active || !props.scope || !props.canView) return;
  const stamp = epoch, serial = ++readSerial;
  loading.value = true;
  try {
    const result = await listMaterialCollections(props.scope);
    if (!valid(stamp) || serial !== readSerial) return;
    items.value = result.items || []; capabilities.value = result.capabilities || {};
    supported.value = true; error.value = '';
  } catch (e) {
    if (!valid(stamp) || serial !== readSerial) return;
    supported.value = false;
    error.value = e.status === 404 ? '资料夹服务尚未发布，新建及维护暂不可用。' : (e.message || '资料夹加载失败，请刷新重试。');
  } finally { if (valid(stamp) && serial === readSerial) loading.value = false; }
}
function guarded(action) { if (!props.guard?.(action)) action(); }
async function openEditor(row = null) {
  if (!writable.value || busy.value || (!row && !creatable.value)) return;
  guarded(async () => {
    if (!props.active || !writable.value || busy.value || (!row && !creatable.value)) return;
    const stamp = epoch;
    trigger = document.activeElement;
    if (row) {
      const id = row.id;
      await refresh();
      if (!valid(stamp) || !supported.value) return;
      row = items.value.find(item => item.id === id);
      if (!row) { emit('notify', '资料夹已不可用，请刷新核对'); return; }
    }
    editor.value = { id: row?.id, revision: row?.revision, original: row?.name || '', operationId: crypto.randomUUID() };
    name.value = row?.name || ''; editorError.value = '';
  });
}
function finishEditor() { editor.value = null; discard.value = false; nextTick(() => trigger?.isConnected && trigger.focus()); }
function requestLeave(action) {
  if (busy.value || discard.value) return true;
  if (dirty.value) { pendingLeave = action; discard.value = true; return true; }
  if (editor.value) finishEditor();
  if (deletion.value) { deleteDialog.value?.close(); deletion.value = null; }
  closeMenu(false); return false;
}
function requestClose() { if (!requestLeave(finishEditor)) finishEditor(); }
function cancelDiscard() { discard.value = false; pendingLeave = null; }
function confirmDiscard() { const action = pendingLeave; pendingLeave = null; finishEditor(); action?.(); }
async function save() {
  if (!writable.value || busy.value || !editor.value) return;
  if (!editor.value.id && !creatable.value) return;
  const value = name.value.trim();
  if (!value || value.length > 255 || /[\\/:*?"<>|\u0000-\u001f]/.test(value) || ['.', '..'].includes(value) || value.endsWith('.')) {
    editorError.value = '名称须为 1–255 个字符，不能包含路径分隔符、特殊字符、控制字符或以句点结尾'; nameEditor.value?.focusName(); return;
  }
  const stamp = epoch, draft = editor.value, scope = { ...props.scope };
  busy.value = true; editorError.value = '';
  try {
    const result = draft.id
      ? await renameMaterialCollection(draft.id, { ...scope, name: value, expectedRevision: draft.revision })
      : await createMaterialCollection({ ...scope, name: value, operationId: draft.operationId });
    if (!valid(stamp)) return;
    items.value = [...items.value.filter(row => row.id !== result.collection.id), result.collection].sort((a,b) => a.id-b.id);
    finishEditor(); emit('notify', draft.id ? '资料夹已重命名' : '资料夹已创建');
    emit(draft.id ? 'renamed' : 'created', result.collection);
  } catch (e) {
    if (!valid(stamp)) return;
    editorError.value = e.message || '保存失败，请重试';
    if (e.status === 409) {
      await refresh();
      if (valid(stamp) && draft.id) editorError.value += '。请保留输入，刷新核对后重新打开编辑；本次未覆盖其他人的修改。';
    }
  } finally { if (valid(stamp)) busy.value = false; }
}
function openDelete(row) {
  if (!writable.value || busy.value) return;
  guarded(async () => {
    const stamp = epoch;
    trigger = document.activeElement;
    const id = row.id;
    await refresh();
    if (!valid(stamp) || !supported.value) return;
    row = items.value.find(item => item.id === id);
    if (!row) { emit('notify', '资料夹已不可用，请刷新核对'); return; }
    deletion.value = { ...row, second: false }; editorError.value = '';
    await nextTick(); if (valid(stamp) && deletion.value) deleteDialog.value?.showModal();
  });
}
function cancelDelete() { if (busy.value) return; deletion.value = null; deleteDialog.value?.close(); nextTick(() => trigger?.isConnected && trigger.focus()); }
async function remove() {
  if (!writable.value || busy.value || !deletion.value) return;
  const row = deletion.value;
  if ((row.folderCount || row.fileCount) && !row.second) { row.second = true; return; }
  const stamp = epoch; busy.value = true; editorError.value = '';
  try {
    await deleteMaterialCollection(row.id, { ...props.scope, expectedRevision: row.revision, confirmed: true, confirmRecursive: true });
    if (!valid(stamp)) return;
    items.value = items.value.filter(item => item.id !== row.id);
    deleteDialog.value?.close(); deletion.value = null; emit('deleted', row.id); emit('notify', '资料夹已删除');
    nextTick(() => { if (trigger?.isConnected) trigger.focus(); else document.querySelector('.pd-main-tabs [aria-selected="true"]')?.focus(); });
  } catch (e) {
    if (!valid(stamp)) return;
    editorError.value = e.message || '删除失败';
    if (e.status === 409) { await refresh(); if (valid(stamp)) editorError.value += '。请取消后刷新核对，再重新发起删除。'; }
  } finally { if (valid(stamp)) busy.value = false; }
}
function closeMenu(restore = true) {
  const target = menu.value?.trigger; menu.value = null;
  if (restore && target?.isConnected) target.focus();
}
async function openMenu(event, row) {
  if (!writable.value || busy.value || row.definitionId) return;
  event.preventDefault(); event.stopPropagation();
  const target = event.currentTarget; target.focus();
  const rect = target.getBoundingClientRect(), keyboard = event.type === 'keydown';
  menu.value = { row, trigger: target, x: keyboard ? rect.left : event.clientX, y: keyboard ? rect.bottom : event.clientY };
  await nextTick();
  if (!menu.value || !menuRef.value) return;
  const size = menuRef.value.getBoundingClientRect();
  menu.value.x = Math.max(8, Math.min(menu.value.x, innerWidth - size.width - 8));
  menu.value.y = Math.max(8, Math.min(menu.value.y, innerHeight - size.height - 8));
  menuRef.value.querySelector('button')?.focus();
}
function menuAction(mode) { const row = menu.value?.row; closeMenu(); if (row) mode === 'rename' ? openEditor(row) : openDelete(row); }
function menuKey(event) {
  const buttons = [...menuRef.value.querySelectorAll('button')], index = buttons.indexOf(document.activeElement);
  if (['Escape','Tab'].includes(event.key)) { if (event.key === 'Escape') event.preventDefault(); closeMenu(); }
  else if (['ArrowUp','ArrowDown','Home','End'].includes(event.key)) {
    event.preventDefault(); buttons[event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length-1 : (index + (event.key === 'ArrowUp' ? -1 : 1) + buttons.length)%buttons.length]?.focus();
  }
}
function outside(event) { if (menu.value && !menuRef.value?.contains(event.target)) closeMenu(false); }
function scroll(event) { if (!menuRef.value?.contains(event.target)) closeMenu(false); }
watch([identity, () => props.active, () => props.canView], () => {
  epoch++; readSerial++; busy.value = false; loading.value = false;
  items.value = []; supported.value = false; capabilities.value = {}; error.value = '';
  closeMenu(false); deleteDialog.value?.close(); editor.value = null; deletion.value = null; discard.value = false; pendingLeave = null;
  void refresh();
}, { immediate: true });
if (typeof window !== 'undefined') {
  window.addEventListener('beforeunload', beforeUnload); window.addEventListener('pointerdown', outside); window.addEventListener('scroll', scroll, true); window.addEventListener('resize', closeOnResize);
}
function beforeUnload(event) { if (busy.value || dirty.value) { event.preventDefault(); event.returnValue = ''; } }
function closeOnResize() { closeMenu(false); }
onBeforeUnmount(() => {
  disposed = true; epoch++;
  window.removeEventListener('beforeunload', beforeUnload); window.removeEventListener('pointerdown', outside); window.removeEventListener('scroll', scroll, true); window.removeEventListener('resize', closeOnResize);
});
defineExpose({ items, loading, supported, error, writable, busy, refresh, openCreate: () => openEditor(), openMenu, requestLeave,
  hasPendingChanges: () => Boolean(busy.value || dirty.value || discard.value) });
</script>
<template>
  <NameEditDialog
    ref="nameEditor"
    v-model="name"
    :open="Boolean(editor) && !discard"
    :title="editor?.id ? '重命名资料夹' : '新建资料夹'"
    label="资料夹名称"
    close-label="关闭资料夹编辑"
    :error-message="editorError"
    :busy="busy"
    :submit-disabled="!writable || (!editor?.id && !creatable)"
    :restore-focus="false"
    @close="requestClose"
    @submit="save"
  />
  <Teleport to="body">
    <dialog ref="deleteDialog" class="materials-dialog material-collection-dialog" aria-label="删除资料夹" @cancel.prevent="cancelDelete">
      <template v-if="deletion"><header><h3>{{ deletion.second ? '再次确认删除全部内容' : '删除资料夹' }}</h3><button type="button" aria-label="关闭资料夹删除" :disabled="busy" @click="cancelDelete">×</button></header>
        <p>删除“{{ deletion.name }}”及其 {{ deletion.folderCount }} 个目录、{{ deletion.fileCount }} 个文件？</p>
        <p v-if="deletion.second">全部子目录和文件将一并删除，此操作不可撤销。</p>
        <p v-if="editorError" class="materials-error" role="alert">{{ editorError }}</p>
        <footer><button type="button" class="materials-button" :disabled="busy" @click="cancelDelete">取消</button><button type="button" class="materials-button danger" :disabled="busy || !writable" @click="remove">{{ busy ? '删除中…' : deletion.second ? '确认删除全部内容' : '删除' }}</button></footer>
      </template>
    </dialog>
    <div v-if="menu" ref="menuRef" class="product-catalog-context-menu" role="menu" :aria-label="`${menu.row.name}资料夹操作`" :style="{left: `${menu.x}px`, top: `${menu.y}px`}" @keydown="menuKey" @contextmenu.prevent>
      <button type="button" role="menuitem" @click="menuAction('rename')"><Pencil :size="14" />重命名</button>
      <button type="button" role="menuitem" class="is-danger-action" @click="menuAction('delete')"><Trash2 :size="14" />删除</button>
    </div>
  </Teleport>
  <UnsavedChangesDialog :open="discard" title="是否放弃资料夹名称修改" @cancel="cancelDiscard" @confirm="confirmDiscard" />
</template>
