<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,reactive,ref,watch} from 'vue';
import WarehouseDialog from '@/components/common/WarehouseDialog.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseDatePicker from '@/components/common/WarehouseDatePicker.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import BatchResult from './BatchResult.vue';
import {useWarehouseStore} from '@/data/warehouseStore.js';
import {currentOperatorName} from '@/data/currentOperator.js';
import {useBatchSubmission} from '@/composables/useBatchSubmission.js';
import {useDraftTransition} from '@/composables/useDraftTransition.js';
import {creationBatchErrors,creationBatchPayload} from '@/data/batchInboundCreation.js';
import FinanceDescriptionFields from '@/components/movements/FinanceDescriptionFields.vue';
import {describeQuantities} from '@/utils/quantities.js';
const props=defineProps({suspended:Boolean});
const emit=defineEmits(['close','saved','dirty-change','busy-change','open-record']);
const {state,actions}=useWarehouseStore();
const blankLine=()=>({id:crypto.randomUUID(),materialId:'',code:'',name:'',quantity:'1',unitCost:'',batchNo:'',locationId:''});
const blankGroup=()=>({id:crypto.randomUUID(),number:'未生成单号',warehouseId:'',date:state.meta.businessDate,ownerName:currentOperatorName(),note:'',partyName:'',sourceDisplay:'',confirmed:false,lines:[blankLine()]});
const groups=reactive([blankGroup()]);
const expandedGroups=ref(new Set(groups.map(group=>group.id)));
const snapshot=JSON.stringify(groups),confirmOpen=ref(false),attempted=ref(false),created=ref([]);
const {busy,uncertain,committed,leaveBlocked,error,submit:run}=useBatchSubmission();
const dirty=computed(()=>uncertain.value||(!committed.value&&snapshot!==JSON.stringify(groups)));
const transition=useDraftTransition({dirty,busy:leaveBlocked,confirmOpen});
const errors=computed(()=>attempted.value?creationBatchErrors(state,'other',groups):[]);
const invalid=(group,line,field)=>errors.value.some(row=>row.id===group.id&&row.lineId===line?.id&&row.field===field);
const groupErrors=group=>errors.value.filter(row=>row.id===group.id);
const groupStatus=group=>groupErrors(group).length?`存在 ${groupErrors(group).length} 项待修正`:group.confirmed?'已核对':'待核对';
const groupQuantitySummary=group=>{try{return describeQuantities(group.lines,line=>line.quantity);}catch{return '存在待修正数量';}};
function setExpanded(id,open){const next=new Set(expandedGroups.value);if(open)next.add(id);else next.delete(id);expandedGroups.value=next;}
function addGroup(){const group=blankGroup();groups.push(group);setExpanded(group.id,true);}
function removeGroup(index){const id=groups[index]?.id;groups.splice(index,1);if(id){const next=new Set(expandedGroups.value);next.delete(id);expandedGroups.value=next;}}
function addLine(group){group.lines.push(blankLine());group.confirmed=false;}
function syncMaterial(line,material){Object.assign(line,{code:material?.code||'',name:material?.name||'',specification:material?.specification||material?.spec||'',unit:material?.unit||''});}
watch(errors,next=>{const ids=new Set(next.map(row=>row.id).filter(Boolean));if(!ids.size)return;const expanded=new Set(expandedGroups.value);ids.forEach(id=>expanded.add(id));expandedGroups.value=expanded;},{deep:true});
watch(dirty,value=>emit('dirty-change',value));watch(leaveBlocked,value=>emit('busy-change',value),{flush:'sync'});
function closeNow(){emit('dirty-change',false);emit('close');}
function close(){if(uncertain.value)error.value='请求结果尚未确认，请原样重试核对后再关闭';transition.request(closeNow);}
async function submit(confirmation={}){attempted.value=true;const result=await run(()=>{if(creationBatchErrors(state,'other',groups).length)throw new Error('请修正以下单据或明细');return {...creationBatchPayload('other',groups),...confirmation};},actions.createInboundBatch);if(!result?.ok)return;created.value=result.records||[];emit('dirty-change',false);emit('saved',result);}
defineExpose({discardPendingChanges:()=>{if(leaveBlocked.value)return;transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : creationBatchErrors(state,'other',groups)[0]?.message || ''" :open="true" title="批量其他入库" subtitle="每个单据组分别创建草稿；核验、分配后才能确认入库" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||state.meta.companyId==='all'" :confirm-disabled-reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请完成必填信息并选择可办理明细'))" confirm-text="创建本批草稿" :confirmation="{ title: '确认创建本批其他入库草稿吗？', message: '确认后将按单据组保存草稿，后续核验和上架完成后才记账。', confirmText: '确认创建草稿' }" wide movement @close="close" @confirm="submit">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <ul v-if="errors.length&&!committed" class="wm-form-error" role="alert"><li v-for="(row,index) in errors" :key="index">{{ row.message }}</li></ul>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <BatchResult v-if="committed" :records="created" :source-count="groups.length" next="到货核验" @open-record="$emit('open-record',{kind:'inbound',record:$event})" />
    <WarehouseDisabledHint v-else :disabled="busy||uncertain" :reason="(busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))" region><fieldset  class="wm-batch-fields" :disabled="busy||uncertain">
      <WarehouseDisabledHint  :disabled="groups.length>=200" :reason="'每批最多添加 200 张入库单'"><button type="button" class="wm-secondary-button" :disabled="groups.length>=200" @click="addGroup">添加独立入库单</button></WarehouseDisabledHint>
      <details v-for="(group,index) in groups" :key="group.id" class="wm-drawer-section wm-other-batch-group" :open="expandedGroups.has(group.id)" @toggle="setExpanded(group.id,$event.currentTarget.open)">
        <summary class="wm-other-batch-group-heading">
          <span><strong>第 {{ index+1 }} 张入库单</strong><small>{{ groupQuantitySummary(group) }} · {{ groupStatus(group) }}</small></span>
          <WarehouseDisabledHint  :disabled="groups.length===1" :reason="'至少保留一张入库单'"><button type="button" class="wm-link-button" :disabled="groups.length===1" @click.stop="removeGroup(index)">删除本单</button></WarehouseDisabledHint>
        </summary>
        <div class="wm-other-batch-group-body">
        <div class="wm-form-grid">
          <label><WarehouseFieldLabel required>仓库</WarehouseFieldLabel><WarehouseEntitySelect required v-model="group.warehouseId" resource="master-data/warehouses" :label="`第${index+1}单仓库`" :unavailable="row=>row.status!=='在用'" @change="group.lines.forEach(row=>row.locationId='');group.confirmed=false" /></label>
          <label><WarehouseFieldLabel required>日期</WarehouseFieldLabel><WarehouseDatePicker required v-model="group.date" :aria-label="`第${index+1}单日期`" /></label><label><WarehouseFieldLabel required>经办人</WarehouseFieldLabel><input aria-required="true" v-model="group.ownerName" :aria-label="`第${index+1}单经办人`" /></label>
          <label><span>往来方</span><input v-model="group.partyName" /></label><label><span>来源说明</span><input v-model="group.sourceDisplay" /></label>
        </div>
        <FinanceDescriptionFields :draft="group" profile="other-inbound" @input="group.confirmed=false" />
        <div class="wm-movement-flow-table"><table><thead><tr><th><WarehouseFieldLabel required>物料</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>数量</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>库存单位成本</WarehouseFieldLabel></th><th>批次（可自动生成）</th><th><WarehouseFieldLabel required>库位</WarehouseFieldLabel></th><th>操作</th></tr></thead><tbody>
          <tr v-for="(line,lineIndex) in group.lines" :key="line.id"><td><WarehouseEntitySelect required v-model="line.materialId" resource="master-data/materials" :label="`第${index+1}单第${lineIndex+1}行物料`" :unavailable="row=>row.status!=='启用'" :aria-invalid="invalid(group,line,'materialId')" @change="group.confirmed=false" @selected="syncMaterial(line,$event);group.confirmed=false" /></td>
            <td><input aria-required="true" v-model="line.quantity" type="text" inputmode="decimal" :aria-label="`第${index+1}单第${lineIndex+1}行数量`" :aria-invalid="invalid(group,line,'quantity')" @input="group.confirmed=false" /></td>
            <td><WarehouseUnitCost v-model="line.unitCost" :line="line" @update:model-value="group.confirmed=false" /></td><td><input v-model="line.batchNo" :aria-label="`第${index+1}单第${lineIndex+1}行批次`" @input="group.confirmed=false" /></td>
            <td><WarehouseEntitySelect required v-model="line.locationId" resource="master-data/locations" :filters="{warehouseId:group.warehouseId}" :disabled="!group.warehouseId" :disabled-reason="'请先选择本单仓库'" :label="`第${index+1}单第${lineIndex+1}行库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" :aria-invalid="invalid(group,line,'locationId')" @change="group.confirmed=false" /></td>
            <td><WarehouseDisabledHint  :disabled="group.lines.length===1" :reason="'每张单据至少保留一行明细'"><button type="button" class="wm-link-button" :disabled="group.lines.length===1" @click="group.lines.splice(lineIndex,1);group.confirmed=false">删除明细</button></WarehouseDisabledHint></td>
          </tr></tbody></table></div>
        <div class="wm-other-line-advanced-list"><FinanceDescriptionFields v-for="line in group.lines" :key="line.id" :draft="line" profile="other-inbound" line :label="line.code ? `${line.code} · 明细业务字段` : '明细业务字段'" @input="group.confirmed=false" /></div>
        <WarehouseDisabledHint  :disabled="groups.reduce((sum,row)=>sum+row.lines.length,0)>=2000" :reason="'每批最多添加 2000 行物料明细'"><button type="button" class="wm-secondary-button" :disabled="groups.reduce((sum,row)=>sum+row.lines.length,0)>=2000" @click="addLine(group)">添加物料明细</button></WarehouseDisabledHint>
        <label class="wm-form-field"><span>说明</span><textarea v-model="group.note" /></label>
        <label class="wm-batch-confirm"><input aria-required="true" v-model="group.confirmed" type="checkbox" :aria-label="`第${index+1}单已核对`" /><WarehouseFieldLabel required>已核对本单数量和位置</WarehouseFieldLabel></label>
        </div>
      </details>
    </fieldset></WarehouseDisabledHint>
    <template v-if="committed" #footer><button type="button" class="wm-primary-button" @click="close">返回入库列表</button></template>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
