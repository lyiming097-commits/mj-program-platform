<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { LoaderCircle, Send, ShieldCheck, X } from "@lucide/vue";
import { PlatformRichTextEditor } from "@platform-ui";
import ExampleDateField from "@/components/examples/ExampleDateField.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import TaskProcessLayout from "./TaskProcessLayout.vue";
import { taskCompletionDelayDays, taskWorkflowTodayDateOnly } from "@/taskWorkflow";
import { taskDeadlineBadge } from "@/taskDeadlineBadge";
import { useTaskProcessAnchor } from "@/useTaskProcessAnchor";

const props = defineProps({
  open: { type: Boolean, default: false },
  task: { type: Object, default: null },
  administratorAction: Boolean,
  title: { type: String, default: "处理任务" },
  fieldLabel: { type: String, default: "处理说明" },
  submitLabel: { type: String, default: "提交" },
  showCancel: { type: Boolean, default: true },
  submitChoices: { type: Array, default: () => [] },
  tone: { type: String, default: "primary" },
  modelValue: { type: String, default: "" },
  requiresCompletionDate: { type: Boolean, default: false },
  acceptanceOnly: { type: Boolean, default: false },
  expectedCompletionDate: { type: String, default: "" },
  minimumCompletionDate: { type: String, default: "" },
  completionDateError: { type: String, default: "" },
  requiredCompletionDate: { type: String, default: "" },
  dateIntroduction: { type: String, default: "请确认预计完成日期，接收不会改变开始日期" },
  lateDateHint: { type: String, default: "接收任务的同时提交延期申请，等待发起人审批。" },
  contentRequired: { type: Boolean, default: false },
  showToolbar: { type: Boolean, default: false },
  submitDisabled: { type: Boolean, default: false },
  canReview: { type: Boolean, default: false },
  dirty: { type: Boolean, default: false },
  preserveDraft: Boolean,
  busy: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  error: { type: String, default: "" },
  returnFocus: { type: [Object, Function], default: null },
  anchor: { type: Object, default: null },
});

const emit = defineEmits(["cancel", "submit", "review", "update:modelValue", "update:expectedCompletionDate"]);

const dialogRef = ref(null);
const editorRef = ref(null);
const discardOpen = ref(false);
const submittingChoice = ref("");
const { placement, reveal } = useTaskProcessAnchor(() => props.open, () => props.anchor, dialogRef,
  () => requestClose(null, { outside: true }));
const summaryFallback = computed(() => placement.value?.side === "summary");
const instanceId = useId().replace(/:/g, "");
const titleId = `task-process-action-${instanceId}-title`;
const descriptionId = `task-process-action-${instanceId}-description`;
const taskContextId = `task-process-action-${instanceId}-task`;
const errorId = `task-process-action-${instanceId}-error`;
const editorId = `task-process-action-${instanceId}-editor`;
const dateId = `task-process-action-${instanceId}-completion-date`;
const dateErrorId = `${dateId}-error`;
let triggerElement = null;
let afterDiscard = null;
let restoreFocusTimer = null;
let dateRefreshTimer = null;
const today = ref(taskWorkflowTodayDateOnly());

const content = computed({
  get: () => props.modelValue,
  set: (value) => emit("update:modelValue", value),
});
const delayDays = computed(() => taskCompletionDelayDays(props.expectedCompletionDate, props.requiredCompletionDate));
const acceptanceExtension = computed(() => props.acceptanceOnly && delayDays.value > 0);
const showOpinion = computed(() => !props.acceptanceOnly || acceptanceExtension.value);
const hasChoices = computed(() => props.submitChoices.length > 0);
const compactOpinion = computed(() => showOpinion.value && Boolean(props.anchor || hasChoices.value));
const editorLabel = computed(() => props.acceptanceOnly ? "延期申请" : props.fieldLabel);
const editorRequired = computed(() => props.acceptanceOnly ? acceptanceExtension.value : props.contentRequired);
const actionSubmitLabel = computed(() => props.acceptanceOnly
  ? acceptanceExtension.value ? "接收并提交延期申请" : "接收"
  : props.submitLabel);
