<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { RefreshCw, X } from '@lucide/vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import { apiGet } from '@/api';
import ContractActions from './CrmWorkbenchContractActions_web.vue';
import { homeTaskCreatedTime } from './crm-home_web.js';
import { loadCrmContract, loadCrmContracts, loadHistoricalContracts, loadOpportunity, updateOpportunityDuplicateReview } from './crm-api_web.js';

const ContractEditor = defineAsyncComponent(() => import('./CrmOpportunityContractList_web.vue'));
const HistoricalContract = defineAsyncComponent(() => import('./CrmHistoricalContract_web.vue'));
const props = defineProps({
  crmPermission: { type: Object, required: true }, approval: Object, createDirect: Boolean, opportunity: Object,
});
const emit = defineEmits(['submitted', 'busy-change', 'dirty-change', 'close', 'opportunity-updated']);
const path = '/api/crm/workbench-contracts';
const queueMode = computed(() => !props.approval && !props.createDirect && !props.opportunity);
const rows = ref([]), total = ref(0), page = ref(1), totalPages = ref(1);
const query = ref(''), searchInput = ref(null), listWindow = ref(null), loading = ref(false), listError = ref(''), legacy = ref(false);
const historicalDrafts = ref([]), historicalDraft = ref(null), historicalLoading = ref(false), historicalError = ref('');
const selected = ref(null), record = ref(null), contract = ref(null), details = ref(null), editor = ref(null);
const opening = ref(false), submitting = ref(false), workflowLoading = ref(false), detailError = ref(''), confirmOpen = ref(false);
const actionDirty = ref(false);
const duplicate = ref(null), duplicateLoading = ref(false), duplicateError = ref('');
const workflow = computed(() => selected.value?.workflow);
const sourceChanged = ref(false);
const historyOpen = ref(false);
const visibleHistory = computed(() => {
  const rows = [...workflow.value?.history || []].reverse();
  return historyOpen.value ? rows : rows.slice(0, 1);
});
const isBoardDirect = computed(() => props.createDirect || Boolean(contract.value?.boardDirect));
const canManage = computed(() => workflow.value?.canManage ?? Boolean(
  props.crmPermission.canManageCrm || contract.value?.canEdit || record.value?.canEdit || props.createDirect,
));
const duplicateUnresolved = computed(() => duplicate.value?.level && duplicate.value.level !== 'none'
  && !duplicate.value.confirmed && duplicate.value.review?.canSave !== true);
const signBlocked = computed(() => isBoardDirect.value && (!duplicate.value || duplicateUnresolved.value)
  ? '请先完成同年度重复商机核对' : '');
