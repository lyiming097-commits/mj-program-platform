<script setup>
import { formatMoney } from '../../domain/money.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import { ref, watch } from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { apiGet } from '../../api.js';
const props=defineProps({orderId:String,suspended:Boolean});
const emit=defineEmits(['close','history','purchase']);
const order=ref(null),error=ref('');let sequence=0;
const status=value=>({draft:'草稿',returned:'已退回',pending:'待审批',approved:'已批准',ordered:'已下单',merged:'已合并',invalidated:'已失效'})[value]||value;
const headerFields=[['signedDate','签订日期'],['deliveryAddress','交货地址'],['buyerContact','需方联系人'],['settlementTerms','付款条款'],['deliveryTerms','运输条款'],['qualityTerms','质量要求'],['buyerAgent','需方经办人'],['buyerApproval','需方批准'],['supplierAgent','供方经办人']];
watch(()=>props.orderId,async id=>{const current=++sequence;order.value=null;error.value='';try{const item=(await apiGet(`/api/procurement-management/purchases/${id}`)).item;if(current===sequence)order.value=item;}catch(cause){if(current===sequence)error.value=cause.message;}},{immediate:true});
async function successor(){try{const item=(await apiGet(`/api/procurement-management/purchases/${order.value.mergedInto.id}`)).item;if(item.status==='merged')emit('history',item.id);else emit('purchase',item.lines[0]?.id);}catch(cause){error.value=cause.message;}}
</script>
<template>
<PlatformDetailDrawer open :suspended="suspended" labelled-by="purchase-history-title" @close="emit('close')"><header class="pm-drawer-header"><h2 id="purchase-history-title">采购单历史 · {{order?.number||'读取中'}}</h2><button class="pm-button" @click="emit('close')">关闭</button></header><div class="pm-drawer-body"><p v-if="error" class="pm-error" role="alert">{{error}}</p><template v-if="order"><p>状态：{{status(order.status)}}</p><button v-if="order.mergedInto" class="pm-link" @click="successor">查看后续采购单 {{order.mergedInto.number}}</button><div class="pm-history-lines"><table><thead><tr><th>物料</th><th>数量 / 单价</th><th>交期 / 备注</th></tr></thead><tbody><tr v-for="line in order.lines" :key="line.id"><td>{{line.itemName}}<small>{{line.itemCode}}</small></td><td>{{ formatDecimal(line.quantity) }} {{line.unit}} / {{ formatMoney(line.unitPrice) }}</td><td>{{line.requiredDate||'未填写'}}<small>{{line.note}}</small></td></tr></tbody></table></div><h3>合并前合同版本</h3><p v-if="!order.contracts.length" class="pm-muted">尚未生成合同版本</p><details v-for="contract in order.contracts" :key="contract.id"><summary>版本 {{contract.versionNo}} · ¥ {{ formatMoney(contract.totalAmount) }}</summary><dl><div v-for="[key,label] in headerFields" :key="key"><dt>{{label}}</dt><dd>{{contract.headerSnapshot.header?.[key]||'未填写'}}</dd></div></dl></details><h3>审批历史</h3><p v-if="!order.reviews.length" class="pm-muted">无审批记录</p><p v-for="review in order.reviews" :key="review.id">第 {{review.roundNo}} 轮 · {{status(review.status)}} · {{review.reason}}</p></template></div></PlatformDetailDrawer>
</template>
<style scoped>
.pm-history-lines{overflow:auto}table{border-collapse:collapse;width:100%;min-width:420px;font-size:12px}th, td{padding:8px;border-bottom:1px solid #e2e8f0;text-align:left}small{display:block;color:#64748b}dl{display:grid;gap:8px;font-size:12px}dt{color:#64748b}dd{margin:3px 0;overflow-wrap:anywhere}
</style>
