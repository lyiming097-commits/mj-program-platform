<script setup>
// School-source UUIDs and upload limits; pending file changes commit with the notes.
import { computed, onMounted, ref, watch } from "vue";
import { FolderOpen, LoaderCircle, Save, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
const ARCHITECTURE_ACCEPT = ".png,.jpg,.jpeg,.gif,.webp,.svg";
const FILE_ACCEPT = "";
function attachmentValidationMessage(files, { imagesOnly = false } = {}) {
  if (files.length > 20) return "每次最多上传 20 个附件。";
  for (const file of files) {
    if (!file.size) return `“${file.name}”为空文件。`;
    if (file.size > 500 * 1024 * 1024) return `“${file.name}”超过 500 MB。`;
    if (imagesOnly && !/\.(png|jpe?g|gif|webp|svg)$/i.test(file.name)) return "架构图支持 PNG、JPG/JPEG、GIF、WEBP、SVG。";
  }
  return "";
}
import { useModalFocus } from "@/composables/useModalFocus";
import PrototypeFolderField from '@/components/PrototypeFolderField.vue';
import ExampleAttachmentField from "@/components/examples/ExampleAttachmentField.vue";
import PrototypeFileLinks from "@/components/PrototypeFileLinks.vue";
import "@/prototypeVersionForm.css";

const props = defineProps({ repositoryEnabled: Boolean, version: Object, abovePreview: Boolean, busy: Boolean, suspended: Boolean, conflict: Boolean, error: String, returnFocus: Object, downloadingId: String });
const emit = defineEmits(["close", "save", "reload", "dirty-change", "preview", "download"]);
const allGroups = [
  { category: "prototype", label: "原型附件", key: "prototype", accept: FILE_ACCEPT },
  { category: "architecture", label: "架构图", key: "architecture", accept: ARCHITECTURE_ACCEPT },
  { category: "other", label: "其他附件", key: "other", accept: FILE_ACCEPT },
];
const groups = allGroups.filter(group => !props.repositoryEnabled || group.key !== 'prototype');
const panel = ref(null), notesInput = ref(null), replacementInput = ref(null), replacementTarget = ref(null);
const notes = ref(""), notesError = ref(""), fieldError = ref("");
const additions = ref({ prototype: [], other: [], architecture: [] }), removals = ref([]), replacements = ref({});
const folderField = ref(null), prototypeFolders = ref([]), folderEntries = ref({}), folderPreviewOpen = ref(false);
const prototypeLimitError = "每个版本最多保留一个原型附件。";
const prototypeSlotTaken = computed(() => prototypeCount() > 0);
const folderAttachments = computed(() => (props.version?.attachments || []).filter(f => f.storage_type === 'folder' && !removals.value.includes(f.id)));
const activated = ref(false);
onMounted(() => { activated.value = true; });
const open = computed(() => activated.value && Boolean(props.version));
const creating = computed(() => props.version?.id === 'new');
const original = computed(() => groups.flatMap((group) => (props.version?.attachments || []).filter(file => file.kind === group.key).map((file) => ({ ...file, category: group.category }))));
const pendingCount = computed(() => groups.reduce((total, group) => total + pending(group.category).length, 0) + prototypeFolders.value.length);
const dirty = computed(() => Boolean(props.version && (prototypeFolders.value.length || Object.keys(folderEntries.value).length || notes.value !== (props.version.notes || "")
  || groups.some((group) => additions.value[group.category].length) || removals.value.length || Object.keys(replacements.value).length)));
const locked = computed(() => props.busy || props.suspended || folderPreviewOpen.value || props.conflict);
function close() { if (!props.busy && !props.suspended && !folderPreviewOpen.value) emit("close"); }
useModalFocus(open, panel, { initialFocus: notesInput, returnFocus: computed(() => props.returnFocus), onEscape: close });
function reset() {
  notes.value = props.version?.notes || ""; notesError.value = ""; fieldError.value = "";
  additions.value = { prototype: [], other: [], architecture: [] }; removals.value = []; replacements.value = {}; replacementTarget.value = null; prototypeFolders.value = []; folderEntries.value = {};
}
defineExpose({ discard: reset, retry: save });
watch(() => props.version, reset, { immediate: true });
watch(dirty, (value) => emit("dirty-change", value), { flush: "sync" });
watch(notes, () => { notesError.value = ""; }, { flush: "sync" });
function removedIds(removed = removals.value, replaced = replacements.value) {
  return [...new Set([...removed, ...Object.keys(replaced)])];
}
function pending(category, added = additions.value, replaced = replacements.value) {
  return [...added[category], ...original.value.filter((file) => file.category === category && replaced[file.id]).map((file) => replaced[file.id])];
}
function prototypeCount(added = additions.value) {
  const kept = (props.version?.attachments || []).filter(file => file.kind === "prototype" && !removals.value.includes(file.id));
  const keptIds = new Set(kept.map(file => file.id));
  const newFolders = prototypeFolders.value.filter(folder => !keptIds.has(folder.replaceId));
  return kept.length + added.prototype.length + newFolders.length;
}
function validate(added = additions.value, replaced = replacements.value) {

  for (const group of groups) {
    const error = attachmentValidationMessage(pending(group.category, added, replaced), { imagesOnly: group.category === "architecture" });
    if (error) return error;
  }
  const files = groups.flatMap((group) => pending(group.category, added, replaced));
  const error = attachmentValidationMessage(files);
  if (error) return error;
  return "";
}
function setAdditions(files, category) {
  if (locked.value) return;
  const next = { ...additions.value, [category]: files };
  if (category === "prototype" && files.length > additions.value.prototype.length && prototypeCount(next) > 1) {
    fieldError.value = prototypeLimitError;
    return;
  }
  const removed = new Set([...removedIds(), ...prototypeFolders.value.map(f => f.replaceId).filter(Boolean)]);
  if ((props.version.attachments || []).length - removed.size + Object.values(additions.value).reduce((n,files)=>n+files.length,0) + Object.keys(replacements.value).length + prototypeFolders.value.length > 20) { fieldError.value = '每个版本最多 20 个逻辑附件'; return; }
  fieldError.value = validate(next);
  if (!fieldError.value) additions.value = next;
}
function chooseReplacement(file) {
  if (locked.value) return;
  replacementTarget.value = file;
  replacementInput.value?.click();
}
function replace(event) {
  const file = event.target.files?.[0]; event.target.value = "";
  if (locked.value || !file || !replacementTarget.value) return;
  const next = { ...replacements.value, [replacementTarget.value.id]: file };
  const removed = new Set([...removedIds(), ...prototypeFolders.value.map(f => f.replaceId).filter(Boolean)]);
  if ((props.version.attachments || []).length - removed.size + Object.values(additions.value).reduce((n,files)=>n+files.length,0) + Object.keys(replacements.value).length + prototypeFolders.value.length > 20) { fieldError.value = '每个版本最多 20 个逻辑附件'; return; }
  fieldError.value = validate(additions.value, next);
  if (!fieldError.value) replacements.value = next;
}
function remove(file) {
  if (locked.value) return;
  const next = { ...replacements.value }; delete next[file.id]; replacements.value = next;
  removals.value = [...removals.value, file.id]; fieldError.value = "";
}
function undoRemoval(file) {
  if (locked.value) return;
  const next = removals.value.filter((id) => id !== file.id);
  const removed = new Set([...removedIds(), ...prototypeFolders.value.map(f => f.replaceId).filter(Boolean)]);
  if ((props.version.attachments || []).length - removed.size + Object.values(additions.value).reduce((n,files)=>n+files.length,0) + Object.keys(replacements.value).length + prototypeFolders.value.length > 20) { fieldError.value = '每个版本最多 20 个逻辑附件'; return; }
  fieldError.value = validate(additions.value, replacements.value, next);
  if (!fieldError.value) removals.value = next;
}
function undoReplacement(file) {
  if (locked.value) return;
  const next = { ...replacements.value }; delete next[file.id];
  const removed = new Set([...removedIds(), ...prototypeFolders.value.map(f => f.replaceId).filter(Boolean)]);
  if ((props.version.attachments || []).length - removed.size + Object.values(additions.value).reduce((n,files)=>n+files.length,0) + Object.keys(replacements.value).length + prototypeFolders.value.length > 20) { fieldError.value = '每个版本最多 20 个逻辑附件'; return; }
  fieldError.value = validate(additions.value, next);
  if (!fieldError.value) replacements.value = next;
}
function save() {
  if (locked.value || (!props.repositoryEnabled && !folderField.value?.validate())) return;
  notesError.value = notes.value.trim() ? notes.value.length <= 4000 ? "" : "版本更新日志不能超过 4000 个字符" : "请填写版本更新日志";
  if (notesError.value) { notesInput.value?.focus(); return; }
  if (prototypeCount() > 1) {
    fieldError.value = prototypeLimitError;
    return;
  }
  const removed = new Set([...removedIds(), ...prototypeFolders.value.map(f => f.replaceId).filter(Boolean)]);
  if ((props.version.attachments || []).length - removed.size + Object.values(additions.value).reduce((n,files)=>n+files.length,0) + Object.keys(replacements.value).length + prototypeFolders.value.length > 20) { fieldError.value = '每个版本最多 20 个逻辑附件'; return; }
  fieldError.value = validate(additions.value, replacements.value, removals.value, true);
  if (fieldError.value) { panel.value?.querySelector("#school-version-edit-prototype-files-choose")?.focus(); return; }
  emit("save", { revision: props.version.revision, notes: notes.value.trim(), projectId: props.version.project_id, prototypeFolders: prototypeFolders.value, folder_entries: Object.entries(folderEntries.value).filter(([id]) => !removals.value.includes(id) && !prototypeFolders.value.some(f => f.replaceId === id)).map(([attachment_id,entry_path]) => ({ attachment_id,entry_path })), remove_attachment_ids: [...removedIds(), ...prototypeFolders.value.map(f => f.replaceId).filter(Boolean)],
    prototype_files: pending("prototype"), other_files: pending("other"), architecture_files: pending("architecture") });
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="school-version-form-backdrop" :style="abovePreview ? {zIndex: 'var(--mj-layer-dialog-menu,180)'} : undefined" v-backdrop-dismiss="close" :inert="(suspended || folderPreviewOpen) ? true : undefined" :aria-hidden="(suspended || folderPreviewOpen) ? 'true' : undefined" @dragover.prevent @drop.prevent>
      <section ref="panel" class="school-version-form-dialog prototype-version-form-dialog prototype-version-compact-dialog" role="dialog" aria-modal="true" aria-labelledby="school-version-edit-title" tabindex="-1" @click.stop>
        <header class="prototype-version-edit-header"><div><h2 id="school-version-edit-title">{{ creating ? '新增版本' : `修改 ${version.number ? 'V' + version.number : '草稿'} 版本` }}</h2><p>填写更新日志，添加或维护版本附件</p></div><button type="button" class="prototype-icon-button" aria-label="关闭版本表单" :disabled="busy" @click="close"><X :size="18" /></button></header>
        <form id="school-version-edit-form" class="prototype-version-edit-body prototype-version-form-body" novalidate @submit.prevent="save()">
          <fieldset :disabled="locked">
            <section class="prototype-version-form-card prototype-version-notes-card">
              <div class="prototype-field"><label for="school-version-edit-change-notes">版本更新日志 <span class="prototype-required">*</span></label><textarea id="school-version-edit-change-notes" ref="notesInput" v-model="notes" required rows="3" maxlength="4000" placeholder="说明本次版本的新增内容、调整或修复" :aria-invalid="Boolean(notesError)" :aria-describedby="notesError ? 'school-version-edit-notes-error' : undefined" /><p v-if="notesError" id="school-version-edit-notes-error" class="prototype-field-error" role="alert">{{ notesError }}</p></div>
            </section>
            <section class="prototype-version-form-card" aria-labelledby="school-version-edit-attachments-title">
              <header class="prototype-version-form-card-head"><h3 id="school-version-edit-attachments-title">版本附件</h3><span>{{ original.length - removals.length }} 个保留 · {{ pendingCount }} 个待上传</span></header>
              <div class="prototype-version-attachment-grid"><section v-for="group in groups" :key="group.category" class="prototype-version-attachment-section" :class="{ 'is-prototype': group.category === 'prototype' }" :aria-labelledby="`school-version-edit-${group.category}-title`">
                <div class="prototype-version-group-heading"><h4 :id="`school-version-edit-${group.category}-title`">{{ group.label }}</h4><span>{{ group.category === 'prototype' ? '每版最多一个，支持单文件或静态原型文件夹' : group.category === 'architecture' ? '支持 PNG、JPG、GIF、WEBP、SVG' : '补充文档及其他资料' }}</span></div>
                <p v-if="original.some((file) => file.category === group.category)" class="prototype-version-attachment-list-label">已上传</p>
                <ul v-if="original.some((file) => file.category === group.category)" class="prototype-version-edit-list prototype-version-attachment-list" :aria-label="`已上传${group.label}`">
                  <li v-for="file in original.filter((file) => file.category === group.category)" :key="file.id" class="prototype-version-attachment-row" :data-attachment-id="file.id" :class="{ 'is-pending-removal': removals.includes(file.id) }">
                    <div class="prototype-version-attachment-info">
                      <PrototypeFileLinks :files="[file]" :disabled="locked" :downloading-id="downloadingId" @preview="emit('preview', $event)" @download="emit('download', $event)" />
                      <p class="prototype-version-attachment-status">
                        <template v-if="removals.includes(file.id)">待删除（保存后生效）</template>
                        <template v-else-if="replacements[file.id]"><span class="prototype-version-replacement-name" :title="`将替换为：${replacements[file.id].name}`">将替换为：{{ replacements[file.id].name }}</span><span>（保存后生效）</span></template>
                        <template v-else>已上传</template>
                      </p>
                    </div>
                    <div class="prototype-version-edit-actions">
                      <button v-if="removals.includes(file.id)" type="button" class="prototype-text-button" :aria-label="`撤销删除${group.label} ${file.name}`" @click="undoRemoval(file)">撤销删除</button>
                      <template v-else>
                        <button type="button" class="prototype-text-button" :aria-label="`替换${group.label} ${file.name}`" v-if="file.storage_type !== 'folder'" @click="chooseReplacement(file)">替换</button>
                        <button v-if="replacements[file.id]" type="button" class="prototype-text-button" :aria-label="`取消替换${group.label} ${file.name}`" @click="undoReplacement(file)">取消替换</button>
                        <button type="button" class="prototype-text-button danger" :aria-label="`删除${group.label} ${file.name}`" @click="remove(file)">删除</button>
                      </template>
                    </div>
                  </li>
                </ul>
                <div class="prototype-upload-field">
                  <ExampleAttachmentField :id="`school-version-edit-${group.category}-files`" :model-value="additions[group.category]" :accept="group.accept" inline list-appearance="version" :selected-label="`待上传${group.label}`" :choose-label="`选择${group.label}`" :drop-hint="group.category === 'prototype' && prototypeSlotTaken ? '' : '也可拖拽文件到此处'" :disabled="locked" :selection-disabled="group.category === 'prototype' && prototypeSlotTaken" :multiple="group.category !== 'prototype'" :invalid="Boolean(fieldError)" described-by="school-version-edit-help school-version-edit-files-error" @update:model-value="setAdditions($event, group.category)"><template v-if="group.category === 'prototype'" #actions><button type="button" class="prototype-button" :disabled="locked || prototypeSlotTaken" @click="folderField?.choose()"><FolderOpen :size="16" aria-hidden="true"/>上传文件夹</button></template></ExampleAttachmentField>
                </div>
                <PrototypeFolderField v-if="group.category === 'prototype'" :ref="value => folderField = value" v-model="prototypeFolders" v-model:entries="folderEntries" compact :existing="folderAttachments" :disabled="locked" @preview-change="folderPreviewOpen = $event"/>
              </section></div>
              <input ref="replacementInput" type="file" class="sr-only" :accept="replacementTarget?.category === 'architecture' ? ARCHITECTURE_ACCEPT : FILE_ACCEPT" aria-label="替换附件文件" :disabled="locked" :aria-invalid="Boolean(fieldError)" aria-describedby="school-version-edit-files-error" @change="replace" />
              <p id="school-version-edit-help" class="prototype-help prototype-version-form-help">每版最多 20 个附件，单文件不超过 500 MB；文件夹最多 5,000 个文件、合计 500 MB，需确认一个 HTML 入口。附件变更在保存后生效。</p>
              <p id="school-version-edit-files-error" class="prototype-field-error" :role="fieldError ? 'alert' : undefined">{{ fieldError }}</p>
            </section>
          </fieldset>
        </form>
        <div v-if="error" class="prototype-error" role="alert">{{ error }}<button v-if="conflict" type="button" class="prototype-text-button" @click="emit('reload')">重新加载并核对</button></div>
        <div v-if="busy" class="prototype-saving" role="status"><LoaderCircle :size="16" class="animate-spin" /><span>正在上传并保存版本…</span></div>
        <footer class="prototype-version-edit-footer"><button type="button" class="prototype-button" :disabled="busy" @click="close">取消</button><button type="submit" form="school-version-edit-form" class="prototype-button primary" :disabled="locked || (!creating && !dirty)"><Save :size="16" />{{ creating ? '发布版本' : '保存版本' }}</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.school-version-form-backdrop { position: fixed; inset: 0; z-index: var(--mj-layer-dialog); display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 40%); }
.school-version-form-dialog { display: flex; width: 680px; max-width: 100%; max-height: calc(100dvh - 32px); flex-direction: column; overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius); background: var(--mj-surface); box-shadow: 0 20px 60px rgb(15 23 42 / 20%); }
.prototype-version-edit-header { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: var(--mj-space); border-bottom: 1px solid var(--mj-border); padding: 16px var(--prototype-drawer-padding); }
.prototype-version-edit-header h2 { margin: 0; font-size: 16px; font-weight: 600; color: var(--mj-text); }
.prototype-version-edit-body .prototype-field-error { color: var(--mj-danger); font-size: var(--mj-caption-size); margin-top: 4px; }
.prototype-version-edit-body textarea[aria-invalid="true"] { border-color: var(--mj-danger); }
.prototype-version-edit-footer { display: flex; flex-shrink: 0; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--mj-border); padding: 12px var(--prototype-drawer-padding); }
.school-version-form-dialog button:disabled { cursor: not-allowed; opacity: .45; }
</style>
