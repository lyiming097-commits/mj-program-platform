<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import {computed,reactive,ref,watch} from "vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {useDraftTransition} from "@/composables/useDraftTransition.js";
import {useBatchSubmission} from "@/composables/useBatchSubmission.js";
import {quantityUnits} from '@/utils/quantities.js';
import {useWarehouseStore} from "@/data/warehouseStore.js";
import {availableQuantity} from "@/data/warehouseSelectors.js";
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
const props=defineProps({record:Object,suspended:Boolean});
const emit=defineEmits(["close","saved","dirty-change","busy-change"]);
const {state,actions}=useWarehouseStore();
const source=computed(()=>state.outsourcedOrders.find(row=>row.id===props.record.outsourcedOrderId));
const draft=reactive({note:"",lines:(source.value?.feedingLines||[]).map(line=>({feedingLineId:line.id,balanceId:"",quantity:"0"}))});
const inputError=computed(()=>{
  try {
    if(draft.lines.some(line=>!String(line.quantity??'').trim()||quantityUnits(line.quantity)<0n))return '请逐行填写非负、至多六位小数的实际耗用数量';
    if(!draft.lines.some(line=>quantityUnits(line.quantity)>0n))return '请填写至少一项正数实际耗用数量';
    if(draft.lines.some(line=>quantityUnits(line.quantity)>0n&&!line.balanceId))return '请为有耗用数量的明细选择库存批次';
    return '';
  } catch {return '请核对实际耗用数量，最多六位小数';}
});
const snapshot=ref(JSON.stringify(draft)),confirmOpen=ref(false);
const submission=useBatchSubmission(),{busy,error,committed,uncertain}=submission;
const dirty=computed(()=>uncertain.value||(!committed.value&&JSON.stringify(draft)!==snapshot.value)),transition=useDraftTransition({dirty,busy,confirmOpen});
watch(dirty,value=>emit("dirty-change",value));watch(busy,value=>emit("busy-change",value),{flush:"sync"});
function closeNow(){snapshot.value=JSON.stringify(draft);emit("dirty-change",false);emit("close");}
async function submit(){
  const result=await submission.submit(()=>{
    if(draft.lines.some(line=>quantityUnits(line.quantity)<0n))throw new Error('实际耗用数量不能为负数');
    const lines=draft.lines.filter(line=>quantityUnits(line.quantity)>0n);
    if(!lines.length)throw new Error('请填写至少一项正数实际耗用数量');
    return {...draft,key:crypto.randomUUID(),lines};
  },payload=>actions.consumeOutsourced(props.record.id,payload));
  if(!result?.ok)return;
  emit('saved',result);
  if(!result.refreshRequired)closeNow();
}
defineExpose({discardPendingChanges:()=>{transition.cancel();closeNow();}});
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : inputError" :open="true" title="确认委外实际耗用" :subtitle="`${source?.number||''} · ${record.number}`" :busy="busy" :suspended="suspended||confirmOpen" :confirm-disabled="committed||state.meta.companyId==='all'||!draft.lines.length" :confirm-disabled-reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : (committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('没有可登记的原单用料明细，请先核对委外来源单的用料清单'))" confirm-text="确认实际耗用并出库" :confirmation="{ title: '确认委外实际耗用并出库吗？', message: '确认后将按实际填写数量生成委外耗用出库记录并扣减库存。', tone: 'danger', confirmText: '确认耗用并出库' }" wide movement @close="transition.request(closeNow)" @confirm="submit">
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="busy||uncertain||committed" :reason="(busy||uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="busy||uncertain||committed">
    <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>实际耗用说明</h3></header><p class="wm-detail-note">按原委外用料清单和现场回单填写实际耗用；0 表示本次不耗用，不套用自动耗用公式。确认后扣减所选库存。</p><p v-if="error" class="wm-form-error" role="alert">{{ error }}</p></section>
      <section class="wm-movement-form-card"><header><h3>用料与库存批次</h3></header>
        <div class="wm-movement-flow-table"><table><thead><tr><th>原单用料</th><th><WarehouseFieldLabel required>本次实际耗用</WarehouseFieldLabel></th><th>取货仓库 / 库位 / 批次</th></tr></thead><tbody><tr v-for="(line,index) in source?.feedingLines||[]" :key="line.id"><td>{{ line.materialCode }} · {{ line.materialName }} · {{ line.unit }}</td><td><input aria-required="true" v-model="draft.lines[index].quantity" type="number" min="0" step="any" :aria-label="`${line.materialCode} 实际耗用`" /></td><td><WarehouseFieldLabel v-if="Number(draft.lines[index].quantity) > 0" required>耗用库存</WarehouseFieldLabel><WarehouseEntitySelect :required="Number(draft.lines[index].quantity) > 0" v-model="draft.lines[index].balanceId" resource="inventory/balances" :filters="{materialId:line.materialId}" :label="`${line.materialCode} 耗用库存`" :disabled="busy" :disabled-reason="'正在处理当前操作，请稍候'" :unavailable="row=>availableQuantity(row)<=0||!['正常'].includes(row.status)" :display="row=>`${row.warehouse} / ${row.location} / ${row.batch} · 可用 ${availableQuantity(row)}`" /></td></tr><tr v-if="!draft.lines.length"><td colspan="3" class="wm-table-empty">原委外来源尚未维护用料清单，请先导入有效来源</td></tr></tbody></table></div>
      </section>
      <section class="wm-movement-form-card"><header><h3>耗用备注</h3></header><label class="wm-form-field"><span>耗用说明</span><textarea v-model="draft.note" /></label></section>
    </div>
    </fieldset></WarehouseDisabledHint>
  </WarehouseDialog><UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
