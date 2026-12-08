<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { PlatformSearchSelect } from '@platform-ui';
import { ChevronDown, ChevronRight } from '@lucide/vue';
import { computed, nextTick, onBeforeUnmount, ref } from 'vue';

import DataTable from './DataTable.vue';
import FormField from './FormField.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import TaskFlowPartsInventory from './TaskFlowPartsInventory.vue';
import TaskFlowSupplyDependencies from './TaskFlowSupplyDependencies.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { partsStockPlan } from '../../domain/parts-stock.js';
import { preparationComponentTree } from '../../domain/preparation-component-tree.js';
import { commonComponentPurchasers, componentReserveQuantities, summarizeComponentMaterials } from '../../domain/preparation-component-settings.js';
import { formatStockQuantity } from '../../domain/stock-quantity.js';
import { activeFilterKeys, clearTableFilters, filterRows, uniqueFilterOptions } from '../../domain/table-filters.js';
import { rangeDefinitions } from '../../domain/table-filter-definitions.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import '../../styles/parts-purchase-form.css';
const props=defineProps({ui:Object,task:Object,state:Object,batchDisabledReason:String});

const draft=computed(()=>props.ui.draft),editing=computed(()=>Boolean(props.ui.form.registrationId));
const selected=computed(()=>draft.value.parts.filter(part=>part.selected&&props.ui.canSelectPart(part)));
const available=computed(()=>draft.value.parts.filter(props.ui.canSelectPart));
const batchRequiredDate=ref('');
const toast=useProcurementToast();
const batchDateReason=computed(()=>!selected.value.length?'请先勾选待登记物料。':!batchRequiredDate.value?'请先填写批量需求日期。':'');
const plan=computed(()=>partsStockPlan(draft.value.parts));
const fixedPolicy=computed(()=>props.state.server?.access?.features?.fixedMaterialPurchasers===true);
const personName=id=>props.state.server.people?.employees?.find(person=>person.userId===id)?.name||id||'登记人本人';
const purchaserDirectory = computed(() => (props.state.server.people?.employees || []).map(person => ({
  value: person.userId, label: person.name, description: person.userId,
  searchText: `${person.pinyin || ''} ${person.pinyinInitials || ''}`,
})));
const purchaserOptions = part => purchaserDirectory.value.filter(option => part.allowedPurchaserUserIds?.includes(option.value));
const desktopViewport=window.matchMedia('(min-width: 768px)');
const isDesktop=ref(desktopViewport.matches);
const byComponent = ref(false);
const expandedComponents = ref(new Set());
const componentMode = computed(() => isDesktop.value && byComponent.value);
function updateViewport(event){
 isDesktop.value=event.matches;
 if(!event.matches){const {inventory,stock,...remaining}=filters.value;filters.value=remaining;}
}
desktopViewport.addEventListener('change',updateViewport);
onBeforeUnmount(()=>desktopViewport.removeEventListener('change',updateViewport));
const columns=computed(()=>[
 ['selected','选择',65],['name',componentMode.value?'组件 / 物料 / 编码 / 规格':'物料 / 编码 / 规格',220],
 ...(isDesktop.value?[['quantity','任务需求',110],['inventory','库存',110],['stock','库存抵扣',110]]:[['quantity','任务需求 / 库存抵扣',170]]),
 ['reserve','额外备库数量',125],['suggested','预采购登记数量',135],['requiredDate','需求日期',150],['purchaserUserId','采购负责人',210],['status','登记状态',130],
].map(([key,label,width])=>({key,label,width})));
const inventoryByLine=computed(()=>new Map((props.ui.inventory?.rows||[]).map(row=>[row.lineId,row])));
const inventoryQuantity=part=>{
 const value=inventoryByLine.value.get(part.id)?.freeQuantity;
 return value===null||value===undefined||String(value).trim()===''?null:value;
};
const stockQuantity=part=>props.ui.inventory?plan.value.get(part.id)?.stock??null:null;
const quantity=part=>plan.value.get(part.id)?.purchase||'0';
const status=part=>part.prePurchase?'已登记预采购':props.ui.stockPlanSaved(part)?'库存计划已保存':'待登记';
const filters=ref({});
const partsTable=ref(null);
const partIndices=computed(()=>new Map(draft.value.parts.map((part,index)=>[part,index])));
const filterDefinitions=computed(()=>rangeDefinitions({dates:['requiredDate'],numbers:['quantity','inventory','stock','reserve','suggested'],none:['selected']},{
 name:{type:'text',searchable:true,placeholder:'筛选名称、编码或规格',getValue:part=>[part.name,part.code,part.model].filter(Boolean).join(' ')},
 quantity:{placeholder:'筛选任务需求数量范围'},
 inventory:{getValue:inventoryQuantity,placeholder:'筛选可用库存数量范围'},
 stock:{getValue:stockQuantity,placeholder:'筛选库存抵扣数量范围'},
 reserve:{getValue:part=>part.reserveQuantity},
 suggested:{getValue:part=>props.ui.inventory?quantity(part):''},
 purchaserUserId:{type:'select',getValue:part=>part.purchaserUserId || props.state.context.userId,options:(props.state.server.people?.employees||[]).map(person=>({value:person.userId,label:person.name}))},
 status:{type:'select',getValue:status,options:uniqueFilterOptions(draft.value.parts,'status',{getValue:status})},
}));
const filteredParts=computed(()=>([...filterRows(draft.value.parts,filters.value,filterDefinitions.value)].sort((a,b)=>Number(Boolean(a.prePurchase))-Number(Boolean(b.prePurchase)))));
const visibleAvailable=computed(()=>filteredParts.value.filter(props.ui.canSelectPart));
const visibleSelected=computed(()=>visibleAvailable.value.filter(part=>part.selected));
const hiddenSelected=computed(()=>selected.value.length-visibleSelected.value.length);
const hasFilters=computed(()=>activeFilterKeys(filters.value).length>0);
const selectionReason=computed(()=>(hasFilters.value)?'当前筛选下没有可登记的物料。':'当前没有可登记的物料。');
const reason=part=>(part.prePurchase)?'该物料已登记预采购，不可重复勾选。':part.locked?'已制单的预采购来源不能从备料覆盖，请到单据制作核对余额。':props.ui.stockPlanSaved(part)?'库存计划已保存。':'';
const componentTree = computed(() => isDesktop.value
  ? preparationComponentTree(props.ui.run?.lines || [], draft.value.parts)
  : null);
