<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import {computed} from 'vue';
import {paymentInvoiceOptions} from '../../domain/task-flow-settlement.js';
import TaskFlowFiles from './TaskFlowFiles.vue';
const props=defineProps({form:Object,draft:Object,settings:Object});
const expenses=computed(()=>props.form.expenses.filter(row=>row.status!=='void'&&row.allocations.some(link=>link.purchaseOrderId===props.form.target.id)));
const selected=row=>props.draft.additionalExpenses.find(item=>item.id===row.id);
function toggle(row,checked){if(checked)props.draft.additionalExpenses.push({id:row.id,operationId:crypto.randomUUID(),amount:row.available,bankAccount:row.bankAccount,bankName:row.bankName,payeeName:row.payeeName,settlementText:row.settlementText||'现付',paymentMethod:row.paymentMethod||props.settings.paymentMethods[0],invoiceIds:paymentInvoiceOptions(props.form.invoices,{...row,expense:true}).map(invoice=>invoice.id),invoiceRequiredLater:row.invoiceLater,invoiceDueDate:row.invoiceDueDate,invoiceOwnerUserId:row.invoiceOwnerUserId});else props.draft.additionalExpenses.splice(props.draft.additionalExpenses.indexOf(selected(row)),1);}
const selection = useListRangeSelection(() => expenses.value, {
  selected: row => Boolean(selected(row)),
  eligible: row => Boolean(selected(row)) || Number(row.available) > 0,
  update: toggle,
  scope: () => props.draft,
});
const invoiceRows = computed(() => new Map(expenses.value.map(row => [
  row.id,
  paymentInvoiceOptions(props.form.invoices, { ...row, expense: true }).map(invoice => ({
    ...invoice, key: `${row.id}:${invoice.id}`, expenseId: row.id,
  })),
])));
const expenseFor = invoice => props.draft.additionalExpenses.find(row => row.id === invoice.expenseId);
const invoiceSelection = useListRangeSelection(() => [...invoiceRows.value.values()].flat(), {
  key: invoice => invoice.key,
  group: invoice => invoice.expenseId,
  selected: invoice => expenseFor(invoice)?.invoiceIds.includes(invoice.id),
  eligible: invoice => Boolean(expenseFor(invoice)),
  update: (invoice, checked) => {
    const expense = expenseFor(invoice);
    expense.invoiceIds = checked
      ? [...expense.invoiceIds, invoice.id]
      : expense.invoiceIds.filter(id => id !== invoice.id);
  },
  scope: () => [props.draft, props.draft.additionalExpenses.map(row => row.id).join(',')],
});
</script>
<template>
 <section class="pm-info-section pm-field-wide"><h4>一并申请辅费付款</h4><p v-if="!expenses.length" class="pm-muted">本采购单暂无可申请的辅费。</p><div v-for="row in expenses" :key="row.id" class="pm-info-section"><label><ProcurementDisabledHint :disabled="!selected(row)&&Number(row.available)<=0" reason="该辅费没有可申请付款的余额。"><input type="checkbox" :checked="Boolean(selected(row))" :disabled="!selected(row)&&Number(row.available)<=0" :aria-label="`一并申请${row.number}`" v-bind="selection.bind(row)"/></ProcurementDisabledHint>{{row.number}} · {{row.category}} · 可申请 ¥ {{row.available}}</label><div v-if="selected(row)" class="pm-form-grid"><label class="pm-field">实际收款方<input v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'payeeName'].join('.'), value: selected(row).payeeName, identity: selected(row) }" v-model="selected(row).payeeName" required/></label><label class="pm-field">辅费申请金额<input data-money="true" v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'amount'].join('.'), value: selected(row).amount, identity: selected(row) }" v-model="selected(row).amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" :max="row.available" required/></label><label class="pm-field">辅费收款账户<input v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'bankAccount'].join('.'), value: selected(row).bankAccount, identity: selected(row) }" v-model="selected(row).bankAccount" required/></label><label class="pm-field">辅费开户银行<input v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'bankName'].join('.'), value: selected(row).bankName, identity: selected(row) }" v-model="selected(row).bankName"/></label><label class="pm-field">辅费结算约定<input v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'settlementText'].join('.'), value: selected(row).settlementText, identity: selected(row) }" v-model="selected(row).settlementText"/></label><label class="pm-field">辅费支付方式<select v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'paymentMethod'].join('.'), value: selected(row).paymentMethod, identity: selected(row) }" v-model="selected(row).paymentMethod" aria-label="辅费支付方式"><option v-for="value in settings.paymentMethods" :key="value">{{value}}</option></select></label><div v-for="invoice in invoiceRows.get(row.id)" :key="invoice.id" class="pm-field-wide"><label><input v-validation-field="{ key: ['additionalExpenses',draft.additionalExpenses.indexOf(selected(row)),'invoiceIds'].join('.'), value: selected(row).invoiceIds, identity: selected(row) }" v-bind="invoiceSelection.bind(invoice)" :checked="selected(row).invoiceIds.includes(invoice.id)" type="checkbox"/>{{invoice.invoiceNumber}}</label><TaskFlowFiles :files="invoice.files"/></div><p v-if="row.invoiceLater" class="pm-muted pm-field-wide">先付后票 · {{row.invoiceLaterApprovedAt?'财务已批准':'待财务批准'}} · {{row.invoiceDueDate}}</p></div></div></section>
</template>
