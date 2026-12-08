<script setup>
import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed, ref } from "vue";
import DataTable from './DataTable.vue';
import SalesSourceEvidence from './SalesSourceEvidence.vue';
import { filterRows, uniqueFilterOptions } from '../../domain/table-filters.js';
import { API } from '../../data/server/common.js';
import { isDirectPurchase, executionModeLabel } from '../../domain/direct-purchase.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
const props=defineProps({task:Object});

const original=ref(false);
const source=computed(()=>props.task.source||{});
const direct=computed(()=>isDirectPurchase(props.task));
const attachment=computed(()=>source.value.attachments?.[0]||null);
const originalUrl=computed(()=>attachment.value?`${API}/attachments/${attachment.value.id}?inline=1`:'');
const downloadUrl=computed(()=>attachment.value?`${API}/attachments/${attachment.value.id}`:'');
const isPdf=computed(()=>attachment.value?.contentType==='application/pdf');
const isImage=computed(()=>['image/jpeg','image/png'].includes(attachment.value?.contentType));
const metadata=computed(()=>props.task.sourceType!=='销售任务单'?[
 ['需求类型',executionModeLabel(props.task.executionMode)],['需求名称',props.task.name],['需求单号',source.value.number||props.task.id],
 ['申请人',props.task.requester],['需求部门',props.task.department],['期望到货日期',props.task.due],
]:[['客户名称',props.task.customer],['合同',source.value.contract],['包装方式',source.value.packaging],['订单类型',source.value.orderType],['日期',source.value.date],['项目名称',source.value.project||props.task.name],['业务员',source.value.sales||props.task.sales],['质保期',source.value.warranty],['任务单号',source.value.number||props.task.id],['制单',source.value.maker]]);
const columns=computed(()=>(direct.value?[
 ['code','物料编码',150],['name','辅料名称',220],['model','规格型号',160],['brand','品牌',110],
 ['unit','单位',75],['quantity','数量',85],['due','期望到货日期',130],['price','预估单价',100],['requirement','备注',220],
]:[['code','产品代码',150],['nature','物料属性',95],['name','产品名称',220],['model','规格型号',200],['unit','单位',75],['quantity','数量',85],['due','纳期',120],['type','类型',85],['installation','发货方式',100],['label','标签内容',150],['brand','品牌型号',110],['customization','定制内容',300]]).map(([key,label,width])=>({key,label,width})).concat(props.task.sourceType==='内部需求单'?[{key:'executionLabel',label:'办理类型',width:120}]:[]));
const rows=computed(()=>props.task.products.map(p=>{const item=source.value.items?.find(i=>i.id===p.id)||{};return {...item,...p,executionLabel:p.executionMode==='direct_purchase'?'直接采购':'产品执行',id:p.id||p.code||`${p.name||'product'}-${p.model||''}`,nature:p.category||item.nature,customization:p.customizationContent||p.requirement||item.customization,type:p.salesType|| (p.custom?'定制':'标准'),installation:p.shippingMethod||item.installation,label:p.labelContent||item.label};}));
const filters=useTableFilters({code:'',name:'',model:'',type:''});
const filteredRows=computed(()=>filterRows(rows.value,filters.value,filterDefinitions.value));
const filterDefinitions=useTableFilterDefinitions(()=>({code:{type:'text',placeholder:'产品代码'},name:{type:'text',placeholder:'产品名称'},model:{type:'text',placeholder:'规格型号'},type:{type:'select',options:uniqueFilterOptions(rows.value,'type'),placeholder:'类型'}}), () => rangeDefinitions({dates:["due"],numbers:["quantity"]},Object.fromEntries(["nature","unit","installation"].map(key=>[key,{type:"select",options:uniqueFilterOptions(rows.value,key)}]))));
function updateFilter(event){filters.value[event.key]=event.value;}
</script>
<template><section class="pm-info-section pm-source-sheet" aria-label="来源任务单"><div v-if="attachment||source.original" class="pm-segmented" role="tablist" aria-label="单据视图"><button type="button" role="tab" :aria-selected="!original" :class="{active:!original}" @click="original=false">任务单</button><button type="button" role="tab" :aria-selected="original" :class="{active:original}" @click="original=true">原始单据</button></div><template v-if="!original"><h3>{{source.title||task.sourceType||'销售任务单'}}</h3><dl class="pm-fields-grid"><div v-for="[label,value] in metadata" :key="label"><dt>{{label}}</dt><dd>{{value||'未注明'}}</dd></div></dl><h4>{{source.type==='internal'?'需求内容':'生产内容'}}</h4><DataTable :rows="filteredRows" :columns="columns" label="来源任务单产品" filterable :filters="filters" :filter-definitions="filterDefinitions" @filter="updateFilter"><template #cell="{column,value}">{{column.key==='quantity'?formatDecimal(value):value??'—'}}</template></DataTable><p class="pm-detail-note">其他说明：{{task.note||source.note||'无'}}</p><SalesSourceEvidence  :recognition="source.recognition" :supplements="source.supplements" :lines="source.evidenceLines" :original-url="originalUrl" /></template><section v-else class="pm-source-original" aria-label="原始销售任务单"><template v-if="attachment"><header><strong>{{attachment.filename}}</strong><a :href="downloadUrl">下载原件</a></header><img v-if="isImage" :src="originalUrl" :alt="attachment.filename"/><iframe v-else-if="isPdf" :src="originalUrl" :title="attachment.filename"/><p v-else>原件格式暂不支持在线预览，请下载查看。</p></template><img v-else class="pm-source-reference" :src="'/procurement-management/assets/sales-task-reference.png'" alt="销售任务单原始单据"/></section></section></template>

<style scoped>
.pm-source-original {
  min-width: 0;
}

.pm-source-original > header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 10px;
  overflow-wrap: anywhere;
}

.pm-source-original img, .pm-source-original iframe {
  display: block;
  width: 100%;
  max-width: 100%;
  border: 0;
}

.pm-source-original img {
  height: auto;
}

.pm-source-original iframe {
  min-height: min(72vh, 760px);
}

</style>
