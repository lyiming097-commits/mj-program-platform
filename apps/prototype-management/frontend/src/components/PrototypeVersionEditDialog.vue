<script setup>
// Adapted from this App's upload and architecture dialogs; file changes remain drafts until one save.
import { computed, ref, watch } from "vue";
import { LoaderCircle, Save, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ARCHITECTURE_ACCEPT, FILE_ACCEPT, attachmentValidationMessage } from "@/prototypes";
import { useModalFocus } from "@/composables/useModalFocus";
import ExampleAttachmentField from "./examples/ExampleAttachmentField.vue";
import PrototypeFileLinks from "./PrototypeFileLinks.vue";
import "@/prototypeVersionForm.css";

const props = defineProps({ version: Object, busy: Boolean, suspended: Boolean, conflict: Boolean, error: String, returnFocus: Object, downloadingId: Number });
const emit = defineEmits(["close", "save", "reload", "dirty-change", "preview", "download", "confirm-remove"]);
const groups = [
  { category: "prototype", label: "原型附件", key: "prototypeAttachments", accept: FILE_ACCEPT },
  { category: "architecture", label: "架构图", key: "architectureAttachments", accept: ARCHITECTURE_ACCEPT },
  { category: "other", label: "其他附件", key: "otherAttachments", accept: FILE_ACCEPT },
];
const panel = ref(null), notesInput = ref(null), replacementInput = ref(null), replacementTarget = ref(null);
const notes = ref(""), notesError = ref(""), fieldError = ref("");
const additions = ref({ prototype: [], other: [], architecture: [] }), removals = ref([]), replacements = ref({});
const open = computed(() => Boolean(props.version));
const original = computed(() => groups.flatMap((group) => (props.version?.[group.key] || []).map((file) => ({ ...file, category: group.category }))));
const dirty = computed(() => Boolean(props.version && (notes.value !== (props.version.changeNotes || "")
  || groups.some((group) => additions.value[group.category].length) || removals.value.length || Object.keys(replacements.value).length)));
