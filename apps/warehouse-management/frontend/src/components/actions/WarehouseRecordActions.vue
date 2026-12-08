<script setup>
import {zeroCostDescriptor,zeroCostLines,recordCostLines,confirmationSnapshot} from '@/data/inventoryCosts.js';
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, nextTick, ref, watch, useId } from "vue";
import { Box, FileText, X } from "@lucide/vue";
import WarehouseDetailDrawer from "@/components/common/WarehouseDetailDrawer.vue";
import { lazyView } from "@/components/common/lazyView.js";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import WarehouseOperationFeedback from "@/components/common/WarehouseOperationFeedback.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import { loadWarehouseWorkspace, useWarehouseStore } from "@/data/warehouseStore.js";
import { findRecord, materialBarcode } from "@/data/warehouseSelectors.js";
import { movementSources } from "@/data/movementSources.js";
import { useDetailNavigation } from "@/composables/useDetailNavigation.js";
import { useWarehouseToast } from "@/composables/useWarehouseToast.js";
import { useWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";
import { movementNextAction } from "@/data/movementSelectors.js";
import { printBarcodeLabel } from "@/utils/warehouseFiles.js";
import { previewWarehouseDocument } from "@/utils/warehouseDocuments.js";

const WarehouseActionDialog = lazyView(() => import("./WarehouseActionDialog.vue"));
const OtherMovementDialog = lazyView(() => import("@/components/movements/other/OtherMovementDialog.vue"));
const MovementDetailDrawer = lazyView(() => import("@/components/movements/MovementDetailDrawer.vue"));
const ReceiptQualityDialog = lazyView(() => import("@/components/movements/ReceiptQualityDialog.vue"));
const PurchaseReturnDialog = lazyView(() => import("@/components/movements/PurchaseReturnDialog.vue"));
const OutboundPreparationDialog = lazyView(() => import("@/components/movements/OutboundPreparationDialog.vue"));
const OutsourcedConsumptionDialog = lazyView(() => import("@/components/movements/OutsourcedConsumptionDialog.vue"));
const InventoryDetailDrawer = lazyView(() => import("@/components/inventory/InventoryDetailDrawer.vue"));
const CountDetailDrawer = lazyView(() => import("@/components/operations/CountDetailDrawer.vue"));
const WarehouseRecordDrawer = lazyView(() => import("@/components/common/WarehouseRecordDrawer.vue"));
const ReturnRecords = lazyView(() => import("@/components/movements/PurchaseReturnRecords.vue"));
const MovementSourceDrawer = lazyView(() => import("@/components/movements/MovementSourceDrawer.vue"));
const ProductionReturnDialog = lazyView(() => import("@/components/movements/ProductionReturnDialog.vue"));

const props = defineProps({ kind: { type: String, default: "" }, id: { type: String, default: "" }, source: { type: Object, default: null }, initialTab: { type: String, default: "detail" }, suspended: Boolean, embedded: Boolean, backLabel: { type: String, default: "" } });
const emit = defineEmits(["close", "dirty-change", "busy-change", "saved", "open-record", "scan-result"]);
const { state, actions, queries } = useWarehouseStore();
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const detailTitleId = `record-loading-title-${useId()}`;
const navigation = useDetailNavigation();
const { entries, current: currentEntry } = navigation;
const action = ref("");
const actionRecord = ref(null);
const actionDialog = ref(null);
const detailContents = new Map();
const actionDirty = ref(false);
const localBusy = ref(false);
let discarding = false;
const currentKind = computed(() => currentEntry.value?.kind || "");
const currentId = computed(() => currentEntry.value?.id || "");
const sources = computed(() => ({ inbound: movementSources(state, "inbound"), outbound: movementSources(state, "outbound") }));
function sourceFor(entry) {
  if (entry?.type !== "source") return null;
  return sources.value[entry.kind].find(row => row.sourceType === entry.source.sourceType && row.id === entry.id) || entry.source;
}
function recordFor(entry) {
  if (!entry || entry.type === "source") return null;
  if (entry.kind === "purchaseReturn") return state.purchaseReturns.find(row => String(row.id) === entry.id) || null;
  return findRecord(state, entry.kind, entry.id);
}
const currentSource = computed(() => sourceFor(currentEntry.value));
const record = computed(() => recordFor(currentEntry.value));
const detailLoading = computed(() => Boolean(currentEntry.value?.loading));
const detailError = computed(() => currentEntry.value?.error || "");
const detailComponents = { inbound: MovementDetailDrawer, outbound: MovementDetailDrawer, stock: InventoryDetailDrawer, count: CountDetailDrawer, transfer: WarehouseRecordDrawer, purchaseReturn: ReturnRecords };
function componentFor(entry) { return entry.type === "source" ? MovementSourceDrawer : detailComponents[entry.kind]; }
function contentProps(entry) {
  const active = entry.key === currentEntry.value?.key;
  // Source work stays inside this drawer; only a child confirmation or an
  // actual-record action opens another interaction layer.
  const common = { embedded: true, suspended: props.suspended || !active || Boolean(action.value) };
  if (entry.type === "source") return { ...common, active, source: sourceFor(entry), kind: entry.kind, initialTab: entry.initialTab, state, fields: state.settings.movementListFields.filter(field => field.enabled), readOnly: state.meta.companyId === "all" };
  if (entry.kind === "purchaseReturn") return { ...common, initialId: entry.id, detailOnly: true };
  if (entry.kind === "count") return { ...common, id: entry.id };
  if (entry.kind === "stock") return { ...common, titleId: detailTitleId, id: entry.id, busy: busy.value };
  return { ...common, titleId: detailTitleId, kind: entry.kind, id: entry.id, busy: busy.value };
}
const detailTitle = computed(() => currentSource.value ? `${currentSource.value.type || "来源单"} · 来源单详情` : ({ stock: "库存详情", inbound: "入库单详情", outbound: "出库单详情", purchaseReturn: "采购退货单", transfer: "调拨单详情", count: "盘点任务详情" }[currentKind.value] || "记录详情"));
const busy = computed(() => localBusy.value || currentEntry.value?.busy || state.workingCount > 0);
const drawerSuspended = computed(() => props.suspended || (busy.value && currentEntry.value?.type !== 'source') || Boolean(action.value) || currentEntry.value?.modal);
const canBack = computed(() => entries.value.length > 1);
const detailContainerProps = computed(() => props.embedded ? {} : { open: Boolean(currentId.value || currentSource.value), suspended: drawerSuspended.value, labelledBy: detailTitleId });

function resetNavigation() {
  navigation.reset(props.source?.id
    ? { type: "source", kind: props.kind, id: String(props.source.id), source: props.source, initialTab: props.initialTab }
    : props.kind && props.id
      ? { type: "record", kind: props.kind, id: String(props.id) }
      : null);
  detailContents.clear();
  action.value = "";
  actionRecord.value = null;
  actionDirty.value = false;
}

async function loadDetail(entry = currentEntry.value) {
  if (!entry || entry.type === "source") return;
  const ticket = entry.loadTicket = (entry.loadTicket || 0) + 1;
  const company = state.meta.companyId;
  const active = () => ticket === entry.loadTicket && company === state.meta.companyId;
  entry.loading = true;
  entry.error = "";
  try {
    await queries.ensureRecord(entry.kind, entry.id);
    if (active()) entry.loaded = true;
  } catch (error) {
    if (active()) entry.error = error.message || "详情加载失败";
  } finally {
    if (active()) entry.loading = false;
  }
}

watch([() => props.kind, () => props.id, () => props.source?.sourceKey, () => props.initialTab, () => state.meta.companyId], resetNavigation, { immediate: true });
watch(() => currentEntry.value?.key, async () => {
  const entry = currentEntry.value;
  if (entry && !entry.loaded) await loadDetail(entry);
}, { immediate: true });
watch(() => actionDirty.value || Boolean(currentEntry.value?.dirty), value => emit("dirty-change", value));
watch(busy, value => emit("busy-change", Boolean(value)), { flush: "sync" });

function registerContent(key, content) {
  if (content) {
    detailContents.set(key, content);
    // Lazy components can mount after their data arrives. Start the fade only
    // once real content exists, rather than consuming it on an empty wrapper.
    const entry = entries.value.find(value => value.key === key);
    if (entry) entry.viewReady = true;
  }
  else detailContents.delete(key);
}
function activeEvent(entry, callback) {
  if (!discarding && entry.key === currentEntry.value?.key) callback();
}
async function focusNavigation() {
  await nextTick();
  document.getElementById(detailTitleId)?.focus({ preventScroll: true });
}
function openLinkedRecord(value, returnFocusTarget = document.activeElement) {
  if (busy.value || action.value) {
    feedback.info("正在处理当前详情，请稍后再打开关联记录");
    return;
  }
  if (!currentEntry.value) {
    feedback.warning("当前详情已失效，请重新打开记录");
    return;
  }
  try {
    if (navigation.openRecord(value, returnFocusTarget)) void focusNavigation();
  } catch (error) {
    emit("saved", { ok: false, message: error.message });
  }
}
function openLinkedSource(value, returnFocusTarget = document.activeElement) {
  if (busy.value || action.value) {
    feedback.info("正在处理当前详情，请稍后再打开关联来源");
    return;
  }
  if (!currentEntry.value) {
    feedback.warning("当前详情已失效，请重新打开记录");
    return;
  }
  try {
    if (navigation.openSource(value, returnFocusTarget)) void focusNavigation();
  } catch (error) {
    emit("saved", { ok: false, message: error.message });
  }
}
async function closeCurrent() {
  if (discarding) return;
  if (busy.value || action.value) {
    feedback.info("正在处理当前详情，请完成当前操作后再关闭");
    return;
  }
  if (!await navigation.back()) emit("close");
}
function close() {
  if (busy.value || action.value || currentEntry.value?.modal) {
    feedback.info("当前详情正在处理，请完成操作后再关闭");
    return;
  }
  const content = detailContents.get(currentEntry.value?.key);
  if (content?.requestClose) content.requestClose();
  else void closeCurrent();
}

async function openAction(value, sourceRecord = null) {
  if (busy.value) {
    feedback.info("正在处理当前详情，请稍后再操作");
    return;
  }
  if (value !== "scan" && state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再办理");
    return;
  }
  if (!sourceRecord && !record.value && currentEntry.value?.type === "record") {
    localBusy.value = true;
    try { sourceRecord = await queries.ensureRecord(currentKind.value, currentId.value); }
    catch (error) { emit("saved", { ok: false, message: error.message }); return; }
    finally { localBusy.value = false; }
  }
  if (value === "consumption") {
    localBusy.value = true;
    try {
      await queries.prepareSource("outsourced", (sourceRecord || record.value).outsourcedOrderId, { outgoing: true });
    } catch (error) {
      emit("saved", { ok: false, message: error.message || "委外耗用库存加载失败" });
      return;
    } finally {
      localBusy.value = false;
    }
  }
  actionRecord.value = sourceRecord || record.value;
  action.value = value;
}

function closeAction() {
  action.value = "";
  actionRecord.value = null;
  actionDirty.value = false;
}

async function perform(command, descriptor = {}, costLines = [], currentCosts = null) {
  if (busy.value) {
    feedback.info("正在处理另一项操作，请稍后再试");
    return;
  }
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再办理");
    return;
  }
  const confirmedSnapshot=confirmationSnapshot(state.meta.companyId,costLines);
  if (!(await confirmation.request(zeroCostDescriptor({
    title: descriptor.title || "确认执行当前业务操作吗？",
    message: descriptor.message || "确认后将按当前单据状态调用服务端业务操作。",
    tone: descriptor.tone || "primary",
    confirmText: descriptor.confirmText || "确认执行",
    summary: descriptor.summary || [],
  },costLines)))) return;
  if(confirmedSnapshot!==confirmationSnapshot(state.meta.companyId,currentCosts&&costLines.length?currentCosts():costLines)){
    feedback.warning('公司、单据或成本明细已变化，请重新核对确认');
    confirmation.release();return;
  }
  localBusy.value = true;
  try {
    emit("saved", await command({zeroCostConfirmed:zeroCostLines(costLines).length>0}));
  } catch (error) {
    emit("saved", { ok: false, message: error.message || "操作失败" });
  } finally {
    localBusy.value = false;
    confirmation.release();
  }
}

