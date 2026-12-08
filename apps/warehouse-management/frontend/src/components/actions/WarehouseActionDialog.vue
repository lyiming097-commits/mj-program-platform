<script setup>
import { actionInputError } from "@/data/actionRequirements.js";
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, nextTick, reactive, ref, watch } from "vue";
import { transferDestinationLocations as destinationLocations, transferSourceRestriction } from "@/data/warehouseTransferRules.js";
import ManualMovementLines from "./ManualMovementLines.vue";
import FinanceDescriptionFields from '../movements/FinanceDescriptionFields.vue';
import TransferStockPicker from "./TransferStockPicker.vue";
import TransferCompanyPicker from './TransferCompanyPicker.vue';
import { validateManualLines, validateTransferLines } from "@/data/batchEditing.js";
import { useBatchSubmission } from "@/composables/useBatchSubmission.js";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import WarehouseEntitySelect from "@/components/common/WarehouseEntitySelect.vue";
import WarehouseSearchSelect from "@/components/common/WarehouseSearchSelect.vue";
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import { movementRequiresPutaway } from "@/data/movementSelectors.js";
import { currentOperatorName } from "@/data/currentOperator.js";
import { useCompanyWorkspace } from "@/composables/useCompanyWorkspace.js";
import { availableQuantity, purchaseLineRemaining } from "@/data/warehouseSelectors.js";
import { scanBarcode } from "@/data/warehouseScan.js";
import { formatNumber } from "@/utils/formatters.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  action: { type: String, default: "" },
  record: { type: Object, default: null },
  preset: { type: Object, default: null },
  suspended: { type: Boolean, default: false },
});
const emit = defineEmits(["close", "dirty-change", "busy-change", "saved", "scan-result"]);
const companyWorkspace = useCompanyWorkspace(props, emit);
const { state, actions, queries } = companyWorkspace;
const draft = reactive({});
const error = ref("");
const submission = useBatchSubmission();
const { busy, committed, uncertain } = submission;
const confirmDiscard = ref(false);
const pendingSourceId = ref("");
const pendingTransferFrom = ref("");
const destinationConfirm = ref(false);
const savedSnapshot = ref("");

function comparableDraft(value) {
  if (Array.isArray(value)) return value.map(comparableDraft);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.entries(value)
      .filter(([key]) => !key.endsWith("Record"))
      .map(([key, item]) => [key, comparableDraft(item)]),
  );
}

function draftSnapshot() {
  return JSON.stringify(comparableDraft(draft));
}

const titles = {
  purchase: ["采购入库", "按采购订单登记本次到货"],
  "production-inbound": ["生产完工入库", "按生产任务登记完工物料"],
  "production-outbound": ["生产领料", "按生产任务选择库存批次"],
  "sales-outbound": ["销售出库", "仅处理主管审批通过的销售申请"],
  "outsourced-inbound": ["委外入库", "按委外来源登记入库物料"],
  "return-inbound": ["退料入库", "按退料来源登记退回物料"],
  "other-inbound": ["其他入库", "登记其他来源的入库物料"],
  "transfer-outbound": ["仓间调拨出库", "按调拨场景登记出库物料"],
  "other-outbound": ["其他出库", "登记其他去向的出库物料"],
  inbound: ["新建入库单", "退料、委外或其他入库"],
  outbound: ["新建出库单", "仓间调拨或其他出库"],
  transfer: ["发起调拨", "按库存批次登记仓间移动"],
  count: ["新建盘点", "创建仓库盘点任务"],
  adjust: ["库存调整", "登记盘盈、盘亏或数量修正"],
  scan: ["条码扫描", "输入或粘贴物料、批次、库位或单据条码"],
  arrival: ["到货核验", "核对入库单实到数量"],
  putaway: ["作业分配", "为到货物料分配上架库位和负责人"],
};
const title = computed(() => titles[props.action]?.[0] || "仓储操作");
const subtitle = computed(() => titles[props.action]?.[1] || "");
const dirty = computed(() => props.open && (uncertain.value || (!committed.value && draftSnapshot() !== savedSnapshot.value)));
const sourceMode = computed(() => ["production-inbound", "production-outbound", "sales-outbound", "outsourced-inbound", "return-inbound"].includes(props.action));
const manualMode = computed(() => ["inbound", "outbound", "other-inbound", "transfer-outbound", "other-outbound"].includes(props.action));
const sourceRows = computed(() => {
  if (props.action === "sales-outbound") return state.salesRequests.filter((row) => row.approvalStatus === "已通过" && row.warehouseStatus !== "已出库");
  if (props.action === "outsourced-inbound") return state.outsourcedReceipts.filter((row) => row.status === "待入库");
  if (props.action === "return-inbound") return state.returnReceipts.filter((row) => row.status === "待入库");
  return state.productionTasks.filter((row) => props.action === "production-inbound" ? row.status === "待入库" : row.status === "待领料");
});
const sourceLabel = computed(() => ({
  "sales-outbound": "销售申请",
  "outsourced-inbound": "委外来源",
  "return-inbound": "退料来源",
}[props.action] || "生产任务"));
const movementKind = computed(() => ["outbound", "production-outbound", "sales-outbound", "transfer-outbound", "other-outbound", "outbound"].includes(props.action) ? "outbound" : "inbound");
const warehouseLocations = computed(() => state.locations.filter((row) => row.warehouseId === draft.warehouse && ["在用", "预警"].includes(row.status)));
const transferTargetLocations = computed(() => transferDestinationLocations(draft.to));
const transferStock = computed(() => state.stock.filter((row) => row.warehouseId === draft.from && !transferSourceRestriction(state, row)));
const arrivalRequiresPutaway = computed(() => movementRequiresPutaway(props.record));

