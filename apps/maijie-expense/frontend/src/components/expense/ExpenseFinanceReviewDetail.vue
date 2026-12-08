<script setup>
import { computed, ref, useId, watch } from "vue";
import { Check, FileText, Maximize2, MessageSquareWarning, Paperclip, X } from "lucide-vue-next";
import PlatformDetailDrawer from "@platform-ui/PlatformDetailDrawer.vue";
import ExpenseCategoryLabel from "./ExpenseCategoryLabel.vue";
import ExpenseFinanceReviewGroupCell from "./ExpenseFinanceReviewGroupCell.vue";
import ExpenseItemFileLink from "./ExpenseItemFileLink.vue";
import ExpensePagination from "./ExpensePagination.vue";
import ExpenseReceiptComparePane from "./ExpenseReceiptComparePane.vue";
import { useHorizontalDrag } from "@/composables/useHorizontalDrag";
import { financeReviewColumns, FINANCE_REVIEW_INVOICE_COLUMNS, FINANCE_REVIEW_SUMMARY_COLUMNS } from "@/utils/financeReviewGroups";
import { approvalAmountFor } from "@/utils/expenseItemTable";
import { formatCurrency, formatDateTime } from "@/utils/formatters";

const props = defineProps({
  canEditItemField: { type: Function, required: true },
  group: { type: Object, required: true }, employees: { type: Array, default: () => [] },
  cashSubject: { type: String, default: "" },
  suspended: Boolean, busy: Boolean, editable: Boolean, editDisabled: Boolean, pendingApproval: Boolean, reviewDisabled: Boolean,
  itemReview: { type: Function, required: true }, problemNote: { type: Function, required: true },
  reviewBusy: String, reviewErrors: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["close", "detail", "edit", "edit-group", "review", "problem", "preview"]);
const page = defineModel("page", { type: Number, default: 1 });
const titleId = `expense-finance-detail-${useId().replaceAll(":", "")}`;
const pages = computed(() => Math.max(1, Math.ceil(props.group.entries.length / 20)));
watch(pages, count => { page.value = Math.min(page.value, count); }, { immediate: true });
const rows = computed(() => props.group.entries.slice((page.value - 1) * 20, page.value * 20));
const selectedId = ref("");
const fileKind = ref("receipts");
const currentEntry = computed(() => rows.value.find(entry => String(entry.item.id) === selectedId.value));
watch(rows, entries => {
  if (!entries.some(entry => String(entry.item.id) === selectedId.value)) selectedId.value = String(entries[0]?.item.id || "");
}, { immediate: true });
watch(selectedId, () => {
  const item = currentEntry.value?.item;
  fileKind.value = item?.receiptFiles?.length || !(item?.routeFiles?.length || item?.supplementFiles?.length) ? "receipts" : "attachments";
}, { flush: "sync", immediate: true });
const receipts = computed(() => currentEntry.value?.item.receiptFiles || []);
const attachments = computed(() => [...(currentEntry.value?.item.routeFiles || []), ...(currentEntry.value?.item.supplementFiles || [])]);
const files = computed(() => fileKind.value === "receipts" ? receipts.value : attachments.value);
const previewFile = ref(null);
const fileLabel = computed(() => fileKind.value === "receipts" ? "电子发票" : "附件");
const summaryColumns = computed(() => financeReviewColumns(FINANCE_REVIEW_SUMMARY_COLUMNS, props.group.entries, props.cashSubject));
const moneyColumns = computed(() => summaryColumns.value.filter(column => column.money));
const invoiceColumns = computed(() => financeReviewColumns(FINANCE_REVIEW_INVOICE_COLUMNS, props.group.entries, props.cashSubject));
const selectedFields = computed(() => financeReviewColumns([
  { key: "description", label: "费用说明" }, { key: "date", label: "消费时间" },
  { key: "matterGroup", label: "事项分组" }, { key: "accountingSubject", label: "财务核算科目" },
  { key: "accountingDepartment", label: "费用归属" }, { key: "accountingBearers", label: "费用承担人" },
  { key: "project", label: "工程项目" }, { key: "remark", label: "备注" },
], currentEntry.value ? [currentEntry.value] : [], props.cashSubject));
const invoiceDrag = useHorizontalDrag();
let pointerRow = null;
const invoiceWidth = FINANCE_REVIEW_INVOICE_COLUMNS.reduce((sum, column) => sum + column.width, 0) + 180;
function selectEntry(item) { if (!props.suspended && !props.busy) selectedId.value = String(item.id); }
function startRowPointer(event) {
  pointerRow = event.button === 0 && !event.target.closest("button, a, input, select, textarea, [role='button'], [contenteditable='true']")
    ? event.target.closest("[data-expense-id]") : null;
  if (event.target !== event.currentTarget) invoiceDrag.onPointerDown(event);
}
function finishRowPointer(event) {
  // Horizontal dragging captures the pointer, so even a plain click can target the scroll container.
  const target = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-expense-id]");
  const clicked = event.type === "pointerup" && !invoiceDrag.state.moved && pointerRow && target === pointerRow;
  invoiceDrag.onPointerUp(event);
  if (clicked) {
    const entry = rows.value.find(entry => String(entry.item.id) === pointerRow.dataset.expenseId);
    if (entry) selectEntry(entry.item);
  }
  pointerRow = null;
}
function showFiles(item, kind) { selectEntry(item); fileKind.value = kind; }
function requestClose() { if (!props.busy && !props.suspended) emit("close"); }
function preview() {
  if (files.value.length) emit("preview", { title: `${props.group.category} · ${fileLabel.value}`, files: files.value, selectedFile: previewFile.value || files.value[0] });
}
function invoiceValue(item, column) {
  if (column.key === "remark") return item.remark || "未填写";
  if (column.key !== "amount" && item.requiresInvoice === false) return "—";
  const value = column.key === "deductibleTax" ? approvalAmountFor(item, "deductibleTax") : item[column.key];
  if (value === "" || value === null || value === undefined) return "未填写";
  return column.money ? formatCurrency(value) : value;
}
function editColumn(column) { return { ...column, key: column.editKey || column.key, required: column.key === "amount" }; }
function canEdit(item, column) { return props.editable && column.editKey && props.canEditItemField(item, editColumn(column)); }
function editSelected(column) {
  if (!currentEntry.value || props.suspended || props.busy || props.editDisabled || !props.canEditItemField(currentEntry.value.item, column)) return;
  emit("edit", currentEntry.value.item, currentEntry.value.index, column);
}
function edit(item, index, column) {
  if (canEdit(item, column) && !props.editDisabled) {
    selectEntry(item);
    emit("edit", item, index, editColumn(column));
  }
}
function editSummary(key, event) {
  if (props.editable && !props.editDisabled) emit("edit-group", FINANCE_REVIEW_SUMMARY_COLUMNS.find(column => column.key === key), event);
}
function scrollWithKeyboard(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault(); event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}
</script>

