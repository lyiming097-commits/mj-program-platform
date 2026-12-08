<script setup>
import { loginSessionPrincipalKey } from "@/features/dingTalkSessionRecovery";
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { PresalesDatePicker as PlatformDatePicker } from "@/presalesSelects";
import { PresalesSearchSelect as PlatformSearchSelect } from "@/presalesSelects";
import { accountingApi, accountingUnavailable, wan } from '@/presalesAccountingApi';
import { taskApi, shanghaiDate } from '@/presalesTasksApi';
import { tableScrollEvents, tableClick } from '@/presalesTableScroll';
import ModalShell from '@/components/ModalShell.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import '@/presales-accounting.css';
const props=defineProps({projectId:{type:[String,Number],required:true},session:Object,active:{type:Boolean,default:true},suspended:Boolean});
const emit=defineEmits(['dirty-change','busy-change','changed']);
const data=ref(null),form=ref({designFee:'',grossProfit:'',owners:{}}),baseline=ref(''),loading=ref(false),busy=ref(false),error=ref(''),success=ref(''),people=ref([]),directoryError=ref(''),needsReload=ref(false);
const action=ref(null),confirmedDate=ref(shanghaiDate()),reason=ref(''),discardOpen=ref(false);
const identity=computed(()=>loginSessionPrincipalKey(props.session));
const dirty=computed(()=>Boolean(data.value)&&JSON.stringify(form.value)!==baseline.value || Boolean(reason.value));
const writable=computed(()=>data.value?.abilities?.canWrite===true);
const employeeOptions=computed(()=>people.value.map(p=>({value:String(p.userId),label:p.name,pinyin:p.pinyin,pinyinInitials:p.pinyinInitials,description:(p.departments||[]).map(d=>d.name).join(' / ')})));
const activeItems=computed(()=>Object.fromEntries((data.value?.confirmations||[]).filter(c=>!c.revokedAt).map(c=>[c.itemKey,c])));
let sequence=0,disposed=false,retry=null;
function seed(item){data.value=item;form.value={designFee:item.designFee??'',grossProfit:item.grossProfit??'',owners:Object.fromEntries(item.items.map(i=>[i.key,item.owners[i.key]?.userId||'']))};baseline.value=JSON.stringify(form.value);}
function discard(){if(baseline.value)form.value=JSON.parse(baseline.value);reason.value='';action.value=null;discardOpen.value=false;}
function amountLocked(field){return data.value?.items.some(i=>i.basisField===field&&activeItems.value[i.key]);}
async function load(){
  if(busy.value)return;
  const seq=++sequence,who=identity.value;loading.value=true;error.value=directoryError.value='';
  try{const result=await accountingApi.detail(props.projectId);if(disposed||seq!==sequence||who!==identity.value)return;seed(result.item);needsReload.value=false;
    if(result.item.abilities.canWrite){try{const directory=await taskApi.employees();if(seq===sequence&&who===identity.value)people.value=directory.employees||directory.items||[];}catch(e){if(seq===sequence)directoryError.value=e.message||'员工目录读取失败';}}
  }catch(e){if(seq===sequence){error.value=accountingUnavailable(e);if([403,404].includes(Number(e.status)))data.value=null;}}
  finally{if(seq===sequence)loading.value=false;}
}
function requestReload(){if(dirty.value)discardOpen.value=true;else void load();}
async function save(){
  if(!writable.value||busy.value||needsReload.value)return;
  busy.value=true;error.value=success.value='';const who=identity.value;
  try{const result=await accountingApi.update(props.projectId,{expectedRevision:data.value.revision,designFee:form.value.designFee===''?null:form.value.designFee,grossProfit:form.value.grossProfit===''?null:form.value.grossProfit,owners:form.value.owners});if(who!==identity.value||disposed)return;seed(result.item);success.value='核算资料已保存';emit('changed');}
  catch(e){if(who===identity.value){error.value=e.message;needsReload.value=Number(e.status)===409;}}
  finally{busy.value=false;}
}
function ask(item,record=null){if(dirty.value||busy.value||needsReload.value)return;action.value={item,record};confirmedDate.value=shanghaiDate();reason.value='';retry=null;}
async function apply(){
  if(!action.value||busy.value||!writable.value||needsReload.value)return;
  if(action.value.record&&!reason.value.trim()){error.value='请填写撤销原因';return;}
  if(!action.value.record&&!confirmedDate.value){error.value='请选择确认日期';return;}
  const content=JSON.stringify({key:action.value.item.key,record:action.value.record?.id,date:confirmedDate.value,reason:reason.value});
  if(!retry||retry.content!==content)retry={content,key:crypto.randomUUID()};
  busy.value=true;error.value=success.value='';const who=identity.value;
  try{const base={expectedRevision:data.value.revision,requestKey:retry.key};const result=action.value.record?await accountingApi.revoke(props.projectId,action.value.record.id,{...base,reason:reason.value}):await accountingApi.confirm(props.projectId,{...base,itemKey:action.value.item.key,confirmedDate:confirmedDate.value});if(who!==identity.value||disposed)return;seed(result.item);reason.value='';action.value=null;success.value='核算记录已更新';emit('changed');}
  catch(e){if(who===identity.value){error.value=e.message;needsReload.value=Number(e.status)===409;}}
  finally{busy.value=false;}
}
watch(dirty,v=>emit('dirty-change',v));watch(()=>busy.value||loading.value,v=>emit('busy-change',v));
watch(()=>[props.projectId,identity.value],()=>{sequence++;data.value=null;people.value=[];error.value=directoryError.value='';discard();void load();},{immediate:true});
onBeforeUnmount(()=>{disposed=true;sequence++;});defineExpose({discard});
</script>
<template>
<section class="as-accounting as-panel as-project-accounting" aria-label="项目金额核算" :aria-busy="loading||busy">
  <header class="as-accounting-head"><div><h2>项目金额核算</h2><p>单位：元；确认产值以万元展示。用于内部绩效统计。</p></div><button type="button" class="as-button as-button--secondary" :disabled="busy||loading" @click="requestReload">重新读取核算</button></header>
  <p v-if="loading" role="status">正在读取核算资料…</p><p v-if="error" role="alert" class="as-accounting-error">{{ error }}</p><p v-if="success" role="status">{{ success }}</p>
  <template v-if="data">
    <p v-if="!writable" class="as-accounting-note">核算资料由应用系统管理员维护和确认。</p>
    <p v-if="needsReload" class="as-accounting-note">资料已变化，当前输入已保留，请重新读取后核对。</p>
    <form class="as-accounting-form" @submit.prevent="save"><label>设计费（元）<input :value="form.designFee" @input="form.designFee=$event.target.value" aria-label="核算设计费（元）" type="number" min="0" step="0.01" :disabled="!writable||busy||loading||needsReload||amountLocked('designFee')"></label><label>毛利（元）<input :value="form.grossProfit" @input="form.grossProfit=$event.target.value" aria-label="核算毛利（元）" type="number" step="0.01" :disabled="!writable||busy||loading||needsReload||amountLocked('grossProfit')"></label><button v-if="writable" class="as-button as-button--primary" type="submit" :disabled="busy||loading||!dirty||needsReload">保存核算资料</button></form>
    <p class="as-accounting-note">金额独立维护，不覆盖 CRM 或商城费用。已确认项锁定对应基数及归属人，修改前须撤销。</p>
    <p v-if="directoryError" role="alert">{{ directoryError }} <button class="as-task-text-button" :disabled="busy||loading" @click="requestReload">重新读取目录</button></p>
    <div class="as-accounting-table" tabindex="0" role="region" aria-label="七项产值确认，可横向滚动" v-on="tableScrollEvents" @click.capture="tableClick"><table aria-label="项目产值确认明细"><thead><tr><th scope="col">确认项目</th><th scope="col">基数</th><th scope="col">比例</th><th scope="col">归属人</th><th scope="col">已确认（万元）</th><th scope="col">确认日期</th><th scope="col">操作</th></tr></thead><tbody><tr v-for="item in data.items" :key="item.key"><th scope="row">{{ item.label }}</th><td>{{ item.basisField==='designFee'?'设计费':'毛利' }}</td><td>{{ item.percent }}%</td><td><PlatformSearchSelect v-if="writable" v-model="form.owners[item.key]" :options="employeeOptions" :selected-label="data.owners[item.key]?.name||''" :aria-label="item.label+'归属人'" :disabled="busy||loading||needsReload||Boolean(activeItems[item.key])" :menu-z-index="90" /><span v-else>{{ data.owners[item.key]?.name||'未填写' }}</span></td><td>{{ activeItems[item.key]?wan(activeItems[item.key].amount):'未确认' }}</td><td>{{ activeItems[item.key]?.confirmedDate||'—' }}</td><td><button v-if="writable" type="button" class="as-task-text-button" :disabled="busy||loading||dirty||needsReload" :aria-label="(activeItems[item.key]?'撤销':'确认')+item.label" @click="ask(item,activeItems[item.key])">{{ activeItems[item.key]?'撤销确认':'确认产值' }}</button><span v-else>{{ activeItems[item.key]?'已确认':'待管理员确认' }}</span></td></tr></tbody></table></div>
    <details class="as-accounting-history"><summary>查看核算历史（{{ data.confirmations.length }} 条）</summary><ul><li v-for="record in data.confirmations" :key="record.id">{{ record.confirmedDate }} · {{ record.label }} · {{ record.ownerName }} · {{ wan(record.amount) }} 万元 · {{ record.revokedAt?'已撤销：'+record.revokeReason:'有效确认' }}<span>（确认人：{{ record.operator?.user_name||record.createdBy }}{{ record.operator?.actor_id&&record.operator.actor_id!==record.createdBy?'，代理操作：'+record.operator.actor_name:'' }}）</span></li></ul><p v-if="!data.confirmations.length">暂无确认记录</p></details>
  </template>
  <ModalShell :open="Boolean(action)" :title="action?.record?'撤销产值确认':'确认产值'" :busy="busy" :suspended="suspended||discardOpen" manage-focus @close="reason?discardOpen=true:action=null"><p>{{ action?.item.label }} · {{ action?.record?wan(action.record.amount)+' 万元':'将按已保存金额和归属人确认' }}</p><label v-if="action?.record">撤销原因<textarea v-model="reason" aria-label="撤销原因" maxlength="10000" :disabled="busy||loading" /></label><label v-else>确认日期<PlatformDatePicker v-model="confirmedDate" aria-label="产值确认日期" :disabled="busy||loading" :menu-z-index="180" /></label><p v-if="error" role="alert">{{ error }}</p><template #footer><button class="as-button as-button--secondary" :disabled="busy||loading" @click="reason?discardOpen=true:action=null">取消</button><button class="as-button" :class="action?.record?'as-button--danger':'as-button--primary'" :disabled="busy||needsReload" @click="apply">{{ busy?'正在处理…':'确认' }}</button></template></ModalShell>
  <UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen=false" @confirm="discard();load()" />
</section>
</template>