function transferDestinationLocations(warehouseName) {
  return destinationLocations(state, warehouseName);
}

function stockCanShip(row) {
  return availableQuantity(row) > 0 && !["已锁定", "已封存", "待处理"].includes(row.status);
}

function purchaseLineSelectionReason(line) {
  const remaining = purchaseLineRemaining(state, draft.orderId, line.lineId);
  if (remaining <= 0) return "剩余数量为 0";
  if (!warehouseLocations.value.length) return "所选仓库没有有效库位";
  return "";
}

function purchaseLineReasonId(line) {
  return `wm-legacy-purchase-selection-${line.lineId}`.replace(/[^a-zA-Z0-9_-]/g, "-");
}

function clearDraft() {
  Object.keys(draft).forEach((key) => delete draft[key]);
}

function initialMovementLine(kind) {
  if (kind === "outbound") {
    const stock = state.stock.find((row) => stockCanShip(row));
    return { stockId: stock?.id || "", materialId: stock?.materialId || "", code: stock?.code || "", name: stock?.name || "", unit: stock?.unit || "件", batch: stock?.batch || "", quantity: 1, location: stock?.locationId || "" };
  }
  const material = state.materials.find((row) => row.status === "启用");
  return { materialId: material?.id || "", code: material?.code || "", name: material?.name || "", unit: material?.unit || "件", batch: `RK${state.meta.businessDate.replaceAll("-", "")}`, quantity: 1, location: "" };
}

function sourceDefaultWarehouse() {
  const source = sourceRows.value[0];
  const material = state.materials.find((row) => row.id === source?.lines?.[0]?.materialId);
  return source?.warehouseId || material?.defaultWarehouseId || state.warehouses.find((row) => row.status === "在用")?.id || "";
}

function sourceDisplayName(source) {
  return source?.customer || source?.supplier || source?.party || source?.workshop || source?.target || "来源单据";
}

function sourceStatusLabel(source) {
  const status = source?.approvalStatus || source?.status;
  return status ? ` · ${status}` : "";
}

function manualDefaultType() {
  return ({ "other-inbound": "其他入库", "transfer-outbound": "仓间调拨出库", "other-outbound": "其他出库" }[props.action]) || state.settings.movementTypes[movementKind.value].at(-1);
}

