<script setup>
import { formatMoney, moneyInputText } from '../../domain/money.js';
import { formatDecimal } from '../../domain/stock-quantity.js';
import ModuleTextPrompt from '../procurement/ModuleTextPrompt.vue';
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { businessSettings } from '../../domain/business-settings.js';
import { useTableFilterDefinitions, useTableFilters } from "../../composables/useTableFilterDefinitions.js";
import SupplierDetailEditorForms from './SupplierDetailEditorForms.vue';
import SupplierRelationsOverview from '../suppliers/SupplierRelationsOverview.vue';
import SupplierAgreementDetail from '../suppliers/SupplierAgreementDetail.vue';
import {datePreset, downloadBlob, agreementStatus, agreementType} from '../../domain/supplier-relations.js';
import {useProcurementToast} from '../../composables/useProcurementToast.js';
import SupplierSupplyPanel from '../suppliers/SupplierSupplyPanel.vue';
import SupplierRelationsExportButton from './SupplierRelationsExportButton.vue';
import {csvContent} from "../../domain/progress-table.js";
import { rangeDefinitions } from "../../domain/table-filter-definitions.js";
import { computed, reactive, ref, watch } from "vue";
import { FileText, X } from "@lucide/vue";
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { useSupplierRelationsWorkspace } from "../../composables/useSupplierRelationsWorkspace.js";
import DataTable from "../procurement/DataTable.vue";
import ProcurementFilterControl from "../procurement/ProcurementFilterControl.vue";
import ProcurementLoadingState from "../common/ProcurementLoadingState.vue";
import { filterRows, uniqueFilterOptions } from "../../domain/table-filters.js";


