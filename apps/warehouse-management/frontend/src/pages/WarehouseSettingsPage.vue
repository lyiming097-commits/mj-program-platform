<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { computed, ref, watch } from "vue";
import { lazyView } from "@/components/common/lazyView.js";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import { ChevronDown, ChevronUp, Download, Plus, RotateCcw } from "@lucide/vue";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import BarcodeSettingsPanel from "@/components/settings/BarcodeSettingsPanel.vue";
import ConfigFieldSettingsPanel from "@/components/settings/ConfigFieldSettingsPanel.vue";
import CompanySettingsPanel from "@/components/settings/CompanySettingsPanel.vue";
import ProcurementConnectionDrawer from '@/components/settings/ProcurementConnectionDrawer.vue';
import MasterDataSettingsPanel from "@/components/settings/MasterDataSettingsPanel.vue";
import MaterialCategoryTree from '@/components/settings/MaterialCategoryTree.vue';
import {categoryParameters} from '@/data/materialCategories.js';
import RuleParameterSettingsPanel from "@/components/settings/RuleParameterSettingsPanel.vue";
import SettingsNavigation from "@/components/settings/SettingsNavigation.vue";
import SettingsOverviewPanel from "@/components/settings/SettingsOverviewPanel.vue";
import SettingsContentToolbar from "@/components/settings/SettingsContentToolbar.vue";
import WarehouseSettingsDialog from "@/components/settings/WarehouseSettingsDialog.vue";
const AdminPermissionSettings = lazyView(() => import("@/components/AdminPermissionSettings.vue"));
import { useWarehouseStore, loadWarehouseWorkspace } from "@/data/warehouseStore.js";
import { settingsDataDomain } from "@/data/warehouseGateway.js";
import {
  SETTINGS_GROUPS,
  SETTINGS_TAB_ACTIONS,
  normalizeSettingsTarget,
  resolveSettingsTarget,
  settingsTabDescription,
} from "@/data/warehouseSettingsCatalog.js";
import { locationBarcode, materialBarcode, warehouseBarcode } from "@/data/warehouseSelectors.js";
import { downloadCsv, printBarcodeLabel } from "@/utils/warehouseFiles.js";
import { settingsExport } from "@/data/warehouseExports.js";
import { usePageInteractionState } from "@/composables/usePageInteractionState.js";
import { useWarehouseToast } from "@/composables/useWarehouseToast.js";
import { useWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";

const props = defineProps({canManage:Boolean});
const emit = defineEmits(["dirty-change", "busy-change", "confirm-open-change", "settings-tab-change", "saved"]);
const procurementDrawer=ref(null),procurementOpen=ref(false),procurementDirty=ref(false),procurementBusy=ref(false);
const permissionPanel = ref(null), permissionDirty = ref(false), permissionBusy = ref(false), permissionConfirmOpen = ref(false);
const { state, actions, queries } = useWarehouseStore();
const interaction = usePageInteractionState(emit);
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const deleteError = ref("");
const deleting = ref(false);
const initialTarget = resolveSettingsTarget(window.location.search);
const activeGroupId = ref(initialTarget.group.id);
const activeTabId = ref(initialTarget.tab.id);
const permissionRequested = initialTarget.tab.id === "permissions";
const tabLoading = ref(false);
const tabError = ref("");
let tabRequest = 0;
const dialog = ref({ type: "", record: null });
const settingsDialog = ref(null);
const dialogDirty = ref(false);
const pendingNavigation = ref(null);
const materialCategory = ref(''), materialQuery = ref(''), materialStatus = ref('');
watch(() => state.meta.companyId, () => {materialCategory.value=''; materialQuery.value=''; materialStatus.value='';});
const pagedTabs=new Set(['companies','materials','warehouses','locations','barcodes']);
const listResource=computed(()=>`master-data/${activeTabId.value==='barcodes'?'barcode-labels':activeTabId.value}`);
const list=usePagedWarehouseList(()=>`settings:${activeTabId.value}`,listResource,
  ()=>activeTabId.value==='materials'?{...categoryParameters(materialCategory.value),keyword:materialQuery.value,status:materialStatus.value}:{},{enabled:()=>pagedTabs.has(activeTabId.value)});
const listState=computed(()=>({...state,[activeTabId.value]:list.rows.value}));
const selectedMaterialCategoryLabel = computed(() => {
  if (materialCategory.value === 'uncategorized') return '待归类';
  if (!materialCategory.value) return '全部分类';
  const row = (state.materialCategoryNodes || []).find(item => String(item.id) === String(materialCategory.value));
  return row ? row.code?.startsWith('PA.') ? row.name : `${row.code} · ${row.name}` : '当前分类';
});
const materialHasFilters = computed(() => Boolean(materialQuery.value.trim() || materialStatus.value || materialCategory.value));
const materialFilterSummary = computed(() => {
  const values = [];
  if (materialCategory.value) values.push(`分类：${selectedMaterialCategoryLabel.value}`);
  if (materialStatus.value) values.push(`状态：${materialStatus.value}`);
  if (materialQuery.value.trim()) values.push(`关键词：${materialQuery.value.trim()}`);
  return values.length ? `已筛选 · ${values.join(' · ')}` : '当前显示全部物料';
});
const materialEmptyMessage = computed(() => {
  if (materialQuery.value.trim() || materialStatus.value) return '当前筛选条件下没有匹配的物料';
  if (materialCategory.value) return materialCategory.value === 'uncategorized' ? '当前没有待归类物料' : '当前分类下没有物料';
  return '暂无同步物料';
});
function clearMaterialFilters() {
  materialCategory.value = '';
  materialQuery.value = '';
  materialStatus.value = '';
}
const concreteCompany = computed(() => state.meta.companyId !== "all");
const configReadOnly = computed(() => !concreteCompany.value);
const configurationTab = computed(() => !['companies','materials'].includes(activeTabId.value));
const materialMaintenanceReason = computed(() => activeTabId.value === 'materials' && !props.canManage ? '公司默认仓库仅管理员可配置' : '');
const catalogSourceNote = computed(() => list.result.value.catalogSource?.active
  ? '物料基础信息由产品档案统一维护；空单位物料可查询，补齐单位后可用于新业务。'
  : '预览：正式主档尚未切换产品档案，当前展示正式仓储目录。');
const busy = computed(() => deleting.value || procurementBusy.value || permissionBusy.value || state.workingCount > 0);
watch([procurementDirty, permissionDirty],()=>emitDirty());
watch(busy, value => interaction.setBusy("settings", value));
watch(pendingNavigation, () => emitDirty());

const settingsGroups = computed(() => SETTINGS_GROUPS
  .map((group) => ({
    ...group,
    tabs: group.tabs.filter((tab) => tab.id !== "permissions" || props.canManage || permissionRequested || activeTabId.value === "permissions"),
  }))
  .filter((group) => group.tabs.length));
const activeGroup = computed(() => settingsGroups.value.find((group) => group.id === activeGroupId.value) || settingsGroups.value[0] || SETTINGS_GROUPS[0]);
const activeTab = computed(() => activeGroup.value.tabs.find((tab) => tab.id === activeTabId.value) || activeGroup.value.tabs[0]);
const settingsScope = computed(() => activeTabId.value === 'companies'
  ? (configReadOnly.value ? '全部公司' : state.companies.find(row => row.id === state.meta.companyId)?.name || '当前公司')
  : activeTabId.value === 'materials' ? "来源只读"
  : activeTabId.value === "permissions" ? "整个仓储 App"
  : configReadOnly.value ? "全部公司 · 只读"
  : state.companies.find(row => row.id === state.meta.companyId)?.name || "当前公司");
const dialogOpen = computed(() => Boolean(dialog.value.type));
const primaryAction = computed(() => SETTINGS_TAB_ACTIONS[activeTabId.value] || null);
const exportableTabs = new Set(["materials", "warehouses", "locations", "barcodes"]);
const configRows = computed(() => {
  const rows = state.settings.movementListFields;
  return [...rows].sort((a, b) => a.order - b.order);
});
const parameterRows = computed(() => state.settings.parameters[activeTabId.value] || []);
const summaryOpen = ref(false), summaryLoading = ref(false);
const summaryFacts=ref(null),summaryError=ref('');
let summaryRequest=0;
async function loadSummary(){
  const request=++summaryRequest;summaryError.value='';summaryLoading.value=true;
  try{
    const responses=await Promise.all(['materials','warehouses','locations','barcode-labels'].map(kind=>queries.options('master-data/'+kind,{summaryOnly:true})));
    if(request===summaryRequest)summaryFacts.value=responses.map(row=>row.summary);
  }catch(error){if(request===summaryRequest)summaryError.value=error.message;}
  finally{if(request===summaryRequest)summaryLoading.value=false;}
}
function toggleSummary() {
  summaryOpen.value = !summaryOpen.value;
  if (summaryOpen.value) loadSummary();
}
watch(()=>state.meta.companyId,()=>{
  summaryRequest++;summaryFacts.value=null;summaryError.value='';summaryLoading.value=false;
  if(summaryOpen.value)loadSummary();
});
const settingsMetrics = computed(() => {
  const [materials,warehouses,locations,labels]=summaryFacts.value || [{},{},{},{}];
  const count=locations.count || 0;
  const activeLocations=locations.activeCount || 0;
  const smartLocations=locations.smartCount || 0;
  const occupiedTotal=locations.occupiedTotal || 0;
  return {
    masterData: (materials.count||0)+(warehouses.count||0)+count,
    locations: count,
    activeLocations,
    barcodeLabels: labels.count || 0,
    smartRate: Math.round(smartLocations / Math.max(count, 1) * 100),
    moduleGroups: settingsGroups.value.length - 1,
    averageOccupancy: Math.round(occupiedTotal / Math.max(count, 1)),
  };
});
const settingsSummary = computed(() => {
  const moduleTabCount = settingsGroups.value.slice(1).reduce((sum, group) => sum + group.tabs.length, 0);
  return `通用设置 ${settingsGroups.value[0]?.tabs.length || 0} 项 · 模块设置 ${moduleTabCount} 项 · 主数据、库位及条码统计`;
});

function syncSettingsUrl(groupId, tabId) {
  const url = new URL(window.location.href);
  url.searchParams.set("group", groupId);
  url.searchParams.set("tab", tabId);
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}

function applyNavigation(groupId, tabId) {
  const target = normalizeSettingsTarget(groupId, tabId);
  procurementOpen.value = false;
  activeGroupId.value = target.group.id;
  activeTabId.value = target.tab.id;
  syncSettingsUrl(target.group.id, target.tab.id);
  emit("settings-tab-change", target.tab.id);
  loadTabData();
}

async function loadTabData() {
  const request = ++tabRequest;
  if (activeTabId.value === "permissions") {
    tabLoading.value = false;
    tabError.value = "";
    return;
  }
  let domain = settingsDataDomain(activeTabId.value);
  const metadata={companies:[],materials:concreteCompany.value?['warehouses','materialCompanyProfiles','barcodeRules']:[],warehouses:[],locations:['warehouses'],barcodes:['barcodeRules','warehouses']};
  if(pagedTabs.has(activeTabId.value))domain=metadata[activeTabId.value];
  tabError.value = "";
  if (domain === "settings" || (Array.isArray(domain)&&!domain.length)) {
    tabLoading.value = false;
    return;
  }
  tabLoading.value = true;
  try { await loadWarehouseWorkspace(state.meta.companyId, domain); }
  catch (error) { if (request === tabRequest) tabError.value = error.message || "设置数据加载失败"; }
  finally { if (request === tabRequest) tabLoading.value = false; }
}

function requestNavigation(groupId, tabId) {
  if (busy.value) {
    feedback.info("正在处理当前设置，请稍后再切换");
    return;
  }
  const target = normalizeSettingsTarget(groupId, tabId);
  if (target.group.id === activeGroupId.value && target.tab.id === activeTabId.value) return;
  if (procurementDirty.value || permissionDirty.value) {
    pendingNavigation.value = { groupId: target.group.id, tabId: target.tab.id };
    return;
  }
  applyNavigation(target.group.id, target.tab.id);
}

function selectGroup(groupId) {
  const group = settingsGroups.value.find((item) => item.id === groupId) || settingsGroups.value[0];
  requestNavigation(group.id, group.tabs[0].id);
}

function selectTab(tabId) {
  requestNavigation(activeGroupId.value, tabId);
}

function emitDirty() {
  interaction.setDirty("settings", dialogDirty.value || procurementDirty.value || permissionDirty.value || Boolean(pendingNavigation.value));
}

function handlePermissionDirty(value) {
  permissionDirty.value = Boolean(value);
  emitDirty();
}

function handlePermissionBusy(value) {
  permissionBusy.value = Boolean(value);
}

function handlePermissionConfirmOpen(value) {
  permissionConfirmOpen.value = Boolean(value);
  emit("confirm-open-change", permissionConfirmOpen.value);
}

function handlePermissionsSaved(data) {
  emit("saved", data);
}

function handleDialogDirty(value) {
  dialogDirty.value = Boolean(value);
  emitDirty();
}

function closeSettingsDialog() {
  dialog.value = { type: "", record: null };
  dialogDirty.value = false;
  emitDirty();
}

function openDialog(type, record = null) {
  if (type === 'materialProfile' && !props.canManage) {
    feedback.warning('公司默认仓库仅管理员可配置');
    return;
  }
  if (busy.value) {
    feedback.info("正在处理当前设置，请稍后再操作");
    return;
  }
  if (configReadOnly.value && !['company'].includes(type)) {
    feedback.warning("全部公司仅供查看，请先选择具体公司再维护设置");
    return;
  }
  dialog.value = { type, record };
}

function openPrimaryAction() {
  if (primaryAction.value) openDialog(primaryAction.value.type);
}

async function notify(result) {
  result = await result;
  if (!result) return;
  feedback.fromResult(result, { successFallback: "设置已更新", errorFallback: "设置更新失败" });
  if (result.ok && summaryOpen.value) await loadSummary();
}

async function requestDelete(item) {
  if (busy.value) return;
  deleteError.value = "";
  if (!(await confirmation.request({ title: `${item.action || '删除'}${item.label || '记录'}`, message: item.message || '确认继续吗？', tone: "danger", confirmText: `确认${item.action || '删除'}`, cancelText: "暂不处理" }))) return;
  deleting.value = true;
  deleteError.value = "";
  try {
    let result;
    if (item.kind === "parameter") result = await actions.deleteParameter(item.tab, item.id);
    else if (item.kind === "config") result = await actions.deleteConfigField(item.group, item.id);
    else result = await actions.deleteMasterRecord(item.kind, item.id);
    if (!result.ok) deleteError.value = result.message;
    notify(result);
  } catch (error) { deleteError.value = error.message || "删除失败"; }
  finally { deleting.value = false; confirmation.release(); }
}

function masterKindForTab(tabId = activeTabId.value) {
  return { companies: "company", warehouses: "warehouse", locations: "location" }[tabId] || "";
}

function editMaster(row) {
  openDialog(masterKindForTab(), row);
}

async function toggleMaster(row) {
  if (!(await confirmation.request({ title: `确认${row.status === '启用' ? '停用' : '启用'}${row.name || row.code || '该主数据'}吗？`, message: "确认后将改变主数据的启停状态，历史记录仍可查询。", confirmText: row.status === '启用' ? '确认停用' : '确认启用' }))) return;
  try { notify(await actions.toggleMasterStatus(masterKindForTab(), row.backendId)); }
  finally { confirmation.release(); }
}

function deleteMaster(row) {
  const kind = masterKindForTab();
  const labels = { company: `公司“${row.name}”`, material: `物料“${row.code}”`, warehouse: `仓库“${row.name}”`, location: `库位“${row.code}”` };
  requestDelete({
    kind,
    id: row.backendId,
    action: "删除",
    label: labels[kind],
    message: `确定删除${labels[kind]}吗？已有业务引用的主数据会被阻止删除。`,
  });
}

function printMaster(row) {
  const kind = activeTabId.value === "materials" ? "material" : masterKindForTab();
  const payloads = {
    material: { code: materialBarcode(row), type: "物料条码", target: `${row.code} · ${row.name}`, scene: "物料档案" },
    warehouse: { code: warehouseBarcode(row), type: "仓库条码", target: row.name, scene: "仓库设置" },
    location: { code: locationBarcode(state, row.warehouseId, row.code), type: "库位条码", target: `${row.warehouse} · ${row.code}`, scene: "上架、拣货、盘点" },
  };
  const company = state.companies.find(item => item.id === state.meta.companyId);
  printLabel({ ...payloads[kind], companyId: row.companyId || company?.id, companyName: row.companyName || company?.name });
}

async function toggleBarcodeRule(row) {
  if (!(await confirmation.request({ title: `确认${row.status === '启用' ? '停用' : '启用'}该条码规则吗？`, message: "确认后将改变条码规则的可用状态。", confirmText: row.status === '启用' ? '确认停用' : '确认启用' }))) return;
  try { notify(await actions.toggleMasterStatus("barcodeRule", row.backendId)); }
  finally { confirmation.release(); }
}

function deleteBarcodeRule(row) {
  requestDelete({
    kind: "barcodeRule",
    id: row.backendId,
    action: "删除",
    label: `条码规则“${row.type}”`,
    message: `确定删除条码规则“${row.type}”吗？已有打印记录的规则会被阻止删除。`,
  });
}

function printBarcodeRule(row) {
  printLabel({ companyId: row.companyId, companyName: row.companyName, code: `${row.prefix}-${row.companyCode}-SAMPLE-001`, type: row.type, target: "规则样张", scene: row.scene }, row);
}

async function printLabel(label, rule) {
  if (busy.value) {
    feedback.info("正在处理当前设置，请稍后再打印");
    return;
  }
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再打印条码");
    return;
  }
  if (!label || !printBarcodeLabel(label, {rules:state.barcodeRules,rule,register:()=>actions.recordBarcodePrint(label),beforeRegister:()=>confirmation.request({title:'确认发起条码打印吗？',message:'确认后将登记一次条码打印发起，并打开系统打印。',confirmText:'确认打印',summary:[{label:'内容',value:label.target}]}),onConfirmationDone:()=>confirmation.release(),onResult:notify})) {
    feedback.error("浏览器阻止了打印窗口，请允许弹出窗口后重试。");
    return;
  }
}

