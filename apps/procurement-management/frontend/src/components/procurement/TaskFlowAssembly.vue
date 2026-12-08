<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {createAssemblyMaterialStatusLoader} from '../../data/assembly-material-status.js';
import {loginSessionIdentityKey} from '@platform-ui/session-keepalive.js';
import {loadLoginSession,LOGIN_SESSION_CHANGE_EVENT} from '../../session.js';
import AssemblySheets from '../workshops/AssemblySheets.vue';
import WorkshopCommandDialog from '../workshops/WorkshopCommandDialog.vue';
import ProductionTaskSheetIssueDialog from '../workshops/ProductionTaskSheetIssueDialog.vue';
import {pendingAssemblyLines,taskSheetStatus} from '../../domain/task-sheet-presentation.js';
import {createWorkshopGateway} from '../../data/workshop-gateway.js';
import {workshopForm,workshopInput} from '../../data/workshop-forms.js';
import {printAssembly,exportAssembly} from '../../data/assembly-task-sheet-output.js';
import {canUseBusiness} from '../../domain/access.js';
import {serverFieldErrors} from '../../domain/form-validation.js';
const props=defineProps({task:Object,state:Object,detail:Object,productId:String,writable:Boolean,suspended:Boolean,command:Function,requestLeave:Function});
const emit=defineEmits(['dirty-change','reload','covered-change']);
const gateway=createWorkshopGateway(),selectedId=ref(''),form=ref(null),formDirty=ref(false),busy=ref(false),error=ref(''),fieldErrors=ref({}),targets=ref([]),dispatchSheet=ref(null),dispatchLineIds=ref([]);
const materialStatus=createAssemblyMaterialStatusLoader(gateway.read);
let candidateFlight;
function cancelReads(){candidateFlight?.abort();candidateFlight=null;materialStatus.cancel();}
function resetReads(){cancelReads();form.value=null;formDirty.value=false;error.value='';busy.value=false;}
let sessionIdentity=loginSessionIdentityKey(loadLoginSession());
function sessionChanged(){const next=loginSessionIdentityKey(loadLoginSession());if(next!==sessionIdentity){sessionIdentity=next;resetReads();}}
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);
onBeforeUnmount(()=>{cancelReads();window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT,sessionChanged);});
watch(()=>[props.task.id,props.task.accountId,props.state.context.userId,props.state.context.actorUserId,props.state.context.sessionId],resetReads);
watch(()=>form.value,value=>{if(!value)materialStatus.cancel();});
const sheets=computed(()=>props.detail?.taskFlow?.assemblySheets||[]);
const selected=computed(()=>sheets.value.find(s=>s.id===selectedId.value));
const canEdit=computed(()=>props.writable&&Boolean(props.task.receivedAt)&&canUseBusiness(props.state));
const people=computed(()=>props.state.server?.people?.employees||[]);
watch(()=>formDirty.value||busy.value,v=>emit('dirty-change',v),{flush:'sync'});
watch(()=>!!(form.value||selectedId.value||dispatchSheet.value),v=>emit('covered-change',v),{flush:'sync'});
function discard(){if(busy.value)return;cancelReads();form.value=null;formDirty.value=false;selectedId.value='';dispatchSheet.value=null;error.value='';}
defineExpose({discard});
function guard(fn){if(busy.value)return;if(props.requestLeave)props.requestLeave(fn);else fn();}
async function action(kind,context={}){
 if(busy.value)return;error.value='';
 if(kind==='dispatch'){if(!canEdit.value)return;dispatchSheet.value=context.sheet;dispatchLineIds.value=context.lineIds||pendingAssemblyLines(context.sheet).map(line=>line.id);return;}
 if(kind==='print'||kind==='export-assembly'){busy.value=true;try{await(kind==='print'?printAssembly(context.sheet):exportAssembly(context.sheet));}catch(e){error.value=e.message;}finally{busy.value=false;}return;}
 if(kind!=='assembly'||!canEdit.value)return;
 guard(async()=>{cancelReads();const flight=candidateFlight=new AbortController();busy.value=true;try{
  const params={taskId:props.task.id,ledgerId:props.task.accountId};
  const rows=await gateway.all('assembly/targets',{...params,includeMaterialStatus:false},{signal:flight.signal});
  if(candidateFlight!==flight||flight.signal.aborted)return;
  targets.value=rows;
  form.value={...workshopForm('assembly',context,{people:people.value,userId:props.state.context.userId,targets:targets.value}),ledgerId:props.task.accountId,ledgerName:ledgerName.value};fieldErrors.value={};
  materialStatus.load(targets.value,params);
 }catch(e){if(candidateFlight===flight&&!flight.signal.aborted)error.value=e.message;}finally{if(candidateFlight===flight){candidateFlight=null;busy.value=false;}}});
}
async function submit(draft){if(busy.value)return;busy.value=true;error.value='';try{
 const result=await gateway.send(form.value.path,workshopInput(form.value,draft,targets.value));form.value=null;formDirty.value=false;selectedId.value=result.id;emit('reload');
 }catch(e){fieldErrors.value=serverFieldErrors(e);error.value=e.message;}finally{busy.value=false;}}
