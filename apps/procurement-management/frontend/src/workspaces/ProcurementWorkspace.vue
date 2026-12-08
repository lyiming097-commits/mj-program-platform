<script setup>
import {useFilterCandidateIdentity} from '../composables/useFilterCandidateIdentity.js';
import { operationState, recordLedger } from '../domain/operation-ledger.js';
import { useTaskWorkspaceReads } from '../composables/useTaskWorkspaceReads.js';
import { useManualCommerceRefresh } from '../composables/useManualCommerceRefresh.js';
import { productionSheetNavigationKey, productionSheetRouteKeys } from '../composables/production-sheet-navigation.js';
import { computed, defineAsyncComponent, provide, ref, watch, onBeforeUnmount } from "vue";
import BusinessDialog from "../components/procurement/BusinessDialog.vue";
import WorkspaceHeader from "../components/procurement/WorkspaceHeader.vue";
import PurchasePlanSectionTabs from '../components/procurement/PurchasePlanSectionTabs.vue';
import PlanOrganizationMenu from "../components/procurement/PlanOrganizationMenu.vue";
import { useProcurementBusiness } from "../composables/procurement-business.js";
import { WORKSPACES } from "../domain/constants.js";
import { STANDALONE_WORKSPACES, isListWorkspace, standaloneWorkspace, workspaceView } from "../domain/workspace-navigation.js";
import { purchaseRows } from "../domain/selectors.js";
import { validTableConfig } from "../domain/progress-table.js";
import { taskFlowNodeId } from "../domain/task-execution-flow.js";
import "../styles/procurement.css";
import "../styles/task-workspace.css";
import "../styles/task-tables.css";
import "../styles/task-overlays.css";
import "../styles/task-card.css";
import "../styles/task-list-layout.css";
import "../styles/stock-workspace.css";
import { procurementTaskPresentationKey } from "../composables/procurement-presentation.js";
import { useProcurementToast } from "../composables/useProcurementToast.js";

import { reservationBusyKey } from '../composables/reservation-busy.js';
import { productionIssueBusyKey } from '../composables/production-issue-busy.js';
import { usePurchaseOverlay } from '../composables/usePurchaseOverlay.js';
const WorkflowWorkspace = defineAsyncComponent(() => import('./WorkflowWorkspace.vue'));
const ProgressWorkspace = defineAsyncComponent(() => import('./ProgressWorkspace.vue'));
const PlanWorkspace = defineAsyncComponent(() => import('./PlanWorkspace.vue'));
const StockWorkspace = defineAsyncComponent(() => import('./StockWorkspace.vue'));
const SourceWorkspaces = defineAsyncComponent(() => import('./SourceWorkspaces.vue'));
const BomWorkspace = defineAsyncComponent(() => import('./BomWorkspace.vue'));
const TaskDetailDrawer = defineAsyncComponent(() => import('../components/procurement/TaskDetailDrawer.vue'));
const ProcurementFormHost = defineAsyncComponent(() => import('../components/procurement/ProcurementFormHost.vue'));
const PurchaseExecutionDrawer = defineAsyncComponent(() => import('../components/procurement/PurchaseExecutionDrawer.vue'));
const PurchaseDetailDrawer = defineAsyncComponent(() => import('../components/procurement/PurchaseDetailDrawer.vue'));
const PurchaseHistoryDrawer = defineAsyncComponent(() => import('../components/procurement/PurchaseHistoryDrawer.vue'));
const InboxDrawer = defineAsyncComponent(() => import('../components/procurement/InboxDrawer.vue'));
const TableSettingsDialog = defineAsyncComponent(() => import('../components/procurement/TableSettingsDialog.vue'));
provide(procurementTaskPresentationKey, true);
const props = defineProps({
  identity: String,
  page: String,
  search: String,
  suspended: Boolean,
  requestLeave: Function,
});
const emit = defineEmits(["navigate", "dirty-change", "busy-change"]);
const params = computed(() => new URLSearchParams(props.search));
provide(productionSheetNavigationKey, { search: computed(() => props.search), select: patch => route(patch, undefined, false, false) });
watch(() => props.search, () => {
  if (params.value.has("preview")) {
    const next = new URLSearchParams(props.search); next.delete("preview");
    emit("navigate", `${window.location.pathname}${next.size ? "?" + next : ""}${window.location.hash}`, true);
  }
}, { immediate: true });
const identity = computed(() => props.identity);
const business=useProcurementBusiness();
const { state, warning, warehouseWarning, command, preferences, writable, reload, refresh, loadBomPreviews, loadExecutionDetail, refreshTask, loading, busy:serverBusy } =
  business;
