<script setup>
import { sourceBatchErrors } from "@/data/batchInbound.js";
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import {sourceCost} from '@/data/inventoryCosts.js';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { computed, reactive, ref, watch } from "vue";
import { PackageCheck, Search } from "@lucide/vue";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import MovementDialog from "./MovementDialog.vue";
import FinanceSnapshotDetails from './FinanceSnapshotDetails.vue';
import { useDraftTransition } from "@/composables/useDraftTransition.js";
import { useBatchSubmission } from "@/composables/useBatchSubmission.js";
import { purchaseLineProgress, purchaseOrderStatus } from "@/data/movementSelectors.js";
import { currentOperatorName } from "@/data/currentOperator.js";
import { useCompanyWorkspace } from "@/composables/useCompanyWorkspace.js";
import { formatQuantity as formatNumber } from "@/utils/quantities.js";
import { receivingEligibility } from "@/data/receivingEligibility.js";
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";

const props = defineProps({ open: { type: Boolean, default: false }, embedded:Boolean, footerTarget: Object, suspended: Boolean, record: {type:Object,default:null}, sourceKind:{type:String,default:"purchase"} });
const emit = defineEmits(["close", "dirty-change", "busy-change", "saved", "open-record", "modal-change"]);
const companyWorkspace = useCompanyWorkspace(props, emit);
const { state, actions, queries } = companyWorkspace;
const query = reactive({ orderNo: "", taskNo: "", supplier: "", material: "", startDate: "", endDate: "", status: "" });
const appliedQuery = ref({});
const selectedId = ref("");
const draft = reactive({ date: "", owner: "", note: "", lines: [], submissionToken: "" });
const snapshot = ref("");
const submission = useBatchSubmission();
const { error, busy, committed, uncertain } = submission;
const discardOpen = ref(false);

const sourceOrders = computed(() => props.sourceKind === "outsourced" ? state.outsourcedOrders : state.purchaseOrders);
const sourceList=usePagedWarehouseList(()=>`form:${props.sourceKind}`,'operations/movement-sources',()=>({direction:'inbound',sourceType:props.sourceKind,
  filters:{id:appliedQuery.value.orderNo,taskNo:appliedQuery.value.taskNo,party:appliedQuery.value.supplier,material:appliedQuery.value.material,
    dateStart:appliedQuery.value.startDate,dateEnd:appliedQuery.value.endDate,status:({'待入库':'待收货','部分入库':'部分收货'}[appliedQuery.value.status] || appliedQuery.value.status)}}),
  {workspace:companyWorkspace,enabled:()=>state.meta.loaded && props.open && !props.record});
const orders=computed(()=>props.record?sourceOrders.value.filter(row=>row.id===props.record.id):sourceList.rows.value);
const selectedOrder = computed(() => sourceOrders.value.find((row) => row.id === selectedId.value));
const eligibility = computed(() => orderEligibility(selectedOrder.value));
function orderEligibility(order) { return receivingEligibility(state, props.sourceKind, order); }
function movementSuggestions(field, params) {
  const filters = {
    id: query.orderNo,
    taskNo: query.taskNo,
    party: query.supplier,
    material: query.material,
    dateStart: query.startDate,
    dateEnd: query.endDate,
  };
  return queries.suggestions('operations/movement-sources', {
    direction: 'inbound', sourceType: props.sourceKind, ...params,
    candidateField: field, filters: JSON.stringify(filters), freeText: 'true',
  });
}
provideSearchSelectScope(()=>[state.meta.companyId,props.sourceKind,query]);
const relatedList=usePagedWarehouseList(()=>`form:receipts:${props.sourceKind}:${selectedId.value}`,'operations/movement-records',()=>({direction:'inbound',sourceType:props.sourceKind,sourceId:selectedId.value}),{workspace:companyWorkspace,enabled:()=>Boolean(selectedId.value)});
const relatedRecords = relatedList.rows;
const dirty = computed(() => uncertain.value || (!committed.value && Boolean(selectedId.value) && JSON.stringify(draft) !== snapshot.value));
const transition = useDraftTransition({ dirty, busy, confirmOpen: discardOpen });

function activeWarehouses() {
  return state.warehouses.filter(row => row.status === '在用' && String(row.companyId) === String(state.meta.companyId)
    && (props.sourceKind !== 'purchase' || (selectedOrder.value?.warehouseIds || []).includes(row.id)));
}

