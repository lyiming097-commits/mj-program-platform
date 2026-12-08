<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineModel, onBeforeUnmount, onMounted, shallowRef, useId, useTemplateRef, watch } from "vue";
import { MessageSquareWarning, X } from "lucide-vue-next";
import PlatformDetailDrawer from "@platform-ui/PlatformDetailDrawer.vue";

import ExpenseLineItem from "@/components/expense/ExpenseLineItem.vue";

const props = defineProps({
  readonly: { type: Boolean, default: false },
  approvalEdit: { type: Boolean, default: false },
  matterGroups: { type: Array, default: () => [] },
  allowCreateMatterGroup: Boolean,
  removable: { type: Boolean, default: true },
  approvalRemove: Boolean,
  removeDisabled: Boolean,
  busy: { type: Boolean, default: false },
  beforeClose: { type: Function, default: null },
  approvalView: Boolean,
  approvalFieldEditing: Boolean,
  approvalFileEditing: Boolean,
  invoiceTaxRules: { type: Boolean, default: false },
  index: { type: Number, required: true },
  categories: { type: Array, default: () => [] },
  company: { type: String, default: "" },
  returnReason: { type: String, default: "" },
  suspended: { type: Boolean, default: false },
  showRequiredErrors: { type: Boolean, default: false },
  projectSearchKey: { type: String, default: "" },
  applicantDepartment: { type: String, default: "" },
  departmentManager: { type: String, default: "" },
  validateReceiptUpload: { type: Function, default: null },
  showExpenseAttribution: { type: Boolean, default: true },
});

const emit = defineEmits(["edit-field", "category-change", "close", "preview", "remove", "recognize", "create-matter-group"]);
const item = defineModel({ type: Object, required: true });
const desktop = shallowRef(false);
const frame = useTemplateRef("frame");
const viewportWidth = shallowRef(1440);
const drawerWidth = shallowRef(0);
const resizing = shallowRef(false);
const closing = shallowRef(false);
const attachmentConfirmation = shallowRef(false);
const titleId = `expense-item-detail-${useId().replaceAll(":", "")}`;
// Match maijie-mall's RouteDrawer sizing and motion without importing App internals.
const MIN_WIDTH = 520;
const DEFAULT_WIDTH_RATIO = 0.86;
const MAX_WIDTH_RATIO = 0.96;
const MOTION_DURATION = 180;
const defaultWidth = computed(() => viewportWidth.value * (props.readonly || props.approvalEdit ? 0.5 : DEFAULT_WIDTH_RATIO));
const maxWidth = computed(() => Math.round(viewportWidth.value * MAX_WIDTH_RATIO));
const minWidth = computed(() => Math.min(MIN_WIDTH, props.readonly || props.approvalEdit ? defaultWidth.value : maxWidth.value));
const width = computed(() => clampWidth(drawerWidth.value || defaultWidth.value));
let desktopMedia, drawerPanel, drawerRoot, closeTimer;
let resizeTarget, resizePointer, resizeStartX, resizeStartWidth;
let previousCursor, previousSelection;
let finished = false;

