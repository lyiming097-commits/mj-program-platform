<script setup>
import { CheckCircle2, Clock3, Download, ExternalLink, Plus, RefreshCcw, Search, Send } from "@lucide/vue";
import { computed, nextTick, onMounted, reactive, ref } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import StatusBadge from "@/components/ui/StatusBadge.vue";
import WorkspaceTabs from "@/components/ui/WorkspaceTabs.vue";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
import { hiddenOrderStepIds } from "@/constants";
import { exportCsv } from "@/utils/csvExport";
import { consumeModuleReturnContext, openOrderFromModule } from "@/utils/moduleReturnContext";

const tasks = ref([]);
const orders = ref([]);
const employees = ref([]);
const selectedOrder = ref(null);
const view = ref("all");
const status = ref("");
const stepId = ref("");
const person = ref("");
const query = ref("");
const error = ref("");
const loading = ref(false);
const busy = ref(false);
const createOpen = ref(false);
const completeTarget = ref(null);
const createError = ref("");
const completeError = ref("");
const createDraftBaseline = ref("");
const completeDraftBaseline = ref("");
const discardConfirmOpen = ref(false);
const pendingDiscardAction = ref("");
const taskStepOptions = [
  { value: "contract", label: "合同" },
  { value: "pending", label: "接单" },
  { value: "shipping", label: "出库" },
  { value: "invoice", label: "开票" },
  { value: "payment", label: "收款" },
  { value: "expense", label: "费用" },
  { value: "archive", label: "归档" },
];
const taskStepOptionIds = new Set(taskStepOptions.map((item) => item.value));
function visibleTaskStep(value, fallback = "pending") {
  const normalized = String(value || "").trim().toLowerCase();
  if (["shipped", "delivered", "outbound"].includes(normalized)) return "shipping";
  if (["done", "closing"].includes(normalized)) return "archive";
  if (normalized === "pool") return "pending";
  if (hiddenOrderStepIds.has(normalized) || !taskStepOptionIds.has(normalized)) return fallback;
  return normalized;
}
const form = reactive({ orderNo: "", productNo: "", stepId: "pending", recipientId: "", content: "", dueDate: "", attachmentsText: "" });
const completionNote = ref("");
const orderLoading = ref(false);
function createDraftSnapshot() {
  return JSON.stringify({
    orderNo: form.orderNo,
    productNo: form.productNo,
    stepId: form.stepId,
    recipientId: form.recipientId,
    content: form.content,
    dueDate: form.dueDate,
    attachmentsText: form.attachmentsText,
  });
}
function completeDraftSnapshot() {
  return JSON.stringify({
    ticketNo: completeTarget.value?.ticketNo || "",
    completionNote: completionNote.value,
  });
}
const createDraftChanged = computed(() => Boolean(
  createOpen.value
  && createDraftBaseline.value
  && createDraftBaseline.value !== createDraftSnapshot()
));
const completeDraftChanged = computed(() => Boolean(
  completeTarget.value
  && completeDraftBaseline.value
  && completeDraftBaseline.value !== completeDraftSnapshot()
));
const hasTaskDraftChanges = computed(() => createDraftChanged.value || completeDraftChanged.value);
const discardMessage = computed(() => pendingDiscardAction.value === "complete"
  ? "当前办结说明尚未提交，放弃后本次填写不会保留。"
  : "当前催办内容尚未发送，放弃后本次填写不会保留。"
);
useUnsavedChangesGuard(hasTaskDraftChanges, {
  message: "当前催办任务表单还有未保存内容，离开后本次修改不会保留。",
});
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase();
  const personTerm = person.value.trim().toLowerCase();
  return tasks.value.filter((item) => {
    if (status.value && String(item.status || "") !== status.value) return false;
    if (stepId.value && String(item.stepId || "") !== stepId.value) return false;
    if (personTerm) {
      const people = [item.senderId, item.sender, item.recipientId, item.recipient]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!people.includes(personTerm)) return false;
    }
    if (!term) return true;
    return [
      item.ticketNo,
      item.orderNo,
      item.orderTitle,
      item.customer,
      item.productNo,
      item.stepLabel,
      item.content,
      item.sender,
      item.recipient,
    ].filter(Boolean).join(" ").toLowerCase().includes(term);
  });
});
const activeFilterCount = computed(() =>
  [query.value, status.value, stepId.value, person.value].filter(Boolean).length,
);
let loadSequence = 0;
const viewTabs = [
  { id: "all", label: "全部任务" },
  { id: "mine", label: "我的全部" },
  { id: "sent", label: "我催办的" },
  { id: "received", label: "催办我的" },
];
function lines(value) { return value.split("\n").map((item) => item.trim()).filter(Boolean); }
function selectView(value) { view.value = value; load(); }
function restoreFiltersFromUrl() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  // Order details hand off the active order through the shared `orderNo`
  // parameter. Canonicalize it into this page's filter so a refreshed URL
  // remains a stable, shareable CRM-style view.
  query.value = params.get("tasks-q") || params.get("orderNo") || "";
  status.value = params.get("tasks-status") || "";
  stepId.value = visibleTaskStep(params.get("tasks-step"), "");
  person.value = params.get("tasks-person") || "";
}
function syncFiltersToUrl() {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  const values = {
    "tasks-q": query.value,
    "tasks-status": status.value,
    "tasks-step": stepId.value,
    "tasks-person": person.value,
  };
  Object.entries(values).forEach(([key, value]) => {
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  url.searchParams.delete("orderNo");
  const next = `${url.pathname}${url.search}${url.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next !== current) window.history.replaceState(null, "", next);
}
function submitFilters() {
  syncFiltersToUrl();
  load();
}
function clearFilters() {
  query.value = "";
  status.value = "";
  stepId.value = "";
  person.value = "";
  submitFilters();
}
function exportTasks() {
  exportCsv("催办任务.csv", [
    { label: "任务编号", value: (row) => row.ticketNo },
    { label: "订单号", value: (row) => row.orderNo },
    { label: "订单标题", value: (row) => row.orderTitle },
    { label: "节点", value: (row) => row.stepLabel },
    { label: "发起人", value: (row) => row.sender },
    { label: "接收人", value: (row) => row.recipient },
    { label: "要求完成日期", value: (row) => row.dueDate },
    { label: "状态", value: (row) => row.statusLabel },
    { label: "催办内容", value: (row) => row.content },
    { label: "创建时间", value: (row) => row.createdAt },
    { label: "办结时间", value: (row) => row.completedAt },
  ], filtered.value);
}
function resetCreateForm() {
  Object.assign(form, {
    orderNo: "",
    productNo: "",
    stepId: "pending",
    recipientId: "",
    content: "",
    dueDate: "",
    attachmentsText: "",
  });
  selectedOrder.value = null;
  createDraftBaseline.value = "";
}
function openCreate() {
  if (busy.value || loading.value || orderLoading.value) return;
  resetCreateForm();
  createError.value = "";
  createOpen.value = true;
  createDraftBaseline.value = createDraftSnapshot();
}
function finalizeCreateClose() {
  createOpen.value = false;
  createError.value = "";
  createDraftBaseline.value = "";
}
function finalizeCompleteClose() {
  completeTarget.value = null;
  completionNote.value = "";
  completeError.value = "";
  completeDraftBaseline.value = "";
}
function requestCreateClose() {
  if (busy.value || orderLoading.value) return;
  if (createDraftChanged.value) {
    pendingDiscardAction.value = "create";
    discardConfirmOpen.value = true;
    return;
  }
  finalizeCreateClose();
}
function requestCompleteClose() {
  if (busy.value) return;
  if (completeDraftChanged.value) {
    pendingDiscardAction.value = "complete";
    discardConfirmOpen.value = true;
    return;
  }
  finalizeCompleteClose();
}
function cancelDiscard() {
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = "";
}
function confirmDiscard() {
  const action = pendingDiscardAction.value;
  discardConfirmOpen.value = false;
  pendingDiscardAction.value = "";
  if (action === "complete") finalizeCompleteClose();
  else finalizeCreateClose();
}
function navigateToOrder(item) {
  const normalized = String(item?.orderNo || item || "").trim();
  if (!normalized || typeof window === "undefined") return;
  const moduleContent = document.querySelector(".module-content");
  openOrderFromModule({
    sourceModule: "tasks",
    focusKey: String(item?.ticketNo || normalized),
    orderNo: normalized,
    scrollTop: moduleContent?.scrollTop || 0,
  });
}
function openOrder(item) {
  navigateToOrder(item);
}
function continueUrge(item) {
  if (!item || busy.value || orderLoading.value) return;
  resetCreateForm();
  form.orderNo = item.orderNo || "";
  form.productNo = item.productNo || "";
  form.stepId = visibleTaskStep(item.stepId);
  // Older task records only expose the recipient display name. Resolve it
  // against the current organization directory so the prefilled form remains
  // submittable after continuing an existing reminder.
  form.recipientId = item.recipientId
    || employees.value.find((employee) => String(employee.name || "").trim() === String(item.recipient || "").trim())?.id
    || "";
  form.content = item.content ? `继续催办：${item.content}` : "";
  form.dueDate = item.dueDate || "";
  selectedOrder.value = orders.value.find((order) => order.orderNo === item.orderNo) || null;
  createError.value = "";
  createOpen.value = true;
  createDraftBaseline.value = createDraftSnapshot();
}
async function load() {
  const sequence = ++loadSequence;
  error.value = "";
  loading.value = true;
  try {
    const [a, b, c] = await Promise.all([productionOrderApi.urgeTasks({ view: view.value, status: status.value, stepId: stepId.value, person: person.value, q: query.value }), productionOrderApi.orders({ pageSize: 100 }), productionOrderApi.approvalDirectory()]);
    if (sequence !== loadSequence) return;
    tasks.value = a.items || [];
    orders.value = b.items || [];
    employees.value = c.items || [];
  } catch (reason) {
    if (sequence === loadSequence) error.value = reason instanceof Error ? reason.message : "催办任务加载失败";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}
async function chooseOrder() {
  if (orderLoading.value) return;
  selectedOrder.value = null;
  form.productNo = "";
  if (!form.orderNo) return;
  orderLoading.value = true;
  createError.value = "";
  try {
    const response = await productionOrderApi.order(form.orderNo);
    selectedOrder.value = response.item;
    form.dueDate = response.item.shipDate || "";
    form.stepId = visibleTaskStep(response.item.currentStep);
  } catch (reason) {
    createError.value = reason instanceof Error ? reason.message : "订单信息加载失败";
  } finally {
    orderLoading.value = false;
  }
}
async function create() {
  if (busy.value || orderLoading.value) return;
  busy.value = true;
  createError.value = "";
  try { await productionOrderApi.createUrge({ ...form, attachments: lines(form.attachmentsText) }); finalizeCreateClose(); await load(); }
  catch (reason) { createError.value = reason instanceof Error ? reason.message : "催办创建失败"; }
  finally { busy.value = false; }
}
function openComplete(item) {
  if (!item || busy.value) return;
  completeTarget.value = item;
  completionNote.value = "";
  completeError.value = "";
  completeDraftBaseline.value = completeDraftSnapshot();
}
async function complete() {
  if (busy.value || !completeTarget.value) return;
  busy.value = true;
  completeError.value = "";
  try { await productionOrderApi.completeUrge(completeTarget.value.ticketNo, { note: completionNote.value }); finalizeCompleteClose(); await load(); }
  catch (reason) { completeError.value = reason instanceof Error ? reason.message : "任务办结失败"; }
  finally { busy.value = false; }
}
async function restoreTaskReturnContext(context) {
  if (!context) return;
  await nextTick();
  const moduleContent = document.querySelector(".module-content");
  if (moduleContent) moduleContent.scrollTop = context.scrollTop;
  const button = Array.from(document.querySelectorAll("[data-task-ticket-no]"))
    .find((element) => element.dataset.taskTicketNo === context.focusKey);
  button?.focus?.({ preventScroll: true });
}

onMounted(async () => {
  const returnContext = consumeModuleReturnContext("tasks");
  restoreFiltersFromUrl();
  // Consume the cross-module handoff once; subsequent interactions use the
  // namespaced task filter above and do not leak context into other modules.
  if (typeof window !== "undefined" && new URLSearchParams(window.location.search).has("orderNo")) {
    syncFiltersToUrl();
  }
  await load();
  await restoreTaskReturnContext(returnContext);
});
</script>

<template>
  <div class="operations-page">
    <div class="metric-strip"><div><span>全部催办</span><b>{{ tasks.length }}</b></div><div><span>待处理</span><b>{{ tasks.filter((item) => item.status === 'open').length }}</b></div><div><span>已办结</span><b>{{ tasks.filter((item) => item.status === 'done').length }}</b></div><div><span>重点催办</span><b>{{ tasks.filter((item) => item.status === 'open' && item.level === 'overdue').length }}</b></div></div>
    <WorkspaceTabs :model-value="view" :tabs="viewTabs" aria-label="催办任务工作区" url-key="tasks-view" @update:model-value="selectView" />
    <div class="list-toolbar">
      <label class="search-box"><Search /><span class="sr-only">搜索催办任务</span><input v-model.trim="query" aria-label="搜索任务、订单、客户或催办内容" placeholder="搜索任务、订单、客户或催办内容" @keyup.enter="submitFilters" /></label>
      <select v-model="status" aria-label="催办状态筛选" @change="submitFilters"><option value="">全部状态</option><option value="open">待处理</option><option value="done">已办结</option><option value="cancelled">已取消</option></select>
      <select v-model="stepId" aria-label="业务节点筛选" @change="submitFilters"><option value="">全部节点</option><option v-for="option in taskStepOptions" :key="option.value" :value="option.value">{{ option.label }}</option></select>
      <input v-model.trim="person" aria-label="发起人或接收人筛选" placeholder="发起人或接收人" @keyup.enter="submitFilters" />
      <button class="secondary-button" type="button" @click="submitFilters"><Search /> 查询</button>
      <button v-if="activeFilterCount" class="secondary-button" type="button" @click="clearFilters">清空筛选（{{ activeFilterCount }}）</button>
      <button class="icon-button" type="button" title="刷新" :aria-label="loading ? '正在刷新催办任务' : '刷新催办任务'" :disabled="loading" @click="load"><RefreshCcw :class="{ spinning: loading }" /></button>
      <button class="secondary-button" type="button" :disabled="!filtered.length" data-ai-action="tasks.export" @click="exportTasks"><Download /> 导出</button>
      <button class="primary-button" type="button" :disabled="loading || busy" data-ai-action="tasks.urge.open" @click="openCreate"><Plus /> 发起催办</button>
    </div>
    <p v-if="error" class="inline-alert is-error" role="alert"><span>{{ error }}</span><button class="text-button" type="button" :disabled="loading" @click="load">{{ loading ? "重试中" : "重试" }}</button></p>
    <div class="task-list" :aria-busy="loading || undefined">
      <p v-if="loading" class="loading-copy" role="status">正在加载催办任务…</p>
      <article v-for="item in filtered" :key="item.ticketNo" class="task-row" :class="{ 'is-overdue': item.level === 'overdue' }"><div class="task-state"><Clock3 v-if="item.status === 'open'" /><CheckCircle2 v-else /></div><div class="task-content"><div><strong>{{ item.orderTitle }}</strong><StatusBadge :status="item.level === 'overdue' ? 'blocked' : item.status" :label="item.level === 'normal' ? item.statusLabel : item.levelLabel" /></div><p>{{ item.content }}</p><span>{{ item.orderNo }}{{ item.productNo ? ` / ${item.productNo}` : '' }} · {{ item.stepLabel }} · {{ item.sender }} → {{ item.recipient }}</span><div v-if="item.attachments?.length" class="tag-list"><span v-for="file in item.attachments || []" :key="file">{{ file }}</span></div></div><div class="task-due"><span>要求完成</span><strong>{{ item.dueDate || '未设置' }}</strong><small>{{ item.createdAt ? item.createdAt.replace('T', ' ').slice(0, 16) : '未记录' }}</small></div><div class="row-actions task-row-actions"><button class="text-button" type="button" :disabled="busy" data-ai-action="tasks.order.open" :data-task-ticket-no="item.ticketNo" @click="openOrder(item)"><ExternalLink /> 订单详情</button><button v-if="item.status === 'open'" class="text-button" type="button" :disabled="busy" @click="continueUrge(item)"><Send /> 继续催办</button><button v-if="item.canComplete" class="secondary-button" type="button" :disabled="busy" @click="openComplete(item)"><CheckCircle2 /> 办结</button><span v-else-if="item.status !== 'open'" class="completion-note">{{ item.completedBy || '已处理' }} · {{ item.completionNote || '无说明' }}</span><span v-else class="completion-note">等待接收人处理</span></div></article>
      <p v-if="!loading && !error && !filtered.length" class="empty-copy">{{ activeFilterCount ? '当前筛选条件下没有催办任务' : '当前没有催办任务' }}</p>
    </div>
    <ModalDialog v-if="createOpen" title="发起节点催办" :busy="busy || orderLoading" @close="requestCreateClose"><div class="form-grid columns-2"><p v-if="createError" class="inline-alert is-error span-2" role="alert">{{ createError }}</p><label class="span-2"><span>关联订单</span><select v-model="form.orderNo" :disabled="orderLoading" @change="chooseOrder"><option value="">选择订单</option><option v-for="order in orders" :key="order.orderNo" :value="order.orderNo">{{ order.orderNo }} · {{ order.title }}</option></select></label><p v-if="orderLoading" class="form-hint span-2" role="status">正在读取订单节点…</p><label><span>关联产品（可选）</span><select v-model="form.productNo" :disabled="orderLoading"><option value="">订单级催办</option><option v-for="product in selectedOrder?.products || []" :key="product.productNo" :value="product.productNo">{{ product.productNo }} · {{ product.name }}</option></select></label><label><span>催办节点</span><select v-model="form.stepId" :disabled="orderLoading"><option v-for="option in taskStepOptions" :key="option.value" :value="option.value">{{ option.label }}</option></select></label><label><span>接收人</span><select v-model="form.recipientId"><option value="">选择在职人员</option><option v-for="employee in employees" :key="employee.id" :value="employee.id">{{ employee.name }}{{ employee.departments?.length ? ` · ${employee.departments.join(' / ')}` : '' }}</option></select></label><label><span>要求日期</span><input v-model="form.dueDate" type="date" :max="selectedOrder?.shipDate || undefined" /></label><label class="span-2"><span>催办内容</span><textarea v-model.trim="form.content" rows="4" /></label><label class="span-2"><span>附件（每行一个文件名或存储链接）</span><textarea v-model="form.attachmentsText" rows="2" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="busy || orderLoading" @click="requestCreateClose">取消</button><button class="primary-button" type="button" :disabled="busy || orderLoading || !form.orderNo || !form.recipientId || !form.content" data-ai-action="tasks.urge.submit" @click="create"><Send />{{ busy ? '发送中' : '发送催办' }}</button></template></ModalDialog>
    <ModalDialog v-if="completeTarget" title="办结催办任务" :busy="busy" @close="requestCompleteClose"><div class="form-stack"><p v-if="completeError" class="inline-alert is-error" role="alert">{{ completeError }}</p><div class="summary-band"><span>{{ completeTarget.ticketNo }}</span><strong>{{ completeTarget.orderNo }} · {{ completeTarget.stepLabel }}</strong></div><label class="form-field"><span>完成说明</span><textarea v-model.trim="completionNote" rows="4" /></label></div><template #footer><button class="secondary-button" type="button" :disabled="busy" @click="requestCompleteClose">取消</button><button class="primary-button" type="button" :disabled="busy || !completionNote" data-ai-action="tasks.urge.complete" @click="complete"><CheckCircle2 />{{ busy ? '办结中' : '确认办结' }}</button></template></ModalDialog>
    <UnsavedChangesDialog :open="discardConfirmOpen" :message="discardMessage" fallback-focus-selector="[data-ai-action='tasks.urge.open']" @cancel="cancelDiscard" @confirm="confirmDiscard" />
  </div>
</template>