const locked = computed(() => props.busy || props.suspended || props.conflict);
function close() { if (!props.busy && !props.suspended) emit("close"); }
useModalFocus(open, panel, { initialFocus: notesInput, returnFocus: computed(() => props.returnFocus), onEscape: close });
watch(() => props.version?.id, () => {
  notes.value = props.version?.changeNotes || ""; notesError.value = ""; fieldError.value = "";
  additions.value = { prototype: [], other: [], architecture: [] }; removals.value = []; replacements.value = {}; replacementTarget.value = null;
}, { immediate: true });
watch(dirty, (value) => emit("dirty-change", value), { flush: "sync" });
watch(notes, () => { notesError.value = ""; }, { flush: "sync" });
function removedIds(removed = removals.value, replaced = replacements.value) {
  return [...new Set([...removed, ...Object.keys(replaced).map(Number)])];
}
function pending(category, added = additions.value, replaced = replacements.value) {
  return [...added[category], ...original.value.filter((file) => file.category === category && replaced[file.id]).map((file) => replaced[file.id])];
}
function validate(added = additions.value, replaced = replacements.value, removed = removals.value, requirePrototype = false) {
  const retained = original.value.filter((file) => !removedIds(removed, replaced).includes(file.id));
  for (const group of groups) {
    const error = attachmentValidationMessage(pending(group.category, added, replaced), { imagesOnly: group.category === "architecture" });
    if (error) return error;
  }
  const files = groups.flatMap((group) => pending(group.category, added, replaced));
  const error = attachmentValidationMessage(files, { existing: retained });
  if (error) return error;
  return requirePrototype && !retained.some((file) => file.category === "prototype") && !pending("prototype", added, replaced).length
    ? "每个版本至少需要一个原型附件" : "";
}
function setAdditions(files, category) {
  if (locked.value) return;
  const next = { ...additions.value, [category]: files };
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
  fieldError.value = validate(additions.value, next);
  if (!fieldError.value) replacements.value = next;
}
function remove(file) {
  if (locked.value) return;
  emit("confirm-remove", { file, confirm: () => {
    const next = { ...replacements.value }; delete next[file.id]; replacements.value = next;
    removals.value = [...removals.value, file.id]; fieldError.value = "";
  } });
}
function undoRemoval(file) {
  if (locked.value) return;
  const next = removals.value.filter((id) => id !== file.id);
  fieldError.value = validate(additions.value, replacements.value, next);
  if (!fieldError.value) removals.value = next;
}
function undoReplacement(file) {
  if (locked.value) return;
  const next = { ...replacements.value }; delete next[file.id];
  fieldError.value = validate(additions.value, next);
  if (!fieldError.value) replacements.value = next;
}
function save() {
  if (locked.value || !dirty.value) return;
  notesError.value = notes.value.trim() ? notes.value.length <= 4000 ? "" : "版本更新日志不能超过 4000 个字符" : "请填写版本更新日志";
  if (notesError.value) { notesInput.value?.focus(); return; }
  fieldError.value = validate(additions.value, replacements.value, removals.value, true);
  if (fieldError.value) { panel.value?.querySelector("#prototype-edit-prototype-files-choose")?.focus(); return; }
  emit("save", { changeNotes: notes.value.trim(), removeAttachmentIds: removedIds(),
    prototypeFiles: pending("prototype"), otherFiles: pending("other"), architectureFiles: pending("architecture") });
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="prototype-version-edit-backdrop" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined" @dragover.prevent @drop.prevent>
      <section ref="panel" class="prototype-version-edit-dialog prototype-version-form-dialog" role="dialog" aria-modal="true" aria-labelledby="prototype-version-edit-title" tabindex="-1" @click.stop>
        <header class="prototype-version-edit-header"><h2 id="prototype-version-edit-title">修改 {{ version.label }} 版本</h2><button type="button" class="prototype-icon-button" aria-label="关闭版本修改" :disabled="busy" @click="close"><X :size="18" /></button></header>
        <form id="prototype-version-edit-form" class="prototype-version-edit-body prototype-version-form-body" novalidate @submit.prevent="save">
          <fieldset :disabled="locked">
            <section class="prototype-version-form-card" aria-labelledby="prototype-edit-content-title">
              <header class="prototype-version-form-card-head"><h3 id="prototype-edit-content-title">版本内容</h3></header>
              <div class="prototype-field"><label for="prototype-edit-change-notes">版本更新日志 <span class="prototype-required">*</span></label><textarea id="prototype-edit-change-notes" ref="notesInput" v-model="notes" required rows="3" maxlength="4000" :aria-invalid="Boolean(notesError)" :aria-describedby="notesError ? 'prototype-edit-notes-error' : undefined" /><p v-if="notesError" id="prototype-edit-notes-error" class="prototype-field-error" role="alert">{{ notesError }}</p></div>
            </section>
            <section class="prototype-version-form-card" aria-labelledby="prototype-edit-attachments-title">
              <header class="prototype-version-form-card-head"><h3 id="prototype-edit-attachments-title">版本附件</h3><span>{{ original.length }} 个已上传 · {{ groups.reduce((total, group) => total + pending(group.category).length, 0) }} 个待上传</span></header>
              <section v-for="group in groups" :key="group.category" class="prototype-version-attachment-section" :aria-labelledby="`prototype-edit-${group.category}-title`">
                <h4 :id="`prototype-edit-${group.category}-title`">{{ group.label }}</h4>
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
                        <button type="button" class="prototype-text-button" :aria-label="`替换${group.label} ${file.name}`" @click="chooseReplacement(file)">替换</button>
                        <button v-if="replacements[file.id]" type="button" class="prototype-text-button" :aria-label="`取消替换${group.label} ${file.name}`" @click="undoReplacement(file)">取消替换</button>
                        <button type="button" class="prototype-text-button danger" :aria-label="`删除${group.label} ${file.name}`" @click="remove(file)">删除</button>
                      </template>
                    </div>
                  </li>
                </ul>
                <div class="prototype-upload-field"><label :for="`prototype-edit-${group.category}-files`">新增{{ group.label }}</label>
                  <ExampleAttachmentField :id="`prototype-edit-${group.category}-files`" :model-value="additions[group.category]" :accept="group.accept" dropzone list-appearance="version" :selected-label="`待上传${group.label}`" :choose-label="`选择${group.label}`" drop-hint="拖拽文件到这里，或点击选择" :disabled="locked" :invalid="Boolean(fieldError)" described-by="prototype-edit-help prototype-edit-files-error" @update:model-value="setAdditions($event, group.category)" />
                </div>
              </section>
              <input ref="replacementInput" type="file" class="sr-only" :accept="replacementTarget?.category === 'architecture' ? ARCHITECTURE_ACCEPT : FILE_ACCEPT" aria-label="替换附件文件" :disabled="locked" :aria-invalid="Boolean(fieldError)" aria-describedby="prototype-edit-files-error" @change="replace" />
              <p id="prototype-edit-help" class="prototype-help">每版至少保留一个原型附件。单文件 ≤50MB；全部附件最多 20 个、合计 ≤100MB。架构图支持 PNG、JPG/JPEG、GIF、WEBP、SVG。删除和替换统一保存后生效，旧文件不可恢复，操作记录保留。</p>
              <p id="prototype-edit-files-error" class="prototype-field-error" :role="fieldError ? 'alert' : undefined">{{ fieldError }}</p>
            </section>
          </fieldset>
        </form>
        <div v-if="error" class="prototype-error" role="alert">{{ error }}<button v-if="conflict" type="button" class="prototype-text-button" @click="emit('reload')">重新加载并核对</button></div>
        <div v-if="busy" class="prototype-saving" role="status"><LoaderCircle :size="16" class="animate-spin" /><span>正在上传并保存版本…</span><progress aria-label="正在保存版本及附件" /></div>
        <footer class="prototype-version-edit-footer"><button type="button" class="prototype-button" :disabled="busy" @click="close">取消</button><button type="submit" form="prototype-version-edit-form" class="prototype-button primary" :disabled="locked || !dirty"><Save :size="16" />保存版本</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.prototype-version-edit-backdrop { position: fixed; inset: 0; z-index: var(--mj-layer-dialog); display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 40%); }
.prototype-version-edit-dialog { display: flex; width: 680px; max-width: 100%; max-height: calc(100dvh - 32px); flex-direction: column; overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius); background: var(--mj-surface); box-shadow: 0 20px 60px rgb(15 23 42 / 20%); }
.prototype-version-edit-header { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: var(--mj-space); border-bottom: 1px solid var(--mj-border); padding: 16px var(--prototype-drawer-padding); }
.prototype-version-edit-header h2 { margin: 0; font-size: 16px; font-weight: 600; color: var(--mj-text); }
.prototype-version-edit-body .prototype-field-error { color: var(--mj-danger); font-size: var(--mj-caption-size); margin-top: 4px; }
.prototype-version-edit-body textarea[aria-invalid="true"] { border-color: var(--mj-danger); }
.prototype-version-edit-footer { display: flex; flex-shrink: 0; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--mj-border); padding: 12px var(--prototype-drawer-padding); }
.prototype-version-edit-dialog button:disabled { cursor: not-allowed; opacity: .45; }
</style>