const componentGroups = computed(() => {
  const groups = new Map();
  if (!componentMode.value) return groups;
  const eligible = new Set(visibleAvailable.value);
  for (const part of filteredParts.value) {
    for (const id of componentTree.value.ancestorsByRow.get(part.id)) {
      if (!groups.has(id)) {
        const group = { eligible: [], matching: [], selectedCount: 0, statuses: new Map() };
        group.summary = computed(() => summarizeComponentMaterials(
          group, draft.value.parts, plan.value, inventoryQuantity, props.ui.canSelectPart,
        ));
        group.purchasers = computed(() => commonComponentPurchasers(
          group.eligible, props.state.context.userId, purchaserDirectory.value,
        ));
        groups.set(id, group);
      }
      const group = groups.get(id);
      group.matching.push(part);
      const label = status(part);
      group.statuses.set(label, (group.statuses.get(label) || 0) + 1);
      if (eligible.has(part)) {
        group.eligible.push(part);
        if (part.selected) group.selectedCount++;
      }
    }
  }
  return groups;
});
const tableRows = computed(() => {
  if (!componentMode.value) return filteredParts.value;
  const { rows, ancestorsByRow } = componentTree.value;
  const matchingParts = new Set(filteredParts.value);
  return rows.filter(row => (row.isComponent ? componentGroups.value.has(row.id) : matchingParts.has(row))
    && ancestorsByRow.get(row.id).every(id => expandedComponents.value.has(id)));
});
const rowClasses = computed(() => Object.fromEntries(tableRows.value
  .filter(row => row.isComponent).map(row => [row.id, 'pm-parts-component-row'])));
