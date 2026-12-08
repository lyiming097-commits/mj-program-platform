<script setup>
import { useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { columnFilterDefinitions } from "../../domain/table-filter-definitions.js";
import {computed, reactive} from 'vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import {closeoutDetail} from '../../domain/closeout.js';
import {downloadCsv} from '../../domain/progress-table.js';
import {filterRows, uniqueFilterOptions} from '../../domain/table-filters.js';
const props=defineProps({state:Object,task:Object,node:String});
const detail=computed(()=>closeoutDetail(props.state,props.task,props.node));

const tableFilters=useTableFilters({});
function rowsFor(table){const rows=(table.rows||[]).map((row)=>({...row,id:row.id||row.number||row.docNo||row.code||`${props.task?.id||'task'}-${table.title}-${JSON.stringify(row)}`})); return filterRows(rows,tableFilters.value[table.title]||{},definitionsFor(table));}
function definitionsFor(table){return columnFilterDefinitions(table.columns||[],table.rows||[]);return Object.fromEntries((table.columns||[]).map((column)=>{const select=/status|state|type|结果|状态|类型/.test(`${column.key}${column.label}`);return [column.key,select?{type:'select',options:uniqueFilterOptions(table.rows||[],column.key),placeholder:column.label}:{type:'text',placeholder:column.label}];}));}
function updateFilter(table,event){if(!tableFilters.value[table.title]) tableFilters.value[table.title]=reactive({}); tableFilters.value[table.title][event.key]=event.value;}
</script>
<template><section class="pm-info-section"><h3>{{detail.title}}</h3><p class="pm-muted">只读显示关联台账与业务回传。</p><dl class="pm-fields-grid"><div v-for="[label,value] in detail.metrics" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></div></dl><template v-if="node==='archive'"><p v-if="detail.archived">归档人：{{task.procurementCloseout?.archivedBy||'历史归档'}} · 归档时间：{{task.procurementCloseout?.archivedAt||'历史归档'}}<br/>{{task.procurementCloseout?.archiveNote}}</p><ul class="pm-document-list"><li v-for="check in detail.checks" :key="check.label"><strong>{{check.label}}</strong><span>{{check.detail}}</span><StatusBadge :value="check.done?'已完成':'待处理'"/></li></ul></template><section v-for="table in detail.tables" :key="table.title" class="pm-info-section"><div class="pm-section-heading"><h4>{{table.title}}</h4><button type="button" class="pm-button pm-small" @click="downloadCsv(table.columns,rowsFor(table),`${task.id}-${table.title}`)">导出{{table.title}}</button></div><DataTable :rows="rowsFor(table)" :columns="table.columns" :label="table.title" empty-text="暂无记录，等待关联台账回传" filterable :filters="tableFilters[table.title]||{}" :filter-definitions="definitionsFor(table)" @filter="updateFilter(table,$event)"/></section><section v-if="node==='archive'" class="pm-info-section"><h4>补充归档附件</h4><ul class="pm-document-list"><li v-for="(file,index) in detail.archiveFiles" :key="index">{{typeof file==='string'?file:file.name}}</li></ul><p v-if="!detail.archiveFiles.length" class="pm-muted">未上传</p></section></section></template>
