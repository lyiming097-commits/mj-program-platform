<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef } from "vue";
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import ExpenseSelect from "./ExpenseSelect.vue";

const props = defineProps({ targets: { type: Array, default: () => [] }, busy: Boolean, supported: Boolean, error: String });
const emit = defineEmits(["close", "confirm"]);
const note = defineModel("note", { type: String, default: "" });
const targetKey = defineModel("targetKey", { type: String, default: "" });
const dialog = useTemplateRef("dialog"), reasonInput = useTemplateRef("reasonInput");
const attempted = ref(false), discard = ref(false);
const target = computed(() => props.targets.find(row => row.key === targetKey.value));
const invalid = computed(() => attempted.value && !note.value.trim());
let previousFocus;
onMounted(() => { previousFocus = document.activeElement; dialog.value.showModal(); reasonInput.value?.focus(); });
onBeforeUnmount(() => { dialog.value?.close(); nextTick(() => { if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true }); }); });
function close() {
  if (props.busy) return;
  if (note.value.trim()) { discard.value = true; return; }
  emit("close");
}
function cancel() { if (props.busy) return; if (discard.value) discard.value = false; else close(); }
function confirm() {
  if (props.busy || !props.supported || !target.value) return;
  attempted.value = true;
  if (!note.value.trim()) { reasonInput.value?.focus(); return; }
  emit("confirm");
}
function trapTab(event) {
  const controls = [...dialog.value.querySelectorAll('button:not([disabled]), textarea:not([disabled]), select:not([disabled])')].filter(el => el.getClientRects().length);
  const first = controls[0], last = controls.at(-1);
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="expense-withdraw-dialog" aria-modal="true" :aria-label="discard ? '放弃撤回' : '撤回单据'" :aria-busy="busy"
      v-backdrop-dismiss="cancel" @cancel.prevent.stop="cancel" @keydown.esc.stop @keydown.tab="trapTab">
      <section v-if="discard" class="w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-xl" @click.stop>
        <h2 class="text-base font-bold">放弃本次撤回？</h2><p class="mt-2 text-sm text-slate-500">已填写的撤回理由尚未提交。</p>
        <footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-warning" @click="emit('close')">放弃撤回</button><button type="button" class="expense-button-primary" @click="discard = false">继续填写</button></footer>
      </section>
      <form v-else class="w-full max-w-md rounded-xl border border-slate-200 bg-white p-5 shadow-xl" @submit.prevent="confirm" @click.stop>
        <header class="flex items-center justify-between gap-3"><h2 class="text-base font-bold text-slate-900">撤回单据</h2><button type="button" class="expense-icon-button" aria-label="关闭撤回窗口" :disabled="busy" @click="close"><X class="h-4 w-4" /></button></header>
        <label v-if="targets.length > 1" class="expense-field mt-4"><span>撤回至</span><ExpenseSelect v-model="targetKey" :options="targets" option-value="key" option-label="name" aria-label="撤回至" :disabled="busy" teleport-disabled /></label>
        <p v-else-if="target" class="mt-3 text-sm text-slate-700">撤回至：{{ target.name }}</p>
        <p class="mt-2 text-xs leading-5 text-slate-500">{{ target?.type === 'start' ? '撤回后回到草稿，修改后可重新提交。' : '撤回到本人已处理的节点，该节点及后续节点重新审核。' }} 原审批记录和本次撤回理由均保留。</p>
        <label class="expense-field mt-4"><span><i>*</i> 撤回理由</span><textarea ref="reasonInput" v-model="note" rows="4" maxlength="1000" class="expense-input resize-y py-2" aria-label="撤回理由" aria-required="true" placeholder="请说明主动撤回的原因" :disabled="busy" :aria-invalid="invalid || undefined" :aria-describedby="invalid ? 'withdraw-note-error' : undefined" /></label>
        <p v-if="invalid" id="withdraw-note-error" class="mt-2 text-xs text-rose-600" role="alert">请填写撤回理由。</p>
        <p v-if="error" class="mt-2 text-xs text-rose-600" role="alert">{{ error }}</p>
        <p v-if="!supported" class="mt-2 text-xs text-amber-700" role="status">撤回功能预览中，配套后端发布后可使用。</p>
        <footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" :disabled="busy" @click="close">取消</button><button type="submit" class="expense-button-warning" :disabled="busy || !supported || !target">{{ busy ? '撤回中…' : '确认撤回' }}</button></footer>
      </form>
    </dialog>
  </Teleport>
</template>

<style scoped>
.expense-withdraw-dialog { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; border: 0; padding: 16px; background: transparent; color: var(--color-slate-900); }
.expense-withdraw-dialog[open] { display: flex; align-items: center; justify-content: center; }
.expense-withdraw-dialog::backdrop { background: rgb(15 23 42 / 35%); }
</style>