const actionSubmitTone = computed(() => props.acceptanceOnly
  ? acceptanceExtension.value ? "warning" : "primary"
  : props.tone === "danger" ? "danger" : "primary");
const requiredDateBadge = computed(() => taskDeadlineBadge(props.requiredCompletionDate, "processing", today.value));
const expectedDateBadge = computed(() => {
  const badge = taskDeadlineBadge(props.expectedCompletionDate, "processing", today.value);
  return badge ? { ...badge, description: badge.description.replace("要求完成日期", "预计完成日期") } : null;
});
const description = computed(() => !props.acceptanceOnly && props.requiresCompletionDate ? props.dateIntroduction : "");
const describedBy = computed(() => [props.anchor && props.task && !summaryFallback.value ? taskContextId : "",
  description.value ? descriptionId : "", props.error ? errorId : ""].filter(Boolean).join(" ") || undefined);

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

function requestClose(resume, { outside = false } = {}) {
  if (props.busy || props.suspended || discardOpen.value) return false;
  if (props.dirty && !props.preserveDraft) {
    reveal();
    afterDiscard = typeof resume === "function" ? resume : null;
    discardOpen.value = true;
    return false;
  }
  if (outside || typeof resume === "function") triggerElement = null;
  emit("cancel");
  return true;
}

function cancelDiscard() {
  afterDiscard = null;
  discardOpen.value = false;
}

function confirmDiscard() {
  const resume = afterDiscard;
  cancelDiscard();
  if (resume) triggerElement = null;
  emit("cancel");
  resume?.();
}

function submit(choice) {
  if (props.busy || props.suspended || props.submitDisabled || (hasChoices.value && (!choice || choice.disabled))) return;
  submittingChoice.value = choice?.action || "";
  emit("submit", choice?.action);
}

