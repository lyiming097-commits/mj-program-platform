<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed } from "vue";
import DataTable from './DataTable.vue';
import {PURCHASE_LABELS} from '../../domain/constants.js';
import {filterRows,uniqueFilterOptions} from '../../domain/table-filters.js';
const props=defineProps({state:Object,task:Object,writable:Boolean,productId:String});
const emit=defineEmits(['purchase','bom']);
const purchases=computed(()=>props.state.purchases.filter(p=>p.allocations.some(a=>a.taskId===props.task.id&&(!props.productId||a.taskProductId===props.productId))).map(p=>({...p,id:p.id||p.number,statusLabel:PURCHASE_LABELS[p.status]})));
const filters=useTableFilters({number:'',name:'',statusLabel:''});
const filteredPurchases=computed(()=>filterRows(purchases.value,filters.value,filterDefinitions.value));
const filterDefinitions=useTableFilterDefinitions(()=>({number:{type:'text',placeholder:'采购合同'},name:{type:'text',placeholder:'物料'},statusLabel:{type:'select',options:uniqueFilterOptions(purchases.value,'statusLabel'),placeholder:'状态'}}), () => rangeDefinitions({numbers:["quantity","received","stored"]}));
function updateFilter(event){filters.value[event.key]=event.value;}
</script>
<template>
 <section class="pm-info-section"><div class="pm-section-heading"><h3>采购执行记录</h3><ProcurementDisabledHint :disabled="!writable" :reason="readOnlyReason(state)"><button class="pm-button" type="button" :disabled="!writable" @click="emit('bom',task.id)">BOM拆料</button></ProcurementDisabledHint></div>
  <p class="pm-muted">采购合同及到货、入库结果来自已保存单据和仓储回执。</p>
  <DataTable :rows="filteredPurchases" :columns="[{key:'number',label:'采购合同'},{key:'name',label:'物料'},{key:'quantity',label:'数量'},{key:'statusLabel',label:'状态'},{key:'received',label:'已到货'},{key:'stored',label:'合格入库'}]" label="任务采购合同" empty-text="尚未生成采购合同草稿" filterable :filters="filters" :filter-definitions="filterDefinitions" @filter="updateFilter" @open="emit('purchase',$event.id)"/>
 </section>
</template>
