<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { PlatformSearchSelect } from "@platform-ui";
import { apiGet, apiPut } from "@/api";
import ContractRegisterEditor from "@/components/contracts/ContractRegisterEditor.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { statusLabel } from "@/components/contracts/contractRegisterFields";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
import { orderDetailUrl } from "@/utils/orderNavigation";
import { chinaDate, localWorkflowStages, money } from "./opportunityDisplay";

const props = defineProps({ item: { type: Object, required: true }, suspended: Boolean, orderOnly: Boolean, autoOpenExisting: Boolean });
const emit = defineEmits(["changed", "blocked", "open-order"]);
const ledger = "/api/production-order-new/contract-register";
const stages = localWorkflowStages.map(stage => ({ value: stage.value, label: stage.name }));
const stageLabel = value => stages.find(stage => stage.value === value)?.label || value;
const records = ref([]), workflow = ref(null), loading = ref(true), busy = ref(false);
const error = ref(""), workflowError = ref(""), notice = ref("");
const canCreate = ref(false), bindingCount = ref(0), editor = ref(null), editorActive = ref(false);
const createButton = ref(null);
const candidates = ref([]), candidateId = ref(""), query = ref(""), searching = ref(false), searchError = ref("");
const unlink = ref(null);
let sequence = 0, searchSequence = 0, searchTimer, focusTimer, returnTarget, disposed = false;
const blocked = computed(() => busy.value || editorActive.value || Boolean(unlink.value));
const orderHref = computed(() => workflow.value?.order ? orderDetailUrl(workflow.value.order) : '');
const existingOrders = ref([]), existingOrderId = ref(''), ordersLoading = ref(false);
let orderSequence = 0, orderTimer;
function searchOrders(value = '') {
  clearTimeout(orderTimer); const current = ++orderSequence;
  ordersLoading.value = true;
  orderTimer = setTimeout(async () => {
    try { const result = await apiGet(`${ledger}/orders?q=${encodeURIComponent(value)}`); if (current === orderSequence) existingOrders.value = result.items.filter(row => !row.opportunityId || row.opportunityId === props.item.id); }
    catch (failure) { if (current === orderSequence) error.value = failure.message; }
    finally { if (current === orderSequence) ordersLoading.value = false; }
  }, 200);
}
function openOrder(order) {
  if (disposed || !order?.id || props.suspended || busy.value) return;
  if (props.orderOnly) emit('open-order', order);
  else window.location.assign(orderDetailUrl(order));
}
function followOrder(event) {
  if (blocked.value || props.suspended) { event.preventDefault(); return; }
  if (props.orderOnly && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    openOrder(workflow.value.order);
  }
}
async function convert(action = 'create_order') {
  const result = await perform(() => apiPut(`/api/production-order-new/opportunity-workflows/${encodeURIComponent(props.item.id)}`, { action, orderId: action === 'bind_order' ? existingOrderId.value : undefined, updatedAt: workflow.value.updatedAt }), '订单已关联');
  await nextTick();
  if (result?.item?.order) openOrder(result.item.order);
}
useUnsavedChangesGuard(() => busy.value);
watch(blocked, value => emit("blocked", value));
watch(editorActive, async active => {
  if (active || !returnTarget) return;
  const target = returnTarget;
  returnTarget = null;
  await nextTick();
  focusTimer = setTimeout(() => {
    if (!props.suspended) (target.isConnected ? target : createButton.value)?.focus({ preventScroll: true });
  }, 0);
});
function openContract(event, contract = null) {
  returnTarget = event.currentTarget;
  if (contract) editor.value.open(contract, props.item);
  else editor.value.create(props.item, workflow.value?.order);
}
function publish() {
  emit("changed", { id: props.item.id, ...(!props.orderOnly ? { localContractCount: bindingCount.value } : {}), localWorkflowStage: workflow.value?.stage || "", localOrderLinked: Boolean(workflow.value?.orderLinked) });
}
async function load() {
  const current = ++sequence, id = props.item.id;
  loading.value = true; error.value = ""; workflowError.value = "";
  const results = await Promise.allSettled([
    props.orderOnly ? Promise.resolve(null) : apiGet(`${ledger}/by-opportunity/${encodeURIComponent(id)}`),
    apiGet(`/api/production-order-new/opportunity-workflows/${encodeURIComponent(id)}`),
  ]);
  if (current !== sequence) return false;
  if (!props.orderOnly && results[0].status === "fulfilled") {
    records.value = results[0].value.items || [];
    bindingCount.value = results[0].value.bindingCount || 0;
    canCreate.value = Boolean(results[0].value.canCreate);
  } else if (!props.orderOnly) {
    canCreate.value = false;
    error.value = results[0].reason.message || "关联合同读取失败";
  }
  if (results[1].status === "fulfilled" && results[1].value.item) workflow.value = results[1].value.item;
  else {
    workflow.value = null;
    const reason = results[1].status === "rejected" ? results[1].reason : null;
    workflowError.value = reason?.status === 404 ? "商机进度接口尚未更新，阶段操作暂不可用。" : reason?.message || "商机进度读取失败";
  }
  loading.value = false;
  const complete = results[0].status === "fulfilled" && results[1].status === "fulfilled" && Boolean(results[1].value.item);
  if (complete && !props.orderOnly) publish();
  if (props.autoOpenExisting && workflow.value?.order) {
    await nextTick();
    openOrder(workflow.value.order);
  }
  return complete;
}
function search(value = "") {
  query.value = value; clearTimeout(searchTimer);
  const current = ++searchSequence;
  searching.value = true; searchError.value = "";
  searchTimer = setTimeout(async () => {
    try {
      const result = await apiGet(`${ledger}?unbound=1&editable=1&q=${encodeURIComponent(value)}`);
      if (current === searchSequence) candidates.value = (result.items || []).filter(row => !row.opportunityId && row.canEdit);
    } catch (reason) { if (current === searchSequence) searchError.value = reason.message; }
    finally { if (current === searchSequence) searching.value = false; }
  }, 200);
}
async function perform(action, message) {
  if (busy.value || props.suspended) return;
  busy.value = true; error.value = ""; notice.value = "";
  try {
    const result = await action();
    if (result.item && Object.hasOwn(result.item, "stage")) {
      workflow.value = result.item;
      publish();
    }
    unlink.value = null; candidateId.value = "";
    await load();
    if (!error.value && !workflowError.value) notice.value = message;
    if (!props.orderOnly) search(query.value);
    return result;
  } catch (reason) { error.value = reason.message || "操作失败，尚未更新"; }
  finally { busy.value = false; }
}
function bind() {
  const contract = candidates.value.find(row => row.id === candidateId.value);
  if (!contract) return;
  perform(() => apiPut(`${ledger}/${contract.id}/opportunity`, { opportunityId: props.item.id, updatedAt: contract.updatedAt }), "合同已关联");
}
function unbind() {
  const contract = unlink.value;
  if (!contract) return;
  perform(() => apiPut(`${ledger}/${contract.id}/opportunity`, { opportunityId: "", updatedAt: contract.updatedAt }), "合同已解除关联");
}
async function contractChanged() { await load(); search(query.value); }
watch(() => props.item.id, () => {
  records.value = []; workflow.value = null; candidateId.value = ""; candidates.value = []; notice.value = "";
  load();
}, { immediate: true });
onBeforeUnmount(() => { disposed = true; ++sequence; ++searchSequence; ++orderSequence; clearTimeout(orderTimer); clearTimeout(searchTimer); clearTimeout(focusTimer); });
</script>

