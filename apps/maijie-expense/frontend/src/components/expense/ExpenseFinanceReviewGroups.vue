<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, toRef, useTemplateRef, watch } from "vue";
import { FileText, Paperclip } from "lucide-vue-next";
import ExpenseCategoryLabel from "./ExpenseCategoryLabel.vue";
import ExpenseFinanceReviewDetail from "./ExpenseFinanceReviewDetail.vue";
import ExpenseFinanceReviewFieldDrawer from "./ExpenseFinanceReviewFieldDrawer.vue";
import ExpenseFinanceReviewGroupCell from "./ExpenseFinanceReviewGroupCell.vue";
import ExpensePagination from "./ExpensePagination.vue";
import { useExpenseTableWidth } from "@/composables/useExpenseTableWidth";
import { useExpenseTableHeading } from "@/composables/useExpenseTableHeading";
import { useExpensePagination } from "@/composables/useExpensePagination";
import { useHorizontalDrag } from "@/composables/useHorizontalDrag";
import { financeReviewGroups, financeReviewColumns, financeReviewEditColumn, FINANCE_REVIEW_SUMMARY_COLUMNS } from "@/utils/financeReviewGroups";
import { expenseColumnStyle, expenseFinanceTotals } from "@/utils/expenseItemTable";
import { formatCurrency } from "@/utils/formatters";