function clampWidth(value) { return Math.round(Math.min(maxWidth.value, Math.max(minWidth.value, value))); }
function syncViewport() {
  viewportWidth.value = window.innerWidth;
  desktop.value = desktopMedia.matches || props.approvalEdit;
  if (!desktop.value) stopResize();
  drawerWidth.value = width.value;
}
function syncPresentation() {
  if (!drawerPanel) return;
  // The shared shell owns backdrop/focus. Only this instance gets the App's
  // resize width and leave animation; shared sources and other drawers stay intact.
  drawerPanel.style.setProperty("--expense-item-drawer-width", `${width.value}px`);
  drawerRoot.dataset.expenseItemReadonly = String(props.readonly);
  drawerRoot.dataset.expenseApprovalEdit = String(props.approvalEdit);
  drawerRoot.dataset.expenseItemClosing = String(closing.value);
  drawerRoot.dataset.expenseItemResizing = String(resizing.value);
}
function finishClose() {
  if (!closing.value || finished) return;
  finished = true;
  window.clearTimeout(closeTimer);
  emit("close");
}
function animationFinished(event) {
  if (event.target === drawerPanel && event.animationName === "expense-item-drawer-out") finishClose();
}
function requestClose() {
  if (closing.value || props.busy || props.suspended || attachmentConfirmation.value) return;
  if (props.beforeClose && props.beforeClose() === false) return;
  stopResize();
  closing.value = true;
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  closeTimer = window.setTimeout(finishClose, reduced ? 0 : MOTION_DURATION + 80);
}
function startResize(event) {
  if (event.button !== 0 || !desktop.value || closing.value) return;
  event.preventDefault();
  event.currentTarget.focus({ preventScroll: true });
  resizeTarget = event.currentTarget;
  resizePointer = event.pointerId;
  resizeStartX = event.clientX;
  resizeStartWidth = width.value;
  previousCursor = document.body.style.cursor;
  previousSelection = document.body.style.userSelect;
  resizing.value = true;
  document.body.style.cursor = "ew-resize";
  document.body.style.userSelect = "none";
  resizeTarget.setPointerCapture(resizePointer);
}
function resizeDrawer(event) {
  if (resizing.value && event.pointerId === resizePointer) drawerWidth.value = clampWidth(resizeStartWidth + resizeStartX - event.clientX);
}
function stopResize() {
  if (!resizing.value) return;
  resizing.value = false;
  const target = resizeTarget, pointer = resizePointer;
  resizeTarget = null;
  resizePointer = null;
  document.body.style.cursor = previousCursor;
  document.body.style.userSelect = previousSelection;
  if (target?.hasPointerCapture(pointer)) target.releasePointerCapture(pointer);
}
function resetWidth() { drawerWidth.value = clampWidth(defaultWidth.value); }
function resizeWithKeyboard(event) {
  if (event.key === "Escape" && resizing.value) { event.preventDefault(); event.stopPropagation(); stopResize(); return; }
  if (!["ArrowLeft", "ArrowRight", "Home", "End", "Enter"].includes(event.key)) return;
  event.preventDefault();
  if (event.key === "Home") drawerWidth.value = minWidth.value;
  else if (event.key === "End") drawerWidth.value = maxWidth.value;
  else if (event.key === "Enter") resetWidth();
  else drawerWidth.value = clampWidth(width.value + (event.key === "ArrowLeft" ? 1 : -1) * (event.shiftKey ? 96 : 32));
}
watch(frame, (element, _previous, cleanup) => {
  if (!element) return;
  drawerPanel = element.parentElement;
  drawerRoot = drawerPanel.parentElement;
  drawerPanel.addEventListener("animationend", animationFinished);
  syncPresentation();
  cleanup(() => { drawerPanel?.removeEventListener("animationend", animationFinished); drawerPanel = null; drawerRoot = null; });
}, { flush: "post" });
watch([width, closing, resizing], syncPresentation, { flush: "post" });
onMounted(() => {
  desktopMedia = window.matchMedia("(min-width: 768px)");
  syncViewport();
  desktopMedia.addEventListener("change", syncViewport);
  window.addEventListener("resize", syncViewport);
  window.addEventListener("blur", stopResize);
});
onBeforeUnmount(() => {
  stopResize();
  window.clearTimeout(closeTimer);
  desktopMedia?.removeEventListener("change", syncViewport);
  window.removeEventListener("resize", syncViewport);
  window.removeEventListener("blur", stopResize);
});
defineExpose({ requestClose });
</script>

