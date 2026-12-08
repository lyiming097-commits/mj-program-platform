<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import DataTable from '../procurement/DataTable.vue';
import {money,label,invoiceColumns,expenseColumns,materialLabels,purposeLabels} from '../../domain/settlement-presentation.js';
defineProps({tab:String,invoices:Array,expenses:Array,finance:Boolean,canApprove:Boolean,writable:Boolean,loading:Boolean});
const emit=defineEmits(['detail','edit']);
</script>
<template><DataTable v-if="tab==='inputInvoice'" :rows="invoices" :columns="invoiceColumns" :loading="loading" label="进项发票台账" action-label="原件 / 操作" empty-text="暂无进项发票">
    <template #cell="{row,column}">
      <template v-if="column.key==='issuerName'"><strong>{{row.issuerName}}</strong><button class="pm-cell-link" @click="emit('detail','invoice',row)">{{row.invoiceNumber}}</button></template>
      <template v-else-if="column.key==='invoiceDate'">{{row.invoiceDate}}<small>{{row.invoiceType}}</small></template>
      <template v-else-if="column.key==='totalAmount'">{{money(row.totalAmount)}}<small>已关联 {{money(row.allocationTotal)}}</small></template>
      <template v-else-if="column.key==='purpose'">{{purposeLabels[row.purpose]}}</template>
      <template v-else-if="column.key==='allocations'"><p v-for="allocation in row.allocations" :key="allocation.id" class="pm-settlement-cell-line">{{allocation.purchaseNumber||allocation.expenseNumber}}<small>本票归属 {{money(allocation.amount)}}</small></p><span v-if="!row.allocations?.length" class="pm-muted">尚未关联</span></template>
      <template v-else-if="column.key==='materialStatus'"><span class="pm-settlement-badge">{{materialLabels[row.materialStatus]||'待确认信息'}}</span></template>
      <template v-else>{{label(row.status)}}<small v-if="row.reviews?.length">{{row.reviews.at(-1).reason}}</small></template>
    </template>
    <template #action="{row}"><div class="pm-settlement-actions">
      <ProcurementDisabledHint  :disabled="!writable || row.status==='void'" reason="当前账套只读或发票已作废，请核对当前状态。"><button class="pm-link-button" :disabled="!writable || row.status==='void'" @click="emit('edit','invoice',{},row)">{{row.usedForPayment?'补充原件':'查看 / 编辑关联'}}</button></ProcurementDisabledHint>
      <button class="pm-link-button" @click="emit('detail','invoice',row)">{{row.files?.length?`预览 / 下载（${row.files.length}）`:'待补原件'}}</button>
      <ProcurementDisabledHint v-if="canApprove&&row.status!=='void'" :disabled="!writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button  class="pm-link-button" :disabled="!writable" @click="emit('edit','review',{},row)">财务核验</button></ProcurementDisabledHint>
    </div></template>
  </DataTable><DataTable v-else :rows="expenses" :columns="expenseColumns" :loading="loading" label="采购辅助费用台账" action-label="操作" empty-text="暂无采购辅助费用">
    <template #cell="{row,column}">
      <template v-if="column.key==='number'"><strong>{{row.category}}</strong><button class="pm-cell-link" @click="emit('detail','expense',row)">{{row.number}}</button><small v-if="row.status==='void'">已作废</small></template>
      <template v-else-if="column.key==='payeeName'"><strong>{{row.payeeName}}</strong><small>服务商 / 开票方：{{row.issuerName}}</small><small v-if="row.invoiceLater">{{row.invoiceLaterApprovedAt?'先付后票已批准':'先付后票待财务确认'}} · {{row.invoiceDueDate||'未设置补票日'}}</small></template>
      <template v-else-if="column.key==='allocations'"><p v-for="allocation in row.allocations" :key="allocation.id" class="pm-settlement-cell-line">{{allocation.purchaseNumber||allocation.taskNumber}} · {{money(allocation.amount)}}</p><small>未分摊 {{money(row.unallocated)}}</small></template>
      <template v-else-if="column.key==='amount'">{{money(row.amount)}}</template>
      <template v-else-if="column.key==='paid'">{{money(row.paid)}}<small>申请中 {{money(row.reserved)}}</small></template>
      <template v-else-if="column.key==='available'"><strong class="pm-settlement-amount">{{money(row.available)}}</strong></template>
      <template v-else><span class="pm-settlement-badge">{{row.invoiceComplete?'发票齐全':'待收票 / 补原件'}}</span><small v-for="invoice in row.invoices" :key="invoice.id">{{invoice.invoiceNumber}} · {{label(invoice.status)}}</small></template>
    </template>
    <template #action="{row}"><div class="pm-settlement-actions"><ProcurementDisabledHint  :disabled="!writable||row.status==='void'" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-link-button" :disabled="!writable||row.status==='void'" @click="emit('edit','expense',{},row)">查看 / 编辑</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="!writable||row.status==='void'" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-link-button" :disabled="!writable||row.status==='void'" @click="emit('edit','expenseInvoices',row)">关联发票</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="!writable||Number(row.available)<=0||row.status==='void'" reason="当前无可申请余额或采购单未审批，请核对到货、已付和申请占用。"><button class="pm-link-button" :disabled="!writable||Number(row.available)<=0||row.status==='void'" @click="emit('edit','payment',{...row,expense:true})">申请付款</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="canApprove&&row.invoiceLater&&!row.invoiceLaterApprovedAt" :disabled="!writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button  class="pm-link-button" :disabled="!writable" @click="emit('edit','expenseApproval',{},row)">审批先付后票</button></ProcurementDisabledHint></div></template>
  </DataTable></template>