<template>
  <PlatformDetailDrawer :open="true" :labelled-by="titleId" :suspended="suspended" restore-focus-prevent-scroll @close="requestClose">
    <header class="expense-finance-detail-header">
      <div><h2 :id="titleId">费用详情 · {{ group.category }}</h2><p>{{ group.entries.length }} 笔费用<span v-if="!editable"> · 只读查看</span></p></div>
      <button type="button" class="expense-icon-button" aria-label="关闭复审费用详情" :disabled="busy" @click="requestClose"><X class="size-5" /></button>
    </header>
    <div class="expense-finance-detail-body" :aria-busy="busy || undefined">
      <section class="expense-finance-detail-left" aria-label="费用信息与发票明细">
        <dl class="expense-finance-detail-summary">
          <div><dt><span class="text-rose-500" aria-hidden="true">* </span>费用类型<span class="sr-only">（必填）</span></dt><dd><button v-if="editable" type="button" class="expense-editable-value" :disabled="editDisabled" :aria-label="`修改${group.category}的费用类型`" aria-haspopup="dialog" @click="editSummary('category', $event)"><ExpenseCategoryLabel :category="group.category" wrap-label /></button><ExpenseCategoryLabel v-else :category="group.category" wrap-label /></dd></div>
          <div><dt><span class="text-rose-500" aria-hidden="true">* </span>消费时间<span class="sr-only">（必填）</span></dt><dd><button v-if="editable" type="button" class="expense-editable-value" :disabled="editDisabled" :aria-label="`修改${group.category}的消费时间`" aria-haspopup="dialog" @click="editSummary('date', $event)">{{ group.dateRange.label }}</button><template v-else>{{ group.dateRange.label }}</template><small v-if="group.dateRange.missing" class="block text-amber-700">{{ group.dateRange.missing }} 笔未填写</small></dd></div>
          <div v-for="column in moneyColumns" :key="column.key"><dt><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}合计<span v-if="column.required" class="sr-only">（必填）</span></dt><dd class="tabular-nums"><button v-if="editable" type="button" class="expense-editable-value" :disabled="editDisabled" :aria-label="`修改${group.category}的${column.label}合计`" aria-haspopup="dialog" @click="editSummary(column.key, $event)">{{ formatCurrency(group.totals[column.key]) }}</button><template v-else>{{ formatCurrency(group.totals[column.key]) }}</template></dd></div>
        </dl>
        <div class="expense-finance-invoice-heading"><h3>发票明细</h3><span>选择单据查看右侧原件</span></div>
            <div class="expense-review-invoices-scroll" :class="{ 'is-dragging': invoiceDrag.state.dragging }" role="region" :aria-label="`${group.category}发票明细横向浏览`" tabindex="0"
              @pointerdown.stop="startRowPointer" @pointermove.stop="invoiceDrag.onPointerMove" @pointerup.stop="finishRowPointer" @pointercancel.stop="finishRowPointer"
              @click.capture="invoiceDrag.onClickCapture" @keydown="scrollWithKeyboard">
              <table class="expense-review-invoices-table" :style="{ minWidth: `${invoiceWidth}px` }">
                <caption class="sr-only">{{ group.category }}发票明细</caption>
                <colgroup><col v-for="column in invoiceColumns" :key="column.key" :style="{ width: `${column.width}px` }" /><col style="width:90px" /><col style="width:90px" /></colgroup>
                <thead><tr>
                  <th v-for="column in invoiceColumns" :key="column.key" scope="col" :class="{ 'text-right': column.money }"><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.required" class="sr-only">（必填）</span></th>
                  <th scope="col">已阅</th><th scope="col">详情</th></tr></thead>
                <tbody><template v-for="{ item, index } in rows" :key="item.id"><tr :aria-label="`第${index + 1}条费用：${item.category || '未分类'}`" :data-expense-id="String(item.id)"
                  :class="{ 'expense-review-issue': problemNote(index), 'is-selected': selectedId === String(item.id) }"
                  :aria-selected="selectedId === String(item.id)" tabindex="0" @click="selectEntry(item)" @keydown.enter.self.prevent="selectEntry(item)" @keydown.space.self.prevent="selectEntry(item)">
                  <td v-for="column in invoiceColumns" :key="column.key" :class="{ 'text-right tabular-nums': column.money }">
                    <template v-if="column.key === 'sequence'">{{ index + 1 }}</template>
                    <template v-else-if="column.key === 'invoice'">
                      <strong class="block font-medium">{{ item.requiresInvoice === false ? '无需发票' : item.invoiceType || '票种待补充' }}</strong>
                      <small v-if="item.requiresInvoice !== false" class="block tabular-nums">{{ item.invoiceNo || '号码待补充' }}</small>
                      <small v-if="problemNote(index)" class="block text-amber-700">问题：{{ problemNote(index) }}</small>
                    </template>
                    <ExpenseItemFileLink v-else-if="['receipts', 'attachments'].includes(column.key)" :item="item" :index="index" :kind="column.key" @preview="showFiles(item, column.key)" />
                    <button v-else-if="canEdit(item, column)" type="button" class="expense-editable-value" :disabled="editDisabled"
                      :aria-label="`修改第${index + 1}条费用的${column.label}`" aria-haspopup="dialog" @click.stop="edit(item, index, column)">{{ invoiceValue(item, column) }}</button>
                    <template v-else>{{ invoiceValue(item, column) }}</template>
                  </td>
                  <td>
                    <button v-if="pendingApproval" type="button" class="expense-review-status" :class="{ 'is-reviewed': itemReview(item).reviewed }"
                      :aria-label="`${itemReview(item).reviewed ? '取消' : '标记'}第${index + 1}条费用已阅`" :aria-pressed="itemReview(item).reviewed"
                      :disabled="reviewDisabled || Boolean(problemNote(index))" @click="emit('review', item, !itemReview(item).reviewed)">
                      <Check v-if="itemReview(item).reviewed" class="size-3.5" aria-hidden="true" />{{ reviewBusy === String(item.id) ? '保存中…' : itemReview(item).reviewed ? '已阅' : '未阅' }}
                    </button>
                    <span v-else>{{ itemReview(item).reviewed ? '已阅' : '未阅' }}</span>
                    <small v-if="itemReview(item).reviewed" class="block text-xs text-slate-500" :title="itemReview(item).nodeName">{{ itemReview(item).reviewer }}<br />{{ formatDateTime(itemReview(item).reviewedAt) }}</small>
                    <small v-if="reviewErrors[item.id]" class="block text-xs text-rose-600" role="alert">{{ reviewErrors[item.id] }}</small>
                  </td>
                  <td><div class="flex flex-col items-start gap-2">
                    <button type="button" class="expense-review-link" :disabled="busy" :aria-label="`查看第${index + 1}条费用详情`" aria-haspopup="dialog" @click.stop="emit('detail', index, $event)">详情</button>
                    <button v-if="pendingApproval" type="button" class="inline-flex items-center gap-1 whitespace-nowrap text-xs text-amber-700"
                      :disabled="reviewDisabled" :aria-label="`${problemNote(index) ? '修改' : '标记'}第${index + 1}条费用的问题`" @click="emit('problem', index)">
                      <MessageSquareWarning class="size-3.5" aria-hidden="true" />{{ problemNote(index) ? '修改问题' : '标记问题' }}</button>
                  </div></td>
                </tr></template></tbody>
              </table>
            </div>
        <ExpensePagination :page="page" :pages="pages" :total="group.entries.length" :aria-label="`${group.category}发票明细分页`" @change="page = $event" />
        <section v-if="currentEntry" class="expense-finance-selected-info" :aria-label="`第${currentEntry.index + 1}条费用信息`">
          <h3>第 {{ currentEntry.index + 1 }} 笔费用</h3>
          <dl><div v-for="column in selectedFields" :key="column.key"><dt><span v-if="column.required" class="text-rose-500" aria-hidden="true">* </span>{{ column.label }}<span v-if="column.required" class="sr-only">（必填）</span></dt><dd><ExpenseFinanceReviewGroupCell :entries="[currentEntry]" :column="column" :employees="employees" :category="group.category"
            :editable="editable && canEditItemField(currentEntry.item, column)" :edit-disabled="editDisabled"
            :edit-label="`修改第${currentEntry.index + 1}条费用的${column.label}`" @edit="editSelected(column)" /></dd></div></dl>
        </section>
      </section>
      <section class="expense-finance-detail-right" aria-label="当前单据原件预览">
        <div class="expense-finance-preview-tabs" role="group" aria-label="选择预览内容">
          <button type="button" :aria-pressed="fileKind === 'receipts'" @click="fileKind = 'receipts'"><FileText class="size-4" />电子发票（{{ receipts.length }}）</button>
          <button type="button" :aria-pressed="fileKind === 'attachments'" @click="fileKind = 'attachments'"><Paperclip class="size-4" />附件（{{ attachments.length }}）</button>
          <button type="button" class="expense-finance-preview-expand" aria-label="打开原件大图预览" :disabled="!files.length" @click="preview"><Maximize2 class="size-4" /></button>
        </div>
        <ExpenseReceiptComparePane :key="selectedId + ':' + fileKind" class="expense-finance-original-preview" standalone
          :title="`第 ${currentEntry ? currentEntry.index + 1 : '—'} 笔 · ${fileLabel}`" :files="files"
          :empty-hint="files.length ? '可选择其他原件或其他单据查看。' : `这笔费用暂无${fileLabel}，可选择其他单据查看。`"
          @selected-file="previewFile = $event" />
      </section>
    </div>
  </PlatformDetailDrawer>