<template>
  <PlatformDetailDrawer v-if="desktop" :open="true" :labelled-by="titleId" :suspended="suspended || attachmentConfirmation" :close-on-backdrop="!closing" :close-on-escape="!closing" @close="requestClose">
    <div ref="frame" class="expense-item-detail-frame" :inert="closing || undefined">
      <header class="expense-item-route-header">
        <div class="expense-item-route-title"><span class="expense-item-route-mark" aria-hidden="true" /><h2 :id="titleId">费用明细详情</h2></div>
        <button type="button" class="expense-item-route-close" :disabled="closing || busy" aria-label="关闭费用明细详情" @click="requestClose"><X :size="18" /></button>
      </header>
      <div class="expense-item-platform-body" :inert="busy || undefined" :aria-busy="busy || undefined">
        <slot name="notice" />
        <section v-if="returnReason" class="expense-item-return-reason" aria-label="这条费用的退回原因"><h3><MessageSquareWarning class="h-4 w-4" />审批退回原因</h3><p>{{ returnReason }}</p></section>
        <ExpenseLineItem :approval-remove="approvalRemove" :remove-disabled="removeDisabled || busy" :approval-file-editing="approvalFileEditing" :approval-field-editing="approvalFieldEditing" @edit-field="emit('edit-field', $event)" :menu-z-index="approvalEdit ? 200 : undefined" :removable="removable" :matter-groups="matterGroups" :readonly="readonly" grouped :show-required-errors="showRequiredErrors" v-model="item" :index="index" :categories="categories" :company="company" :show-expense-attribution="showExpenseAttribution" :approval-edit="approvalEdit" :approval-view="approvalView" :validate-receipt-upload="validateReceiptUpload" :project-search-key="projectSearchKey" :applicant-department="applicantDepartment" :department-manager="departmentManager" :combine-attribution="desktop" :allow-create-matter-group="allowCreateMatterGroup" @create-matter-group="emit('create-matter-group')" :preserve-initial-values="approvalEdit" :default-expense-date="!approvalEdit" :invoice-tax-rules="invoiceTaxRules" @category-change="emit('category-change', $event)" @preview="emit('preview', $event)" @remove="emit('remove')" @overlay-change="attachmentConfirmation = $event" @recognize="emit('recognize', $event)">
          <template #accounting-subject><slot name="accounting-subject" /></template>
          <template #finance-fields><slot name="finance-fields" /></template>
          <template #ownership-fields><slot name="ownership-fields" /></template>
          <template v-if="$slots['project-field']" #project-field><slot name="project-field" /></template>
        </ExpenseLineItem>
      </div>
      <slot name="footer" />
      <div class="expense-item-resize-handle" role="separator" tabindex="0" aria-label="调整费用明细抽屉宽度" aria-orientation="vertical" :aria-valuemin="minWidth" :aria-valuemax="maxWidth" :aria-valuenow="width" :aria-valuetext="`宽度 ${width} 像素`" title="左右拖动调整宽度；双击或按 Enter 恢复默认" @pointerdown="startResize" @pointermove="resizeDrawer" @pointerup="stopResize" @pointercancel="stopResize" @lostpointercapture="stopResize" @keydown="resizeWithKeyboard" @dblclick="resetWidth"><span /></div>
    </div>
  </PlatformDetailDrawer>
  <Teleport v-else to="body">
    <Transition name="expense-item-detail">
      <div class="expense-item-detail-mask" role="dialog" aria-modal="true" aria-label="费用明细详情" v-backdrop-dismiss="() => { if (!suspended) emit('close'); }">
        <aside class="expense-item-detail-drawer" @click.stop>
          <header class="expense-item-detail-header"><div><h2>费用明细</h2><p>第 {{ index + 1 }} 条 · {{ item.category || "未选择费用类型" }}</p></div><button type="button" class="expense-icon-button" aria-label="关闭费用明细详情" :disabled="suspended" @click="emit('close')"><X class="h-4 w-4" /></button></header>
          <div class="expense-item-detail-body" :inert="busy || undefined">
            <section v-if="returnReason" class="expense-item-return-reason" aria-label="这条费用的退回原因">
              <h3><MessageSquareWarning class="h-4 w-4" />审批退回原因</h3>
              <p>{{ returnReason }}</p>
            </section>
            <ExpenseLineItem :readonly="readonly" :show-required-errors="showRequiredErrors" :show-expense-attribution="showExpenseAttribution" v-model="item" :index="index" :categories="categories" :company="company" @category-change="emit('category-change', $event)" @preview="emit('preview', $event)" @remove="emit('remove')">
              <template #accounting-subject><slot name="accounting-subject" /></template>
              <template #ownership-fields><slot name="ownership-fields" /></template>
            </ExpenseLineItem>
          </div>
          <footer v-if="$slots.actions" class="expense-item-actions"><slot name="actions" /></footer>
        </aside>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.expense-item-detail-mask { position: fixed; inset: 0; z-index: 185; background: rgb(15 23 42 / 30%); backdrop-filter: blur(1px); }