<template>
  <section class="workflow-panel rounded-lg border border-slate-200 bg-white p-5 shadow-sm" aria-label="关联订单" :aria-busy="busy || loading">
    <div class="flex items-center justify-between gap-3"><h3 class="text-[13px] font-semibold text-slate-900">关联订单</h3><button type="button" class="workflow-link" :disabled="blocked || suspended || loading" @click="load">刷新进度</button></div>
    <p class="mt-2 text-xs leading-5 text-slate-500">确认成单后生成唯一订单。合同、生产、发货、开票和收款在同一订单内分别办理。</p>
    <p v-if="loading" role="status" class="py-6 text-sm text-slate-500">{{ orderOnly ? '正在读取订单关联…' : '正在读取合同与进度…' }}</p>
    <template v-else>
      <p v-if="error" role="alert" class="mt-3 text-sm text-red-600">{{ error }}<button type="button" class="ml-3 workflow-link" :disabled="busy" @click="load">重新读取</button></p>
      <p v-if="workflowError" role="alert" class="mt-3 text-sm text-amber-700">{{ workflowError }}<button type="button" class="ml-3 workflow-link" :disabled="busy" @click="load">重试进度</button></p>
      <p v-if="notice" role="status" class="mt-3 text-sm text-blue-600">{{ notice }}</p>
      <section class="my-4 rounded-md border border-slate-200 bg-slate-50 p-4" aria-label="关联主订单">
        <template v-if="workflow?.order">
          <p class="text-sm font-semibold">{{ workflow.order.orderNumber }} · {{ workflow.order.lifecycleLabel }}</p>
          <p class="mt-2 text-xs text-slate-500">{{ workflow.order.name }}</p>
          <a :href="orderHref" class="workflow-button workflow-primary mt-3" :aria-disabled="blocked || suspended" @click="followOrder">查看订单</a>
        </template>
        <p v-else-if="workflow?.orderLinked" class="text-sm text-slate-600">已生成主订单，当前账号无权查看订单详情。</p>
        <template v-else-if="workflow?.canManage && workflow.orderCentric">
          <button type="button" class="workflow-button workflow-primary" :disabled="blocked || suspended" @click="convert()">创建订单</button>
          <div class="mt-3 flex items-center gap-2"><PlatformSearchSelect :model-value="existingOrderId" :options="existingOrders" :loading="ordersLoading" :disabled="blocked || suspended" aria-label="关联已有订单" placeholder="也可关联已有订单" @change="existingOrderId = $event" @focusin="searchOrders('')" @input="searchOrders($event.target.value)" /><button type="button" class="workflow-button" :disabled="!existingOrderId || blocked || suspended" @click="convert('bind_order')">关联已有订单</button></div>
        </template>
        <p v-else class="text-sm text-slate-500">{{ workflow?.orderCentric ? '尚未生成订单，由销售、商务或管理者确认成单。' : '订单关联功能尚未发布，暂不能生成订单。' }}</p>
      </section>
      <template v-if="!orderOnly">
      <div class="flex items-center justify-between gap-3"><h4 class="text-sm font-medium">关联合同（{{ bindingCount }}）</h4><button v-if="canCreate" ref="createButton" type="button" class="workflow-button" :disabled="blocked || suspended" @click="openContract($event)">新增合同登记</button></div>
      <div v-if="canCreate" class="mt-3 flex items-start gap-2">
        <div class="min-w-0 flex-1"><PlatformSearchSelect :model-value="candidateId" :options="candidates.map(row => ({ value: row.id, label: `${row.contractNo} · ${row.name}` }))" :loading="searching" :disabled="blocked || suspended" aria-label="选择已有合同" placeholder="选择尚未关联商机的合同" search-placeholder="搜索合同编号或名称" empty-text="暂无可关联的合同" @change="candidateId = $event" @focusin="search('')" @input="search($event.target.value)" />
          <p v-if="searchError" role="alert" class="mt-2 text-xs text-red-600">{{ searchError }}<button type="button" class="ml-2 workflow-link" @click="search(query)">重试合同查询</button></p></div>
        <button type="button" class="workflow-button" :disabled="!candidateId || blocked || suspended" @click="bind">关联合同</button>
      </div>
      <ul class="mt-3 divide-y divide-slate-100" aria-label="本地关联合同">
        <li v-for="contract in records" :key="contract.id" class="flex items-center justify-between gap-3 py-3"><div class="min-w-0"><button type="button" class="workflow-link text-left font-medium" :disabled="blocked || suspended" @click="openContract($event, contract)">{{ contract.name }}</button><p class="mt-1 text-xs text-slate-500">{{ contract.contractNo }} · {{ statusLabel(contract.status) }} · ¥{{ money(contract.amount) }} · 附件 {{ contract.attachments?.length || 0 }} 份</p></div><button v-if="contract.canEdit" type="button" class="shrink-0 text-xs text-red-600" :disabled="blocked || suspended" :aria-label="`解除合同关联：${contract.name}`" @click="unlink = contract">解除关联</button></li>
      </ul>
      <p v-if="!bindingCount && !error" class="py-4 text-sm text-slate-500">尚未关联合同，可新增登记或选择已有合同。</p>
      <p v-if="bindingCount > records.length" class="mt-3 text-xs text-slate-500">当前可查看 {{ records.length }} 份合同，其他合同资料按原权限保留。</p>
      </template>
      <details v-if="workflow?.history?.length" class="mt-4 border-t border-slate-100 pt-3"><summary class="cursor-pointer text-xs text-slate-500">进度记录</summary><ol class="mt-2 space-y-2 text-xs text-slate-600"><li v-for="event in workflow.history" :key="event.id">{{ stageLabel(event.fromStage) }} → {{ stageLabel(event.toStage) }} · {{ event.actorName }} · {{ chinaDate(event.createdAt) }}</li></ol></details>
    </template>
    <ContractRegisterEditor ref="editor" :suspended="suspended || busy || Boolean(unlink)" @active="editorActive = $event" @changed="contractChanged" />
    <UnsavedChangesDialog :open="Boolean(unlink) && !suspended" title="解除合同关联" :message="error || `将合同“${unlink?.name}”从当前商机解绑，合同和附件保留；已有下单与履约进度不会清除。`" cancel-text="取消" confirm-text="确认解除" :confirm-disabled="busy" @cancel="() => { if (!busy) unlink = null; }" @confirm="unbind" />
  </section>
</template>

<style scoped>
@reference "../../styles.css";
.workflow-button { @apply inline-flex h-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 disabled:cursor-not-allowed disabled:opacity-40; }
.workflow-primary { @apply border-blue-600 bg-blue-600 text-white; }
.workflow-link { @apply text-blue-600 hover:underline disabled:cursor-not-allowed disabled:opacity-40; }
.workflow-contract-state { @apply inline-flex rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-xs font-medium text-amber-800; }
.workflow-contract-state.is-signed { @apply border-emerald-200 bg-emerald-50 text-emerald-700; }
.workflow-step { @apply flex min-h-12 items-center gap-2 rounded-md border border-slate-200 bg-white px-2 py-2 text-xs font-medium leading-4 text-slate-500; }
.workflow-step span { @apply inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[10px] font-semibold tabular-nums text-slate-500; }
.workflow-step.is-reached { @apply border-blue-200 bg-blue-50 text-blue-800; }
.workflow-step.is-reached span { @apply bg-blue-600 text-white; }
</style>
