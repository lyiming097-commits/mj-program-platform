<script setup>
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import {computed,nextTick,onBeforeUnmount,ref,watch} from 'vue';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import UnsavedChangesDialog from '../UnsavedChangesDialog.vue';
import WorkshopIssueRoutes from './WorkshopIssueRoutes.vue';
import {apiPost} from '../../api.js';
import {commandId} from '../../data/workshop-gateway.js';
const validation = createValidationGate(), fieldErrors = ref({});
const props=defineProps({context:Object,task:Object,suspended:Boolean});
const emit=defineEmits(['converted','dirty-change','busy-change']);
const open=ref(false),draft=ref(null),initial=ref(''),busy=ref(false),error=ref(''),confirmLeave=ref(false);
const dirty=computed(()=>Boolean(open.value&&draft.value&&JSON.stringify(draft.value)!==initial.value));
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});watch(busy,value=>emit('busy-change',value));
function begin(){draft.value={routeSignature:props.context.conversion.routeSignature,routes:props.context.conversion.routes.map(x=>({lineId:x.lineId,steps:x.steps.map(s=>({processCode:s.processCode}))}))};initial.value=JSON.stringify(draft.value);open.value=true;error.value='';}
function close(){if(busy.value)return;if(dirty.value)confirmLeave.value=true;else open.value=false;}
function discard(){confirmLeave.value=false;open.value=false;}
let pending=null;
async function convert(){if (!validation.validate()) return;if(busy.value)return;busy.value=true;error.value='';let nextId;try{const {workshops,...body}=draft.value;pending||={...body,expectedVersion:props.task.version,operationId:commandId()};const result=await apiPost(`/api/production-scheduling/workshops/tasks/${props.task.id}/convert-routing`,pending);pending=null;open.value=false;emit('dirty-change',false);nextId=result.item.id;}catch(e){pending=null;fieldErrors.value=serverFieldErrors(e);error.value=e.message;}finally{busy.value=false;}if(nextId){await nextTick();emit('converted',nextId);}}
defineExpose({discard});onBeforeUnmount(()=>{emit('dirty-change',false);emit('busy-change',false);});
</script>
<template><div class="ws-conversion"><span class="ws-badge">历史计算口径</span><button class="pm-button" @click="begin">采用逐工序排产</button><p class="pm-muted">整条执行链未报工、未交接、未关联仓储或领料时，可核对并转换工艺。</p></div><BusinessDialog :validation="{ gate: validation, errors: fieldErrors, rules: () => draft.routes.map((route,index) => ({ key: `routes.${index}.steps`, value: route.steps, required: true, label: `第 ${index+1} 条生产明细的工序` })) }" v-if="open" open title="转换为逐工序排产" wide :busy="busy" :suspended="suspended||confirmLeave" @close="close"><div class="pm-dialog-body"><WorkshopIssueRoutes :source="context.conversion" :draft="draft"/><p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p></div><footer class="pm-dialog-footer"><ProcurementDisabledHint  :disabled="busy" :reason="'正在办理操作，请稍候再试。'"><button class="pm-button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="busy" :reason="busy?'正在转换，请稍候':'请为每条生产明细确认至少一道工序'"><button class="pm-button pm-primary" :disabled="busy" data-validation-submit @click="convert">确认转换整条执行链</button></ProcurementDisabledHint></footer></BusinessDialog><UnsavedChangesDialog :open="confirmLeave" title="是否放弃修改" message="本次工艺路线尚未确认。" cancel-text="继续编辑" confirm-text="确认放弃" @cancel="confirmLeave=false" @confirm="discard"/></template>
