<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import {computed} from 'vue';
const props=defineProps({purchase:Object,taskId:String,whole:Boolean});
const outsourcing=computed(()=>props.purchase.contractKind==='outsourcing');
const emit=defineEmits(['update:whole']);
const sources=computed(()=>(props.purchase.server?.allocations||[]).filter(row=>props.whole||!props.taskId||row.taskId===props.taskId));
const line=id=>props.purchase.server.lines.find(row=>row.id===id);
</script>
<template>
 <section class="pm-info-section" aria-label="采购来源分配"><div class="pm-section-heading"><h3>{{taskId&&!whole?(outsourcing?'本订单委外物料与数量':'本订单采购物料与数量'):(outsourcing?'整张委外单来源分配':'整张采购单来源分配')}}</h3><button v-if="taskId" class="pm-button pm-small" type="button" @click="emit('update:whole',!whole)">{{whole?'仅看当前订单':'查看整张合单'}}</button></div><p class="pm-muted">任务需求优先于额外备库；同类按冻结需求日期、登记时间及来源编号分配到货。</p><details v-for="source in sources" :key="source.id"><summary>{{source.orderNumber}} · {{line(source.orderLineId)?.itemName}} · {{ formatDecimal(source.quantity) }} {{line(source.orderLineId)?.unit}} · {{source.allocationKind==='extra_stock'?'额外备库':'任务需求'}}</summary><dl class="pm-fields-grid"><div><dt>产品</dt><dd>{{source.productName}}</dd></div><div><dt>BOM 来源路径</dt><dd>{{source.sourcePath}}</dd></div><div><dt>冻结需求日期</dt><dd>{{source.sourceRequiredDate}}</dd></div><div><dt>已到货</dt><dd>{{ formatDecimal(source.receivedQuantity) }}</dd></div><div><dt>合格到货</dt><dd>{{ formatDecimal(source.qualifiedQuantity) }}</dd></div></dl></details><p v-if="!sources.length" class="pm-muted">当前范围无来源物料。</p>
 </section>
</template>
