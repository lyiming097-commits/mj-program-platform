<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { PlatformSearchSelect } from '@platform-ui';
import { useAssemblySheetFields } from '../../composables/useAssemblySheetFields.js';
const props=defineProps({draft:Object,targets:Array,groups:Array,people:Array});
const { orders, lines, personOptions, toggle, chosen } = useAssemblySheetFields(props);
const selection = useListRangeSelection(() => lines.value, {
  key: row => row.key,
  selected: row => Boolean(chosen(row)),
  eligible: row => Boolean(chosen(row)) || Number(row.available) > 0,
  update: toggle,
  scope: () => [props.draft, props.draft.taskId],
});
</script>
<template>
 <div class="pm-form-grid"><label class="pm-field">来源订单<PlatformSearchSelect v-validation-field="{ key: 'taskId', value: draft.taskId }" v-model="draft.taskId" :options="orders" aria-label="装配来源订单" :menu-z-index="180" :required="true"/></label><label class="pm-field">制单日期<input v-validation-field="{ key: 'documentDate', value: draft.documentDate }" v-model="draft.documentDate" type="date" required/></label><label class="pm-field">合同名称<input v-validation-field="{ key: 'contractName', value: draft.contractName }" v-model="draft.contractName" maxlength="255" required/></label><label class="pm-field">订单编号<input v-validation-field="{ key: 'orderNumber', value: draft.orderNumber }" v-model="draft.orderNumber" maxlength="100" required/></label><label class="pm-field">任务类型<select v-validation-field="{ key: 'taskType', value: draft.taskType }" v-model="draft.taskType"><option value="standard">标准</option><option value="custom">定制</option><option value="sample">样品</option></select></label><label class="pm-field">生产用途<input v-validation-field="{ key: 'purposes', value: draft.purposeText }" v-model="draft.purposeText" placeholder="多项用、分隔" required/></label><label class="pm-field">组长<PlatformSearchSelect v-validation-field="{ key: 'leaderUserId', value: draft.leaderUserId }" v-model="draft.leaderUserId" :options="personOptions" aria-label="装配组长" :menu-z-index="180" :required="true"/></label><label class="pm-field">编制人<PlatformSearchSelect v-validation-field="{ key: 'compilerUserId', value: draft.compilerUserId }" v-model="draft.compilerUserId" :options="personOptions" aria-label="装配编制人" :menu-z-index="180" :required="true"/></label></div>
 <h3 v-validation-field="{key: 'lines',value:draft.lines,label:'装配产品明细'}">产品 / 拆分明细</h3><div v-for="target in lines" :key="target.key" class="ws-assembly-line"><label><ProcurementDisabledHint :disabled="Number(target.available)<=0&&!chosen(target)" reason="该产品已全部分配至装配任务单，没有可分配数量。"><input type="checkbox" :checked="Boolean(chosen(target))" :disabled="Number(target.available)<=0&&!chosen(target)" v-bind="selection.bind(target)"/></ProcurementDisabledHint>{{target.name}} · {{target.itemCode}} · 可下发 {{target.available}} {{target.unit}}</label><template v-if="chosen(target)"><label class="pm-field">数量<input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'quantity'].join('.'), value: chosen(target).quantity, identity: chosen(target) }" v-model="chosen(target).quantity" type="number" min="0.0001" step="0.0001" required/></label><label class="pm-field">纳期<input v-validation-field="{ key: ['lines',draft.lines.indexOf(chosen(target)),'dueDate'].join('.'), value: chosen(target).dueDate, identity: chosen(target) }" v-model="chosen(target).dueDate" type="date" required/></label></template></div><p v-if="!lines.length" class="pm-muted">当前订单没有需要装配的自制产品。</p>
</template>