const settingsBusiness=useProcurementBusiness();
const configuredSettings=computed(()=>businessSettings(settingsBusiness.state.value));
const closeAgreementValidation=createValidationGate(), closeAgreementTarget=ref(null), closeAgreementDirty=ref(false), closeAgreementErrors=ref({});
const settlementValidation = createValidationGate(), agreementValidation = createValidationGate();
const settlementErrors = ref({}), agreementErrors = ref({}), editorError = ref('');
const props = defineProps({ page: String, search: String, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(["navigate", "dirty-change", "busy-change", "overlay-change", "saved", "supplier-change", "return-control"]);
const supplyMode = computed(() => new URLSearchParams(props.search || '').get('tab') === 'supplies');
const supplyOverlay = ref(false);
const supplyPanel = ref(null), supplyDirty = ref(false), supplyBusy = ref(false);
const ws = useSupplierRelationsWorkspace(() => {
  const query = new URLSearchParams(props.search || '');
  return { supplier: query.get('supplier') || '', startDate: query.get('startDate') || '', endDate: query.get('endDate') || '' };
}, { saved: () => emit('saved') });
const wsView = reactive(ws);
const feedback = useProcurementToast();
const viewedAgreement = ref(null);
const canManage = computed(() => settingsBusiness.state.value?.context?.roles?.some(role => ['admin','supervisor','purchaser'].includes(role)));
const settingsReady = computed(() => settingsBusiness.state.value.server?.businessSettings?.loadedForLedgerId === settingsBusiness.state.value.context.account && !settingsBusiness.settingsLoading?.value && !settingsBusiness.settingsError?.value);
const hasCooperationProfile = computed(() => ws.overview.value?.capabilities?.canMaintainDefaultsAndAgreements !== false);
const settingsHint = computed(() => settingsBusiness.settingsError?.value ? '采购设置加载失败，请重试采购设置后维护。' : !settingsReady.value ? '正在读取采购设置，请稍候再维护。' : !hasCooperationProfile.value ? '该供应商尚无合作档案，暂不能维护结算规则或合作约定；供货关系仍可维护。' : '请以应用管理员、采购主管或采购人员维护共享供应商约定。');
const canWrite = computed(() => settingsReady.value && hasCooperationProfile.value && !ws.detailsLoading.value && !ws.detailsError.value && canManage.value && ws.shared.value && !ws.selectedSupplier.value?.importedOnly);
const exportBusy = ref(false);
const recordScope = ref('');
const tabCounts = computed(() => ws.overview.value ? {orders:ws.orders.value.length, records:recordRows.value.length, agreements:ws.agreements.value.length} : {});
const tabs = computed(() => [["overview", "往来概览"], ["orders", "采购订单"], ["supplies", "供货关系"], ["records", "往来流水"], ["agreements", ("商务约定")]]);
const tab = ref("overview");
const startDate = ref("");
const endDate = ref("");
const dateRange = computed({
  get: () => [startDate.value, endDate.value],
  set: (value) => {
    startDate.value = Array.isArray(value) ? value[0] || "" : "";
    endDate.value = Array.isArray(value) ? value[1] || "" : "";
  },
});
const datePresets = [['all','全部时间'],['month','本月'],['quarter','近90天']];
const appliedDateRange = computed(() => { const route = routeState(); return [route.startDate, route.endDate]; });
const activeDatePreset = computed(() => datePresets.find(([value]) => datePreset(value).every((date,index) => date === appliedDateRange.value[index]))?.[0] || '');
const rangeText = computed(() => { const [from,to] = appliedDateRange.value; return from || to ? `${from || '不限开始日期'} 至 ${to || '不限结束日期'}` : '全部时间'; });
const selectedOrder = ref(null);
const orderFilters = useTableFilters({ number: "", orderDate: "", status: "" });
const recordFilters = useTableFilters({ factType: "", factDate: "", label: "", status: "" });
const agreementFilters = useTableFilters({ agreementType: "", metric: "", displayStatus: "" });
const settlementOpen = ref(false);
const agreementOpen = ref(false);
const agreementEditing = ref(null);
const settlementForm = reactive({ settlementMethod: "", settlementTerms: "", paymentMethod: "", note: "", expectedVersion: 1 });
const settlementSnapshot = ref("");
const agreementForm = reactive({ agreementType: "rebate", metric: "amount", thresholdAmount: "", thresholdQuantity: "", itemName: "", itemCode: "", model: "", unit: "", returnAmount: "", fulfillmentMethod: "", effectiveFrom: "", effectiveTo: "", ownerUserId: "", basis: "", expectedVersion: 1 });
const agreementSnapshot = ref("");
const localBusy = computed(() => ws.saving.value || supplyBusy.value);
const settlementDirty = computed(() => Boolean(settlementOpen.value && settlementSnapshot.value && JSON.stringify({ settlementMethod: settlementForm.settlementMethod, settlementTerms: settlementForm.settlementTerms, paymentMethod: settlementForm.paymentMethod, note: settlementForm.note }) !== settlementSnapshot.value));
const agreementDirty = computed(() => Boolean(agreementOpen.value && agreementSnapshot.value && JSON.stringify({ ...agreementForm, expectedVersion: undefined }) !== agreementSnapshot.value));
const dirty = computed(() => settlementDirty.value || agreementDirty.value || supplyDirty.value || closeAgreementDirty.value);
const workspaceError = ws.error;
const selectedSupplierId = ws.selectedSupplierId;
const activeSupplier = ws.selectedSupplier;
watch(activeSupplier, value => emit("supplier-change", value), {immediate:true});
const settlementSources = computed(() => ws.overview.value?.settlementDefault?.sources || []);
const recordRows = computed(() => {
  const all = [
    ...(ws.records.value.imported || []).map(row => ({...row,status:row.displayStatus || row.status})), ...(ws.records.value.inbound || []), ...(ws.records.value.followups || []),
    ...(ws.records.value.orders || []).map((row) => ({ ...row, factType: "采购订单", factDate: row.orderDate, label: row.number, amount: row.totalAmount })),
    ...(ws.records.value.paymentRequests || []).map((row) => ({ ...row, factType: "付款申请", factDate: row.requestedDate, label: row.number, amount: row.amount })),
    ...(ws.records.value.payments || []).map((row) => ({ ...row, factType: "付款", factDate: row.paymentDate, label: row.number, amount: row.amount })),
    ...(ws.records.value.invoices || []).map((row) => ({ ...row, factType: "进项发票", factDate: row.invoiceDate, label: row.invoiceNumber, amount: row.totalAmount })),
    ...(ws.records.value.expenses || []).map((row) => ({ ...row, factType: "辅助费用", factDate: row.registeredDate, label: row.number, amount: row.amount })),
  ];
  return all.map((row) => ({ ...row, ledgerName: sourceLabel(row), id: `${row.factType}-${row.id || row.number || row.invoiceNumber || `${row.factDate || "unknown"}-${row.label || "record"}`}` }));
});
const sourceLabel = row => row.ledgerName || settingsBusiness.state.value.server?.ledgers?.find(item => item.id === row.ledgerId)?.name || "未记录来源";
const orderRows = computed(() => ws.orders.value.map((row) => ({ ...row, ledgerName: sourceLabel(row), id: row.id || row.purchaseOrderId })));
const agreementRows = computed(() => ws.agreements.value.map((row) => ({ ...row, id: row.id || `${row.agreementType}-${row.effectiveFrom}-${row.effectiveTo}`, thresholdDisplay: row.returnCategory ? (row.quantityLimit || row.conditionText) : row.metric === "amount" ? row.thresholdAmount : `${row.thresholdQuantity} ${row.unit}`, progressDisplay: row.returnCategory ? (row.currentQuantity==null ? (row.calculationStatus==='unlinked'?'待关联':'待核对') : `${row.currentQuantity} ${row.unit}`) : row.metric === "amount" ? row.progressAmount : `${row.progressQuantity} ${row.unit}`, effectivePeriod: `${row.effectiveFrom || "—"} 至 ${row.effectiveTo || "—"}` })));
const filteredOrders = computed(() => filterRows(orderRows.value, orderFilters.value, orderFilterDefinitions.value));
const filteredRecords = computed(() => filterRows(recordRows.value.filter(row => !recordScope.value || row.imported), recordFilters.value, recordFilterDefinitions.value));
const filteredAgreements = computed(() => filterRows(agreementRows.value, agreementFilters.value, agreementFilterDefinitions.value));
function ledgerDefinition(rows){
 const options=[...new Map(rows.filter(row=>row.ledgerId).map(row=>[row.ledgerId,{value:row.ledgerId,label:sourceLabel(row),description:row.ledgerCode||settingsBusiness.state.value.server?.ledgers?.find(item=>item.id===row.ledgerId)?.code||''}])).values()];
 return {type:'select',searchable:true,getValue:row=>row.ledgerId,options};
}
const orderFilterDefinitions = useTableFilterDefinitions(() => ({ ledgerName:ledgerDefinition(orderRows.value), number: { type: "text", placeholder: "采购单号" }, orderDate: { type: "date", placeholder: "订单日期" }, status: { type: "select", options: uniqueFilterOptions(orderRows.value, "status"), placeholder: "状态" } }), () => rangeDefinitions({dates:["orderDate"],numbers:["totalAmount","paidAmount","unbilledAmount"]}));
const recordFilterDefinitions = useTableFilterDefinitions(() => ({ ledgerName:ledgerDefinition(recordRows.value), factType: { type: "select", options: uniqueFilterOptions(recordRows.value, "factType"), placeholder: "事实类型" }, factDate: { type: "date", placeholder: "日期" }, label: { type: "text", placeholder: "单据号" }, status: { type: "select", options: uniqueFilterOptions(recordRows.value, "status"), placeholder: "状态" } }), () => rangeDefinitions({dates:["factDate"],numbers:["amount"]}));
const agreementFilterDefinitions = useTableFilterDefinitions(() => ({ agreementType: { type: "select", options: uniqueFilterOptions(agreementRows.value, "agreementType"), placeholder: "约定类型" }, metric: { type: "select", options: [{ value: "amount", label: "金额" }, { value: "quantity", label: "数量" }], placeholder: "指标" }, displayStatus: { type: "select", options: uniqueFilterOptions(agreementRows.value, "displayStatus"), placeholder: "状态" } }), () => rangeDefinitions({ dates: ["effectivePeriod"], numbers: ["thresholdDisplay", "progressDisplay"] }, {
  effectivePeriod: { overlap: true, getValue: row => ({ from: row.effectiveFrom, to: row.effectiveTo }) },
  thresholdDisplay: { getValue: row => row.metric === "amount" ? row.thresholdAmount : row.thresholdQuantity },
  progressDisplay: { getValue: row => row.metric === "amount" ? row.progressAmount : row.progressQuantity },
}));

const orderDesktopColumns = [{key:'number',label:'采购单号',width:170},{key:'ledgerName',label:'来源账套',width:160},{key:'orderDate',label:'订单日期',width:120},{key:'status',label:'状态',width:100},{key:'totalAmount',label:'采购金额',width:140},{key:'paidAmount',label:'已付',width:120},{key:'unbilledAmount',label:'未开票',width:120}];
const recordDesktopColumns = [{key:'factDate',label:'日期',width:120},{key:'label',label:'单据号',width:190},{key:'factType',label:'事实类型',width:110},{key:'amount',label:'金额',width:140},{key:'status',label:'状态',width:110},{key:'ledgerName',label:'来源账套',width:180}];
const agreementDesktopColumns = [{key:'agreementType',label:'类型',width:100},{key:'thresholdDisplay',label:'指标及门槛',width:170},{key:'progressDisplay',label:'累计进度',width:150},{key:'effectivePeriod',label:'有效期',width:200},{key:'displayStatus',label:'状态',width:110},{key:'metric',label:'指标',width:90}];

function setTableFilter(target, event) { target[event.key] = event.value; }
function agreementMetric(row, type) {
  if (row.returnCategory) {
    if (type==='threshold') return formatDecimal(row.quantityLimit, row.conditionText || '—');
    return row.currentQuantity == null ? row.progressDisplay : formatDecimal(row.currentQuantity) + ' ' + row.unit;
  }
  return row.metric === 'amount' ? formatMoney(row[type+'Amount'])
    : formatDecimal(row[type+'Quantity']) + (row.unit ? ' ' + row.unit : '');
}
function isMoneyColumn(key) { return ["totalAmount", "paidAmount", "unbilledAmount", "amount"].includes(key); }

function routeState(search = props.search) { const params = new URLSearchParams(search || ""); return { supplier: params.get("supplier") || "", tab: tabs.value.some(([id]) => id === params.get("tab")) ? params.get("tab") : "overview", startDate: params.get("startDate") || "", endDate: params.get("endDate") || "", recordScope: params.get("recordScope") === "imported" ? "imported" : "" }; }
function withRoute(next = {}) { const current = routeState(); const params = new URLSearchParams(props.search || ""); for (const key of ["supplier", "tab", "startDate", "endDate", "recordScope"]) params.delete(key); const supplier = next.supplier ?? (current.supplier || selectedSupplierId.value); const nextTab = next.tab ?? current.tab ?? tab.value; const nextStart = next.startDate ?? current.startDate ?? startDate.value; const nextEnd = next.endDate ?? current.endDate ?? endDate.value; if (supplier) params.set("supplier", supplier); if (nextTab && nextTab !== "overview") params.set("tab", nextTab); if (nextStart) params.set("startDate", nextStart); if (nextEnd) params.set("endDate", nextEnd); const nextScope = next.recordScope ?? current.recordScope; if (nextScope) params.set("recordScope", nextScope); const query = params.toString(); return `/procurement-management/supplier-relations/${query ? `?${query}` : ""}`; }
function leave(action) { if (typeof props.requestLeave === "function") props.requestLeave(action); else action(); }
function selectTab(id) { leave(() => emit("navigate", withRoute({ tab: id }))); }
function syncRoute() {
  const next = routeState();
  tab.value = next.tab; startDate.value = next.startDate; endDate.value = next.endDate; recordScope.value = next.recordScope;
}
function applyDateRange() {
  if (startDate.value && endDate.value && startDate.value > endDate.value) [startDate.value,endDate.value] = [endDate.value,startDate.value];
  leave(() => emit("navigate", withRoute({ startDate: startDate.value, endDate: endDate.value })));
}
function applyPreset(value) { dateRange.value = datePreset(value); applyDateRange(); }
function showHistory() { leave(() => emit('navigate', withRoute({tab:'records',recordScope:'imported'}))); }
async function exportSupplier() { if (!activeSupplier.value || exportBusy.value) return; const [from,to] = appliedDateRange.value; exportBusy.value=true; try { const local=tab.value==='orders'?{columns:orderDesktopColumns,rows:filteredOrders.value}:tab.value==='records'?{columns:recordDesktopColumns,rows:filteredRecords.value}:null;
 if(local)downloadBlob(new Blob([csvContent(local.columns,local.rows)],{type:'text/csv;charset=utf-8'}),`供应商往来-${activeSupplier.value.name}-${tab.value==='orders'?'采购单':'流水'}.csv`);
 else downloadBlob(await ws.gateway.exportSupplier(activeSupplier.value.supplierId, {startDate:from, endDate:to}), `迈杰供应商往来-${activeSupplier.value.name}.csv`); } catch(reason) { feedback.error(reason.message); } finally { exportBusy.value=false; } }
async function requestFromOverview(row) { if(row.returnCategory){emit('return-control',row);return;} try { await requestAgreement(row); viewedAgreement.value = ws.overview.value?.agreements?.find(item=>item.id===row.id) || null; } catch { /* Shared command feedback keeps the detail open. */ } }
function openSettlement() { if (!canWrite.value || localBusy.value) return; editorError.value=''; settlementErrors.value={};settlementValidation.reset(); const custom = settlementSources.value.find((row) => row.source === "custom"); Object.assign(settlementForm, { settlementMethod: custom?.settlementMethod || "", settlementTerms: custom?.settlementTerms || "", paymentMethod: custom?.paymentMethod || "", note: custom?.note || "", expectedVersion: Number(custom?.version || 1) }); settlementSnapshot.value = JSON.stringify({ settlementMethod: settlementForm.settlementMethod, settlementTerms: settlementForm.settlementTerms, paymentMethod: settlementForm.paymentMethod, note: settlementForm.note }); settlementOpen.value = true; }
function closeSettlement() { if (localBusy.value) return; if (settlementDirty.value) { leave(() => { settlementOpen.value = false; }); return; } settlementOpen.value = false; }
async function saveSettlement() { if (!settlementValidation.validate()) return; settlementErrors.value = {}; if (!canWrite.value || !activeSupplier.value || localBusy.value) return; emit("busy-change", true); try { await ws.run(() => ws.gateway.saveSettlementDefault(activeSupplier.value.supplierId, { expectedVersion: settlementForm.expectedVersion, settlementMethod: settlementForm.settlementMethod, settlementTerms: settlementForm.settlementTerms, paymentMethod: settlementForm.paymentMethod, note: settlementForm.note })); settlementOpen.value = false; } catch (cause) { editorError.value=cause.message || '保存失败，已保留修改。'; settlementErrors.value = serverFieldErrors(cause); } finally { emit("busy-change", false); } }
function newAgreement() { if (!canWrite.value || localBusy.value) return; editorError.value=''; agreementErrors.value={};agreementValidation.reset(); Object.assign(agreementForm, { agreementType: "rebate", metric: "amount", thresholdAmount: "", thresholdQuantity: "", itemName: "", itemCode: "", model: "", unit: "", returnAmount: "", fulfillmentMethod: "", effectiveFrom: new Date().toISOString().slice(0, 10), effectiveTo: "", ownerUserId: "", basis: "", expectedVersion: 1 }); agreementEditing.value = null; agreementSnapshot.value = JSON.stringify({ ...agreementForm, expectedVersion: undefined }); agreementOpen.value = true; }
function editAgreement(row) { if(row.returnCategory){emit('return-control',row);return;} if (!canWrite.value || localBusy.value) return; editorError.value=''; agreementErrors.value={};agreementValidation.reset(); Object.assign(agreementForm, { agreementType: row.agreementType, metric: row.metric, thresholdAmount: moneyInputText(row.thresholdAmount), thresholdQuantity: formatDecimal(row.thresholdQuantity, ''), itemName: row.itemName || "", itemCode: row.itemCode || "", model: row.model || "", unit: row.unit || "", returnAmount: moneyInputText(row.returnAmount), fulfillmentMethod: row.fulfillmentMethod || "", effectiveFrom: row.effectiveFrom || "", effectiveTo: row.effectiveTo || "", ownerUserId: row.ownerUserId || "", basis: row.basis || "", expectedVersion: Number(row.version || 1) }); agreementEditing.value = row; agreementSnapshot.value = JSON.stringify({ ...agreementForm, expectedVersion: undefined }); agreementOpen.value = true; }
function closeAgreement() { if (localBusy.value) return; if (agreementDirty.value) { leave(() => { agreementOpen.value = false; }); return; } agreementOpen.value = false; }
async function saveAgreement() { if (!agreementValidation.validate()) return; agreementErrors.value = {}; if (!canWrite.value || !activeSupplier.value || localBusy.value) return; emit("busy-change", true); try { const body = { ...agreementForm, thresholdAmount: agreementForm.metric === "amount" ? agreementForm.thresholdAmount || null : null, thresholdQuantity: agreementForm.metric === "quantity" ? agreementForm.thresholdQuantity || null : null, returnAmount: agreementForm.returnAmount || null }; if (agreementEditing.value) await ws.run(() => ws.gateway.patchAgreement(agreementEditing.value.id, body)); else await ws.run(() => ws.gateway.createAgreement({ supplierId: activeSupplier.value.supplierId, ...body })); agreementOpen.value = false; } catch (cause) { editorError.value=cause.message || '保存失败，已保留修改。'; agreementErrors.value = serverFieldErrors(cause); } finally { emit("busy-change", false); } }
async function requestAgreement(row) { if (!canWrite.value || localBusy.value) return; try { await ws.run(() => ws.gateway.requestAgreement(row.id, { expectedVersion: Number(row.version || 1) })); } catch { /* Shared command feedback. */ } }
function closeAgreementRow(row) { if (!canWrite.value || localBusy.value) return; closeAgreementErrors.value={};closeAgreementDirty.value=false;closeAgreementTarget.value=row; }
function cancelCloseAgreement() { if(!localBusy.value)leave(()=>{closeAgreementTarget.value=null;closeAgreementDirty.value=false;}); }
async function confirmCloseAgreement(reason) {
 if(!canWrite.value||localBusy.value||!closeAgreementTarget.value||!closeAgreementValidation.validate())return;
 closeAgreementErrors.value={};
 const row=closeAgreementTarget.value;
 try { await ws.run(()=>ws.gateway.closeAgreement(row.id,{expectedVersion:Number(row.version||1),reason:reason.trim()}));closeAgreementTarget.value=null;closeAgreementDirty.value=false; }
 catch(cause){closeAgreementErrors.value=serverFieldErrors(cause);}
}

const childOverlay = computed(() => Boolean(selectedOrder.value || settlementOpen.value || agreementOpen.value || viewedAgreement.value || closeAgreementTarget.value || supplyOverlay.value));
watch(childOverlay, value => emit("overlay-change", value));
function discard() { closeAgreementTarget.value=null;closeAgreementDirty.value=false; viewedAgreement.value=null; supplyPanel.value?.discard(); supplyDirty.value = false; settlementOpen.value = false; agreementOpen.value = false; selectedOrder.value = null; agreementEditing.value = null; }
defineExpose({ discard, reload: ws.reload });
watch(() => props.search, syncRoute, { immediate: true });
watch(dirty, (value) => emit("dirty-change", value));
watch(localBusy, (value) => emit("busy-change", value));
</script>

<template>
  <section class="pm-workspace pm-supplier-relations-workspace pm-supplier-detail-content" :class="{'pm-supplier-desktop':true}">
    <p v-if="!wsView.loading && !wsView.detailsError && !wsView.shared" class="pm-inline-info" role="status">共享维护需要配套后端发布后开放。</p>
    <p v-if="workspaceError" class="pm-error" role="alert">{{ workspaceError }} <button class="pm-link-button" type="button" @click="wsView.retryDetails()">重试详情</button></p>
    <div class="pm-supplier-layout">
      <main class="pm-supplier-content">
          
          
          
            <div class="pm-supplier-contacts" v-if="activeSupplier"><span>联系人：{{activeSupplier.contactName || '未记录'}}</span><span>电话：{{activeSupplier.contactPhone || '未记录'}}</span><span>采购员：{{activeSupplier.buyerText || '未指定'}}</span></div>
            <div class="pm-supplier-tabbar"><nav class="pm-home-tabs" aria-label="供应商往来页签"><button v-for="[id,label] in tabs" :key="id" :data-supplier-tab="id" type="button" :class="{active:tab===id}" :aria-current="tab===id?'page':undefined" @click="selectTab(id)">{{label}}<span v-if="id in tabCounts" class="pm-supplier-tab-count">{{tabCounts[id]}}</span></button></nav></div>
            <div v-if="['overview','orders','records'].includes(tab)" class="pm-supplier-detail-toolbar">
              <div class="pm-supplier-toolbar-main">
                <div class="pm-segmented pm-supplier-date-presets" role="group" aria-label="往来快捷日期"><button v-for="[value,label] in datePresets" :key="value" type="button" class="pm-button pm-button-secondary" :class="{active:activeDatePreset===value}" :aria-pressed="activeDatePreset===value" @click="applyPreset(value)">{{label}}</button></div>
                <form class="pm-supplier-date-controls" aria-label="往来日期筛选" @submit.prevent="applyDateRange"><ProcurementFilterControl type="date-range" v-model="dateRange" aria-label="往来日期范围"/><button type="submit" class="pm-button pm-primary">查询</button></form>
              </div>
            </div>
          <div :class="{'pm-supplier-scroll':true}">
          <p v-if="!settingsReady" class="pm-inline-info" role="status">{{ settingsHint }}</p>
          <SupplierSupplyPanel v-if="supplyMode" ref="supplyPanel" :supplier="activeSupplier?.importedOnly ? null : activeSupplier" :search="search" :suspended="suspended" :request-leave="requestLeave" @navigate="emit('navigate',$event)" @dirty-change="supplyDirty=$event" @busy-change="supplyBusy=$event" @overlay-change="supplyOverlay=$event" @saved="emit('saved')"><template #list-actions><SupplierRelationsExportButton  :disabled="!activeSupplier || wsView.loading" :busy="exportBusy" :range-text="rangeText" @export="exportSupplier"/></template></SupplierSupplyPanel>
          <ProcurementLoadingState v-else-if="wsView.loading" variant="inline" label="正在加载供应商往来…" :request-key="wsView.ledgerId || ''" />
          <p v-else-if="wsView.detailsError" class="pm-empty" role="status">供应商详情暂不可用，请重试。</p>
          <SupplierRelationsOverview v-else-if="tab === 'overview'" :overview="wsView.overview" :orders="orderRows" :can-write="canWrite" :write-reason="!wsView.shared?'共享维护需要配套后端发布后开放。':settingsHint" :range-text="rangeText" @tab="selectTab" @settlement="openSettlement" @new-agreement="newAgreement" @agreement="$event.returnCategory ? emit('return-control',$event) : viewedAgreement=$event" @order="selectedOrder=$event" @history="showHistory"><template #list-actions><SupplierRelationsExportButton  :disabled="!activeSupplier || wsView.loading" :busy="exportBusy" :range-text="rangeText" @export="exportSupplier"/></template></SupplierRelationsOverview>
          <template v-else-if="tab === 'orders'"><section class="pm-card"><div class="pm-card-heading"><h3>采购订单</h3><span>{{ filteredOrders.length }} 条</span><div  class="pm-supplier-list-actions"><SupplierRelationsExportButton :disabled="!activeSupplier || wsView.loading" :busy="exportBusy" :range-text="rangeText" @export="exportSupplier"/></div></div><DataTable :rows="filteredOrders" :columns="(orderDesktopColumns)" :freeze="(1)" :freeze-action="true" label="采购订单" empty-text="暂无采购订单" filterable action-label="操作" :filters="orderFilters" :filter-definitions="orderFilterDefinitions" @filter="setTableFilter(orderFilters, $event)"><template #cell="{ row, column, value }"><span :class="{ 'pm-supplier-money': isMoneyColumn(column.key) }">{{ column.key === 'status' ? value : column.key==='thresholdDisplay' ? agreementMetric(row,'threshold') : column.key==='progressDisplay' ? agreementMetric(row,'progress') : (value || '—') }}</span></template><template #action="{ row }"><button class="pm-link-button" type="button" @click="selectedOrder = row">查看详情</button></template></DataTable></section></template>
          <template v-else-if="tab === 'records'"><section class="pm-card"><div class="pm-card-heading"><h3>往来流水</h3><span>按事实日期筛选</span><div  class="pm-supplier-list-actions"><SupplierRelationsExportButton :disabled="!activeSupplier || wsView.loading" :busy="exportBusy" :range-text="rangeText" @export="exportSupplier"/><button type="button" class="pm-link-button" @click="leave(() => emit('navigate', withRoute({recordScope:recordScope?'':'imported'})))">{{recordScope?'显示全部往来':'仅看导入历史'}}</button></div></div><DataTable :rows="filteredRecords" :columns="(recordDesktopColumns)" label="往来流水" empty-text="暂无已接入往来流水" filterable :filters="recordFilters" :filter-definitions="recordFilterDefinitions" @filter="setTableFilter(recordFilters, $event)"><template #cell="{ row, value, column }"><span :class="{ 'pm-supplier-money': isMoneyColumn(column.key) }">{{ value ?? '—' }}<small v-if="column.key==='label'" class="pm-supplier-order-content">{{row?.imported ? '导入 · ' : ''}}{{row?.content}}</small></span></template></DataTable><div class="pm-pending-modules"><span v-for="row in wsView.records.pendingModules" :key="row.type">{{ row.label }}：{{ row.status }}</span></div></section></template>
          <template v-else><section class="pm-card"><div class="pm-card-heading"><h3>{{('商务约定')}}</h3><div  class="pm-supplier-list-actions"><SupplierRelationsExportButton :disabled="!activeSupplier || wsView.loading" :busy="exportBusy" :range-text="rangeText" @export="exportSupplier"/><ProcurementDisabledHint :disabled="!canWrite || localBusy" :reason="settingsHint"><button class="pm-button pm-primary" type="button" :disabled="!canWrite || localBusy" @click="newAgreement">新建商务约定</button></ProcurementDisabledHint></div></div><p  class="pm-inline-info pm-supplier-list-description">按约定有效期累计，不受概览日期筛选影响；维护返利、折扣、赠品及其他商务约定。</p><DataTable :rows="filteredAgreements" :columns="(agreementDesktopColumns)" :freeze-action="true" label="商务合作约定" empty-text="暂无商务合作约定" filterable action-label="操作" :filters="agreementFilters" :filter-definitions="agreementFilterDefinitions" @filter="setTableFilter(agreementFilters, $event)"><template #cell="{ row, column, value }"><span v-if="(column.key==='thresholdDisplay')">{{row.metric==='amount'?'金额':'数量'}} · {{value || '—'}}</span><span v-else>{{ column.key === 'agreementType' ? agreementType(value) : column.key === 'displayStatus' ? agreementStatus(row.summaryStatus) : column.key === 'metric' ? (value === 'amount' ? '金额' : '数量') : column.key==='thresholdDisplay' ? agreementMetric(row,'threshold') : column.key==='progressDisplay' ? agreementMetric(row,'progress') : (value || '—') }}</span></template><template #action="{ row }"><div v-if="row.returnCategory" class="pm-supplier-row-actions"><button class="pm-link-button" type="button" @click="emit('return-control',row)">返还管控办理</button></div><div v-else-if="canWrite" class="pm-supplier-row-actions"><button v-if="row.status === 'active' && row.achieved" class="pm-link-button" type="button" @click="requestAgreement(row)">申请跟进</button><button v-if="row.status === 'active'" class="pm-link-button pm-supplier-secondary-action" type="button" @click="editAgreement(row)">编辑</button><button v-if="row.displayStatus !== 'closed'" class="pm-link-button danger pm-supplier-secondary-action" type="button" @click="closeAgreementRow(row)">关闭</button></div></template></DataTable></section></template>
          </div>
      </main>
    </div>

    <SupplierDetailEditorForms  :settlement-open="settlementOpen" :agreement-open="agreementOpen" :suspended="props.suspended" :busy="localBusy" :can-write="canWrite" :supplier="activeSupplier" :settlement-form="settlementForm" :agreement-form="agreementForm" :editing="agreementEditing" :settlement-validation="settlementValidation" :agreement-validation="agreementValidation" :settlement-errors="settlementErrors" :agreement-errors="agreementErrors" :sources="settlementSources" :payment-terms="configuredSettings.paymentTerms" :payment-methods="configuredSettings.paymentMethods" :error="editorError || workspaceError" :disabled-reason="settingsHint" @close-settlement="closeSettlement" @close-agreement="closeAgreement" @save-settlement="saveSettlement" @save-agreement="saveAgreement"/>
    <ModuleTextPrompt v-if="closeAgreementTarget" message="请输入关闭原因" :value="closeAgreementTarget.closeReason" :validation-gate="closeAgreementValidation" :field-errors="closeAgreementErrors" :error="workspaceError" :busy="localBusy" :suspended="props.suspended" @dirty-change="closeAgreementDirty=$event" @cancel="cancelCloseAgreement" @submit="confirmCloseAgreement"/>
    <SupplierAgreementDetail :row="viewedAgreement" :suspended="props.suspended" :can-write="canWrite" :busy="localBusy" @close="viewedAgreement=null" @request="requestFromOverview"/>
    <PlatformDetailDrawer :open="Boolean(selectedOrder)" :suspended="props.suspended" labelled-by="pm-supplier-order-title" @close="selectedOrder = null"><template v-if="selectedOrder"><header class="pm-drawer-header"><span class="pm-drawer-icon"><FileText :size="21" /></span><div><h2 id="pm-supplier-order-title">{{ selectedOrder.number }}</h2><p>{{ selectedOrder.status }} · {{ selectedOrder.orderDate }}</p></div><button class="pm-icon-button" type="button" aria-label="关闭采购订单详情" @click="selectedOrder = null"><X :size="18" /></button></header><div class="pm-drawer-body"><section class="pm-info-section"><h3>采购订单信息</h3><dl class="pm-fields-grid"><template v-for="[label, value] in [['来源账套', selectedOrder.ledgerName || settingsBusiness.state.value.server?.ledgers?.find(row=>row.id===selectedOrder.ledgerId)?.name], ['订单日期', selectedOrder.orderDate], ['供应商', activeSupplier?.name], ['采购金额', formatMoney(selectedOrder.totalAmount)], ['已付货款', formatMoney(selectedOrder.paidAmount)], ['未付货款', formatMoney(selectedOrder.unpaidAmount)], ['未开票金额', formatMoney(selectedOrder.unbilledAmount)], ['要求到货日', selectedOrder.requiredDate || '未记录']]" :key="label"><dt>{{ label }}</dt><dd>{{ value || '—' }}</dd></template></dl></section><section class="pm-info-section"><h3>采购明细</h3><div v-for="line in selectedOrder.lines || []" :key="line.id" class="pm-order-line"><b>{{ line.itemName }}</b><span>{{ line.itemCode || '无编码' }} · {{ line.model || '无型号' }} · {{ formatDecimal(line.quantity) }} {{ line.unit }}</span><span>金额：{{ formatMoney(line.lineAmount) }}</span></div></section></div><footer class="pm-drawer-actions"><button type="button" class="pm-button pm-button-secondary" @click="leave(() => emit('navigate', `/procurement-management/purchase-plan/?ledgerId=${selectedOrder.ledgerId}&amp;purchase=${selectedOrder.id}`))">打开原采购单</button></footer></template></PlatformDetailDrawer>
    
    
  </section>
</template>
