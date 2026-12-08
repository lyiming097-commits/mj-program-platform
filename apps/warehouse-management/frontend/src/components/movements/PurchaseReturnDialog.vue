<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,onBeforeUnmount,reactive,ref,watch} from "vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {useDraftTransition} from "@/composables/useDraftTransition.js";
import {useBatchSubmission} from "@/composables/useBatchSubmission.js";
import {useWarehouseStore} from "@/data/warehouseStore.js";
import {currentOperatorName} from "@/data/currentOperator.js";
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import { returnLinesError } from "@/data/returnRequirements.js";
import { quantityUnits } from "@/utils/quantities.js";
const props=defineProps({record:Object,suspended:Boolean});
const emit=defineEmits(["close","saved","dirty-change","busy-change"]);
const {state,actions,queries}=useWarehouseStore();
const draft=reactive({returnType:"未入库不合格",date:state.meta.businessDate,ownerName:currentOperatorName(),note:"",lines:[]});
const snapshot=ref(""),confirmOpen=ref(false);
const submission=useBatchSubmission(),{busy:submitting,error,committed,uncertain}=submission;
const stockLoading=ref(false),stockError=ref('');
const busy=computed(()=>submitting.value||stockLoading.value);
const dirty=computed(()=>uncertain.value||(!committed.value&&JSON.stringify(draft)!==snapshot.value));
const transition=useDraftTransition({dirty,busy,confirmOpen});
function stocks(line){return state.stock.filter(row=>row.materialId===line.materialId&&row.lotId===line.lotId&&row.warehouseId===props.record.warehouseId);}
function availableUnits(row){const value=quantityUnits(row.onHandQuantity??row.onHand??'0')-quantityUnits(row.lockedQuantity??row.locked??'0');return value>0n?value:0n;}
function availableStock(line){return stocks(line).reduce((total,row)=>total+availableUnits(row),0n);}
function lineSelectionReason(line){
  if(stockLoading.value)return '正在核对原批次可退库存';
  if(stockError.value)return '原批次库存加载失败，请重新加载后核对';
  if(draft.returnType==='未入库不合格'){
    if(!props.record?.qualityChecked) return "尚未完成质检，不能办理不合格退货";
    if(line.rejectedQuantity==null) return "缺少质检不合格数量";
    if(quantityUnits(line.rejectedQuantity)<=0n) return "没有可退的不合格数量";
  }else{
    if(!props.record?.stockPosted) return "尚未完成入库，不能办理入库后退货";
    if(availableStock(line)<=0n) return "没有可退库存";
  }
  return "";
}
const returnError=computed(()=>{
  const quantityError=returnLinesError(draft.lines,{stockReturn:draft.returnType==='入库后退货',requireLocation:false});
  return quantityError||draft.lines.filter(line=>line.selected).map(lineSelectionReason).find(Boolean)||'';
});
function lineReasonId(line){return `wm-purchase-return-selection-${line.id}`.replace(/[^a-zA-Z0-9_-]/g,"-");}
function initialize(){draft.returnType=props.record?.qualityChecked&&props.record.items.some(line=>Number(line.rejectedQuantity)>0)?"未入库不合格":"入库后退货";draft.lines=(props.record?.items||[]).map(line=>({...line,inboundLineId:line.id,selected:false,quantity:"",balanceId:stocks(line)[0]?.id||""}));snapshot.value=JSON.stringify(draft);}
let stockTicket=0;
async function loadStocks(){
  const ticket=++stockTicket;stockError.value='';
  if(!props.record?.stockPosted)return;
  stockLoading.value=true;
  try{
    for(const line of draft.lines){
      let page=1,reply;
      do{
        reply=await queries.candidates('inventory/balances',{materialId:line.materialId,lotId:line.lotId,warehouseId:props.record.warehouseId,page,pageSize:200});
        if(ticket!==stockTicket)return;
        if(availableStock(line)>0n)break;
        page++;
      }while(page<=Math.ceil((reply.pagination?.total||0)/(reply.pagination?.pageSize||200)));
      line.balanceId=stocks(line).find(row=>availableUnits(row)>0n)?.id||'';
    }
    snapshot.value=JSON.stringify(draft);
  }catch(reason){if(ticket===stockTicket)stockError.value=reason.message||'原批次库存加载失败';}
  finally{if(ticket===stockTicket)stockLoading.value=false;}
}
watch(()=>props.record?.id,()=>{initialize();void loadStocks();},{immediate:true});
onBeforeUnmount(()=>stockTicket++);
watch(dirty,value=>emit("dirty-change",value));watch(busy,value=>emit("busy-change",value),{flush:"sync"});
function closeNow(){snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("close");}
function close(){transition.request(closeNow);}
async function submit(){const result=await submission.submit(()=>({key:crypto.randomUUID(),inboundId:props.record.id,returnType:draft.returnType,date:draft.date,ownerName:draft.ownerName,note:draft.note,lines:draft.lines.filter(line=>line.selected).map(line=>({inboundLineId:line.inboundLineId,quantity:line.quantity,...(draft.returnType==='入库后退货'?{balanceId:line.balanceId}:{})}))}),payload=>actions.createPurchaseReturn(payload));if(!result?.ok)return;snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("saved",result);if(!result.refreshRequired)emit("close");}
defineExpose({discardPendingChanges:()=>{transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :validation-message="uncertain || committed ? '' : returnError" :requirements-readonly="committed" :open="true" title="采购退货" :subtitle="record.number" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||!draft.lines.some(line=>line.selected)||state.meta.companyId==='all'" :confirm-disabled-reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请至少勾选一条可退货明细'))" confirm-text="生成退货依据" :confirmation="{ title: '确认生成采购退货依据吗？', message: '确认后将保存本次退货明细，后续实际退回时才处理库存。', confirmText: '确认生成退货依据' }" wide movement @close="close" @confirm="submit">
    <p v-if="stockError" class="wm-form-error" role="alert">{{ stockError }} <button type="button" class="wm-link-button" @click="loadStocks">重新加载原批次库存</button></p>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="busy||uncertain||committed" :reason="(busy||uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="busy||uncertain||committed">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>退货类型</h3></header><label class="wm-form-field"><WarehouseFieldLabel required>退货类型</WarehouseFieldLabel><WarehouseSearchSelect required v-model="draft.returnType" aria-label="退货类型" :disabled="busy||committed" :disabled-reason="(busy ? ('正在处理当前操作，请稍候') : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" :options="[{value:'未入库不合格',label:'未入库不合格',disabled:!record.qualityChecked},{value:'入库后退货',label:'入库后退货',disabled:!record.stockPosted}]" :clearable="false" /></label></section>
      <section class="wm-movement-form-card"><header><h3>退货物料明细</h3></header>
        <div class="wm-movement-flow-table"><table><thead><tr><th>选择</th><th>物料</th><th>实收 / 合格 / 不合格</th><th><WarehouseFieldLabel required>退货数量</WarehouseFieldLabel></th><th v-if="draft.returnType==='入库后退货'"><WarehouseFieldLabel required>原批次库存</WarehouseFieldLabel></th></tr></thead><tbody><tr v-for="line in draft.lines" :key="line.id"><td><WarehouseSelectionHint :id="lineReasonId(line)" :reason="lineSelectionReason(line)" :label="`${line.code} 退货选择提示`"><input v-model="line.selected" type="checkbox" :disabled="Boolean(lineSelectionReason(line))" :aria-describedby="lineSelectionReason(line) ? lineReasonId(line) : undefined" :aria-label="`退货 ${line.code}`" /></WarehouseSelectionHint></td><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.actualQuantity }} / {{ line.acceptedQuantity??'旧流程' }} / {{ line.rejectedQuantity??'—' }}</td><td><WarehouseDisabledHint :disabled="!line.selected" :reason="'请先勾选本行明细'" :label="`${line.code} 退货数量`"><input :aria-required="line.selected" v-model="line.quantity" type="number" min="0.000001" step="any" :disabled="!line.selected" :aria-label="`${line.code} 退货数量`" /></WarehouseDisabledHint></td><td v-if="draft.returnType==='入库后退货'"><WarehouseEntitySelect v-model="line.balanceId" resource="inventory/balances" :filters="{materialId:line.materialId,lotId:line.lotId,warehouseId:record.warehouseId}" :label="`${line.code} 原批次库存`" :disabled="!line.selected||busy||committed" :disabled-reason="(!line.selected||busy ? ((!line.selected ? ('请先勾选本行明细') : ('正在处理当前操作，请稍候'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" required :display="stock=>`${stock.location} / ${stock.batch} / 可用 ${stock.availableQuantity}`" /></td></tr></tbody></table></div>
      </section>
      <section class="wm-movement-form-card"><header><h3>退货说明</h3></header><label class="wm-form-field"><span>退货说明</span><textarea v-model="draft.note" /></label><p class="wm-detail-note">生成依据与下推采购均不扣库。确认实际退回后，未入库不合格品释放补货额度；入库后退货才扣减库存。</p></section>
    </div>
    </fieldset></WarehouseDisabledHint>
  </WarehouseDialog><UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