function dispatchUpdated(next){if(selected.value){const before=JSON.stringify(selected.value.dispatches||[]);Object.assign(selected.value,next);if(before!==JSON.stringify(next.dispatches||[]))emit('reload');}}
const ledgerName=computed(()=>(props.state.server?.ledgers||[]).find(row=>row.id===props.task.accountId)?.name||'');
</script>
<template>
 <section class="pm-info-section" aria-label="装配任务单"><div class="pm-section-heading"><div><h4>装配任务单</h4><p class="pm-muted">编制及下发任务单；工艺、领料和执行在生产排程办理。</p></div><ProcurementDisabledHint :disabled="!canEdit||busy" :reason="busy ? '正在读取或提交任务单，请稍候。' : '需要当前订单的采购办理权限。'"><button class="pm-button pm-primary" type="button" :disabled="!canEdit||busy" @click="action('assembly')">制作装配任务单</button></ProcurementDisabledHint></div>
  <p v-if="error&&!form" role="alert" class="pm-inline-warning">{{error}}</p><p v-if="!sheets.length" class="pm-muted">暂无装配任务单。</p>
  <ul class="pm-document-list"><li v-for="sheet in sheets" :key="sheet.id"><ProcurementDisabledHint :disabled="busy" reason="正在办理任务单，请稍候。"><button class="pm-link" type="button" :disabled="busy" @click="selectedId=sheet.id">{{sheet.number}}</button></ProcurementDisabledHint><span>{{sheet.lines.length}} 项 · {{taskSheetStatus(sheet)}}</span></li></ul>
 </section>
 <AssemblySheets :ledger-name="ledgerName" :source-order-number="task.source?.number||task.number" :customer="task.customer" :sheets="[]" :selected="selected" :can-edit="canEdit" :busy="busy" :error="!form?error:''" :suspended="suspended||!!form||!!dispatchSheet" @close="guard(()=>{selectedId='';formDirty=false})" @action="action" @dispatch-update="dispatchUpdated" @busy-change="busy=$event" @dirty-change="formDirty=$event"/>
 <WorkshopCommandDialog v-if="form" prototype-layout :key="form.draft.operationId" :form="form" :busy="busy" :suspended="suspended" :people="people" :targets="targets" :groups="[]" :error="error" :field-errors="fieldErrors" @retry-material-status="target=>materialStatus.retry(target.product.id,target.splitKey||'')" @close="guard(()=>{cancelReads();form=null;formDirty=false})" @submit="submit" @dirty-change="formDirty=$event"/>
 <ProductionTaskSheetIssueDialog v-if="dispatchSheet" :sheet="dispatchSheet" :line-ids="dispatchLineIds" kind="assembly" :suspended="suspended" @close="dispatchSheet=null" @issued="dispatchSheet=null;emit('reload')" @busy-change="busy=$event"/>
</template>
