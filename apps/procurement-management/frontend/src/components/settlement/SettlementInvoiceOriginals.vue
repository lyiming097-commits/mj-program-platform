<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import AttachmentUploadButton from '../procurement/AttachmentUploadButton.vue';
import { ref } from 'vue';
import TaskFlowInvoicePreview from '../procurement/TaskFlowInvoicePreview.vue';
import { money, purposeLabels } from '../../domain/settlement-presentation.js';

defineProps({ invoice: Object });
const emit = defineEmits(['files']);
const files = ref([]);
function selectFiles(event) {
  files.value = [...event.target.files];
  emit('files', files.value);
}
</script>

<template>
  <p class="pm-muted pm-field-wide">发票已用于付款，票面信息和关联关系已锁定；可补充原件，保存后需重新核验。</p>
  <dl class="pm-fields-grid pm-field-wide">
    <div><dt>实际开票方</dt><dd>{{ invoice.issuerName }}</dd></div>
    <div><dt>发票号码</dt><dd>{{ invoice.invoiceNumber }}</dd></div>
    <div><dt>开票日期</dt><dd>{{ invoice.invoiceDate }}</dd></div>
    <div><dt>发票类型</dt><dd>{{ invoice.invoiceType }}</dd></div>
    <div><dt>用途</dt><dd>{{ purposeLabels[invoice.purpose] }}</dd></div>
    <div><dt>价税合计</dt><dd>{{ money(invoice.totalAmount) }}</dd></div>
    <div><dt>税率 / 税额</dt><dd>{{ formatDecimal(invoice.taxRate || 0) }}% · {{ money(invoice.taxAmount) }}</dd></div>
    <div><dt>备注</dt><dd>{{ invoice.note || '—' }}</dd></div>
  </dl>
  <section class="pm-field-wide">
    <h3>关联采购单 / 辅费</h3>
    <p v-for="link in invoice.allocations" :key="link.id">{{ link.purchaseNumber || link.expenseNumber }} · {{ money(link.amount) }}</p>
    <p v-if="!invoice.allocations?.length" class="pm-muted">尚未关联。</p>
  </section>
  <label class="pm-field pm-field-wide">发票原件
    <AttachmentUploadButton><input v-validation-field="{ key: 'files', value: files, required: true, choice: true, label: '需要补充的发票原件' , message: '请选择需要补充的发票原件。' }" aria-label="发票原件" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp" @change="selectFiles" /></AttachmentUploadButton>
    <small>补充上传将保留已有原件和财务核验记录。</small>
  </label>
  <TaskFlowInvoicePreview :files="files" />
</template>
