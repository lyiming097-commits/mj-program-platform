<script setup>
import { useListRangeSelection } from '../../../composables/useListRangeSelection.js';
import { formatDecimal } from '../../../domain/stock-quantity.js';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import Control from '../../procurement/ProcurementFilterControl.vue';
import { money } from '../../../domain/settlement-v3.js';
const props=defineProps({ws:Object,ledgerId:String,modelValue:Array,disabled:Boolean,taskId:String});
const emit=defineEmits(['update:modelValue']);
const search=ref(''),businessType=ref('all'),rows=ref([]),page=ref(1),pages=ref(1),total=ref(0),loading=ref(false),error=ref('');
const taskOnly=ref(Boolean(props.taskId));
const chosen=computed(()=>new Set((props.modelValue||[]).map(x=>x.key||`${x.purchaseOrderId}:${x.taskProductId}`)));
const all=computed(()=>rows.value.length>0&&rows.value.every(x=>chosen.value.has(x.key)));
const selectedDocuments=computed(()=>new Set((props.modelValue||[]).map(x=>x.purchaseOrderId)).size);
let serial=0,disposed=false,timer;
async function load(target=1){const sequence=++serial,identity=props.ws.identity,ledger=props.ledgerId;if(!ledger)return;loading.value=true;error.value='';try{const result=await props.ws.gateway.get('expense-business-products',{ledgerId:ledger,...(taskOnly.value&&props.taskId?{taskId:props.taskId}:{}),search:search.value,businessType:businessType.value,page:target,pageSize:20});if(disposed||sequence!==serial||identity!==props.ws.identity||ledger!==props.ledgerId)return;rows.value=result.items;page.value=result.page;pages.value=result.totalPages;total.value=result.total;}catch(cause){if(!disposed&&sequence===serial)error.value=cause.message;}finally{if(!disposed&&sequence===serial)loading.value=false;}}
function applySelection(changes) {
  const selected = new Map((props.modelValue || []).map(row => [row.key || `${row.purchaseOrderId}:${row.taskProductId}`, row]));
  for (const { row, checked } of changes) checked ? selected.set(row.key, row) : selected.delete(row.key);
  emit('update:modelValue', [...selected.values()]);
}
function selectPage(checked) {
  selection.reset();
  applySelection(rows.value.map(row => ({ row, checked })));
}
watch(()=>[props.ledgerId,props.taskId,businessType.value,taskOnly.value],()=>{rows.value=[];void load();},{immediate:true});
watch(search,()=>{clearTimeout(timer);timer=setTimeout(()=>load(),200);});
onBeforeUnmount(()=>{disposed=true;serial++;clearTimeout(timer);});
const selection = useListRangeSelection(() => rows.value, {
  key: row => row.key,
  selected: row => chosen.value.has(row.key),
  eligible: () => !props.disabled && !loading.value,
  scope: () => [props.ws.identity, props.ledgerId, props.taskId, page.value, search.value, loading.value],
  apply: applySelection,
});
</script>
<template>
<section class="pm-v3-expense-business" aria-label="关联业务与产品">
<h3>02 关联采购 / 委外业务与产品</h3>
<label v-if="taskId" class="pm-inline-check"><ProcurementDisabledHint :disabled="disabled" reason="正在保存或处理附件，暂不能切换来源范围。"><input v-model="taskOnly" type="checkbox" :disabled="disabled" /></ProcurementDisabledHint>仅查看当前任务来源（取消可补充同账套来源）</label>
<p class="pm-v3-hint">选择正式业务单的来源产品，可跨页保留选择；暂未关联也可保存登记。</p>
<div class="pm-v3-expense-search"><ProcurementDisabledHint :disabled="disabled" reason="正在读取来源产品，或已到分页边界；请先选择有效业务账套。"><input v-model="search" aria-label="搜索业务产品" placeholder="搜索订单编号、合同号、产品名称 / 编码" :disabled="disabled" /></ProcurementDisabledHint><Control v-model="businessType" type="select" :clearable="false" :options="[{value:'all',label:'全部业务'},{value:'purchase',label:'采购订单'},{value:'outsource',label:'委外订单'}]" aria-label="业务类型" :disabled="disabled" /></div>
<p v-if="error" class="pm-settlement-error" role="alert">{{error}} <button class="pm-link-button" type="button" @click="load(page)">重试</button></p>
<div class="pm-v3-product-picker" :aria-busy="loading">
<label v-for="row in rows" :key="row.key" class="pm-v3-product-option" :class="{selected:chosen.has(row.key)}"><ProcurementDisabledHint :disabled="disabled||loading" reason="正在读取来源产品，或已到分页边界；请先选择有效业务账套。"><input type="checkbox" :checked="chosen.has(row.key)" :aria-label="`选择 ${row.businessNumber} ${row.itemName}`" :disabled="disabled||loading" v-bind="selection.bind(row)" /></ProcurementDisabledHint><span><strong>{{row.businessNumber}} <span class="pm-badge">{{row.businessType==='outsource'?'委外订单':'采购订单'}}</span></strong><small>{{row.itemName}} · 产品编码：{{row.itemCode||'待补充'}}</small><small>来源任务：{{row.taskNumber}}<template v-if="row.contractNumber"> · 合同：{{row.contractNumber}}</template></small><small>{{row.specification||'规格待补充'}}</small></span><span class="pm-v3-product-value"><strong>¥{{money(row.goodsAmount)}}</strong><small>{{ formatDecimal(row.quantity) }} {{row.unit}}</small></span></label>
<p v-if="!rows.length" class="pm-empty">{{loading?'正在读取来源产品…':'暂无匹配的来源产品，请核对采购 / 委外单的正式来源关联。'}}</p>
</div>
<div class="pm-v3-product-picker-footer"><label class="pm-inline-check"><ProcurementDisabledHint :disabled="disabled||loading||!rows.length" reason="正在读取来源产品，或已到分页边界；请先选择有效业务账套。"><input type="checkbox" :checked="all" :disabled="disabled||loading||!rows.length" @change="selectPage($event.target.checked)" /></ProcurementDisabledHint>全选当前结果（本页）</label><span>已选 {{selectedDocuments}} 张业务单 · {{modelValue?.length||0}} 条产品明细</span></div>
<div class="pm-v3-product-picker-footer"><span>共 {{total}} 条</span><div><ProcurementDisabledHint :disabled="loading||page<=1" reason="正在读取来源产品，或已到分页边界；请先选择有效业务账套。"><button type="button" class="pm-link-button" :disabled="loading||page<=1" @click="load(page-1)">上一页</button></ProcurementDisabledHint><span>{{page}} / {{pages}}</span><ProcurementDisabledHint :disabled="loading||page>=pages" reason="正在读取来源产品，或已到分页边界；请先选择有效业务账套。"><button type="button" class="pm-link-button" :disabled="loading||page>=pages" @click="load(page+1)">下一页</button></ProcurementDisabledHint></div></div>
</section>
</template>