const duplicateStatus = computed(() => {
  if (!duplicate.value) return '保存草稿后核对';
  if (duplicate.value.level === 'none') return '未发现同年度重复商机';
  if (!duplicateUnresolved.value) return duplicate.value.level === 'self' ? '本人已确认' : '领导已确认';
  return { pending: '待领导确认', rejected: '领导已驳回', expired: '已过期归档' }[duplicate.value.review?.status]
    || (duplicate.value.level === 'self' ? '待本人确认' : '待提交领导确认');
});
const canReadHistoricalDrafts = computed(() => queueMode.value && props.crmPermission.canRecordHistoricalContracts === true);
const matchingHistoricalDrafts = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  return historicalDrafts.value.filter(({ fields = {} }) => [
    fields.name, fields.customerName, fields.dealerCustomerName, fields.contractNo, fields.contractDetails?.contractNo,
    fields.signingCustomerName, fields.contractDetails?.buyerName, fields.orderType, fields.owner, '历史已签合同补录',
  ].some(value => String(value || '').toLowerCase().includes(keyword))).map(({ requestId, fields = {} }) => ({
    id: `historical:${requestId}`, requestId, name: fields.name || '未命名合同', customerName: fields.customerName,
    dealerCustomerName: fields.dealerCustomerName, orderType: fields.orderType, owner: fields.owner,
    contractNo: fields.contractDetails?.contractNo || fields.contractNo, amount: fields.ourAmount, workflowStatus: '补录草稿',
  }));
});
const displayedRows = computed(() => [...matchingHistoricalDrafts.value, ...rows.value]);
const workflowLabels = {
  draft: '已存草稿', pending: '待审核', approved: '审核通过',
  signed: '已签订', voidPending: '作废待审核', void: '已作废',
};
const actionLabels = {
  save: '保存合同草稿', submit: '提交审核', approve: '审核通过', reject: '驳回合同', sign: '合同签订完成',
  voidRequest: '合同作废', voidApprove: '批准作废', voidReject: '驳回作废',
  preorder: '预订单申请', preorderApprove: '批准预订单', preorderReject: '驳回预订单',
};
const allowedApprovalActions = computed(() => {
  if (!props.approval?.canReview) return [];
  const { requestId, submitAction, approveAction, rejectAction } = props.approval.target;
  const submission = workflow.value?.history?.findLast(entry => entry.action === submitAction);
  return submission && String(submission.id) === String(requestId) ? [approveAction, rejectAction] : [];
});
let listToken = 0, historicalToken = 0, detailToken = 0, searchTimer, refreshTimer, nextSelection, opener;
let loadFailedPage = 1;
const formatter = new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' });
const money = value => value == null || value === '' ? '' : formatter.format(Number(value));
const isBusy = () => opening.value || submitting.value || workflowLoading.value || duplicateLoading.value || Boolean(editor.value?.isBusy?.());
const hasPendingChanges = () => actionDirty.value || Boolean(editor.value?.hasPendingChanges?.());