function initialize() {
  clearDraft();
  submission.reset();
  pendingTransferFrom.value = "";
  pendingSourceId.value = "";
  error.value = "";
  confirmDiscard.value = false;
  const defaultWarehouse = state.warehouses.find((row) => row.status === "在用")?.id || "";
  if (props.action === "purchase") {
    Object.assign(draft, { orderId: state.purchaseOrders[0]?.id || "", warehouse: defaultWarehouse, date: state.meta.businessDate, owner: currentOperatorName(), note: "", lines: [] });
    syncPurchaseOrder();
  } else if (sourceMode.value) {
    Object.assign(draft, { sourceId: sourceRows.value[0]?.id || "", warehouse: props.action === "production-outbound" || props.action === "sales-outbound" ? (sourceDefaultWarehouse()) : sourceDefaultWarehouse(), location: "", date: state.meta.businessDate, owner: currentOperatorName(), note: "", items: [] });
    syncSource();
  } else if (manualMode.value) {
    const kind = movementKind.value;
    Object.assign(draft, { kind, type: manualDefaultType(), party: "", source: "手工创建", warehouse: defaultWarehouse, location: "", date: state.meta.businessDate, owner: currentOperatorName(), note: "", items: [initialMovementLine(kind)] });
  } else if (props.action === "transfer") {
    const presetStock = state.stock.find((row) => row.id === props.preset?.stockId);
    const from = props.preset?.from || presetStock?.warehouseId || defaultWarehouse;
    const requestedTarget = state.warehouses.find((row) => row.status === "在用" && row.id === props.preset?.to && row.id !== from);
    const to = requestedTarget?.id || state.warehouses.find((row) => row.status === "在用" && row.id !== from)?.id || "";
    const toLocation = transferDestinationLocations(to)[0]?.id || "";
    const items = presetStock
      ? [{ stockId: presetStock.id, quantity: Number(props.preset?.quantity || 1), toLocation }]
      : [];
    Object.assign(draft, { from, to, toCompanyId:state.meta.companyId, toWarehouseRecord:state.warehouses.find(row=>row.id===to)||null,
      date: state.meta.businessDate, owner: currentOperatorName(), note: "", items });
  } else if (props.action === "count") {
    Object.assign(draft, { warehouse: defaultWarehouse, scope: "全部库存", planDate: state.meta.businessDate, owner: currentOperatorName(), difference: 0, note: "盘点前冻结相关库位的出入库作业。" });
  } else if (props.action === "adjust") {
    Object.assign(draft, { stockId: props.record?.id || state.stock[0]?.id || "", quantity: 0, reason: "" });
  } else if (props.action === "scan") {
    Object.assign(draft, { operation: props.record?.kind === "outbound" ? "出库复核" : props.record ? "入库收货" : props.preset?.operation || "库存查询", warehouse: props.record?.warehouseId || props.preset?.warehouse || defaultWarehouse, barcodeText: props.record?.kind && props.record?.id ? `DOC-${props.record.id}` : "", location: "", quantity: "", note: "" });
  } else if (props.action === "arrival") {
    Object.assign(draft, {
      quantities: Object.fromEntries((props.record?.items || []).map((line) => [line.id || line.code, line.registeredQuantity ?? line.quantity])),
      batches: Object.fromEntries((props.record?.items || []).map((line) => [line.id || line.code, line.batch || ""])),
      location: props.record?.defaultLocationId || props.record?.items?.[0]?.locationId || "",
      arrivalNote: props.record?.arrivalNote || "",
    });
  } else if (props.action === "putaway") {
    const defaultLocation = state.locations.find((row) => row.warehouseId === props.record?.warehouseId && ["在用", "预警"].includes(row.status))?.id || "";
    Object.assign(draft, {
      owner: props.record?.putawayAssignment?.owner || props.record?.owner || currentOperatorName(),
      locations: Object.fromEntries((props.record?.items || []).map((line) => [line.id || line.code, line.locationId || defaultLocation])),
    });
  }
  for (const line of draft.items || []) line.key ||= globalThis.crypto.randomUUID();
  nextTick(() => { savedSnapshot.value = draftSnapshot(); emit("dirty-change", false); });
}

function syncPurchaseOrder() {
  const order = state.purchaseOrders.find((row) => row.id === draft.orderId);
  if (!order) return;
  const firstMaterial = state.materials.find((row) => row.id === order.lines[0]?.materialId);
  draft.warehouse = firstMaterial?.defaultWarehouseId || draft.warehouse;
  draft.lines = order.lines.map((line) => ({ lineId: line.id, selected: purchaseLineRemaining(state, order.id, line.id) > 0, quantity: purchaseLineRemaining(state, order.id, line.id), batch: `RK${state.meta.businessDate.replaceAll("-", "")}`, location: state.locations.find((row) => row.warehouseId === (state.materials.find((item) => item.id === line.materialId)?.defaultWarehouseId || draft.warehouse) && ["在用", "预警"].includes(row.status))?.id || "" }));
}

function syncSource() {
  const source = sourceRows.value.find((row) => row.id === draft.sourceId);
  if (!source) return;
  if (props.action === "sales-outbound" && source.approvalStatus !== "已通过") draft.items = [];
  else draft.items = source.lines.map((line) => {
    const stock = state.stock.find((row) => row.materialId === line.materialId && row.warehouseId === draft.warehouse && stockCanShip(row));
    return { lineId: line.id, materialId: line.materialId, code: line.code, name: line.name, spec: line.spec, unit: line.unit, quantity: line.quantity, batch: line.batch || stock?.batch || `RK${state.meta.businessDate.replaceAll("-", "")}`, stockId: stock?.id || "", location: stock?.locationId || warehouseLocations.value[0]?.id || "" };
  });
}