async function toggleConfigField(row) {
  if (!(await confirmation.request({ title: `确认${row.enabled ? '隐藏' : '启用'}字段“${row.label}”吗？`, message: "确认后将更新当前公司的列表字段配置。", confirmText: row.enabled ? '确认隐藏' : '确认启用' }))) return;
  try { notify(await actions.toggleConfigField("movement", row.backendId)); }
  finally { confirmation.release(); }
}

function editConfigField(row) {
  openDialog("movementField", row);
}

async function moveConfigField(row, direction) {
  if (!(await confirmation.request({ title: "确认调整字段顺序吗？", message: "确认后将保存当前字段的排序变化。", confirmText: "确认调整" }))) return;
  try { notify(await actions.moveConfigField("movement", row.backendId, direction)); }
  finally { confirmation.release(); }
}

function deleteConfigField(row) {
  const action = row.builtIn ? "隐藏" : "删除";
  requestDelete({
    kind: "config",
    id: row.backendId,
    group: "movement",
    action,
    label: `字段“${row.label}”`,
    message: row.builtIn
      ? `“${row.label}”是系统字段，确认后将在当前页面隐藏，可通过恢复默认字段重新显示。`
      : `确定删除自定义字段“${row.label}”吗？`,
  });
}

async function resetFields() {
  if (!(await confirmation.request({ title: "确认恢复默认字段吗？", message: "确认后将恢复当前公司的系统字段配置，自定义字段按服务端规则处理。", tone: "danger", confirmText: "确认恢复" }))) return;
  try { notify(await actions.resetConfigFields("movement")); }
  finally { confirmation.release(); }
}

