<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {ref,watch} from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import AssemblyTaskSheetFields from './AssemblyTaskSheetFields.vue';
import {createValidationGate} from '../../validation/validation-gate.js';
import {assemblySheetRules} from '../../validation/workshop-rules.js';
const props=defineProps({embedded:Boolean,prototypeLayout:Boolean,form:Object,busy:Boolean,suspended:Boolean,people:Array,targets:Array,groups:Array,error:String,fieldErrors:Object,validationGate:Object});
const emit=defineEmits(['close','submit','dirty-change','retry-material-status']);
const draft=ref(JSON.parse(JSON.stringify(props.form.draft))),baseline=JSON.stringify(draft.value),validation=props.validationGate||createValidationGate();
watch(()=>JSON.stringify(draft.value)!==baseline,v=>emit('dirty-change',v),{immediate:true,flush:'sync'});
function discard(){draft.value=JSON.parse(baseline);emit('dirty-change',false);}
defineExpose({discard});
function submit(){if(!props.busy&&validation.validate())emit('submit',draft.value);}
</script>
<template>
 <BusinessDialog open wide :title="form.sheet?'编辑装配任务单':'编制装配任务单'" :busy="busy" :suspended="suspended" panel-class="ws-assembly-dialog" @close="emit('close')">
  <form v-form-validation="{gate:validation,errors:fieldErrors,rules:()=>assemblySheetRules(draft)}" class="ws-command-form" @submit.prevent="submit">
   <ProcurementDisabledHint :disabled="busy" :reason="'正在保存任务单，请稍候。'"><fieldset :disabled="busy" class="ws-form-body"><p v-if="form.ledgerName" class="pm-muted">公司账套：{{form.ledgerName}}（只读）</p><AssemblyTaskSheetFields :draft="draft" :targets="targets" :groups="[]" :people="people" :busy="busy" :prototype-layout="prototypeLayout" @retry-material-status="emit('retry-material-status',$event)"/><p class="pm-muted">接收车间为生产端装配车间；实际装配小组、工艺与用料由生产端安排。</p></fieldset></ProcurementDisabledHint>
   <p v-if="error" role="alert" class="ws-form-error">{{error}}</p>
   <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" :reason="'正在保存任务单，请稍候。'"><button class="pm-button" type="button" :disabled="busy" @click="emit('close')">取消编辑</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" :reason="'正在保存任务单，请稍候。'"><button class="pm-button pm-primary" type="submit" :disabled="busy">{{busy?'正在保存…':'保存任务单'}}</button></ProcurementDisabledHint></footer>
  </form>
 </BusinessDialog>
</template>
<style src="../../styles/assembly-task-sheet.css"></style>
