<script setup>
defineProps({form:Object,draft:Object});
</script>
<template>
 <template v-if="form.type==='policy'">
  <label class="pm-field">付款依据<select v-validation-field="{ key: 'maturityBasis', value: draft.maturityBasis }" v-model="draft.maturityBasis" aria-label="付款依据"><option value="accepted">合格入库金额</option><option value="contract" :disabled="form.canConfirmContract===false">按合同到期金额（财务确认）</option></select><small v-if="form.canConfirmContract===false">按合同到期付款须由应用管理员或采购人员确认。</small></label>
  <label class="pm-field">货到前预付比例（%）<input v-validation-field="{ key: 'prepayPercent', value: draft.prepayPercent }" v-model="draft.prepayPercent" type="number" min="0" max="100" step="0.01" required/></label>
  <label class="pm-field">质保金比例（%）<input v-validation-field="{ key: 'retentionPercent', value: draft.retentionPercent }" v-model="draft.retentionPercent" type="number" min="0" max="100" step="0.01" required/></label>
  <label class="pm-field">质保金释放日期<input v-validation-field="{ key: 'retentionReleaseDate', value: draft.retentionReleaseDate }" v-model="draft.retentionReleaseDate" type="date"/></label>
  <label class="pm-field">合同付款到期日<input v-validation-field="{ key: 'contractDueDate', value: draft.contractDueDate }" v-model="draft.contractDueDate" type="date" :required="draft.maturityBasis==='contract'"/></label>
  <label class="pm-field pm-field-wide">约定依据 / 调整原因<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" required/></label>
  <p class="pm-muted pm-field-wide">预付与合格入库金额取较高值作为累计可付上限，再扣除质保金、退货、已付和申请占用。按合同付款须由财务确认。</p>
 </template>
 <template v-else-if="form.type==='adjustment'">
  <label class="pm-field">扣减类型<select v-validation-field="{ key: 'kind', value: draft.kind }" v-model="draft.kind" aria-label="扣减类型"><option value="return_deduction">退货扣减</option><option value="price_discount">价格折让</option><option value="agreement_credit">货款抵扣</option></select></label>
  <label class="pm-field">确认金额<input data-money="true" v-validation-field="{ key: 'amount', value: draft.amount }" v-model="draft.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" required/></label>
  <label v-if="draft.kind==='return_deduction'" class="pm-field">退货申请<select v-validation-field="{ key: 'returnRequestId', value: draft.returnRequestId }" v-model="draft.returnRequestId" aria-label="退货申请" required><option value="">请选择已完成退货</option><option v-for="row in form.target.returnCandidates" :key="row.id" :value="row.id">{{row.number}}</option></select></label>
  <label v-if="draft.kind==='agreement_credit'" class="pm-field">供应商往来抵扣凭据编号<input v-validation-field="{ key: 'agreementReceiptId', value: draft.agreementReceiptId }" v-model="draft.agreementReceiptId" required/></label>
  <label class="pm-field">依据编号<input v-validation-field="{ key: 'reference', value: draft.reference }" v-model="draft.reference" required/></label>
  <label class="pm-field">红字发票跟进日期<input v-validation-field="{ key: 'redInvoiceDueDate', value: draft.redInvoiceDueDate }" v-model="draft.redInvoiceDueDate" type="date"/></label>
  <label class="pm-field pm-field-wide">原因 / 供应商确认依据<textarea v-validation-field="{ key: 'reason', value: draft.reason }" v-model="draft.reason" required/></label>
 </template>
 <template v-else-if="form.type==='refund'">
  <label class="pm-field">到账金额<input data-money="true" v-validation-field="{ key: 'amount', value: draft.amount }" v-model="draft.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" :max="form.target.refund" required/></label>
  <label class="pm-field">到账日期<input v-validation-field="{ key: 'receivedDate', value: draft.receivedDate }" v-model="draft.receivedDate" type="date" required/></label>
  <label class="pm-field pm-field-wide">银行收款凭证<input v-validation-field="{ key: 'bankReference', value: draft.bankReference }" v-model="draft.bankReference" required/></label>
 </template>
 <label v-else-if="form.type==='red'" class="pm-field pm-field-wide">红字发票号码或折让凭据编号<input v-validation-field="{ key: 'reference', value: draft.reference }" v-model="draft.reference" required/></label>
</template>