async function toggleParameter(row) {
  const enabled = row.status !== "停用";
  if (!(await confirmation.request({ title: `确认${enabled ? '停用' : '启用'}参数“${row.name}”吗？`, message: enabled ? "停用后将使用系统默认阈值，库龄分析仍然可用。" : "启用后将使用当前公司保存的库龄阈值。", confirmText: enabled ? '确认停用' : '确认启用' }))) return;
  try { notify(await actions.toggleParameter(activeTabId.value, row.backendId)); }
  finally { confirmation.release(); }
}

function deleteParameter(row) {
  requestDelete({
    kind: "parameter",
    id: row.backendId,
    tab: activeTabId.value,
    action: "删除",
    label: `参数“${row.name}”`,
    message: `确定删除参数“${row.name}”吗？服务器中的配置记录将被删除；内置参数仅停用。`,
  });
}

async function exportActiveSettings() {
  if (list.exporting.value) {
    feedback.info("正在导出当前设置，请稍后再试");
    return;
  }
  const exportTab = activeTabId.value;
  try {
  const exported=await list.exportRows();
  const result = settingsExport({...state,[exportTab==='barcodes'?'barcodeLabels':exportTab]:exported}, exportTab);
  if (!result) return;
  downloadCsv(`迈杰仓储_${result.label}_${state.meta.businessDate}.csv`, result.headers, result.rows);
  feedback.success(`${result.label}数据已导出`);
  } catch(error){feedback.error(error.message || "设置数据导出失败");}
}

