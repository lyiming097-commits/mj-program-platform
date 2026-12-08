<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import DataTable from '../procurement/DataTable.vue';
import SettlementRequestActions from './SettlementRequestActions.vue';
import {money,label,purchaseColumns,requestColumns,purposeLabels} from '../../domain/settlement-presentation.js';
defineProps({purchases:Array,requests:Array,section:String,finance:Boolean,canApprove:Boolean,manager:Boolean,writable:Boolean,userId:String,people:Array,loading:Boolean});
const emit=defineEmits(['detail','edit']);
const person=(id,people)=>people.find(row=>row.userId===id)?.name||id||'—';
</script>
<template><template v-if="section==='orders'">
    <p class="pm-settlement-caption">未付货款包含未到付款节点的余额；当前可申请按结算约定、合格入库及申请占用计算。</p>
    <DataTable :rows="purchases" :columns="purchaseColumns" :loading="loading" label="采购单结算台账" action-label="操作" empty-text="暂无采购单">
      <template #cell="{row,column}">
        <template v-if="column.key==='number'"><strong>{{row.sourceOrderNo||'独立采购'}}</strong><button class="pm-cell-link" @click="emit('detail','purchase',row)">{{row.number}}</button></template>
        <template v-else-if="column.key==='content'"><strong>{{row.content||'—'}}</strong><small>{{row.supplierName||'未指定供应商'}} · {{person(row.buyerUserId,people)}}</small></template>
        <template v-else-if="column.key==='arrivalStatus'"><span>{{row.arrivalStatus}}</span><small>合格金额 {{money(row.qualified)}}</small></template>
        <template v-else-if="column.key==='total'">{{money(row.total)}}<small v-if="Number(row.adjustment)>0">扣减 {{money(row.adjustment)}}</small></template>
        <template v-else-if="column.key==='paid'">{{money(row.paid)}}<small>申请中 {{money(row.reserved)}}</small></template>
        <template v-else-if="column.key==='unpaid'">{{money(row.unpaid)}}</template>
        <template v-else-if="column.key==='available'"><strong class="pm-settlement-amount">{{money(row.available)}}</strong><small v-if="Number(row.retention)>0">质保金 {{money(row.retention)}}</small></template>
        <template v-else><span class="pm-settlement-badge">{{Number(row.unpaid)<=0?'已结清':'待结算'}}</span><small v-if="Number(row.refund)>0" class="pm-settlement-danger">待退款 {{money(row.refund)}}</small><small>{{row.settlementText||'按合格入库付款'}}</small></template>
      </template>
      <template #action="{row}"><div class="pm-settlement-actions"><ProcurementDisabledHint  :disabled="!writable || !row.approved || Number(row.available)<=0" reason="当前无可申请余额或采购单未审批，请核对到货、已付和申请占用。"><button class="pm-link-button" :disabled="!writable || !row.approved || Number(row.available)<=0" @click="emit('edit','payment',row)">申请付款</button></ProcurementDisabledHint><button class="pm-link-button" @click="emit('detail','purchase',row)">结算详情</button><ProcurementDisabledHint :disabled="!writable" reason="请选择可办理的具体账套后维护结算约定。"><button class="pm-link-button" :disabled="!writable" @click="emit('edit','policy',row)">结算约定</button></ProcurementDisabledHint></div></template>
    </DataTable>
  </template><DataTable v-else :rows="requests" :columns="requestColumns" :loading="loading" label="付款申请与待办" action-label="操作" empty-text="当前筛选暂无申请">
    <template #cell="{row,column}">
      <template v-if="column.key==='number'"><button class="pm-cell-link" @click="emit('detail','request',row)">{{row.number}}</button><small>{{row.purchaseNumber||row.expenseNumber||'独立款项'}} · {{purposeLabels[row.kind]}}</small></template>
      <template v-else-if="column.key==='payeeName'"><strong>{{row.payeeName}}</strong><small>{{person(row.requesterUserId,people)}}</small></template>
      <template v-else-if="column.key==='amount'">{{money(row.amount)}}</template>
      <template v-else-if="column.key==='paid'">{{money(row.paid)}}<small>剩余 {{money(row.remainingAmount)}}</small></template>
      <template v-else-if="column.key==='expectedPaymentDate'">{{row.expectedPaymentDate||'未设置'}}<small>{{row.invoiceDueDate||''}} {{row.invoiceComplete?'发票已齐':'待补票'}}</small></template>
      <template v-else><span class="pm-settlement-badge">{{label(row.status)}}</span><small class="pm-settlement-danger">{{row.returnReason}}</small></template>
    </template>
    <template #action="{row}"><div class="pm-settlement-actions">
      <SettlementRequestActions :row="row" :finance="finance" :can-approve="canApprove" :manager="manager" :writable="writable" :user-id="userId" @edit="(...args)=>emit('edit',...args)"/>
      <button class="pm-link-button" @click="emit('detail','request',row)">处理记录</button>
    </div></template>
  </DataTable></template>
