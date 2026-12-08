<script setup>
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import LocalFileField from './LocalFileField.vue';
import UrgeCards from './UrgeCards.vue';
import { ROLES } from '../../domain/constants.js';
import { urgeLists } from '../../domain/urges.js';
const props=defineProps({draft:Object,errors:Object,complete:Boolean,mine:Boolean,state:Object,tab:String,task:Object});
const emit=defineEmits(['tab-change','action']);
const lists=computed(()=>urgeLists(props.state,props.task?.id,props.draft.nodeId||'purchase'));
const tabs=computed(()=>props.mine?[['sent','我发出去的催办'],['received','别人催我的'],['done','已办结']]:[['new','本次催办'],['current','当前催办'],['history','历史催办']]);
const title=computed(()=>({sent:'我发出去的催办',received:'别人催我的',done:'已办结催办',current:'当前催办',history:'历史催办'})[props.tab]||'当前催办');
const empty=computed(()=>({sent:'当前没有你发出的未办结催办。',received:'当前没有别人催你的未办结事项。',done:'暂无已办结催办。',history:'暂无已办结的历史催办。'})[props.tab]||'当前没有正在执行的催办。');
</script>
<template>
 <div class="pm-dialog-body">
  <template v-if="!complete">
   <div class="pm-segmented" role="tablist" aria-label="催办分类"><button v-for="[id,label] in tabs" :key="id" type="button" role="tab" :aria-selected="tab===id" :class="{active:tab===id}" @click="emit('tab-change',id)">{{label}}<template v-if="id!=='new'"> {{lists[id].length}}</template></button></div>
   <div v-if="tab==='new'" class="pm-form-grid">
    <section><h3>本次催办</h3><p class="pm-muted">{{task?.id}} · {{task?.name}} · 备料</p>
     <FormField label="催办人员" :error="errors.to"><PlatformSearchSelect v-validation-field="{ key: 'to', value: draft.to }" v-model="draft.to" :options="ROLES.map(role=>({value:role.name,label:role.label+'：'+role.name}))" aria-label="催办人员" :menu-z-index="180"/></FormField>
     <FormField label="要求办结时间（可不填）" :error="errors.dueDate"><input v-validation-field="{ key: 'dueDate', value: draft.dueDate }" v-model="draft.dueDate" type="date" :max="task?.due"/></FormField>
     <FormField label="催办内容" :error="errors.content"><textarea v-validation-field="{ key: 'content', value: draft.content }" v-model="draft.content" rows="5" placeholder="填写本次需要对方处理的事项、背景、要求和注意点。"/></FormField>
     <LocalFileField v-validation-field="{ key: 'files', value: draft.files }" v-model="draft.files"/>
    </section>
    <section><h3>当前催办</h3><UrgeCards :tickets="lists.current" empty-text="当前没有正在执行的催办。" :writable="state.context.account!=='all'" @action="(kind,payload)=>emit('action',kind,payload)"/></section>
   </div>
   <section v-else><h3>{{title}}</h3><UrgeCards :tickets="lists[tab]||[]" :empty-text="empty" :writable="state.context.account!=='all'" :show-complete="['current','received'].includes(tab)" @action="(kind,payload)=>emit('action',kind,payload)"/></section>
  </template>
  <template v-else>
   <dl class="pm-fields-grid"><div><dt>催办编号</dt><dd>{{draft.ticketId}} · 备料</dd></div><div><dt>关联订单</dt><dd>{{task?.id}} · {{task?.customer||task?.name}}</dd></div><div><dt>发起人 / 接收人</dt><dd>{{draft.from}} → {{draft.to}} · {{draft.createdAt}}</dd></div></dl>
   <FormField label="催办内容"><textarea v-validation-field="{ key: 'content', value: draft.content }" :value="draft.content" readonly/></FormField>
   <FormField label="办结说明（可不填）"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="4" placeholder="可填写处理结果、遗留事项或沟通说明。不填写也可以直接确认办结。"/></FormField>
  </template>
 </div>
</template>