function locations(warehouse) {
  return state.locations.filter((row) => row.warehouseId === warehouse && ["在用", "预警"].includes(row.status));
}

function selectOrder(order) {
  if (order.id === selectedId.value) return;
  transition.request(async () => {busy.value=true;try{const fresh=await queries.prepareSource(props.sourceKind,order.id);applySelection(fresh);}catch(reason){error.value=reason.message;}finally{busy.value=false;}});
}

function applySelection(order) {
  submission.reset();
  selectedId.value = order.id;
  draft.sourceRevision = order.revision;
  draft.date = state.meta.businessDate;
  draft.owner = currentOperatorName();
  draft.note = "";
  draft.submissionToken = globalThis.crypto.randomUUID();
  draft.lines = order.lines.map((line) => {
    const material = state.materials.find((row) => row.id === line.materialId);
    const warehouse = activeWarehouses().find(row=>row.id===material?.defaultWarehouseId)?.id || activeWarehouses()[0]?.id || "";
    const progress = purchaseLineProgress(state, order, line);
    return { unitCost:sourceCost(line), lineId: line.id, selected: progress.remaining > 0, quantity: progress.remaining, warehouse, location: locations(warehouse)[0]?.id || "", batch: `RK-${state.meta.businessDate.replaceAll("-", "")}` };
  });
  snapshot.value = JSON.stringify(draft);
  error.value = "";
}

function resetSearch() {
  Object.keys(query).forEach((key) => { query[key] = ""; });
  appliedQuery.value = {};
}

function syncWarehouse(line) {
  if (!locations(line.warehouse).some((row) => row.id === line.location)) line.location = locations(line.warehouse)[0]?.id || "";
}
function lineSelectionReason(line) {
  if (!eligibility.value.canWork) return eligibility.value.disabledReason || "当前来源不可办理";
  if (purchaseLineProgress(state, selectedOrder.value, line).remaining <= 0) return "剩余数量为 0";
  const available = activeWarehouses();
  if (!available.length) return "没有有效入库仓库";
  const warehouse = draft.lines.find(row => row.lineId === line.id)?.warehouse || available[0]?.id;
  if (!locations(warehouse).length) return "所选仓库没有有效库位";
  return "";
}
function lineReasonId(line) {
  return `wm-purchase-selection-${line.id}`.replace(/[^a-zA-Z0-9_-]/g, "-");
}

function requestClose() {
  if (props.embedded) emit("close");
  else transition.request(closeNow);
}

function closeNow() {
  transition.cancel();
  selectedId.value = "";
  snapshot.value = "";
  emit("dirty-change", false);
  emit("close");
}

async function submit(confirmation = {}) {
  const result = await submission.submit(() => {
    if (!eligibility.value.canWork) throw new Error(eligibility.value.disabledReason);
    if (draft.sourceRevision !== selectedOrder.value?.revision) throw new Error('来源版本已变化，原草稿保留，请重新核对');
    return { ...confirmation, orderId: selectedOrder.value.id, revision: draft.sourceRevision, date: draft.date, owner: draft.owner, note: draft.note, submissionToken: globalThis.crypto.randomUUID(), lines: draft.lines };
  }, payload => actions[props.sourceKind === 'outsourced' ? 'createOutsourcedReceipt' : 'createPurchaseReceipt'](payload));
  if (!result?.ok) return;
  snapshot.value = JSON.stringify(draft);
  emit("dirty-change", false);
  emit("saved", result);
  if(result.refreshRequired){error.value=result.message;return;}
  if (!props.embedded) emit("close");
}

watch(() => props.open, (open) => {
  if (!open) return;
  resetSearch();
  error.value = "";
  snapshot.value = "";
  const fixed = props.record ? sourceOrders.value.find(row => String(row.id) === String(props.record.id)) || props.record : null;
  if (fixed) applySelection(fixed);
  else selectedId.value = "";
});
watch(dirty, (value) => emit("dirty-change", value));
watch(busy,value=>emit('busy-change',value),{flush:'sync'});
watch(discardOpen, value => emit('modal-change', value), { flush: 'sync' });
companyWorkspace.bindGuard({dirty,busy,reset:()=>{submission.reset(); snapshot.value=JSON.stringify(draft); emit("dirty-change",false);}});
watch(() => state.meta.loaded, loaded => { if (loaded && props.open && !busy.value && !dirty.value && !committed.value) { resetSearch(); const row=sourceOrders.value.find(r=>String(r.id)===String(props.record?.id)); if(row)applySelection(row); else if(!props.record){selectedId.value="";snapshot.value=JSON.stringify(draft);} } });

