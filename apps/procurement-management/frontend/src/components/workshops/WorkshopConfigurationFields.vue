<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
const props = defineProps({draft:Object,prototypeLayout:Boolean});
const enabledSelection = useListRangeSelection(() => props.draft.resources || [], {
  key: group => group.id || `new-${props.draft.resources.indexOf(group)}`,
  selected: group => group.enabled,
  update: (group, checked) => { group.enabled = checked; },
  scope: () => props.draft,
});
</script>
<template>
 <div class="pm-form-grid"><label class="pm-field">车间人数<input v-validation-field="{ key: 'staff', value: draft.staff }" v-model.number="draft.staff" type="number" min="1" required/></label><label class="pm-field">每日工时<input v-validation-field="{ key: 'dailyHours', value: draft.dailyHours }" v-model="draft.dailyHours" type="number" min="0.0001" max="24" step="0.0001" required/></label><label class="pm-field">其他工序延续时间（天）<input v-validation-field="{ key: 'continuationDays', value: draft.continuationDays }" v-model="draft.continuationDays" type="number" min="0" step="0.0001" required/></label><label class="pm-field">短板工序<input v-validation-field="{ key: 'shortProcessName', value: draft.shortProcessName }" v-model="draft.shortProcessName" maxlength="100"/></label><label class="pm-field">完成比例下限（含）<input v-validation-field="{ key: 'minPercent', value: draft.minPercent }" v-model="draft.minPercent" type="number" min="100" step="0.0001" required/></label><label class="pm-field">完成比例上限（不含）<input v-validation-field="{ key: 'maxPercent', value: draft.maxPercent }" v-model="draft.maxPercent" type="number" min="100.0001" step="0.0001" required/></label></div>
 <template v-if="draft.workshopCode==='assembly'">
  <h3>装配小组</h3>
  <div v-for="(group,index) in draft.resources" :key="group.id||index" class="ws-config-row"><label class="pm-field">小组名称<input v-validation-field="{ key: ['resources',index,'name'].join('.'), value: group.name, identity: group }" v-model="group.name" maxlength="100" required/></label><label class="pm-field">人数<input v-validation-field="{ key: ['resources',index,'staff'].join('.'), value: group.staff, identity: group }" v-model.number="group.staff" type="number" min="1" required/></label><label><input v-validation-field="{ key: ['resources',index,'enabled'].join('.'), value: group.enabled, identity: group }" v-bind="enabledSelection.bind(group)" :checked="group.enabled" type="checkbox"/>启用</label><button type="button" class="pm-button pm-small" @click="draft.resources.splice(index,1)">删除</button></div>
  <button class="pm-button" type="button" @click="draft.resources.push({name:'',staff:1,enabled:false})">增加小组</button>
 </template>
</template>