function focusableElements() {
  if (!dialogRef.value) return [];
  return [...dialogRef.value.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function restoreTriggerFocus() {
  window.clearTimeout(restoreFocusTimer);
  const requestedTarget = triggerElement;
  triggerElement = null;
  restoreFocusTimer = window.setTimeout(() => {
    restoreFocusTimer = null;
    const target = typeof requestedTarget === "function" ? requestedTarget() : requestedTarget;
    if (target?.isConnected && !target.disabled && target.getClientRects?.().length) target.focus?.({ preventScroll: true });
  }, 0);
}

function handleKeydown(event) {
  if (!props.open || !dialogRef.value || props.suspended || discardOpen.value) return;
  if (event.isComposing || event.keyCode === 229) return;
  const eventTarget = typeof Element !== "undefined" && event.target instanceof Element
    ? event.target
    : null;
  const nestedDialog = eventTarget?.closest?.('[role="dialog"][aria-modal="true"]');
  if (nestedDialog && nestedDialog !== dialogRef.value) return;

  if (event.key === "Escape") {
    // Nested employee/date pickers own Escape until their menu is closed.
    if (dialogRef.value.querySelector('[aria-expanded="true"]')) return;
    // The editor's link popover handles Escape at its own element. Do not
    // intercept it here in the window capture phase and discard the draft.
    if (eventTarget?.closest(".platform-rich-editor-link-popover")) return;
    event.preventDefault();
    event.stopPropagation();
    requestClose();
    return;
  }
  if (event.key !== "Tab" || props.anchor) return;
  if (!dialogRef.value.contains(eventTarget) && !dialogRef.value.contains(document.activeElement)) return;
  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    dialogRef.value.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable.at(-1);
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !dialogRef.value.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !dialogRef.value.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

watch(acceptanceExtension, async (visible, wasVisible) => {
  if (visible || !wasVisible || !props.open) return;
  const focusedEditor = editorRef.value?.$el?.contains(document.activeElement);
  if (!focusedEditor) return;
  await nextTick();
  if (!props.open || props.suspended || discardOpen.value || dialogRef.value?.contains(document.activeElement)) return;
  const dateInput = document.getElementById(dateId);
  (dateInput && !dateInput.disabled ? dateInput : dialogRef.value)?.focus?.({ preventScroll: true });
});

watch(() => props.open, async (open, wasOpen) => {
  if (open && !wasOpen) {
    window.clearTimeout(restoreFocusTimer);
    restoreFocusTimer = null;
    triggerElement = props.returnFocus || document.activeElement;
    today.value = taskWorkflowTodayDateOnly();
    dateRefreshTimer = window.setInterval(() => { today.value = taskWorkflowTodayDateOnly(); }, 60_000);
    window.addEventListener("keydown", handleKeydown, true);
    await nextTick();
    if (props.anchor) await nextTick();
    if (!props.open) return;
    if (props.requiresCompletionDate) document.getElementById(dateId)?.focus?.();
    else editorRef.value?.focus?.();
  } else if (!open && wasOpen) {
    window.clearInterval(dateRefreshTimer);
    dateRefreshTimer = null;
    cancelDiscard();
    submittingChoice.value = "";
    window.removeEventListener("keydown", handleKeydown, true);
    restoreTriggerFocus();
  }
}, { immediate: true });

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
  window.clearTimeout(restoreFocusTimer);
  window.clearInterval(dateRefreshTimer);
});

defineExpose({
  requestClose,
  focus: () => editorRef.value?.focus?.(),
  focusCompletionDate: () => document.getElementById(dateId)?.focus?.(),
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="task-process-dialog-backdrop"
      :class="{ 'is-anchored': anchor }"
      data-task-process-action-dialog
      v-backdrop-dismiss="requestClose"
    >
      <section
        ref="dialogRef"
        class="task-process-dialog"
        :class="{ 'is-acceptance': acceptanceOnly, 'has-task': task, 'task-process-anchored': anchor, 'has-reply-choices': hasChoices }"
        :style="placement?.style"
        :data-task-process-side="placement?.side"
        role="dialog"
        :aria-modal="anchor ? undefined : 'true'"
        :aria-labelledby="titleId"
        :aria-describedby="describedBy"
        :aria-busy="busy ? 'true' : undefined"
        :inert="suspended || undefined"
        tabindex="-1"
        @click.stop
      >
        <h2 v-if="compactOpinion" :id="titleId" class="sr-only">{{ title }}</h2>
        <p v-if="anchor && task && !summaryFallback" :id="taskContextId" class="sr-only">{{ task.content || task.title }}</p>
        <header v-if="!compactOpinion" class="task-process-dialog-header" :inert="discardOpen || undefined">
          <div>
            <h2 :id="titleId">{{ title }}</h2>
            <p v-if="description" :id="descriptionId">{{ description }}</p>
          </div>
          <button type="button" class="task-process-dialog-close" aria-label="关闭处理窗口" title="关闭" :disabled="busy || suspended" @click="requestClose">
            <X :size="17" aria-hidden="true" />
          </button>
        </header>

        <form class="task-process-dialog-form" :inert="discardOpen || undefined" novalidate @submit.prevent="submit()">
          <div class="task-process-dialog-body">
            <TaskProcessLayout :task="!anchor || summaryFallback ? task : null" :stacked="summaryFallback">
            <slot name="before-content" />
            <p v-if="compactOpinion && description" :id="descriptionId" class="task-process-date-hint">{{ description }}</p>
            <div v-if="requiresCompletionDate" class="task-process-completion-date" :class="{ 'is-acceptance': acceptanceOnly }">
              <template v-if="acceptanceOnly">
                <dl class="task-process-required-date task-process-acceptance-date-row">
                  <dt>要求完成日期</dt>
                  <dd class="task-process-acceptance-date-value">{{ requiredCompletionDate || "未设置" }}</dd>
                  <dd class="task-process-acceptance-countdown">
                    <span v-if="requiredDateBadge" class="mind-node-deadline-badge" :class="`is-${requiredDateBadge.tone}`"
                      :title="requiredDateBadge.description" :aria-label="requiredDateBadge.description">{{ requiredDateBadge.label }}</span>
                  </dd>
                </dl>
                <div class="task-process-acceptance-date-row">
                  <div><label :for="dateId">预计完成日期</label><span class="task-process-required" aria-hidden="true">*</span></div>
                  <ExampleDateField
                    :id="dateId"
                    class="task-process-acceptance-date-input"
                    name="taskAcceptanceCompletionDate"
                    type="date"
                    :model-value="expectedCompletionDate"
                    :min="minimumCompletionDate"
                    required
                    :disabled="busy || suspended"
                    :invalid="Boolean(completionDateError)"
                    :aria-describedby="completionDateError ? dateErrorId : ''"
                    data-ai-field="task.acceptance.expected-completion-date"
                    @update:model-value="emit('update:expectedCompletionDate', $event)"
                  />
                  <span class="task-process-acceptance-countdown">
                    <span v-if="expectedDateBadge" class="mind-node-deadline-badge" :class="`is-${expectedDateBadge.tone}`"
                      :title="expectedDateBadge.description" :aria-label="expectedDateBadge.description">{{ expectedDateBadge.label }}</span>
                    <span v-if="acceptanceExtension" class="mind-node-deadline-badge task-process-extension-badge"
                      :title="`比要求完成日期延后 ${delayDays} 天`" :aria-label="`延期 ${delayDays} 天`">延{{ delayDays }}</span>
                  </span>
                </div>
              </template>
              <template v-else>
                <dl class="task-process-required-date"><dt>要求完成日期</dt><dd>{{ requiredCompletionDate || "未设置" }}</dd></dl>
                <div class="task-process-content-label"><label :for="dateId">预计完成日期</label><span class="task-process-required" aria-hidden="true">*</span></div>
                <ExampleDateField
                  :id="dateId"
                  name="taskAcceptanceCompletionDate"
                  type="date"
                  :model-value="expectedCompletionDate"
                  :min="minimumCompletionDate"
                  required
                  :disabled="busy || suspended"
                  :invalid="Boolean(completionDateError)"
                  :aria-describedby="completionDateError ? dateErrorId : descriptionId"
                  data-ai-field="task.acceptance.expected-completion-date"
                  @update:model-value="emit('update:expectedCompletionDate', $event)"
                />
              </template>
              <p v-if="completionDateError" :id="dateErrorId" class="task-process-dialog-error" role="alert">{{ completionDateError }}</p>
              <p v-if="delayDays > 0 && !acceptanceOnly" class="task-process-date-hint is-delayed" role="status">比要求完成日期晚 {{ delayDays }} 天。{{ lateDateHint }}</p>
            </div>
            <template v-if="showOpinion">
              <div class="task-process-opinion-heading" :class="{ 'has-close': compactOpinion, 'is-acceptance-extension': acceptanceExtension }">
                <label :for="editorId" class="task-process-content-label">{{ editorLabel }}<span v-if="editorRequired" class="task-process-required" aria-hidden="true">*</span></label>
                <button v-if="compactOpinion" type="button" class="task-process-dialog-close" aria-label="关闭处理窗口" title="关闭" :disabled="busy || suspended" @click="requestClose">
                  <X :size="17" aria-hidden="true" />
                </button>
              </div>
              <PlatformRichTextEditor
                ref="editorRef"
                v-model="content"
                :editor-id="editorId"
                :show-toolbar="!compactOpinion && (showToolbar || acceptanceExtension)"
                :show-paste-button="!compactOpinion"
                :disabled="busy || suspended"
                :invalid="Boolean(error)"
                :aria-label="editorLabel"
                :required="editorRequired"
                :aria-describedby="error ? errorId : ''"
                compact
                :placeholder="`请输入${editorLabel}，可直接粘贴图片`"
                data-ai-field="task.process.content"
              />
            </template>
            <p v-if="error" :id="errorId" class="task-process-dialog-error" role="alert">{{ error }}</p>
            </TaskProcessLayout>
          </div>
          <footer class="task-process-dialog-footer">
            <button v-if="showCancel && !hasChoices && !acceptanceOnly" type="button" class="mvp-button" :disabled="busy || suspended" data-ai-action="task.process.cancel" @click="requestClose">取消</button>
            <button v-if="canReview" type="button" class="mvp-button" :disabled="busy || suspended" data-ai-action="task.process.review" @click="emit('review')">重新核对任务</button>
            <template v-if="hasChoices">
              <button v-for="choice in submitChoices" :key="choice.action" type="button" class="mvp-button" :class="choice.tone"
                :disabled="busy || suspended || submitDisabled || choice.disabled" :data-ai-action="`task.process.${choice.action}`" @click="submit(choice)">
                <LoaderCircle v-if="busy && submittingChoice === choice.action" :size="15" class="mvp-spin" aria-hidden="true" />
                <ShieldCheck v-else-if="administratorAction" :size="15" aria-label="管理员操作" />
                {{ choice.label }}
              </button>
            </template>
            <template v-else>
              <button type="submit" class="mvp-button" :class="actionSubmitTone" :disabled="busy || suspended || submitDisabled" data-ai-action="task.process.submit">
                <LoaderCircle v-if="busy" :size="15" class="mvp-spin" aria-hidden="true" />
                <ShieldCheck v-else-if="administratorAction" :size="15" aria-label="管理员操作" />
                <Send v-else-if="!acceptanceOnly" :size="15" aria-hidden="true" />
                {{ busy ? "提交中" : actionSubmitLabel }}
              </button>
              <button v-if="showCancel && acceptanceOnly" type="button" class="mvp-button" :disabled="busy || suspended" data-ai-action="task.process.cancel" @click="requestClose">取消</button>
            </template>
          </footer>
        </form>
        <UnsavedChangesDialog
          :open="discardOpen && !suspended"
          inline
          message="处理意见尚未提交，放弃后本次填写的内容不会保留。"
          @cancel="cancelDiscard"
          @confirm="confirmDiscard"
        />
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.task-process-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 320;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgb(15 23 42 / 42%);
  padding: 20px;
}

.task-process-dialog {
  display: flex;
  width: min(540px, calc(100vw - 40px));
  max-height: calc(100dvh - 40px);
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--task-border);
  border-radius: var(--task-radius);
  background: var(--task-surface);
  box-shadow: 0 20px 48px rgb(15 23 42 / 22%);
}

.task-process-dialog-header {
  display: flex;
  flex: 0 0 auto;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid var(--task-border);
  padding: 16px 20px;
}

.task-process-dialog-header h2,
.task-process-dialog-header p {
  margin: 0;
}

.task-process-dialog-header h2 {
  color: var(--task-text);
  font-size: 16px;
  font-weight: 700;
  line-height: 24px;
}

.task-process-dialog-header p {
  margin-top: 2px;
  color: var(--task-muted);
  font-size: 12px;
  line-height: 18px;
}

.task-process-dialog-close {
  display: inline-flex;
  width: 32px;
  height: 32px;
  flex: 0 0 32px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--task-muted);
}

