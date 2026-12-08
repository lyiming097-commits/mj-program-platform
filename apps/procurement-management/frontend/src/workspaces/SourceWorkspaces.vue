<script setup>
import { formatDecimal } from '../domain/stock-quantity.js';
import { useTableFilterDefinitions, useTableFilters } from "../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../domain/table-filter-definitions.js";
import { computed } from 'vue';
import DataTable from '../components/procurement/DataTable.vue';
import ProcurementFilterControl from '../components/procurement/ProcurementFilterControl.vue';
import MetricStrip from '../components/procurement/MetricStrip.vue';
import StatusBadge from '../components/procurement/StatusBadge.vue';
import { sourceWorkspace } from '../domain/source-workspaces.js';
import { downloadCsv } from '../domain/progress-table.js';
import { activeFilterKeys, clearTableFilters, filterRows, uniqueFilterOptions } from '../domain/table-filters.js';
const props=defineProps({page:String,state:Object,query:String});
const emit=defineEmits(['open','query-change','bom']);
const filters=useTableFilters({},()=>props.page);
const screen=computed(()=>sourceWorkspace(props.state,props.page));
const filterDefinitions=useTableFilterDefinitions(()=>Object.fromEntries(screen.value.columns.map((column)=>[column.key,{type:['status','kit','attribute'].includes(column.key)?'select':'text',options:uniqueFilterOptions(screen.value.rows,column.key)}])), () => rangeDefinitions({dates:["targetDate"],numbers:props.page === "inventoryMerge" ? ["demand","stockA","stockB","onHand","occupied","pending","available","shortage","suggested"] : props.page === "productionTask" ? ["quantity"] : []}, {
  ...(props.page === "productionTask" ? {quantity:{getValue:row=>row.quantityValue}} : {}),
  ...Object.fromEntries(["buyer","owner","demandType","category","workshop","warehouse","next"].map(key=>[key,{type:"select",options:uniqueFilterOptions(screen.value.rows,key)}])),
}));
const scopedRows=computed(()=>screen.value.rows.filter(r=>!props.query||Object.values(r).filter(v=>typeof v==='string').join(' ').includes(props.query)));
const rows=computed(()=>filterRows(scopedRows.value,filters.value,filterDefinitions.value));
const metrics=computed(()=>screen.value.metrics.map(([label,value])=>({label,value})));
function exportRows(){downloadCsv(screen.value.columns,rows.value,screen.value.title);}
function updateFilter({key,value}){filters.value={...filters.value,[key]:value};}
function clearFilters(){filters.value=clearTableFilters(filters.value);}
defineExpose({exportRows});
function open(row){emit('open',row.taskId||row.taskIds?.[0]);}
</script>
<template>
 <section class="pm-pane pm-source-workspace" :aria-label="screen.title+'工作台'">
  <MetricStrip :items="metrics"/><div class="pm-section-heading pm-source-heading"><div><strong>{{screen.title}}</strong><p class="pm-muted">{{screen.description}}</p></div></div><p v-if="screen.hint" class="pm-inline-info">{{screen.hint}}</p>
  <div class="pm-toolbar"><ProcurementFilterControl inline type="search" :model-value="query" aria-label="搜索工作区记录" placeholder="搜索单号、名称、编码…" @update:model-value="emit('query-change',$event)"/><button v-if="activeFilterKeys(filters).length" type="button" class="pm-button" @click="clearFilters">清空表头筛选</button><button type="button" class="pm-button" @click="downloadCsv(screen.columns,rows,screen.title)">导出{{screen.title}}</button></div>
  <div class="pm-table-panel"><DataTable :columns="screen.columns" :rows="rows" :label="screen.title+'表'" :freeze="1" :action-label="page==='inventoryMerge'?'':'查看'" filterable :filters="filters" :filter-definitions="filterDefinitions" :filtered-fields="activeFilterKeys(filters)" @filter="updateFilter" @open="open"><template #cell="{row,column,value}">
   <span v-if="page==='inventoryMerge'&&column.key==='demand'">{{formatDecimal(value)}} {{row.unit}}</span>
   <span v-else-if="page==='inventoryMerge'&&column.key==='shortage'">{{value?formatDecimal(value)+' '+row.unit:'无缺料'}}</span>
   <span v-else-if="page==='inventoryMerge'&&column.key==='suggested'">{{value?formatDecimal(value)+' '+row.unit:'-'}}</span>
   <StatusBadge v-else-if="['status','kit'].includes(column.key)" :value="value"/>
   <div v-else-if="column.key==='taskText'&&page==='inventoryMerge'" class="pm-cell-stack"><button v-for="id in row.taskIds" :key="id" type="button" class="pm-cell-link" @click="emit('open',id)">{{id}}</button></div>
   <button v-else-if="['id','number','sourceNo','sourceName','taskText'].includes(column.key)" type="button" class="pm-cell-link" @click="open(row)">{{value}}</button>
   <span v-else>{{page==='inventoryMerge'&&filterDefinitions[column.key]?.type==='number-range'?formatDecimal(value):value??'—'}}</span>
  </template></DataTable><footer class="pm-table-footer">共 {{rows.length}} 条记录</footer></div>
 </section>
</template>
