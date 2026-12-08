<script setup>
import { useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { columnFilterDefinitions, rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed, reactive } from 'vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import { taskObservations } from '../../domain/observations.js';
import { taskFlowObservations } from '../../domain/task-flow-observations.js';
import { filterRows } from "../../domain/table-filters.js";
const props=defineProps({state:Object,task:Object,node:String,productId:String,live:Boolean});
const facts=computed(()=>props.live&&props.state.server?taskFlowObservations(props.state,props.task,props.productId):taskObservations(props.state,props.task,props.productId));
const columns=values=>values.map(([key,label,width=150])=>({key,label,width}));
const summaryColumns=computed(()=>columns(props.node==='shipping'?[['name','成品名称',210],['arrival','物料到货'],['materialQuality','物料质量'],['finishedInbound','成品入库'],['finishedQuality','成品质量'],['shipping','客户发货']]:[['name','产品',210],['arrival','物料到货'],['materialQuality','物料检验'],['materialStorage','物料入库'],['finishedQuality','成品检验'],['finishedInbound','成品入库']]));
const qualityMaterialColumns=columns([['name','物料 / 采购单',240],['supplier','采购单位',200],['arrival','到货 / 采购数量',180],['qualityLabel','质量结论'],['affectedText','异常 / 损坏数量'],['note','异常说明',260]]);
const inspectionColumns=columns([['product','成品',210],['quantity','检验数量'],['conclusion','检验结论'],['note','问题说明',260],['byTime','登记人 / 时间',230]]);
const warehouseMaterialColumns=columns([['product','产品 / 物料',250],['purchaseOrderNumber','采购单',200],['arrival','到货 / 需求数量',180],['inspection','检验状态'],['storedText','已入库数量'],['warehouseNo','入库单号',240]]);
const inboundColumns=columns([['product','成品',210],['warehouse','入库单号 / 库位',230],['quantity','入库数量'],['quality','质量情况'],['date','登记时间',220]]);
const shipmentColumns=columns([['product','成品',210],['quantity','发货数量'],['tracking','物流公司 / 单号',240],['date','发货时间',210],['status','客户状态']]);

const tableFilters=useTableFilters({},()=>props.node);
function stableRows(rows,key){return (rows||[]).map(row=>({...row,id:row.id||row.number||row.purchaseOrderNumber||`${key}-${row.date||row.byTime||row.product||row.name||JSON.stringify(row)}`}));}

const schemas = {
  summary: Object.fromEntries(["arrival","materialQuality","materialStorage","finishedQuality","finishedInbound","shipping"].map(key=>[key,{type:"select"}])),
  "quality-materials": rangeDefinitions({numbers:["affectedText"]}, {affectedText:{getValue:row=>row.affected},qualityLabel:{type:"select"},supplier:{type:"select"}}),
  inspections: rangeDefinitions({numbers:["quantity"]}, {conclusion:{type:"select"}}),
  "warehouse-materials": rangeDefinitions({numbers:["storedText"]}, {storedText:{getValue:row=>row.stored},inspection:{type:"select"}}),
  inbound: rangeDefinitions({dates:["date"],numbers:["quantity"]}, {quantity:{getValue:row=>row.quantityValue},quality:{type:"select"}}),
  shipments: rangeDefinitions({dates:["date"],numbers:["quantity"]}, {quantity:{getValue:row=>row.quantityValue},status:{type:"select"}}),
};
function definitions(key, cols, rows) {
  return (columnFilterDefinitions(cols, rows || [], schemas[key]));
}

function tableRows(key,rows,cols){const normalized=stableRows(rows,key);return filterRows(normalized,tableFilters.value[key]||{},definitions(key,cols,rows));}
function updateFilter(key,event){if(!tableFilters.value[key])tableFilters.value[key]=reactive({});tableFilters.value[key][event.key]=event.value;}
</script>
<template>
 <section class="pm-info-section" :aria-label="({quality:'质量情况',warehouse:'物料与成品入库情况',shipping:'客户发货情况'})[node]">
  <div class="pm-section-heading"><h3>{{({quality:'质量情况',warehouse:'物料与成品入库情况',shipping:'客户发货情况'})[node]}}</h3><StatusBadge value="只读"/></div>
  <DataTable :rows="tableRows('summary',facts.summary,summaryColumns)" :columns="summaryColumns" label="产品回传状态" :filterable="!live" :filters="tableFilters.summary||{}" :filter-definitions="definitions('summary',summaryColumns,facts.summary)" @filter="updateFilter('summary',$event)"><template #cell="{column,value}"><span v-if="column.key==='name'">{{value}}</span><StatusBadge v-else :value="value"/></template></DataTable>
  <template v-if="node==='quality'">
   <h4>采购物料质量</h4><DataTable :rows="tableRows('quality-materials',facts.materials,qualityMaterialColumns)" :columns="qualityMaterialColumns" label="采购物料质量" empty-text="暂无记录" simple-empty :filterable="!live" :filters="tableFilters['quality-materials']||{}" :filter-definitions="definitions('quality-materials',qualityMaterialColumns,facts.materials)" @filter="updateFilter('quality-materials',$event)"><template #cell="{row,column,value}"><div v-if="column.key==='name'" class="pm-cell-stack"><strong>{{value}}</strong><small>{{row.purchaseOrderNumber}}</small></div><StatusBadge v-else-if="column.key==='qualityLabel'" :value="value"/><span v-else>{{value}}</span></template></DataTable>
   <h4>成品检验记录</h4><DataTable :rows="tableRows('inspections',facts.inspections,inspectionColumns)" :columns="inspectionColumns" label="成品检验记录" empty-text="暂无记录" simple-empty :filterable="!live" :filters="tableFilters.inspections||{}" :filter-definitions="definitions('inspections',inspectionColumns,facts.inspections)" @filter="updateFilter('inspections',$event)"/>
  </template>
  <template v-else-if="node==='warehouse'">
   <h4>到货物料检验入库</h4><DataTable :rows="tableRows('warehouse-materials',facts.materials,warehouseMaterialColumns)" :columns="warehouseMaterialColumns" label="到货物料检验入库" empty-text="暂无记录" simple-empty :filterable="!live" :filters="tableFilters['warehouse-materials']||{}" :filter-definitions="definitions('warehouse-materials',warehouseMaterialColumns,facts.materials)" @filter="updateFilter('warehouse-materials',$event)"><template #cell="{row,column,value}"><div v-if="column.key==='product'" class="pm-cell-stack"><strong>{{value}}</strong><small>{{row.name}}</small></div><StatusBadge v-else-if="column.key==='inspection'" :value="value"/><span v-else>{{column.key==='purchaseOrderNumber'?(value||'尚未下推'):value}}</span></template></DataTable>
   <h4>成品入库记录</h4><DataTable :rows="tableRows('inbound',facts.inbound,inboundColumns)" :columns="inboundColumns" label="成品入库记录" empty-text="暂无记录" simple-empty :filterable="!live" :filters="tableFilters.inbound||{}" :filter-definitions="definitions('inbound',inboundColumns,facts.inbound)" @filter="updateFilter('inbound',$event)"/>
  </template>
  <template v-else><h4>客户发货记录</h4><DataTable :rows="tableRows('shipments',facts.shipments,shipmentColumns)" :columns="shipmentColumns" label="客户发货记录" empty-text="暂无记录" simple-empty :filterable="!live" :filters="tableFilters.shipments||{}" :filter-definitions="definitions('shipments',shipmentColumns,facts.shipments)" @filter="updateFilter('shipments',$event)"/></template>
 </section>
</template>