async function advance(value) {
  if (busy.value) {
    feedback.info("正在处理另一项操作，请稍后再试");
    return;
  }
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再推进状态");
    return;
  }
  const kind = value?.kind || currentKind.value;
  let target = record.value;
  if (value?.id && (currentSource.value || String(target?.id) !== String(value.id))) {
    localBusy.value = true;
    try { target = await queries.ensureRecord(kind, value.id); }
    catch (error) { emit("saved", { ok: false, message: error.message }); return; }
    finally { localBusy.value = false; }
  }
  if (!target) {
    feedback.warning("记录已不存在或已刷新，请重新打开后再操作");
    return;
  }
  if (kind === "transfer") return perform(ack => actions.advanceTransfer(target.id,ack), { title: "确认推进调拨状态吗？", message: "确认后将推进当前调拨单的下一阶段；发出和接收阶段会分别影响库存。", tone: "danger", confirmText: "确认推进", summary: [{ label: "单据", value: target.number || target.id }, { label: "当前状态", value: target.status || "未提供" }] }, target.status==="待接收确认" || (target.workflowVersion<2 && target.status==="运输中") ? recordCostLines(target,"transfer"):[],()=>recordCostLines(findRecord(state,"transfer",target.id),"transfer"));
  const next = movementNextAction(kind, target)?.action;
  if (["quality", "putaway", "prepare"].includes(next)) return openAction(next, target);
  return perform(ack => actions.advanceMovement(kind, target.id,ack), { title: "确认推进单据状态吗？", message: "确认后将推进当前业务单据的下一阶段。", confirmText: "确认推进", summary: [{ label: "单据", value: target.number || target.id }, { label: "当前状态", value: target.status || "未提供" }] },kind==="inbound" && next==="advance" && target.status!=="草稿"?recordCostLines(target):[],()=>recordCostLines(findRecord(state,kind,target.id),kind));
}