const feedback = useProcurementToast();
const tableFilterScope = useFilterCandidateIdentity(state);
async function tableFilterOptions({field,q='',page=1,table={}}) {
 const scope=tableFilterScope.value;
 const result=await business.filterOptions({mode:'progress',ledgerId:state.value.context.account==='all'?null:state.value.context.account,
  field,optionQuery:q,optionPage:page,table});
 if(scope!==tableFilterScope.value)throw new Error('身份或账套已切换，请重新打开筛选。');
 return result;
}
watch([()=>params.value.get('inbox'),()=>state.value.context.account],([value])=>{
 if(value==='intake')void business.ensureFullData().catch(()=>{});
 else if(value&&value!=='purchase')route({inbox:null},undefined,true);
},{immediate:true});
const {detailLoading,detailError,purchaseError,loadDetail}=useTaskWorkspaceReads({business,params,state});
const documentDirty=ref(false),documentBusy=ref(false);
const purchaseDetailDirty=ref(false),purchaseDetailBusy=ref(false),purchaseDetailRef=ref(null);
const reservationBusy=ref(false);
const productionIssueBusy=ref(false);
provide(reservationBusyKey,reservationBusy);
provide(productionIssueBusyKey,productionIssueBusy);
const taskDetailBusy=ref(false);
watch(()=>Boolean(taskDetailBusy.value||purchaseDetailBusy.value||documentBusy.value||serverBusy?.value||reservationBusy.value||productionIssueBusy.value),v=>emit("busy-change",v),{flush:'sync'});
const bomDialogOpen = computed(() => props.page === "bomBreakdown");
const workspacePage = computed(() => bomDialogOpen.value ? "purchaseTasks" : props.page);

const view = computed(() => {
  if (!bomDialogOpen.value) return workspaceView(props.page, props.search, true);
  const requested = params.value.get("view");
  return ["workflow", "progress"].includes(requested) ? requested : "progress";
});
const listPage = computed(() => isListWorkspace(props.page) || bomDialogOpen.value);
const standalone = computed(() => standaloneWorkspace(props.page));
const documentToolbarTarget = ref(null);
const documentToolbarInHeader = computed(() => (view.value === 'plan')
  && params.value.get('planSection') === 'documents'
  && state.value.server?.access?.features?.prePurchaseMaking === true);
// Keep historical search links compatible without filtering the home views.
const query = computed(() => (listPage.value) && view.value!=="plan" ? "" : params.value.get("q") || "");
const title = computed(() =>
  workspacePage.value === "purchaseTasks"
    ? "采购任务管理"
    : standalone.value?.label || WORKSPACES.find((w) => w.id === workspacePage.value)?.label,
);
const form = ref(null),
  settings = ref(null),
  bomPreviewOpen = ref(false),
  formDirty = ref(false),
  tableDirty = ref(false),
  detailDirty = ref(false),
  detailRef = ref(null),
  bomDirty = ref(false),
  bomRef = ref(null);
const workspaceRef=ref(null);
const detailWidth = ref(68);
const dirty = computed(
  () => purchaseDetailDirty.value || documentDirty.value || formDirty.value || tableDirty.value || bomDirty.value || detailDirty.value,
);
watch(dirty, (v) => emit("dirty-change", v), { flush: "sync" });
const task = computed(() => state.value.tasks.find(
  (t) => t.id === params.value.get("task")
    && (state.value.context.account === "all" || t.accountId === state.value.context.account),
));
const taskState=computed(()=>(task.value)?operationState(state.value,recordLedger(task.value)):state.value);
function taskCommand(kind,payload,options){return command(kind,({ledgerId:recordLedger(task.value),...payload}),options);}
const purchase = computed(() =>
  purchaseRows(state.value).find((p) => p.id === params.value.get("purchase")),
);
const purchaseState=computed(()=>(purchase.value)?operationState(state.value,recordLedger(purchase.value)):state.value);
const purchaseView=computed(()=>['order','contract'].includes(params.value.get('purchaseView'))?params.value.get('purchaseView'):purchase.value?.server?.documentOrigin==='pre_purchase'?'order':'contract');
// Both document kinds use an order window and a separate contract form.
const purchaseDetail=computed(()=>Boolean(purchase.value) && purchaseView.value==='order');
const orderEditing=computed(()=>purchaseView.value==='order' && Boolean(purchase.value)
  && form.value?.kind==='purchaseOrder' && form.value.purchaseId===purchase.value.id);
