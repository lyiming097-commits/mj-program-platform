<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import PriceRemarksPopover from "./ProductArchivePriceRemarksPopover_web.vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";

const props = defineProps({ item: { type: Object, required: true }, anchor: { type: Object, required: true }, stage: { type: String, default: "modification" }, canEdit: Boolean });
const emit = defineEmits(["close", "saved"]);
const context = useProductArchiveWorkspaceContext();
const stages = [{ id: "modification", label: "价格修改" }, { id: "validation", label: "价格校验" }];
const savedItem = ref({ ...props.item });
const original = ref(props.item.remarks?.[props.stage]?.text || "");
const draft = ref(original.value);
const input = ref(null);
const error = ref("");
const saving = ref(false);
const composing = ref(false);
const dirty = computed(() => props.canEdit && draft.value !== original.value);
const notes = computed(() => stages
  .filter(row => (props.stage === "validation" && row.id === "modification")
    || (savedItem.value.remarks?.[row.id]?.text && (!props.canEdit || row.id !== props.stage)))
  .map(row => ({ ...row, ...savedItem.value.remarks?.[row.id], previousStage: props.stage === "validation" && row.id === "modification" })));
const count = computed(() => [...draft.value].length);
const stageLabel = computed(() => stages.find(row => row.id === props.stage)?.label || "本阶段");
const status = computed(() => saving.value ? "正在保存…" : error.value ? "保存失败，内容已保留" : composing.value || dirty.value ? "等待自动保存" : context.priceModificationPreviewEnabled ? "预览：已自动保存" : "已自动保存");
const time = value => value ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "";
const autosaveDelay = 600;
let timer;
let pending;
let disposed = false;
let changed = false;
function stopTimer() { clearTimeout(timer); timer = null; }
function discard() { stopTimer(); error.value = ""; draft.value = original.value; }
function schedule() {
  stopTimer();
  if (!dirty.value || composing.value || saving.value || error.value || context.confirmDialog.open) return;
  timer = setTimeout(() => save(), autosaveDelay);
}
async function save() {
  stopTimer();
  if (pending) return pending;
  if (!dirty.value) return true;
  if (composing.value || context.confirmDialog.open) return false;
  if (count.value > 2000) { error.value = "备注不能超过 2000 字，请缩短后重试。"; return false; }
  saving.value = true;
  error.value = "";
  const text = draft.value;
  pending = (async () => {
    try {
      const item = await context.savePriceStageRemark(savedItem.value, props.stage, text, { silent: true });
      if (disposed) return false;
      savedItem.value = { ...savedItem.value, ...item };
      original.value = item.remarks?.[props.stage]?.text || "";
      if (draft.value === text) draft.value = original.value;
      changed = true;
      emit("saved", savedItem.value);
      return true;
    } catch (cause) { if (!disposed) error.value = context.formatApiError(cause); return false; }
    finally { saving.value = false; pending = null; }
  })();
  const success = await pending;
  if (success && !disposed) schedule();
  return success;
}
async function flush() {
  stopTimer();
  if (composing.value) return false;
  while (!disposed && (dirty.value || pending)) {
    if (!await save()) return false;
  }
  return !disposed;
}
async function close(restoreFocus = true) {
  if (context.confirmDialog.open || !await flush()) return;
  emit("close", changed);
  if (restoreFocus && props.anchor.isConnected) props.anchor.focus({ preventScroll: true });
}
function abandon() {
  stopTimer();
  context.askConfirm({ title: "是否放弃修改", message: "尚未保存的备注修改将被放弃，已保存的内容保留。", confirmText: "确认放弃", cancelText: "继续编辑", tone: "danger", manageFocus: true,
    action: () => { discard(); emit("close", changed); props.anchor?.focus({ preventScroll: true }); } });
}
watch(draft, () => { error.value = ""; schedule(); }, { flush: "sync" });
watch(dirty, value => context.setPriceRemarkGuard(value, discard, flush), { immediate: true, flush: "sync" });
watch(() => context.confirmDialog.open, open => { if (open) stopTimer(); else schedule(); });
onMounted(async () => {
  await nextTick();
  if (props.canEdit && input.value) {
    input.value.focus({ preventScroll: true });
    input.value.setSelectionRange(input.value.value.length, input.value.value.length);
  }
});
onBeforeUnmount(() => { disposed = true; stopTimer(); context.setPriceRemarkGuard(false); });
</script>

<template>
  <PriceRemarksPopover :item="item" :anchor="anchor" controlled :suspended="context.confirmDialog.open" :autofocus-close="!canEdit" @request-close="close">
    <div class="space-y-3 px-4 py-3">
      <section v-for="note in notes" :key="note.id" :aria-label="`${note.label}备注`" class="border-b border-slate-200 pb-3">
        <h3 class="text-xs font-semibold text-slate-700">{{ note.previousStage ? `${note.label}备注（只读）` : note.label }}</h3>
        <p class="mt-2 whitespace-pre-wrap break-words text-sm leading-6 text-slate-800" :class="note.previousStage ? 'min-h-24 max-h-40 overflow-y-auto rounded-md border border-slate-200 bg-slate-50 px-3 py-2' : ''">{{ note.text }}</p>
        <p v-if="note.text || note.authorName || note.updatedAt" class="mt-2 text-xs text-slate-500">{{ note.authorName || '提交人' }}<span v-if="note.updatedAt"> · {{ time(note.updatedAt) }}</span></p>
      </section>
      <div v-if="canEdit">
        <label for="price-stage-remark" class="mb-2 block text-xs font-semibold text-slate-700">{{ stageLabel }}备注</label>
        <textarea id="price-stage-remark" ref="input" v-model="draft" rows="5" :aria-invalid="count > 2000" aria-describedby="price-remark-status price-remark-limit" @compositionstart="composing = true; stopTimer()" @compositionend="composing = false; schedule()" class="w-full resize-y rounded-md border border-slate-300 px-3 py-2 text-sm leading-6 outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100" placeholder="填写需要交接的说明" />
        <div class="mt-1 flex justify-between gap-2 text-xs">
          <span id="price-remark-status" role="status" class="text-slate-500">{{ status }}</span>
          <span id="price-remark-limit" :class="count > 2000 ? 'text-red-600' : 'text-slate-400'">{{ count }}/2000 字</span>
        </div>
      </div>
      <p v-else-if="!notes.length" class="text-sm text-slate-400">暂无备注</p>
      <div v-if="error" class="space-y-2">
        <p role="alert" class="text-sm leading-6 text-red-600">{{ error }}</p>
        <div class="flex gap-3 text-xs font-semibold">
          <button type="button" :disabled="saving || count > 2000" class="text-blue-700 disabled:opacity-50" @click="save">重试保存</button>
          <button type="button" :disabled="saving" class="text-slate-600 disabled:opacity-50" @click="abandon">放弃修改</button>
        </div>
      </div>
    </div>
  </PriceRemarksPopover>
</template>
