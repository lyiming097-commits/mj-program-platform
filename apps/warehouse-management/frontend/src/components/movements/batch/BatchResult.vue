<script setup>
import {describeQuantities} from '@/utils/quantities.js';
defineProps({records:{type:Array,default:()=>[]},sourceCount:Number,next:String,posted:Boolean});
defineEmits(['open-record']);
const items=record=>(record.lines||record.items||[]).map(line=>({...line,quantity:line.registeredQuantity??line.quantity??'0'}));
const actual=record=>(record.lines||record.items||[]).map(line=>({...line,quantity:record.purchaseOrderId&&record.workflowVersion>=2?line.acceptedQuantity??'0':line.actualQuantity??line.quantity??'0'}));
</script>
<template>
  <section class="wm-drawer-section" role="status">
    <h3>本批已提交 · {{ records.length }} 张入库单</h3>
    <p v-if="sourceCount">本批 {{ sourceCount }} 个来源／单据组</p>
    <p>登记数量：{{ describeQuantities(records.flatMap(items)) }}</p>
    <p>{{ posted?'实际记账数量':'可入库数量' }}：{{ describeQuantities(records.flatMap(actual)) }}</p>
    <p>{{ posted?'库存及流水已更新。':'本步骤尚未增加库存。' }}{{ next?`下一步：${next}`:'' }}</p>
    <p v-for="row in records" :key="row.id"><button type="button" class="wm-link-button" @click="$emit('open-record',row)">{{ row.documentNo||row.number }} · 查看{{ next?` / ${next}`:'' }}</button></p>
  </section>
</template>
