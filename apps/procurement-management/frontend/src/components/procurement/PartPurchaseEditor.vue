<script setup>
import { useListRangeSelection, useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import { contractAmount } from '../../domain/contracts.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { formatStockQuantity } from '../../domain/stock-quantity.js';

import { computed,ref } from 'vue';
import QuantityPlanDifference from './QuantityPlanDifference.vue';
import DataTable from './DataTable.vue';
import FormField from './FormField.vue';
import StatusBadge from './StatusBadge.vue';
import SupplierHistorySelect from './SupplierHistorySelect.vue';
import PreparationArrivalRecords from './PreparationArrivalRecords.vue';
import { money } from '../../domain/constants.js';
const props=defineProps({draft:Object,errors:Object,linked:Function,state:Object});
const emit=defineEmits(['contract','action']);
const expanded=ref(new Set()),batch=ref([]);
const selected=computed(()=>props.draft.parts.filter(part=>part.selected));
const eligible=computed(()=>selected.value.filter(part=>props.linked(part)?.status==='ordered'&&!props.linked(part)?.warehouseDocument));
const batchRows=computed(()=>eligible.value.filter(part=>batch.value.includes(part.code)));
const allSelected=computed(()=>eligible.value.length>0&&batchRows.value.length===eligible.value.length);
const columns=[['selected','选择',80],['name','零部件',230],['bomQty','BOM数量',150],['reserveQty','备库数量',125],['quantity','建议采购数量',220],['supplier','采购单位',240],['unitPrice','单价',125],['status','状态',160]].map(([key,label,width])=>({key,label,width}));
const qty=part=>part.locked?part.executionQty:Math.round((part.bomQty+Number(part.reserveQty||0))*1e4)/1e4;
function toggle(code){const next=new Set(expanded.value);next.has(code)?next.delete(code):next.add(code);expanded.value=next;}
function status(part){const purchase=props.linked(part);return purchase?.warehouseDocument?.feedback?'仓库已回执':purchase?.warehouseDocument?'已下推仓库':({draft:'采购单草稿',pending:'待采购审批',returned:'采购单已退回',approved:'待确认下单',ordered:'已下单'})[purchase?.status]||'待制作';}
const selection = useListRangeSelection(() => props.draft.parts, {
  key: row => row.code,
  eligible: row => !row.locked,
  scope: () => props.draft,
});
const batchSelection = useListValueRangeSelection(() => selected.value, {
  key: row => row.code,
  values: () => batch.value,
  setValues: values => { batch.value = values; },
  eligible: row => eligible.value.includes(row),
  scope: () => props.draft,
});
</script>
<template>
 <h3>产品属性判断</h3><p class="pm-muted">{{draft.itemName}} · {{draft.own?'系统判断为自有产品，按预设 BOM 选择外购零部件。':'系统判断为非自有产品，按零部件直接采购登记。'}}</p>
 <h3>{{draft.own?'外购零部件清单（来自自有产品 BOM）':'零部件采购信息'}}</h3>
 <DataTable :columns="columns" :rows="draft.parts" :selection-shortcuts="selection" label="零部件采购选择清单" empty-text="当前产品没有匹配的BOM零部件"><template #cell="{row,column}">
  <ProcurementDisabledHint v-if="column.key==='selected'" :disabled="row.locked" reason="该明细已生成执行单据，不能直接修改。"><input v-validation-field="{ key: ['parts',draft.parts.indexOf(row),'selected'].join('.'), value: row.selected, identity: row }" v-bind="selection.bind(row)" :checked="row.selected" type="checkbox" :aria-label="`选择物料${row.code}`" :disabled="row.locked"/></ProcurementDisabledHint>
  <div v-else-if="column.key==='name'" class="pm-cell-stack"><button type="button" class="pm-link" @click="emit('contract',row)">{{row.name}}</button><small>{{row.code}}</small></div>
  <div v-else-if="column.key==='bomQty'" class="pm-cell-stack"><strong>{{ formatDecimal(row.bomQty) }} {{row.unit}}</strong><small>可用库存 {{formatStockQuantity(row.availableQty)}} {{row.unit}}（仅供查看）</small></div>
  <FormField v-else-if="column.key==='reserveQty'" :label="row.name+'备库数量'" :error="errors['reserve:'+row.code]"><ProcurementDisabledHint :disabled="row.locked" reason="该明细已生成执行单据，不能直接修改。"><input v-validation-field="{ key: ['parts',draft.parts.indexOf(row),'reserveQty'].join('.'), value: row.reserveQty, identity: row }" v-model="row.reserveQty" type="number" min="0" step="1" :disabled="row.locked"/></ProcurementDisabledHint></FormField>
  <div v-else-if="column.key==='quantity'"><span>{{row.bomQty+Number(row.reserveQty||0)}} {{row.unit}}</span><QuantityPlanDifference :part="row" :purchase="linked(row)" :state="state" :suggested="row.bomQty+Number(row.reserveQty||0)" @action="(kind,payload)=>emit('action',kind,payload)"/></div>
  <SupplierHistorySelect v-else-if="column.key==='supplier'" v-model="row.supplier" :candidates="row.supplierCandidates" :label="row.name+'采购单位'" :disabled="row.locked" @price="row.unitPrice=$event"/>
  <FormField v-else-if="column.key==='unitPrice'" :label="row.name+'单价'" :error="errors['price:'+row.code]"><ProcurementDisabledHint :disabled="Boolean(row.locked)" reason="该零部件已进入执行流程，不能直接修改；请在关联采购单中维护。"><input data-money="true" v-validation-field="{ key: ['parts',draft.parts.indexOf(row),'unitPrice'].join('.'), value: row.unitPrice, identity: row }" v-model="row.unitPrice" type="text" inputmode="decimal" min="0" step="0.000001" :readonly="row.locked" :tabindex="(row.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField>
  <StatusBadge v-else :value="status(row)"/>
 </template></DataTable>
 <section aria-label="购买清单列表" class="pm-purchase-list">
  <h3>购买清单列表</h3><div class="pm-toolbar"><label><ProcurementDisabledHint :disabled="!eligible.length" reason="没有可下推的采购单，请先完成审批并下单。"><input type="checkbox" aria-label="全选可下推采购单" :checked="allSelected" :indeterminate.prop="batchRows.length>0&&!allSelected" :disabled="!eligible.length" @change="batchSelection.reset();batch=$event.target.checked?eligible.map(part=>part.code):[]"/></ProcurementDisabledHint>全选</label><span class="pm-muted">已选 {{batchRows.length}} 项</span><ProcurementDisabledHint :disabled="!batchRows.length" reason="请先勾选需要下推仓库的采购明细。"><button type="button" class="pm-button" :disabled="!batchRows.length" @click="emit('action','warehouseDispatch',{purchaseIds:batchRows.map(part=>linked(part).id)})">批量下推仓库</button></ProcurementDisabledHint></div>
  <article v-for="row in selected" :key="row.code" class="pm-purchase-list-item">
   <div class="pm-purchase-list-heading"><ProcurementDisabledHint :disabled="!eligible.includes(row)" reason="该行尚未下单或已经下推仓库，不能重复选择。"><input type="checkbox" :aria-label="`选择 ${row.name} 进行批量操作`" :checked="batch.includes(row.code)" :disabled="!eligible.includes(row)" v-bind="batchSelection.bind(row)"/></ProcurementDisabledHint><button type="button" class="pm-link" @click="emit('contract',row)">{{row.name}} · {{row.code}}</button><StatusBadge :value="status(row)"/><span>数量 {{qty(row)}} {{row.unit}}</span><span>{{row.supplier||'未填采购单位'}}</span></div>
   <div class="pm-toolbar"><button type="button" class="pm-button" @click="emit('contract',row)">制作采购单</button><ProcurementDisabledHint :disabled="linked(row)?.status!=='ordered'||Boolean(linked(row)?.warehouseDocument)" :reason="(linked(row)?.status!=='ordered') ? ('请先生成采购合同、完成审批并下单。') : (Boolean(linked(row)?.warehouseDocument)) ? ('该采购单已下推仓库，请查看同步状态和仓库回执。') : ''"><button type="button" class="pm-button" :disabled="linked(row)?.status!=='ordered'||Boolean(linked(row)?.warehouseDocument)" @click="emit('action','warehouseDispatch',{purchaseId:linked(row).id})">下推仓库</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="!linked(row)" reason="尚未生成该行采购合同，无法查看到货情况。"><button type="button" class="pm-button" :disabled="!linked(row)" @click="emit('action','purchase-execution',{purchaseId:linked(row).id})">到货情况</button></ProcurementDisabledHint><button type="button" class="pm-link" :aria-expanded="expanded.has(row.code)" @click="toggle(row.code)">{{expanded.has(row.code)?'收起':'展开'}}采购信息</button></div>
   <div v-if="expanded.has(row.code)" class="pm-form-grid">
    <FormField label="零部件名称"><input v-validation-field="{ key: ['selected',selected.indexOf(row),'name'].join('.'), value: row.name, identity: row }" :value="row.name" readonly/></FormField><FormField label="采购数量"><input v-validation-field="{ key: [].join('.'), value: qty(row) }" :value="qty(row)" readonly/></FormField><FormField label="单位"><input v-validation-field="{ key: ['selected',selected.indexOf(row),'unit'].join('.'), value: row.unit, identity: row }" :value="row.unit" readonly/></FormField>

    <FormField :label="row.name+'采购单位'" required :error="errors['supplier:'+row.code]"><SupplierHistorySelect v-model="row.supplier" :candidates="row.supplierCandidates" :label="row.name+'明细采购单位'" :disabled="row.locked" @price="row.unitPrice=$event"/></FormField><FormField :label="row.name+'采购单价'" :error="errors['price:'+row.code]"><ProcurementDisabledHint :disabled="Boolean(row.locked)" reason="该零部件已进入执行流程，不能直接修改；请在关联采购单中维护。"><input data-money="true" v-validation-field="{ key: ['selected',selected.indexOf(row),'unitPrice'].join('.'), value: row.unitPrice, identity: row }" v-model="row.unitPrice" type="text" inputmode="decimal" min="0" step="0.000001" :readonly="row.locked" :tabindex="(row.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField><FormField label="采购金额"><output>{{money(contractAmount(qty(row),row.unitPrice||0))}}</output></FormField>
    <FormField :label="row.name+'要求到货'" required :error="errors['arrival:'+row.code]"><ProcurementDisabledHint :disabled="Boolean(row.locked)" reason="该零部件已进入执行流程，不能直接修改；请在关联采购单中维护。"><input v-validation-field="{ key: ['selected',selected.indexOf(row),'arrivalDate'].join('.'), value: row.arrivalDate, identity: row }" v-model="row.arrivalDate" type="date" :readonly="row.locked" :tabindex="(row.locked) ? -1 : undefined"/></ProcurementDisabledHint></FormField><FormField label="实际到货时间"><input v-validation-field="{ key: [].join('.'), value: row.actualArrivalAt||'', identity: row }" :value="row.actualArrivalAt||''" type="date" readonly/></FormField>
    <FormField v-for="[label,value] in [['采购总数量',qty(row)],['已累计完成数',row.completedQty],['本次到货数量',0],['当前剩余数',Math.max(0,qty(row)-Number(row.completedQty||0))]]" :key="label" :label="label"><input v-validation-field="{ key: [].join('.'), value: `${value||0} ${row.unit}` }" :value="`${value||0} ${row.unit}`" readonly/></FormField>
    <PreparationArrivalRecords :records="row.actionRecords" :total="qty(row)" :unit="row.unit"/>
   </div>
  </article>
  <p v-if="!selected.length" class="pm-muted">勾选上方零部件后，会自动加入这里的购买清单列表。</p>
 </section>
</template>
