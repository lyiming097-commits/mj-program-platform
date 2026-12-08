<script setup>
import { useListRangeSelection, useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { PlatformSearchSelect } from '@platform-ui';
import {quantity} from '../../data/workshop-presentation.js';
import { useAssemblySheetFields } from '../../composables/useAssemblySheetFields.js';
const props=defineProps({draft:Object,targets:Array,groups:Array,people:Array});
const { orders, lines, personOptions, toggle, chosen } = useAssemblySheetFields(props, () => true);
const selection = useListRangeSelection(() => lines.value, {
  key: row => row.key,
  selected: row => Boolean(chosen(row)),
  eligible: row => Boolean(chosen(row)) || Number(row.available) > 0,
  update: toggle,
  scope: () => [props.draft, props.draft.taskId],
});
const purposeOptions = ['发货生产', '常规备库', '销售预订单'];
const purposeSelection = useListValueRangeSelection(() => purposeOptions, {
  key: value => value,
  values: () => props.draft.purposeText.split('、').filter(Boolean),
  setValues: values => { props.draft.purposeText = values.join('、'); },
  scope: () => props.draft,
});
</script>
<template>
 <div class="pm-form-grid"><label class="pm-field">来源订单<PlatformSearchSelect v-validation-field="{ key: 'taskId', value: draft.taskId }" v-model="draft.taskId" :options="orders" aria-label="装配来源订单" :menu-z-index="180" :required="true"/></label><label class="pm-field">制单日期<input v-validation-field="{ key: 'documentDate', value: draft.documentDate }" v-model="draft.documentDate" type="date" required/></label><label class="pm-field">合同名称<input v-validation-field="{ key: 'contractName', value: draft.contractName }" v-model="draft.contractName" maxlength="255" required/></label><label class="pm-field">订单编号<input v-validation-field="{ key: 'orderNumber', value: draft.orderNumber }" v-model="draft.orderNumber" maxlength="100" required/></label><label class="pm-field">装配车间组长<PlatformSearchSelect v-validation-field="{ key: 'leaderUserId', value: draft.leaderUserId }" v-model="draft.leaderUserId" :options="personOptions" aria-label="装配组长" :menu-z-index="180" :required="true"/></label><label class="pm-field">任务单编制<PlatformSearchSelect v-validation-field="{ key: 'compilerUserId', value: draft.compilerUserId }" v-model="draft.compilerUserId" :options="personOptions" aria-label="装配编制人" :menu-z-index="180" :required="true"/></label></div>
 <fieldset class="ws-choice-set"><legend>任务类型</legend><label v-for="(name,key) in {standard:'标准',custom:'定制',sample:'样品'}" :key="key" class="ws-choice"><input v-validation-field="{ key: 'taskType', value: draft.taskType }" v-model="draft.taskType" type="radio" :value="key"/>{{name}}</label></fieldset>
 <fieldset v-validation-field="{key:'purposes',value:draft.purposeText.split(/[、,，]/).map(value=>value.trim()).filter(Boolean),label:'生产用途'}" class="ws-choice-set"><legend>生产用途</legend><label v-for="name in purposeOptions" :key="name" class="ws-choice"><input type="checkbox" :checked="draft.purposeText.split('、').includes(name)" v-bind="purposeSelection.bind(name)"/>{{name}}</label></fieldset>
 <h3>产品明细 <small>可分批下发；已下发的数量不会重复计算。</small></h3>
 <div v-validation-field="{key: 'lines',value:draft.lines,label:'装配产品明细'}" class="ws-table-scroll" tabindex="0" aria-label="装配任务单产品明细"><table class="ws-table"><thead><tr><th>选择</th><th>产品 / 编码 / 型号</th><th>订单数量</th><th>可下发数量</th><th>本次任务数量</th><th>层次</th><th>到料日期</th><th>生产任务单号</th><th>纳期</th><th>备注</th></tr></thead><tbody><tr v-for="target in lines" :key="target.key" class="ws-assembly-line-row"><td><ProcurementDisabledHint :disabled="Number(target.available)<=0&&!chosen(target)" reason="该产品已全部分配，没有可下发数量。"><input type="checkbox" :aria-label="'选择'+target.name" :checked="Boolean(chosen(target))" :disabled="Number(target.available)<=0&&!chosen(target)" v-bind="selection.bind(target)"/></ProcurementDisabledHint></td><td><strong>{{target.name}}</strong><small>{{target.itemCode}} / {{target.model}}</small><span>{{Number(target.readyQuantity||0)>=Number(target.requiredQuantity)?'物料已齐套':'待物料齐套'}}</span></td><td>{{quantity(target.requiredQuantity)}} {{target.unit}}</td><td>{{quantity(target.available)}} {{target.unit}}</td><template v-if="chosen(target)"><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'quantity'].join('.'), value: chosen(target).quantity, identity: chosen(target) }" v-model="chosen(target).quantity" aria-label="本次任务数量" type="number" min="0.000001" step="0.000001" required/></td><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'levelPath'].join('.'), value: chosen(target).levelPath, identity: chosen(target) }" v-model="chosen(target).levelPath" aria-label="装配BOM层次" maxlength="255"/></td><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'arrivalDate'].join('.'), value: chosen(target).arrivalDate, identity: chosen(target) }" v-model="chosen(target).arrivalDate" aria-label="到货日期" type="date"/></td><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'productionNumber'].join('.'), value: chosen(target).productionNumber, identity: chosen(target) }" v-model="chosen(target).productionNumber" aria-label="生产任务号" maxlength="100"/></td><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'dueDate'].join('.'), value: chosen(target).dueDate, identity: chosen(target) }" v-model="chosen(target).dueDate" aria-label="纳期" type="date" required/></td><td><input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'remark'].join('.'), value: chosen(target).remark, identity: chosen(target) }" v-model="chosen(target).remark" aria-label="明细备注" maxlength="2000"/></td></template><template v-else><td colspan="6">未选择</td></template></tr></tbody></table></div>
 <p v-if="!lines.length" class="pm-muted">当前订单没有需要装配的自制产品。</p><p class="pm-muted">任务单下发后由装配车间查看；产品物料齐套后可登记装配完成。</p><label class="pm-field">其他说明<textarea v-validation-field="{ key: 'notes', value: draft.notes }" v-model="draft.notes" aria-label="总体备注" maxlength="10000"/></label>
</template>
