<script setup>
import { computed, useId } from "vue";
import { Check, MessageSquareWarning, X } from "lucide-vue-next";
import PlatformDetailDrawer from "@platform-ui/PlatformDetailDrawer.vue";
import ExpenseCategoryLabel from "./ExpenseCategoryLabel.vue";
import ExpensePagination from "./ExpensePagination.vue";
import { useExpensePagination } from "@/composables/useExpensePagination";
import { EXPENSE_FINANCE_COLUMNS, expenseFinanceAmountLabel, expenseFinanceTotals } from "@/utils/expenseItemTable";
import { financeReviewBearerTotals, financeReviewEditColumn } from "@/utils/financeReviewGroups";
import { formatCurrency } from "@/utils/formatters";

const props = defineProps({
  entries: { type: Array, required: true }, category: String, column: { type: Object, required: true },
  employees: { type: Array, default: () => [] }, canEditItemField: { type: Function, required: true },
  suspended: Boolean, busy: Boolean, editable: Boolean, editDisabled: Boolean, pendingApproval: Boolean, reviewDisabled: Boolean,
  itemReview: { type: Function, required: true }, problemNote: { type: Function, required: true },
  reviewBusy: String, reviewErrors: { type: Object, default: () => ({}) },
});
const emit = defineEmits(["close", "edit", "detail", "review", "problem"]);
const titleId = `expense-finance-field-${useId().replaceAll(":", "")}`;
const { page, pages, rows, setPage } = useExpensePagination(computed(() => props.entries));
const files = computed(() => ["receipts", "attachments"].includes(props.column.key));
const fields = computed(() => props.column.key === "net"
  ? EXPENSE_FINANCE_COLUMNS.filter(column => ["amount", "tax", "net"].includes(column.key)) : [props.column]);
const total = computed(() => expenseFinanceTotals(props.entries.map(({ item }) => item))[props.column.key]);
function canEdit(item, column) { return props.editable && props.canEditItemField(item, financeReviewEditColumn(item, column)); }
function value(item, column) {
  if (column.money) return expenseFinanceAmountLabel(item, column.key);
  if (column.key === "accountingBearers") return financeReviewBearerTotals([{ item }], props.employees).map(bearer =>
    `${bearer.owner} · ${bearer.name} ${bearer.amount === null ? '待分配' : formatCurrency(bearer.amount) + (bearer.incomplete ? ' + 待分配' : '')}`).join("\n");
  return item[column.key] || "未填写";
}
function edit(entry, column) {
  if (props.suspended || props.busy || props.editDisabled || !canEdit(entry.item, column)) return;
  emit("edit", entry.item, entry.index, financeReviewEditColumn(entry.item, column));
}
function fileCount(item) {
  return props.column.key === "receipts" ? (item.receiptFiles || []).length : (item.routeFiles || []).length + (item.supplementFiles || []).length;
}
function close() { if (!props.busy && !props.suspended) emit("close"); }
</script>

