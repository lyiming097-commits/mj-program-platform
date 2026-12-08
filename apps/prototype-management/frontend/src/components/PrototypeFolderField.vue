<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, ref, toRaw, useId } from 'vue';
import { FolderOpen, Eye } from '@lucide/vue';
import { PlatformSearchSelect } from '@platform-ui';
const PrototypePreviewDialog = defineAsyncComponent(() => import('./PrototypePreviewDialog.vue'));
import { selectFolder } from '../ui/folder-upload.js';
import { folderManifest, folderDiscard } from '../ui/folder-api.js';
const props = defineProps({ modelValue: { type: Array, default: () => [] }, entries: { type: Object, default: () => ({}) }, existing: { type: Array, default: () => [] }, disabled: Boolean, compact: Boolean });
const entryId = useId();
const emit = defineEmits(['update:modelValue','update:entries','preview-change']);
const chooser = ref(null), error = ref(''), search = ref(''), preview = ref(null), origin = ref(null), editing = ref(null), candidates = ref([]), loading = ref(false), target = ref(null);
const entryConfirmationError = '请逐个确认文件夹的 HTML 入口后保存';
function entryConfirmed(folder) { return folder.confirmed && folder.candidates.includes(folder.entryPath); }
function setFolders(folders) {
  emit('update:modelValue', folders);
  if (error.value === entryConfirmationError && folders.every(entryConfirmed)) error.value = '';
}
const filtered = computed(() => candidates.value.filter(p => p.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())));
function closePreview() { preview.value = null; emit('preview-change', false); }
function choose(replace = null) { target.value = replace; chooser.value?.click(); }
function changed(event) {
  if (props.disabled) return;
  try {
    const folder = selectFolder(event.target.files); folder.replaceId = target.value;
    for (const old of props.modelValue.filter(f => target.value && f.replaceId === target.value)) discard(old);
    setFolders([...props.modelValue.filter(f => !target.value || f.replaceId !== target.value), folder]); editing.value = folder; candidates.value = folder.candidates; search.value = ''; error.value = '';
  } catch (reason) { error.value = reason.message; }
  event.target.value = ''; target.value = null;
}
function discard(folder) { if(folder.stagingId) void folderDiscard(folder.stagingId, folder.project).catch(() => {}); }
function remove(folder) { discard(folder); setFolders(props.modelValue.filter(f => f !== folder)); if (editing.value === folder) editing.value = null; }
function update(folder, values) {
  // The editor and v-model must share the same replacement object on every change.
  const next = { ...folder, ...values };
  setFolders(props.modelValue.map(f => f === folder ? next : f));
  if (editing.value === folder) editing.value = next;
}
async function edit(folder) {
  editing.value = folder; search.value = ''; error.value = '';
  if (folder.files) candidates.value = folder.candidates;
  else {
    loading.value = true;
    try { const data = await folderManifest(folder); if (toRaw(editing.value) === toRaw(folder)) candidates.value = data.files.filter(f => /\.html?$/i.test(f.path)).map(f => f.path); }
    catch (reason) { error.value = reason.message; }
    finally { loading.value = false; }
  }
}
function changeEntry(event) {
  const folder = editing.value, entryPath = typeof event === 'string' ? event : event.target.value;
  if (folder.files) update(folder, { entryPath, confirmed: false });
  else emit('update:entries', { ...props.entries, [folder.id]: entryPath });
}
function confirm(folder, checked) { update(folder, { confirmed: checked }); }
function tryPreview(folder, event) {
  if (!folder.entryPath) return;
  origin.value = event.currentTarget;
  preview.value = { id: 'local-folder', name: folder.name, kind: 'prototype', storageType: 'folder', size: folder.size, trigger: event.currentTarget, entryPath: folder.entryPath, localFolder: folder };
  emit('preview-change', true);
}
function undoEntry(file) { const next = { ...props.entries }; delete next[file.id]; emit('update:entries', next); }
onBeforeUnmount(() => { props.modelValue.forEach(discard); emit('preview-change', false); });
defineExpose({ validate() { if (!props.modelValue.every(entryConfirmed)) { error.value = entryConfirmationError; return false; } return true; }, choose });
</script>
<template>
  <div class="prototype-folder-field" :class="{ 'prototype-folder-field--compact': compact }">
    <button v-if="!compact" type="button" class="prototype-button" :disabled="disabled" @click="choose()"><FolderOpen :size="16" aria-hidden="true"/>上传文件夹</button>
    <input ref="chooser" type="file" webkitdirectory multiple hidden :disabled="disabled" aria-label="选择原型文件夹" @change="changed"/>
    <p v-if="!compact" class="folder-help">保留目录层级；最多 5,000 个文件、合计 500 MB。每个文件夹选择并确认一个 HTML 入口后保存。</p>
    <p v-if="error" role="alert" class="field-error">{{ error }} <button v-if="editing && !editing.files" type="button" class="prototype-text-button" @click="edit(editing)">重试</button></p>
    <ul class="folder-list" aria-label="原型文件夹">
      <li v-for="file in existing" :key="file.id"><span>{{ file.name }} · {{ file.fileCount || file.file_count }} 个文件<br/><small>入口：{{ entries[file.id] || file.entryPath || file.entry_path }}</small></span><div class="folder-actions"><button type="button" class="prototype-text-button" :disabled="disabled" @click="edit(file)">选择入口</button><button v-if="entries[file.id]" type="button" class="prototype-text-button" :disabled="disabled" @click="undoEntry(file)">撤销入口修改</button><button type="button" class="prototype-text-button" :disabled="disabled" @click="choose(file.id)">替换文件夹</button></div></li>
      <li v-for="(folder,i) in modelValue" :key="i"><span>{{ folder.replaceId ? '待替换：' : '待保存：' }}{{ folder.name }} · {{ folder.files.length }} 个文件 · {{ (folder.size / 1048576).toFixed(1) }} MB<br/><small>{{ folder.confirmed ? '已确认入口：' : '入口待确认：' }}{{ folder.entryPath }}</small></span><div class="folder-actions"><button type="button" class="prototype-text-button" :disabled="disabled" @click="edit(folder)">选择入口</button><button type="button" class="prototype-text-button" :disabled="disabled" @click="tryPreview(folder,$event)"><Eye :size="14"/>试预览</button><button type="button" class="prototype-text-button danger" :disabled="disabled" @click="remove(folder)">{{ folder.replaceId ? '撤销替换' : '移除' }}</button></div></li>
    </ul>
    <div v-if="editing" class="folder-entry-editor">
      <template v-if="compact">
        <div class="folder-entry-heading"><strong :title="editing.name">{{ editing.name }}</strong><span>{{ candidates.length }} 个 HTML 入口</span><button type="button" class="prototype-text-button" :disabled="disabled" @click="editing = null">收起入口选择</button></div>
        <div class="folder-entry-choice"><label :for="entryId">启动入口</label><PlatformSearchSelect :input-id="entryId" :model-value="editing.files ? editing.entryPath : entries[editing.id] || editing.entryPath || editing.entry_path" :options="candidates.map(path => ({ value: path, label: path }))" :disabled="disabled || loading" :loading="loading" menu-z-index="var(--mj-layer-dialog-menu, 180)" aria-label="启动入口" placeholder="请选择 HTML 入口" search-placeholder="搜索文件名或路径" empty-text="没有匹配的 HTML 入口" @update:model-value="changeEntry"/></div>
        <label v-if="editing.files" class="folder-confirm"><input type="checkbox" :checked="editing.confirmed" :disabled="disabled || loading" @change="confirm(editing,$event.target.checked)"/>确认使用此 HTML 作为启动入口</label>
      </template>
      <template v-else>
      <label>搜索 HTML 入口<input v-model="search" type="search" :disabled="disabled || loading" placeholder="输入文件名或路径"/></label>
      <p v-if="loading" role="status">正在读取入口列表…</p>
      <label v-else>启动入口<select :value="editing.files ? editing.entryPath : entries[editing.id] || editing.entryPath || editing.entry_path" size="5" :disabled="disabled" @change="changeEntry"><option v-for="path in filtered" :key="path" :value="path">{{ path }}</option></select></label>
      <p v-if="!loading && !filtered.length" role="status">没有匹配的 HTML 入口</p>
      <label v-if="editing.files" class="folder-confirm"><input type="checkbox" :checked="editing.confirmed" :disabled="disabled" @change="confirm(editing,$event.target.checked)"/>确认使用此 HTML 作为启动入口</label>
      <button type="button" class="prototype-text-button" @click="editing = null">收起入口选择</button>
      </template>
    </div>
    <PrototypePreviewDialog v-if="preview" page :file="preview" :return-focus="origin" @close="closePreview"/>
  </div>