async function load(target = 1) {
  const token = ++listToken;
  loading.value = true;
  listError.value = '';
  const params = { page: target, pageSize: 20, q: query.value.trim() };
  try {
    let data;
    try {
      data = await apiGet(path, params);
      if (token === listToken) legacy.value = false;
    } catch (cause) {
      if (cause?.status !== 404) throw cause;
      data = await loadCrmContracts({ ...params, status: '待审核' });
      data.items = data.items.map(row => ({ ...row, contractId: row.id, amount: row.contractAmount }));
      if (token === listToken) legacy.value = true;
    }
    if (token !== listToken) return;
    if (!Array.isArray(data?.items) || !Number.isInteger(data.totalPages) || data.totalPages < 1) {
      throw new Error('待签列表返回的数据不完整');
    }
    if (target === 1) {
      rows.value = data.items;
    } else if (data.page === target) {
      const loaded = new Set(rows.value.map(row => row.id));
      rows.value = [...rows.value, ...data.items.filter(row => !loaded.has(row.id))];
    }
    total.value = data.total;
    page.value = data.page;
    totalPages.value = data.totalPages;
  } catch (cause) {
    if (token === listToken) {
      loadFailedPage = target;
      if (cause?.status === 401 || cause?.status === 403) rows.value = [];
      listError.value = cause?.message || '待签列表读取失败';
    }
  } finally {
    if (token === listToken) loading.value = false;
  }
}
function loadMore(event) {
  if (loading.value || searchTimer || listError.value || page.value >= totalPages.value) return;
  const list = event.currentTarget;
  if (list.scrollHeight - list.scrollTop - list.clientHeight <= 48) void load(page.value + 1);
}
async function refresh() {
  const active = selected.value;
  await Promise.all([load(), loadHistoricalDrafts()]);
  if (!active || selected.value !== active || hasPendingChanges() || isBusy()) return;
  const present = active.requestId
    ? historicalError.value || historicalDrafts.value.some(draft => draft.requestId === active.requestId)
    : listError.value || query.value.trim() || totalPages.value > 1 || rows.value.some(row =>
      active.contractId ? row.contractId === active.contractId : row.opportunityId === active.opportunityId);
  if (!present) {
    closeEditor();
    detailError.value = '所选合同已离开待签阶段或不在当前权限范围内。';
  }
}
function scheduleRefresh() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(() => {
    if (isBusy() || hasPendingChanges() || page.value > 1 || searchTimer) return;
    void refresh();
  }, 180);
}
async function loadHistoricalDrafts() {
  const token = ++historicalToken;
  historicalError.value = '';
  if (!canReadHistoricalDrafts.value) {
    historicalDrafts.value = [];
    historicalLoading.value = false;
    return;
  }
  historicalLoading.value = true;
  try {
    const response = await loadHistoricalContracts();
    if (token === historicalToken) historicalDrafts.value = response.drafts || [];
  } catch (cause) {
    if (token !== historicalToken) return;
    if (cause?.status === 403 || cause?.status === 404) historicalDrafts.value = [];
    if (cause?.status !== 404) historicalError.value = cause?.message || '历史合同草稿读取失败';
  } finally {
    if (token === historicalToken) historicalLoading.value = false;
  }
}
function search() {
  clearTimeout(searchTimer);
  ++listToken;
  searchTimer = setTimeout(() => {
    searchTimer = undefined;
    resetSearch();
  }, 180);
}
function clearSearch() {
  clearTimeout(searchTimer);
  searchTimer = undefined;
  query.value = '';
  searchInput.value?.focus();
  resetSearch();
}
function resetSearch() {
  rows.value = [];
  totalPages.value = 1;
  if (listWindow.value) listWindow.value.scrollTop = 0;
  void load();
}
async function open(row) {
  const token = ++detailToken;
  selected.value = row;
  duplicate.value = null;
  sourceChanged.value = false;
  historyOpen.value = false;
  duplicateError.value = '';
  contract.value = null;
  record.value = null;
  historicalDraft.value = null;
  opening.value = true;
  detailError.value = '';
  try {
    if (row.requestId) {
      const response = await loadHistoricalContracts({ requestId: row.requestId });
      if (token !== detailToken) return;
      if (!response.draft) {
        removeHistoricalDraft(row.requestId);
        throw new Error('历史合同草稿已归档或不存在');
      }
      historicalDraft.value = response.draft;
      historicalDraftChanged(response.draft);
      return;
    }
    const [nextContract, nextOpportunity, nextWorkflow] = await Promise.all([
      row.contractId ? loadCrmContract(row.contractId) : null,
      row.opportunityId ? loadOpportunity(row.opportunityId) : null,
      row.contractId && !legacy.value ? apiGet(`${path}/${encodeURIComponent(row.contractId)}`) : null,
    ]);
    if (token !== detailToken) return;
    if (row.contractId && !nextContract?.id || row.opportunityId && !nextOpportunity?.item?.id) throw new Error('合同不存在或无权查看');
    contract.value = nextContract;
    record.value = nextOpportunity?.item || null;
    if (nextWorkflow?.workflow) {
      selected.value = { ...row, ...nextWorkflow.item, workflow: nextWorkflow.workflow };
      duplicate.value = nextWorkflow.duplicate || null;
      sourceChanged.value = nextWorkflow.sourceChanged === true;
    }
    if (details.value) details.value.scrollTop = 0;
  } catch (cause) {
    if (token === detailToken) detailError.value = cause?.status === 404
      ? '所选合同已离开待签阶段或不在当前权限范围内。' : cause?.message || '合同草稿读取失败';
  } finally {
    if (token === detailToken) opening.value = false;
  }
}
function select(row, event) {
  if (isBusy() || selected.value?.id === row.id && !detailError.value) return;
  const trigger = event.currentTarget;
  if (hasPendingChanges()) { nextSelection = { row, trigger }; confirmOpen.value = true; return; }
  opener = trigger;
  void open(row);
}
function discardAndSelect() {
  const { row, trigger } = nextSelection;
  confirmOpen.value = false;
  opener = trigger;
  void open(row);
  nextSelection = null;
}
function closeEditor() {
  selected.value = record.value = contract.value = historicalDraft.value = null;
  detailError.value = '';
  duplicate.value = null;
  sourceChanged.value = false;
  if (!queueMode.value) emit('close');
  else {
    const trigger = opener;
    opener = null;
    nextTick(() => (trigger?.isConnected ? trigger : searchInput.value)?.focus({ preventScroll: true }));
  }
}
function historicalDraftChanged(draft) {
  historicalDrafts.value = [draft, ...historicalDrafts.value.filter(row => row.requestId !== draft.requestId)];
}
function removeHistoricalDraft(requestId) {
  historicalDrafts.value = historicalDrafts.value.filter(row => row.requestId !== requestId);
}
function finishHistoricalContract() {
  removeHistoricalDraft(historicalDraft.value?.requestId);
  closeEditor();
  emit('submitted');
  void refresh();
}
async function reloadWorkflow() {
  const selection = selected.value;
  const id = contract.value?.id;
  if (!selection || !id || workflowLoading.value) return;
  workflowLoading.value = true;
  detailError.value = '';
  try {
    const next = await apiGet(`${path}/${encodeURIComponent(id)}`);
    if (selected.value === selection) {
      selected.value = { ...selection, ...next.item, workflow: next.workflow };
      duplicate.value = next.duplicate || null;
      sourceChanged.value = next.sourceChanged === true;
    }
  } catch (cause) {
    if (selected.value === selection) detailError.value = cause?.message || '合同状态读取失败';
  } finally {
    workflowLoading.value = false;
  }
}
async function saved(item) {
  contract.value = item;
  selected.value = { ...selected.value, contractId: item.id, workflow: undefined };
  duplicate.value = null;
  if (!legacy.value) await reloadWorkflow();
  if (queueMode.value) void load();
}
async function checkDuplicate(action) {
  const id = contract.value?.id;
  if (!id || duplicateLoading.value || props.approval && action) return;
  duplicateError.value = '';
  duplicateLoading.value = true;
  try {
    if (action) {
      const { draftId, revision, signature } = duplicate.value;
      await updateOpportunityDuplicateReview({ action, draftId, revision, ...(action === 'confirm' ? { signature } : {}) });
    }
    const next = await apiGet(`${path}/${encodeURIComponent(id)}`);
    if (contract.value?.id === id) {
      selected.value = { ...selected.value, ...next.item, workflow: next.workflow };
      duplicate.value = next.duplicate || null;
      sourceChanged.value = next.sourceChanged === true;
    }
    if (action) emit('submitted');
  } catch (cause) {
    duplicateError.value = cause?.message || '重复商机核对失败';
  } finally {
    duplicateLoading.value = false;
  }
}
function changed(next, action) {
  if (action === 'sign' && next.opportunity) emit('opportunity-updated', next.opportunity);
  if (!props.approval && ['sign', 'voidApprove'].includes(action)) closeEditor();
  else {
    contract.value = next.contract || { ...contract.value, updatedAt: next.revision || contract.value.updatedAt };
    record.value = next.opportunity || record.value;
    selected.value = { ...selected.value, workflow: next.workflow };
    if (next.duplicate) duplicate.value = next.duplicate;
    sourceChanged.value = next.sourceChanged === true;
  }
  emit('submitted');
  if (queueMode.value) void load();
}
async function prepareDirect() {
  opening.value = true;
  detailError.value = '';
  try {
    const result = await apiGet(path, { capability: 'board-direct' });
    if (result.canCreateDirectContract !== true) throw new Error('当前环境尚未开放看板新增合同');
    selected.value = { id: 'direct' };
  } catch (cause) {
    detailError.value = cause?.status === 404 ? '当前环境尚未开放看板新增合同' : cause?.message || '合同表单加载失败';
  } finally {
    opening.value = false;
  }
}
async function prepareBoundOpportunity() {
  const opportunityId = String(props.opportunity?.id ?? '');
  if (!opportunityId) {
    detailError.value = '无法识别所选待签商机';
    return;
  }
  const token = ++detailToken;
  opening.value = true;
  detailError.value = '';
  try {
    const result = await loadCrmContracts({ opportunityId, status: '待审核', pageSize: 1 });
    if (token !== detailToken) return;
    const contractId = result.items.find(item => String(item.opportunityId) === opportunityId)?.id;
    await open({ id: contractId || opportunityId, contractId, opportunityId });
  } catch (cause) {
    if (token === detailToken) detailError.value = cause?.message || '待签合同读取失败';
  } finally {
    if (token === detailToken) opening.value = false;
  }
}
onMounted(() => {
  if (props.createDirect) { void prepareDirect(); return; }
  if (props.opportunity) { void prepareBoundOpportunity(); return; }
  if (queueMode.value) {
    void load(1);
    window.addEventListener('focus', scheduleRefresh);
    return;
  }
  const { contractId, opportunityId } = props.approval.target;
  void open({ id: contractId, contractId, opportunityId });
});
watch(submitting, value => emit('busy-change', value), { flush: 'sync' });
watch(actionDirty, value => emit('dirty-change', value), { flush: 'sync' });
watch(canReadHistoricalDrafts, enabled => {
  if (!enabled && selected.value?.requestId) {
    detailToken++;
    opening.value = false;
    closeEditor();
  }
  void loadHistoricalDrafts();
}, { immediate: true });
onBeforeUnmount(() => {
  listToken++;
  historicalToken++;
  detailToken++;
  clearTimeout(searchTimer);
  clearTimeout(refreshTimer);
  window.removeEventListener('focus', scheduleRefresh);
  emit('busy-change', false);
  emit('dirty-change', false);
});
defineExpose({ isBusy, hasPendingChanges, discardConfirmOpen: computed(() => Boolean(editor.value?.discardConfirmOpen)) });
</script>

