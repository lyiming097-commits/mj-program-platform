<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { apiGet, apiPut } from '@/api';
import ContractRegisterEditor from '@/components/contracts/ContractRegisterEditor.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { chinaDate } from '@/components/opportunities/opportunityDisplay';
import { statusLabel, orderEffects } from '@/components/contracts/contractRegisterFields';
import { useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';

const props = defineProps({ order: { type: Object, required: true }, view: { type: String, default: 'summary' }, suspended: Boolean, externalActions: Boolean });
const emit = defineEmits(['changed', 'blocked']);
const item = ref(null), loading = ref(false), busy = ref(false), error = ref(''), notice = ref('');
const editor = ref(null), editorActive = ref(false), production = ref('pending');
const candidates = ref([]), candidateId = ref(''), searching = ref(false), searchError = ref('');
const confirm = ref(null), reason = ref('');
let sequence = 0, searchSequence = 0, searchTimer, returnTarget;
const productionOptions = [{ value: 'pending', label: '未开始' }, { value: 'preparing', label: '准备中' }, { value: 'producing', label: '生产中' }, { value: 'completed', label: '已完成' }, { value: 'not_required', label: '无需生产' }];
const dirty = computed(() => Boolean(item.value && production.value !== item.value.productionStatus));
const blocked = computed(() => busy.value || editorActive.value || Boolean(confirm.value) || dirty.value);
const editable = computed(() => item.value?.canManage && !['completed', 'cancelled'].includes(item.value.lifecycle));
const contractsEditable = computed(() => Boolean(!['completed', 'cancelled'].includes(props.order.orderLifecycle)
  && (props.order.canEditOrderContracts ?? (editable.value && props.order.canEdit))));
const money = value => Number(value || 0).toLocaleString('zh-CN', { style: 'currency', currency: 'CNY' });
const business = computed(() => item.value?.business || {});
const source = computed(() => item.value?.opportunityId ? { id: item.value.opportunityId, name: item.value.opportunityName } : null);
useUnsavedChangesGuard(() => blocked.value);
watch(blocked, value => emit('blocked', value));
watch(editorActive, async active => { if (!active && returnTarget?.isConnected) { await nextTick(); returnTarget.focus(); } });
async function load() {
  const current = ++sequence;
  loading.value = true; error.value = '';
  try {
    const result = await apiGet(`/api/production-order-new/sales-orders/${props.order.id}/execution`);
    if (current !== sequence) return;
    item.value = result.item; production.value = result.item.productionStatus;
  } catch (failure) { if (current === sequence) error.value = failure.status === 404 ? '订单履约功能尚未发布，暂不能办理。' : failure.message; }
  finally { if (current === sequence) loading.value = false; }
}
async function perform(action) {
  if (busy.value || props.suspended) return;
  const current = sequence;
  busy.value = true; error.value = ''; notice.value = '';
  try {
    const result = await action();
    if (current !== sequence) return false;
    confirm.value = null; reason.value = '';
    if (result.item?.lifecycle) { item.value = result.item; production.value = result.item.productionStatus; }
    else await load();
    emit('changed');
    if (!error.value) notice.value = '已保存';
    return true;
  } catch (failure) { if (current === sequence) error.value = failure.message || '操作失败，请重试'; return false; }
  finally { busy.value = false; }
}
function update(action) {
  return perform(() => apiPut(`/api/production-order-new/sales-orders/${props.order.id}/execution`, { action, productionStatus: production.value, reason: reason.value, updatedAt: item.value.updatedAt }));
}
const canSaveProduction = computed(() => editable.value && dirty.value && !busy.value && !loading.value && !props.suspended);
function saveProduction() {
  if (!canSaveProduction.value) return false;
  return update('production');
}
defineExpose({ canSaveProduction, saveProduction, saving: busy });
function openContract(event, contract = null) {
  if (props.suspended || busy.value || (!contract && !contractsEditable.value)) return;
  returnTarget = event.currentTarget;
  if (contract) editor.value.open(contract, source.value);
  else editor.value.create(source.value, item.value);
}
function search(value = '') {
  clearTimeout(searchTimer); const current = ++searchSequence;
  searching.value = true; searchError.value = '';
  searchTimer = setTimeout(async () => {
    try {
      const result = await apiGet(`/api/production-order-new/contract-register?unboundOrder=1&editable=1&q=${encodeURIComponent(value)}`);
      if (current === searchSequence) candidates.value = result.items.filter(row => !row.orderId && (!row.opportunityId || row.opportunityId === item.value?.opportunityId));
    } catch (failure) { if (current === searchSequence) searchError.value = failure.message; }
    finally { if (current === searchSequence) searching.value = false; }
  }, 200);
}
async function bind() {
  if (!contractsEditable.value || props.suspended || busy.value) return;
  const contract = candidates.value.find(row => row.id === candidateId.value);
  if (!contract) return;
  const success = await perform(() => apiPut(`/api/production-order-new/contract-register/${contract.id}/order`, { orderId: props.order.id, updatedAt: contract.updatedAt }));
  if (success) { candidateId.value = ''; candidates.value = []; }
}
function confirmAction() {
  if (confirm.value?.contract) {
    if (!contractsEditable.value) return;
    const contract = confirm.value.contract;
    perform(() => apiPut(`/api/production-order-new/contract-register/${contract.id}/order`, { orderId: '', updatedAt: contract.updatedAt }));
  } else update(confirm.value.action);
}
const confirmTitle = computed(() => confirm.value?.contract ? '解除订单合同关联' : ({ confirm: '确认正式订单', complete: '确认结单', cancel: '取消订单', reopen: '重新打开订单' }[confirm.value?.action] || '确认操作'));
watch(() => props.order.id, () => { item.value = null; confirm.value = null; notice.value = ''; candidateId.value = ''; load(); }, { immediate: true });
watch(() => props.order.updatedAt, () => { if (!blocked.value && item.value) load(); });
onBeforeUnmount(() => { ++sequence; ++searchSequence; clearTimeout(searchTimer); emit('blocked', false); });
</script>

<template>
  <section class="order-execution-panel space-y-4" aria-label="订单履约与合同" :aria-busy="loading || busy">
    <p v-if="loading && !item" role="status">正在读取订单履约信息…</p>
    <p v-if="error" role="alert" class="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">{{ error }}<button type="button" class="ml-3 underline" :disabled="blocked || suspended" @click="load">重新读取</button></p>
    <p v-if="notice && !externalActions" role="status" class="text-sm text-blue-700">{{ notice }}</p>
    <template v-if="item">
      <div class="rounded-lg border border-slate-200 bg-white p-4">
        <div class="flex items-center justify-between gap-3"><div><h3 class="font-semibold text-slate-900">{{ item.orderNumber }} · {{ item.lifecycleLabel }}</h3><p class="mt-1 text-xs text-slate-500">合同、生产、发货、开票、收款分别记录；归档与结单独立。</p></div><button type="button" class="secondary-button" :disabled="blocked || suspended" @click="load">刷新</button></div>
        <div class="mt-4 grid grid-cols-4 gap-3 text-sm" aria-label="并行业务进度">
          <div><span class="text-xs text-slate-500">有效订单金额</span><p class="mt-1 font-medium">{{ money(business.contractAmount) }}</p></div>
          <div><span class="text-xs text-slate-500">发货数量</span><p class="mt-1 font-medium">{{ business.shippedProductQuantity }} / {{ business.totalProductQuantity }}</p></div>
          <div><span class="text-xs text-slate-500">实际开票</span><p class="mt-1 font-medium">{{ money(business.invoiceCompletedAmount) }}</p><p class="text-xs text-slate-500">申请中 {{ money(business.invoicePendingAmount) }}</p></div>
          <div><span class="text-xs text-slate-500">实际收款</span><p class="mt-1 font-medium">{{ money(business.paymentCompletedAmount) }}</p></div>
        </div>
        <div v-if="item.canManage" class="mt-4 flex flex-wrap items-center gap-2">
          <button v-if="item.lifecycle === 'preorder'" type="button" class="primary-button" :disabled="blocked || suspended" @click="confirm = { action: 'confirm' }">确认正式订单</button>
          <button v-if="item.lifecycle === 'confirmed'" type="button" class="primary-button" :disabled="blocked || suspended || item.completionBlockers.length > 0" @click="confirm = { action: 'complete' }">结单</button>
          <button v-if="item.lifecycle === 'preorder'" type="button" class="secondary-button" :disabled="blocked || suspended" @click="confirm = { action: 'cancel' }">取消订单</button>
          <button v-if="['completed', 'cancelled'].includes(item.lifecycle)" type="button" class="secondary-button" :disabled="blocked || suspended" @click="confirm = { action: 'reopen' }">重新打开订单</button>
        </div>
        <p v-if="item.lifecycle === 'confirmed' && item.completionBlockers.length" class="mt-2 text-xs leading-5 text-slate-500">结单待办：{{ item.completionBlockers.join('；') }}。</p>
        <label v-if="confirm && ['cancel', 'reopen'].includes(confirm.action)" class="mt-3 block text-sm">操作原因<input v-model="reason" class="mt-1 h-9 w-full rounded-lg border border-slate-300 px-3" aria-label="订单状态变更原因" maxlength="1000" :disabled="busy" /></label>
      </div>
      <div v-if="view !== 'contracts'" class="rounded-lg border border-slate-200 bg-white p-4">
        <h3 class="text-sm font-semibold">生产进度</h3><p class="mt-1 text-xs text-slate-500">按实际生产情况更新，发货和票款记录独立计算。</p>
        <div class="mt-3 flex items-center gap-2"><PlatformSearchSelect v-model="production" :options="productionOptions" aria-label="生产进度" :disabled="!editable || busy || suspended || (externalActions && order.stageWorkflow?.stages?.production?.confirmed)" @change="production = $event" /><button v-if="editable && !externalActions" class="secondary-button" type="button" :disabled="!canSaveProduction" @click="saveProduction">保存生产进度</button><button v-if="dirty" class="secondary-button" type="button" :disabled="busy" @click="production = item.productionStatus">取消</button></div>
      </div>
      <div v-if="view !== 'production'" class="rounded-lg border border-slate-200 bg-white p-4">
        <div class="flex items-center justify-between"><h3 class="text-sm font-semibold">关联合同（{{ item.contractCount }}）</h3><button v-if="contractsEditable" type="button" class="secondary-button" :disabled="blocked || suspended" @click="openContract($event)">新增合同登记</button></div>
        <p class="mt-2 text-xs leading-5 text-slate-500">已签主合同计入全额；金额变更协议只计入增减额；其他补充协议及采购合同不增加订单应收。</p>
        <div v-if="contractsEditable" class="mt-3 flex gap-2"><PlatformSearchSelect :model-value="candidateId" :options="candidates.map(row => ({ value: row.id, label: `${row.contractNo} · ${row.name}` }))" :loading="searching" :disabled="blocked || suspended" aria-label="选择订单关联合同" placeholder="选择已有合同" @change="candidateId = $event" @focusin="search('')" @input="search($event.target.value)" /><button type="button" class="secondary-button" :disabled="!candidateId || blocked || suspended" @click="bind">关联合同</button></div>
        <p v-if="searchError" role="alert" class="mt-2 text-sm text-red-600">{{ searchError }}</p>
        <ul class="mt-3 divide-y divide-slate-100" aria-label="订单关联合同">
          <li v-for="contract in item.contracts" :key="contract.id" class="flex items-center justify-between gap-3 py-3"><div><button type="button" class="text-sm font-medium text-blue-600 hover:underline" :disabled="blocked || suspended" @click="openContract($event, contract)">{{ contract.name }}</button><p class="mt-1 text-xs text-slate-500">{{ contract.contractNo }} · {{ statusLabel(contract.status) }} · {{ orderEffects.find(row => row.value === contract.orderEffect)?.label }} · {{ money(contract.amount) }}</p></div><button v-if="contractsEditable && contract.canEdit" type="button" class="text-xs text-red-600" :disabled="blocked || suspended" @click="confirm = { contract }">解除关联</button></li>
        </ul>
        <p v-if="!item.contractCount" class="py-3 text-sm text-slate-500">尚未关联合同。</p>
        <p v-if="item.contractCount > item.contracts.length" class="text-xs text-slate-500">其他合同按原业务权限保留。</p>
      </div>
      <details v-if="item.history.length" class="rounded-lg border border-slate-200 bg-white p-4"><summary class="cursor-pointer text-sm">订单操作记录</summary><ol class="mt-3 space-y-2 text-xs text-slate-600"><li v-for="(event, index) in item.history" :key="index">{{ chinaDate(event.createdAt) }} · {{ event.actorName }} · {{ event.after?.reason || ({ confirm: '确认正式订单', production: '更新生产进度', complete: '结单', cancel: '取消订单', reopen: '重新打开订单', restart_stage: `重启${event.after?.stageLabel || ''}`, confirm_stage: `完成确认${event.after?.stageLabel || ''}` }[event.action]) }}</li></ol></details>
    </template>
    <ContractRegisterEditor ref="editor" :readonly="!contractsEditable" :suspended="suspended || busy" @active="editorActive = $event" @changed="load(); emit('changed')" />
    <UnsavedChangesDialog :open="Boolean(confirm) && !['cancel', 'reopen'].includes(confirm?.action)" :title="confirmTitle" :message="error || (confirm?.contract ? '解除关联后合同及附件保留，订单金额重新计算；已有票款不能超出变更后的金额。' : '将按当前合同和实际业务记录更新订单状态。')" cancel-text="取消" confirm-text="确认" :confirm-disabled="busy" @cancel="() => { if (!busy) confirm = null; }" @confirm="confirmAction" />
    <div v-if="confirm && ['cancel', 'reopen'].includes(confirm.action)" class="flex gap-2"><button type="button" class="secondary-button" :disabled="busy" @click="confirm = null; reason = ''">取消操作</button><button type="button" class="primary-button" :disabled="busy || !reason.trim()" @click="confirmAction">确认{{ confirmTitle }}</button></div>
  </section>
</template>
