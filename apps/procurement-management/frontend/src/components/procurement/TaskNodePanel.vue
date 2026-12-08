<script setup>
import { useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { columnFilterDefinitions, rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed, reactive } from 'vue';
import TaskCloseoutPanel from './TaskCloseoutPanel.vue';
import TaskObservationPanel from './TaskObservationPanel.vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import { taskNodeDetails } from '../../domain/task-detail.js';
import { filterRows } from "../../domain/table-filters.js";
const props=defineProps({state:Object,task:Object,node:Object,productId:String});
const details=computed(()=>taskNodeDetails(props.state,props.task,props.node.id,props.productId));
const finance=computed(()=>({expense:props.task.closeout?.expenses,invoice:props.task.closeout?.invoices,payment:props.task.closeout?.payments,archive:props.task.procurementCloseout?.records})[props.node.id]||[]);
const readonly=computed(()=>!['review','pending','purchase'].includes(props.node.id));
const title=computed(()=>({purchase:'备料操作',assembly:'装配进度',quality:'到货物料与成品检验',warehouse:'物料与成品入库情况',shipping:'客户发货情况',expense:'辅费登记',invoice:'进项发票',payment:'采购付款',archive:'归档状态'})[props.node.id]||props.node.label);
const cols=values=>values.map(([key,label,width=140])=>({key,label,width}));

const tableFilters=useTableFilters({},()=>props.node?.id);
const productColumns=cols([['name','产品',210],['quantity','订单数量',110],['status','节点状态'],['percent','完成百分比',115],['arrival','物料到货'],['materialQuality','物料检验'],['finishedQuality','成品检验'],['finishedInbound','成品入库'],['shipping','客户发货']]);
const materialColumns=cols([['product','产品',200],['name','物料',200],['purchaseOrderNumber','采购单',190],['arrival','到货 / 需求数量',160],['inspection','检验状态'],['stored','已入库数量',120],['warehouseNo','入库单号',200]]);
const financeColumns=cols([['id','单据编号',180],['supplier','供应商 / 收款方',220],['amount','金额'],['status','状态'],['date','日期'],['note','备注',260]]);
const recordColumns=cols([['product','产品',200],['action','事项'],['quantity','数量'],['status','结果'],['by','操作人'],['time','操作时间',180],['note','备注',260]]);
function stableRows(rows, key) { return (rows || []).map((row) => ({ ...row, id: row.id || row.number || row.invoiceNumber || row.purchaseOrderNumber || `${key}-${row.reference || row.date || row.time || row.product || row.name || JSON.stringify(row)}` })); }

const schemas = {
  products: rangeDefinitions({numbers:["quantity","percent"]}, {
    quantity:{getValue:row=>row.quantityValue},
    ...Object.fromEntries(["status","arrival","materialQuality","finishedQuality","finishedInbound","shipping"].map(key=>[key,{type:"select"}])),
  }),
  materials: rangeDefinitions({numbers:["stored"]}, {inspection:{type:"select"}}),
  finance: rangeDefinitions({dates:["date"],numbers:["amount"]}, {status:{type:"select"}}),
  records: rangeDefinitions({dates:["time"],numbers:["quantity"]}, {status:{type:"select"},by:{type:"select"}}),
};
function columnsFor(key) { return ({products:productColumns,materials:materialColumns,finance:financeColumns,records:recordColumns})[key]; }
function definitions(key, rows) {
  const columns = columnsFor(key);
  return (columnFilterDefinitions(columns, rows || [], schemas[key]));
}

function tableRows(key, rows) { const normalized = stableRows(rows, key); return filterRows(normalized, tableFilters.value[key] || {}, definitions(key, rows)); }
function updateFilter(key, event) { if (!tableFilters.value[key]) tableFilters.value[key] = reactive({}); tableFilters.value[key][event.key] = event.value; }
</script>
<template><TaskObservationPanel v-if="['quality','warehouse','shipping'].includes(node.id)" :state="state" :task="task" :node="node.id" :product-id="productId"/><TaskCloseoutPanel v-else-if="['expense','invoice','payment','archive'].includes(node.id)" :state="state" :task="task" :node="node.id"/><section v-else class="pm-info-section"><div class="pm-section-heading"><h3>{{title}}</h3><StatusBadge :value="node.status"/></div><p v-if="readonly" class="pm-muted">本节点只读，显示关联单据及业务回传。</p><dl class="pm-fields-grid"><div><dt>完成进度</dt><dd>{{node.percent}}%</dd></div><div><dt>节点计划</dt><dd>{{node.plannedStart||'未定'}} 至 {{node.deadline||'未定'}}</dd></div><div><dt>完成日期</dt><dd>{{node.date||'待回传'}}</dd></div><div><dt>交期状态</dt><dd>{{node.timingLabel}}</dd></div></dl>
 <DataTable :rows="tableRows('products',details.products)" :columns="productColumns" :label="`${node.label}产品状态`" filterable :filters="tableFilters.products||{}" :filter-definitions="definitions('products',details.products)" @filter="updateFilter('products',$event)"><template #cell="{column,value}"><StatusBadge v-if="['status','arrival','materialQuality','finishedQuality','finishedInbound','shipping'].includes(column.key)" :value="value"/><span v-else>{{value}}{{column.key==='percent'?'%' : ''}}</span></template></DataTable>
 <template v-if="['purchase','quality','warehouse'].includes(node.id)"><h4>到货物料检验入库</h4><DataTable :rows="tableRows('materials',details.materials)" :columns="materialColumns" label="到货物料检验入库" empty-text="暂无到货物料记录" filterable :filters="tableFilters.materials||{}" :filter-definitions="definitions('materials',details.materials)" @filter="updateFilter('materials',$event)"/></template>
 <template v-if="finance.length"><h4>关联{{title}}记录</h4><DataTable :rows="tableRows('finance',finance)" :columns="financeColumns" :label="`${title}关联记录`" filterable :filters="tableFilters.finance||{}" :filter-definitions="definitions('finance',finance)" @filter="updateFilter('finance',$event)"/></template>
 <h4>节点操作记录</h4><DataTable :rows="tableRows('records',details.records)" :columns="recordColumns" :label="`${node.label}操作记录`" empty-text="暂无关联记录，等待业务回传" filterable :filters="tableFilters.records||{}" :filter-definitions="definitions('records',details.records)" @filter="updateFilter('records',$event)"/>
</section></template>
