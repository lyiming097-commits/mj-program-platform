<script setup>
import { computed } from 'vue';
import { tableFields } from '../../domain/progress-table.js';
import StatusBadge from './StatusBadge.vue';
const props=defineProps({row:Object,table:Object,identityOnly:Boolean,fieldsOnly:Boolean});const emit=defineEmits(['source']);
const groups=computed(()=>{const fields=tableFields(props.table);return [...new Set(fields.map(f=>f.group))].map(group=>({group,fields:fields.filter(f=>f.group===group)}));});
</script>
<template><template v-if="row"><section v-if="!fieldsOnly" class="pm-info-section pm-record-detail"><div class="pm-section-heading"><div v-if="!identityOnly"><h3>{{row.docNo}} / 记录详情</h3><p>{{row.product}} · {{row.code||'未注明'}}</p></div><button type="button" class="pm-link" @click="emit('source')">查看来源任务单</button></div><dl class="pm-fields-grid"><div><dt>客户</dt><dd>{{row.customer}}</dd></div><div><dt>生产状态</dt><dd><StatusBadge :value="row.production"/></dd></div><div><dt>客户交期</dt><dd>{{row.due||'未填写'}}</dd></div></dl></section><section v-for="section in identityOnly?[]:groups" :key="section.group" class="pm-info-section pm-record-group"><h3>{{section.group}}</h3><dl class="pm-fields-grid"><div v-for="field in section.fields" :key="field.key" :data-field="field.key"><dt>{{field.label}}</dt><dd><StatusBadge v-if="['select','person'].includes(field.type)&&row[field.key]!==''&&row[field.key]!=null" :value="String(row[field.key])"/><span v-else>{{row[field.key]??'—'}}</span></dd></div></dl></section></template></template>