const props = defineProps({
  nodeLabel: { type: String, default: "财务复审" },
  cashSubject: { type: String, default: "" },
  entries: { type: Array, default: () => [] }, allEntries: { type: Array, default: () => [] }, scope: [String, Number], filterKey: String,
  dateSort: String, suspended: Boolean, employees: { type: Array, default: () => [] },
  scrollBoundary: Object, canEditItemField: { type: Function, required: true },
  busy: Boolean, editable: Boolean, editDisabled: Boolean, pendingApproval: Boolean, reviewDisabled: Boolean,
  itemReview: { type: Function, required: true }, problemNote: { type: Function, required: true },
  reviewBusy: String, reviewErrors: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["detail", "edit", "review", "problem", "preview", "detail-open-change"]);
const activeKey = ref(null), itemPages = reactive({});
const activeField = ref(null);
let fieldTrigger;
const fieldEntries = computed(() => {
  const entries = props.allEntries.length ? props.allEntries : props.entries;
  return (activeField.value?.ids || []).flatMap(id => {
    const entry = entries.find(entry => String(entry.item.id) === id);
    return entry ? [entry] : [];
  });
});
const summaryDrag = useHorizontalDrag();
const summaryTable = useTemplateRef("summaryTable");
const summaryViewport = useTemplateRef("summaryViewport"), summaryHeading = useTemplateRef("summaryHeading");
useExpenseTableHeading(summaryViewport, summaryHeading, toRef(props, "scrollBoundary"), computed(() => true));
const measuredTableWidth = useExpenseTableWidth(summaryTable);
const columns = computed(() => financeReviewColumns(FINANCE_REVIEW_SUMMARY_COLUMNS, props.entries, props.cashSubject));
const layoutColumns = [...FINANCE_REVIEW_SUMMARY_COLUMNS, { key: "actions", width: 48, fixed: true }];
const summaryWidth = layoutColumns.reduce((sum, column) => sum + column.width, 0);
const groups = computed(() => financeReviewGroups(props.entries, props.employees));
const activeGroup = computed(() => groups.value.find(group => group.key === activeKey.value));
watch(() => Boolean(activeGroup.value || activeField.value), open => emit("detail-open-change", open), { immediate: true });
onBeforeUnmount(() => emit("detail-open-change", false));
const totals = computed(() => expenseFinanceTotals(props.entries.map(entry => entry.item)));
const { page, pages, rows: pageGroups, setPage } = useExpensePagination(groups, {
  resetSources: [() => props.scope, () => props.filterKey],
});
watch(() => props.scope, () => { activeKey.value = null; activeField.value = null; Object.keys(itemPages).forEach(key => delete itemPages[key]); });
watch(() => props.filterKey, () => { Object.keys(itemPages).forEach(key => delete itemPages[key]); });
function openGroup(group, event) {
  if (props.busy) return;
  event.currentTarget.focus({ preventScroll: true });
  activeKey.value = group.key;
}
function openField(group, column, event) {
  if (props.busy || props.editDisabled || (column.key === 'review' ? !props.pendingApproval : !props.editable)) return;
  if (column.key === 'accountingBearers' && !canEditBearers(group, column)) return;
  fieldTrigger = event?.currentTarget || document.activeElement;
  fieldTrigger?.focus({ preventScroll: true });
  activeField.value = { column, category: group.category, ids: group.entries.map(({ item }) => String(item.id)) };
}
function canEditBearers(group, column) {
  return props.editable && group.entries.some(({ item }) => props.canEditItemField(item, financeReviewEditColumn(item, column)));
}
function closeField() {
  if (props.busy || props.suspended) return;
  activeField.value = null;
  nextTick(() => { if (!fieldTrigger?.isConnected) summaryViewport.value?.focus({ preventScroll: true }); });
}
function reviewedCount(group) { return group.entries.filter(({ item }) => props.itemReview(item).reviewed).length; }
function problemCount(group) { return group.entries.filter(({ index }) => props.problemNote(index)).length; }
function previewGroupFiles(group, column) {
  const files = group[column.key];
  if (files.length) emit("preview", { title: `${group.category} · ${column.label}`, files, selectedFile: files[0] });
}
function scrollWithKeyboard(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}
</script>

<template>
  <div class="expense-finance-review-groups">
    <div ref="summaryViewport" class="expense-review-summary-scroll" :class="{ 'is-dragging': summaryDrag.state.dragging }" role="region" aria-label="费用类型汇总横向浏览" tabindex="0"
      @pointerdown="($event.target !== $event.currentTarget) && summaryDrag.onPointerDown($event)" @pointermove="summaryDrag.onPointerMove" @pointerup="summaryDrag.onPointerUp" @pointercancel="summaryDrag.onPointerUp"
      @click.capture="summaryDrag.onClickCapture" @keydown="scrollWithKeyboard">
      <table ref="summaryTable" class="expense-review-summary-table expense-approval-table" :style="{ minWidth: `${summaryWidth}px` }">
        <caption class="sr-only">{{ nodeLabel }}费用类型汇总</caption>
        <colgroup><col v-for="column in layoutColumns" :key="column.key" :style="expenseColumnStyle(column, layoutColumns, measuredTableWidth)" /></colgroup>
        <thead ref="summaryHeading"><tr>
          <th v-for="column in columns" :key="column.key" scope="col" :data-field="column.key" :class="{ 'text-right': column.money }" :aria-sort="column.key === 'date' ? dateSort : undefined">
            <div v-if="column.key === 'review'" class="flex flex-col items-start gap-1.5"><span>{{ column.label }}</span><slot name="review-all" /></div>
            <slot v-else name="heading" :column="column" :totals="totals">{{ column.label }}</slot>
          </th>
          <th scope="col" class="expense-detail-item-actions">详情</th>
        </tr></thead>
        <tbody v-for="group in pageGroups" :key="group.key">
          <tr :aria-label="`${group.category}汇总，${group.entries.length}笔费用`" class="expense-review-category-row" :class="{ 'has-issue': problemCount(group) }">
            <td v-for="column in columns" :key="column.key" :data-field="column.key" :class="{ 'text-right tabular-nums': column.money }">
              <div v-if="column.key === 'category'" class="expense-review-category">
                <button v-if="editable" type="button" class="expense-editable-value" :disabled="editDisabled" :aria-label="`修改${group.category}的费用类型`" aria-haspopup="dialog" @click.stop="openField(group, column, $event)"><ExpenseCategoryLabel :category="group.category" compact wrap-label /></button>
                <ExpenseCategoryLabel v-else :category="group.category" compact wrap-label />
                <div class="expense-review-category-meta"><span>{{ group.entries.length }} 笔费用</span></div>
                <small v-if="problemCount(group)" class="text-amber-700">{{ problemCount(group) }} 笔有问题</small>
              </div>
              <ExpenseFinanceReviewGroupCell v-else-if="['accountingSubject', 'remark'].includes(column.key)" :entries="group.entries" :column="column" :category="group.category" :editable="editable" :edit-disabled="editDisabled" @edit="openField(group, column, $event)" />
              <component :is="canEditBearers(group, column) ? 'button' : 'div'" v-else-if="column.key === 'accountingBearers'"
                :type="canEditBearers(group, column) ? 'button' : undefined" class="expense-review-bearers" :class="{ 'expense-editable-value': canEditBearers(group, column) }"
                :disabled="canEditBearers(group, column) ? editDisabled : undefined" :aria-label="canEditBearers(group, column) ? `修改${group.category}的费用承担人` : `${group.category}费用承担人汇总`"
                :aria-haspopup="canEditBearers(group, column) ? 'dialog' : undefined" @click.stop="openField(group, column, $event)">
                <span v-for="bearer in group.bearers" :key="bearer.key" class="expense-review-bearer">
                  <span>{{ bearer.owner }} · {{ bearer.name }}</span>
                  <span class="expense-review-bearer-amount"><template v-if="bearer.amount !== null">{{ formatCurrency(bearer.amount) }}</template><small v-if="bearer.incomplete" class="text-amber-700">{{ bearer.amount !== null ? ' + 待分配' : '待分配' }}</small></span>
                </span>
              </component>
              <component :is="pendingApproval ? 'button' : 'div'" v-else-if="column.key === 'review'" :type="pendingApproval ? 'button' : undefined" class="expense-review-progress" :class="{ 'is-complete': reviewedCount(group) === group.entries.length, 'expense-editable-value': pendingApproval }"
                :disabled="pendingApproval && reviewDisabled" :aria-haspopup="pendingApproval ? 'dialog' : undefined" :aria-label="`${group.category}已阅${reviewedCount(group)}/${group.entries.length}`" @click.stop="openField(group, column, $event)">
                <strong>{{ reviewedCount(group) === group.entries.length ? '已阅' : reviewedCount(group) ? '部分已阅' : '未阅' }}</strong>
                <span>{{ reviewedCount(group) }}/{{ group.entries.length }}</span>
              </component>
              <template v-else-if="column.key === 'date'">
                <component :is="editable ? 'button' : 'span'" :type="editable ? 'button' : undefined" :class="{ 'expense-editable-value': editable }"
                  :disabled="editable && editDisabled" :aria-label="editable ? `修改${group.category}的消费时间` : undefined" :aria-haspopup="editable ? 'dialog' : undefined" @click.stop="openField(group, column, $event)">
                  <span v-for="(part, index) in group.dateRange.label.split(' ～ ')" :key="index" class="expense-review-date-part">{{ index ? ' ～ ' : '' }}{{ part }}</span>
                </component>
                <small v-if="group.dateRange.missing && group.dateRange.missing < group.entries.length" class="block text-amber-700">{{ group.dateRange.missing }} 笔未填写</small>
              </template>
              <template v-else-if="column.money"><button v-if="editable" type="button" class="expense-editable-value" :disabled="editDisabled" :aria-label="`修改${group.category}的${column.label}`" aria-haspopup="dialog" @click.stop="openField(group, column, $event)">{{ formatCurrency(group.totals[column.key]) }}</button><template v-else>{{ formatCurrency(group.totals[column.key]) }}</template></template>
              <template v-else>
                <button v-if="group[column.key].length" type="button" class="expense-review-file-count" aria-haspopup="dialog"
                  :aria-label="`查看${group.category}的${column.label}，共${group[column.key].length}份`" @click="previewGroupFiles(group, column)">
                  <component :is="column.key === 'receipts' ? FileText : Paperclip" class="size-3.5" aria-hidden="true" />{{ group[column.key].length }} 份
                </button><span v-else class="text-slate-400">无</span>
              </template>
            </td>
            <td class="expense-detail-item-actions"><button type="button" class="expense-detail-view-button" aria-haspopup="dialog"
              :disabled="busy" :aria-label="`查看${group.category}费用详情`" @click="openGroup(group, $event)">详情</button></td>
          </tr>
        </tbody>
        <tbody v-if="!groups.length"><tr><td :colspan="layoutColumns.length" class="text-center text-slate-500" role="status">没有符合筛选条件的费用</td></tr></tbody>
      </table>
    </div>
    <ExpensePagination :page="page" :pages="pages" :total="groups.length" aria-label="费用类型分页" @change="setPage">
      <template #count>共 {{ groups.length }} 类 · {{ entries.length }} 笔费用 · 每页 20 类</template>
    </ExpensePagination>
    <ExpenseFinanceReviewDetail v-if="activeGroup" :group="activeGroup" v-model:page="itemPages[activeGroup.key]"
      :cash-subject="cashSubject"
      :employees="employees" :can-edit-item-field="canEditItemField" :suspended="suspended || Boolean(activeField)" :busy="busy" :editable="editable" :edit-disabled="editDisabled"
      :pending-approval="pendingApproval" :review-disabled="reviewDisabled" :item-review="itemReview" :problem-note="problemNote"
      :review-busy="reviewBusy" :review-errors="reviewErrors"
      @close="activeKey = null" @detail="(index, event) => emit('detail', index, event)" @edit="(item, index, column) => emit('edit', item, index, column)"
      @edit-group="(column, event) => openField(activeGroup, column, event)"
      @review="(item, reviewed) => emit('review', item, reviewed)" @problem="emit('problem', $event)" @preview="emit('preview', $event)" />
    <ExpenseFinanceReviewFieldDrawer v-if="activeField" :entries="fieldEntries" :category="activeField.category" :column="activeField.column"
      :employees="employees" :can-edit-item-field="canEditItemField"
      :suspended="suspended" :busy="busy" :editable="editable" :edit-disabled="editDisabled" :pending-approval="pendingApproval" :review-disabled="reviewDisabled"
      :item-review="itemReview" :problem-note="problemNote" :review-busy="reviewBusy" :review-errors="reviewErrors"
      @close="closeField" @edit="(item, index, column) => emit('edit', item, index, column)" @detail="(index, event) => emit('detail', index, event)"
      @review="(item, reviewed) => emit('review', item, reviewed)" @problem="emit('problem', $event)" />
  </div>
</template>

<style scoped src="./expenseApprovalTable.css"></style>
<style scoped>
.expense-review-summary-scroll { max-width: 100%; overflow: auto; }
.expense-review-summary-scroll { scrollbar-width: thin; scrollbar-color: var(--expense-scrollbar-thumb) var(--color-slate-100); }
@supports selector(::-webkit-scrollbar) {
  .expense-review-summary-scroll { scrollbar-width: auto; scrollbar-color: auto; }
  .expense-review-summary-scroll::-webkit-scrollbar { width: var(--expense-scrollbar-size); height: var(--expense-scrollbar-size); }
  .expense-review-summary-scroll::-webkit-scrollbar-track { background: var(--color-slate-100); }
  .expense-review-summary-scroll::-webkit-scrollbar-thumb { border-radius: var(--expense-scrollbar-size); background: var(--expense-scrollbar-thumb); }
}
.expense-finance-review-groups { --expense-review-cell-inline: 8px; }
.expense-review-summary-table > thead > tr > th { height: 54px; padding: 8px var(--expense-review-cell-inline); font-size: 13px; font-weight: 500; }
.expense-review-summary-table > tbody > .expense-review-category-row > td { height: 68px; padding: 12px var(--expense-review-cell-inline); border-right: 0; }
.expense-review-summary-table > tbody > .expense-review-category-row > [data-field="amount"] { color: var(--color-slate-700); }
.expense-review-summary-table > tbody > .expense-review-category-row > .expense-detail-item-actions { padding-inline: 5px; }
.expense-review-summary-table .expense-detail-view-button { white-space: nowrap; }
.expense-review-category { display: flex; flex-direction: column; align-items: flex-start; gap: 4px; }
.expense-review-date-part { display: inline-block; white-space: pre; }
.expense-review-bearers { display: flex; flex-direction: column; gap: 6px; margin: 0; padding: 0; font-size: 12px; text-align: left; }
.expense-review-bearer { display: flex; align-items: baseline; gap: 6px; }
.expense-review-bearer > :first-child { min-width: 0; overflow-wrap: anywhere; }
.expense-review-bearer-amount { flex-shrink: 0; white-space: nowrap; font-variant-numeric: tabular-nums; }
.expense-review-category-meta { display: flex; flex-wrap: wrap; gap: 4px 8px; color: var(--color-slate-500); font-size: 11px; }
.expense-review-progress { display: flex; flex-direction: column; gap: 4px; color: var(--color-slate-500); font-size: 12px; font-variant-numeric: tabular-nums; }
.expense-review-progress strong { font-weight: 500; }
.expense-review-progress.is-complete { color: var(--color-emerald-700); }
.expense-review-file-count { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; color: var(--color-blue-600); font-size: 12px; }
.expense-review-file-count:hover { text-decoration: underline; }
.expense-review-summary-table > tbody > .expense-review-category-row.has-issue { background: var(--color-amber-50); }
.is-dragging { cursor: grabbing; user-select: none; }
.expense-review-summary-scroll:focus-visible { outline: 2px solid var(--color-blue-300); outline-offset: -2px; }
.expense-review-summary-table > tbody > .expense-review-category-row:hover { background: var(--color-blue-50); }
button:disabled { opacity: .55; cursor: not-allowed; }
</style>