defineExpose({ discardPendingChanges: () => {
  transition.cancel();
  submission.reset();
  if (snapshot.value) Object.assign(draft, JSON.parse(snapshot.value));
  emit('dirty-change', false);
} });
</script>

<template>
  <MovementDialog :validation-message="uncertain || committed || !selectedOrder ? '' : sourceBatchErrors(state,sourceKind,{date:draft.date,ownerName:draft.owner,orders:[{orderId:selectedId,revision:draft.sourceRevision,number:selectedOrder.number,confirmed:true,lines:draft.lines}]})[0]?.message || ''" :requirements-readonly="committed || !eligibility.canWork" :open="open" :embedded="embedded" :footer-target="footerTarget" :suspended="suspended||discardOpen" :title="sourceKind==='outsourced'?'委外订单收货':'采购订单收货'" :subtitle="sourceKind==='outsourced'?'登记委外收货，完成上架后才记账':'登记收货后先质检，合格品完成上架才记账'" :busy="busy" :confirm-disabled="committed || (!uncertain && (!eligibility.canWork || !draft.lines.some(line => line.selected && Number(line.quantity) > 0)))" :confirm-disabled-reason="committed ? '本次操作已成功，请勿重复提交' : (!eligibility.canWork ? eligibility.disabledReason : '请至少勾选一项数量为正的可收货明细')" confirm-text="登记收货" :confirmation="{ title: '确认登记收货吗？', message: sourceKind === 'outsourced' ? '确认后将生成委外待上架收货记录。' : '确认后将生成采购待质检收货记录，当前不会直接增加库存。', confirmText: '确认登记收货' }" @close="requestClose" @confirm="submit">
    <div v-if="error" class="wm-form-error" role="alert">{{ error }}</div>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="busy || uncertain || committed" :reason="(busy || uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="busy || uncertain || committed">
    <div class="wm-movement-flow-layout">
      <section v-if="!embedded && !record" class="wm-movement-form-card">
        <header><h3>查找采购订单</h3></header>
        <form class="wm-movement-flow-search" @submit.prevent="appliedQuery = { ...query }">
          <label><span>采购单据号</span><WarehouseSearchSelect v-model="query.orderNo" free-value placeholder="如 PO-260912-21" aria-label="采购单据号" :fetch-options="params => movementSuggestions('id', params)" /></label>
          <label><span>任务单号</span><WarehouseSearchSelect v-model="query.taskNo" free-value placeholder="输入采购任务单号" aria-label="任务单号" :fetch-options="params => movementSuggestions('taskNo', params)" /></label>
          <label><span>供货商</span><WarehouseSearchSelect v-model="query.supplier" free-value placeholder="输入供货商名称" aria-label="供货商" :fetch-options="params => movementSuggestions('party', params)" /></label>
          <label><span>物料</span><WarehouseSearchSelect v-model="query.material" free-value placeholder="编码、名称或规格型号" aria-label="物料" :fetch-options="params => movementSuggestions('material', params)" /></label>
          <label><span>订单日期 · 从</span><WarehouseDatePicker v-model="query.startDate" control-height="28px" placeholder="开始日期" aria-label="订单日期起" /></label>
          <label><span>订单日期 · 至</span><WarehouseDatePicker v-model="query.endDate" control-height="28px" placeholder="结束日期" aria-label="订单日期止" /></label>
          <label><span>入库进度</span><WarehouseSearchSelect v-model="query.status" :options="[{value:'',label:'全部进度'},{value:'待入库',label:'待入库'},{value:'部分入库',label:'部分入库'},{value:'已完成',label:'已完成'}]" aria-label="入库进度" placeholder="全部进度" /></label>
          <div class="wm-movement-flow-search-actions"><button type="button" class="wm-secondary-button" @click="resetSearch">重置</button><button type="submit" class="wm-primary-button"><Search class="h-4 w-4" />查询订单</button></div>
        </form>
      </section>
      <section v-if="!embedded && !record" class="wm-movement-form-card">
        <header><h3>采购订单列表 · {{ record ? orders.length : sourceList.result.value.pagination.total }} 单</h3></header>
        <div class="wm-movement-flow-table"><table v-disabled-region="{ disabled: sourceList.result.value.loading, reason: '正在加载来源单据，请稍候' }"><thead><tr><th>采购单据号</th><th>任务单号</th><th>供货商</th><th>订单日期</th><th>预计到货</th><th>物料种类</th><th>入库进度</th><th>操作</th></tr></thead><tbody :inert="sourceList.result.value.loading ? true : undefined" :aria-busy="sourceList.result.value.loading">
          <tr v-for="order in orders" :key="order.id" v-record-row="{ open: () => selectOrder(order), disabled: busy , reason: '正在处理当前操作，请稍候' }" :class="{ 'is-selected': order.id === selectedId }"><td><strong>{{ order.number || order.id }}</strong></td><td>{{ order.taskNo }}</td><td>{{ order.supplier }}</td><td><WarehouseTime :value="order.date" precision="date" /></td><td><WarehouseTime :value="order.dueDate" precision="date" /></td><td>{{ order.lines.length }} 种</td><td><WarehouseStatusBadge :status="purchaseOrderStatus(state, order)" /><small v-if="!orderEligibility(order).canWork">{{ orderEligibility(order).disabledReason }}</small></td><td><button type="button" class="wm-link-button" @click="selectOrder(order)">{{ orderEligibility(order).canWork ? "查看物料 / 办理入库" : "查看物料" }}</button></td></tr>
          <tr v-if="!sourceList.result.value.loading && !sourceList.result.value.error && !orders.length"><td colspan="8" class="wm-table-empty">没有找到符合条件的采购订单</td></tr>
        </tbody></table></div>
        <WarehousePagination :request-key="sourceList.result.value.ticket" :loaded="sourceList.result.value.hasResult" v-if="!record" v-model:page="sourceList.page.value" v-model:page-size="sourceList.pageSize.value" :total="sourceList.result.value.pagination.total" :loading="sourceList.result.value.loading" :error="sourceList.result.value.error" :disabled="dirty || busy" :disabled-reason="(dirty ? ('当前有未保存草稿，请先保存或放弃修改再翻页') : ('正在处理当前操作，请稍候'))" @retry="sourceList.reload()" />
      </section>
      <div v-if="selectedOrder" class="wm-movement-form-stack">
        <section class="wm-movement-form-card">
          <header><div><h3>来源订单 · {{ selectedOrder.number || selectedOrder.id }}</h3><p>{{ selectedOrder.supplier }} · {{ selectedOrder.taskNo }}</p></div><WarehouseStatusBadge :status="purchaseOrderStatus(state, selectedOrder)" /></header>
          <details><summary>查看来源订单字段</summary><FinanceSnapshotDetails :record="{...selectedOrder,sourceType:sourceKind}" :actual="false" :displayed-header-keys="['buyerName']" :displayed-line-keys="['receivedQuantity','remainingQuantity']" /></details>
          <p v-if="!eligibility.canWork" class="wm-scope-readonly" role="status">{{ eligibility.disabledReason }}</p>
          <div class="wm-movement-flow-summary"><div><span>供货商</span><strong>{{ selectedOrder.supplier }}</strong></div><div><span>任务单号</span><strong>{{ selectedOrder.taskNo }}</strong></div><div><span>订单日期</span><strong><WarehouseTime :value="selectedOrder.date" precision="date" /></strong></div><div><span>预计到货</span><strong><WarehouseTime :value="selectedOrder.dueDate" precision="date" /></strong></div><div><span>采购经办</span><strong>{{ selectedOrder.buyer }}</strong></div><div v-if="selectedOrder.note"><span>采购备注</span><strong>{{ selectedOrder.note }}</strong></div></div>
        </section>
        <section class="wm-movement-form-card">
          <header><h3>本次收货信息</h3></header>
          <div class="wm-movement-flow-fields"><label><WarehouseFieldLabel required>本次到货日期</WarehouseFieldLabel><WarehouseDatePicker v-model="draft.date" aria-required="true" aria-label="本次到货日期" /></label><label><WarehouseFieldLabel required>收货经办人</WarehouseFieldLabel><input v-model="draft.owner" required /></label></div>
        </section>
        <section class="wm-movement-form-card">
          <header><h3>收货物料明细</h3></header>
          <div class="wm-movement-flow-table"><table><thead><tr><th>选择</th><th>物料编码 / 名称</th><th>规格型号</th><th>单位</th><th>订购数量</th><th>已入库</th><th>剩余可入库</th><th><WarehouseFieldLabel required>库存单位成本</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>本次数量</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>入库仓库 / 库位</WarehouseFieldLabel></th></tr></thead><tbody>
          <tr v-for="(line, index) in selectedOrder.lines" :key="line.id"><td><WarehouseSelectionHint :id="lineReasonId(line)" :reason="lineSelectionReason(line)" :label="`${line.code} 选择提示`"><input v-model="draft.lines[index].selected" type="checkbox" :disabled="Boolean(lineSelectionReason(line))" :aria-describedby="lineSelectionReason(line) ? lineReasonId(line) : undefined" :aria-label="`选择 ${line.code}`" /></WarehouseSelectionHint></td><td><strong>{{ line.code }}</strong><small>{{ line.name }}</small></td><td>{{ line.spec }}</td><td>{{ line.unit }}</td><td>{{ formatNumber(line.quantity) }}</td><td>{{ formatNumber(purchaseLineProgress(state, selectedOrder, line).received) }}</td><td><strong>{{ formatNumber(purchaseLineProgress(state, selectedOrder, line).remaining) }}</strong></td><td><WarehouseUnitCost v-model="draft.lines[index].unitCost" :line="{...line,...draft.lines[index],documentNo:selectedOrder.number}" :disabled="!draft.lines[index].selected" :source="sourceCost(line) === '' ? '本次补填；来源未提供' : '来源单价预填，可填写本次库存成本'" /></td><td><WarehouseDisabledHint  :disabled="!draft.lines[index].selected" :reason="'请先勾选本行明细'" :label="`${line.code} 本次入库数量`"><input :aria-required="draft.lines[index].selected" :value="draft.lines[index].quantity" @input="draft.lines[index].quantity=$event.target.value" type="number" min="0.000001" :max="purchaseLineProgress(state, selectedOrder, line).remaining" step="any" :disabled="!draft.lines[index].selected" :aria-label="`${line.code} 本次入库数量`" /></WarehouseDisabledHint></td><td><div class="wm-purchase-destination"><WarehouseSearchSelect :required="draft.lines[index].selected" v-model="draft.lines[index].warehouse" :options="activeWarehouses().map(warehouse => ({ value: warehouse.id, label: warehouse.name }))" :disabled="!draft.lines[index].selected" :disabled-reason="'请先勾选本行明细'" :aria-label="`${line.code} 入库仓库`" placeholder="选择仓库" @change="syncWarehouse(draft.lines[index])" /><WarehouseEntitySelect :required="draft.lines[index].selected" v-model="draft.lines[index].location" resource="master-data/locations" :filters="{warehouseId:draft.lines[index].warehouse}" :disabled="!draft.lines[index].selected||busy" :disabled-reason="(!draft.lines[index].selected ? ('请先勾选本行明细') : ('正在处理当前操作，请稍候'))" :label="`${line.code} 上架库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" /></div></td></tr>
          </tbody></table></div>
        </section>
        <section class="wm-movement-form-card">
          <header><h3>收货备注</h3></header>
          <div class="wm-movement-flow-fields"><label style="grid-column: 1 / -1"><span>收货备注</span><input v-model="draft.note" placeholder="可填写送货单号、到货说明等" /></label></div>
        </section>
        <section class="wm-movement-form-card">
          <header><h3>关联入库单</h3></header>
          <div v-if="relatedRecords.length" class="wm-movement-related"><WarehouseDisabledHint v-for="record in relatedRecords" :key="record.id" :disabled="relatedList.result.value.loading" :reason="'正在加载关联单据，请稍候'"><button :disabled="relatedList.result.value.loading" type="button" class="wm-link-button" @click="emit('open-record', record)">{{ record.number || record.id }} · {{ record.warehouse }} / {{ record.location }} · {{ record.status }}</button></WarehouseDisabledHint></div>
          <WarehousePagination :request-key="relatedList.result.value.ticket" :loaded="relatedList.result.value.hasResult" v-model:page="relatedList.page.value" v-model:page-size="relatedList.pageSize.value" :total="relatedList.result.value.pagination.total" :loading="relatedList.result.value.loading" :error="relatedList.result.value.error" @retry="relatedList.reload()" />
        </section>
      </div>
      <div v-else class="wm-movement-empty"><PackageCheck class="h-5 w-5" />请选择采购订单</div>
    </div>
    </fieldset></WarehouseDisabledHint>
  </MovementDialog>
  <UnsavedChangesDialog :open="discardOpen" fallback-focus-selector=".wm-dialog-movement-flow" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
