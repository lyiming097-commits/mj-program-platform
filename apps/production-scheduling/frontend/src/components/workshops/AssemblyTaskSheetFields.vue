<script setup>
import { PlatformSearchSelect } from '@platform-ui';
import { CalendarDays, FileText, Hash, UserRound, Users } from '@lucide/vue';
import { useAssemblySheetFields } from '../../composables/useAssemblySheetFields.js';
import AssemblyTaskSheetLines from './AssemblyTaskSheetLines.vue';

const props = defineProps({ draft: Object, targets: Array, groups: Array, people: Array, prototypeLayout: Boolean });
const { orders, lines, personOptions, toggle, chosen } = useAssemblySheetFields(props, () => props.prototypeLayout);
function togglePurpose(name, checked) {
  const values = props.draft.purposeText.split('、').filter(Boolean);
  props.draft.purposeText = (checked ? [...values, name] : values.filter(value => value !== name)).join('、');
}
</script>

<template>
  <section class="ws-assembly-section" aria-label="订单信息">
    <div class="ws-assembly-section-heading"><h3>订单信息</h3></div>
    <div class="pm-form-grid ws-assembly-information">
      <label class="pm-field ws-assembly-source"><span><FileText :size="14" aria-hidden="true"/>来源订单</span><PlatformSearchSelect v-validation-field="{ key: 'taskId', value: draft.taskId }" v-model="draft.taskId" :options="orders" aria-label="装配来源订单" :menu-z-index="180" required/></label>
      <label class="pm-field ws-assembly-date"><span><CalendarDays :size="14" aria-hidden="true"/>制单日期</span><input v-validation-field="{ key: 'documentDate', value: draft.documentDate }" v-model="draft.documentDate" type="date" required/></label>
      <label class="pm-field ws-assembly-contract"><span><FileText :size="14" aria-hidden="true"/>合同名称</span><input v-validation-field="{ key: 'contractName', value: draft.contractName }" v-model="draft.contractName" maxlength="255" required/></label>
      <label class="pm-field ws-assembly-number"><span><Hash :size="14" aria-hidden="true"/>订单编号</span><input v-validation-field="{ key: 'orderNumber', value: draft.orderNumber }" v-model="draft.orderNumber" maxlength="100" required/></label>
      <template v-if="!prototypeLayout">
        <label class="pm-field ws-assembly-type"><span>任务类型</span><select v-validation-field="{ key: 'taskType', value: draft.taskType }" v-model="draft.taskType"><option value="standard">标准</option><option value="custom">定制</option><option value="sample">样品</option></select></label>
        <label class="pm-field ws-assembly-purpose"><span>生产用途</span><input v-validation-field="{ key: 'purposes', value: draft.purposeText }" v-model="draft.purposeText" placeholder="多项用、分隔" required/></label>
      </template>
    </div>
    <div v-if="prototypeLayout" class="ws-assembly-choices">
      <fieldset class="ws-choice-set"><legend>任务类型</legend><div><label v-for="(name,value) in {standard:'标准',custom:'定制',sample:'样品'}" :key="value" class="ws-choice"><input v-validation-field="{ key: 'taskType', value: draft.taskType }" v-model="draft.taskType" type="radio" :value="value"/>{{name}}</label></div></fieldset>
      <fieldset v-validation-field="{key:'purposes',value:draft.purposeText.split(/[、,，]/).map(value=>value.trim()).filter(Boolean),label:'生产用途'}" class="ws-choice-set"><legend>生产用途</legend><div><label v-for="name in ['发货生产','常规备库','销售预订单']" :key="name" class="ws-choice"><input type="checkbox" :checked="draft.purposeText.split('、').includes(name)" @change="togglePurpose(name,$event.target.checked)"/>{{name}}</label></div></fieldset>
    </div>
  </section>
  <section class="ws-assembly-section" aria-label="装配分工">
    <div class="ws-assembly-section-heading"><h3>装配分工</h3></div>
    <div class="pm-form-grid ws-assembly-assignment">
      <label class="pm-field"><span><Users :size="14" aria-hidden="true"/>装配小组</span><select v-validation-field="{ key: 'groupId', value: draft.groupId }" v-model="draft.groupId" required><option value="">请选择</option><option v-for="group in groups.filter(row=>row.enabled)" :key="group.id" :value="group.id">{{group.name}}</option></select></label>
      <label class="pm-field"><span><UserRound :size="14" aria-hidden="true"/>组长</span><PlatformSearchSelect v-validation-field="{ key: 'leaderUserId', value: draft.leaderUserId }" v-model="draft.leaderUserId" :options="personOptions" aria-label="装配组长" :menu-z-index="180" required/></label>
      <label class="pm-field"><span><UserRound :size="14" aria-hidden="true"/>编制人</span><PlatformSearchSelect v-validation-field="{ key: 'compilerUserId', value: draft.compilerUserId }" v-model="draft.compilerUserId" :options="personOptions" aria-label="装配编制人" :menu-z-index="180" required/></label>
    </div>
  </section>
  <AssemblyTaskSheetLines :draft="draft" :lines="lines" :chosen="chosen" :prototype-layout="prototypeLayout" :selected-count="draft.lines.length" @toggle="toggle"/>
  <section v-if="prototypeLayout" class="ws-assembly-section" aria-label="其他说明">
    <div class="ws-assembly-section-heading"><h3>其他说明</h3></div>
    <textarea v-validation-field="{ key: 'notes', value: draft.notes }" v-model="draft.notes" aria-label="总体备注" rows="2" maxlength="10000"/>
  </section>
</template>