<template>
  <PlatformDetailDrawer :open="true" :labelled-by="titleId" :suspended="suspended" restore-focus-prevent-scroll @close="close">
    <header class="expense-finance-field-header">
      <div><h2 :id="titleId">{{ category }} · {{ column.label }}</h2><p>共 {{ entries.length }} 笔费用<span v-if="column.money"> · 合计 {{ formatCurrency(total) }}</span></p></div>
      <button type="button" class="expense-icon-button" :disabled="busy" aria-label="关闭汇总字段编辑" @click="close"><X class="size-5" /></button>
    </header>
    <div class="expense-finance-field-content" :aria-busy="busy || undefined">
      <p class="expense-finance-field-hint">{{ column.key === 'review' ? '逐笔核对已阅状态或标记问题。' : '选择需要修改的费用，逐笔保存后自动更新汇总。' }}</p>
      <p v-if="column.key === 'net'" class="expense-finance-field-hint">不含税价使用申报人填写的金额；未手动填写时按报销金额减抵扣税额计算。</p>
      <p v-if="column.key === 'accountingBearers'" class="expense-finance-field-hint">部门费用可修改部门、承担人及分配金额；项目费用通过工程项目带出已配置的承担人。</p>
      <div class="expense-finance-field-scroll" role="region" :aria-label="`${column.label}逐笔修改`" tabindex="0">
        <table class="expense-finance-field-table" :aria-label="`${category}${column.label}逐笔明细`">
          <thead><tr><th scope="col">费用明细</th><th v-for="field in fields" :key="field.key" scope="col">{{ field.label }}</th><th v-if="column.key === 'review'" scope="col">问题</th></tr></thead>
          <tbody><tr v-for="entry in rows" :key="entry.item.id" :aria-label="`第${entry.index + 1}条费用`">
            <td><strong>第 {{ entry.index + 1 }} 笔 · {{ entry.item.date || '消费时间未填写' }}</strong><p>{{ entry.item.description || entry.item.category }}</p><small v-if="column.key !== 'category'">{{ entry.item.category }} · {{ formatCurrency(entry.item.amount) }}</small></td>
            <td v-for="field in fields" :key="field.key">
              <template v-if="files"><span>{{ fileCount(entry.item) }} 份</span><button type="button" class="expense-editable-value block" :disabled="editDisabled || !editable" :aria-label="`修改第${entry.index + 1}条费用的${column.label}`" aria-haspopup="dialog" @click="emit('detail', entry.index, $event)">查看并修改</button></template>
              <template v-else-if="column.key === 'review'">
                <button v-if="pendingApproval" type="button" class="expense-editable-value" :aria-pressed="itemReview(entry.item).reviewed" :disabled="reviewDisabled || Boolean(problemNote(entry.index))"
                  :aria-label="`${itemReview(entry.item).reviewed ? '取消' : '标记'}第${entry.index + 1}条费用已阅`" @click="emit('review', entry.item, !itemReview(entry.item).reviewed)"><Check v-if="itemReview(entry.item).reviewed" class="inline size-3.5" />{{ reviewBusy === String(entry.item.id) ? '保存中…' : itemReview(entry.item).reviewed ? '已阅' : '未阅' }}</button>
                <span v-else>{{ itemReview(entry.item).reviewed ? '已阅' : '未阅' }}</span>
                <p v-if="reviewErrors[entry.item.id]" role="alert" class="text-xs text-rose-600">{{ reviewErrors[entry.item.id] }}</p>
              </template>
              <button v-else-if="canEdit(entry.item, field)" type="button" class="expense-editable-value whitespace-pre-line" :disabled="editDisabled" :aria-label="`修改第${entry.index + 1}条费用的${field.label}`" aria-haspopup="dialog" @click="edit(entry, field)"><ExpenseCategoryLabel v-if="field.key === 'category'" :category="entry.item.category" wrap-label /><template v-else>{{ value(entry.item, field) }}</template></button>
              <template v-else>{{ value(entry.item, field) }}</template>
            </td>
            <td v-if="column.key === 'review'"><button v-if="pendingApproval" type="button" class="text-xs text-amber-700" :disabled="reviewDisabled" :aria-label="`${problemNote(entry.index) ? '修改' : '标记'}第${entry.index + 1}条费用的问题`" @click="emit('problem', entry.index)"><MessageSquareWarning class="inline size-3.5" />{{ problemNote(entry.index) ? '修改问题' : '标记问题' }}</button><p v-if="problemNote(entry.index)" class="text-xs text-amber-700">{{ problemNote(entry.index) }}</p></td>
          </tr><tr v-if="!entries.length"><td :colspan="fields.length + (column.key === 'review' ? 2 : 1)" role="status">所选费用已移除，请返回汇总表选择其他费用。</td></tr></tbody>
        </table>
      </div>
      <ExpensePagination :page="page" :pages="pages" :total="entries.length" aria-label="汇总字段明细分页" @change="setPage" />
    </div>
  </PlatformDetailDrawer>
</template>

<style>
.platform-detail-drawer-root[aria-labelledby^="expense-finance-field-"] { z-index: 187; }
.platform-detail-drawer-root[aria-labelledby^="expense-finance-field-"] > .platform-detail-drawer-panel { width: min(780px, 96vw); max-width: 96vw; background: white; }
</style>
<style scoped>
.expense-finance-field-header { display: flex; flex: none; align-items: center; justify-content: space-between; gap: 12px; padding: 16px; border-bottom: 1px solid var(--color-slate-200); }
.expense-finance-field-header h2 { font-size: 16px; font-weight: 600; }
.expense-finance-field-header p, .expense-finance-field-hint { font-size: 12px; color: var(--color-slate-500); margin-top: 6px; }
.expense-finance-field-content { flex: 1; min-height: 0; overflow-y: auto; padding: 16px; }
.expense-finance-field-scroll { overflow-x: auto; margin-top: 16px; }
.expense-finance-field-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.expense-finance-field-table :is(th, td) { padding: 12px; text-align: left; border-bottom: 1px solid var(--color-slate-200); vertical-align: top; }
.expense-finance-field-table th { background: var(--color-slate-50); font-weight: 500; white-space: nowrap; }
.expense-finance-field-table td { overflow-wrap: anywhere; }
.expense-finance-field-table td strong { font-size: 12px; font-weight: 500; }
.expense-finance-field-table td p { margin-top: 4px; overflow-wrap: anywhere; }
.expense-finance-field-table td small { color: var(--color-slate-500); }
button:disabled { cursor: not-allowed; opacity: .55; }
</style>
