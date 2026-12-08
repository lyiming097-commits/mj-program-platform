<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import OperationLedgerField from '../procurement/OperationLedgerField.vue';


import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { expenseInvoiceRules, invoiceAllocationRules } from '../../validation/settlement-rules.js';
import { computed, ref } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import SettlementDrawer from './SettlementDrawer.vue';
import TaskFlowInvoiceEditor from '../procurement/TaskFlowInvoiceEditor.vue';
import TaskFlowExpenseEditor from '../procurement/TaskFlowExpenseEditor.vue';
import TaskFlowPaymentApplication from '../procurement/TaskFlowPaymentApplication.vue';
import TaskFlowSettlementTerms from '../procurement/TaskFlowSettlementTerms.vue';
import TaskFlowFiles from '../procurement/TaskFlowFiles.vue';
import SettlementExpenseInvoices from './SettlementExpenseInvoices.vue';
import SettlementPaymentSource from './SettlementPaymentSource.vue';
import SettlementPurchasePreview from './SettlementPurchasePreview.vue';
import SettlementInvoiceOriginals from './SettlementInvoiceOriginals.vue';
import {money,label} from '../../domain/settlement-presentation.js';
import {paymentInvoiceOptions} from '../../domain/task-flow-settlement.js';
const props=defineProps({editor:Object,ws:Object,suspended:Boolean});
const form=computed(()=>props.editor.form),draft=computed(()=>props.editor.draft);
const people=computed(()=>props.ws.people.map(row=>({value:row.userId,label:row.name,searchText:[row.userId,row.pinyin,row.pinyinInitials].filter(Boolean).join(' ')})));
const evidence=computed(()=>form.value.type==='provide'?props.ws.invoices.filter(invoice=>form.value.row.lines.some(line=>paymentInvoiceOptions([invoice],{id:line.expenseId||line.purchaseOrderId,expense:Boolean(line.expenseId)}).length)):[]);
const formId=`settlement-editor-form`;
const candidate=ref(null);
const expenseInvoices=ref(null);
const invoiceEditor=ref(null);
const evidenceSelection = useListValueRangeSelection(() => evidence.value, {
  values: () => draft.value.invoiceIds,
  setValues: values => { draft.value.invoiceIds = values; },
  eligible: () => !props.editor.busy && !props.editor.locked,
  scope: () => draft.value,
});
</script>
<template><SettlementDrawer :title="form.title" :subtitle="form.row?.number || form.row?.invoiceNumber || form.target?.number || '采购结算'" :busy="editor.busy" :suspended="suspended||Boolean(candidate)" :error="editor.error" :layer="80" @close="editor.close">
    <p v-if="editor.locked" class="pm-inline-warning">{{form.evidenceLocked?'原件尚未全部上传。请重试完成上传。':'单据已保存，原件尚未全部上传。请重试完成上传。'}}</p>
    <form v-form-validation="{ gate: editor.validation, errors: editor.fieldErrors, rules: () => editor.locked ? [] : [...expenseInvoiceRules(form,draft),...invoiceAllocationRules(form,draft)], reveal: key => form.type==='invoice' ? invoiceEditor?.reveal(key) : expenseInvoices?.reveal() }" :id="formId" class="pm-info-section" @submit.prevent="editor.submit">
      <ProcurementDisabledHint  :disabled="editor.busy || editor.locked" reason="单据正在保存，或原件尚未上传完成；请完成后再修改。" region><fieldset class="pm-settlement-fields" :disabled="editor.busy || editor.locked">
        <OperationLedgerField v-if="(form.type!=='selectPayment')" :state="ws.state" :model-value="editor.ledgerId" :readonly="Boolean(form.ownerLedger)" :disabled="editor.busy||editor.locked" :linked="editor.ledgerLinked" @clear-links="editor.clearLedgerLinks" @update:model-value="editor.changeLedger"/>
        <template v-if="form.type==='selectPayment'"><h3 class="pm-field-wide">选择需要申请付款的采购单</h3><div v-for="purchase in ws.purchases" :key="purchase.id" class="pm-field-wide pm-settlement-pick"><span>{{purchase.number}} · {{purchase.content}} · {{purchase.supplierName}}<small>当前可申请 {{money(purchase.available)}}</small></span><ProcurementDisabledHint  :disabled="!purchase.approved||Number(purchase.available)<=0" reason="当前无可申请余额或采购单未审批，请核对到货、已付和申请占用。"><button class="pm-button secondary" type="button" :disabled="!purchase.approved||Number(purchase.available)<=0" @click="editor.open('payment',purchase)">选择</button></ProcurementDisabledHint></div><p v-if="!ws.purchases.length" class="pm-field-wide pm-muted">暂无可申请付款的采购单。</p></template>
        <SettlementInvoiceOriginals v-else-if="form.evidenceLocked" :invoice="form.row" @files="editor.files=$event"/>
        <TaskFlowInvoiceEditor v-else-if="form.type==='invoice'" ref="invoiceEditor" :form="form" :draft="draft" :settings="ws.settings" @files="editor.files=$event" @inspect="candidate=$event"/>
        <SettlementExpenseInvoices v-else-if="form.type==='expenseInvoices'" ref="expenseInvoices" :form="form" :draft="draft" @create="editor.open('invoice',{...form.target,expense:true})"/>
        <template v-else-if="form.type==='expense'">
          <label class="pm-field">登记日期<input v-validation-field="{ key: 'registeredDate', value: draft.registeredDate }" v-model="draft.registeredDate" type="date" required/></label>
          <TaskFlowExpenseEditor :form="form" :draft="draft" :settings="ws.settings" :people="ws.people"/>
        </template>
        <TaskFlowPaymentApplication v-else-if="form.type==='payment'" :form="form" :draft="draft" :settings="ws.settings" :people="ws.people"><template #source><SettlementPaymentSource part="summary" :form="form" :draft="draft" :people="ws.people"/></template><template #attachments><SettlementPaymentSource part="attachments" :form="form" :draft="draft" :files="editor.files" @files="editor.files=$event"/></template></TaskFlowPaymentApplication>
        <template v-else-if="['independent','independentResubmit'].includes(form.type)">
          <label v-if="form.type==='independent'" class="pm-field pm-field-wide">款项用途<input v-validation-field="{ key: 'subject', value: draft.subject }" v-model="draft.subject" required/></label>
          <template v-else v-for="(line,index) in draft.lines" :key="index">
            <label class="pm-field">款项用途 {{index+1}}<input v-validation-field="{ key: ['lines',index,'subject'].join('.'), value: line.subject, identity: line }" v-model="line.subject" required/></label>
            <label class="pm-field">款项金额 {{index+1}}<input data-money="true" v-validation-field="{ key: ['lines',index,'amount'].join('.'), value: line.amount, identity: line }" v-model="line.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" required/></label>
          </template>
          <label class="pm-field">供应商 / 对方单位<input v-validation-field="{ key: 'supplierName', value: draft.supplierName }" v-model="draft.supplierName" required/></label>
          <label class="pm-field">实际收款方<input v-validation-field="{ key: 'payeeName', value: draft.payeeName }" v-model="draft.payeeName" required/></label>
          <label class="pm-field">收款账户<input v-validation-field="{ key: 'bankAccount', value: draft.bankAccount }" v-model="draft.bankAccount" required/></label>
          <label class="pm-field">开户银行<input v-validation-field="{ key: 'bankName', value: draft.bankName }" v-model="draft.bankName"/></label>
          <label v-if="form.type==='independent'" class="pm-field">款项金额<input data-money="true" v-validation-field="{ key: 'amount', value: draft.amount }" v-model="draft.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" required/></label>
          <label class="pm-field">期望付款日期<input v-validation-field="{ key: 'expectedPaymentDate', value: draft.expectedPaymentDate }" v-model="draft.expectedPaymentDate" type="date" required/></label>
          <label class="pm-field">支付方式<select v-validation-field="{ key: 'paymentMethod', value: draft.paymentMethod }" v-model="draft.paymentMethod" required><option v-for="value in ws.settings.paymentMethods" :key="value">{{value}}</option></select></label>
          <label class="pm-field">结算约定<input v-validation-field="{ key: 'settlementText', value: draft.settlementText }" v-model="draft.settlementText"/></label>
          <label class="pm-field">月结天数<input v-validation-field="{ key: 'monthlyDays', value: draft.monthlyDays }" v-model="draft.monthlyDays" type="number" min="1" max="365"/></label>
          <label class="pm-field pm-field-wide"><input v-validation-field="{ key: 'invoiceRequiredLater', value: draft.invoiceRequiredLater }" v-model="draft.invoiceRequiredLater" type="checkbox"/>先付后票</label>
          <template v-if="draft.invoiceRequiredLater">
            <label class="pm-field">补票日期<input v-validation-field="{ key: 'invoiceDueDate', value: draft.invoiceDueDate }" v-model="draft.invoiceDueDate" type="date" required/></label>
            <label class="pm-field">补票责任人<PlatformSearchSelect v-validation-field="{ key: 'invoiceOwnerUserId', value: draft.invoiceOwnerUserId }" v-model="draft.invoiceOwnerUserId" :options="people" label="补票责任人" required/></label>
          </template>
          <label class="pm-field pm-field-wide">付款说明<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" required rows="3"/></label>
          <p class="pm-muted pm-field-wide">{{form.type==='independent'?'保存草稿后，明确提交待办才会生成付款申请。':'重提后生成新的待核对申请，原申请及退回原因继续保留。'}}</p>
        </template>
        <TaskFlowSettlementTerms v-else-if="['policy','adjustment','refund','red'].includes(form.type)" :form="form" :draft="draft"/>
        <template v-else-if="['pay','correct'].includes(form.type)">
          <p class="pm-field-wide">收款方：{{form.row.payeeName}} · 账户：{{form.row.bankAccount}}<br/>{{form.type==='correct'?'原付款金额':'剩余未付'}}：{{money(form.type==='correct'?form.row.amount:form.row.remainingAmount)}}</p>
          <label class="pm-field">本次实际金额<input data-money="true" v-validation-field="{ key: 'amount', value: draft.amount }" v-model="draft.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" required/></label>
          <label class="pm-field">付款日期<input v-validation-field="{ key: 'paymentDate', value: draft.paymentDate }" v-model="draft.paymentDate" type="date" required/></label>
          <label class="pm-field">银行凭证号<input v-validation-field="{ key: 'bankVoucher', value: draft.bankVoucher }" v-model="draft.bankVoucher" required/></label>
          <label class="pm-field">支付方式<select v-validation-field="{ key: 'paymentMethod', value: draft.paymentMethod }" v-model="draft.paymentMethod" required><option v-for="value in ws.settings.paymentMethods" :key="value">{{value}}</option></select></label>
          <label v-if="form.type==='correct'" class="pm-field pm-field-wide">更正原因<textarea v-validation-field="{ key: 'correctionReason', value: draft.correctionReason }" v-model="draft.correctionReason" required rows="3"/></label>
          <label v-else class="pm-field pm-field-wide">付款说明<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3"/></label>
          <p class="pm-muted pm-field-wide">{{form.type==='correct'?'原流水将保留并标记为已更正。':'可分次登记，每次只冲减实际付款金额。'}}</p>
        </template>
        <template v-else-if="form.type==='review'">
          <p class="pm-field-wide">{{form.row.issuerName}} · {{money(form.row.totalAmount)}} · {{label(form.row.status)}}</p>
          <section class="pm-field-wide"><h3>发票原件</h3><TaskFlowFiles :files="form.row.files"/></section>
          <label class="pm-field">核验结论<select v-validation-field="{ key: 'result', value: draft.result }" v-model="draft.result"><option value="verified">核验通过</option><option value="rejected">退回补充</option></select></label>
          <label class="pm-field pm-field-wide">核验备注 / 退回原因<textarea v-validation-field="{ key: 'reason', value: draft.reason }" v-model="draft.reason" :required="draft.result==='rejected'" rows="3"/></label>
        </template>
        <template v-else-if="form.type==='accept'">
          <dl class="pm-fields-grid pm-field-wide"><div><dt>申请金额</dt><dd>{{money(form.row.amount)}}</dd></div><div><dt>收款方</dt><dd>{{form.row.payeeName}}</dd></div><div><dt>收款账户</dt><dd>{{form.row.bankAccount}}</dd></div><div><dt>付款说明</dt><dd>{{form.row.note||'—'}}</dd></div></dl>
          <section class="pm-field-wide"><h3>关联发票及原件</h3><div v-for="usage in form.row.invoiceUsages" :key="usage.id"><p>{{usage.invoiceNumber}} · {{money(usage.amount)}} · {{label(usage.invoiceStatus)}}</p><TaskFlowFiles :files="usage.files"/></div><p v-if="!form.row.invoiceUsages?.length" class="pm-muted">暂无发票证据</p></section>
          <p v-if="form.row.invoiceRequiredLater" class="pm-field-wide">先付后票 · 补票日 {{form.row.invoiceDueDate||'未设置'}} · 责任人 {{ws.people.find(person=>person.userId===form.row.invoiceOwnerUserId)?.name||form.row.invoiceOwnerUserId||'未设置'}}</p>
          <p class="pm-field-wide pm-muted">确认受理后可登记实际付款。</p>
        </template>
        <template v-else-if="form.type==='provide'">
          <p class="pm-field-wide">请选择已关联本申请采购单或辅费的已核验发票。</p>
          <div v-for="invoice in evidence" :key="invoice.id" class="pm-field-wide"><label><input v-validation-field="{ key: 'invoiceIds', value: draft.invoiceIds }" v-bind="evidenceSelection.bind(invoice)" :checked="draft.invoiceIds.includes(invoice.id)" type="checkbox"/>{{invoice.invoiceNumber}} · {{money(invoice.totalAmount)}}</label><TaskFlowFiles :files="invoice.files"/></div>
          <p v-if="!evidence.length" class="pm-field-wide pm-muted">暂无可用发票，请先到进项发票登记、关联并完成财务核验。</p>
        </template>
        <template v-else>
          <p class="pm-field-wide">{{form.row?.number}} · {{money(form.row?.amount)}}</p>
          <label v-if="form.type!=='submitDraft'" class="pm-field pm-field-wide">处理原因<textarea v-validation-field="{ key: 'reason', value: draft.reason }" v-model="draft.reason" required rows="3"/></label>
          <p v-else class="pm-field-wide">提交后生成付款申请并进入财务待办。</p>
        </template>
        <template v-if="form.type==='adjustment'&&draft.kind==='agreement_credit'"><label class="pm-field pm-field-wide">可用兑现凭据<select v-validation-field="{ key: 'agreementReceiptId', value: draft.agreementReceiptId }" v-model="draft.agreementReceiptId"><option value="">请选择</option><option v-for="credit in form.target.creditCandidates" :key="credit.id" :value="credit.id">{{credit.sourceId||credit.receiptDate}} · {{money(credit.amount)}}</option></select></label></template>
        <section v-if="form.type==='invoice'&&form.row?.files?.length" class="pm-field-wide"><h3>已上传原件</h3><TaskFlowFiles :files="form.row.files"/></section>
      </fieldset></ProcurementDisabledHint>
    </form>
    <template #footer><ProcurementDisabledHint  :disabled="editor.busy" reason="正在办理或加载数据，请完成后再操作。"><button class="pm-button secondary" type="button" :disabled="editor.busy" @click="editor.close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="form.type!=='selectPayment'" :disabled="editor.busy || !ws.writable" reason="当前账套只读、数据正在加载或单据已锁定，请核对所选公司账套和状态。"><button  class="pm-button" type="submit" :form="formId" :disabled="editor.busy || !ws.writable">{{editor.busy?'正在保存…':editor.locked?'重试上传':form.type==='accept'?'确认受理':'确认保存'}}</button></ProcurementDisabledHint></template>
  </SettlementDrawer><SettlementPurchasePreview v-if="candidate" :purchase="candidate" :gateway="ws.gateway" :suspended="suspended" @close="candidate=null"/></template>