</template>
<style scoped>
.prototype-folder-field.prototype-folder-field--compact{--folder-entry-gap:8px;--folder-entry-padding:10px;--folder-label-width:84px;--folder-checkbox-size:14px;margin:0;display:grid;gap:var(--folder-entry-gap)}
.prototype-folder-field--compact:has(> input:only-child),.prototype-folder-field--compact:has(> input:first-child + .folder-list:last-child:empty){display:none}
.prototype-folder-field--compact .folder-list:empty{display:none}
.prototype-folder-field--compact .folder-list li{align-items:flex-start;padding:var(--folder-entry-gap) 0}
.prototype-folder-field--compact .folder-list li:last-child{border-bottom:0}
.prototype-folder-field--compact .folder-actions{flex-shrink:1;justify-content:flex-end}
.prototype-folder-field--compact .folder-actions button{display:inline-flex;align-items:center;gap:4px;white-space:nowrap}
.prototype-folder-field--compact .folder-entry-editor{display:grid;gap:var(--folder-entry-gap);padding:var(--folder-entry-padding);margin:0;background:var(--mj-surface-soft);border-radius:var(--mj-control-radius)}
.folder-entry-heading{display:flex;align-items:center;flex-wrap:wrap;gap:var(--folder-entry-gap);font-size:var(--mj-caption-size,12px)}
.folder-entry-heading strong{min-width:0;max-width:55%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--mj-text);font-weight:500}
.folder-entry-heading span{color:var(--mj-muted)}
.folder-entry-heading button{margin-left:auto}
.folder-entry-choice{display:grid;grid-template-columns:var(--folder-label-width) minmax(0,1fr);align-items:center;gap:var(--folder-entry-gap)}
.prototype-folder-field--compact .folder-entry-editor label{margin:0}
.prototype-folder-field--compact .folder-entry-editor .folder-confirm{margin-left:calc(var(--folder-label-width) + var(--folder-entry-gap));font-size:var(--mj-caption-size,12px);color:var(--mj-body)}
.prototype-folder-field--compact .folder-confirm input[type=checkbox]{width:var(--folder-checkbox-size);height:var(--folder-checkbox-size);min-height:0;flex:0 0 var(--folder-checkbox-size);padding:0;margin:0}
.prototype-folder-field{margin-top:12px;min-width:0}.folder-help{font-size:12px;color:var(--mj-muted,#64748b);margin:8px 0}.folder-list{list-style:none;padding:0;margin:0}.folder-list li{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--mj-border,#e2e8f0)}.folder-list span{min-width:0;overflow-wrap:anywhere;font-size:13px}.folder-list small{color:var(--mj-muted,#64748b)}.folder-actions{display:flex;gap:8px;flex-wrap:wrap;flex-shrink:0}.folder-entry-editor{padding:12px;border:1px solid var(--mj-border,#e2e8f0);margin-top:10px;background:#f8fafc;border-radius:6px}.folder-entry-editor label{display:block;margin-bottom:10px;font-size:13px}.folder-entry-editor input[type=search],.folder-entry-editor select{display:block;width:100%;margin-top:6px;border:1px solid var(--mj-border,#cbd5e1);border-radius:4px;padding:6px;background:white}.folder-confirm{display:flex!important;gap:8px;align-items:center}</style>
