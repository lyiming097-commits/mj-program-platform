<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId } from "vue";
import { CircleHelp, X } from "@lucide/vue";
import { formatCurrency } from "@/utils/formatters";
import { invoiceTaxExplanation } from "@/utils/invoiceTaxExplanation";

const props = defineProps({ item: { type: Object, required: true }, index: { type: Number, required: true } });
const id = useId();
const trigger = ref(null), panel = ref(null), open = ref(false);
const explanation = computed(() => invoiceTaxExplanation(props.item));
const displayAmount = value => value === null || value === undefined || value === "" ? "未填写" : formatCurrency(value);
const metrics = { edge: 12, gap: 6 };
function position() {
  if (!open.value || !trigger.value || !panel.value?.matches(":popover-open")) return;
  const anchor = trigger.value.getBoundingClientRect();
  const viewport = trigger.value.closest(".expense-detail-table-viewport, .expense-invoice-scroll")?.getBoundingClientRect();
  if (viewport && (anchor.right < viewport.left || anchor.left > viewport.right || anchor.bottom < viewport.top || anchor.top > viewport.bottom)) {
    panel.value.hidePopover(); return;
  }
  const { edge, gap } = metrics, width = panel.value.offsetWidth, height = panel.value.offsetHeight;
  const below = anchor.bottom + gap;
  const top = below + height <= window.innerHeight - edge ? below : anchor.top - gap - height;
  panel.value.style.left = `${Math.max(edge, Math.min(anchor.right - width, window.innerWidth - width - edge))}px`;
  panel.value.style.top = `${Math.max(edge, Math.min(top, window.innerHeight - height - edge))}px`;
}
function cleanup() {
  window.removeEventListener("scroll", position, true);
  window.removeEventListener("resize", position);
}
async function beforeToggle(event) {
  open.value = event.newState === "open";
  cleanup();
  if (open.value) {
    window.addEventListener("scroll", position, true);
    window.addEventListener("resize", position);
    await nextTick(); position();
  }
}
function close() { panel.value?.hidePopover(); trigger.value?.focus({ preventScroll: true }); }
function focusOut(event) {
  if (open.value && event.relatedTarget && !panel.value?.contains(event.relatedTarget) && event.relatedTarget !== trigger.value) panel.value.hidePopover();
}
onBeforeUnmount(cleanup);
</script>

<template>
  <span class="inline-flex shrink-0" @pointerdown.stop @click.stop @keydown.stop>
    <button ref="trigger" type="button" class="tax-help-trigger inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600 focus-visible:outline-2 focus-visible:outline-blue-600"
      :popovertarget="id" :aria-controls="id" :aria-expanded="open" aria-haspopup="dialog" :aria-label="`查看第${index + 1}条费用的税额计算`" title="查看税额计算">
      <CircleHelp class="h-4 w-4" aria-hidden="true" />
    </button>
    <!-- Native popover supplies click/ESC dismissal and focus return without an extra modal backdrop. -->
    <section :id="id" ref="panel" popover="auto" class="tax-help-panel fixed m-0 whitespace-normal rounded-lg border border-slate-200 bg-white p-4 text-left text-xs leading-relaxed text-slate-600 shadow-lg"
      role="dialog" :aria-labelledby="`${id}-title`" @beforetoggle="beforeToggle" @toggle="position" @focusout="focusOut">
      <header class="mb-3 flex items-center justify-between gap-3">
        <h4 :id="`${id}-title`" class="font-semibold text-slate-900">税额计算</h4>
        <button type="button" autofocus class="inline-flex h-7 w-7 items-center justify-center rounded-md hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-blue-600" aria-label="关闭税额计算" @click="close"><X class="h-4 w-4" aria-hidden="true" /></button>
      </header>
      <p class="mb-2">{{ item.invoiceType || '票种待补充' }}</p>
      <dl class="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 tabular-nums">
        <dt>发票金额</dt><dd class="text-right text-slate-900">{{ displayAmount(item.invoiceAmount) }}</dd>
        <dt>发票税额</dt><dd class="text-right text-slate-900">{{ displayAmount(item.taxAmount) }}</dd>
        <dt>可抵扣税额</dt><dd class="text-right font-semibold text-slate-900">{{ displayAmount(item.deductibleTax) }}</dd>
      </dl>
      <div class="mt-3 border-t border-slate-200 pt-3">
        <p>{{ explanation.source }}</p>
        <template v-if="explanation.formula">
          <p class="mt-2 font-medium text-slate-900">{{ explanation.formula }}</p>
          <p v-if="explanation.calculation" class="mt-1 tabular-nums text-blue-700">{{ explanation.calculation }}</p>
        </template>
        <p v-if="explanation.note" class="mt-2">{{ explanation.note }}</p>
        <p v-if="item.deductionReason" class="mt-2">抵扣说明：{{ item.deductionReason }}</p>
      </div>
    </section>
  </span>
</template>

<style scoped>
.tax-help-panel { width: 336px; max-width: calc(100vw - 24px); max-height: calc(100vh - 24px); overflow-y: auto; overflow-wrap: anywhere; }
</style>