async function printStock(row) {
  if (busy.value) {
    feedback.info("正在处理当前详情，请稍后再打印");
    return;
  }
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再打印条码");
    return;
  }
  localBusy.value = true;
  try {
    await loadWarehouseWorkspace(state.meta.companyId, "barcode");
  } catch (error) {
    emit("saved", { ok: false, message: error.message || "条码规则加载失败" });
    localBusy.value = false;
    return;
  }
  const label = { companyId: row.companyId, companyName: row.companyName, code: materialBarcode(row), type: "物料条码", target: `${row.code} · ${row.name}`, scene: "库存台账" };
  const opened = printBarcodeLabel(label, { rules: state.barcodeRules, register: () => actions.recordBarcodePrint(label), beforeRegister: () => confirmation.request({ title: "确认发起条码打印吗？", message: "确认后将登记一次条码打印发起，并打开系统打印。", confirmText: "确认打印", summary: [{ label: "内容", value: label.target }] }), onConfirmationDone: () => confirmation.release(), onBusy: value => localBusy.value = value, onResult: result => emit("saved", result) });
  localBusy.value = false;
  if (!opened) emit("saved", { ok: false, message: "浏览器阻止了打印窗口，请允许弹出窗口后重试。" });
}

function scanResult(result) {
  emit("scan-result", result);
}

