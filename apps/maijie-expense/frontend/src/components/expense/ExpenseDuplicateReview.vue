<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { ChevronLeft, ChevronRight, Copy, X } from "@lucide/vue";
import ExpenseReceiptComparePane from "./ExpenseReceiptComparePane.vue";
import { duplicateReviewDifferences } from "@/utils/duplicateReview";

const props = defineProps({ records: { type: Array, required: true } });
const emit = defineEmits(["close"]);
const index = ref(0);
const record = computed(() => props.records[index.value]);
const differences = computed(() => duplicateReviewDifferences(record.value));
const dialog = ref(null);
const closeButton = ref(null);
let previousFocus;
let previousOverflow;
function keydown(event) {
  if (event.key === "Escape") {
    event.preventDefault(); event.stopImmediatePropagation(); emit("close");
  } else if (event.key === "Tab") {
    const controls = [...(dialog.value?.querySelectorAll('button:not(:disabled), a[href], [tabindex="0"]') || [])].filter(el => el.getClientRects().length);
    const first = controls[0], last = controls.at(-1);
    if (event.shiftKey && (document.activeElement === first || !dialog.value.contains(document.activeElement))) { event.preventDefault(); last?.focus(); }
    else if (!event.shiftKey && (document.activeElement === last || !dialog.value.contains(document.activeElement))) { event.preventDefault(); first?.focus(); }
  }
}
onMounted(async () => {
  previousFocus = document.activeElement;
  previousOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";
  window.addEventListener("keydown", keydown, true);
  await nextTick(); closeButton.value?.focus();
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", keydown, true);
  document.body.style.overflow = previousOverflow;
  nextTick(() => { if (previousFocus?.isConnected) previousFocus.focus?.(); });
});
</script>

<template>
  <Teleport to="body">
    <div class="duplicate-review-mask fixed inset-0 z-[220] flex items-center justify-center bg-slate-950/55 p-4" v-backdrop-dismiss="() => emit('close')">
      <section ref="dialog" class="duplicate-review-dialog flex min-h-0 w-full flex-col overflow-hidden rounded-xl bg-white shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="expense-duplicate-review-title" @click.stop>
        <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-4 py-3"><div class="flex items-center gap-3"><Copy class="h-5 w-5 text-blue-600" /><div><h2 id="expense-duplicate-review-title" class="text-base font-bold text-slate-900">重复票据对比</h2><p class="mt-0.5 text-xs text-slate-500">核对本次上传与已保留的原件</p></div></div><button ref="closeButton" type="button" class="expense-icon-button" aria-label="关闭重复票据对比" @click="emit('close')"><X class="h-4 w-4" /></button></header>
        <div class="duplicate-review-body grid min-h-0 flex-1 bg-slate-100">
          <nav class="min-h-0 overflow-y-auto border-r border-slate-200 bg-white p-2" aria-label="重复票据列表"><p class="px-2 py-2 text-xs font-semibold text-slate-500">重复票据 · {{ records.length }} 张</p><button v-for="(entry, i) in records" :key="i" type="button" class="mb-1 block w-full min-w-0 rounded-lg border p-2.5 text-left" :class="index === i ? 'border-blue-200 bg-blue-50' : 'border-transparent hover:bg-slate-50'" :aria-current="index === i ? 'true' : undefined" :aria-label="`对比第 ${i + 1} 张：${entry.incoming.name}`" @click="index = i"><strong class="block truncate text-xs font-medium text-slate-800" :title="entry.incoming.path || entry.incoming.name">{{ i + 1 }}. {{ entry.incoming.name }}</strong><span class="mt-1 block truncate text-xs text-slate-500">{{ entry.retainedFields.invoiceNo || '未识别发票号码' }}</span><small class="mt-1 block text-xs text-blue-700">{{ entry.basis === 'content' ? '内容相同' : '发票号码相同' }}</small></button></nav>
          <div v-if="record" class="flex min-h-0 min-w-0 flex-col gap-3 p-3">
            <div class="flex shrink-0 flex-wrap items-center justify-between gap-2 text-xs"><div class="min-w-0"><span class="font-semibold text-slate-800">{{ record.basis === 'content' ? '文件内容相同' : '发票号码相同' }}</span><span class="ml-2 text-slate-500">{{ record.action === 'attached' ? '原件已补入，未重复新增费用' : '已跳过，金额未重复计入' }}</span><p v-if="record.viaMergedReceipt" class="mt-1 text-slate-500">相同内容的副本已合并，右侧显示最终保留的原件。</p></div><div class="flex shrink-0 items-center gap-1"><button type="button" class="expense-icon-button" aria-label="上一张重复票据" :disabled="index === 0" @click="index--"><ChevronLeft class="h-4 w-4" /></button><span class="min-w-12 text-center tabular-nums text-slate-600" aria-live="polite">{{ index + 1 }} / {{ records.length }}</span><button type="button" class="expense-icon-button" aria-label="下一张重复票据" :disabled="index === records.length - 1" @click="index++"><ChevronRight class="h-4 w-4" /></button></div></div>
            <p v-if="differences.length" class="shrink-0 rounded bg-amber-50 px-3 py-2 text-xs text-amber-700" role="status">{{ differences.map(key => key === 'invoiceDate' ? '开票日期' : '价税合计').join('、') }}不同，已标出，请核对两份原件。</p>
            <div class="duplicate-review-panes grid min-h-0 flex-1 grid-cols-2 gap-3">
              <ExpenseReceiptComparePane :key="`incoming-${index}`" title="本次上传" :files="[record.incoming]" :fields="record.basis === 'invoice' ? record.incomingFields : null" :note="record.basis === 'content' ? '内容相同，未重复进行 OCR 识别' : ''" :status="record.action === 'attached' ? '已补入原件' : '已跳过'" :differences="differences" />
              <ExpenseReceiptComparePane :key="`retained-${index}`" title="已保留原件" :files="record.originals" :fields="record.retainedFields" :note="record.retainedLabel" status="计入报销" :differences="differences" />
            </div>
          </div>
        </div>
        <footer class="shrink-0 border-t border-slate-200 px-4 py-2 text-xs text-slate-500">核对记录仅在当前页面保留；再次上传或离开当前报销单后清除。</footer>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.duplicate-review-dialog { max-width: 1480px; height: min(92dvh, 960px); }
.duplicate-review-body { grid-template-columns: 200px minmax(0, 1fr); }
.duplicate-review-panes { grid-template-rows: auto minmax(0, 1fr); }
@media (max-width: 1100px) { .duplicate-review-body { grid-template-columns: 156px minmax(0, 1fr); } }
@media (prefers-reduced-motion: no-preference) { .duplicate-review-dialog { animation: duplicate-review-enter 180ms ease-out; } }
@keyframes duplicate-review-enter { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
</style>