function discardSettingsAndNavigate() {
  const target = pendingNavigation.value;
  pendingNavigation.value = null;
  procurementDrawer.value?.discardPendingChanges();procurementDirty.value=false;
  permissionPanel.value?.discardPendingChanges?.();permissionDirty.value=false;
  emitDirty();
  if (target) applyNavigation(target.groupId, target.tabId);
}

function discardPendingChanges() {
  procurementDrawer.value?.discardPendingChanges();procurementOpen.value=false;procurementDirty.value=false;
  settingsDialog.value?.discardPendingChanges?.();
  permissionPanel.value?.discardPendingChanges?.();
  permissionDirty.value = false;
  permissionConfirmOpen.value = false;
  dialog.value = { type: "", record: null };
  dialogDirty.value = false;
  pendingNavigation.value = null;
  emitDirty();
}

syncSettingsUrl(activeGroupId.value, activeTabId.value);
emit("settings-tab-change", activeTabId.value);
loadTabData();
defineExpose({ discardPendingChanges });
</script>

<template>
  <div class="wm-page wm-settings-page">
    <h1 class="sr-only">基础参数设置</h1>

    <section class="wm-panel wm-settings-panel">
      <SettingsNavigation
        :groups="settingsGroups"
        :active-group="activeGroup"
        :active-group-id="activeGroupId"
        :active-tab-id="activeTabId"
        :disabled="busy" :disabled-reason="'正在处理当前操作，请稍候'"
        @select-group="selectGroup"
        @select-tab="selectTab"
      >
        <template #overview-toggle>
          <WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'"><button type="button" class="wm-secondary-button wm-settings-overview-toggle" :aria-expanded="summaryOpen" aria-controls="warehouse-settings-overview" :disabled="busy" @click="toggleSummary">
            参数概况<component :is="summaryOpen ? ChevronUp : ChevronDown" class="h-4 w-4" aria-hidden="true" />
          </button></WarehouseDisabledHint>
        </template>
      </SettingsNavigation>
      <SettingsOverviewPanel v-if="summaryOpen" :metrics="settingsMetrics" :summary="settingsSummary" :loading="summaryLoading" :error="summaryError" @retry="loadSummary" />
      <SettingsContentToolbar v-if="activeTabId !== 'permissions'" :title="activeTab.label" :scope="settingsScope" :description="settingsTabDescription(activeTab)" :read-only="configurationTab && configReadOnly">
        <WarehouseDisabledHint v-if="activeTabId === 'companies'" :disabled="busy || dialogOpen" :reason="busy ? '正在处理当前设置，请稍候' : '请先关闭设置编辑窗口'">
          <button type="button" class="wm-secondary-button" :disabled="busy || dialogOpen" @click="procurementOpen = true">采购对接</button>
        </WarehouseDisabledHint>
        <WarehouseDisabledHint v-if="exportableTabs.has(activeTabId)" :disabled="list.exporting.value" :reason="'正在导出，请等待本次下载完成'"><button  type="button" class="wm-secondary-button" :aria-busy="list.exporting.value" :disabled="list.exporting.value" @click="exportActiveSettings">
          <WarehouseLoadingState v-if="list.exporting.value" variant="button" label="正在导出…" /><template v-else><Download class="h-4 w-4" />导出</template>
        </button></WarehouseDisabledHint>
        <WarehouseDisabledHint v-if="activeTabId === 'movementList'" :disabled="busy || configReadOnly" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button  :disabled="busy || configReadOnly" :aria-describedby="configReadOnly ? 'warehouse-settings-scope-note' : undefined" type="button" class="wm-secondary-button" @click="resetFields">
          <RotateCcw class="h-4 w-4" />恢复默认字段
        </button></WarehouseDisabledHint>
        <WarehouseDisabledHint v-if="primaryAction" :disabled="Boolean(materialMaintenanceReason) || busy || (configurationTab && configReadOnly)" :reason="materialMaintenanceReason || (busy ? '正在处理当前操作，请稍候' : '全部公司仅供查看，请先选择具体公司')"><button :disabled="Boolean(materialMaintenanceReason) || busy || (configurationTab && configReadOnly)" :aria-describedby="configurationTab && configReadOnly ? 'warehouse-settings-scope-note' : undefined" type="button" class="wm-primary-button" @click="openPrimaryAction">
          <Plus class="h-4 w-4" />{{ primaryAction.label }}
        </button></WarehouseDisabledHint>
      </SettingsContentToolbar>
      <div class="wm-settings-content" :class="{ 'wm-settings-content--companies': activeTabId === 'companies' }" role="tabpanel" aria-labelledby="warehouse-settings-content-title">
        <WarehouseLoadingState :active="tabLoading" variant="inline" label="正在加载当前设置…" :request-key="activeTabId" />
        <div v-if="tabError" class="wm-settings-hint" role="alert">当前设置尚未更新：{{ tabError }} <button type="button" class="wm-link-button" @click="loadTabData">重试</button></div>

        <template v-if="activeTabId === 'permissions'">
          <AdminPermissionSettings
            v-if="canManage"
            ref="permissionPanel"
            class="min-h-0 flex-1"
            @dirty-change="handlePermissionDirty"
            @busy-change="handlePermissionBusy"
            @confirm-open-change="handlePermissionConfirmOpen"
            @saved="handlePermissionsSaved"
          />
          <section v-else class="app-permission-denied">
            <span class="app-denied-icon" aria-hidden="true">权限</span>
            <h2>暂无管理员权限</h2>
            <p>请联系应用管理员为当前账号分配权限。</p>
          </section>
        </template>
        <template v-else-if="activeTabId === 'companies'">
          <CompanySettingsPanel :companies="list.rows.value" :busy="busy" :loading="list.result.value.loading" :error="list.result.value.error" @edit="editMaster" @toggle="toggleMaster" @delete="deleteMaster" />
        </template>
        <div v-else-if="['materials', 'warehouses', 'locations'].includes(activeTabId)" class="wm-master-data-layout" :class="{'wm-materials-layout':activeTabId==='materials'}">
        <MaterialCategoryTree v-if="activeTabId==='materials'" v-model="materialCategory" :busy="busy || dialogOpen" />
        <div class="wm-materials-results">
        <div v-if="activeTabId==='materials'" class="wm-materials-filter-bar" aria-label="物料档案筛选">
          <label class="wm-filter-field wm-materials-search"><span>关键词</span><input v-model="materialQuery" type="search" aria-label="搜索物料档案" placeholder="搜索物料编码、名称或规格" /></label>
          <label class="wm-filter-field wm-materials-status-filter"><span>状态</span><WarehouseSearchSelect v-model="materialStatus" :options="['启用','停用']" placeholder="全部状态" aria-label="物料状态" clearable /></label>
          <WarehouseDisabledHint v-if="materialHasFilters" :disabled="busy || list.result.value.loading" :reason="busy ? '正在处理当前设置，请稍候' : '筛选正在刷新，请稍候'">
            <button type="button" class="wm-secondary-button wm-materials-clear" :disabled="busy || list.result.value.loading" @click="clearMaterialFilters">清空条件</button>
          </WarehouseDisabledHint>
        </div>
        <div v-if="activeTabId==='materials'" class="wm-materials-filter-summary" aria-live="polite"><span>{{ materialFilterSummary }}</span><strong>共 {{ list.result.value.pagination.total }} 条</strong></div>
        <p v-if="activeTabId==='materials'" class="wm-materials-readonly-note" role="note">{{ catalogSourceNote }}</p>
        <MasterDataSettingsPanel
          :loading="list.result.value.loading || tabLoading" :error="list.result.value.error || tabError"
          :kind="activeTabId"
          :state="listState"
          :empty-message="materialEmptyMessage"
          :busy="busy" :disabled-reason="materialMaintenanceReason || (configurationTab && configReadOnly ? '全部公司仅供查看，请先选择具体公司' : '')"
          @edit="editMaster"
          @toggle="toggleMaster"
          @delete="deleteMaster"
          @print="printMaster"
          @default-warehouse="row=>openDialog('materialProfile',{companyId:state.meta.companyId,materialId:row.id,materialCode:row.code,materialName:row.name})"
          @retry="list.reload()"
        />
        </div>
        </div>

        <BarcodeSettingsPanel
          :loading="list.result.value.loading || tabLoading" :error="list.result.value.error || tabError"
          v-else-if="activeTabId === 'barcodes'"
          :rules="state.barcodeRules"
          :labels="list.rows.value"
          :busy="busy" :disabled-reason="configReadOnly ? '全部公司仅供查看，请先选择具体公司' : ''"
          @edit="openDialog('barcodeRule', $event)"
          @toggle="toggleBarcodeRule"
          @print-rule="printBarcodeRule"
          @delete="deleteBarcodeRule"
          @print-label="printLabel"
        />

        <ConfigFieldSettingsPanel
          :loading="tabLoading" :error="tabError"
          v-else-if="activeTabId === 'movementList'"
          :rows="configRows"
          :busy="busy" :disabled-reason="configReadOnly ? '全部公司仅供查看，请先选择具体公司' : ''"
          @toggle="toggleConfigField"
          @edit="editConfigField"
          @move="moveConfigField"
          @delete="deleteConfigField"
        />

        <RuleParameterSettingsPanel
          :loading="tabLoading" :error="tabError"
          v-else
          :rows="parameterRows"
          :busy="busy" :disabled-reason="configReadOnly ? '全部公司仅供查看，请先选择具体公司' : ''"
          @edit="openDialog('parameter', $event)"
          @toggle="toggleParameter"
          @delete="deleteParameter"
        />
      </div>
      <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-if="pagedTabs.has(activeTabId)" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" :disabled="busy || dialogOpen || procurementOpen" :disabled-reason="busy ? '正在处理当前操作，请稍候' : '请先关闭当前详情或编辑窗口再翻页'" @retry="list.reload()" />
    </section>
  </div>

  <ProcurementConnectionDrawer v-if="procurementOpen" ref="procurementDrawer" :open="procurementOpen" :can-manage="canManage"
    @close="procurementOpen = false" @dirty-change="procurementDirty = $event" @busy-change="procurementBusy = $event" />
  <WarehouseSettingsDialog
    v-if="dialogOpen"
    ref="settingsDialog"
    :open="dialogOpen"
    :type="dialog.type"
    :record="dialog.record"
    :tab="activeTabId"
    
    
    @close="closeSettingsDialog"
    @dirty-change="handleDialogDirty"
    @busy-change="interaction.setBusy('dialog', $event)"
    @saved="notify"
  />
  <UnsavedChangesDialog
    :open="Boolean(pendingNavigation)"
    title="是否放弃修改"
    :message="procurementDirty?'采购绑定尚未保存，切换后将丢弃本次修改。':'权限配置尚未保存，切换后将丢弃本次修改。'"
    cancel-text="继续编辑"
    confirm-text="确认放弃"
    @cancel="pendingNavigation = null"
    @confirm="discardSettingsAndNavigate"
  />
