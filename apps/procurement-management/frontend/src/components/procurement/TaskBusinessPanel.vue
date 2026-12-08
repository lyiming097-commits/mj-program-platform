<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import { formatMoney } from '../../domain/money.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { positiveMoney, subtractMoney } from '../../domain/money.js';
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed, reactive, ref, watch } from 'vue';
import { businessSettings } from '../../domain/business-settings.js';
import DataTable from './DataTable.vue';

const gates = Object.fromEntries(['submitPayment', 'submitTransaction', 'submitInvoice', 'allocateInvoice', 'submitExpense', 'saveArchive'].map(key => [key, createValidationGate()]));
const fieldErrors = ref({});
const props = defineProps({
  task: { type: Object, required: true },
  node: { type: Object, required: true },
  state: { type: Object, required: true },
  writable: Boolean,
  command: { type: Function, required: true },
  kind: { type: String, required: true },
  guardDrafts: Boolean,
});
const emit = defineEmits(['reload', 'error', 'dirty-change']);
const error = ref('');
const saving = ref(false);
const formDisabled = computed(() => props.guardDrafts && (!props.writable || saving.value));
const table = (id) => props.node.tables?.find((item) => item.id === id);
const purchaseRows = computed(() => table('purchase-lines')?.rows || []);
const invoiceRows = computed(() => table('invoices')?.rows || []);

const paymentRows = computed(() => table('payments')?.rows || []);
const firstPurchase = computed(() => purchaseRows.value[0] || null);
const configuredOptions = computed(() => businessSettings(props.state));
const today = new Date().toISOString().slice(0, 10);