function toggleStockLock(row) {
  const unlocking = row?.status === "已锁定";
  return perform(() => actions.lockStock(row.id), {
    title: unlocking ? "确认解除库存锁定吗？" : "确认锁定库存吗？",
    message: unlocking ? "确认后将解除当前库存锁定，恢复可用库存。" : "确认后将锁定当前库存余额，影响后续可用库存。",
    tone: "danger",
    confirmText: unlocking ? "确认解锁" : "确认锁定",
    summary: [{ label: "库存", value: row?.code || row?.id }],
  });
}

function printDocument() {
  if (busy.value) {
    feedback.info("正在处理当前详情，请稍后再打印");
    return;
  }
  if (state.meta.companyId === "all" && currentKind.value !== 'transfer') {
    feedback.warning("全部公司仅供查看，请先选择具体公司再打印单据");
    return;
  }
  const row = record.value;
  if (!previewWarehouseDocument(row, currentKind.value, key => actions.recordDocumentPrint(currentKind.value, row.id, key, row.version), { readOnlyReason: state.meta.companyId==='all'?'全部公司仅供预览，请选择具体公司后登记打印':'', beforeRegister: () => confirmation.request({ title: "确认发起单据打印吗？", message: "确认后将登记一次单据打印发起，并打开系统打印。", confirmText: "确认打印", summary: [{ label: "单据", value: row.number || row.id }, { label: "类型", value: row.type || currentKind.value }] }), onConfirmationDone: () => confirmation.release(), onBusy: value => localBusy.value = value, onResult: result => emit("saved", result) })) {
    emit("saved", { ok: false, message: "浏览器阻止了打印窗口" });
  }
}