function syncSourceWarehouse() {
  if (!sourceMode.value) return;
  for (const line of draft.items || []) {
    if (movementKind.value === "outbound") {
      const stock = state.stock.find(row => row.id === line.stockId && row.warehouseId === draft.warehouse && stockCanShip(row));
      if (!stock) {
        line.stockId = state.stock.find(row => row.materialId === line.materialId && row.warehouseId === draft.warehouse && stockCanShip(row))?.id || "";
        syncLineStock(line);
      }
    } else if (!warehouseLocations.value.some(row => row.id === line.location)) {
      line.location = warehouseLocations.value[0]?.id || "";
    }
  }
}

function syncLineMaterial(line) {
  const material = state.materials.find((row) => row.id === line.materialId);
  if (material) Object.assign(line, { name: material.name, unit: material.unit, spec: material.spec });
}

function syncLineStock(line) {
  const stock = state.stock.find((row) => row.id === line.stockId);
  if (stock) Object.assign(line, { materialId: stock.materialId, code: stock.code, name: stock.name, unit: stock.unit, spec: stock.spec, batch: stock.batch, location: stock.locationId });
}

function requestTransferFrom(value) {
  if (busy.value || value === draft.from) return;
  if (draft.items.length) { pendingTransferFrom.value = value; confirmDiscard.value = true; }
  else applyTransferFrom(value);
}
function applyTransferFrom(value) {
  draft.from = value; draft.items = [];
  if (draft.to === value) draft.to = state.warehouses.find(row => row.id !== value && row.status === '在用')?.id || '';
  if(draft.toCompanyId===state.meta.companyId)draft.toWarehouseRecord=state.warehouses.find(row=>row.id===draft.to)||null;
}

function syncTransferTargetLocations() {
  if (props.action !== "transfer") return;
  if (draft.toCompanyId!==state.meta.companyId) return;
  const choices = transferTargetLocations.value;
  for (const line of draft.items || []) {
    if (!choices.some((location) => location.id === line.toLocation)) line.toLocation = choices[0]?.id || "";
  }
}

function changeTransferCompany(value) {
  draft.toCompanyId=value;draft.to='';draft.toWarehouseRecord=null;
  for(const line of draft.items)Object.assign(line,{toMaterialId:'',toMaterialRecord:null,toLocation:'',toLocationRecord:null});
}

function requestClose() {
  if (busy.value) return;
  if (dirty.value) confirmDiscard.value = true;
  else closeNow();
}

function requestSourceChange(nextSourceId) {
  if (nextSourceId === draft.sourceId) return;
  if (dirty.value) {
    pendingSourceId.value = nextSourceId;
    confirmDiscard.value = true;
    return;
  }
  applySourceChange(nextSourceId);
}

function applySourceChange(nextSourceId) {
  pendingSourceId.value = "";
  draft.sourceId = nextSourceId;
  syncSource();
  savedSnapshot.value = draftSnapshot();
  emit("dirty-change", false);
}

function confirmDiscardAction() {
  if (pendingTransferFrom.value) {
    applyTransferFrom(pendingTransferFrom.value); pendingTransferFrom.value = ''; confirmDiscard.value = false; return;
  }
  if (pendingSourceId.value) {
    const nextSourceId = pendingSourceId.value;
    confirmDiscard.value = false;
    clearDraft();
    initialize();
    applySourceChange(nextSourceId);
    return;
  }
  closeNow();
}

function closeNow() {
  confirmDiscard.value = false;
  pendingSourceId.value = "";
  pendingTransferFrom.value = "";
  savedSnapshot.value = draftSnapshot();
  emit("dirty-change", false);
  emit("close");
}

function resultNotice(result) {
  if (!result?.ok) { error.value = result?.message || "操作失败"; return; }
  savedSnapshot.value = draftSnapshot();
  emit("dirty-change", false);
  emit("saved", result);
  if (result.refreshRequired) { committed.value = true; error.value = result.message; return; }
  emit("close");
}

