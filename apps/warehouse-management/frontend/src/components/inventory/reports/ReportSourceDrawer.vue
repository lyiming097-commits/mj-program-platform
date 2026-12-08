<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { X } from '@lucide/vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import WarehouseDetailDrawer from '@/components/common/WarehouseDetailDrawer.vue';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
import WarehouseLoadingState from '@/components/common/WarehouseLoadingState.vue';
import WarehouseTime from '@/components/common/WarehouseTime.vue';

const props=defineProps({kind:{type:String,required:true},id:{type:String,required:true}});
const emit=defineEmits(['close']);
const {state,queries}=useWarehouseStore();
const record=ref(null),error=ref(''),loading=ref(false);
let ticket=0;
const title=computed(()=>props.kind==='adjustment'?'库存调整原单':'期初导入原单');
const columns=computed(()=>[
  ['materialCode','物料代码'],['materialName','物料名称'],['specification','规格型号'],['unit','基本单位'],
  ['warehouseName','仓库'],['locationCode','库位'],['batchNo','批次'],
  ...(props.kind==='adjustment'?[['quantityBefore','调整前数量'],['quantityDelta','调整数量'],['quantityAfter','调整后数量']]:[['onHandQuantity','期初数量'],['lockedQuantity','锁定数量']]),
  ['unitCost','库存单价'],
]);
const headers=computed(()=>record.value ? [
  ['公司',record.value.companyName],['单据号／文件',record.value.documentNo || record.value.fileName],
  ['业务日期',record.value.adjustmentDate || record.value.balanceAsOfDate],['状态',record.value.status],
  ['制单／导入人',record.value.createdByName || record.value.importedByName],
  ['会计年度',record.value.fiscalYear],['会计期间',record.value.fiscalPeriod],['原因',record.value.reason],
] : []);
const display=value=>value===null || value===undefined || value===''?'未提供':value;
async function load(){
  const current=++ticket; loading.value=true;error.value='';record.value=null;
  try {const value=await queries.reportSource(props.kind,props.id);if(current===ticket)record.value=value;}
  catch(failure){if(current===ticket)error.value=failure.message || '原单读取失败';}
  finally{if(current===ticket)loading.value=false;}
}
watch(()=>[props.kind,props.id,state.meta.companyId],load,{immediate:true});
onBeforeUnmount(()=>{ticket++;});
</script>

<template>
  <WarehouseDetailDrawer open labelled-by="wm-report-source-title" @close="emit('close')">
    <header class="wm-drawer-header"><div><h2 id="wm-report-source-title">{{title}}</h2><p>只读追溯，不修改库存事实</p></div><button type="button" class="wm-icon-button" aria-label="关闭报表原单" @click="emit('close')"><X class="h-4 w-4" /></button></header>
    <div class="wm-drawer-body">
      <WarehouseLoadingState :active="loading" variant="inline" label="正在读取原单…" :request-key="ticket" />
      <p v-if="error" role="alert" class="wm-form-error">{{error}} <button class="wm-link-button" type="button" @click="load">重新加载</button></p>
      <template v-if="record">
        <section class="wm-drawer-section"><h3>基本信息</h3><dl class="wm-detail-grid"><div v-for="[label,value] in headers" :key="label"><dt>{{label}}</dt><dd>{{display(value)}}</dd></div><div><dt>实际记账时间</dt><dd><WarehouseTime v-if="record.postedAt || record.importedAt" :value="record.postedAt || record.importedAt" precision="second" /><span v-else>未提供</span></dd></div></dl></section>
        <section class="wm-drawer-section"><h3>原单明细</h3><WarehouseTableScroll label="报表原单明细" min-width="1100px"><table class="wm-data-table"><thead><tr><th v-for="[key,label] in columns" :key="key">{{label}}</th></tr></thead><tbody><tr v-for="row in record.lines || record.rows || []" :key="row.id"><td v-for="[key] in columns" :key="key">{{display(key==='warehouseName' ? row[key] || record.warehouseName : row[key])}}</td></tr></tbody></table></WarehouseTableScroll></section>
      </template>
    </div>
    <footer class="wm-drawer-footer"><button type="button" class="wm-secondary-button" @click="emit('close')">返回报表</button></footer>
  </WarehouseDetailDrawer>
</template>
