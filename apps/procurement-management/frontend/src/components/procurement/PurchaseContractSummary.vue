<script setup>
import { warehouseSum } from '../../data/server/warehouse-decimals.js';
import { formatDecimal as quantity } from '../../domain/stock-quantity.js';
import { computed } from 'vue';
import { Building2, CalendarDays, UserRound } from '@lucide/vue';
import { sumMoney, multiplyMoney } from '../../domain/money.js';
import { money } from '../../domain/constants.js';

const props = defineProps({ purchase: { type: Object, required: true }, taskId: String, view: { type: String, default: 'auto' } });
const orderName=computed(()=>props.purchase.contractKind==='outsourcing'?'委外单':'采购单');
const orderView=computed(()=>props.view==='order');
const contractView=computed(()=>props.view==='auto'&&Boolean(props.purchase.generated));
const sources=computed(()=>props.taskId?(props.purchase.server?.allocations||[]).filter(row=>row.taskId===props.taskId):null);
const lines = computed(() => props.purchase.server?.lines?.length
  ? props.purchase.server.lines.map(line => ({
    id: line.id, name: line.itemName, code: line.itemCode, model: line.model,
    quantity: sources.value?warehouseSum(sources.value.filter(row=>row.orderLineId===line.id).map(row=>row.quantity)):line.quantity, unit: line.unit, price: line.unitPrice, amount: sources.value?sumMoney(sources.value.filter(row=>row.orderLineId===line.id).map(row=>row.amount??multiplyMoney(row.quantity,line.unitPrice))):line.lineAmount,
    due: line.requiredDate || props.purchase.server.requiredDate, note: line.note,
  })).filter(line=>!sources.value||Number(line.quantity)>0)
  : [{ ...props.purchase, amount: props.purchase.amount }]);
const total = computed(() => sumMoney(lines.value.map(line=>line.amount)));
const fields = computed(() => [
  ['供方单位', props.purchase.supplier, Building2],
  ['需方单位', props.purchase.buyerCompany, Building2],
  ['采购负责人', props.purchase.buyer, UserRound],
  ['审批人', props.purchase.approver, UserRound],
  ['签订日期', props.purchase.date, CalendarDays],
  ['计划到货', props.purchase.server?.requiredDate || props.purchase.due, CalendarDays],
  ['交货地址', props.purchase.address, Building2],
  ['需方联系人', props.purchase.contact, UserRound],
].filter(([label])=>!orderView.value||!['审批人','签订日期','需方联系人','交货地址'].includes(label)));
function scroll(event) {
  if (event.target !== event.currentTarget || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
  event.preventDefault();
  event.currentTarget.scrollLeft += event.key === 'ArrowLeft' ? -100 : 100;
}
</script>

<template>
  <section class="pm-info-section pm-contract-overview" :aria-label="orderView?`${orderName}概览`:'合同概览'">
    <div class="pm-section-heading"><h3>{{contractView?'合同信息':`${orderName}信息`}}</h3><strong class="pm-contract-total">{{taskId?'本订单采购金额':contractView?'合同金额':`${orderName}金额`}} {{ money(total) }}</strong></div>
    <dl class="pm-fields-grid">
      <div v-for="[label, value, icon] in fields" :key="label"><dt><component :is="icon" :size="13" />{{ label }}</dt><dd>{{ value || '未注明' }}</dd></div>
    </dl>
  </section>
  <section class="pm-info-section pm-contract-lines" aria-label="采购物料明细">
    <div class="pm-section-heading"><h3>{{ purchase.contractKind === 'outsourcing' ? '加工货品明细' : '采购物料明细' }}</h3><span>{{ lines.length }} 项物料</span></div>
    <div class="pm-contract-table-scroll" role="region" :aria-label="orderView?`${orderName}物料明细`:'合同物料明细'" tabindex="0" @keydown="scroll">
      <table :aria-label="orderView?`${orderName}物料明细`:'合同物料明细'">
        <thead><tr><th scope="col">物料 / 编码</th><th scope="col">规格型号</th><th scope="col">数量</th><th scope="col">含税单价</th><th scope="col">金额</th><th scope="col">计划到货</th></tr></thead>
        <tbody><tr v-for="line in lines" :key="line.id">
          <td><strong>{{ line.name }}</strong><small>{{ line.code || '未注明' }}</small><small v-if="line.note">{{ line.note }}</small></td>
          <td>{{ line.model || '未注明' }}</td><td>{{ quantity(line.quantity) }} {{ line.unit }}</td><td>{{ money(line.price) }}</td><td>{{ money(line.amount) }}</td><td>{{ line.due || '未注明' }}</td>
        </tr></tbody>
      </table>
    </div>
  </section>
</template>