.task-process-dialog-close:hover:not(:disabled) {
  background: var(--task-surface-soft);
  color: var(--task-text);
}

.task-process-dialog-form {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.task-process-dialog-body {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
  padding: 18px 20px 20px;
}

.task-process-dialog-body > label,
.task-process-content-label,
.task-process-completion-date > label {
  display: block;
  margin-bottom: 8px;
  color: var(--task-body);
  font-size: 13px;
  font-weight: 650;
  line-height: 20px;
}

.task-process-completion-date { margin-bottom: 16px; }
.task-process-required-date { display: flex; justify-content: space-between; gap: 12px; margin: 0 0 14px; padding: 10px 12px; border-radius: 6px; background: var(--task-surface-soft); font-size: 13px; }
.task-process-required-date dt { color: var(--task-muted); }
.task-process-required-date dd { margin: 0; color: var(--task-text); font-variant-numeric: tabular-nums; }
.task-process-date-hint { margin: 8px 0 0; color: var(--task-muted); font-size: 12px; line-height: 18px; }
.task-process-date-hint.is-delayed { color: var(--task-warning, #b45309); }

.task-process-dialog.is-acceptance {
  width: min(540px, calc(100vw - 40px));
}

.task-process-dialog.has-task { width: min(1000px, calc(100vw - 40px)); }
.task-process-dialog:not(.task-process-anchored) { position: relative; }
.task-process-dialog-backdrop.is-anchored { display: contents; }
.task-process-dialog.task-process-anchored .task-process-dialog-header { padding-block: 10px; }
.task-process-dialog.task-process-anchored .task-process-dialog-body { padding-block: 12px 8px; }
.task-process-dialog.task-process-anchored .task-process-acceptance-date-row {
  grid-template-columns: 7em minmax(0, 1fr) 5em;
  gap: 8px;
}
.task-process-required { margin-left: 4px; color: var(--task-danger); }

.task-process-completion-date.is-acceptance {
  margin-bottom: 0;
}

.task-process-opinion-heading.has-close {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}

.task-process-opinion-heading.has-close .task-process-content-label {
  margin-bottom: 0;
}

.task-process-opinion-heading.is-acceptance-extension {
  margin-top: 16px;
  white-space: nowrap;
}

.task-process-acceptance-date-row {
  display: grid;
  grid-template-columns: 7em minmax(0, 1fr) 7em;
  align-items: center;
  gap: 12px;
  min-height: 32px;
  margin: 0;
  padding: 0;
  background: transparent;
  color: var(--task-body);
  font-size: 13px;
  line-height: 20px;
}

.task-process-acceptance-date-row + .task-process-acceptance-date-row {
  margin-top: 12px;
}

.task-process-acceptance-date-row dt,
.task-process-acceptance-date-row label {
  color: var(--task-body);
  font-weight: 400;
}

.task-process-acceptance-date-row dd {
  margin: 0;
}

.task-process-acceptance-date-value {
  padding-inline: 9px;
  font-variant-numeric: tabular-nums;
}

.task-process-acceptance-date-input {
  max-width: none;
  font-variant-numeric: tabular-nums;
}

.task-process-acceptance-date-input :deep(span) {
  color: var(--task-text);
  font-size: 13px;
  font-weight: 400;
}

.task-process-acceptance-countdown {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr);
  align-items: center;
  gap: 6px;
}

.task-process-extension-badge {
  background: var(--task-warning);
  color: #ffffff;
}

.task-process-dialog-error {
  margin: 8px 0 0;
  color: var(--task-danger);
  font-size: 12px;
  line-height: 18px;
}

.task-process-dialog-footer {
  display: flex;
  flex: 0 0 auto;
  justify-content: flex-end;
  gap: 8px;
  border-top: 1px solid var(--task-border);
  background: var(--task-surface-soft);
  padding: 12px 20px;
}

.task-process-dialog:is(.task-process-anchored, .has-reply-choices) .task-process-dialog-footer {
  justify-content: center;
  flex-wrap: wrap;
  padding-block: 6px;
}

.task-process-dialog-footer .mvp-button {
  display: inline-flex;
  height: 32px;
  min-width: 76px;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #ffffff;
  padding: 0 12px;
  color: #475569;
  font-size: 12px;
  font-weight: 650;
  line-height: 18px;
}

.task-process-dialog-footer .mvp-button:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.task-process-dialog-footer .mvp-button.primary {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
}

.task-process-dialog-footer .mvp-button.primary:hover:not(:disabled) {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #ffffff;
}

.task-process-dialog-footer .mvp-button.warning,
.task-process-dialog-footer .mvp-button.warning:hover:not(:disabled) {
  border-color: var(--task-warning);
  background: var(--task-warning);
  color: #ffffff;
}

.task-process-dialog-footer .mvp-button.warning:hover:not(:disabled) {
  filter: brightness(.92);
}

.task-process-dialog-footer .mvp-button.positive,
.task-process-dialog-footer .mvp-button.positive:hover:not(:disabled) {
  border-color: var(--task-success);
  background: var(--task-success);
  color: #fff;
}

.task-process-dialog-footer .mvp-button.positive:hover:not(:disabled) {
  filter: brightness(.92);
}

.task-process-dialog-footer .mvp-button.danger {
  border-color: #dc2626;
  background: #dc2626;
  color: #ffffff;
}

.task-process-dialog-footer .mvp-button.danger:hover:not(:disabled) {
  border-color: #b91c1c;
  background: #b91c1c;
  color: #ffffff;
}

.task-process-dialog-footer .mvp-button:disabled {
  cursor: not-allowed;
  opacity: .48;
}
</style>

<style src="./task-process-anchored.css"></style>
