<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed, ref, watch } from "vue";
import StatusBadge from './StatusBadge.vue';
import DataTable from './DataTable.vue';
import { configuredWorkshops } from '../../domain/outsourcing.js';
import { workshopNames as names,workshopSteps,workshopNodeState } from '../../domain/workshop-production.js';
import { filterRows,uniqueFilterOptions } from '../../domain/table-filters.js';
const props=defineProps({part:Object,productName:String,initialDrawing:Boolean});
const emit=defineEmits(['node']);
const drawing=ref(props.initialDrawing),workshop=ref('sheet');
const configured=computed(()=>configuredWorkshops(props.part));
const active=computed(()=>configured.value.includes(workshop.value)?workshop.value:configured.value[0]);
const flow=computed(()=>props.part.workshopProgress?.[active.value]||{});
const steps=computed(()=>workshopSteps(active.value));
const nodeState=index=>workshopNodeState(flow.value,props.part.executionQty,active.value,index);
const pdf=computed(()=>props.part.drawingPdf||props.part.pdf||`${props.part.code}-${props.part.name}图纸.pdf`);
const cad=computed(()=>props.part.sourceFile||props.part.source||props.part.cadFile||`${props.part.code}-${props.part.name}CAD图纸.dwg`);
const records=computed(()=>(flow.value.records||props.part.actionRecords||[]).map(record=>({...record,id:record.id||record.number||record.time||`${record.by||'record'}-${record.quantity||''}-${record.note||''}`})));
const recordFilters=useTableFilters({by:'',inspection:''});
const recordColumns=[{key:'time',label:'时间',width:180},{key:'by',label:'经办人'},{key:'quantity',label:'数量'},{key:'inspection',label:'检验结果'},{key:'note',label:'说明',width:240}];
const filteredRecords=computed(()=>filterRows(records.value,recordFilters.value,recordFilterDefinitions.value));
const recordFilterDefinitions=useTableFilterDefinitions(()=>({by:{type:'select',options:uniqueFilterOptions(records.value,'by'),placeholder:'经办人'},inspection:{type:'select',options:uniqueFilterOptions(records.value,'inspection'),placeholder:'检验结果'}}), () => rangeDefinitions({dates:["time"],numbers:["quantity"]}));
function updateRecordFilter(event){recordFilters.value[event.key]=event.value;}
watch([active,()=>props.part?.id],()=>{recordFilters.value={by:'',inspection:''};});
function download(){
 const content=`CAD附件下载占位\n图纸对象：${props.part.name}\n编码：${props.part.code}\nCAD附件：${cad.value}\n\n正式使用时，请在产品资料库维护真实CAD文件路径或文件。`;
 const url=URL.createObjectURL(new Blob([content],{type:'text/plain;charset=utf-8'})),link=document.createElement('a');link.href=url;link.download=cad.value;link.click();setTimeout(()=>URL.revokeObjectURL(url),0);
}
</script>
<template><section class="pm-info-section" aria-label="零部件详情"><div class="pm-section-heading"><h4>{{part.name}} · {{part.code}}</h4><button type="button" class="pm-button" :aria-expanded="drawing" @click="drawing=!drawing">查看图纸</button></div><p>BOM 用量 {{ formatDecimal(part.baseQty ?? part.usage ?? 1) }} {{part.unit}}/产品；工艺：{{configured.map(type=>names[type]||type).join('、')||'未配置'}}</p><section v-if="drawing" class="pm-info-section" aria-label="图纸查看"><h4>图纸查看 · {{part.name}}</h4><p>PDF图纸预览：{{pdf}}</p><p class="pm-muted">维护真实 PDF 路径后，这里会直接显示文件内容。</p><p>CAD附件：{{cad}}</p><button type="button" class="pm-button" @click="download">下载CAD附件</button></section><h4>生产进度</h4><p v-if="!configured.length" class="pm-muted">无需车间生产</p><template v-else><div class="pm-segmented"><button v-for="type in configured" :key="type" type="button" :class="{active:active===type}" @click="workshop=type">{{names[type]||type}}</button></div><ol class="pm-production-process"><li v-for="(step,index) in steps" :key="step" :class="{done:flow.done||index<Number(flow.activeIndex||0),current:!flow.done&&index===Number(flow.activeIndex||0)}"><button type="button" class="pm-link" :aria-label="step+'：'+nodeState(index).percent+'%'" @click="emit('node',{workshopId:active,nodeIndex:index})"><span>{{ formatDecimal(nodeState(index).percent) }}%</span>{{step}}<small>{{nodeState(index).percent>=100?'已完成':nodeState(index).percent>0?'部分交付':index===Number(flow.activeIndex||0)?'进行中':'待推进'}}</small></button></li></ol><dl class="pm-fields-grid"><div><dt>生产状态</dt><dd><StatusBadge :value="flow.done||part.productionDone?'生产完成':Number(flow.completedQty||0)>0?'部分完成':'未开始生产'"/></dd></div><div><dt>本次订单数</dt><dd>{{ formatDecimal(part.demandQty ?? part.executionQty) }} {{part.unit}}</dd></div><div><dt>已经完成数</dt><dd>{{ formatDecimal(flow.completedQty ?? part.completedQty ?? 0) }} {{part.unit}}</dd></div><div><dt>剩余数量</dt><dd>{{ formatDecimal(Math.max(0, Number(part.demandQty || part.executionQty || 0) - Number(flow.completedQty || part.completedQty || 0))) }} {{part.unit}}</dd></div><div><dt>检验结果</dt><dd>{{flow.inspection||'待回传'}}</dd></div><div><dt>说明</dt><dd>{{flow.note||'无'}}</dd></div></dl><h4>完成过程数据记录</h4><DataTable :rows="filteredRecords" :columns="recordColumns" label="生产完成过程记录" empty-text="暂无完成过程记录。" filterable :filters="recordFilters" :filter-definitions="recordFilterDefinitions" @filter="updateRecordFilter"><template #cell="{row,column}">{{column.key==='quantity'?formatDecimal(row.quantity):row[column.key]??'—'}}</template></DataTable></template></section></template>