const payment = reactive({ purchaseOrderId: '', supplierName: '', payeeName: '', bankName: '', bankAccount: '', amount: '', expectedPaymentDate: today, paymentMethod: configuredOptions.value.paymentMethods[0] || '', note: '' });
const invoice = reactive({ invoiceNumber: '', issuerName: '', invoiceType: configuredOptions.value.invoiceTypes[0] || '', invoiceDate: today, purpose: 'goods', totalAmount: '', taxRate: '', baseAmount: '', taxAmount: '', note: '' });
const invoiceFiles = ref([]);
const expense = reactive({ category: configuredOptions.value.purchaseExpenseCategories[0] || '', issuerName: '', payeeName: '', amount: '', registeredDate: today, bankName: '', bankAccount: '', paymentMethod: configuredOptions.value.paymentMethods[0] || '', note: '' });
const transaction = reactive({ requestId: '', amount: '', paymentDate: today, paymentMethod: configuredOptions.value.paymentMethods[0] || '', bankVoucher: '', note: '' });
const allocation = reactive({ invoiceId: '', purchaseOrderId: '', purchaseOrderLineId: '', amount: '' });
const archive = reactive({ conclusion: '', status: 'processing', checklist: [] });
const archiveFiles = ref([]);
const archiveItems = ['产品出库', '采购单及审批', '仓库入库与质量', '采购辅助费用', '货款与辅费发票', '货款与辅费付款', '退款与红字凭据'];
const archiveLocked = computed(() => props.kind === 'archive' && fieldValue('archiveStatus') === 'completed');
const drafts = { payment, invoice, expense, transaction, allocation, archive };
const baseline = ref(JSON.stringify(drafts));
const dirty = computed(() => props.guardDrafts && (JSON.stringify(drafts) !== baseline.value || invoiceFiles.value.length > 0 || archiveFiles.value.length > 0 || saving.value));
watch(dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
function markSaved() { baseline.value = JSON.stringify(drafts); }
function discard() {
  const saved = JSON.parse(baseline.value);
  for (const [key, draft] of Object.entries(drafts)) Object.assign(draft, saved[key]);
  invoiceFiles.value = []; archiveFiles.value = []; error.value = ''; fieldErrors.value={}; Object.values(gates).forEach(gate=>gate.reset());
}
defineExpose({ discard });

function fieldValue(key) {
  return props.node?.fields?.find((field) => field.key === key)?.value;
}

function syncArchiveDraft(node) {
  if (props.kind !== 'archive' || !node) return;
  if (props.guardDrafts && dirty.value) return;
  const checklist = fieldValue('completeness');
  archive.checklist = Array.isArray(checklist)
    ? checklist.filter((item) => item?.done).map((item) => item.key || item.label).filter(Boolean)
    : [];
  if (Array.isArray(node.archiveChecks)) archive.checklist = node.archiveChecks.filter(item => item.done).map(item => item.key || item.label).filter(Boolean);
  archive.status = ['pending', 'processing', 'completed'].includes(fieldValue('archiveStatus'))
    ? fieldValue('archiveStatus')
    : 'processing';
  archive.conclusion = node.archiveConclusion || '';
  markSaved();
}

watch(() => props.node, syncArchiveDraft, { immediate: true });

function display(value) {
  if (value === null || value === undefined || value === '') return '待回传';
  if (typeof value === 'object') return value.name || value.label || JSON.stringify(value);
  return String(value);
}
function columns(tableValue) {
  return (tableValue.columns || []).filter((column) => !['id', 'orderId', 'lineId', 'ledgerId', 'orderVersion', 'version', 'requestId', 'purchaseOrderId', 'supplierProfileId', 'generatedContractId', 'orderedContractId', 'transactions'].includes(column.key)).map((column) => ({ ...column, width: column.width || (column.key === 'note' ? 220 : 150) }));
}
function mapErrors(cause, prefix) { return Object.fromEntries(Object.entries(serverFieldErrors(cause)).map(([key,value]) => [prefix ? `${prefix}.${key}` : key, value])); }
async function run(kind, payload, prefix) {
  if (!props.writable || saving.value) return;
  saving.value = true; error.value = ''; fieldErrors.value = {};
  try { await props.command(kind, payload); markSaved(); emit('reload'); }
  catch (cause) { fieldErrors.value = mapErrors(cause, prefix); error.value = cause.message || '业务操作失败。'; emit('error', error.value); }
  finally { saving.value = false; }
}
function preparePayment() {
  if (!payment.purchaseOrderId && firstPurchase.value) payment.purchaseOrderId = firstPurchase.value.orderId;
  if (!payment.supplierName && firstPurchase.value) payment.supplierName = firstPurchase.value.supplier || '';
  if (!payment.payeeName) payment.payeeName = payment.supplierName;
  if (!payment.amount && firstPurchase.value) payment.amount = firstPurchase.value.amount || '';
}
function paymentRemaining(row) {
  return positiveMoney(subtractMoney(row?.amount, row?.paid));
}
function prepareTransaction(row) {
  transaction.requestId = row.requestId;
  transaction.amount = paymentRemaining(row);
}
function prepareInvoice() {
  if (!invoice.issuerName && firstPurchase.value) invoice.issuerName = firstPurchase.value.supplier || '';
  if (!invoice.totalAmount && firstPurchase.value) invoice.totalAmount = firstPurchase.value.amount || '';
}
function prepareExpense() { if (!expense.payeeName && firstPurchase.value) expense.payeeName = firstPurchase.value.supplier || ''; }
function submitPayment() { preparePayment(); if (!gates.submitPayment.validate()) return; return run('createPaymentRequest', { ...payment }, 'payment'); }
function acceptPayment(row) { return run('transitionPaymentRequest', { requestId: row.requestId, action: 'accept', expectedVersion: row.version }); }
function submitTransaction() { if (!gates.submitTransaction.validate()) return; return run('registerPayment', { ...transaction, expectedVersion: paymentRows.value.find((row) => row.requestId === transaction.requestId)?.version }, 'transaction'); }
function chooseInvoiceFiles(event) { invoiceFiles.value = [...(event.target.files || [])]; }
async function submitInvoice() {
  prepareInvoice(); if (!gates.submitInvoice.validate()) return;
  if (!props.writable || saving.value) return;
  saving.value = true; error.value = ''; fieldErrors.value = {};
  try {
    const created = await props.command('createInvoice', { ...invoice });
    if (created?.id) {
      let attachmentVersion = Number(created.version || 1);
      for (const file of invoiceFiles.value) {
        await props.command('uploadExecutionAttachment', { objectType: 'invoice', objectId: created.id, expectedVersion: attachmentVersion, file });
        attachmentVersion += 1;
      }
    }
    invoiceFiles.value = [];
    markSaved();
    emit('reload');
  } catch (cause) { fieldErrors.value = mapErrors(cause, 'invoice'); error.value = cause.message || '发票保存失败。'; emit('error', error.value); }
  finally { saving.value = false; }
}
function allocateInvoice() { if (!gates.allocateInvoice.validate()) return; return run('allocateInvoice', { ...allocation, expectedVersion: invoiceRows.value.find((row) => row.id === allocation.invoiceId)?.version, purchaseOrderId: allocation.purchaseOrderId || firstPurchase.value?.orderId, purchaseOrderLineId: allocation.purchaseOrderLineId || firstPurchase.value?.lineId }, 'allocation'); }
function reviewInvoice(row, result) { return run('reviewInvoice', { invoiceId: row.id, result, reason: result === 'rejected' ? '请补充发票资料。' : '', expectedVersion: row.version }); }
async function submitExpense() {
  prepareExpense(); if (!gates.submitExpense.validate()) return;
  if (!props.writable || saving.value) return;
  saving.value = true; error.value = ''; fieldErrors.value = {};
  try {
    const created = await props.command('createExpense', { ...expense });
    if (created?.id) await props.command('allocateExpense', { expenseId: created.id, taskId: props.task.id, amount: expense.amount, expectedVersion: created.version });
    markSaved();
    emit('reload');
  } catch (cause) { fieldErrors.value = mapErrors(cause, 'expense'); error.value = cause.message || '辅助费用保存失败。'; emit('error', error.value); }
  finally { saving.value = false; }
}
function chooseArchiveFiles(event) { archiveFiles.value = [...(event.target.files || [])]; }
async function saveArchive() { if (!gates.saveArchive.validate()) return;
  if (!props.writable || saving.value || archiveLocked.value) return;
  saving.value = true; error.value = ''; fieldErrors.value = {};
  const checklist = archiveItems.map((label) => ({ key: label, label, done: archive.checklist.includes(label) }));
  try {
    const saved = await props.command('archiveTask', { taskId: props.task.id, conclusion: archive.conclusion, status: archive.status, checklist, expectedVersion: props.task.server?.version });
    const archiveId = saved?.id || props.node.archiveId;
    if (archiveId) {
      let attachmentVersion = Number(saved?.version || props.node.archiveVersion || 1);
      for (const file of archiveFiles.value) {
        await props.command('uploadExecutionAttachment', { objectType: 'task-archive', objectId: archiveId, expectedVersion: attachmentVersion, file });
        attachmentVersion += 1;
      }
    }
    archiveFiles.value = [];
    markSaved();
    emit('reload');
  } catch (cause) { fieldErrors.value = mapErrors(cause, 'archive'); error.value = cause.message || '归档保存失败。'; emit('error', error.value); }
  finally { saving.value = false; }
}
const archiveSelection = useListValueRangeSelection(() => archiveItems, {
  key: label => label,
  values: () => archive.checklist,
  setValues: values => { archive.checklist = values; },
  eligible: () => props.writable && !saving.value && !archiveLocked.value,
  scope: () => [props.task.id, props.node.id, archiveLocked.value],
});
</script>

<template>
<div class="pm-validation-scope">
  <section v-if="node.capabilities?.canView" class="pm-info-section pm-business-panel" :aria-label="`${node.label}业务办理`">
    <p v-if="error" class="pm-inline-warning" role="alert">{{ error }}</p>

    <template v-if="kind === 'contract'">
      <div class="pm-section-heading"><div><h3>采购合同办理</h3><p class="pm-muted">合同保存、生成、审批和下单继续调用采购合同服务。</p></div></div>
      <div class="pm-action-list">
        <div v-for="row in purchaseRows" :key="row.id" class="pm-action-row">
          <span><strong>{{ row.purchaseOrder }}</strong> · {{ row.item }} · {{ row.supplier || '供应商待回传' }}</span>
          <span class="pm-action-buttons">
            <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || saving" @click="run('generatePurchase', { purchaseId: row.id, expectedVersion: row.orderVersion })">生成合同</button></ProcurementDisabledHint>
            <ProcurementDisabledHint :disabled="!writable || saving || !row.generatedContractId" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (!row.generatedContractId) ? ('请先生成采购合同，再提交审批。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || saving || !row.generatedContractId" @click="run('submitPurchase', { purchaseId: row.id, expectedContractId: row.generatedContractId, expectedVersion: row.orderVersion })">提交审批</button></ProcurementDisabledHint>
            <ProcurementDisabledHint :disabled="!writable || saving || !row.orderedContractId" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (!row.orderedContractId) ? ('请先完成采购合同审批，再下单。') : ''"><button type="button" class="pm-button pm-small pm-primary" :disabled="!writable || saving || !row.orderedContractId" @click="run('orderPurchase', { purchaseId: row.id, expectedContractId: row.orderedContractId, expectedVersion: row.orderVersion })">下单</button></ProcurementDisabledHint>
          </span>
        </div>
      </div>
    </template>

    <template v-else-if="kind === 'warehouse' || kind === 'inspection'">
      <div class="pm-section-heading"><div><h3>仓库协同回执</h3><p class="pm-muted">到货、检验和入库事实来自仓库协同接口，采购端仅展示并跟踪回传。</p></div></div>
      <p class="pm-muted">{{ node.tables?.some((item) => item.rows?.length) ? '已读取仓库回执。' : '仓库尚未回传到货或入库事实。' }}</p>
    </template>

    <template v-else-if="kind === 'payment'"><div v-form-validation="{ gate: gates.submitPayment, errors: fieldErrors }" class="pm-validation-scope">
      <div class="pm-section-heading"><div><h3>付款申请</h3><p class="pm-muted">创建付款申请、受理和登记实际付款。</p></div></div>
      <div class="pm-form-grid">
        <label class="pm-field"><span>收款方</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><input v-validation-field="{ key: ['payment','payeeName'].join('.'), value: payment.payeeName, required: true }" v-model="payment.payeeName" :disabled="saving || formDisabled" @focus="preparePayment" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>供应商</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><input v-validation-field="{ key: ['payment','supplierName'].join('.'), value: payment.supplierName, required: true }" v-model="payment.supplierName" :disabled="saving || formDisabled" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>金额</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><input data-money="true" v-validation-field="{ key: ['payment','amount'].join('.'), value: payment.amount, required: true }" v-model="payment.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" :disabled="saving || formDisabled" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>计划付款日</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><input v-validation-field="{ key: ['payment','expectedPaymentDate'].join('.'), value: payment.expectedPaymentDate, required: true }" v-model="payment.expectedPaymentDate" type="date" :disabled="saving || formDisabled" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>银行账号</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><input v-validation-field="{ key: ['payment','bankAccount'].join('.'), value: payment.bankAccount, required: true }" v-model="payment.bankAccount" :disabled="saving || formDisabled" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>付款方式</span><ProcurementDisabledHint :disabled="formDisabled || saving" :reason="(formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><select v-validation-field="{ key: ['payment','paymentMethod'].join('.'), value: payment.paymentMethod, required: true }" v-model="payment.paymentMethod" :disabled="formDisabled || saving"><option v-for="value in configuredOptions.paymentMethods" :key="value" :value="value">{{value}}</option></select></ProcurementDisabledHint></label>
        <label class="pm-field pm-field-wide"><span>付款说明</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><textarea v-validation-field="{ key: ['payment','note'].join('.'), value: payment.note }" v-model="payment.note" rows="2" :disabled="saving || formDisabled" /></ProcurementDisabledHint></label>
      </div>
      <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-primary" :disabled="!writable || saving" @click="submitPayment">{{ saving ? '保存中…' : '提交付款申请' }}</button></ProcurementDisabledHint>
      <div v-for="row in paymentRows" :key="row.id" class="pm-action-row"><span>{{ row.number }} · {{ row.payee }} · {{ formatMoney(row.amount) }} · {{ row.status }}</span><span class="pm-action-buttons"><ProcurementDisabledHint v-if="row.status === 'pool'" :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || saving" @click="acceptPayment(row)">对账确认</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="['running','partial'].includes(row.status)" :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || saving" @click="prepareTransaction(row)">登记付款</button></ProcurementDisabledHint></span></div>
      <div v-form-validation="{ gate: gates.submitTransaction, errors: fieldErrors }" v-if="paymentRows.some((row) => ['running','partial'].includes(row.status))" class="pm-form-grid pm-subform">
        <label class="pm-field"><span>付款申请</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><select v-validation-field="{ key: ['transaction','requestId'].join('.'), value: transaction.requestId, required: true }" :disabled="formDisabled" v-model="transaction.requestId"><option value="">请选择</option><option v-for="row in paymentRows.filter((item) => ['running','partial'].includes(item.status))" :key="row.id" :value="row.id">{{ row.number }}</option></select></ProcurementDisabledHint></label>
        <label class="pm-field"><span>本次付款金额</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input data-money="true" v-validation-field="{ key: ['transaction','amount'].join('.'), value: transaction.amount, required: true }" :disabled="formDisabled" v-model="transaction.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>付款日期</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['transaction','paymentDate'].join('.'), value: transaction.paymentDate, required: true }" :disabled="formDisabled" v-model="transaction.paymentDate" type="date" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>银行凭证号</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['transaction','bankVoucher'].join('.'), value: transaction.bankVoucher, required: true }" :disabled="formDisabled" v-model="transaction.bankVoucher" /></ProcurementDisabledHint></label>
        <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button data-validation-submit type="button" class="pm-button" :disabled="!writable || saving" @click="submitTransaction">保存付款凭证</button></ProcurementDisabledHint>
      </div>
    </div></template>

    <template v-else-if="kind === 'invoice'"><div v-form-validation="{ gate: gates.submitInvoice, errors: fieldErrors }" class="pm-validation-scope">
      <div class="pm-section-heading"><div><h3>发票录入与匹配</h3><p class="pm-muted">收票登记、采购订单内容匹配和认证归档。</p></div></div>
      <div class="pm-form-grid">
        <label class="pm-field"><span>发票号码</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['invoice','invoiceNumber'].join('.'), value: invoice.invoiceNumber, required: true }" :disabled="formDisabled" v-model="invoice.invoiceNumber" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>供应商</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['invoice','issuerName'].join('.'), value: invoice.issuerName, required: true }" :disabled="formDisabled" v-model="invoice.issuerName" @focus="prepareInvoice" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>发票类型</span><ProcurementDisabledHint :disabled="formDisabled || saving" :reason="(formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><select v-validation-field="{ key: ['invoice','invoiceType'].join('.'), value: invoice.invoiceType, required: true }" v-model="invoice.invoiceType" :disabled="formDisabled || saving"><option v-for="value in configuredOptions.invoiceTypes" :key="value" :value="value">{{value}}</option></select></ProcurementDisabledHint></label>
        <label class="pm-field"><span>开票日期</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['invoice','invoiceDate'].join('.'), value: invoice.invoiceDate, required: true }" :disabled="formDisabled" v-model="invoice.invoiceDate" type="date" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>价税合计</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input data-money="true" v-validation-field="{ key: ['invoice','totalAmount'].join('.'), value: invoice.totalAmount, required: true }" :disabled="formDisabled" v-model="invoice.totalAmount" type="text" inputmode="decimal" min="0.000001" step="0.000001" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>税率</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['invoice','taxRate'].join('.'), value: invoice.taxRate }" :disabled="formDisabled" v-model="invoice.taxRate" type="number" min="0" step="0.01" /></ProcurementDisabledHint></label>
        <label class="pm-field pm-field-wide"><span>发票原件</span><ProcurementDisabledHint :disabled="saving || formDisabled" :reason="(saving) ? ('正在保存，请稍候再操作。') : (formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : ''"><AttachmentUploadButton><input type="file" aria-label="发票原件" multiple :disabled="saving || formDisabled" @change="chooseInvoiceFiles" /></AttachmentUploadButton></ProcurementDisabledHint><small v-if="invoiceFiles.length" class="pm-muted">已选择 {{ invoiceFiles.length }} 个文件</small></label>
        <label class="pm-field pm-field-wide"><span>备注</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><textarea v-validation-field="{ key: ['invoice','note'].join('.'), value: invoice.note }" :disabled="formDisabled" v-model="invoice.note" rows="2" /></ProcurementDisabledHint></label>
      </div>
      <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-primary" :disabled="!writable || saving" @click="submitInvoice">录入发票</button></ProcurementDisabledHint>
      <div v-for="row in invoiceRows" :key="row.id" class="pm-action-row"><span>{{ row.number }} · {{ row.supplier }} · {{ formatMoney(row.amount) }} · {{ row.status }}</span><span class="pm-action-buttons"><ProcurementDisabledHint v-if="row.status === 'pending'" :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || saving" @click="reviewInvoice(row, 'verified')">认证归档</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="row.status === 'pending'" :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-small" :disabled="!writable || saving" @click="reviewInvoice(row, 'rejected')">退回</button></ProcurementDisabledHint></span></div>
      <div v-form-validation="{ gate: gates.allocateInvoice, errors: fieldErrors }" v-if="invoiceRows.length" class="pm-form-grid pm-subform"><label class="pm-field"><span>发票</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><select v-validation-field="{ key: ['allocation','invoiceId'].join('.'), value: allocation.invoiceId, required: true }" :disabled="formDisabled" v-model="allocation.invoiceId"><option value="">请选择</option><option v-for="row in invoiceRows" :key="row.id" :value="row.id">{{ row.number }}</option></select></ProcurementDisabledHint></label><label class="pm-field"><span>采购订单</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><select v-validation-field="{ key: ['allocation','purchaseOrderId'].join('.'), value: allocation.purchaseOrderId }" :disabled="formDisabled" v-model="allocation.purchaseOrderId"><option value="">自动选择</option><option v-for="row in purchaseRows" :key="row.orderId" :value="row.orderId">{{ row.purchaseOrder }}</option></select></ProcurementDisabledHint></label><label class="pm-field"><span>分摊金额</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input data-money="true" v-validation-field="{ key: ['allocation','amount'].join('.'), value: allocation.amount, required: true }" :disabled="formDisabled" v-model="allocation.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" /></ProcurementDisabledHint></label><ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button" :disabled="!writable || saving" @click="allocateInvoice">保存订单分摊</button></ProcurementDisabledHint></div>
    </div></template>

    <template v-else-if="kind === 'expense'"><div v-form-validation="{ gate: gates.submitExpense, errors: fieldErrors }" class="pm-validation-scope">
      <div class="pm-section-heading"><div><h3>辅助费用登记</h3><p class="pm-muted">登记运输费、搬运费、检测费，并归集到当前采购任务。</p></div></div>
      <div class="pm-form-grid">
        <label class="pm-field"><span>费用类别</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><select v-validation-field="{ key: ['expense','category'].join('.'), value: expense.category, required: true }" :disabled="formDisabled" v-model="expense.category"><option v-for="value in configuredOptions.purchaseExpenseCategories" :key="value" :value="value">{{value}}</option></select></ProcurementDisabledHint></label>
        <label class="pm-field"><span>费用发生方</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['expense','issuerName'].join('.'), value: expense.issuerName, required: true }" :disabled="formDisabled" v-model="expense.issuerName" @focus="prepareExpense" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>收款方</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['expense','payeeName'].join('.'), value: expense.payeeName, required: true }" :disabled="formDisabled" v-model="expense.payeeName" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>金额</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input data-money="true" v-validation-field="{ key: ['expense','amount'].join('.'), value: expense.amount, required: true }" :disabled="formDisabled" v-model="expense.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>登记日期</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><input v-validation-field="{ key: ['expense','registeredDate'].join('.'), value: expense.registeredDate, required: true }" :disabled="formDisabled" v-model="expense.registeredDate" type="date" /></ProcurementDisabledHint></label>
        <label class="pm-field"><span>付款方式</span><ProcurementDisabledHint :disabled="formDisabled || saving" :reason="(formDisabled) ? (saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><select v-validation-field="{ key: ['expense','paymentMethod'].join('.'), value: expense.paymentMethod }" v-model="expense.paymentMethod" :disabled="formDisabled || saving"><option v-for="value in configuredOptions.paymentMethods" :key="value" :value="value">{{value}}</option></select></ProcurementDisabledHint></label>
        <label class="pm-field pm-field-wide"><span>费用说明</span><ProcurementDisabledHint :disabled="formDisabled" :reason="saving ? '正在保存，请稍候再操作。' : readOnlyReason(state)"><textarea v-validation-field="{ key: ['expense','note'].join('.'), value: expense.note }" :disabled="formDisabled" v-model="expense.note" rows="2" /></ProcurementDisabledHint></label>
      </div>
      <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button pm-primary" :disabled="!writable || saving" @click="submitExpense">登记并归集费用</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!writable || saving" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="pm-button" :disabled="!writable || saving" @click="run(node.expenseConfirmed ? 'reopenExpenseRegistration' : 'confirmExpenseRegistration', { taskId: task.id, confirmed: !node.expenseConfirmed })">{{ node.expenseConfirmed ? '重新登记' : '完成登记' }}</button></ProcurementDisabledHint>
    </div></template>

    <template v-else-if="kind === 'archive'"><div v-form-validation="{ gate: gates.saveArchive, errors: fieldErrors }" class="pm-validation-scope">
      <div class="pm-section-heading"><div><h3>归档确认</h3><p class="pm-muted">完整度检查、资料收集和归档确认。</p></div></div>
      <p v-if="archiveLocked" class="pm-muted">该任务已完成归档，归档结论和附件已锁定。</p>
      <div class="pm-checklist"><label v-for="label in archiveItems" :key="label"><ProcurementDisabledHint :disabled="!writable || saving || archiveLocked" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (archiveLocked) ? ('任务已归档，不能修改归档记录。') : ''"><input v-validation-field="{ key: ['archive','checklist'].join('.'), value: archive.checklist }" v-bind="archiveSelection.bind(label)" :checked="archive.checklist.includes(label)" type="checkbox" :disabled="!writable || saving || archiveLocked" /></ProcurementDisabledHint>{{ label }}</label></div>
      <label class="pm-field"><span>归档状态</span><ProcurementDisabledHint :disabled="!writable || saving || archiveLocked" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (archiveLocked) ? ('任务已归档，不能修改归档记录。') : ''"><select v-validation-field="{ key: ['archive','status'].join('.'), value: archive.status }" v-model="archive.status" :disabled="!writable || saving || archiveLocked"><option value="processing">处理中</option><option value="completed">已归档</option></select></ProcurementDisabledHint></label>
      <label class="pm-field pm-field-wide"><span>归档结论</span><ProcurementDisabledHint :disabled="!writable || saving || archiveLocked" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (archiveLocked) ? ('任务已归档，不能修改归档记录。') : ''"><textarea v-validation-field="{ key: ['archive','conclusion'].join('.'), value: archive.conclusion }" v-model="archive.conclusion" rows="3" :disabled="!writable || saving || archiveLocked" placeholder="记录缺失资料、补充说明或归档结论。" /></ProcurementDisabledHint></label>
      <label class="pm-field pm-field-wide"><span>归档附件</span><ProcurementDisabledHint :disabled="!writable || saving || archiveLocked" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (archiveLocked) ? ('任务已归档，不能修改归档记录。') : ''"><AttachmentUploadButton><input type="file" aria-label="归档附件" multiple :disabled="!writable || saving || archiveLocked" @change="chooseArchiveFiles" /></AttachmentUploadButton></ProcurementDisabledHint><small v-if="archiveFiles.length" class="pm-muted">已选择 {{ archiveFiles.length }} 个文件</small></label>
      <ProcurementDisabledHint :disabled="!writable || saving || archiveLocked || node.noExternalPurchase" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (archiveLocked) ? ('任务已归档，不能修改归档记录。') : (node.noExternalPurchase) ? ('该任务已确认无外部采购，无需归集外部采购单据。') : ''"><button type="button" class="pm-button" :disabled="!writable || saving || archiveLocked || node.noExternalPurchase" @click="run('confirmNoExternalPurchase', { taskId: task.id, confirmed: true })">{{ node.noExternalPurchase ? '已确认无外部采购' : '确认无外部采购' }}</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="!writable || saving || archiveLocked" :reason="(!writable) ? (readOnlyReason(state)) : (saving) ? ('正在保存，请稍候再操作。') : (archiveLocked) ? ('任务已归档，不能修改归档记录。') : ''"><button data-validation-submit type="button" class="pm-button pm-primary" :disabled="!writable || saving || archiveLocked" @click="saveArchive">{{ archive.status === 'completed' ? '确认归档' : '保存归档检查' }}</button></ProcurementDisabledHint>
    </div></template>

    <template v-if="node.tables?.length">
      <section v-for="item in node.tables" :key="item.id" class="pm-business-table"><div class="pm-section-heading"><h4>{{ item.label }}</h4><span class="pm-muted">{{ item.rows?.length || 0 }} 条</span></div><DataTable :rows="item.rows || []" :columns="columns(item)" :label="item.label" empty-text="暂无记录，等待真实接口回传" /></section>
    </template>
  </section>

</div>
</template>
