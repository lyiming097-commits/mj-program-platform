<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from "vue";
import { LoaderCircle, Send, X } from "@lucide/vue";
import { richTextToPlainText } from "@platform-ui";

import { ACTION_META, normalizeEmployee } from "@/lib/reward";
import RewardEmployeePicker from "@/components/reward/RewardEmployeePicker.vue";
import RichTextEditor from "@/components/reward/RichTextEditor.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  action: { type: Object, default: null },
  application: { type: Object, default: null },
  employees: { type: Array, default: () => [] },
  orgRevision: { type: String, default: "" },
  busy: { type: Boolean, default: false },
  error: { type: String, default: "" },
});
const emit = defineEmits(["cancel", "submit"]);

const dialogRef = ref(null);
const form = reactive({ employeeUserId: "", contentHtml: "" });
const localError = ref("");
let previousFocus = null;

const actionKey = computed(() => props.action?.action || "");
const meta = computed(() => ACTION_META[actionKey.value] || { title: "流程操作", submitLabel: "提交", fieldLabel: "处理说明" });
const normalizedEmployees = computed(() => props.employees.map(normalizeEmployee).filter((row) => row.userId));
const needsEmployee = computed(() => Boolean(meta.value.employeeField));
const displayedError = computed(() => localError.value || props.error);
const contextText = computed(() => {
  const actingFor = props.action?.actingFor;
  const prefix = actingFor
    ? `${props.action?.approvalTaskId ? "审批任务" : "代办角色"}：${actingFor.name} · `
    : "";
  return `${prefix}审批第 ${props.application?.approvalRound || 1} 轮 · 材料第 ${props.application?.materialVersion || 1} 版`;
});

function reset() {
  form.employeeUserId = "";
  form.contentHtml = "";
  localError.value = "";
}

function submit() {
  localError.value = "";
  if (needsEmployee.value && !form.employeeUserId) localError.value = `请选择${meta.value.employeeLabel}`;
  else if (meta.value.requiresContent && !richTextToPlainText(form.contentHtml)) localError.value = `请填写${meta.value.fieldLabel}`;
  if (localError.value) return;
  const payload = {
    action: actionKey.value,
    approvalTaskId: props.action?.approvalTaskId,
    expectedWorkflowState: props.application?.workflowState,
    expectedUpdatedAt: props.application?.updatedAt,
    orgRevision: needsEmployee.value ? props.orgRevision : undefined,
    contentHtml: form.contentHtml,
  };
  if (needsEmployee.value) payload[meta.value.employeeField] = form.employeeUserId;
  emit("submit", payload);
}

function focusableElements() {
  return [...(dialogRef.value?.querySelectorAll('button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [contenteditable="true"], [tabindex]:not([tabindex="-1"])') || [])]
    .filter((element) => element.getClientRects().length > 0);
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!props.busy) emit("cancel");
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable.at(-1);
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

watch(() => props.open, async (open) => {
  if (open) {
    previousFocus = document.activeElement;
    reset();
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    dialogRef.value?.querySelector("input, [contenteditable=true], button")?.focus?.();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    await nextTick();
    previousFocus?.isConnected && previousFocus.focus?.();
    previousFocus = null;
  }
});

onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[300] flex items-center justify-center bg-slate-950/40 p-4" v-backdrop-dismiss="($event) => { !busy && emit('cancel') }">
      <section ref="dialogRef" class="flex max-h-[calc(100dvh-2rem)] w-full max-w-[620px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="reward-action-title" :aria-describedby="displayedError ? 'reward-action-error' : undefined" :aria-busy="busy">
        <header class="flex items-center justify-between gap-4 border-b border-slate-200 px-5 py-4">
          <div class="min-w-0">
            <h2 id="reward-action-title" class="text-base font-bold text-slate-900">{{ meta.title }}</h2>
            <p class="mt-1 truncate text-xs text-slate-500" :title="contextText">{{ contextText }}</p>
          </div>
          <button type="button" class="icon-button" aria-label="关闭流程操作" title="关闭" :disabled="busy" @click="emit('cancel')"><X class="h-5 w-5" /></button>
        </header>
        <form class="min-h-0 overflow-y-auto px-5 py-5" @submit.prevent="submit">
          <div class="space-y-5">
            <div v-if="needsEmployee" class="field">
              <label for="reward-action-employee">{{ meta.employeeLabel }} <span class="text-red-500">*</span></label>
              <RewardEmployeePicker input-id="reward-action-employee" v-model="form.employeeUserId" :employees="normalizedEmployees" :label="meta.employeeLabel" :placeholder="`请选择${meta.employeeLabel}`" :disabled="busy" />
            </div>
            <div>
              <label class="mb-2 block text-sm font-semibold text-slate-800" for="reward-action-content">{{ meta.fieldLabel || "处理说明" }} <span v-if="meta.requiresContent" class="text-red-500">*</span><span v-else class="ml-1 text-xs font-normal text-slate-400">可选</span></label>
              <RichTextEditor v-model="form.contentHtml" editor-id="reward-action-content" :aria-label="meta.fieldLabel || '处理说明'" :disabled="busy" :invalid="Boolean(displayedError)" placeholder="请输入内容，可粘贴图片" />
            </div>
            <p v-if="displayedError" id="reward-action-error" class="error-banner" role="alert">{{ displayedError }}</p>
          </div>
          <footer class="mt-6 flex justify-center gap-2 border-t border-slate-100 pt-4">
            <button type="submit" :class="meta.destructive ? 'danger-text-button' : 'primary-button'" :data-ai-action="`reward.workflow.${actionKey}`" :disabled="busy" :aria-busy="busy"><LoaderCircle v-if="busy" class="h-4 w-4 animate-spin" /><Send v-else class="h-4 w-4" />{{ busy ? "正在提交..." : meta.submitLabel }}</button>
            <button type="button" class="secondary-button" :disabled="busy" @click="emit('cancel')">取消</button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>