// Old contract links keep their document context while highlighting its current workspace.
watch([purchase, () => props.page], () => {
  if ((!purchase.value) || !standalone.value?.kind) return;
  const kind = purchase.value.contractKind === 'outsourcing' ? 'outsource' : 'purchase';
  if (standalone.value.kind === kind) return;
  route({}, STANDALONE_WORKSPACES.find(item => item.kind === kind).path, true);
});
const overlaySuspended = computed(
  () => props.suspended || Boolean(params.value.get('purchaseHistory')) || Boolean(form.value) || Boolean(settings.value) || Boolean(params.value.get("inbox")),
);
const covered = computed(() => overlaySuspended.value || bomDialogOpen.value || bomPreviewOpen.value);
const { activeForm, contractForm, backgroundSuspended, formLeaveOptions, openPurchase, closePurchase, navigationGuardOptions } = usePurchaseOverlay({
  purchase, sourceTask:computed(()=>params.value.get('task')||params.value.get('makingTask')), execution: computed(() => params.value.get('purchaseView')==='execution'||purchaseDetail.value), form, formDirty, covered, requestLeave: (...args) => props.requestLeave(...args), route, detailDirty:purchaseDetailDirty, discardDetail:()=>purchaseDetailRef.value?.discard(),
});
watch(bomDialogOpen, (open) => {
  if (!open) bomPreviewOpen.value = false;
}, { flush: "sync" });
// The active view owns its filters; only presentation and detail events are shared.
const homeWorkspace = computed(() => {
  const common = {
    state: state.value,
    query: query.value,
    detailOpen: Boolean(params.value.get("task")),
    urlSearch:props.search,
    detailWidth: detailWidth.value,
  };
  const events = {
    "query-change": search,
    "detail-width-change": width => { detailWidth.value = width; },
    "list-change": (patch,replace=false) => route(patch,undefined,replace),
  };
  if (view.value === "progress") return {
    component: ProgressWorkspace,
    props: { ...common, enabled: true },
    events: { ...events, open: openTask, configure, "table-change": tableChange },
  };
  if (view.value === "workflow") return {
    component: WorkflowWorkspace,
    props: { ...common, workflowTab: params.value.get("workflowTab"), focusTaskId: params.value.get("task") },
    events: { ...events, open: openTask, action: openForm, bom, "tab-change": value => route({ workflowTab: value,page:1 }) },
  };
  if (view.value === "plan") return {
    component: PlanWorkspace,
    props: { ...common, writable: writable.value, standalone: Boolean(standalone.value), suspended:backgroundSuspended.value, requestLeave:props.requestLeave, toolbarTarget:documentToolbarTarget.value, kind: (standalone.value?.kind || 'purchase') },
    events: { ...events, open: openPurchase, action: openForm, 'dirty-change': value=>{documentDirty.value=value;}, 'busy-change':value=>{documentBusy.value=value;} },
  };
  return {
    component: StockWorkspace,
    props: { ...common, standalone: Boolean(standalone.value), itemId: params.value.get("item"), warehouseCompanyId: params.value.get("warehouseCompanyId"), writable: writable.value, suspended: backgroundSuspended.value },
    events: {
      ...events,
      open: item => route({ item, task: null, purchase: null, node: null }),
      close: () => route({ item: null }),
      'company-change': value => route({ warehouseCompanyId: value === 'all' ? null : value, item: null, page:1 }),
      action: openForm,
      task: openTask,
    },
  };
});
watch([() => state.value.server?.warehouseCompanies, () => params.value.get('warehouseCompanyId'), view], ([companies, companyId, currentView]) => {
  if (currentView !== 'stock' || !Array.isArray(companies) || !companies.length || state.value.server?.warehouseSummaryError || !companyId) return;
  if (companyId !== 'all' && !companies.some(company => company.id === companyId)) {
    feedback.warning('所选仓储公司不存在，已恢复全部公司。');
    route({ warehouseCompanyId: null, item: null }, undefined, true);
  }
}, { immediate: true });
function route(
  patch = {},
  path = standalone.value?.path || WORKSPACES.find((w) => w.id === props.page)?.path,
  replace = false,
  guard = true,
) {
  const next = new URLSearchParams(props.search);
  next.delete("preview");
  for (const [key, value] of Object.entries(patch)) {
    if (value === null || value === "" || value === undefined) next.delete(key);
    else next.set(key, String(value));
  }
  if (Object.hasOwn(patch, 'purchase') && !patch.purchase) next.delete('purchaseView');
  if ((Object.hasOwn(patch, 'task') && patch.task !== params.value.get('task'))
    || (Object.hasOwn(patch, 'node') && patch.node?.split(':')[0] !== 'purchase')) {
    for (const key of productionSheetRouteKeys) next.delete(key);
  }
  const target = `${path}${next.size ? "?" + next.toString() : ""}${window.location.hash}`;
  const action = () => emit("navigate", target, replace);
  if (guard) props.requestLeave(action);
  else action();
}
function changeView(id) {
  route(
    { view: id,page:1,q: null, task: null, node: null, purchase: null, item: null },
    WORKSPACES[0].path,
  );
}
function search(value) {
  route({ q: value,page:1 }, undefined, true, false);
}
function openTask(id, node = null) {
  route(
    { task: id, node, purchase: null, item: null, inbox:null },
    props.page === "bomBreakdown" ? WORKSPACES[0].path : undefined,
  );
}
function bom(id) {
  route(
    { view: view.value, task: id, node: null, purchase: null, item: null, q: null },
    WORKSPACES.find((w) => w.id === "bomBreakdown").path,
  );
}
function closeBom() {
  route({ view: view.value, q: null }, WORKSPACES[0].path, true);
}
function openTaskDetailForm(kind, data) {
  return openForm(kind, kind === "review" && view.value === "workflow"
    ? { ...data, fromWorkflowDetail: true }
    : data);
}
async function openForm(kind, data = {}) {
  const account=state.value.context.account,identity=props.identity;
  try{
    await business.ensureBusinessSettings();
    if(data.purchaseId)await business.ensurePurchase(data.purchaseId);
    if(data.taskId)await business.ensureTask(data.taskId);
    await business.ensureReferences();
    if(data.stockId?.startsWith('warehouse:'))await business.stockDetail(data.stockId);
    if(['preparation','stockSettings'].includes(kind))await business.ensureInventory();
  }catch(error){feedback.error(error.message);return;}

  if(account!==state.value.context.account||identity!==props.identity)return;
  if(kind==='purchase-history'){route({purchaseHistory:data.orderId});return;}
  if (kind === 'purchase-execution') { openPurchase(data.purchaseId, 'execution'); return; }
  if(state.value.server&&kind==='myUrges'){
    const params=new URLSearchParams({scope:data.scope||'sent',status:'open',node:`${data.taskId?'task':'purchase'}:${data.nodeId||'order'}`,ledgerId:state.value.context.account});
    if(data.taskId)params.set('taskId',data.taskId);else if(data.purchaseOrderId)params.set('purchaseOrderId',data.purchaseOrderId);
    props.requestLeave(()=>emit('navigate',`/procurement-management/task-system/?${params}`));return;
  }
  if(state.value.server&&kind==='purchasePlan')kind='purchase';
  const sourceTask=state.value.tasks.find(t=>t.id===data.taskId);
  if(state.value.server&&kind==='demand'&&sourceTask&&(sourceTask.server.sources.length!==1||sourceTask.sourceType==='销售任务单')){feedback.warning('此来源需在原系统修改后，通过显式快照更新。');return;}
  if(['remindInventoryWarehouse','toggleTechnical'].includes(kind)){props.requestLeave(()=>directCommand(kind,data));return;}
  const unavailable=['workshopNode','productField','quantityRevision','purchasePlan','linkPurchase','cancelStock','outsourcingStatus'];
  if(state.value.server&&unavailable.includes(kind)){feedback.warning('此操作尚未接入后端，本次未保存。');return;}
  props.requestLeave(() => {
    form.value = { kind, ...data };
  }, formLeaveOptions(kind === 'warehouseDispatch' && data.preservePreparation === true));
}
async function openInbox(kind){
 if(!['intake','purchase'].includes(kind))return;
 try{if(kind!=='purchase')await business.ensureFullData();route({inbox:kind,task:null,purchase:null,item:null,node:null});}
 catch(error){feedback.error(error.message||'审批读取失败，请重试。');}
}
function formAction(kind,data){
  if(kind==='purchase-order-detail'){openPurchase(data.purchaseId,'order');return;}
  if(kind==='purchase-detail'||kind==='purchase-execution'){form.value=null;formDirty.value=false;openPurchase(data.purchaseId, kind === 'purchase-execution' ? 'execution' : null);}else openForm(kind,data);
}
function closeForm() {
  if (!form.value && contractForm.value) { closePurchase(); return; }
  const previous=form.value;
  props.requestLeave(() => {
    form.value=previous?.kind==='workshopNode'?{kind:'preparation',taskId:previous.taskId,productId:previous.productId,splitId:previous.splitId,action:'车间生产',focusPart:previous.code}:null;
    formDirty.value = false;
  }, formLeaveOptions());
}
function configure(kind, view) {
  props.requestLeave(() => (settings.value = { kind, view }));
}
function closeSettings() {
  props.requestLeave(() => {
    settings.value = null;
    tableDirty.value = false;
  });
}
async function persistPreferences(patch) { try { await preferences(patch); return true; } catch(e) { feedback.error(e.message); return false; } }
function tableChange(table) {
  const previous=validTableConfig(state.value.table),before=previous.views.find(v=>v.id===previous.active),after=table.views.find(v=>v.id===table.active);
  const criteria=view=>JSON.stringify([view?.rules,view?.columnFilters,view?.groups,view?.sorts]);
  props.requestLeave(async()=>{if(await persistPreferences({table}))route({viewId:table.active,...(criteria(before)!==criteria(after)||previous.active!==table.active?{page:1}:{})},undefined,false,false);});
}
async function saveView(view, metadata) {
  const table = validTableConfig(state.value.table),
    exists = table.views.some((v) => v.id === view.id);
  if(!await persistPreferences({
    table: {
      ...table, ...(metadata || {}),
      active: view.id,
      views: exists
        ? table.views.map((v) => (v.id === view.id ? view : v))
        : [...table.views, view],
    },
  })) return;
  route({viewId:view.id,page:1},undefined,false,false);
  settings.value = null;
  tableDirty.value = false;
}
async function removeView(id) {
  const table = validTableConfig(state.value.table),
    views = table.views.filter((v) => v.id !== id);
  if(!await persistPreferences({ table: { ...table, active: views[0].id, views } })) return;
  settings.value = null;
  tableDirty.value = false;
  route({viewId:views[0].id,page:1},undefined,false,false);
  feedback.success("视图已删除");
}
function saved(result) {
  if(form.value?.kind==='workshopNode'){
    const previous=form.value;
    form.value={kind:'preparation',taskId:previous.taskId,productId:previous.productId,splitId:previous.splitId,action:'车间生产',focusPart:previous.code};
    formDirty.value=false;
    return;
  }
  const completedForm = activeForm.value;
  const kind = completedForm?.kind;
  form.value = null;
  formDirty.value = false;
  if ((kind === 'purchase')) {
    if (params.value.has('purchase')) route({ purchase: null, purchaseView: null }, undefined, false, false);
    return;
  }
  if (kind === "review" && result.taskId && result.decision === "approve") {
    if (completedForm.fromWorkflowDetail) {
      const [node, productId] = (params.value.get("node") || "").split(":");
      if (view.value === "workflow" && params.value.get("task") === result.taskId
        && taskFlowNodeId(node) !== "intake_approval") {
        route({ node: productId && node !== "record" ? `intake_approval:${productId}` : "intake_approval" }, undefined, false, false);
      }
      return;
    }
    route({ view: "workflow", workflowTab: "pending", task: result.taskId, node: "review", q: null, purchase: null, item: null }, WORKSPACES[0].path, false, false);
  }
  else if (kind === "receive" && result.taskId) {
    if (result.reassignedProductIds?.length) {
      if (params.value.get("task") !== result.taskId) return;
      const productId = (params.value.get("node") || "").split(":")[1];
      if (result.task === null || (result.reassignedProductIds.includes(productId) && !result.task?.products.some(row => row.id === productId))) {
        route({ task: null, node: null }, undefined, true, false);
      }
    } else {
      route({ view: "workflow", workflowTab: "all", task: result.taskId, node: "pending", q: null }, WORKSPACES[0].path, false, false);
    }
  }
  else if (kind === "demand" && result.taskId)
    route(
      {
        view: "workflow",
        task: result.taskId,
        node: "review",
        q: null,
        purchase: null,
        item: null,
      },
      WORKSPACES[0].path,
      false,
      false,
    );
  else if (["purchase","purchasePlan"].includes(kind) && result.purchaseId) {
    if ((params.value.get('task') || params.value.get('purchase')))
      route({ purchase: result.purchaseId, purchaseView: null }, undefined, false, false);
    else route(
      {
        view: "plan",
        purchase: result.purchaseId,
        purchaseView: null,
        task: null,
        node: null,
        item: null,
        q: null,
      },
      WORKSPACES[0].path,
      false,
      false,
    );
  }
}
async function directCommand(kind, payload) {
  try {
    await command(kind, payload);
  } catch (e) {
    feedback.error(e.message);
  }
}
function context(key, value) {
  props.requestLeave(async () => {
    discard();
    if(!await persistPreferences({ context: state.value.server ? { [key]: value } : { ...state.value.context, [key]: value } })) return;
    route(
      { task: null, node: null, purchase: null, item: null },
      undefined,
      true,
      false,
    );
  });
}
async function purchaseCancelled(){const id=purchase.value?.id;if(id)await business.ensurePurchase(id,true);await refreshCurrent();}
async function refreshCurrent(){
 if(view.value==='plan'&&workspaceRef.value?.refreshList){await workspaceRef.value.refreshList();return;}
 if(view.value==='stock'&&workspaceRef.value?.refreshInventory){await workspaceRef.value.refreshInventory();return;}
 try {
  await (refresh||reload)();
  if(params.value.get('task'))await loadDetail(true);
 } catch (cause) { feedback.error(cause.message || '刷新失败，请重试。'); }
}
const manualCommerceEnabled = computed(() => props.page === 'purchaseTasks' && view.value === 'workflow'
  && state.value.server?.access?.capabilities?.canUseBusiness === true);
