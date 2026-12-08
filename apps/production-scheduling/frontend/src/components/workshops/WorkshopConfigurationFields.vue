<script setup>
import {computed} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import Filter from '../procurement/ProcurementFilterControl.vue';
const props=defineProps({draft:Object,prototypeLayout:Boolean,people:{type:Array,default:()=>[]}});
const peopleOptions=computed(()=>props.people.map(x=>({value:x.userId,label:x.name})));
const groups=computed(()=>props.draft.resources.filter(x=>x.id&&x.enabled).map(x=>({value:x.id,label:x.name}))); 
</script>
<template>
 <section v-if="draft.issueDefaults" class="pm-info-section" aria-label="自动下达默认配置">
  <h3>自动下达默认配置</h3><p class="pm-muted">供采购备料确认核对。组长及小组未配置时，对应任务保留为待下达。</p>
  <div class="pm-form-grid"><label class="pm-field">默认车间组长<PlatformSearchSelect v-model="draft.issueDefaults.leaderUserId" :options="peopleOptions" aria-label="默认车间组长" :menu-z-index="180"/></label>
  <label v-if="draft.workshopCode==='assembly'" class="pm-field">默认装配小组<Filter v-model="draft.issueDefaults.groupId" :options="groups" aria-label="默认装配小组"/></label></div>
 </section>
 <div class="pm-form-grid"><label class="pm-field">车间人数<input v-validation-field="{ key: 'staff', value: draft.staff }" v-model.number="draft.staff" type="number" min="1" required/></label><label class="pm-field">每日工时<input v-validation-field="{ key: 'dailyHours', value: draft.dailyHours }" v-model="draft.dailyHours" type="number" min="0.0001" max="24" step="0.0001" required/></label><label class="pm-field">其他工序延续时间（天）<input v-validation-field="{ key: 'continuationDays', value: draft.continuationDays }" v-model="draft.continuationDays" type="number" min="0" step="0.0001" required/></label><label class="pm-field">短板工序<input v-validation-field="{ key: 'shortProcessName', value: draft.shortProcessName }" v-model="draft.shortProcessName" maxlength="100"/></label><label class="pm-field">完成比例下限（含）<input v-validation-field="{ key: 'minPercent', value: draft.minPercent }" v-model="draft.minPercent" type="number" min="100" step="0.0001" required/></label><label class="pm-field">完成比例上限（不含）<input v-validation-field="{ key: 'maxPercent', value: draft.maxPercent }" v-model="draft.maxPercent" type="number" min="100.0001" step="0.0001" required/></label></div>
 <template v-if="draft.workshopCode==='assembly'">
  <h3>装配小组</h3>
  <div v-for="(group,index) in draft.resources" :key="group.id||index" class="ws-config-row"><label class="pm-field">小组名称<input v-validation-field="{ key: ['resources',index,'name'].join('.'), value: group.name, identity: group }" v-model="group.name" maxlength="100" required/></label><label class="pm-field">人数<input v-validation-field="{ key: ['resources',index,'staff'].join('.'), value: group.staff, identity: group }" v-model.number="group.staff" type="number" min="1" required/></label><label><input v-validation-field="{ key: ['resources',index,'enabled'].join('.'), value: group.enabled, identity: group }" v-model="group.enabled" type="checkbox"/>启用</label><button type="button" class="pm-button pm-small" @click="draft.resources.splice(index,1)">删除</button></div>
  <button class="pm-button" type="button" @click="draft.resources.push({name:'',staff:1,enabled:false})">增加小组</button>
 </template>
</template>