<template>
  <section class="workbench-contracts" :class="{ 'is-queue': queueMode }" aria-label="合同管理" :aria-busy="loading || opening">
    <header v-if="queueMode" class="workbench-contract-toolbar">
      <h2>待签合同</h2><span aria-live="polite">{{ total + matchingHistoricalDrafts.length }}条</span>
      <div class="workbench-contract-search">
        <input ref="searchInput" v-model="query" type="search" aria-label="搜索待签合同" placeholder="搜索待签合同" @input="search" />
        <button v-if="query" type="button" aria-label="清除搜索" @click="clearSearch"><X :size="13" aria-hidden="true" /></button>
      </div>
      <button type="button" :disabled="loading || historicalLoading || isBusy()" aria-label="刷新待签列表" title="刷新待签列表" @click="refresh"><RefreshCw :size="14" aria-hidden="true" /></button>
    </header>
    <div v-if="queueMode" ref="listWindow" class="workbench-contract-list" tabindex="0" role="region" aria-label="待签合同列表"
      :aria-busy="loading || historicalLoading" @scroll.passive="loadMore">
      <p v-if="listError && loadFailedPage === 1" class="workbench-contract-error" role="alert">{{ listError }} <button type="button" @click="load()">重试</button></p>
      <p v-if="historicalError" class="workbench-contract-error" role="alert">{{ historicalError }} <button type="button" @click="loadHistoricalDrafts">重试历史草稿</button></p>
      <ul v-if="displayedRows.length" aria-label="合同清单">
        <li v-for="row in displayedRows" :key="row.id">
          <button type="button" :aria-pressed="selected?.id === row.id" :disabled="isBusy()" @click="select(row, $event)">
            <span><strong>{{ row.name || row.opportunityName || row.contractNo || '合同详情' }}</strong>
              <small>{{ [row.requestId ? '历史已签合同补录' : row.contractSource === '直接新增' ? '直接合同' : '', row.owner, row.customerName, row.dealerCustomerName && `经销商 ${row.dealerCustomerName}`, row.orderType].filter(Boolean).join(' · ') }}</small></span>
            <span class="workbench-contract-amount"><strong>{{ money(row.amount) }}</strong><small v-if="row.contractId || row.requestId">{{ workflowLabels[row.workflow?.status] || row.workflowStatus }}</small></span>
          </button>
        </li>
      </ul>
      <p v-else-if="!listError" role="status">{{ loading || historicalLoading ? '正在读取待签合同…' : query.trim() ? '没有匹配的待签合同' : '当前权限范围内暂无待签合同' }}</p>
      <p v-if="listError && loadFailedPage > 1" class="workbench-contract-error" role="alert">{{ listError }} <button type="button" @click="load(loadFailedPage)">重试</button></p>
      <p v-else-if="loading && displayedRows.length" role="status">正在读取待签合同…</p>
    </div>
    <div ref="details" class="workbench-contract-detail" :aria-busy="opening || submitting">
      <p v-if="detailError" class="workbench-contract-error" role="alert">{{ detailError }}
        <button v-if="createDirect && !selected" type="button" @click="prepareDirect">重试</button>
        <button v-else-if="opportunity && !selected" type="button" @click="prepareBoundOpportunity">重试</button>
        <button v-else-if="contract && !workflow && !legacy" type="button" @click="reloadWorkflow">重试</button>
        <button v-else-if="selected && !contract && !record" type="button" @click="open(selected)">重试</button></p>
      <p v-if="opening" role="status">正在读取合同模板…</p>
      <HistoricalContract v-else-if="historicalDraft && canReadHistoricalDrafts" ref="editor" workbench
        :existing-draft="historicalDraft" :can-save="canReadHistoricalDrafts"
        @close="closeEditor" @saved="finishHistoricalContract" @draft-changed="historicalDraftChanged" />
      <ContractEditor v-else-if="selected && (contract || record || createDirect)" ref="editor" embedded :create-direct="createDirect"
        :initial-contract="contract" :record="record || undefined" :crm-permission="crmPermission"
        :workbench-status="workflowLabels[workflow?.status] || (contract?.canEdit === false ? '只读' : '')"
        :can-manage-workbench="canManage"
        :read-only="Boolean(approval || workflow && workflow.status !== 'draft')" :submitting="submitting || workflowLoading || duplicateLoading"
        @close="closeEditor" @saved="saved">
        <template #workbench-context="{ dirty, busy }">
          <p v-if="sourceChanged" class="workbench-contract-source-note" role="status">{{ workflow?.status === 'draft'
            ? '商机资料在草稿保存后有更新，请核对客户、产品及金额。'
            : '已提交的合同或商机资料有更新，请退回草稿后核对。' }}</p>
          <section v-if="isBoardDirect && (!workflow || ['draft', 'pending', 'approved'].includes(workflow.status))" class="workbench-duplicate" :class="{ 'is-unresolved': duplicateUnresolved }" aria-label="同年度重复商机" :aria-busy="duplicateLoading">
            <div>
              <strong>同年度重复商机</strong><span>{{ duplicate?.periodLabel }}</span><span role="status">{{ duplicateStatus }}</span>
              <span v-if="duplicate?.deadlineAt">确认截止 {{ homeTaskCreatedTime(duplicate.deadlineAt) }}</span>
              <button type="button" :disabled="!contract || busy || duplicateLoading" aria-label="刷新重复商机信息" @click="checkDuplicate()"><RefreshCw :size="13" aria-hidden="true" /></button>
              <button v-if="!approval && duplicateUnresolved && duplicate?.level === 'self' && duplicate.canConfirm" type="button"
                :disabled="dirty || busy || duplicateLoading" @click="checkDuplicate('confirm')">确认同年度重复</button>
              <button v-if="!approval && duplicateUnresolved && duplicate?.level === 'cross' && duplicate.canConfirm" type="button"
                :disabled="dirty || busy || duplicateLoading || !duplicate.review?.canSubmit" @click="checkDuplicate('submit')">{{ duplicate.review?.status === 'rejected' ? '重新提交领导确认' : '提交领导确认' }}</button>
            </div>
            <ul v-if="duplicate?.matches?.length"><li v-for="(match, index) in duplicate.matches" :key="match.id || index">{{ [match.name, match.ownerName, match.stage, match.period].filter(Boolean).join(' · ') }}</li></ul>
            <p v-if="dirty && duplicate" role="status">请先保存草稿后确认重复信息</p>
            <p v-if="duplicateError" role="alert" class="workbench-contract-error">{{ duplicateError }}</p>
          </section>
        </template>
        <template #workbench-actions="{ dirty, busy, saving, editable, canEdit, risk, output, save, cancel, edit }">
          <div class="workbench-contract-actions" role="group" aria-label="合同操作">
            <ContractActions :contract-id="contract?.id || ''" :revision="contract?.updatedAt || ''"
              :source-revision="record?.updatedAt || ''" :workflow="workflow"
              :sign-blocked="signBlocked" :source-changed="sourceChanged" :dirty="dirty"
              :approval-actions="approval ? allowedApprovalActions : null" :disabled="busy || duplicateLoading"
              @changed="changed" @busy-change="submitting = $event" @dirty-change="actionDirty = $event">
              <template #start>
                <button type="button" class="workbench-editor-action" @click="risk()">风险项校验</button>
                <button v-if="!approval" type="button" class="workbench-editor-action" :disabled="!editable || busy" @click="save()">{{ saving ? '正在保存…' : '保存合同草稿' }}</button>
              </template>
              <template #output>
                <button type="button" class="workbench-editor-action" :disabled="busy" @click="output('preview')">合同预览</button>
                <button type="button" class="workbench-editor-action" :disabled="busy" @click="output('export')">合同导出</button>
              </template>
              <template #end>
                <button v-if="editable" type="button" class="workbench-editor-action" :disabled="busy" @click="cancel()">取消</button>
                <button v-else-if="canEdit" type="button" class="workbench-editor-action" :disabled="busy" @click="edit()">编辑合同</button>
              </template>
            </ContractActions>
          </div>
        </template>
      </ContractEditor>
      <p v-else-if="!detailError" role="status">选择一条待签合同，查看合同模板。</p>
      <section v-if="canManage && (contract || record || createDirect && selected)" class="workbench-contract-history" aria-label="合同修改记录">
        <header><h4>合同修改记录</h4><small>{{ workflow?.history?.length || 0 }} 条记录</small>
          <button v-if="workflow?.history?.length" type="button" class="workbench-editor-action" :aria-expanded="historyOpen"
            :aria-label="historyOpen ? '收起合同修改记录' : '展开合同修改记录'" @click="historyOpen = !historyOpen">{{ historyOpen ? '收起' : '展开' }}</button>
        </header>
        <ol v-if="visibleHistory.length">
          <li v-for="entry in visibleHistory" :key="entry.id">
            <strong>{{ actionLabels[entry.action] || entry.action }}</strong>
            <span>{{ [entry.actorName, entry.at && homeTaskCreatedTime(entry.at)].filter(Boolean).join(' · ') }}</span>
            <p v-if="entry.reason">{{ entry.reason }}</p>
          </li>
        </ol>
        <p v-else>暂无合同修改记录。</p>
      </section>
    </div>
    <PlatformUnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen = false; nextSelection = null" @confirm="discardAndSelect" />
  </section>
