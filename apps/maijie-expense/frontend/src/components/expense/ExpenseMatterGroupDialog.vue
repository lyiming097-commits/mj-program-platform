<script setup>
import { nextTick, onMounted, onBeforeUnmount, ref, useTemplateRef } from "vue";
import { X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { matterGroupNameError } from "@/utils/expenseMatterGroups";

const props = defineProps({ group: { type: Object, default: null }, groups: { type: Array, required: true }, createHint: { type: String, default: "创建后，新上传或新增的费用默认归入该事项。" } });
const emit = defineEmits(["close", "confirm"]);
const dialog = useTemplateRef("dialog");
const name = ref(props.group?.name || "");
const error = ref("");
let previousFocus, previousCell, tableCreateButton;
onMounted(() => {
  previousFocus = document.activeElement;
  previousCell = previousFocus?.closest("td");
  tableCreateButton = previousFocus?.closest("table")?.querySelector('button[aria-label="筛选事项分组"]');
  dialog.value.showModal();
});
onBeforeUnmount(() => {
  dialog.value?.close();
  nextTick(() => {
    // Creating a group replaces the row's create button with its group picker.
    const target = previousFocus?.isConnected ? previousFocus
      : previousCell?.isConnected ? previousCell.querySelector('button[aria-label$="条费用的事项分组"]:not([disabled])') : tableCreateButton;
    if (target?.isConnected) target.focus({ preventScroll: true });
  });
});
function confirm() {
  error.value = matterGroupNameError(name.value, props.groups, props.group?.id);
  if (!error.value) emit("confirm", name.value.trim());
}
function trapTab(event) {
  const controls = [...dialog.value.querySelectorAll('button:not([disabled]), input:not([disabled])')];
  const first = controls[0], last = controls.at(-1);
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
}
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="expense-matter-dialog" aria-modal="true" :aria-label="group ? '重命名事项分组' : '创建事项分组'" v-backdrop-dismiss="() => emit('close')" @cancel.prevent.stop="emit('close')" @keydown.esc.stop @keydown.tab="trapTab">
      <form class="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-5 shadow-xl" @submit.prevent="confirm" @click.stop>
        <header class="flex items-center justify-between gap-3"><h2 class="text-base font-bold text-slate-900">{{ group ? '重命名事项分组' : '创建事项分组' }}</h2><button type="button" class="expense-icon-button" aria-label="关闭事项分组窗口" @click="emit('close')"><X class="h-4 w-4" /></button></header>
        <p class="mt-2 text-sm text-slate-500">{{ group ? '修改名称后，同组费用会同步更新。' : createHint }}</p>
        <label class="expense-field mt-4"><span>事项名称</span><input v-model="name" autofocus class="expense-input" maxlength="40" placeholder="填写本次出差的事项名称" :aria-invalid="Boolean(error)" :aria-describedby="error ? 'expense-matter-name-error' : undefined" @input="error = ''" /></label>
        <p v-if="error" id="expense-matter-name-error" role="alert" class="mt-2 text-xs text-rose-600">{{ error }}</p>
        <footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="emit('close')">取消</button><button type="submit" class="expense-button-primary">{{ group ? '确定' : '创建事项' }}</button></footer>
      </form>
    </dialog>
  </Teleport>
</template>

<style scoped>
.expense-matter-dialog { position: fixed; inset: 0; width: 100%; height: 100%; max-width: none; max-height: none; margin: 0; border: 0; padding: 16px; background: transparent; color: var(--color-slate-900); }
.expense-matter-dialog[open] { display: flex; align-items: center; justify-content: center; }
.expense-matter-dialog::backdrop { background: rgb(15 23 42 / 35%); }
</style>
