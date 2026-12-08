<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import {computed,ref} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import {paymentInvoiceOptions} from '../../domain/task-flow-settlement.js';
import TaskFlowFiles from './TaskFlowFiles.vue';
import TaskFlowPaymentExpenses from './TaskFlowPaymentExpenses.vue';
const props=defineProps({form:Object,draft:Object,settings:Object,people:Array});
const search=ref('');
const today=new Date().toLocaleDateString('sv-SE');
const invoices=computed(()=>paymentInvoiceOptions(props.form.invoices,props.form.target).filter(row=>`${row.invoiceNumber} ${row.issuerName}`.includes(search.value.trim())));
const peopleOptions=computed(()=>(props.people||[]).map(row=>({value:row.userId,label:row.name,searchText:[row.userId,row.pinyin,row.pinyinInitials].filter(Boolean).join(' ')})));
const selection = useListValueRangeSelection(() => invoices.value, {
  values: () => props.draft.invoiceIds,
  setValues: values => { props.draft.invoiceIds = values; },
  scope: () => [props.draft, search.value],
});
</script>
<template>
 <slot name="source"/>
 <label v-if="!form.target.expense" class="pm-field">付款类型<select v-validation-field="{ key: 'scenario', value: draft.scenario }" v-model="draft.scenario" aria-label="付款类型" required><option disabled value="">请选择付款类型</option><option value="payable">应付款</option><option value="prepay">预付款</option></select></label>
 <label class="pm-field">实际收款方<input v-validation-field="{ key: 'payeeName', value: draft.payeeName }" v-model="draft.payeeName" required/></label>
 <label class="pm-field">收款账户<input v-validation-field="{ key: 'bankAccount', value: draft.bankAccount }" v-model="draft.bankAccount" required/></label>
 <label class="pm-field">开户银行<input v-validation-field="{ key: 'bankName', value: draft.bankName }" v-model="draft.bankName"/></label>
 <label class="pm-field">申请金额<input data-money="true" v-validation-field="{ key: 'amount', value: draft.amount }" v-model="draft.amount" type="text" inputmode="decimal" :min="draft.additionalExpenses.length?'0':'0.000001'" :max="form.target.available" step="0.000001" required/></label>
 <label class="pm-field">期望付款日期<input v-validation-field="{ key: 'expectedPaymentDate', value: draft.expectedPaymentDate }" v-model="draft.expectedPaymentDate" type="date" :min="today" required/></label>
 <label class="pm-field">结算约定<select v-validation-field="{ key: 'settlementText', value: draft.settlementText }" v-model="draft.settlementText" aria-label="结算约定"><option>现付</option><option>月结</option><option>承兑</option></select></label>
 <label class="pm-field">月结账期（天）<input v-validation-field="{ key: 'monthlyDays', value: draft.monthlyDays }" v-model="draft.monthlyDays" type="number" min="1" max="365" :required="draft.settlementText==='月结'"/></label>
 <label class="pm-field">支付方式<select v-validation-field="{ key: 'paymentMethod', value: draft.paymentMethod }" v-model="draft.paymentMethod" required aria-label="支付方式"><option v-for="value in settings.paymentMethods" :key="value">{{value}}</option></select></label>
 <label class="pm-field pm-field-wide">付款说明<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" required rows="2"/></label>
 <slot name="attachments"/>
 <section class="pm-info-section pm-field-wide"><h4>{{form.target.expense?'辅费发票':'采购发票'}}{{draft.scenario==='payable'?'（货款付款必选）':'（可先付款后补票）'}}</h4><p>从发票管理检索已关联本单据的发票，原件随引用提供给财务。</p><ProcurementFilterControl inline v-validation-field="{ key: 'search', value: search }" v-model="search" type="search" aria-label="搜索付款发票" placeholder="搜索发票号、开票方"/><div v-for="invoice in invoices" :key="invoice.id" class="pm-flow-allocation"><label><input v-validation-field="{ key: 'invoiceIds', value: draft.invoiceIds }" v-bind="selection.bind(invoice)" :checked="draft.invoiceIds.includes(invoice.id)" type="checkbox" :aria-label="`选取${invoice.invoiceNumber}`"/>{{invoice.invoiceNumber}} · {{invoice.issuerName}}<small>已核验</small></label><TaskFlowFiles :files="invoice.files"/></div><p v-if="!invoices.length" class="pm-muted">暂无关联发票。请新增，或到发票管理关联本采购单 / 辅费。</p></section>
 <label class="pm-field-wide"><input v-validation-field="{ key: 'invoiceRequiredLater', value: draft.invoiceRequiredLater }" v-model="draft.invoiceRequiredLater" type="checkbox"/>申请先付后票（财务确认）</label>
 <template v-if="draft.invoiceRequiredLater||draft.scenario==='prepay'"><label class="pm-field">预计补发票日期<input v-validation-field="{ key: 'invoiceDueDate', value: draft.invoiceDueDate }" v-model="draft.invoiceDueDate" type="date" required/></label><label class="pm-field">补票责任人<PlatformSearchSelect v-validation-field="{ key: 'invoiceOwnerUserId', value: draft.invoiceOwnerUserId }" v-model="draft.invoiceOwnerUserId" :options="peopleOptions" aria-label="补票责任人" :menu-z-index="180" required/></label></template>
 <TaskFlowPaymentExpenses v-if="!form.target.expense" :form="form" :draft="draft" :settings="settings"/>
</template>