function componentName(row) {
  return [row.name, row.code].filter(Boolean).join(' · ');
}
function indent(row) {
  return componentMode.value ? { '--pm-parts-depth': componentTree.value.ancestorsByRow.get(row.id).length } : undefined;
}
function toggleComponent(id) {
  if (expandedComponents.value.has(id)) expandedComponents.value.delete(id);
  else expandedComponents.value.add(id);
}
const selection = useListRangeSelection(() => tableRows.value, {
  members: row => row.isComponent ? componentGroups.value.get(row.id).eligible : [row],
  eligible: row => row.isComponent ? Boolean(componentGroups.value.get(row.id).eligible.length) : props.ui.canSelectPart(row),
  scope: () => [draft.value, filters.value, componentMode.value],
  reveal: row => partsTable.value?.revealRow(row.id),
});
const pendingSettings = computed(() => Object.keys(draft.value.componentSettings || {}).length > 0);
const componentErrors = ref({});
function clearComponentSettings() {
  delete draft.value.componentSettings;
  componentErrors.value = {};
}
function componentSettings(id) {
  return draft.value.componentSettings?.[id] || {};
}
function updateComponentSetting(id, field, value) {
  const settings = { ...componentSettings(id), [field]: value };
  if (!value) delete settings[field];
  if (Object.keys(settings).length) {
    draft.value.componentSettings ??= {};
    draft.value.componentSettings[id] = settings;
  } else {
    removeComponentSettings(id);
  }
  delete componentErrors.value[id];
}
function removeComponentSettings(id) {
  const pending = draft.value.componentSettings;
  if (!pending) return;
  delete pending[id];
  if (!Object.keys(pending).length) delete draft.value.componentSettings;
}
function componentDemand(row) {
  const demand = formatDecimal(props.ui.inventory?.demands?.[row.lineId], '');
  return demand === '' ? '待核对' : [demand, row.unit].filter(Boolean).join(' ');
}
function commonFieldValue(parts, getValue, empty) {
  const values = new Set(parts.map(getValue));
  return values.size > 1 ? '各行不同' : values.values().next().value || empty;
}
function applyComponentSettings(row) {
  if (props.ui.busy || props.ui.committed) return;
  const group = componentGroups.value.get(row.id);
  const parts = [...(group?.eligible || [])];
  const { reserveCount, requiredDate, purchaserUserId } = componentSettings(row.id);
  if (!parts.length || !Object.keys(componentSettings(row.id)).length) return;
  try {
    const reserve = reserveCount == null ? null : componentReserveQuantities({
      count: reserveCount, linesById: componentTree.value.linesById, componentLineId: row.lineId, parts,
    });
    if (purchaserUserId && (!fixedPolicy.value || !group.purchasers.value.some(option => option.value === purchaserUserId))) {
      throw new Error('采购负责人已不适用于当前筛选范围，请重新选择。');
    }
    for (const [index, part] of parts.entries()) {
      if (reserve) part.reserveQuantity = reserve[index];
      if (requiredDate) part.requiredDate = requiredDate;
      if (purchaserUserId) part.purchaserUserId = purchaserUserId;
    }
    removeComponentSettings(row.id);
    delete componentErrors.value[row.id];
  } catch (error) {
    componentErrors.value[row.id] = error.message;
  }
}
function selectAll(checked){selection.reset();visibleAvailable.value.forEach(part=>part.selected=checked);}
function updateFilter({key,value}){filters.value={...filters.value,[key]:value};}
function clearFilters(restoreFocus=false){
 filters.value=clearTableFilters(filters.value);
 if(restoreFocus)nextTick(()=>partsTable.value?.$el?.focus({preventScroll:true}));
}
function preventFilterSubmit(event){if(event.target.closest('.pm-table-filter-row, .pm-parts-component-row input'))event.preventDefault();}
function applyRequiredDate(){
 if(props.ui.busy||props.ui.committed||batchDateReason.value)return;
 const parts=selected.value;
 parts.forEach(part=>part.requiredDate=batchRequiredDate.value);
 toast.success(`已为 ${parts.length} 项物料填写需求日期，登记前仍可逐行调整。`);
}
defineExpose({async reveal(key){
 const match=/^parts\.(\d+)\./.exec(key);
 if((match)){
  const part=draft.value.parts[Number(match[1])];
  if(!part)return;
  if(!filteredParts.value.includes(part))clearFilters();
  if (componentMode.value) {
   for (const id of componentTree.value.ancestorsByRow.get(part.id)) expandedComponents.value.add(id);
  }
  await nextTick();
  await partsTable.value?.revealRow(part.id);
 }
}});
</script>
<template>
 <div class="pm-parts-form" :class="{}">
  
  <p v-if="ui.registrationBlockedReason" class="pm-inline-warning" role="status">{{ui.registrationBlockedReason}}</p>
  <component :is="('fieldset')" v-if="!editing" class="pm-parts-card" aria-label="预采购物料" v-validation-field="{key:'parts',value:selected,label:'预采购物料'}">
   <legend  class="pm-sr-only">预采购物料</legend>
   <TaskFlowPartsInventory :ui="ui"/><TaskFlowSupplyDependencies :ui="ui"/>
   <div class="pm-toolbar"><span role="status">已选 {{selected.length}} 项</span>
    <ProcurementDisabledHint v-if="isDesktop" :disabled="!componentMode && !componentTree?.hasComponents" reason="当前 BOM 没有可分组的组件。">
     <button class="pm-button" type="button" :disabled="!componentMode && !componentTree?.hasComponents" @click="byComponent = !byComponent">{{componentMode ? '按物料登记' : '按组件登记'}}</button>
    </ProcurementDisabledHint>
    <template v-if="(hasFilters)"><span role="status">筛选结果 {{filteredParts.length}} / {{draft.parts.length}} 项</span><button class="pm-link" type="button" @click="clearFilters(true)">清空物料筛选</button></template>
    <div  class="pm-parts-batch-date" role="group" aria-label="批量填写需求日期">
     <FormField label="批量需求日期"><ProcurementDisabledHint :disabled="!available.length" reason="当前没有可登记的物料。"><input v-model="batchRequiredDate" type="date" :disabled="!available.length" aria-label="批量需求日期"/></ProcurementDisabledHint></FormField>
     <ProcurementDisabledHint :disabled="Boolean(batchDateReason)" :reason="batchDateReason"><button class="pm-button" type="button" :disabled="Boolean(batchDateReason)" @click="applyRequiredDate">应用到已选物料</button></ProcurementDisabledHint>
    </div>
   </div>
   <p v-if="(hiddenSelected)" class="pm-parts-help" role="status">{{hiddenSelected}} 项已选物料在筛选外，批量日期和登记仍包含这些物料。</p>
   <p v-if="pendingSettings" class="pm-parts-help" role="status">
    请先应用组件设置，再提交登记。<button type="button" class="pm-link" @click="clearComponentSettings">清除未应用设置</button>
   </p>
   <DataTable  ref="partsTable" virtual-rows :selection-shortcuts="selection" :columns="columns" :rows="tableRows" :row-classes="rowClasses" label="预采购登记物料表" :freeze="2" filterable :filters="filters" :filter-definitions="filterDefinitions" @filter="updateFilter" @keydown.enter="preventFilterSubmit" simple-empty :empty-text="hasFilters?'没有符合筛选条件的物料':'暂无可登记物料'"><template #filter-selected><div class="pm-parts-select-cell"><ProcurementDisabledHint :disabled="!visibleAvailable.length" :reason="selectionReason"><input class="pm-parts-select-all" type="checkbox" :aria-label="hasFilters?'全选筛选结果':'全选待登记物料'" :checked="visibleAvailable.length>0&&visibleSelected.length===visibleAvailable.length" :indeterminate.prop="visibleSelected.length>0&&visibleSelected.length<visibleAvailable.length" :disabled="!visibleAvailable.length" @change="selectAll($event.target.checked)"/></ProcurementDisabledHint></div></template><template #cell="{row:part,column}">
    <template v-if="part.isComponent">
     <div v-if="column.key==='selected'" class="pm-parts-select-cell">
      <ProcurementDisabledHint :disabled="!componentGroups.get(part.id).eligible.length" reason="此组件下没有符合当前条件的可登记物料。">
       <input type="checkbox" :aria-label="`选择组件 ${componentName(part)}`"
        :disabled="!componentGroups.get(part.id).eligible.length"
        :checked="componentGroups.get(part.id).selectedCount > 0 && componentGroups.get(part.id).selectedCount === componentGroups.get(part.id).eligible.length"
        :indeterminate.prop="componentGroups.get(part.id).selectedCount > 0 && componentGroups.get(part.id).selectedCount < componentGroups.get(part.id).eligible.length"
        v-bind="selection.bind(part)"/>
      </ProcurementDisabledHint>
     </div>
     <div v-else-if="column.key==='name'" class="pm-parts-tree-name" :style="indent(part)">
      <button type="button" class="pm-link pm-parts-component-toggle" :aria-expanded="expandedComponents.has(part.id)"
       :aria-label="`${expandedComponents.has(part.id) ? '收起' : '展开'}组件 ${componentName(part)}`" @click="toggleComponent(part.id)">
       <component :is="expandedComponents.has(part.id) ? ChevronDown : ChevronRight" :size="14" aria-hidden="true"/>
       <span :title="componentName(part)">{{componentName(part)}}</span>
      </button>
     </div>
     <output v-else-if="column.key==='quantity'" :aria-label="`${componentName(part)}任务需求`">{{componentDemand(part)}}</output>
     <div v-else-if="['inventory','stock','suggested'].includes(column.key)" class="pm-parts-cell">
      <output :aria-label="`${componentName(part)}${column.label}`">
       {{componentGroups.get(part.id).summary.value[{inventory:'inventory', stock:'stock', suggested:'purchase'}[column.key]].join(' / ') || '无可登记物料'}}
      </output>
      <small v-if="column.key!=='inventory' && componentGroups.get(part.id).summary.value.preview">未选试算</small>
     </div>
     <div v-else-if="column.key==='reserve'" class="pm-parts-cell">
      <input v-if="part.bomUnitUsage && componentGroups.get(part.id).eligible.length" class="pm-component-setting-input" type="text" inputmode="decimal" placeholder="按组件套数"
       :aria-label="`${componentName(part)}额外备库套数`" :value="componentSettings(part.id).reserveCount || ''"
       @input="updateComponentSetting(part.id, 'reserveCount', $event.target.value.trim())"/>
      <small v-else>{{part.bomUnitUsage ? '无可设置物料' : '套数换算需配套更新'}}</small>
      <small>{{componentGroups.get(part.id).summary.value.reserve.join(' / ')}}</small>
     </div>
     <div v-else-if="column.key==='requiredDate'" class="pm-parts-cell">
      <input v-if="componentGroups.get(part.id).eligible.length" class="pm-component-setting-input" type="date"
       :aria-label="`${componentName(part)}批量需求日期`" :value="componentSettings(part.id).requiredDate || ''"
       @input="updateComponentSetting(part.id, 'requiredDate', $event.target.value)"/>
      <small>{{commonFieldValue(componentGroups.get(part.id).matching, item => item.requiredDate, '未设置')}}</small>
     </div>
     <div v-else-if="column.key==='purchaserUserId'" class="pm-parts-cell">
      <small v-if="!fixedPolicy">后端待发布</small>
      <template v-else>
       <PlatformSearchSelect v-if="componentGroups.get(part.id).purchasers.value.length"
        :model-value="componentSettings(part.id).purchaserUserId || ''" :options="componentGroups.get(part.id).purchasers.value"
        placeholder="选择共同负责人" :aria-label="`${componentName(part)}批量采购负责人`"
        @update:model-value="updateComponentSetting(part.id, 'purchaserUserId', $event)"/>
       <small v-else-if="componentGroups.get(part.id).eligible.length">无共同负责人，请逐行设置</small>
       <small>{{commonFieldValue(componentGroups.get(part.id).matching, item => item.purchaserUserId ? personName(item.purchaserUserId) : item.allowedPurchaserUserIds?.length > 1 ? '' : personName(state.context.userId), '未设置')}}</small>
      </template>
     </div>
     <div v-else class="pm-parts-cell">
      <small v-for="[label, count] in componentGroups.get(part.id).statuses" :key="label">{{label}} {{count}} 项</small>
      <ProcurementDisabledHint v-if="componentGroups.get(part.id).eligible.length"
       :disabled="!Object.keys(componentSettings(part.id)).length" reason="请先填写要应用的组件设置。">
       <button class="pm-button pm-small" type="button" :aria-label="`应用${componentName(part)}设置`"
        :disabled="!Object.keys(componentSettings(part.id)).length" @click="applyComponentSettings(part)">应用</button>
      </ProcurementDisabledHint>
      <small v-if="componentErrors[part.id]" class="pm-error" role="alert">{{componentErrors[part.id]}}</small>
     </div>
    </template>
    <div v-else-if="column.key==='selected'" class="pm-parts-select-cell"><ProcurementDisabledHint :disabled="!ui.canSelectPart(part)" :reason="reason(part)"><input v-bind="selection.bind(part)" :checked="part.selected" type="checkbox" :aria-label="`选择物料${part.code}`" :disabled="!ui.canSelectPart(part)"/></ProcurementDisabledHint></div>
    <div v-else-if="column.key==='name'" class="pm-parts-cell pm-parts-tree-name" :style="indent(part)"><span>{{part.name}}</span><small>{{part.code}} · {{part.model||'未填写规格'}}</small></div>
    <div v-else-if="column.key==='quantity'" class="pm-parts-cell"><span>{{ formatDecimal(part.quantity) }} {{part.unit}}</span><small v-if="!isDesktop">库存抵扣 {{formatStockQuantity(plan.get(part.id)?.stock,'0')}} {{part.unit}}</small></div>
    <output v-else-if="column.key==='inventory'" :aria-label="`${part.name}可用库存`">{{inventoryQuantity(part)===null?'—':`${formatStockQuantity(inventoryQuantity(part))} ${part.unit}`}}</output>
    <output v-else-if="column.key==='stock'" :aria-label="`${part.name}库存抵扣`">{{stockQuantity(part)===null?'—':`${formatStockQuantity(stockQuantity(part))} ${part.unit}`}}</output>
    <ProcurementDisabledHint v-else-if="column.key==='reserve'" :disabled="part.locked" reason="已制单的预采购来源不能从备料覆盖，请在单据制作核对。"><input v-model="part.reserveQuantity" v-validation-field="{key:`parts.${partIndices.get(part)}.reserveQuantity`,value:part.reserveQuantity,identity:part}" type="number" min="0" step="0.000001" :disabled="part.locked" :aria-label="`${part.name}备库数量`"/></ProcurementDisabledHint>
    <span v-else-if="column.key==='suggested'">{{ui.inventory?quantity(part):'—'}} {{part.unit}}</span>
    <ProcurementDisabledHint v-else-if="column.key==='requiredDate'" :disabled="part.locked" reason="已制单的预采购来源不能从备料覆盖，请在单据制作核对。"><input v-model="part.requiredDate" v-validation-field="{key:`parts.${partIndices.get(part)}.requiredDate`,value:part.requiredDate,identity:part}" type="date" :disabled="part.locked" :aria-label="`${part.name}需求日期`"/></ProcurementDisabledHint>
    <div v-else-if="column.key==='purchaserUserId'" class="pm-field">
     <span v-if="!fixedPolicy" class="pm-muted">后端待发布</span>
     <ProcurementDisabledHint v-else-if="part.allowedPurchaserUserIds?.length>1" :disabled="part.locked" reason="已制单的来源只读，请到单据制作核对余额。"><PlatformSearchSelect v-model="part.purchaserUserId" :options="purchaserOptions(part)" :disabled="part.locked" :aria-label="`${part.name}采购负责人`" placeholder="请选择采购负责人" v-validation-field="{key:`parts.${partIndices.get(part)}.purchaserUserId`,value:part.purchaserUserId,required:part.selected,identity:part}"/></ProcurementDisabledHint>
     <span v-else>{{personName(part.purchaserUserId || state.context.userId)}}{{part.allowedPurchaserUserIds?.length===1?'（自动分派）':''}}</span>
     <small v-if="part.allowedPurchaserUserIds?.length>1" class="pm-muted">仅可选允许名单内人员</small>
    </div>
    <span v-else>{{status(part)}}</span>
   </template></DataTable>
   <section v-for="part in false?draft.parts:[]" :key="part.id" class="pm-info-section"><label><ProcurementDisabledHint :disabled="!ui.canSelectPart(part)" reason="已制单或已保存库存计划的物料不参与重复登记。"><input v-model="part.selected" type="checkbox" :disabled="!ui.canSelectPart(part)" :aria-label="`选择物料${part.code}`"/></ProcurementDisabledHint>{{part.name}} · {{part.code}}</label><p>{{part.model}} · 任务需求 {{ formatDecimal(part.quantity) }} {{part.unit}} · 库存抵扣 {{formatStockQuantity(plan.get(part.id)?.stock,'0')}} {{part.unit}}</p><div class="pm-form-grid"><FormField label="额外备库数量"><ProcurementDisabledHint :disabled="part.locked" reason="已制单的预采购来源不能从备料覆盖，请在单据制作核对。"><input v-model="part.reserveQuantity" type="number" min="0" step="0.000001" :disabled="part.locked" :aria-label="`${part.name}备库数量`"/></ProcurementDisabledHint></FormField><FormField label="需求日期"><ProcurementDisabledHint :disabled="part.locked" reason="已制单的预采购来源不能从备料覆盖，请在单据制作核对。"><input v-model="part.requiredDate" type="date" :disabled="part.locked" :aria-label="`${part.name}需求日期`"/></ProcurementDisabledHint></FormField></div><p>预采购登记数量 {{quantity(part)}} {{part.unit}} · {{part.prePurchase?'已登记':'待登记'}}</p><p v-if="reason(part)" class="pm-muted">{{reason(part)}}</p></section>
  </component>
  <details v-if="ui.records.length" class="pm-parts-card"><summary>历史登记（{{ui.records.length}}）</summary><ol class="pm-activity"><li v-for="record in ui.records" :key="record.id"><strong>{{record.handlerName}} · {{record.registeredDate}}</strong><p>{{record.note}}</p><TaskFlowFiles :files="record.files"/></li></ol></details>
 </div>
</template>
<style scoped>
 .pm-parts-form > fieldset.pm-parts-card { margin: 0; }
.pm-parts-select-cell { display: flex; align-items: center; justify-content: center; min-height: 26px; }
.pm-parts-select-cell input[type="checkbox"] { width: 16px; height: 16px; min-height: 0; margin: 0; accent-color: var(--mj-primary); }
.pm-parts-tree-name { padding-inline-start: min(40%, calc(var(--pm-parts-depth, 0) * var(--mj-space-3, 12px))); }
.pm-parts-component-toggle { display: flex; align-items: center; gap: var(--mj-space-1, 4px); max-width: 100%; text-align: left; font-weight: 600; }
.pm-parts-component-toggle svg { flex: none; }
.pm-parts-component-toggle span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.pm-component-setting-input {
  width: 100%;
  min-width: 0;
  min-height: var(--mj-control-height);
  padding-inline: var(--mj-space-2, 8px);
  border: 1px solid var(--mj-border);
  border-radius: var(--mj-control-radius);
  background: var(--mj-surface);
}
.pm-parts-form :deep(.pm-table tr.pm-parts-component-row > td) { background: var(--mj-surface-soft); }
</style>
