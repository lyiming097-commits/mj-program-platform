<script setup>
import AttachmentUploadButton from '../procurement/AttachmentUploadButton.vue';
import { subtractMoney } from '../../domain/money.js';
import TaskFlowInvoicePreview from '../procurement/TaskFlowInvoicePreview.vue';
import { money } from '../../domain/settlement-presentation.js';
defineProps({ form: Object, draft: Object, files: Array, people: Array, part: String });
const emit = defineEmits(['files']);
</script>

<template>
  <section v-if="part === 'summary'" class="pm-info-section pm-field-wide">
    <h3>付款来源与金额</h3>
    <dl class="pm-fields-grid">
      <div><dt>{{ form.target.expense ? '辅费编号' : '采购订单编号' }}</dt><dd>{{ form.target.number }}</dd></div>
      <div v-if="form.target.sourceOrderNo"><dt>来源订单</dt><dd>{{ form.target.sourceOrderNo }}</dd></div>
      <div v-if="form.target.sourceCustomer"><dt>客户</dt><dd>{{ form.target.sourceCustomer }}</dd></div>
      <div v-if="form.target.content"><dt>采购内容</dt><dd>{{ form.target.content }}</dd></div>
      <div v-if="form.target.buyerUserId"><dt>采购人员</dt><dd>{{ people.find(row => row.userId === form.target.buyerUserId)?.name || form.target.buyerUserId }}</dd></div>
      <div><dt>已支付 / 申请中</dt><dd>{{ money(form.target.paid) }} / {{ money(form.target.reserved) }}</dd></div>
      <div><dt>未付 / 当前可申请</dt><dd>{{ money(form.target.unpaid ?? subtractMoney(form.target.amount,form.target.paid)) }} / {{ money(form.target.available) }}</dd></div>
    </dl>
  </section>
  <template v-else>
  <label class="pm-field pm-field-wide">采购订单 / 其他单据附件
    <AttachmentUploadButton><input v-validation-field="{ key: 'files', value: files, label: '付款依据附件' }" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.doc,.docx,.xls,.xlsx" aria-label="付款依据附件"
      @change="emit('files', [...$event.target.files])" /></AttachmentUploadButton>
    <small>采购订单自动关联；发票从发票库选择。附件随申请保存供财务核对。</small>
  </label>
  <TaskFlowInvoicePreview :files="files" />
  </template>
</template>