function discardPendingChanges() {
  discarding = true;
  try {
    actionDialog.value?.discardPendingChanges?.();
    for (const content of detailContents.values()) content?.discardPendingChanges?.();
    closeAction();
    for (const entry of entries.value) { entry.dirty = false; entry.modal = false; }
  } finally { discarding = false; }
}

defineExpose({ discardPendingChanges, openAction });
</script>

<template>
  <component v-if="currentId || currentSource" :is="props.embedded ? 'div' : WarehouseDetailDrawer" :class="{ 'wm-embedded-detail-shell': props.embedded }" v-bind="detailContainerProps" @close="close">
    <header class="wm-drawer-header">
      <span class="wm-drawer-icon" aria-hidden="true"><component :is="currentKind === 'stock' ? Box : FileText" class="h-5 w-5" /></span>
      <div>
        <h2 :id="detailTitleId" tabindex="-1">{{ detailTitle }}</h2>
        <p>{{ currentSource ? `${currentSource.number || currentSource.id} · ${currentSource.companyName || ''}` : (record?.number || record?.code || currentId) }}<template v-if="record?.type"> · {{ record.type }}</template><template v-else-if="record?.name"> · {{ record.name }}</template></p>
      </div>
      <WarehouseStatusBadge v-if="record?.status" :status="record.status" />
      <WarehouseDisabledHint v-if="canBack" :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button  type="button" class="wm-secondary-button wm-detail-back-button" :disabled="busy" @click="close">返回上一条</button></WarehouseDisabledHint>
      <WarehouseDisabledHint v-else-if="backLabel" :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button  type="button" class="wm-secondary-button wm-detail-back-button" :disabled="busy" @click="emit('close')">{{ backLabel }}</button></WarehouseDisabledHint>
      <WarehouseDisabledHint  :disabled="busy || Boolean(action) || currentEntry?.modal" :reason="(busy || Boolean(action) ? ((busy ? ('正在处理当前操作，请稍候') : ('请先完成或关闭当前业务表单'))) : ('请先完成或关闭当前办理窗口'))" label="关闭详情"><button type="button" class="wm-icon-button" :disabled="busy || Boolean(action) || currentEntry?.modal" aria-label="关闭详情" @click="close"><X class="h-4 w-4" /></button></WarehouseDisabledHint>
    </header>

    <WarehouseLoadingState :active="detailLoading" :variant="currentEntry?.loaded ? 'inline' : 'panel'" :label="`正在读取${detailTitle}…`" :request-key="`${currentEntry?.key}:${currentEntry?.loadTicket}`" />
    <WarehouseOperationFeedback v-if="!action && !currentEntry?.modal" :busy="state.workingCount > 0" />
    <div v-if="detailError" class="wm-drawer-body wm-record-detail-state" role="alert"><strong>详情加载失败</strong><span>{{ detailError }}</span><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-link-button" :disabled="busy" @click="loadDetail()">重试</button></WarehouseDisabledHint></div>
    <div v-for="entry in entries" :key="entry.key" v-show="entry.key === currentEntry?.key && (entry.loaded || entry.type === 'source')" :ref="element => navigation.registerView(entry.key, element)" class="wm-embedded-detail-shell" :class="{ 'wm-drawer-view-active': entry.viewReady && entry.key === currentEntry?.key && (entry.loaded || entry.type === 'source') }" :data-detail-entry="`${entry.type}:${entry.kind}:${entry.id}`">
      <component v-if="entry.type === 'source' || (entry.loaded && recordFor(entry))" :is="componentFor(entry)" v-bind="contentProps(entry)" :ref="content => registerContent(entry.key, content)"
        @close="activeEvent(entry, closeCurrent)" @open-record="(value, focus) => activeEvent(entry, () => openLinkedRecord(value, focus))" @open-source="(value, focus) => activeEvent(entry, () => openLinkedSource(value, focus))" @modal-change="entry.modal = $event"
        @advance="advance" @return="openAction('return-inbound', $event)" @print="currentKind === 'stock' ? printStock($event) : printDocument()" @quality="openAction('quality')" @consumption="openAction('consumption')" @purchase-return="openAction('purchase-return')" @verify-arrival="openAction('arrival')" @putaway="openAction('putaway')" @scan="openAction('scan')" @adjust="openAction('adjust')" @lock="toggleStockLock"
        @dirty-change="entry.dirty = $event" @busy-change="entry.busy = $event" @saved="emit('saved', $event)" />
    </div>
    <div v-if="!record && !currentSource && !detailLoading && !detailError" class="wm-drawer-body wm-record-detail-state" role="status"><strong>暂无详情</strong><span>记录 {{ currentId }} 当前没有可展示的详情。</span></div>
    <footer v-if="!currentEntry?.loaded && (detailLoading || detailError || (!record && !currentSource))" class="wm-drawer-footer"><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="busy" @click="close">关闭</button></WarehouseDisabledHint></footer>
  </component>

  <ReceiptQualityDialog v-if="action === 'quality'" ref="actionDialog" :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" />
  <PurchaseReturnDialog v-else-if="action === 'purchase-return'" ref="actionDialog" :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" />
  <OutboundPreparationDialog v-else-if="action === 'prepare'" ref="actionDialog" :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" />
  <OutsourcedConsumptionDialog v-else-if="action === 'consumption'" ref="actionDialog" :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" />
  <ProductionReturnDialog v-else-if="action === 'return-inbound'" ref="actionDialog" open :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" />
  <OtherMovementDialog v-else-if="['other-inbound', 'other-outbound'].includes(action)" :key="action" ref="actionDialog" :open="true" :action="action" :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" @scan-result="scanResult" />
  <WarehouseActionDialog v-else-if="action" :key="action" ref="actionDialog" :open="true" :action="action" :record="actionRecord" :suspended="props.suspended" @close="closeAction" @dirty-change="actionDirty = $event" @busy-change="localBusy = $event" @saved="emit('saved', $event)" @scan-result="scanResult" />
</template>
