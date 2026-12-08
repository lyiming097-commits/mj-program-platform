<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { quantity } from '../../data/workshop-presentation.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';

const props = defineProps({ draft: Object, lines: Array, chosen: Function, prototypeLayout: Boolean, selectedCount: Number });
const emit = defineEmits(['toggle','arrival-edited','retry-material-status']);
const pan = useHorizontalTablePan(() => true);
const selection = useListRangeSelection(() => props.lines, {
  key: row => row.key,
  selected: row => Boolean(props.chosen(row)),
  eligible: row => Boolean(props.chosen(row)) || Number(row.available) > 0,
  update: (row, checked) => emit('toggle', row, checked),
  scope: () => [props.draft, props.draft.taskId],
});
</script>

<template>
  <section v-validation-field="{ key:'lines', value:draft.lines, label:'装配产品明细' }" class="ws-assembly-section ws-assembly-products" aria-label="产品明细">
    <div class="ws-assembly-section-heading"><h3>产品明细<span class="pm-required" aria-hidden="true"> *</span></h3><span>已选择 {{selectedCount}} / {{lines.length}} 项</span></div>
    <div v-if="lines.length" class="ws-assembly-table-scroll" tabindex="0" role="region" aria-label="装配任务单产品明细" @pointerdown="pan.start" @pointermove="pan.move" @pointerup="pan.finish" @pointercancel="pan.finish" @click.capture="pan.intercept" @keydown="pan.keydown">
      <table class="ws-assembly-table" :class="{'is-extended':prototypeLayout}" aria-label="装配任务单产品明细表">
        <colgroup><col class="ws-assembly-select-column"/><col/><col class="ws-assembly-quantity-column"/><col class="ws-assembly-quantity-column"/><col class="ws-assembly-input-column"/><template v-if="prototypeLayout"><col class="ws-assembly-level-column"/><col class="ws-assembly-reference-column"/></template><col class="ws-assembly-date-column"/><col class="ws-assembly-date-column"/><col v-if="prototypeLayout" class="ws-assembly-remark-column"/></colgroup>
        <thead><tr><th scope="col">选择</th><th scope="col">产品 / 编码 / 型号</th><th scope="col">{{prototypeLayout?'订单数量':'需装配数量'}}</th><th scope="col">可下发数量</th><th scope="col">本次任务数量<span class="pm-required" aria-hidden="true"> *</span></th><template v-if="prototypeLayout"><th scope="col">层次</th><th scope="col">生产任务单号</th></template><th scope="col">到料日期</th><th scope="col">纳期<span class="pm-required" aria-hidden="true"> *</span></th><th v-if="prototypeLayout" scope="col">备注</th></tr></thead>
        <tbody><tr v-for="target in lines" :key="target.key" class="ws-assembly-line-row">
          <td><ProcurementDisabledHint :disabled="Number(target.available)<=0&&!chosen(target)" reason="该产品已全部分配，没有可下发数量。"><input type="checkbox" :aria-label="'选择'+target.name" :checked="Boolean(chosen(target))" :disabled="Number(target.available)<=0&&!chosen(target)" v-bind="selection.bind(target)"/></ProcurementDisabledHint></td>
          <td><strong>{{target.name}}</strong><small>{{target.itemCode}}<template v-if="target.model"> · {{target.model}}</template></small>
            <span v-if="['loading','not_loaded'].includes(target.materialStatus)" class="ws-assembly-kit-state" role="status">齐套及预计到料计算中…</span>
            <span v-else-if="target.materialStatus==='error'" class="ws-assembly-kit-state"><span role="alert">{{target.materialStatusError||'物料状态读取失败'}}</span> <button class="pm-link" type="button" :aria-label="'重试'+target.name+'物料状态'" @click="emit('retry-material-status',target)">重试</button></span>
            <span v-else-if="target.materialStatus==='unavailable'" class="ws-assembly-kit-state">{{target.materialStatusReason||'暂无法计算物料状态'}}</span>
            <span v-else-if="target.readyQuantity!=null" class="ws-assembly-kit-state">{{Number(target.readyQuantity)>=Number(target.requiredQuantity)?'物料已齐套':'待物料齐套'}}<template v-if="target.materialStatus==='complete'"> · {{target.arrivalState==='ready'?'用料已齐备':target.arrivalDate?'预计到料 '+target.arrivalDate:target.arrivalReason||'预计到料待定'}}</template></span>
          </td>
          <td class="ws-assembly-quantity">{{quantity(target.requiredQuantity)}} {{target.unit}}</td><td class="ws-assembly-quantity">{{quantity(target.available)}} {{target.unit}}</td>
          <template v-if="chosen(target)">
            <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'quantity'].join('.'), value: chosen(target).quantity, identity: chosen(target) }" v-model="chosen(target).quantity" :aria-label="prototypeLayout?'本次任务数量':'数量'" type="number" :min="prototypeLayout?'0.000001':'0.0001'" :step="prototypeLayout?'0.000001':'0.0001'" required/></td>
            <template v-if="prototypeLayout"><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'levelPath'].join('.'), value: chosen(target).levelPath, identity: chosen(target) }" v-model="chosen(target).levelPath" aria-label="装配BOM层次" maxlength="255"/></td><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'productionNumber'].join('.'), value: chosen(target).productionNumber, identity: chosen(target) }" v-model="chosen(target).productionNumber" aria-label="生产任务号" maxlength="100"/></td></template><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'arrivalDate'].join('.'), value: chosen(target).arrivalDate, identity: chosen(target) }" v-model="chosen(target).arrivalDate" aria-label="到料日期" type="date" @input="emit('arrival-edited',chosen(target))"/></td>
            <td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'dueDate'].join('.'), value: chosen(target).dueDate, identity: chosen(target) }" v-model="chosen(target).dueDate" aria-label="纳期" type="date" required/></td>
            <td v-if="prototypeLayout"><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'remark'].join('.'), value: chosen(target).remark, identity: chosen(target) }" v-model="chosen(target).remark" aria-label="明细备注" maxlength="2000"/></td>
          </template>
          <td v-else :colspan="prototypeLayout?6:3" class="ws-assembly-unselected">{{Number(target.available)<=0?'已全部分配':'勾选产品后填写数量与纳期'}}</td>
        </tr></tbody>
      </table>
    </div>
    <p v-else class="ws-assembly-help">当前订单没有需要装配的自制产品。</p>
    <p class="ws-assembly-help">可分批下发；已下发的数量不会重复计算。</p>
  </section>
</template>
