<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { outsourcingStatus,completedOutsourcing } from '../../domain/outsourcing.js';
defineProps({ purchase: Object });
</script>
<template>
 <section class="pm-info-section"><h3>委外加工进度</h3><dl class="pm-fields-grid"><div v-for="[label,value] in [['执行状态',outsourcingStatus(purchase)],['委外数量',purchase.quantity+' '+purchase.unit],['加工完成数量',completedOutsourcing(purchase)+' '+purchase.unit],['剩余数量',Math.max(0,purchase.quantity-completedOutsourcing(purchase))+' '+purchase.unit],['下发日期',purchase.orderDate],['完成日期',purchase.outsourcingProgress?.completedAt],['采购人员',purchase.buyer],['审批人',purchase.approver]]" :key="label"><dt>{{label}}</dt><dd>{{value||'—'}}</dd></div></dl><p v-if="purchase.approvalNote">审批备注：{{purchase.approvalNote}}</p></section>
 <section class="pm-info-section"><h3>委外加工记录</h3><ol v-if="purchase.outsourcingProgress?.records?.length" class="pm-activity"><li v-for="record in purchase.outsourcingProgress.records" :key="record.id"><strong>{{ formatDecimal(record.quantity) }} {{purchase.unit}} · {{record.note||record.conclusion}}</strong><small>{{record.time}} · {{record.by}}</small></li></ol><p v-else class="pm-muted">暂无加工完成记录</p></section>
</template>