const { start: syncCommerce, waiting: commerceSyncWaiting, message: commerceSyncMessage } = useManualCommerceRefresh({
  scope: [identity, () => state.value.context.account, () => props.page, view, manualCommerceEnabled],
  supported: () => state.value.server?.access?.features?.manualCommerceRefresh === true,
  request: business.requestCommerceRefresh,
  status: business.commerceRefreshStatus,
  async readCurrent(isCurrent) {
    try {
      const taskId = params.value.get('task');
      if (workspaceRef.value?.refreshList) await workspaceRef.value.refreshList();
      else await (refresh || reload)();
      if (isCurrent() && taskId && taskId === params.value.get('task') && !props.suspended && !dirty.value && !serverBusy.value
        && !taskDetailBusy.value && !reservationBusy.value && !productionIssueBusy.value) await loadDetail();
    } catch (cause) {
      if (isCurrent()) feedback.error(cause.message || '刷新失败，请重试。');
    }
  },
});
function refreshFromHeader() {
  return manualCommerceEnabled.value ? syncCommerce() : refreshCurrent();
}
function discard() {
  workspaceRef.value?.discard?.();
  purchaseDetailRef.value?.discard();purchaseDetailDirty.value=false;documentDirty.value=false;
  form.value = null;
  settings.value = null;
  formDirty.value = false;
  tableDirty.value = false;
  bomRef.value?.discard();
  bomDirty.value = false;
  detailRef.value?.discard();
  detailDirty.value = false;
  emit("dirty-change", false);
}
defineExpose({ discard, navigationGuardOptions });
onBeforeUnmount(() => {
  emit("dirty-change", false);
  emit("busy-change", false);
});
</script>
<template>
  <section class="pm-workspace pm-task-workspace" :class="{ 'pm-stock-page': page === 'stock' }">
    <div class="pm-task-card" :inert="bomDialogOpen ? true : undefined" :aria-hidden="bomDialogOpen ? 'true' : undefined">
      <WorkspaceHeader
        v-if="(page !== 'stock')"
        :class="{ 'pm-page-header-document-tools': documentToolbarInHeader }"
        :state="state"
        :title="title"
        :page="workspacePage"
        :view="view"
        :document-making="view==='plan'&&params.get('planSection')==='documents'"
        :writable="writable"
        :refreshing="loading||serverBusy||commerceSyncWaiting"
        @refresh="requestLeave(refreshFromHeader)"
        @export="page==='bomBreakdown'?bomRef?.exportRows?.():workspaceRef?.exportRows?.()"
        @context="context"
        @inbox="openInbox"
        @view="changeView"
        @action="openForm"
      >
        <template v-if="(view === 'plan')" #heading>
          <PurchasePlanSectionTabs :outsourcing="standalone?.kind === 'outsource'" :document-making="params.get('planSection') === 'documents'" @change="route({planSection:$event})" />
        </template>
        <template v-if="documentToolbarInHeader" #actions>
          <div ref="documentToolbarTarget" class="pm-document-header-tools" role="group" aria-label="单据制作操作" />
        </template>
        <template #before-refresh>
          <PlanOrganizationMenu v-if="(view === 'plan') && params.get('planSection')!=='documents' && workspaceRef" v-model:group="workspaceRef.group" v-model:sort="workspaceRef.sort" />
        </template>
      </WorkspaceHeader>
      <p v-if="commerceSyncMessage" class="pm-commerce-refresh-status" role="status">{{ commerceSyncMessage }}</p>
      <div v-if="warning" class="pm-inline-warning" role="alert">
        {{ warning }}
      </div>
      <p v-if="warehouseWarning && view !== 'stock'" class="pm-inline-warning" role="alert" aria-label="仓储业务同步">{{ warehouseWarning }}</p>
      <p v-if="state.server?.access?.features?.productionDemandDispatchOnly" class="pm-inline-warning" role="status">生产办理已恢复至预览；正式服务仍为需求下发版本，生产任务单、排单及完工办理需配套发布后启用。</p>
      <p v-if="purchaseError" role="alert" class="pm-inline-warning">{{purchaseError}} <button type="button" class="pm-button" @click="business.ensurePurchase(params.get('purchase'),true).catch(error=>feedback.error(error.message))">重试采购单</button></p>
      <div class="pm-task-card-body" :class="{ 'pm-task-card-body-home': listPage }">
        <component
          v-if="listPage"
          :is="homeWorkspace.component"
          ref="workspaceRef"
          v-bind="homeWorkspace.props"
          v-on="homeWorkspace.events"
        >
          <template #header-actions>
            <WorkspaceHeader
              v-if="(page === 'stock')"
              actions-only
              :state="state"
              :title="title"
              :page="page"
              :writable="writable"
              :refreshing="loading||serverBusy"
              @refresh="requestLeave(refreshCurrent)"
              @export="workspaceRef?.exportRows?.()"
              @context="context"
            />
          </template>
          <template #detail>
            <section v-if="params.get('task') && (!task || detailError)" class="pm-task-detail-panel" aria-label="任务详情加载">
              <button type="button" class="pm-button pm-small" @click="route({task:null,node:null})">关闭详情</button>
              <p v-if="detailLoading" role="status">正在加载任务详情…</p>
              <p v-else role="alert">{{detailError || '任务详情尚未加载'}} <button type="button" class="pm-button" @click="loadDetail(true)">重试详情</button></p>
            </section>
            <TaskDetailDrawer
              v-else-if="task"
              ref="detailRef"
              :request-leave="requestLeave"
              :command="taskCommand"
              :load-execution-detail="loadExecutionDetail" :refresh-task="refreshTask" @refresh="refreshCurrent"
              :task="task"
              :state="taskState"
              :node="params.get('node')"
              :writable="writable"
              :suspended="backgroundSuspended"
              inline
              @close="route({ task: null, node: null })"
              @node-change="(node, replace = false) => route({ node }, undefined, replace)"
              @action="openTaskDetailForm"
              @bom="bom"
              @purchase="openPurchase"
              @dirty-change="detailDirty=$event" @busy-change="taskDetailBusy=$event"
            />
          </template>
        </component>
        <SourceWorkspaces
          v-else
          ref="workspaceRef"
          :page="page"
          :state="state"
          :query="query"
          @query-change="search"
          @open="openTask"
          @bom="bom"
        />
      </div>
    </div>
    <BusinessDialog
      :open="bomDialogOpen"
      title="BOM拆料"
      :subtitle="task?.id || '采购任务管理'"
      wide
      :suspended="overlaySuspended || bomPreviewOpen || Boolean(purchase)"
      :busy="serverBusy"
      @close="closeBom"
    >
      <BomWorkspace
        v-if="bomDialogOpen && task"
        ref="bomRef"
        :state="taskState"
        :task-id="params.get('task') || ''"
        :load-bom-previews="loadBomPreviews"
        :query="params.get('q') || ''"
        :command="taskCommand"
        :request-leave="requestLeave"
        :writable="writable"
        :suspended="overlaySuspended || Boolean(purchase)"
        @dirty-change="bomDirty = $event"
        @preview-change="bomPreviewOpen = $event"
        @query-change="search"
        @task-change="route({ task: $event })"
        @open="openTask"
        @action="openForm"
      />
    </BusinessDialog>
    <InboxDrawer v-if="['intake','purchase'].includes(params.get('inbox')) && (params.get('inbox')==='purchase'||business.fullResource.value.status==='ready')" :kind="params.get('inbox')" :search="props.search" :identity="identity" :state="state" @list-change="(patch,replace=false)=>route(patch,undefined,replace)" :suspended="suspended||Boolean(form)||Boolean(settings)||Boolean(purchase)" @close="route({inbox:null})" @task="openTask" @purchase="openPurchase"/>
    <BusinessDialog v-else-if="params.get('inbox')" open title="审批与消息" :suspended="suspended" @close="route({inbox:null})">
      <p v-if="business.fullResource.value.status!=='error'" class="pm-info-section" role="status">正在加载审批与消息…</p>
      <div v-else class="pm-info-section" role="alert">
        <p>{{business.fullResource.value.error}}</p>
        <button type="button" class="pm-button" @click="business.ensureFullData().catch(()=>{})">重试审批与消息</button>
      </div>
    </BusinessDialog>
    <TaskDetailDrawer
      v-if="task && !listPage"
      ref="detailRef"
        :request-leave="requestLeave"
      :command="taskCommand"
      :load-execution-detail="loadExecutionDetail" :refresh-task="refreshTask" @refresh="refreshCurrent"
      :task="task"
      :state="taskState"
      :node="params.get('node')"
      :writable="writable"
      :suspended="backgroundSuspended"
      @close="route({ task: null, node: null })"
      @node-change="(node, replace = false) => route({ node }, undefined, replace)"
      @action="openForm"
      @bom="bom"
      @purchase="openPurchase"
      @dirty-change="detailDirty=$event" @busy-change="taskDetailBusy=$event"
    />
    <PurchaseExecutionDrawer
      v-if="purchase && params.get('purchaseView') === 'execution'"
      :purchase="purchase"
      :state="purchaseState"
      :writable="writable"
      :suspended="suspended||Boolean(form)||Boolean(settings)"
      @close="closePurchase"
      @action="openForm"
    />
    <PurchaseDetailDrawer
      ref="purchaseDetailRef"
      :source-task-id="params.get('task')||params.get('makingTask')||params.get('purchaseTask')"
      v-else-if="purchaseDetail"
      :purchase="purchase"
      :state="purchaseState"
      :writable="writable"
      :editing="orderEditing"
      :form-busy="orderEditing && purchaseDetailBusy"
      :suspended="suspended||Boolean(activeForm)&&!orderEditing||Boolean(settings)"
      @close="closePurchase"
      @view-change="openPurchase(purchase.id,$event)"
      @action="openForm"
      @command="directCommand"
      @cancelled="purchaseCancelled"
      @busy-change="purchaseDetailBusy=$event"
      @dirty-change="purchaseDetailDirty=$event"
    >
      <template #order-editor>
        <ProcurementFormHost
          v-if="orderEditing && state.server?.businessSettings?.loadedForLedgerId === state.context.account"
          embedded
          :form="form"
          :writable="writable"
          :state="state"
          :suspended="suspended||Boolean(params.get('purchaseHistory'))"
          :command="command"
          @close="closeForm"
          @saved="saved"
          @action="formAction"
          @dirty-change="formDirty = $event"
          @busy-change="purchaseDetailBusy = $event"
        />
      </template>
    </PurchaseDetailDrawer>
    <ProcurementFormHost
      v-if="activeForm && !orderEditing && state.server?.businessSettings?.loadedForLedgerId === state.context.account"
      :form="activeForm"
      :contract-window="Boolean(contractForm)"
      :writable="writable"
      :state="state"
      :suspended="suspended||Boolean(params.get('purchaseHistory'))"
      :command="command"
      @close="closeForm"
      @saved="saved"
      @action="formAction"
      @dirty-change="formDirty = $event"
      @busy-change="emit('busy-change', $event)"
    />
    <PurchaseHistoryDrawer v-if="params.get('purchaseHistory')" :order-id="params.get('purchaseHistory')" :suspended="suspended" @close="route({purchaseHistory:null})" @history="route({purchaseHistory:$event})" @purchase="route({purchaseHistory:null,purchase:$event})" />
    <TableSettingsDialog
      v-if="settings"
      :open="Boolean(settings)"
      :can-delete="validTableConfig(state.table).views.length > 1"
      :kind="settings?.kind"
      :view="settings?.view"
       :table="state.table"
      :fetch-options="tableFilterOptions" :filter-scope="tableFilterScope"
      :suspended="suspended"
      @close="closeSettings"
      @save="saveView"
      @remove="removeView"
      @dirty-change="tableDirty = $event"
    />
  </section>
</template>

<style scoped>
.pm-commerce-refresh-status {
  flex-shrink: 0;
  margin: 6px 10px 0;
  color: var(--mj-text-muted, #64748b);
  font-size: 12px;
}
</style>
