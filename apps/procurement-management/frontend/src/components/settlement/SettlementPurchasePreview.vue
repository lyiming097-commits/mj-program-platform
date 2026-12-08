<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue';
import SettlementDrawer from './SettlementDrawer.vue';
import DataTable from '../procurement/DataTable.vue';
import { money } from '../../domain/settlement-presentation.js';

const props=defineProps({purchase:Object,gateway:Object,suspended:Boolean});
const emit=defineEmits(['close']);
const data=ref(null),loading=ref(true),error=ref('');
let active=true;
const columns=[{key:'itemCode',label:'物料编码'},{key:'itemName',label:'物料名称'},
 {key:'model',label:'规格型号'},{key:'quantity',label:'数量'},{key:'unit',label:'单位'},
 {key:'unitPrice',label:'单价'},{key:'lineAmount',label:'金额'}];
onMounted(async()=>{
 try{const result=await props.gateway.purchaseDetail(props.purchase.id);if(active)data.value=result.item;}
 catch(cause){if(active)error.value=cause.message||'采购单读取失败，请关闭后重试。';}
 finally{if(active)loading.value=false;}
});
onBeforeUnmount(()=>{active=false;});
</script>

<template>
 <SettlementDrawer title="采购单 / 物料" :subtitle="purchase.number" :layer="90" :suspended="suspended" :error="error" @close="emit('close')">
  <p v-if="loading" role="status">正在读取采购单及物料…</p>
  <template v-else-if="data">
   <section class="pm-info-section"><h3>采购信息</h3><dl class="pm-fields-grid">
    <div><dt>采购单</dt><dd>{{data.summary.number}}</dd></div><div><dt>供应商</dt><dd>{{data.summary.supplierName}}</dd></div>
    <div><dt>来源订单</dt><dd>{{data.summary.sourceOrderNo||'独立采购'}}</dd></div><div><dt>到货状态</dt><dd>{{data.summary.arrivalStatus}}</dd></div>
    <div><dt>合同金额</dt><dd>{{money(data.summary.total)}}</dd></div><div><dt>剩余可关联</dt><dd>{{money(purchase.missingInvoice)}}</dd></div>
   </dl></section>
   <section class="pm-info-section"><h3>采购物料</h3><DataTable :rows="data.lines||[]" :columns="columns" label="采购物料明细" empty-text="该历史采购单暂无物料明细"/></section>
  </template>
 </SettlementDrawer>
</template>