</template>

<style scoped>
.wm-master-data-layout{display:flex;min-width:0;min-height:0;flex:1}.wm-materials-layout{display:grid;grid-template-columns:minmax(245px,300px) minmax(0,1fr);gap:7px}.wm-materials-results{display:flex;flex-direction:column;gap:7px;min-width:0;min-height:0;flex:1}.wm-materials-filter-bar{display:flex;align-items:flex-end;flex-wrap:wrap;gap:7px;border-bottom:1px solid var(--mj-border);padding:7px;background:var(--mj-surface-soft)}.wm-materials-search{width:min(420px,100%);flex:1 1 280px}.wm-materials-status-filter{width:150px;flex:0 0 150px}.wm-materials-clear{flex:0 0 auto}.wm-materials-filter-summary{display:flex;align-items:center;justify-content:space-between;gap:7px;min-height:28px;padding:0 7px;color:var(--mj-muted);font-size:12px}.wm-materials-filter-summary strong{color:var(--mj-text);font-variant-numeric:tabular-nums;white-space:nowrap}.wm-materials-readonly-note{margin:0;border-left:3px solid var(--mj-primary);background:#eff6ff;padding:7px 10px;color:#1e40af;font-size:12px}
@media(max-width:1199px){.wm-materials-layout{display:flex;flex-direction:column}.wm-materials-layout>.wm-category-tree{flex-shrink:0;max-height:240px}.wm-materials-status-filter{flex:1 1 150px}}
</style>
