<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import { watch } from 'vue';
import { workshopLabels } from '../../data/workshop-gateway.js';
import { quantity } from '../../data/workshop-presentation.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
const props = defineProps({
  candidates:{type:Array,default:()=>[]}, draft:Object,
  workshops:{type:Array,default:()=>[]}, routes:{type:Array,default:()=>[]}, processes:{type:Array,default:()=>[]},
  compact:Boolean, enforceAvailability:Boolean, completeBom:Boolean, fieldPrefix:{type:String,default:''},
});
const tablePan = useHorizontalTablePan(()=>props.compact);
const key = row => `${row.runLineId||row.ownerId}:${row.targetId||''}`;
const selected = row => props.draft.feedingPlan.find(x=>x.ownerId===row.ownerId&&x.targetId===row.targetId&&x.runLineId===row.runLineId);
function choices(row) {
  const route=props.routes.find(x=>x.lineId===row.targetId);
  if (!route) return props.workshops.map(code=>({value:`${code}:${row.routeSegment??0}`,code,segment:row.routeSegment??0,label:workshopLabels[code],scope:row.scope}));
  const groups=[];
  for (const step of route.steps) {
    const process=props.processes.find(x=>x.code===step.processCode);
    if (!process) continue;
    const previous=groups.at(-1);
    if (previous?.code===process.workshopCode) previous.label+=` → ${process.name}`;
    else {
      const segment=groups.length, code=process.workshopCode;
      groups.push({value:`${code}:${segment}`,code,segment,label:`第${segment+1}段 · ${process.name}`,scope:`${row.scope}:segment:${segment}`});
    }
  }
  return groups;
}
function frozenPlan(row, option) {
  return row.plans?.find(plan=>plan.scope===option?.scope&&plan.workshopCode===option?.code&&Number(plan.totalQuantity)>0);
}
function optionUnavailable(row, option) {
  return props.enforceAvailability&&!row.deferredDemand&&!(Number(row.availableQuantity)>0||frozenPlan(row,option));
}
function unavailableReason(row) {
  if (!props.enforceAvailability) return '';
  if (row.assignmentBlockedReason) return row.assignmentBlockedReason;
  const options=choices(row);
  if (!options.length) return '请先配置该生产对象的实际耗用工序。';
  if (row.deferredDemand || options.some(option=>!optionUnavailable(row,option))) return '';
  return Number(row.allocatedQuantity)>0
    ? '材料已全部分配给其他生产任务或工序段，本任务无可分配余量。'
    : '该材料没有剩余可分配量，本任务不能重复领用。';
}
function initialQuantity(row) {
  return row.requiredQuantity || (props.enforceAvailability&&!(Number(row.availableQuantity)>0)?'':row.availableQuantity);
}
function toggle(row, checked) {
  const index=props.draft.feedingPlan.findIndex(x=>x.ownerId===row.ownerId&&x.targetId===row.targetId&&x.runLineId===row.runLineId);
  if (!checked) {if(index>=0)props.draft.feedingPlan.splice(index,1);return;}
  if (index>=0||unavailableReason(row)) return;
  props.draft.feedingPlan.push({ownerId:row.ownerId,runLineId:row.runLineId,sourceSignature:row.sourceSignature,
    ...(row.targetId?{targetId:row.targetId}:{}),workshopCode:'',totalQuantity:initialQuantity(row)});
}
function value(row) {const choice=selected(row);return choice?.workshopCode?`${choice.workshopCode}:${choice.routeSegment??0}`:'';}
function changeWorkshop(row, value) {
  const choice=selected(row), option=choices(row).find(x=>x.value===value&&!optionUnavailable(row,x));
  choice.workshopCode=option?.code||'';
  if (!option) {delete choice.routeSegment;if(props.enforceAvailability)choice.totalQuantity=initialQuantity(row);return;}
  choice.routeSegment=option.segment;
  const frozen=frozenPlan(row,option);
  choice.totalQuantity=frozen?.totalQuantity||row.requiredQuantity||row.availableQuantity;
}
watch(()=>JSON.stringify([props.routes,props.processes,props.workshops,props.candidates,props.enforceAvailability]),()=>{
  for (const row of props.candidates) {
    if (!selected(row)) continue;
    if (unavailableReason(row)) toggle(row,false);
    else if (!choices(row).some(option=>option.value===value(row)&&!optionUnavailable(row,option))) changeWorkshop(row,'');
  }
});
const selection = useListRangeSelection(() => props.candidates, {
  key,
  selected: row => Boolean(selected(row)),
  eligible: row => !unavailableReason(row),
  update: toggle,
  scope: () => props.draft,
});
</script>
<template>
 <section class="ws-feeding-fields" aria-label="生产领料归属">
  <div class="ws-feeding-heading"><h3>生产领料明细</h3><span v-if="compact">已选择 {{draft.feedingPlan.length}} / {{candidates.length}} 项材料</span></div>
  <p v-if="completeBom" class="pm-muted">展示当前已确认 BOM 的各层级材料，仅勾选本次装配实际投入的材料。组件在前道加工耗用的原料无需重复领用；不能领用的材料在行内说明原因。</p>
  <p v-else class="pm-muted">确认本次任务投入的材料及实际耗用工序段。总用料需求按下发数量自动分摊，库存由仓库实领时扣减。</p>
  <div v-if="candidates.length" class="ws-table-scroll" tabindex="0" :aria-label="completeBom?'已确认的 BOM 材料':'可关联的 BOM 预留材料'" @pointerdown="tablePan.start" @pointermove="tablePan.move" @pointerup="tablePan.finish" @pointercancel="tablePan.finish" @click.capture="tablePan.intercept" @keydown="tablePan.keydown">
   <table class="ws-table" aria-label="生产领料明细">
    <colgroup v-if="compact"><col class="ws-feeding-select-column"/><col/><col v-for="n in 3" :key="n" class="ws-feeding-quantity-column"/><col class="ws-feeding-workshop-column"/><col class="ws-feeding-total-column"/></colgroup>
    <thead><tr><th scope="col">选择</th><th scope="col">产品 / BOM 材料</th><template v-if="compact"><th scope="col">需求</th><th scope="col">已预留</th><th scope="col">已分配</th></template><th v-else scope="col">需求 / 预留 / 已分配</th><th scope="col">耗用车间任务</th><th scope="col">该生产对象总用料需求</th></tr></thead>
    <tbody><tr v-for="row in candidates" :key="key(row)">
     <td><ProcurementDisabledHint :disabled="Boolean(unavailableReason(row))" :reason="unavailableReason(row)"><input type="checkbox" :aria-label="'领用'+row.itemName" :checked="Boolean(selected(row))" :disabled="Boolean(unavailableReason(row))" v-bind="selection.bind(row)"/></ProcurementDisabledHint></td>
     <td><template v-if="compact"><small class="ws-feeding-product">{{row.productName}}</small><strong>{{row.itemName}}</strong><small>{{row.path||'直接材料'}} · {{row.itemCode}} · {{row.unit}}</small></template><template v-else>{{row.productName}}<br/>{{row.path||'直接材料'}} · {{row.itemName}}<br/><small>{{row.itemCode}} · {{row.unit}}</small></template></td>
     <template v-if="compact"><td class="ws-feeding-quantity">{{quantity(row.demandQuantity)}}</td><td class="ws-feeding-quantity">{{quantity(row.reservedQuantity)}}</td><td class="ws-feeding-quantity">{{quantity(row.allocatedQuantity)}}</td></template>
     <td v-else>{{quantity(row.demandQuantity)}} / {{quantity(row.reservedQuantity)}} / {{quantity(row.allocatedQuantity)}}</td>
     <template v-if="selected(row)"><td><select v-validation-field="{ key: fieldPrefix + `feedingPlan.${draft.feedingPlan.indexOf(selected(row))}.workshopCode`, value: value(row), identity: selected(row) }" :value="value(row)" aria-label="耗用车间任务" required @change="changeWorkshop(row,$event.target.value)"><option value="">请选择实际耗用任务</option><option v-for="option in choices(row)" :key="option.value" :value="option.value" :disabled="optionUnavailable(row,option)">{{option.label}}</option></select></td><td><span class="ws-feeding-total"><input v-validation-field="{ key: fieldPrefix + `feedingPlan.${draft.feedingPlan.indexOf(selected(row))}.totalQuantity`, value: selected(row).totalQuantity, identity: selected(row) }" v-model="selected(row).totalQuantity" :aria-label="row.itemName+'总用料需求'" type="number" min="0.000001" step="0.000001" required/> <span>{{row.unit}}</span></span></td></template>
     <td v-else colspan="2" class="pm-muted">{{unavailableReason(row)||'请选择本次实际耗用任务'}}</td>
    </tr></tbody>
   </table>
  </div>
  <p v-else class="pm-muted">暂无可关联的 BOM 材料预留。请先核对备料、采购入库及库存使用计划；下发时会校验全部用料。</p>
 </section>
</template>
<style scoped>
.ws-feeding-fields{min-width:0;max-width:100%;}
.ws-feeding-fields input[type=number]{width:130px;max-width:100%;}
.ws-feeding-fields th, .ws-feeding-fields td{white-space:normal;overflow-wrap:anywhere;}
.ws-feeding-fields table{min-width:700px;}
.ws-feeding-heading, .ws-feeding-total{display:contents;}
</style>