</template>

<style>
.platform-detail-drawer-root[aria-labelledby^="expense-finance-detail-"] { z-index: 185; }
.platform-detail-drawer-root[aria-labelledby^="expense-finance-detail-"] > .platform-detail-drawer-panel { width: 96vw; max-width: 96vw; background: white; }
</style>
<style scoped>
.expense-finance-detail-header { display: flex; flex: none; align-items: center; justify-content: space-between; gap: 12px; min-height: 56px; padding: 10px 16px; border-bottom: 1px solid var(--color-slate-200); background: white; }
.expense-finance-detail-header h2 { font-size: 16px; font-weight: 600; color: var(--color-slate-900); }
.expense-finance-detail-header p { margin-top: 3px; font-size: 12px; color: var(--color-slate-500); }
.expense-finance-detail-body { display: grid; flex: 1; min-height: 0; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); }
.expense-finance-detail-left { min-width: 0; min-height: 0; overflow-y: auto; background: white; }
.expense-finance-detail-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px 24px; padding: 20px 16px; }
.expense-finance-detail-summary dt, .expense-finance-selected-info dt { margin-bottom: 6px; font-size: 12px; color: var(--color-slate-500); }
.expense-finance-detail-summary dd { min-height: 32px; border-bottom: 1px dashed var(--color-slate-200); font-size: 14px; color: var(--color-slate-800); }
.expense-finance-invoice-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; border-block: 1px solid var(--color-slate-200); padding: 12px 16px; }
.expense-finance-invoice-heading h3, .expense-finance-selected-info h3 { font-size: 14px; font-weight: 600; color: var(--color-slate-800); }
.expense-finance-invoice-heading span { font-size: 12px; color: var(--color-slate-500); }
.expense-finance-selected-info { padding: 16px; }
.expense-finance-selected-info dl { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-top: 16px; }
.expense-finance-selected-info dd { font-size: 13px; color: var(--color-slate-700); overflow-wrap: anywhere; }
.expense-finance-detail-right { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-left: 8px solid var(--color-slate-200); background: var(--color-slate-100); }
.expense-finance-preview-tabs { display: flex; align-items: center; gap: 4px; padding: 8px 8px 0; }
.expense-finance-preview-tabs button { display: inline-flex; align-items: center; gap: 6px; padding: 10px 12px; border-radius: 6px 6px 0 0; font-size: 13px; color: var(--color-slate-500); }
.expense-finance-preview-tabs button[aria-pressed="true"] { color: var(--color-blue-600); background: white; font-weight: 600; }
.expense-finance-preview-tabs .expense-finance-preview-expand { margin-left: auto; }
.expense-finance-original-preview { flex: 1; border: 0; border-radius: 0; }
.expense-review-invoices-scroll { max-width: 100%; max-height: 420px; overflow: auto; background: white; }
.expense-review-invoices-scroll:focus-visible { outline: 2px solid var(--color-blue-300); outline-offset: -2px; }
.expense-review-invoices-table { width: 100%; table-layout: fixed; border-collapse: separate; border-spacing: 0; }
.expense-review-invoices-table :is(th, td) { padding: 10px 12px; border-bottom: 1px solid var(--color-slate-200); text-align: left; font-size: 13px; overflow-wrap: anywhere; }
.expense-review-invoices-table th { position: sticky; top: 0; z-index: 1; background: var(--color-slate-50); color: var(--color-slate-600); font-weight: 500; }
.expense-review-invoices-table .text-right { text-align: right; }
.expense-review-invoices-table td { vertical-align: top; }
.expense-review-invoices-table tbody tr { cursor: pointer; }
.expense-review-invoices-table tbody tr:hover { background: var(--color-slate-50); }
.expense-review-invoices-table tbody tr.expense-review-issue { background: var(--color-amber-50); }
.expense-review-invoices-table tbody tr.is-selected { background: var(--color-blue-50); box-shadow: inset 3px 0 var(--color-blue-500); }
.expense-review-invoices-table tbody tr:focus-visible { outline: 2px solid var(--color-blue-400); outline-offset: -2px; }
.expense-review-link { font-size: 12px; font-weight: 600; color: var(--color-blue-600); }
.expense-review-link:hover { text-decoration: underline; }
.expense-review-status { display: inline-flex; align-items: center; gap: 4px; border: 1px solid var(--color-slate-200); border-radius: 9999px; background: white; padding: 4px 8px; font-size: 12px; color: var(--color-slate-500); white-space: nowrap; }
.expense-review-status.is-reviewed { color: var(--color-emerald-700); border-color: var(--color-emerald-200); background: var(--color-emerald-50); }
.is-dragging { cursor: grabbing; user-select: none; }
button:disabled { opacity: .55; cursor: not-allowed; }
</style>