async function submit(confirmation={}) {
  if (busy.value) return;
  if (manualMode.value || props.action === 'transfer') {
    const result = await submission.submit(() => {
      const message = manualMode.value ? validateManualLines(state, draft) : validateTransferLines(state, draft);
      if (message) throw new Error(message);
      return { ...draft, ...confirmation, key: globalThis.crypto.randomUUID() };
    }, payload => manualMode.value
      ? actions.createManualMovement({ ...payload, target: payload.party, immediate: false, submissionToken: payload.key })
      : actions.createTransfer(payload));
    error.value = submission.error.value;
    if (result?.ok) resultNotice(result);
    return;
  }
  error.value = "";
  busy.value = true;
  emit("busy-change", true);
  let result;
  let scanned;
  try {
    if (props.action === "purchase") {
      result = await actions.createPurchaseReceipt({ ...draft, lines: draft.lines, type: "采购入库" });
    } else if (props.action === "production-inbound") {
      result = await actions.createProductionReceipt({ ...draft, sourceId: draft.sourceId });
    } else if (props.action === "production-outbound") {
      result = await actions.createProductionIssue({ ...draft, sourceId: draft.sourceId });
    } else if (props.action === "sales-outbound") {
      result = await actions.createSalesShipment({ ...draft, sourceId: draft.sourceId });
    } else if (props.action === "outsourced-inbound") {
      result = await actions.createOutsourcedReceipt({ ...draft, sourceId: draft.sourceId });
    } else if (props.action === "return-inbound") {
      result = await actions.createReturnReceipt({ ...draft, sourceId: draft.sourceId });
    } else if (manualMode.value) {
      result = await actions.createManualMovement({ ...draft, target: draft.party, immediate: false });
    } else if (props.action === "transfer") result = await actions.createTransfer({ ...draft, items: draft.items });
    else if (props.action === "count") result = await actions.createCount({ ...draft });
    else if (props.action === "adjust") result = await actions.adjustStock({ ...draft, ...confirmation });
    else if (props.action === "arrival") result = await actions.verifyArrival(props.record.id, { quantities: draft.quantities, batches: draft.batches, location: draft.location, note: draft.arrivalNote });
    else if (props.action === "putaway") result = await actions.assignPutaway(props.record.id, { owner: draft.owner, locations: draft.locations });
    else if (props.action === "scan") {
      const matched = await queries.scanBarcode(draft.barcodeText, draft.warehouse);
      if (!matched) { error.value = "没有识别到对应的物料、批次、库位或单据。"; return; }
      scanned = matched;
      result = { ok: true, message: "已识别" + ({ stock: "库存批次", batch: "库存批次", material: "物料", location: "库位" }[matched.kind] || "单据"), record: matched.record };
    }
    if (!scanned) resultNotice(result);
  } catch (reason) { error.value = reason.message || "操作失败"; } finally {
    busy.value = false;
    emit("busy-change", false);
  }
  if (scanned) {
    savedSnapshot.value = draftSnapshot();
    emit("dirty-change", false);
    await nextTick();
    emit("scan-result", scanned);
    resultNotice(result);
  }
}

watch(() => props.open, (open) => { if (open) initialize(); }, { immediate: true });
watch(() => draft.orderId, () => { if (props.open && props.action === "purchase") syncPurchaseOrder(); });
watch(() => draft.warehouse, () => { if (props.open) syncSourceWarehouse(); });
watch(() => draft.to, () => { if (props.open) syncTransferTargetLocations(); });
watch(dirty, (value) => emit("dirty-change", value));
watch(busy, value => emit('busy-change', value), { flush: 'sync' });

companyWorkspace.bindGuard({dirty,busy,reset:()=>{submission.reset(); savedSnapshot.value=draftSnapshot(); emit("dirty-change",false);}});
watch(() => state.meta.loaded, loaded => { if (loaded && props.open && !busy.value && !dirty.value && !uncertain.value && !committed.value) initialize(); });

defineExpose({ discardPendingChanges: closeNow });
</script>

