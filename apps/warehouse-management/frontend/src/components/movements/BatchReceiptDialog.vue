<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useDraftTransition } from "@/composables/useDraftTransition.js";
import { useBatchSubmission } from "@/composables/useBatchSubmission.js";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { currentOperatorName } from "@/data/currentOperator.js";
import { receivingLocations } from "@/data/productionReceiving.js";
import { loadDefaultLocations } from "@/data/formWorkspace.js";
import { sourceBatchDraft, sourceBatchErrors, sourceForBatch, batchWarehouses, batchType } from "@/data/batchInbound.js";
import { receivingEligibility } from '@/data/receivingEligibility.js';
import BatchResult from './batch/BatchResult.vue';
import { formatQuantity, quantityUnits } from "@/utils/quantities.js";
import WarehouseEntitySelect from "@/components/common/WarehouseEntitySelect.vue";
import WarehouseSearchSelect from "@/components/common/WarehouseSearchSelect.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import FinanceSnapshotDetails from './FinanceSnapshotDetails.vue';
const props = defineProps({ sources: { type: Array, default: () => [] }, sourceType: {type:String,default:'purchase'}, suspended: Boolean });
const emit = defineEmits(["close", "saved", "dirty-change", "busy-change", "open-record"]);
const { state, actions, queries } = useWarehouseStore();
const draft = reactive({ date: state.meta.businessDate, ownerName: currentOperatorName(), note: "", orders: sourceBatchDraft(state, props.sourceType, props.sources) });
const attempted=ref(false);
const errors=computed(()=>attempted.value?sourceBatchErrors(state,props.sourceType,draft):[]);
const fieldError=(order,line,field)=>errors.value.some(row=>row.group===order.orderId&&row.lineId===line?.lineId&&row.field===field);
const snapshot = ref(JSON.stringify(draft)), confirmOpen = ref(false), created = ref([]);
const { busy, committed, uncertain, leaveBlocked, error, submit: run } = useBatchSubmission();
const loadingLocations = ref(0);
const interactionBusy = computed(() => busy.value || loadingLocations.value > 0);
const navigationBlocked = computed(() => leaveBlocked.value || loadingLocations.value > 0);
let active = true;
onBeforeUnmount(() => { active = false; });
const dirty = computed(() => uncertain.value || (!committed.value && snapshot.value !== JSON.stringify(draft)));
const transition = useDraftTransition({ dirty, busy: navigationBlocked, confirmOpen });
const warehouses = entry => batchWarehouses(state, props.sourceType, sourceForBatch(state,props.sourceType,entry.orderId));
const locations = warehouse => receivingLocations(state, warehouse);
async function changeWarehouse(order, line) {
  const warehouse = line.warehouse, company = state.meta.companyId;
  order.confirmed = false;
  line.location = locations(warehouse)[0]?.id || '';
  if (line.location || !warehouse) return;
  loadingLocations.value++;
  try {
    await loadDefaultLocations({ state, queries }, [warehouse]);
    if (active && company === state.meta.companyId && warehouse === line.warehouse && !line.location)
      line.location = locations(warehouse)[0]?.id || '';
  } catch (reason) {
    if (active && company === state.meta.companyId && warehouse === line.warehouse)
      error.value = reason.message || '库位读取失败，请重新选择仓库或库位';
  } finally { loadingLocations.value--; }
}
const sourceReason = computed(() => {
  for(const entry of draft.orders){
    const source=sourceForBatch(state,props.sourceType,entry.orderId);
    const eligibility=receivingEligibility(state,props.sourceType,source);
    if(!eligibility.canWork)return `${entry.number}：${eligibility.disabledReason}`;
    if(String(source.revision)!==String(entry.revision))return `${entry.number}：来源版本已变化，请重新核对`;
  }
  return '';
});
const title=computed(()=>props.sourceType==='purchase'?'批量采购收货':`批量${batchType(props.sourceType)?.label}登记`);
function lineSelectionReason(order, line) {
  if (quantityUnits(line.remaining) <= 0n) return "剩余数量为 0";
  const material=state.materials.find(row=>row.id===line.materialId);
  if(!material||material.status!=='启用')return '物料不存在或已停用';
  const available = warehouses(order);
  if (!available.length) return "没有有效入库仓库";
  const warehouse = line.warehouse || available[0]?.id;
  if (!locations(warehouse).length) return "所选仓库没有有效库位";
  return "";
}
function lineReasonId(order, line) {
  return `wm-batch-selection-${order.orderId}-${line.lineId}`.replace(/[^a-zA-Z0-9_-]/g, "-");
}
watch(dirty, value => emit("dirty-change", value));
watch(navigationBlocked, value => emit("busy-change", value), { flush: "sync" });
function closeNow() { snapshot.value = JSON.stringify(draft); emit("dirty-change", false); emit("close"); }
function close() { if(uncertain.value)error.value='请求结果尚未确认，请原样重试核对后再关闭'; transition.request(closeNow); }
async function submit(confirmation = {}) {
  if (interactionBusy.value) return;
  attempted.value=true;
  const result = await run(() => {
    const errors = sourceBatchErrors(state,props.sourceType,draft);
    if (errors.length) throw new Error('请修正以下单据或明细');
    return { ...draft, ...confirmation, key:crypto.randomUUID(), orders: draft.orders.map(order => ({ ...order, key: globalThis.crypto.randomUUID() })) };
  }, payload => actions.createSourceReceipts({sourceType:props.sourceType,...payload}));
  if (!result?.ok) return;
  emit("dirty-change", false);
  created.value = result.records || (result.record ? [result.record] : []);
  emit("saved", result);
}
function openRecord(row) { emit("open-record", { kind: "inbound", record: { ...row, id: String(row.id) } }); }
defineExpose({ discardPendingChanges: () => { if(navigationBlocked.value)return; transition.cancel(); closeNow(); } });
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : sourceBatchErrors(state,sourceType,draft)[0]?.message || ''" :open="true" :title="title" subtitle="不同仓库、库位自动分单；整批校验通过才登记，尚不增加库存" :busy="interactionBusy" :suspended="suspended || confirmOpen" :confirm-disabled="committed || (!uncertain && Boolean(sourceReason)) || state.meta.companyId === 'all'" :confirm-disabled-reason="committed ? '本次操作已成功，请勿重复提交' : sourceReason" confirm-text="登记本批收货" :confirmation="{ title: '确认登记本批收货吗？', message: '确认后将按所选来源与库位生成待办理收货记录，不会直接增加库存。', confirmText: '确认登记收货' }" wide movement @close="close" @confirm="submit">
    <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
    <p v-if="!committed && sourceReason" class="wm-scope-readonly" role="status">{{ sourceReason }}</p>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定。再次提交将使用同一令牌核对结果。</p>
    <ul v-if="errors.length&&!committed" class="wm-form-error" role="alert"><li v-for="(entry,index) in errors" :key="index">{{ entry.message }}</li></ul>
    <BatchResult v-if="committed" :records="created" :source-count="draft.orders.length" :next="sourceType==='purchase'?'质检':'上架分配'" @open-record="openRecord" />
    <WarehouseDisabledHint v-else :disabled="interactionBusy || uncertain" :reason="(interactionBusy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))" region><fieldset  :disabled="interactionBusy || uncertain" class="wm-batch-fields">
      <section class="wm-movement-form-card"><header><h3>本批收货信息</h3></header><div class="wm-form-grid"><label><WarehouseFieldLabel required>收货日期</WarehouseFieldLabel><WarehouseDatePicker v-model="draft.date" aria-required="true" aria-label="收货日期" /></label><label><WarehouseFieldLabel required>经办人</WarehouseFieldLabel><input v-model="draft.ownerName" required /></label></div></section>
      <section v-for="order in draft.orders" :key="order.orderId" class="wm-movement-form-card">
        <header><div><h3>{{ order.number }}</h3><p>{{ order.supplier }}</p></div></header>
        <details><summary>来源业务字段</summary><FinanceSnapshotDetails :record="{...sourceForBatch(state,sourceType,order.orderId),sourceType}" :actual="false" :displayed-line-keys="['remainingQuantity']" /></details>
        <div class="wm-form-grid"><label><span>本单批量仓库</span><WarehouseSearchSelect v-model="order.bulkWarehouse" :options="warehouses(order).map(row=>({value:row.id,label:row.name}))" :aria-label="`${order.number} 批量仓库`" @change="order.bulkLocation=''" /></label><label><span>本单批量库位</span><WarehouseEntitySelect v-model="order.bulkLocation" resource="master-data/locations" :filters="{warehouseId:order.bulkWarehouse}" :disabled="!order.bulkWarehouse" :disabled-reason="'请先选择要批量应用的仓库'" :label="`${order.number} 批量库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" /></label><WarehouseDisabledHint  :disabled="!order.bulkWarehouse||!order.bulkLocation" :reason="(!order.bulkWarehouse ? ('请先选择要批量应用的仓库') : ('请先选择要批量应用的库位'))"><button type="button" class="wm-secondary-button" :disabled="!order.bulkWarehouse||!order.bulkLocation" @click="order.lines.filter(row=>row.selected).forEach(row=>{row.warehouse=order.bulkWarehouse;row.location=order.bulkLocation});order.confirmed=false">应用到本单所选明细</button></WarehouseDisabledHint></div>
        <div class="wm-movement-flow-table"><table><thead><tr><th>选择</th><th>物料代码 / 名称</th><th>规格 / 单位</th><th>剩余可收</th><th><WarehouseFieldLabel required>实收数量</WarehouseFieldLabel></th><th>库存单位成本</th><th>批次</th><th><WarehouseFieldLabel required>仓库</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>库位</WarehouseFieldLabel></th></tr></thead>
          <tbody><tr v-for="line in order.lines" :key="line.lineId">
            <td><WarehouseSelectionHint :id="lineReasonId(order, line)" :reason="lineSelectionReason(order, line)" :label="`${order.number} ${line.code} 选择提示`"><input v-model="line.selected" type="checkbox" :disabled="Boolean(lineSelectionReason(order, line))" :aria-describedby="lineSelectionReason(order, line) ? lineReasonId(order, line) : undefined" :aria-label="`${order.number} 选择 ${line.code}`" @change="order.confirmed=false" /></WarehouseSelectionHint></td><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.spec || '—' }} / {{ line.unit || '未标注单位' }}</td><td>{{ formatQuantity(line.remaining) }}</td>
            <td><WarehouseDisabledHint  :disabled="!line.selected" :reason="'请先勾选本行明细'" :label="`${order.number} ${line.code} 实收数量`"><input v-model="line.quantity" type="text" inputmode="decimal" :disabled="!line.selected" :aria-invalid="fieldError(order,line,'quantity')" :aria-label="`${order.number} ${line.code} 实收数量`" required @input="order.confirmed=false" /></WarehouseDisabledHint></td>
            <td><WarehouseUnitCost v-model="line.unitCost" :line="{...line,documentNo:order.number}" :disabled="!line.selected" source="来源单价预填，缺失须补填" @update:model-value="order.confirmed=false" /></td><td><WarehouseDisabledHint  :disabled="!line.selected" :reason="'请先勾选本行明细'" :label="`${order.number} ${line.code} 批次`"><input v-model="line.batchNo" :disabled="!line.selected" maxlength="128" placeholder="可自动生成" :aria-label="`${order.number} ${line.code} 批次`" @input="order.confirmed=false" /></WarehouseDisabledHint></td>
            <td><WarehouseSearchSelect v-model="line.warehouse" :options="warehouses(order).map(warehouse => ({ value: warehouse.id, label: warehouse.name }))" :disabled="!line.selected" :disabled-reason="'请先勾选本行明细'" :aria-invalid="fieldError(order,line,'warehouse')" :aria-label="`${order.number} ${line.code} 仓库`" placeholder="选择有效仓库" required @change="changeWarehouse(order, line)" /></td>
            <td><WarehouseEntitySelect v-model="line.location" resource="master-data/locations" :filters="{warehouseId:line.warehouse}" :disabled="!line.selected||!line.warehouse" :disabled-reason="(!line.selected ? ('请先勾选本行明细') : ('请先选择本行仓库'))" :aria-invalid="fieldError(order,line,'location')" :label="`${order.number} ${line.code} 库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" required @change="order.confirmed=false" /></td>
          </tr></tbody></table></div>
        <label class="wm-batch-confirm"><input aria-required="true" v-model="order.confirmed" type="checkbox" :aria-label="`${order.number} 已核对数量和位置`" /><WarehouseFieldLabel required>已核对本单</WarehouseFieldLabel>所选物料的数量和位置</label>
      </section>
      <section class="wm-movement-form-card"><header><h3>本批说明</h3></header><label class="wm-form-field"><span>说明</span><textarea v-model="draft.note" /></label></section>
    </fieldset></WarehouseDisabledHint>
    <template v-if="committed" #footer><button type="button" class="wm-primary-button" @click="close">返回入库列表</button></template>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