</template>

<style scoped>
.workbench-contracts { min-width:0; color:#1f2937; font-size:12px; }
.workbench-contracts.is-queue { display:flex; flex-direction:column; height:100%; min-height:0; overflow:hidden; }
.workbench-contract-toolbar { display:flex; flex:none; align-items:center; gap:6px; padding:8px; border-bottom:1px solid var(--mj-border,#e2e8f0); white-space:nowrap; overflow-x:auto; }
.workbench-contract-toolbar h2 { font-size:13px; font-weight:600; white-space:nowrap; }
.workbench-contract-toolbar > span,.workbench-contract-list small { color:var(--mj-muted,#64748b); font-size:11px; }
.workbench-contract-toolbar > button { min-height:26px; border:1px solid var(--mj-border,#e2e8f0); border-radius:4px; padding:0 6px; background:white; }
.workbench-contract-toolbar > button { flex:none; }
.workbench-contract-search { position:relative; min-width:100px; flex:1; margin-left:auto; max-width:240px; }
.workbench-contract-search input { width:100%; height:28px; padding:3px 26px 3px 7px; border:1px solid #cbd5e1; border-radius:4px; background:white; }
.workbench-contract-search input::-webkit-search-cancel-button { appearance:none; }
.workbench-contract-search button { position:absolute; inset:2px 2px auto auto; display:grid; place-items:center; width:24px; height:24px; border-radius:3px; color:#64748b; }
.workbench-contract-search button:hover { background:#edf3f9; }
.workbench-contract-list { flex:0 1 auto; min-height:54px; max-height:clamp(112px,25vh,220px); overflow:auto; border-bottom:1px solid #dbe4ef; scrollbar-gutter:stable; }
.workbench-contract-list > p { padding:6px 9px; }
.workbench-contract-list ul { margin:0; padding:0; list-style:none; }
.workbench-contract-list li + li { border-top:1px solid #ebeff4; }
.workbench-contract-list li button { display:flex; align-items:center; width:100%; min-width:0; min-height:43px; justify-content:space-between; gap:8px; padding:5px 9px; border-left:3px solid transparent; background:white; text-align:left; }
.workbench-contract-list li button:hover { background:#f5f8fc; }
.workbench-contract-list li button[aria-pressed="true"] { border-left-color:#078572; background:#e9f7f3; }
.workbench-contract-list li span { display:grid; min-width:0; }
.workbench-contract-amount { flex:none; text-align:right; white-space:nowrap; font-variant-numeric:tabular-nums; }
.workbench-contract-list li :is(strong,small) { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.workbench-contract-list button:disabled { opacity:.45; }
.is-queue > .workbench-contract-detail { flex:1; min-height:0; min-width:0; overflow:auto; scrollbar-gutter:stable; }
.workbench-contract-detail > p { padding:8px; color:var(--mj-muted,#64748b); }
.workbench-contracts .workbench-contract-error { color:var(--mj-danger,#dc2626); }
.workbench-contract-actions { display:flex; flex-wrap:wrap; align-items:center; gap:4px 5px; }
.workbench-editor-action { min-height:28px; padding:4px 7px; border:1px solid #dbe4ef; border-radius:4px; background:#fff; color:#174aa7; white-space:nowrap; }
.workbench-editor-action:disabled { opacity:.52; }
.workbench-contract-source-note { margin:0; padding:6px 9px; color:#854e08; background:#fff4df; }
.workbench-contract-history { margin:0 8px; padding:7px 9px; border-top:1px solid #dbe4ef; overflow-wrap:anywhere; }
.workbench-contract-history :is(header,li) { display:flex; align-items:center; flex-wrap:wrap; gap:3px 8px; }
.workbench-contract-history h4 { font-weight:600; }
.workbench-contract-history button { margin-inline-start:auto; }
.workbench-contract-history ol { display:grid; gap:4px; padding:5px 0 0; list-style:none; }
.workbench-contract-history li { padding:5px 7px; border:1px solid #dbe4ef; border-radius:4px; background:white; }
.workbench-contract-history :is(small,li > span) { color:#52677f; }
.workbench-contract-history li p { flex-basis:100%; white-space:pre-wrap; }
.workbench-duplicate { padding:6px 9px; border-bottom:1px solid #dbe4ef; background:#f5f8f7; }
.workbench-duplicate.is-unresolved { background:#fff1f0; }
.workbench-duplicate [role="status"] { color:#116345; }
.workbench-duplicate.is-unresolved [role="status"] { color:#a83324; }
.workbench-duplicate > div { display:flex; flex-wrap:wrap; align-items:center; gap:6px; }
.workbench-duplicate button { padding:3px 6px; border:1px solid #cbd5e1; border-radius:4px; }
.workbench-duplicate button:disabled { opacity:.5; }
.workbench-duplicate ul { margin-top:4px; padding-left:16px; max-height:120px; overflow:auto; }
</style>
