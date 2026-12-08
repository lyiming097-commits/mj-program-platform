<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue';
import { X, Plus, Settings, FilePenLine } from '@lucide/vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { useProductArchiveApi } from '@/api';
const { apiGet, apiPost, apiPatch, apiPut } = useProductArchiveApi();
import { loadLoginSession } from '@/session';
import { useProductArchiveWorkspaceContext } from './ProductArchiveWorkspaceContext_web';
import PriceChangeSettings from './PriceChangeSettings_web.vue';
import ProductPicker from './PriceChangeProductPicker_web.vue';
import ProductsTable from './PriceChangeProductsTable_web.vue';
import FlowProgress from './PriceChangeProgress_web.vue';
import StageProducts from './PriceChangeStageProducts_web.vue';
import { PRICE_CHANGE_FIELDS, FLOW_STATUSES, CONFIG_STAGES, approvalProductsPayload, availableFlowEntryStages, emptyFlowScopes, flowChanges, flowPayload, itemFromProduct } from './priceChangeFlow.js';
import './price-change-flows.css';
const context = useProductArchiveWorkspaceContext();
const config = ref({ revision: 0, scopes: emptyFlowScopes(), members: { initiation: [], first: [], second: [] }, canConfigure: false, canCreate: false });
const queueRef = ref(null), queueDirty = ref(false), queueBusy = ref(false);
const draftsRef = ref(null), draftsOpen = ref(false), draftsTrigger = ref(null);
const draftsDirty = ref(false), draftsBusy = ref(false), draftsOverlay = ref(false);
const listLoading = ref(false), detailLoading = ref(false), configLoading = ref(false);
const busy = ref(false), error = ref('');
const loading = computed(() => listLoading.value || detailLoading.value || configLoading.value);
const drawerBusy = computed(() => busy.value || detailLoading.value);
const settingsBusy = computed(() => busy.value || configLoading.value);
const draft = ref(null), original = ref(''), originalProducts = shallowRef([]), originalA0Remarks = ref(''), opinion = ref('');
const draftTrigger = shallowRef(null), productPickerTrigger = ref(null);
const settingsOpen = ref(false), settingsDirty = ref(false), settingsError = ref(''), directory = ref({ employees: [], departments: [], orgRevision: null });
const settingsTrigger = ref(null);
const settingsResetKey = ref(0);
const pickerOpen = ref(false), pickerDirty = ref(false), pickerBusy = ref(false), invalidInputs = ref(new Set());
let detailSequence = 0, configSequence = 0, disposed = false;
const conflictEdits = new Map();
const editable = computed(() => draft.value?.canEdit === true);
const sourcePublication = computed(() => Boolean(draft.value?.id && draft.value.status === 'second'));
const approvalEditable = computed(() => !sourcePublication.value && draft.value?.canEditApproval === true);
const pricesEditable = computed(() => editable.value || approvalEditable.value);
const approvalProducts = computed(() => draft.value ? approvalProductsPayload(draft.value, originalProducts.value) : []);
const reviewPricesDirty = computed(() => approvalEditable.value && approvalProducts.value.some(item => Object.keys(item.priceInfo).length));
const displayStage = computed(() => {
  if (!editable.value) {
    if (draft.value?.status === 'first') return 'first';
    if (['second', 'published'].includes(draft.value?.status)) return 'second';
  }
  return draft.value?.entryStage || 'initiation';
});
const availableStages = computed(() => availableFlowEntryStages(String(loadLoginSession()?.userId || ''), config.value));
const entryStageOptions = computed(() => CONFIG_STAGES.filter(stage => availableStages.value.includes(stage.key)));
const remarkStage = computed(() => {
  if (editable.value) return ['initiation', 'first'].includes(draft.value.entryStage) && availableStages.value.includes(draft.value.entryStage) ? draft.value.entryStage : '';
  return draft.value?.status === 'first' && (draft.value.canApprove || draft.value.canReject) ? 'first' : '';
});
const a0Remarks = computed(() => (draft.value?.products || []).map(item => ({ productId: item.productId, remark: item.a0Remark || '' })));
const reviewRemarksDirty = computed(() => !editable.value && remarkStage.value === 'first' && JSON.stringify(a0Remarks.value) !== originalA0Remarks.value);
const dirty = computed(() => Boolean(draft.value && ((pricesEditable.value && (JSON.stringify(flowPayload(draft.value)) !== original.value || draft.value.products.some(item => PRICE_CHANGE_FIELDS.some(field => invalidInputs.value.has(`${item.productId}:${field.key}`))))) || reviewRemarksDirty.value || opinion.value.trim())));
const time = value => value ? new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) : '—';
const path = suffix => context.archiveEndpoint(`/price-change-${suffix}`);
function setDraft(flow) {
  const next = JSON.parse(JSON.stringify(flow));
  if (!next.entryStage) next.entryStage = next.canEdit ? config.value.defaultEntryStage || availableStages.value.at(-1) || ''
    : next.approvals?.some(item => item.stage === 'first' && item.skipped) ? 'second' : 'initiation';
  for (const item of next.products) { item.remark ??= ''; item.a0Remark ??= ''; }
  draft.value = next; original.value = JSON.stringify(flowPayload(next)); opinion.value = ''; invalidInputs.value = new Set(); conflictEdits.clear();
  originalProducts.value = JSON.parse(JSON.stringify(next.products));
  originalA0Remarks.value = JSON.stringify(a0Remarks.value);
}
function selectEntryStage(stage) {
  if (!draft.value || !editable.value || drawerBusy.value || configLoading.value || !availableStages.value.includes(stage)) return;
  draft.value.entryStage = stage;
}
function discard() { queueRef.value?.discard(); draftsRef.value?.discard(); draft.value = null; settingsOpen.value = false; settingsDirty.value = false; pickerOpen.value = false; pickerDirty.value = false; opinion.value = ''; invalidInputs.value = new Set(); conflictEdits.clear(); }
const navigationBusy = computed(() => drawerBusy.value || pickerBusy.value || queueBusy.value || draftsBusy.value || (settingsOpen.value && settingsBusy.value));
const navigationDirty = computed(() => dirty.value || settingsDirty.value || pickerDirty.value || queueDirty.value || draftsDirty.value);
watch([navigationDirty, navigationBusy], ([hasChanges, blocked]) => {
  context.setPriceReleaseReviewGuard(hasChanges || blocked, discard, { manageFocus: true });
  context.priceModificationInlineSaving.value = blocked;
}, { flush: 'sync' });
function guard(action) { if (!navigationBusy.value && !settingsBusy.value) context.requestNavigationWithDiscard(action); }
const fetchConfig = () => apiGet(path('settings/'));
async function readConfig() {
  const requestId = ++configSequence; configLoading.value = true;
  try {
    const result = await fetchConfig();
    if (disposed || requestId !== configSequence) return false;
    config.value = result; return true;
  } catch (cause) {
    if (disposed || requestId !== configSequence) return false;
    throw cause;
  } finally { if (!disposed && requestId === configSequence) configLoading.value = false; }
}
async function loadList() { await Promise.all([queueRef.value?.refresh(), draftsRef.value?.refresh()]); }
async function initialize() { try { await readConfig(); } catch (cause) { if (!disposed) error.value = context.formatApiError(cause); } }
function requestCreate(event) { const trigger = event.currentTarget; guard(() => create({ currentTarget: trigger })); }
function openSource({ id, trigger }) { guard(() => open(id, { currentTarget: trigger })); }
function openDrafts() { guard(() => { error.value = ''; draftsOpen.value = true; }); }
function closeDrafts() {
  if (draft.value || draftsOverlay.value || context.confirmDialog.open) return;
  guard(async () => {
    draftsOpen.value = false; error.value = '';
    await queueRef.value?.refresh(); await nextTick();
    draftsTrigger.value?.focus({ preventScroll: true });
  });
}
async function create(event) {
  if (!config.value.canCreate || busy.value || loading.value) return;
  draftTrigger.value = event?.currentTarget || document.activeElement; error.value = '';
  try {
    if (!await readConfig()) return;
    if (!config.value.canCreate) throw new Error('当前账号没有发起权限');
    setDraft({ products: [], status: 'draft', approvals: [], events: [], canEdit: true });
    const createdDraft = draft.value;
    await nextTick();
    // Finish the parent drawer's initial focus before opening its child picker.
    await nextTick();
    if (disposed || draft.value !== createdDraft || !editable.value) return;
    productPickerTrigger.value?.focus({ preventScroll: true });
    pickerOpen.value = true;
  } catch (cause) { if (!disposed) error.value = context.formatApiError(cause); }
}
async function open(id, event) {
  if (drawerBusy.value || configLoading.value || pickerBusy.value || (!draft.value && listLoading.value)) return;
  if (event) draftTrigger.value = event.currentTarget;
  const requestId = ++detailSequence;
  detailLoading.value = true; error.value = '';
  try {
    const [result, nextConfig] = await Promise.all([apiGet(path(`flows/${id}/`)), fetchConfig()]);
    if (disposed || requestId !== detailSequence) return;
    config.value = nextConfig; setDraft(result.flow);
  } catch (cause) { if (!disposed && requestId === detailSequence) error.value = context.formatApiError(cause); }
  finally { if (!disposed && requestId === detailSequence) detailLoading.value = false; }
}
function reloadDetail() { const id = draft.value?.id; if (id) guard(() => open(id)); else initialize(); }
function back() {
  if (pickerOpen.value || settingsOpen.value || context.confirmDialog.open) return;
  guard(async () => {
    draft.value = null; error.value = ''; opinion.value = ''; invalidInputs.value = new Set(); conflictEdits.clear();
    await loadList(); await nextTick();
    if (!disposed) {
      const trigger = draftTrigger.value;
      if (trigger?.isConnected && !trigger.disabled) trigger.focus({ preventScroll: true });
      else (draftsOpen.value ? draftsRef.value : queueRef.value)?.focusSearch();
    }
  });
}
function addProducts(products) {
  if (drawerBusy.value || !editable.value) return;
  const ids = new Set(draft.value.products.map(item => item.productId));
  const additions = products.filter(product => !ids.has(product.id)).map(product => itemFromProduct(product, context));
  draft.value.products.push(...additions); pickerOpen.value = false;
}
function changeField(item, change) {
  if (drawerBusy.value || !pricesEditable.value || !item.editableKeys.includes(change.key)) return;
  item.after[change.key] = change.value;
  if (item.sourceChanged) {
    if (!conflictEdits.has(item.productId)) conflictEdits.set(item.productId, new Set());
    conflictEdits.get(item.productId).add(change.key);
  }
  const next = new Set(invalidInputs.value), key = `${item.productId}:${change.key}`;
  change.invalid ? next.add(key) : next.delete(key); invalidInputs.value = next;
}
function changeRemark(item, key, value) {
  if (drawerBusy.value || !((remarkStage.value === 'initiation' && key === 'remark') || (remarkStage.value === 'first' && key === 'a0Remark'))) return;
  item[key] = value;
}
function removeProduct(item) {
  if (drawerBusy.value || !editable.value) return;
  draft.value.products = draft.value.products.filter(row => row.productId !== item.productId);
  invalidInputs.value = new Set([...invalidInputs.value].filter(key => !key.startsWith(`${item.productId}:`)));
  conflictEdits.delete(item.productId);
}
function closePicker() {
  if (pickerBusy.value) return;
  const close = () => { pickerOpen.value = false; pickerDirty.value = false; };
  if (!pickerDirty.value) { close(); return; }
  context.askConfirm({ title: '是否放弃修改', message: '已选择的产品尚未添加到流程，关闭后将清空本次选择。', confirmText: '确认放弃', cancelText: '继续编辑', tone: 'danger', manageFocus: true, action: close });
}
function validateRemarks() {
  for (const item of draft.value.products) for (const [key, label] of [['remark', '价格申请备注'], ['a0Remark', '价格审核备注']]) {
    if (String(item[key] || '').length > 2000) throw new Error(`${item.name}的${label}最多填写2000个字`);
  }
}
function validateProducts() {
  if (!draft.value.products.length) throw new Error('请先选择需要修改的产品');
  if (draft.value.products.some(item => item.sourceChanged && !item.confirmSourceChange)) throw new Error('正式内容已变化，请先逐项核对');
  validateRemarks();
  for (const item of draft.value.products) for (const field of PRICE_CHANGE_FIELDS.filter(item => item.type === 'number')) {
    if (invalidInputs.value.has(`${item.productId}:${field.key}`)) throw new Error(`${item.name}的${field.label}须为有效数字，最多两位小数`);
    const value = flowChanges(item)[field.key];
    if (value !== undefined && value !== '' && (!Number.isFinite(Number(value)) || Math.abs(Number(value)) > 999999999999.99 || Number(value) !== Number(Number(value).toFixed(2)))) throw new Error(`${item.name}的${field.label}须为有效数字，最多两位小数`);
  }
}
function validate() {
  if (!availableStages.value.includes(draft.value.entryStage)) throw new Error('当前账号无权从所选阶段发起，请重新选择');
  validateProducts();
}
async function save() {
  if (drawerBusy.value || !editable.value) return false;
  error.value = '';
  try {
    validate(); busy.value = true;
    const payload = flowPayload(draft.value);
    const result = draft.value.id
      ? (await apiPatch(path(`flows/${draft.value.id}/`), { ...payload, revision: draft.value.revision })).flow
      : (await apiPost(path('flows/'), payload)).flow;
    setDraft(result); return true;
  } catch (cause) { error.value = context.formatApiError(cause); return false; }
  finally { busy.value = false; }
}
async function act(action) {
  if (drawerBusy.value || !draft.value) return;
  error.value = ''; busy.value = true;
  try {
    if (action === 'approve' && approvalEditable.value) validateProducts();
    const includeProducts = action === 'approve' && approvalEditable.value && (reviewPricesDirty.value || reviewRemarksDirty.value);
    const includeRemarks = !includeProducts && ['approve', 'reject'].includes(action) && reviewRemarksDirty.value;
    if (includeRemarks) validateRemarks();
    const data = { action, revision: draft.value.revision, comment: opinion.value,
      ...(includeProducts ? { products: approvalProducts.value } : {}),
      ...(includeRemarks ? { a0Remarks: a0Remarks.value } : {}),
      ...(action === 'submit' ? { settingsRevision: config.value.revision, entryStage: draft.value.entryStage } : {}) };
    setDraft((await apiPost(path(`flows/${draft.value.id}/actions/`), data)).flow);
  } catch (cause) { error.value = context.formatApiError(cause); }
  finally { busy.value = false; }
}
async function submit() {
  if (drawerBusy.value || !editable.value) return;
  if ((!draft.value.id || dirty.value) && !await save()) return;
  busy.value = true;
  try { if (!await readConfig()) return; } catch (cause) { if (!disposed) error.value = context.formatApiError(cause); return; }
  finally { busy.value = false; }
  if (!config.value.members.first.length || !config.value.members.second.length) { error.value = '请先在流程设置中配置价格审核和价格发布人员'; return; }
  const stage = draft.value.entryStage;
  if (!availableStages.value.includes(stage)) { error.value = '当前账号无权从所选阶段发起，请重新选择'; return; }
  const label = CONFIG_STAGES.find(item => item.key === stage)?.label;
  const outcome = stage === 'initiation' ? '提交后进入价格审核，再交给价格发布人员处理。'
    : stage === 'first' ? '提交即完成价格审核，直接进入价格发布，待发布人员确认后生效。'
      : '提交后进入待价格发布，点击“价格发布”后生效。';
  context.askConfirm({ title: '确认提交价格变更', message: `本流程包含 ${draft.value.products.length} 个产品，从${label}发起。价格审核：${config.value.members.first[0].name}；价格发布：${config.value.members.second[0].name}。${outcome}`, confirmText: '确认提交', cancelText: '继续编辑', tone: 'primary', manageFocus: true, action: () => act('submit') });
}
function confirmAction(action) {
  if (drawerBusy.value || !draft.value) return;
  if (action === 'approve' && approvalEditable.value) {
    try { validateProducts(); }
    catch (cause) { error.value = context.formatApiError(cause); return; }
  }
  if (action === 'reject' && !opinion.value.trim()) { error.value = '请填写退回原因'; return; }
  const label = action === 'approve' ? draft.value.status === 'second' ? '通过并发布' : '确认A0价格' : action === 'reject' ? '退回发起人' : '撤回流程';
  context.askConfirm({ title: `确认${label}`, message: action === 'approve' && draft.value.status === 'second' ? `确认将本流程 ${draft.value.products.length} 个产品的变更统一发布到正式档案？` : action === 'reject' || action === 'withdraw' ? `${reviewPricesDirty.value ? '尚未提交的价格修改将被放弃。' : ''}${action === 'withdraw' && reviewRemarksDirty.value ? '尚未提交的价格审核备注将被放弃。' : ''}流程将返回可编辑状态，再次提交后重新审批。` : '确认后将交给价格发布人员处理。', confirmText: label, cancelText: '取消', tone: action === 'reject' ? 'danger' : 'primary', manageFocus: true, action: () => act(action) });
}
async function openSettings() {
  const trigger = document.activeElement;
  guard(async () => {
    settingsTrigger.value = trigger;
    await loadSettings(true);
  });
}
async function loadSettings(opening = false) {
  const requestId = ++configSequence;
  configLoading.value = true; settingsError.value = ''; error.value = '';
  try {
    const nextConfig = await fetchConfig();
    const nextDirectory = nextConfig.canConfigure ? await context.loadPriceWorkflowDirectory() : { employees: [], departments: [], orgRevision: null };
    if (disposed || requestId !== configSequence) return;
    // Keep local selections and both revisions intact until all reads succeed.
    config.value = nextConfig; directory.value = nextDirectory;
    if (opening) settingsOpen.value = true;
    else settingsResetKey.value++;
  } catch (cause) {
    if (!disposed && requestId === configSequence) {
      if (opening) error.value = context.formatApiError(cause);
      else settingsError.value = context.formatApiError(cause);
    }
  } finally { if (!disposed && requestId === configSequence) configLoading.value = false; }
}
function reloadSettings() {
  if (settingsBusy.value) return;
  if (!settingsDirty.value) { void loadSettings(); return; }
  context.askConfirm({ title: '重新加载流程设置', message: '重新加载将放弃尚未保存的人员配置，并读取最新设置。', confirmText: '重新加载', cancelText: '继续编辑', tone: 'danger', manageFocus: true, action: () => loadSettings() });
}
function closeSettings() {
  if (settingsBusy.value) return;
  const close = () => { settingsOpen.value = false; settingsDirty.value = false; };
  if (!settingsDirty.value) { close(); return; }
  context.askConfirm({ title: '是否放弃修改', message: '尚未保存的人员配置将被放弃。', confirmText: '确认放弃', cancelText: '继续编辑', tone: 'danger', manageFocus: true, action: close });
}
async function saveSettings(scopes) {
  if (settingsBusy.value || !config.value.canConfigure) return;
  busy.value = true; settingsError.value = '';
  try {
    const data = { revision: config.value.revision, orgRevision: directory.value.orgRevision, scopes };
    config.value = await apiPut(path('settings/'), data);
    settingsDirty.value = false;
    await loadList();
    settingsOpen.value = false;
  } catch (cause) { settingsError.value = context.formatApiError(cause); }
  finally { busy.value = false; }
}
function recheck(item) {
  if (drawerBusy.value || !editable.value) return;
  context.askConfirm({ title: '确认已核对最新正式内容', message: '请核对下方显示的最新正式值。确认后以最新正式内容为基准，保留本流程已填写的修改值；保存时仍会校验版本。', confirmText: '确认核对', cancelText: '继续核对', tone: 'primary', manageFocus: true,
    action: () => {
      const changes = flowChanges(item);
      for (const key of conflictEdits.get(item.productId) || []) changes[key] = item.after[key];
      item.before = { ...item.current }; item.after = { ...item.current, ...changes };
      item.confirmSourceChange = true; item.sourceChanged = false; conflictEdits.delete(item.productId);
    } });
}
onMounted(initialize);
onBeforeUnmount(() => { disposed = true; detailSequence++; configSequence++; context.setPriceReleaseReviewGuard(false); context.priceModificationInlineSaving.value = false; });
</script>
<template>
  <div class="pc-workspace" :inert="draft || settingsOpen || draftsOpen ? true : undefined" :aria-hidden="draft || settingsOpen || draftsOpen ? 'true' : undefined">
    <header class="pc-toolbar">
      <h2>价格变更流程</h2>
      <div class="pc-toolbar-actions"><button ref="draftsTrigger" class="pc-button" :disabled="busy || queueBusy || loading" @click="openDrafts">草稿箱</button><button class="pc-button" :disabled="busy || queueBusy || loading" @click="openSettings"><Settings :size="16" />流程设置</button><button class="pc-button primary" :disabled="!config.canCreate || queueBusy || loading" @click="requestCreate"><Plus :size="16" />发起流程</button></div>
    </header>
    <p v-if="error && !draft" role="alert" class="pc-error">{{ error }}<button class="pc-link" :disabled="busy || loading" @click="reloadDetail()">重新加载核对</button></p>
    <StageProducts ref="queueRef" :config="config" :refresh-config="readConfig" :disabled="busy || detailLoading || configLoading" :suspended="Boolean(draft) || settingsOpen || pickerOpen" @dirty="queueDirty = $event" @busy="queueBusy = $event" @loading="listLoading = $event" @open-flow="openSource" />
    <PlatformDetailDrawer :open="draftsOpen" labelled-by="price-change-drafts-title" :suspended="Boolean(draft) || draftsOverlay || context.confirmDialog.open" :close-on-backdrop="!draftsBusy" :close-on-escape="!draftsBusy" :restore-focus-prevent-scroll="true" @close="closeDrafts">
      <header class="pc-drawer-header pc-flow-drawer-header"><div class="pc-flow-heading"><h2 id="price-change-drafts-title">草稿箱</h2></div><button class="pc-icon-button" aria-label="关闭草稿箱" :disabled="draftsBusy" @click="closeDrafts"><X :size="20" /></button></header>
      <p v-if="error && !draft" role="alert" class="pc-error">{{ error }}</p>
      <StageProducts v-if="draftsOpen" ref="draftsRef" class="pc-workspace" drafts-only :config="config" :refresh-config="readConfig" :disabled="busy || detailLoading || configLoading" :suspended="Boolean(draft) || pickerOpen" @dirty="draftsDirty = $event" @busy="draftsBusy = $event" @overlay="draftsOverlay = $event" @open-flow="openSource" />
    </PlatformDetailDrawer>
    <PlatformDetailDrawer :open="Boolean(draft)" labelled-by="price-change-flow-title" :suspended="pickerOpen || settingsOpen || context.confirmDialog.open" :close-on-backdrop="!drawerBusy" :close-on-escape="!drawerBusy" :restore-focus-prevent-scroll="true" @close="back">
      <template v-if="draft">
        <header class="pc-drawer-header pc-flow-drawer-header">
          <span class="pc-drawer-icon"><FilePenLine :size="22" /></span>
          <div class="pc-flow-heading"><h2 id="price-change-flow-title">{{ draft.id ? '价格变更详情' : '发起价格变更' }}</h2><span v-if="draft.number" class="pc-muted">{{ draft.number }}</span></div>
          <span class="pc-status" :data-status="draft.status">{{ FLOW_STATUSES[draft.status] }}</span>
          <label v-if="editable" class="pc-entry-stage">
            <span>发起阶段</span>
            <select :value="availableStages.includes(draft.entryStage) ? draft.entryStage : ''" :disabled="drawerBusy || configLoading || !entryStageOptions.length" @change="selectEntryStage($event.target.value)">
              <option v-if="!availableStages.includes(draft.entryStage)" value="" disabled>{{ entryStageOptions.length ? '请选择发起阶段' : '暂无可选阶段' }}</option>
              <option v-for="stage in entryStageOptions" :key="stage.key" :value="stage.key">{{ stage.label }}</option>
            </select>
          </label>
          <button class="pc-icon-button" aria-label="关闭价格变更" :disabled="drawerBusy" @click="back"><X :size="20" /></button>
        </header>
        <div class="pc-flow-content">
          <FlowProgress v-if="!editable" :flow="draft" :config="config" :available-stages="availableStages" :busy="drawerBusy" :initiator-name="loadLoginSession()?.name" />
          <section class="pc-products" aria-labelledby="price-change-products-title">
            <header><h3 id="price-change-products-title">变更产品 <span class="pc-count">{{ draft.products.length }}</span></h3><button v-if="editable" ref="productPickerTrigger" class="pc-button" :disabled="drawerBusy || draft.products.length >= 200" @click="pickerOpen = true"><Plus :size="16" />选择产品</button></header>
            <ProductsTable :items="draft.products" :stage="displayStage" :remark-stage="remarkStage" :editable="pricesEditable" hide-unchanged-prices :removable="editable" :recheckable="editable" :busy="drawerBusy" :invalid-inputs="invalidInputs" @field-change="changeField($event.item, $event.change)" @remark-change="changeRemark($event.item, $event.key, $event.value)" @remove="removeProduct" @recheck="recheck" />
          </section>
          <section v-if="draft.events?.length" class="pc-section"><h3>流程记录</h3><ol class="pc-history"><li v-for="(item, index) in draft.events" :key="index"><span>{{ item.action }}</span><small>{{ item.name || item.userId }} · {{ time(item.at) }}</small><p v-if="item.comment">{{ item.comment }}</p></li></ol></section>
          <section v-if="!sourcePublication && (draft.canApprove || draft.canReject)" class="pc-section"><label class="pc-opinion">审批意见<textarea v-model="opinion" rows="3" maxlength="2000" :disabled="drawerBusy" /></label></section>
        </div>
        <p v-if="error" role="alert" class="pc-error">{{ error }}<button class="pc-link" :disabled="drawerBusy || loading" @click="reloadDetail()">重新加载核对</button></p>
        <footer class="pc-flow-footer"><span v-if="drawerBusy || dirty" class="pc-muted">{{ drawerBusy ? '正在处理…' : '未保存' }}</span><div class="pc-row-actions"><button class="pc-button" :disabled="drawerBusy" @click="back">{{ editable ? '取消' : '关闭' }}</button><button v-if="draft.canWithdraw && !sourcePublication" class="pc-button" :disabled="drawerBusy" @click="confirmAction('withdraw')">撤回流程</button><template v-if="editable"><button class="pc-button" :disabled="drawerBusy || Boolean(draft.id) && !dirty" @click="save">保存草稿</button><button class="pc-button primary" :disabled="drawerBusy || !draft.products.length" @click="submit">提交审批</button></template><template v-if="!sourcePublication && (draft.canApprove || draft.canReject)"><button class="pc-button danger" :disabled="drawerBusy" @click="confirmAction('reject')">退回</button><button v-if="draft.canApprove" class="pc-button primary" :disabled="drawerBusy || draft.products.some(item => item.sourceChanged)" @click="confirmAction('approve')">确认A0价格</button></template></div></footer>
      </template>
    </PlatformDetailDrawer>
    <PriceChangeSettings :open="settingsOpen" :config="config" :directory="directory" :busy="settingsBusy" :reloading="configLoading" :reset-key="settingsResetKey" :suspended="context.confirmDialog.open" :error="settingsError" :return-focus="settingsTrigger" @dirty="settingsDirty = $event" @close="closeSettings" @save="saveSettings" @reload="reloadSettings" />
    <ProductPicker :open="pickerOpen" :excluded="draft?.products.map(item => item.productId) || []" :suspended="context.confirmDialog.open" @dirty="pickerDirty = $event" @busy="pickerBusy = $event" @close="closePicker" @add="addProducts" />
  </div>
</template>