<template>
  <WarehouseDialog :global-form="action==='scan'" :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : actionInputError(state,action,draft,record)" :open="open" :suspended="suspended || confirmDiscard || destinationConfirm" :title="title" :subtitle="subtitle" wide movement :busy="busy" :confirm-disabled="committed" :confirm-disabled-reason="committed ? '本次操作已成功，请勿重复提交；数据未刷新时请重新加载' : ('请完成必填信息并选择可办理明细')" :confirm-text="action === 'scan' ? '识别条码' : '确认保存'" :confirmation="action === 'scan' ? false : { title: '确认保存仓储业务吗？', message: '确认后将提交当前表单并按服务端规则处理。', tone: action === 'adjust' ? 'danger' : 'primary', confirmText: action === 'adjust' ? '确认调整' : '确认保存' }" @close="requestClose" @confirm="submit">
    <div v-if="error" class="wm-form-error" role="alert">{{ error }}</div>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="uncertain || committed" :reason="(uncertain ? ('提交结果尚未确认，请保留当前内容并使用原请求重试核对') : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="uncertain || committed">

    <template v-if="action === 'purchase'">
      <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>采购来源与收货信息</h3></header>
      <div class="wm-form-grid"><label><WarehouseFieldLabel required>采购订单</WarehouseFieldLabel><WarehouseSearchSelect required v-model="draft.orderId" :options="state.purchaseOrders.map(order => ({ value: order.id, label: `${order.number || order.id} · ${order.supplier || ''}` }))" placeholder="搜索采购订单" aria-label="采购订单" @change="syncPurchaseOrder" /></label><label><WarehouseFieldLabel required>入库仓库</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.warehouse" required label="入库仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse=>warehouse.status!=='在用'" /></label><label><span>到货日期</span><WarehouseDatePicker v-model="draft.date" aria-label="到货日期" /></label><label><span>收货经办人</span><input v-model="draft.owner" /></label></div>
      </section>
      <section class="wm-movement-form-card"><header><h3>采购物料明细</h3></header>
      <div class="wm-form-lines"><div v-for="line in draft.lines" :key="line.lineId" class="wm-form-line"><WarehouseSelectionHint :id="purchaseLineReasonId(line)" :reason="purchaseLineSelectionReason(line)" label="采购物料选择提示"><input v-model="line.selected" type="checkbox" :disabled="Boolean(purchaseLineSelectionReason(line))" :aria-describedby="purchaseLineSelectionReason(line) ? purchaseLineReasonId(line) : undefined" aria-label="选择采购物料" /></WarehouseSelectionHint><strong>{{ state.purchaseOrders.find(row => row.id === draft.orderId)?.lines.find(row => row.id === line.lineId)?.code }}</strong><label><WarehouseFieldLabel :required="line.selected">本次入库数量</WarehouseFieldLabel><input :aria-required="line.selected" :disabled="!line.selected" v-model.number="line.quantity" type="number" min="0.000001" step="any" aria-label="本次入库数量" /></label><input v-model="line.batch" aria-label="批次" placeholder="批次" /><label><WarehouseFieldLabel :required="line.selected">上架库位</WarehouseFieldLabel><WarehouseEntitySelect :required="line.selected" :disabled="!line.selected" v-model="line.location" label="上架库位" resource="master-data/locations" :filters="{warehouseId:draft.warehouse}" :unavailable="location=>!['在用','预警'].includes(location.status)" :display="location=>location.code" /></label></div></div>
      </section>
      </div>
    </template>

    <template v-else-if="sourceMode">
      <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>来源与办理信息</h3></header>
      <div class="wm-form-grid"><label><WarehouseFieldLabel required>{{ sourceLabel }}</WarehouseFieldLabel><WarehouseSearchSelect required :model-value="draft.sourceId" :options="sourceRows.map(source => ({ value: source.id, label: `${source.number || source.id} · ${sourceDisplayName(source)}${sourceStatusLabel(source)}` }))" placeholder="搜索来源单" :aria-label="sourceLabel" @change="requestSourceChange" /></label><label><WarehouseFieldLabel required>{{ movementKind === 'outbound' ? '出库仓库' : '入库仓库' }}</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.warehouse" required :label="movementKind === 'outbound' ? '出库仓库' : '入库仓库'" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse=>warehouse.status!=='在用'" /></label><label><span>业务日期</span><WarehouseDatePicker v-model="draft.date" aria-label="业务日期" /></label><label><span>经办人</span><input v-model="draft.owner" /></label></div>
      </section>
      <section class="wm-movement-form-card"><header><h3>来源物料明细</h3></header>
      <div class="wm-form-lines"><div v-for="line in draft.items" :key="line.code" class="wm-form-line wm-form-line-source"><strong>{{ line.code }} · {{ line.name }}</strong><span>计划 {{ formatNumber(line.quantity) }} {{ line.unit }}</span><template v-if="movementKind === 'outbound'"><label><WarehouseFieldLabel required>库存批次</WarehouseFieldLabel><WarehouseEntitySelect required v-model="line.stockId" resource="inventory/balances" :filters="{materialId:line.materialId,warehouseId:draft.warehouse,minAvailable:'0.000001'}" :label="`${line.code} 库存批次`" :unavailable="stock=>!stockCanShip(stock)" :display="stock=>`${stock.location} / ${stock.batch} / 可用 ${formatNumber(availableQuantity(stock))}`" @change="syncLineStock(line)" /></label></template><template v-else><label><WarehouseFieldLabel required>上架库位</WarehouseFieldLabel><WarehouseEntitySelect required v-model="line.location" label="上架库位" resource="master-data/locations" :filters="{warehouseId:draft.warehouse}" :unavailable="location=>!['在用','预警'].includes(location.status)" :display="location=>location.code" /></label></template><label><WarehouseFieldLabel required>本次数量</WarehouseFieldLabel><input aria-required="true" v-model.number="line.quantity" type="number" min="0.000001" step="any" aria-label="本次数量" /></label></div></div>
      </section>
      </div>
    </template>

    <template v-else-if="manualMode">
      <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>单据基本信息</h3></header>
      <div class="wm-form-grid"><label><span>业务类型</span><WarehouseSearchSelect v-model="draft.type" :options="[draft.kind==='inbound'?'其他入库':'其他出库'].map(type => ({value:type,label:type}))" aria-label="业务类型" /></label><label><span>业务日期</span><WarehouseDatePicker v-model="draft.date" aria-label="业务日期" /></label><label><WarehouseFieldLabel required>{{ draft.kind === 'outbound' ? '去向单位 / 车间' : '供应商 / 来源车间' }}</WarehouseFieldLabel><input v-model="draft.party" required /></label><label><WarehouseFieldLabel required>来源单据</WarehouseFieldLabel><input v-model="draft.source" required /></label><label><WarehouseFieldLabel required>仓库</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.warehouse" required label="仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse=>warehouse.status!=='在用'" /></label><label><span>负责人</span><input v-model="draft.owner" /></label></div>
      </section>
      <section class="wm-movement-form-card"><header><h3>物料明细</h3></header>
      <ManualMovementLines :state="state" :draft="draft" />
      </section>
      <section class="wm-movement-form-card"><header><h3>业务字段</h3></header>
      <FinanceDescriptionFields :draft="draft" :profile="`other-${draft.kind}`" />
      </section>
      </div>
    </template>

    <template v-else-if="action === 'transfer'">
      <div class="wm-movement-form-stack">
      <section class="wm-movement-form-card"><header><h3>调拨信息</h3></header>
      <div class="wm-form-grid">
        <label><span>调出公司</span><input :value="state.companies.find(row=>row.id===state.meta.companyId)?.name" readonly /></label>
        <TransferCompanyPicker :model-value="draft.toCompanyId" :companies="state.companies" :has-mappings="draft.items.some(row=>row.toMaterialId||row.toLocation)" :disabled="busy" @change="changeTransferCompany" @guard-change="destinationConfirm=$event" />
        <label><WarehouseFieldLabel required>调出仓库</WarehouseFieldLabel><WarehouseEntitySelect :model-value="draft.from" required label="调出仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse=>warehouse.status!=='在用'" @change="requestTransferFrom" /></label>
        <label><WarehouseFieldLabel required>调入仓库</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.to" :company-id="draft.toCompanyId" required label="调入仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse=>warehouse.status!=='在用'||warehouse.id===draft.from" :unavailable-reason="warehouse=>warehouse.id===draft.from?'调入仓库不能与调出仓库相同，请选择其他仓库':'该仓库未启用，不能用于调拨'" @selected="draft.toWarehouseRecord=$event" /></label>
        <label><span>计划日期</span><WarehouseDatePicker v-model="draft.date" aria-label="计划日期" /></label><label><span>负责人</span><input v-model="draft.owner" /></label>
      </div>
      </section>
      <section class="wm-movement-form-card"><header><h3>调拨物料</h3></header>
      <TransferStockPicker :state="state" :draft="draft" />
      </section>
      <section class="wm-movement-form-card"><header><h3>来源与业务字段</h3></header>
      <label class="wm-form-field"><span>来源单据</span><input v-model="draft.source" /></label>
      <FinanceDescriptionFields :draft="draft" profile="transfer" />
      </section>
      </div>
    </template>

    <section v-else-if="action === 'count'" class="wm-movement-form-card"><header><h3>盘点任务信息</h3></header><div class="wm-form-grid"><label><WarehouseFieldLabel required>盘点仓库</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.warehouse" required label="盘点仓库" resource="master-data/warehouses" :filters="{status:'在用'}" :unavailable="warehouse=>warehouse.status!=='在用'" /></label><label><span>盘点范围</span><input v-model="draft.scope" /></label><label><span>计划日期</span><WarehouseDatePicker v-model="draft.planDate" aria-label="计划日期" /></label><label><WarehouseFieldLabel required>负责人</WarehouseFieldLabel><input v-model="draft.owner" required /></label><label class="wm-form-full"><span>盘点说明</span><textarea v-model="draft.note" /></label></div></section>

    <section v-else-if="action === 'adjust'" class="wm-movement-form-card"><header><h3>库存调整信息</h3></header><div class="wm-form-grid"><label class="wm-form-full"><WarehouseFieldLabel required>库存位置 / 批次</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.stockId" label="库存位置 / 批次" resource="inventory/balances" :display="stock=>`${stock.code} · ${stock.warehouse} / ${stock.location} · ${stock.batch}`" required /></label><label><WarehouseFieldLabel required>调整数量</WarehouseFieldLabel><input aria-required="true" v-model.number="draft.quantity" type="number" step="any" /></label><WarehouseUnitCost v-if="Number(draft.quantity)>0 && state.stock.find(row=>row.id===draft.stockId)" :model-value="state.stock.find(row=>row.id===draft.stockId).unitCost" :line="{...state.stock.find(row=>row.id===draft.stockId),quantity:draft.quantity}" readonly source="沿用原批次成本，不重估" /><label class="wm-form-full"><WarehouseFieldLabel required>调整原因</WarehouseFieldLabel><textarea v-model="draft.reason" required /></label></div></section>

    <section v-else-if="action === 'scan'" class="wm-movement-form-card"><header><h3>扫码作业信息</h3></header><div class="wm-form-grid"><label><span>扫码环节</span><WarehouseSearchSelect v-model="draft.operation" :options="['入库收货','上架确认','出库拣货','出库复核','盘点扫描','库存查询'].map(value => ({value,label:value}))" aria-label="扫码环节" /></label><label><span>操作仓库</span><WarehouseEntitySelect v-model="draft.warehouse" label="操作仓库" resource="master-data/warehouses" :unavailable="warehouse=>warehouse.status!=='在用'" /></label><label class="wm-form-full"><WarehouseFieldLabel required>条码</WarehouseFieldLabel><input aria-required="true" v-model="draft.barcodeText" autofocus placeholder="物料码、批次码、库位码或单据码" /></label><label><span>库位（可选）</span><WarehouseEntitySelect v-model="draft.location" label="库位" resource="master-data/locations" :filters="{warehouseId:draft.warehouse}" :unavailable="location=>!['在用','预警'].includes(location.status)" :display="location=>location.code" /></label><label><span>数量（可选）</span><input v-model="draft.quantity" type="number" min="0" /></label></div></section>

    <div v-else-if="action === 'arrival'">
      <div class="wm-movement-form-stack"><section class="wm-movement-form-card"><header><h3>到货核验</h3></header>
      <p class="wm-detail-note">按本次实际收到的数量填写。保存核对只更新本单，确认入库或完成上架后才增加库存。</p>
      <label v-if="!arrivalRequiresPutaway" class="wm-form-field wm-form-full"><WarehouseFieldLabel required>实际库位</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.location" label="实际库位" resource="master-data/locations" :filters="{warehouseId:record?.warehouseId}" :unavailable="location=>!['在用','预警'].includes(location.status)" :display="location=>location.code" required /></label>
      <div class="wm-form-lines"><div v-for="line in record?.items" :key="line.id || line.code" class="wm-form-line wm-form-line-source"><strong>{{ line.code }} · {{ line.name }}</strong><span>登记 {{ formatNumber(line.quantity) }} {{ line.unit }}</span><label><WarehouseFieldLabel required>实到数量</WarehouseFieldLabel><input aria-required="true" v-model.number="draft.quantities[line.id || line.code]" type="number" min="0" step="any" aria-label="实到数量" placeholder="实到数量" /></label><label><WarehouseFieldLabel required>实际批次</WarehouseFieldLabel><input aria-required="true" v-model="draft.batches[line.id || line.code]" aria-label="实际批次" placeholder="实际批次" /></label></div></div>
      <label class="wm-form-field wm-form-full"><WarehouseFieldLabel required>到货说明</WarehouseFieldLabel><textarea v-model="draft.arrivalNote" required placeholder="填写到货差异或核验说明" /></label>
      </section></div>
    </div>

    <div v-else-if="action === 'putaway'">
      <div class="wm-movement-form-stack"><section class="wm-movement-form-card"><header><h3>上架分配</h3></header>
      <div class="wm-form-grid"><label><WarehouseFieldLabel required>负责人</WarehouseFieldLabel><input v-model="draft.owner" required /></label></div>
      <div class="wm-form-lines"><div v-for="line in record?.items" :key="line.id || line.code" class="wm-form-line wm-form-line-source"><strong>{{ line.code }} · {{ line.name }}</strong><span>{{ formatNumber(line.quantity) }} {{ line.unit }}</span><label><WarehouseFieldLabel required>上架库位</WarehouseFieldLabel><WarehouseEntitySelect v-model="draft.locations[line.id || line.code]" label="上架库位" resource="master-data/locations" :filters="{warehouseId:record?.warehouseId}" :display="location=>location.code" :unavailable="location=>!['在用','预警'].includes(location.status)" required /></label></div></div>
      </section></div>
    </div>

    <label v-if="['purchase', 'production-inbound', 'production-outbound', 'sales-outbound', 'outsourced-inbound', 'return-inbound', 'other-inbound', 'transfer-outbound', 'other-outbound', 'inbound', 'outbound', 'transfer'].includes(action)" class="wm-form-field wm-form-full"><span>备注</span><textarea v-model="draft.note" /></label>
    </fieldset></WarehouseDisabledHint>
  </WarehouseDialog>

  <UnsavedChangesDialog :open="confirmDiscard" fallback-focus-selector=".wm-dialog" @cancel="pendingSourceId = ''; pendingTransferFrom = ''; confirmDiscard = false" @confirm="confirmDiscardAction" />
</template>
