<script setup>
import { computed, ref, watch } from "vue";
import { LoaderCircle, Save, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { ARCHITECTURE_ACCEPT, attachmentValidationMessage } from "@/prototypes";
import { useModalFocus } from "@/composables/useModalFocus";
import ExampleAttachmentField from "./examples/ExampleAttachmentField.vue";
import PrototypeFileLinks from "./PrototypeFileLinks.vue";

const props = defineProps({ version: Object, busy: Boolean, suspended: Boolean, conflict: Boolean, error: String, returnFocus: Object, downloadingId: Number });
const emit = defineEmits(["close", "save", "reload", "dirty-change", "preview", "download", "confirm-remove"]);
const panel = ref(null), replacementInput = ref(null), replacementTarget = ref(null);
const additions = ref([]), removals = ref([]), replacements = ref({}), fieldError = ref("");
const open = computed(() => Boolean(props.version));
const original = computed(() => props.version?.architectureAttachments || []);
const dirty = computed(() => Boolean(additions.value.length || removals.value.length || Object.keys(replacements.value).length));
const initialFocus = computed(() => panel.value?.querySelector("#prototype-architecture-files-choose"));
const locked = computed(() => props.busy || props.suspended);
const pendingFiles = computed(() => [...additions.value, ...Object.values(replacements.value)]);
function close() { if (!locked.value) emit("close"); }
useModalFocus(open, panel, { initialFocus, returnFocus: computed(() => props.returnFocus), onEscape: close });
watch(() => props.version?.id, () => {
  additions.value = []; removals.value = []; replacements.value = {}; fieldError.value = ""; replacementTarget.value = null;
});
watch(dirty, (value) => emit("dirty-change", value));
function validate(files, removedIds) {
  const version = props.version || {};
  return attachmentValidationMessage(files, { imagesOnly: true, existing: [
    ...(version.prototypeAttachments || []), ...(version.otherAttachments || []),
    ...original.value.filter((file) => !removedIds.includes(file.id)),
  ] });
}
function removedIds() { return [...new Set([...removals.value, ...Object.keys(replacements.value).map(Number)])]; }
function setAdditions(files) {
  if (locked.value) return;
  fieldError.value = validate([...files, ...Object.values(replacements.value)], removedIds());
  if (!fieldError.value) additions.value = files;
}
function chooseReplacement(file) {
  if (locked.value) return;
  replacementTarget.value = file;
  replacementInput.value?.click();
}
function replace(event) {
  const file = event.target.files?.[0]; event.target.value = "";
  if (locked.value || !file || !replacementTarget.value) return;
  const replacementsNext = { ...replacements.value, [replacementTarget.value.id]: file };
  const removedNext = [...new Set([...removals.value, ...Object.keys(replacementsNext).map(Number)])];
  fieldError.value = validate([...additions.value, ...Object.values(replacementsNext)], removedNext);
  if (!fieldError.value) replacements.value = replacementsNext;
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
  fieldError.value = validate(pendingFiles.value, [...new Set([...next, ...Object.keys(replacements.value).map(Number)])]);
  if (!fieldError.value) removals.value = next;
}
function undoReplacement(file) {
  if (locked.value) return;
  const next = { ...replacements.value }; delete next[file.id];
  fieldError.value = validate([...additions.value, ...Object.values(next)], [...new Set([...removals.value, ...Object.keys(next).map(Number)])]);
  if (!fieldError.value) replacements.value = next;
}
function save() {
  if (locked.value || props.conflict || !dirty.value) return;
  fieldError.value = validate(pendingFiles.value, removedIds());
  if (!fieldError.value) emit("save", { files: pendingFiles.value, removeAttachmentIds: removedIds() });
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="prototype-architecture-backdrop" v-backdrop-dismiss="close" :inert="suspended ? true : undefined" :aria-hidden="suspended ? 'true' : undefined" @dragover.prevent @drop.prevent>
      <section ref="panel" class="prototype-architecture-dialog" role="dialog" aria-modal="true" aria-labelledby="prototype-architecture-title" tabindex="-1" @click.stop>
        <header class="prototype-architecture-header"><h2 id="prototype-architecture-title">管理 {{ version.label }} 架构图</h2><button type="button" class="prototype-icon-button" aria-label="关闭架构图管理" :disabled="busy" @click="close"><X :size="18" /></button></header>
        <form id="prototype-architecture-form" class="prototype-architecture-body" novalidate @submit.prevent="save">
          <fieldset :disabled="busy">
            <ul v-if="original.length" class="prototype-architecture-list" aria-label="已上传架构图">
              <li v-for="file in original" :key="file.id" :data-attachment-id="file.id">
                <PrototypeFileLinks :files="[file]" :disabled="locked" :downloading-id="downloadingId" @preview="emit('preview', $event)" @download="emit('download', $event)" />
                <p v-if="removals.includes(file.id)" class="prototype-help">待删除（保存后生效）</p>
                <p v-else-if="replacements[file.id]" class="prototype-help">将替换为：{{ replacements[file.id].name }}</p>
                <div class="prototype-architecture-actions">
                  <button v-if="removals.includes(file.id)" type="button" class="prototype-text-button" :aria-label="`撤销删除架构图 ${file.name}`" @click="undoRemoval(file)">撤销删除</button>
                  <template v-else>
                    <button type="button" class="prototype-text-button" :aria-label="`替换架构图 ${file.name}`" @click="chooseReplacement(file)">替换</button>
                    <button v-if="replacements[file.id]" type="button" class="prototype-text-button" :aria-label="`取消替换架构图 ${file.name}`" @click="undoReplacement(file)">取消替换</button>
                    <button type="button" class="prototype-text-button danger" :aria-label="`删除架构图 ${file.name}`" @click="remove(file)">删除</button>
                  </template>
                </div>
              </li>
            </ul>
            <div class="prototype-upload-field"><label for="prototype-architecture-files">新增架构图</label>
              <ExampleAttachmentField id="prototype-architecture-files" :model-value="additions" :accept="ARCHITECTURE_ACCEPT" dropzone choose-label="选择架构图" drop-hint="拖拽图片到这里，或点击选择" :disabled="locked || conflict" :invalid="Boolean(fieldError)" described-by="prototype-architecture-help prototype-architecture-error" @update:model-value="setAdditions" />
            </div>
            <input ref="replacementInput" type="file" class="sr-only" :accept="ARCHITECTURE_ACCEPT" aria-label="替换架构图文件" :disabled="locked || conflict" :aria-invalid="Boolean(fieldError)" aria-describedby="prototype-architecture-error" @change="replace" />
            <p id="prototype-architecture-help" class="prototype-help">支持 PNG、JPG/JPEG、GIF、WEBP、SVG，可上传多张。单文件 ≤50MB；本版本全部附件最多 20 个、合计 ≤100MB。修改在保存后生效。</p>
            <p id="prototype-architecture-error" class="prototype-field-error" :role="fieldError ? 'alert' : undefined">{{ fieldError }}</p>
          </fieldset>
        </form>
        <div v-if="error" class="prototype-error" role="alert">{{ error }}<button v-if="conflict" type="button" class="prototype-text-button" @click="emit('reload')">重新加载并核对</button></div>
        <div v-if="busy" class="prototype-saving" role="status"><LoaderCircle :size="16" class="animate-spin" /><span>正在上传并保存架构图…</span><progress aria-label="正在上传架构图" /></div>
        <footer class="prototype-architecture-footer"><button type="button" class="prototype-button" :disabled="busy" @click="close">取消</button><button type="submit" form="prototype-architecture-form" class="prototype-button primary" :disabled="locked || conflict || !dirty"><Save :size="16" />保存架构图</button></footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.prototype-architecture-backdrop { position: fixed; inset: 0; z-index: var(--mj-layer-dialog); display: flex; align-items: center; justify-content: center; padding: 16px; background: rgb(15 23 42 / 40%); }
.prototype-architecture-dialog { display: flex; width: 680px; max-width: 100%; max-height: calc(100dvh - 32px); flex-direction: column; overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-dialog-radius); background: var(--mj-surface); box-shadow: 0 20px 60px rgb(15 23 42 / 20%); }
.prototype-architecture-header { display: flex; flex-shrink: 0; align-items: center; justify-content: space-between; gap: var(--mj-space); border-bottom: 1px solid var(--mj-border); padding: 16px var(--prototype-drawer-padding); }
.prototype-architecture-header h2 { margin: 0; font-size: 16px; font-weight: 600; color: var(--mj-text); }
.prototype-architecture-body { min-height: 0; overflow-y: auto; padding: var(--prototype-drawer-padding); }
.prototype-architecture-body fieldset { min-width: 0; margin: 0; border: 0; padding: 0; }
.prototype-architecture-list { margin: 0; padding: 0; list-style: none; }
.prototype-architecture-list li { border-bottom: 1px solid var(--mj-border); padding: 12px 0; }
.prototype-architecture-actions { display: flex; gap: 12px; margin-top: 8px; }
.prototype-architecture-footer { display: flex; flex-shrink: 0; justify-content: flex-end; gap: 8px; border-top: 1px solid var(--mj-border); padding: 12px var(--prototype-drawer-padding); }
.prototype-architecture-dialog button:disabled { cursor: not-allowed; opacity: .45; }
</style>
