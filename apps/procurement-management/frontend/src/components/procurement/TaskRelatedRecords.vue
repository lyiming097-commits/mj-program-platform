<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed } from "vue";
import StockDemandContent from './StockDemandContent.vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import { stockDemandRows, purchaseRows } from '../../domain/selectors.js';
import { purchaseLinks } from '../../domain/purchase-links.js';
import { filterRows, uniqueFilterOptions } from '../../domain/table-filters.js';
const props = defineProps({task:Object,state:Object});
const emit = defineEmits(['purchase']);
const stock = computed(() => stockDemandRows(props.state).filter(r => r.taskId === props.task.id));
const purchases = computed(() => purchaseRows(props.state).filter(p => purchaseLinks(p).some(a => a.taskId === props.task.id)));
const columns = [
  {key:'name',label:'备库物品',width:190}, {key:'quantity',label:'备库数量',width:95},
  {key:'arranged',label:'已安排',width:95}, {key:'stored',label:'合格入库',width:95},
  {key:'remaining',label:'剩余未入',width:95}, {key:'status',label:'执行进度',width:120},
];
const filters=useTableFilters({name:'',status:''});
const filteredStock=computed(()=>filterRows(stock.value,filters.value,filterDefinitions.value));
const filterDefinitions=useTableFilterDefinitions(()=>({name:{type:'text',placeholder:'备库物品'},status:{type:'select',options:uniqueFilterOptions(stock.value,'status'),placeholder:'执行进度'}}), () => rangeDefinitions({numbers:["quantity","arranged","stored","remaining"]}));
function updateFilter(event){filters.value[event.key]=event.value;}
</script>
<template>
  <section v-if="task.reviewHistory?.length" class="pm-info-section">
    <h3>审批与修改记录</h3>
    <ol class="pm-activity"><li v-for="(entry,index) in task.reviewHistory" :key="index">
      <strong>{{entry.action}}</strong><small>{{entry.time}} · {{entry.by}}</small><p>{{entry.note || '无备注'}}</p>
      <p v-if="entry.assignments?.length">{{[...new Set(entry.assignments.map(a=>`${a.series} → ${a.purchaser}`))].join('；')}}</p>
    </li></ol>
  </section>
  <section v-if="stock.length" class="pm-info-section"><h3>备库执行进度</h3>
    <StockDemandContent v-for="row in stock" :key="row.id" :row="row"/>
    <DataTable :rows="filteredStock" :columns="columns" label="关联备库执行表" filterable :filters="filters" :filter-definitions="filterDefinitions" @filter="updateFilter"><template #cell="{column,value,row}"><StatusBadge v-if="column.key === 'status'" :value="value"/><span v-else>{{['quantity','arranged','stored','remaining'].includes(column.key) ? formatDecimal(value) : value}} {{['quantity','arranged','stored','remaining'].includes(column.key) ? row.unit : ''}}</span></template></DataTable>
    <p v-if="stock[0].cancelReason" class="pm-detail-note">{{stock[0].cancelledBy}} · 撤销原因：{{stock[0].cancelReason}}</p>
  </section>
  <section v-if="purchases.length" class="pm-info-section"><h3>关联采购执行</h3><ul class="pm-document-list"><li v-for="purchase in purchases" :key="purchase.id"><button type="button" class="pm-link" @click="emit('purchase',purchase.id)">{{purchase.number}} · {{purchase.name}}</button><StatusBadge :value="purchase.statusLabel"/><small>预计 {{purchase.expectedDate || purchase.due || '待确认'}}</small></li></ul></section>
</template>
