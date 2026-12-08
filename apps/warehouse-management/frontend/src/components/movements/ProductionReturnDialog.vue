<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,reactive,ref,watch} from "vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {useDraftTransition} from "@/composables/useDraftTransition.js";
import {useBatchSubmission} from "@/composables/useBatchSubmission.js";
import {useWarehouseStore} from "@/data/warehouseStore.js";
import {currentOperatorName} from "@/data/currentOperator.js";
import {productionReturnIssues} from "@/data/movementSources.js";
import {useCompanyWorkspace} from "@/composables/useCompanyWorkspace.js";
import {usePagedWarehouseList} from "@/composables/usePagedWarehouseList.js";
import WarehousePagination from "@/components/common/WarehousePagination.vue";
import WarehouseEntitySelect from "@/components/common/WarehouseEntitySelect.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import { returnLinesError } from "@/data/returnRequirements.js";
import { quantityUnits } from "@/utils/quantities.js";
const props=defineProps({record:Object,suspended:Boolean,open:Boolean});
const emit=defineEmits(["close","saved","dirty-change","busy-change"]);
const workspace=useCompanyWorkspace({...props,open:true,action:"return-inbound"},emit);
const {state,actions}=workspace;
const draft=reactive({key:globalThis.crypto.randomUUID(),date:state.meta.businessDate,warehouse:"",ownerName:currentOperatorName(),note:"",lines:[]});
const snapshot=ref(""),confirmOpen=ref(false);
const submission=useBatchSubmission(),{busy,error,committed,uncertain}=submission;
const dirty=computed(()=>uncertain.value||(!committed.value&&JSON.stringify(draft)!==snapshot.value));
const issueList=usePagedWarehouseList("form:return-issues","operations/movement-records",()=>({direction:"outbound",sourceType:"production",sourceId:props.record?.sourceType==="production"?props.record.id:undefined,filters:{stockPosted:true,id:props.record?.kind==="outbound"?props.record.number:undefined}}),{workspace,direction:()=>"outbound",enabled:()=>state.meta.loaded});
const visibleIds=computed(()=>new Set(issueList.rows.value.flatMap(doc=>doc.items.map(line=>line.id))));
const visibleLines=computed(()=>draft.lines.filter(line=>visibleIds.value.has(line.id)));
watch(()=>issueList.rows.value,records=>{
  if(busy.value||uncertain.value||committed.value)return;
  const clean=!dirty.value;
  for(const doc of records)for(const line of doc.items)if(!draft.lines.some(row=>row.id===line.id))draft.lines.push({...line,originalIssueLineId:line.id,number:doc.number,originalQuantity:line.quantity,selected:false,quantity:"",locationId:locations.value[0]?.id||""});
  if(clean)snapshot.value=JSON.stringify(draft);
});
const transition=useDraftTransition({dirty,busy,confirmOpen});
const warehouses=computed(()=>state.warehouses.filter(row=>row.status==='在用'));
const locations=computed(()=>state.locations.filter(row=>row.warehouseId===draft.warehouse&&['在用','预警'].includes(row.status)));
function lineSelectionReason(line){
  if(issueList.result.value.loading) return "正在加载实际领料记录";
  const returned=line.returnedQuantity ?? line.returned ?? line.returnedQty ?? "0";
  try { if(quantityUnits(line.originalQuantity||"0")-quantityUnits(returned)<=0n) return "没有可退料数量"; } catch { return "原领料数量无效"; }
  if(!warehouses.value.length) return "没有有效退料仓库";
  if(!locations.value.length) return "没有有效退料库位";
  return "";
}
function lineReasonId(line){return `wm-production-return-selection-${line.id}`.replace(/[^a-zA-Z0-9_-]/g,"-");}
function initialize(){
  const issues=[];
  draft.warehouse=issues[0]?.warehouseId||warehouses.value[0]?.id||"";
  draft.lines=issues.flatMap(doc=>doc.items.map(line=>({...line,originalIssueLineId:line.id,number:doc.number,originalQuantity:line.quantity,selected:false,quantity:"",locationId:locations.value[0]?.id||""})));
  snapshot.value=JSON.stringify(draft);
}
watch(()=>props.record?.id,initialize,{immediate:true});
watch(()=>state.meta.loaded,value=>{if(value && !draft.warehouse){draft.warehouse=warehouses.value[0]?.id||"";snapshot.value=JSON.stringify(draft);}});
watch(dirty,value=>emit("dirty-change",value));watch(busy,value=>emit("busy-change",value),{flush:"sync"});
function closeNow(){snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("close");}
function close(){transition.request(closeNow);}
async function submit(confirmation={}){const result=await submission.submit(()=>({...draft,...confirmation,key:crypto.randomUUID(),lines:draft.lines.filter(row=>row.selected).map(row=>({originalIssueLineId:row.originalIssueLineId,quantity:row.quantity,locationId:row.locationId}))}),payload=>actions.createReturnReceipt(payload));if(!result?.ok)return;snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("saved",result);if(!result.refreshRequired)emit("close");}
defineExpose({discardPendingChanges:()=>{transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :validation-message="uncertain || committed ? '' : returnLinesError(draft.lines)" :requirements-readonly="committed" :open="true" title="生产退料" subtitle="关联实际领料记录，原批次退料上架后增加库存" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||state.meta.companyId==='all'||!draft.lines.some(row=>row.selected)" :confirm-disabled-reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请至少勾选一条尚有可退数量的原领料明细'))" confirm-text="登记退料" :confirmation="{ title: '确认登记生产退料吗？', message: '确认后将按原领料批次生成退料入库记录，完成上架后增加库存。', confirmText: '确认登记退料' }" wide movement @close="close" @confirm="submit">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="busy||uncertain||committed" :reason="(busy||uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="busy||uncertain||committed">
    <div class="wm-movement-form-stack">
    <section class="wm-movement-form-card"><header><h3>退料办理信息</h3></header>
    <div class="wm-form-grid"><label><WarehouseFieldLabel required>退料仓库</WarehouseFieldLabel><WarehouseEntitySelect required v-model="draft.warehouse" label="退料仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :disabled="busy||committed" :disabled-reason="(busy ? ('正在处理当前操作，请稍候') : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" :unavailable="row=>row.status!=='在用'" @change="draft.lines.forEach(row=>row.locationId='')" /></label><label><span>日期</span><WarehouseDatePicker v-model="draft.date" :disabled="busy || committed" :disabled-reason="(busy ? ('正在处理当前操作，请稍候') : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" aria-label="退料日期" /></label><label><span>经办人</span><input v-model="draft.ownerName" /></label></div>
    </section>
    <section class="wm-movement-form-card"><header><h3>原领料与退料明细</h3></header>
    <div class="wm-movement-flow-table"><table v-disabled-region="{ disabled: issueList.result.value.loading, reason: '正在加载来源单据，请稍候' }"><thead><tr><th>选择</th><th>原出库记录</th><th>物料 / 批次</th><th>库存单位成本</th><th>原实领数量</th><th><WarehouseFieldLabel required>本次退料</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>上架库位</WarehouseFieldLabel></th></tr></thead><tbody :inert="issueList.result.value.loading ? true : undefined" :aria-busy="issueList.result.value.loading"><tr v-for="line in visibleLines" :key="line.id"><td><WarehouseSelectionHint :id="lineReasonId(line)" :reason="lineSelectionReason(line)" :label="`${line.code} 退料选择提示`"><input v-model="line.selected" type="checkbox" :disabled="Boolean(lineSelectionReason(line))" :aria-describedby="lineSelectionReason(line) ? lineReasonId(line) : undefined" :aria-label="`退料 ${line.code}`" /></WarehouseSelectionHint></td><td>{{ line.number }}</td><td>{{ line.code }} · {{ line.name }} / {{ line.batch }}</td><td><WarehouseUnitCost :model-value="line.unitCost" :line="line" :disabled="!line.selected" readonly source="继承原领料批次成本" /></td><td>{{ line.originalQuantity }}</td><td><WarehouseDisabledHint  :disabled="!line.selected" :reason="'请先勾选本行明细'" :label="`${line.code} 退料数量`"><input :aria-required="line.selected" v-model="line.quantity" type="number" min="0.000001" step="any" :disabled="!line.selected" :aria-label="`${line.code} 退料数量`" /></WarehouseDisabledHint></td><td><WarehouseEntitySelect :required="line.selected" v-model="line.locationId" resource="master-data/locations" :filters="{warehouseId:draft.warehouse}" :label="`${line.code} 退料库位`" :disabled="!line.selected||busy||committed" :disabled-reason="(!line.selected||busy ? ((!line.selected ? ('请先勾选本行明细') : ('正在处理当前操作，请稍候'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" /></td></tr><tr v-if="!issueList.result.value.loading && !issueList.result.value.error && !draft.lines.length"><td colspan="6" class="wm-table-empty">没有可关联的实际领料记录</td></tr></tbody></table></div>
    <WarehousePagination :request-key="issueList.result.value.ticket" :loaded="issueList.result.value.hasResult" v-model:page="issueList.page.value" v-model:page-size="issueList.pageSize.value" :total="issueList.result.value.pagination.total" :loading="issueList.result.value.loading" :error="issueList.result.value.error" :disabled="busy" :disabled-reason="'正在处理当前操作，请稍候'" @retry="issueList.reload()" />
    </section>
    <section class="wm-movement-form-card"><header><h3>退料说明</h3></header>
    <label class="wm-form-field"><span>退料说明</span><textarea v-model="draft.note" /></label>
    </section>
    </div>
    </fieldset></WarehouseDisabledHint>
  </WarehouseDialog><UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