.expense-item-detail-drawer { position: absolute; inset-block: 0; right: 0; display: flex; width: min(760px, 96vw); flex-direction: column; background: #f1f5f9; box-shadow: -18px 0 48px rgb(15 23 42 / 18%); }
.expense-item-detail-header { display: flex; min-height: 72px; flex-shrink: 0; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e2e8f0; padding: 16px 18px; background: #fff; }
.expense-item-detail-header h2 { margin: 0; color: #0f172a; font-size: 16px; font-weight: 700; }
.expense-item-detail-header p { margin: 4px 0 0; color: #94a3b8; font-size: 12px; }
.expense-item-detail-body { min-height: 0; flex: 1; overflow-y: auto; padding: 14px; }
.expense-item-detail-body :deep(.expense-line-item) { box-shadow: none; }
.expense-item-actions { display: flex; flex: none; flex-wrap: wrap; align-items: center; gap: 12px; border-top: 1px solid #e2e8f0; padding: 10px 16px; background: #fff; }
.expense-item-return-reason { margin-bottom: 12px; border: 1px solid #fcd34d; border-radius: 6px; padding: 12px 14px; color: #92400e; background: #fffbeb; }
.expense-item-return-reason h3 { display: flex; align-items: center; gap: 7px; font-size: 13px; font-weight: 700; }
.expense-item-return-reason p { margin-top: 7px; font-size: 13px; line-height: 1.65; white-space: pre-wrap; overflow-wrap: anywhere; }
.expense-item-detail-enter-active, .expense-item-detail-leave-active { transition: background-color 200ms ease-out, backdrop-filter 200ms ease-out; }
.expense-item-detail-enter-active .expense-item-detail-drawer, .expense-item-detail-leave-active .expense-item-detail-drawer { transition: transform 260ms cubic-bezier(0.16, 1, 0.3, 1); will-change: transform; }
.expense-item-detail-enter-from, .expense-item-detail-leave-to { background-color: rgb(15 23 42 / 0%); backdrop-filter: blur(0); }
.expense-item-detail-enter-from .expense-item-detail-drawer, .expense-item-detail-leave-to .expense-item-detail-drawer { transform: translateX(100%); }
@media (prefers-reduced-motion: reduce) { .expense-item-detail-enter-active, .expense-item-detail-leave-active, .expense-item-detail-enter-active .expense-item-detail-drawer, .expense-item-detail-leave-active .expense-item-detail-drawer { transition-duration: 1ms; } }
@media (max-width: 767px) { .expense-item-detail-drawer { width: 100%; } }
</style>

<style>
.platform-detail-drawer-root[data-expense-item-readonly="true"],
.platform-detail-drawer-root[data-expense-approval-edit="true"] { z-index: 190; }
.platform-detail-drawer-root[aria-labelledby^="expense-item-detail-"] .platform-detail-drawer-panel { width: var(--expense-item-drawer-width, 86vw); isolation: isolate; background: var(--color-slate-100); box-shadow: -18px 0 48px rgb(15 23 42 / 18%); animation-duration: 180ms; animation-timing-function: cubic-bezier(.645, .045, .355, 1); }
.platform-detail-drawer-root[aria-labelledby^="expense-item-detail-"] .platform-detail-drawer-backdrop { background: rgb(15 23 42 / 30%); animation: expense-item-backdrop-in 180ms ease-out both; }
.platform-detail-drawer-root[aria-labelledby^="expense-item-detail-"][data-expense-item-closing="true"] .platform-detail-drawer-panel { animation: expense-item-drawer-out 180ms cubic-bezier(.645, .045, .355, 1) both; }
.platform-detail-drawer-root[aria-labelledby^="expense-item-detail-"][data-expense-item-closing="true"] .platform-detail-drawer-backdrop { animation: expense-item-backdrop-out 180ms ease-out both; }
.expense-item-detail-frame { display: flex; min-height: 0; height: 100%; flex-direction: column; }
.expense-item-route-header { position: relative; z-index: 2; display: flex; min-height: 54px; flex-shrink: 0; align-items: center; justify-content: space-between; gap: 16px; border-bottom: 1px solid var(--color-slate-200); padding: 10px 14px; background: #fff; }
.expense-item-route-title { display: flex; min-width: 0; align-items: center; gap: 10px; color: var(--color-slate-900); }
.expense-item-route-title h2 { overflow: hidden; font-size: 15px; font-weight: 750; text-overflow: ellipsis; white-space: nowrap; }
.expense-item-route-mark { width: 4px; height: 18px; flex-shrink: 0; border-radius: 999px; background: var(--color-blue-600); }
.expense-item-route-close { display: inline-flex; width: 34px; height: 34px; flex-shrink: 0; align-items: center; justify-content: center; border: 1px solid var(--color-slate-200); border-radius: 8px; background: #fff; color: var(--color-slate-500); cursor: pointer; transition: border-color 180ms ease, background 180ms ease, color 180ms ease, transform 180ms ease; }
.expense-item-route-close:hover { border-color: var(--color-slate-300); background: var(--color-slate-50); color: var(--color-slate-900); }
.expense-item-route-close:active { transform: translateY(1px); }
.expense-item-route-close:focus-visible { outline: 2px solid var(--color-blue-300); outline-offset: 2px; }
.expense-item-platform-body { min-height: 0; flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 12px 16px 18px; background: var(--color-slate-100); container-type: inline-size; }
.expense-item-platform-body .expense-line-item > .grid { grid-template-columns: minmax(0, 1fr); }
.expense-item-platform-body .expense-line-item > .grid > .expense-field { grid-column: auto; }
.expense-item-platform-body .expense-line-item > .grid > .expense-field[class*="col-span"] { grid-column: 1 / -1; }
.expense-item-resize-handle { position: absolute; inset-block: 0; left: -5px; z-index: 4; width: 10px; cursor: ew-resize; touch-action: none; outline: none; }
.expense-item-resize-handle span { position: absolute; inset-block: 0; left: 4px; width: 4px; background: rgb(37 99 235 / 12%); transition: background 140ms; }
.expense-item-resize-handle:hover span, .expense-item-resize-handle:focus-visible span, [data-expense-item-resizing="true"] .expense-item-resize-handle span { background: var(--color-blue-600); }
.expense-item-resize-handle:focus-visible { outline: 2px solid var(--color-blue-500); outline-offset: -3px; }
@container (min-width: 540px) { .expense-item-platform-body .expense-line-item > .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@container (min-width: 940px) { .expense-item-platform-body .expense-line-item > .grid { grid-template-columns: repeat(3, minmax(0, 1fr)); } }
@keyframes expense-item-drawer-out { from { transform: translateX(0); } to { transform: translateX(100%); } }
@keyframes expense-item-backdrop-in { from { opacity: 0; } }
@keyframes expense-item-backdrop-out { to { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .platform-detail-drawer-root[aria-labelledby^="expense-item-detail-"] .platform-detail-drawer-panel { animation-duration: 1ms; } }
</style>
