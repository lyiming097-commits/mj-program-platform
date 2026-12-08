<script setup>

import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, watch } from "vue";
import { Boxes, Building2, Calculator, CalendarClock, ClipboardList, Factory, Handshake, RotateCcw, Settings, ShoppingCart, UserX, Wrench } from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  PlatformTopBar,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet, apiPost } from "@/api";
import ProcurementLoadingState from "@/components/common/ProcurementLoadingState.vue";
import ProcurementToastHost from "@/components/common/ProcurementToastHost.vue";
import ProcurementLedgerSwitcher from "@/components/procurement/ProcurementLedgerSwitcher.vue";
import FloatingPendingInbox from "@/components/procurement/FloatingPendingInbox.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ProcurementBusinessWorkspace from "@/workspaces/ProcurementBusinessWorkspace.vue";
import { procurementBusinessKey } from "@/composables/procurement-business.js";
import { useProcurementState } from "@/composables/useProcurementState.js";
import { createProcurementToast, provideProcurementToast } from "@/composables/useProcurementToast.js";
import { resolveLedgerScope, validLedgerScope } from "@/domain/ledger-context.js";

import { STANDALONE_WORKSPACES, normalizeWorkspaceLocation, workspaceView } from "@/domain/workspace-navigation.js";
import { isSettingsPresentationNavigation } from "@/domain/settings-draft.js";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  logoutLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/procurement-management/";
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const SETTINGS_HANDOVER_PATH = "/auth/settings/handover";
const HISTORY_INDEX_KEY = "__procurement_managementHistoryIndex";

const isPortalEmbedded = (() => {
  try {
    return window.parent !== window
      && window.frameElement?.dataset.portalEmbed === "true";
  } catch {
    return false;
  }
})();

const PAGE_PATHS = {
  purchaseTasks: APP_PATH,
  ...Object.fromEntries(STANDALONE_WORKSPACES.map(item => [item.id, item.path])),
  bomBreakdown: `${APP_PATH}purchase-tasks/bom-breakdown/`,
  inventoryMerge: `${APP_PATH}purchase-tasks/inventory-merge/`,
  technicalEvaluation: `${APP_PATH}purchase-tasks/technical-evaluation/`,
  productionTask: `${APP_PATH}purchase-tasks/production-task/`,
  workshopScheduling: `${APP_PATH}workshop-scheduling/`,
  settlement: `${APP_PATH}settlement/`,
  payment: `${APP_PATH}settlement/payment/`,
  inputInvoice: `${APP_PATH}settlement/input-invoice/`,
  auxiliaryFees: `${APP_PATH}settlement/auxiliary-fees/`,
  supplierRelations: `${APP_PATH}supplier-relations/`,
  taskSystem: `${APP_PATH}task-system/`,
  settings: `${APP_PATH}settings/`,
  procurementSettings: `${APP_PATH}settings/procurement/`,
  permissions: `${APP_PATH}settings/permissions/`,
  ledgerMaintenance: `${APP_PATH}settings/ledgers/`,
};

const purchaseWorkspaceItems = [
  { id: "bomBreakdown", label: "BOM拆料", description: "", icon: Boxes, path: PAGE_PATHS.bomBreakdown },
  { id: "inventoryMerge", label: "合并库存", description: "", icon: Calculator, path: PAGE_PATHS.inventoryMerge },
  { id: "technicalEvaluation", label: "技术评估", description: "", icon: Wrench, path: PAGE_PATHS.technicalEvaluation },
  { id: "productionTask", label: "生产任务", description: "", icon: Factory, path: PAGE_PATHS.productionTask },
];
const purchaseTaskPages = ["purchaseTasks", ...STANDALONE_WORKSPACES.map(item => item.id), ...purchaseWorkspaceItems.map(item => item.id)];

const baseSidebarItems = [
  { id: "purchaseTasks", label: "采购任务管理", icon: ShoppingCart, path: PAGE_PATHS.purchaseTasks },
  { id: "workshopScheduling", label: "车间排单", icon: Factory, path: PAGE_PATHS.workshopScheduling },
  { id: "settlement", label: "采购结算", icon: Calculator, path: PAGE_PATHS.settlement },
  { id: "supplierRelations", label: "供应商往来", icon: Handshake, path: PAGE_PATHS.supplierRelations },
  { id: "taskSystem", label: "任务系统", icon: ClipboardList, path: PAGE_PATHS.taskSystem },
  { id: "settings", label: "设置", icon: Settings, path: PAGE_PATHS.settings },
];
const sidebarItems = [
  baseSidebarItems[0],
  ...STANDALONE_WORKSPACES.map(item => ({ ...item, icon: item.kind ? CalendarClock : Boxes })),
  ...baseSidebarItems.slice(1),
];


const session = ref(loadLoginSession());
const feedback = provideProcurementToast(createProcurementToast());
const currentPage = ref(resolvePage(window.location.pathname));
const currentSearch = ref(window.location.search);
const supplyScopeHint = computed(() => currentPage.value === 'supplierRelations'
  ? '供应商往来在全部账套共用。' : '');
const currentUrl = ref(window.location.pathname + window.location.search + window.location.hash);
const procurementRef = ref(null);
const businessDirty = ref(false);
const businessPages = ["purchaseTasks", ...STANDALONE_WORKSPACES.map(item => item.id), "bomBreakdown", "inventoryMerge", "technicalEvaluation", "productionTask", "workshopScheduling", "settlement", "payment", "inputInvoice", "auxiliaryFees", "supplierRelations", "taskSystem", "settings", "procurementSettings", "ledgerMaintenance", "permissions"];
const loading = ref(true);
const bootstrapAccess = ref(null);
const error = ref("");
const permissionRefreshConfirmOpen = ref(false);
const workspaceBusy = ref(false), pendingBusy = ref(false), pendingDirty = ref(false), pendingOpen = ref(false), pendingRef = ref(null);
const pageBusy = computed(() => workspaceBusy.value || pendingBusy.value);
const navigationChecking = ref(false);
const ledgerSwitching = ref(false);
const ledgerError = ref("");
const lastInvalidLedgerUrl = ref("");
const discardConfirmOpen = ref(false);
const discardConfirmMessage = ref("当前页面的修改尚未保存，离开后本次修改不会保留。");
const topbarRef = ref(null);
const proxyStopping = ref(false);
const pageDirty = computed(() => businessDirty.value || pendingDirty.value);

const procurementIdentity = computed(() => loading.value ? "" : loginSessionIdentityKey(session.value));
const procurementBusiness = useProcurementState(procurementIdentity, feedback);
provide(procurementBusinessKey, procurementBusiness);

let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let disposed = false;
let refreshSequence = 0;
let pendingDiscardAction = null;
let pendingDiscardCleanup = null;
let pendingDiscardInPlace = false;
let historyRestoreTargetIndex = null;
let queuedHistoryDelta = null;
let approvedHistoryUrl = null;
let historyCompletion = null;
let currentHistoryIndex = historyStateIndex();

if (currentHistoryIndex === null) {
  currentHistoryIndex = 0;
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "");
}
replaceCurrentPath(window.location.pathname + window.location.search + window.location.hash);


const canManageApp = computed(() => {
  const access = procurementBusiness.state.value.server?.access;
  return Number(access?.permissionsVersion) >= 2
    ? access.capabilities?.canManageSettings === true
    : Boolean(session.value?.canManageApp);
});
const visibleSidebarItems = computed(() => {
  const access=procurementBusiness.state.value.server?.access;
  const financeOnly=access?.capabilities?.canUseFinance===true && access?.capabilities?.viewTasks===false;
  return sidebarItems.filter(item => (!financeOnly || item.id==='settlement') && (item.id !== 'settings' || canManageApp.value));
});
const settingItems = computed(() => {
  const items = [{ id: "organization", label: "组织架构", path: SETTINGS_ORGANIZATION_PATH, icon: Building2 }];
  if (session.value?.canUseSystemAdmin) items.push({ id: "handover", label: "离职交接", path: SETTINGS_HANDOVER_PATH, icon: UserX });
  return items;
});

const activeSidebarItemId = computed(() => {
  if (["purchaseTasks", "bomBreakdown", "inventoryMerge", "technicalEvaluation", "productionTask"].includes(currentPage.value)) return "purchaseTasks";
  if (["settlement", "payment", "inputInvoice", "auxiliaryFees"].includes(currentPage.value)) return "settlement";
  if (["settings", "procurementSettings", "ledgerMaintenance", "permissions"].includes(currentPage.value)) return "settings";
  return currentPage.value;
});

function normalizedPath(pathname) {
  const path = String(pathname || "");
  if (!path.startsWith(APP_PATH)) return path;
  return `${path.replace(/\/+/g, "/").replace(/\/+$/, "")}/`;
}

function resolvePage(pathname) {
  const normalized = normalizedPath(pathname);
  const matched = Object.entries(PAGE_PATHS).find(([, path]) => path === normalized);
  return matched?.[0] || "purchaseTasks";
}

function normalizedHistoryState(state) {
  return state && typeof state === "object" ? state : {};
}

function historyStateIndex(state = window.history.state) {
  const value = Number(normalizedHistoryState(state)[HISTORY_INDEX_KEY]);
  return Number.isInteger(value) ? value : null;
}

function redirectToLogin(message = "") {
  clearLoginSession();
  const params = new URLSearchParams();
  if (message) params.set("error", message);
  window.location.assign(params.toString() ? `/auth/?${params.toString()}` : "/auth/");
}

function isAuthenticationError(reason) {
  const status = Number(reason?.status || 0);
  const message = reason instanceof Error ? reason.message : "";
  return status === 401 || status === 403 || message.includes("Missing auth token") || message.includes("登录已失效");
}

async function refresh() {
  const request = ++refreshSequence;
  preloadCurrentPage();
  loading.value = true;
  error.value = "";
  const cachedSession = loadLoginSession();
  try {
    const validated = await validateLoginSession(cachedSession);
    if (request !== refreshSequence || disposed) return;
    const bootstrap = await procurementBusiness.bootstrap();
    if (request !== refreshSequence || disposed) return;
    bootstrapAccess.value = bootstrap.access;
    const nextSession = { ...(cachedSession || {}), ...validated, ...bootstrap.session };
    procurementBusiness.seedBootstrap(bootstrap, loginSessionIdentityKey(nextSession));
    if (bootstrap.access?.capabilities?.canUseFinance === true && bootstrap.access?.capabilities?.viewTasks === false
        && !['settlement','payment','inputInvoice','auxiliaryFees','permissions'].includes(currentPage.value)) {
      replaceCurrentPath(accountPath(PAGE_PATHS.payment));
    }
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    saveLoginSession(nextSession);
  } catch (reason) {
    if (request !== refreshSequence || disposed) return;
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
      return;
    }
    error.value = reason instanceof Error ? reason.message : "页面加载失败";
  } finally {
    if (request === refreshSequence && !disposed) loading.value = false;
  }
}

function preloadCurrentPage() {
  const page = currentPage.value;
  const view = workspaceView(page, window.location.search, true);
  const loaders = {
    plan:()=>import("./workspaces/PlanWorkspace.vue"),stock:()=>import("./workspaces/StockWorkspace.vue"),
    workflow:()=>import("./workspaces/WorkflowWorkspace.vue"),progress:()=>import("./workspaces/ProgressWorkspace.vue"),
  };
  const pageLoaders = {
    workshopScheduling:()=>import("./workspaces/WorkshopSchedulingWorkspace.vue"),
    settlement:()=>import("./workspaces/SettlementWorkspace.vue"),
    payment:()=>import("./workspaces/SettlementWorkspace.vue"),
    inputInvoice:()=>import("./workspaces/SettlementWorkspace.vue"),
    auxiliaryFees:()=>import("./workspaces/SettlementWorkspace.vue"),
    supplierRelations:()=>import("./workspaces/SupplierRelationsWorkspace.vue"),
    taskSystem:()=>import("./workspaces/TaskSystemWorkspace.vue"),
    settings:()=>import("./workspaces/ProcurementSettingsWorkspace.vue"),
    procurementSettings:()=>import("./workspaces/ProcurementSettingsWorkspace.vue"),
    ledgerMaintenance:()=>import("./workspaces/ProcurementSettingsWorkspace.vue"),
    permissions:()=>import("./workspaces/ProcurementSettingsWorkspace.vue"),
  };
  const load = pageLoaders[page] || loaders[view];
  if (load) void load().catch(()=>{});
}

function navigate(item) {
  if (!item?.path) return;
  requestLeave(() => performNavigation(item.path));
}

function isBusinessPath(pathname) {
  return String(pathname || "").startsWith(APP_PATH) && resolvePage(pathname) !== "permissions";
}

function validLedger(value) {
  return validLedgerScope(procurementBusiness.state.value.server?.ledgers, value);
}

function accountPath(path, account = procurementBusiness.state.value.context?.account, force = false) {
  const target = new URL(path, window.location.origin);
  if (!isBusinessPath(target.pathname) || ["ledgerMaintenance", "supplierRelations", "workshopScheduling"].includes(resolvePage(target.pathname))) target.searchParams.delete("ledgerId");
  else if (account && validLedger(account) && (force || !target.searchParams.has("ledgerId"))) target.searchParams.set("ledgerId", account);
  return target.pathname + target.search + target.hash;
}

function replaceCurrentPath(path) {
  path = normalizeWorkspaceLocation(path, true);
  const current = window.location.pathname + window.location.search + window.location.hash;
  if (path !== current) window.history.replaceState(normalizedHistoryState(window.history.state), "", path);
  currentPage.value = resolvePage(window.location.pathname);
  currentSearch.value = window.location.search;
  currentUrl.value = window.location.pathname + window.location.search + window.location.hash;
}

function syncLedgerFromUrl() {
  if (loading.value || procurementBusiness.loading.value || !procurementBusiness.ready.value) return;
  const target = new URL(currentUrl.value, window.location.origin);
  const page = resolvePage(target.pathname);
  if (page === "permissions") {
    if (target.searchParams.has("ledgerId")) {
      target.searchParams.delete("ledgerId");
      replaceCurrentPath(target.pathname + target.search + target.hash);
    }
    return;
  }
  if (["ledgerMaintenance", "supplierRelations", "workshopScheduling"].includes(page)) {
    if (target.searchParams.has("ledgerId")) {
      target.searchParams.delete("ledgerId");
      replaceCurrentPath(target.pathname + target.search + target.hash);
    }
    return;
  }
  const hasLedger = target.searchParams.has("ledgerId");
  const requested = target.searchParams.get("ledgerId");
  const current = procurementBusiness.state.value.context?.account;
  if (hasLedger && validLedger(requested)) {
    if (current !== requested) {
      procurementRef.value?.discard();
      businessDirty.value = false;
      procurementBusiness.applyAccount(requested);
    }
    lastInvalidLedgerUrl.value = "";
    return;
  }
  const fallback = resolveLedgerScope(procurementBusiness.state.value.server?.ledgers, current);
  if (current !== fallback) {
    procurementRef.value?.discard();
    businessDirty.value = false;
    procurementBusiness.applyAccount(fallback);
  }
  if (fallback) target.searchParams.set("ledgerId", fallback);
  else target.searchParams.delete("ledgerId");
  if (hasLedger && lastInvalidLedgerUrl.value !== currentUrl.value) {
    lastInvalidLedgerUrl.value = currentUrl.value;
    feedback.warning(fallback
      ? "链接中的账套无效或已停用，已回退到默认账套。"
      : "链接中的账套无效或已停用，请在设置中维护可用账套。", { duration: 5200 });
  }
  const nextPath = target.pathname + target.search + target.hash;
  if (nextPath !== currentUrl.value) replaceCurrentPath(nextPath);
}

async function selectLedger(account) {
  const next = String(account || "");
  if (!validLedger(next) || next === procurementBusiness.state.value.context?.account || ledgerSwitching.value) return;
  requestLeave(async () => {
    ledgerSwitching.value = true;
    ledgerError.value = "";
    try {
      await procurementBusiness.preferences({ context: { account: next } });
      procurementRef.value?.discard();
      businessDirty.value = false;
      procurementBusiness.applyAccount(next);
      const target=new URL(accountPath(currentUrl.value,next,true),window.location.origin);
      target.searchParams.set('page','1');
      for(const key of ['task','node','purchase','purchaseView','item'])target.searchParams.delete(key);
      const nextPath=target.pathname+target.search+target.hash;
      currentHistoryIndex += 1;
      window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", nextPath);
      currentPage.value = resolvePage(window.location.pathname);
      currentSearch.value = window.location.search;
      currentUrl.value = window.location.pathname + window.location.search + window.location.hash;
    } catch (reason) {
      ledgerError.value = reason?.message || "默认账套保存失败，请重试。";
    } finally {
      ledgerSwitching.value = false;
    }
  });
}

function performNavigation(path, replace = false) {
  if (!path.startsWith(APP_PATH)) {
    window.location.assign(path);
    return;
  }
  const target = new URL(normalizeWorkspaceLocation(accountPath(path), true), window.location.origin);
  const nextPath = target.pathname + target.search + target.hash;
  if (window.location.pathname + window.location.search + window.location.hash !== nextPath) {
    if (!replace) currentHistoryIndex += 1;
    window.history[replace ? "replaceState" : "pushState"]({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", nextPath);
  }
  currentPage.value = resolvePage(target.pathname);
  currentSearch.value = target.search;
  currentUrl.value = nextPath;
  window.scrollTo({ top: 0, behavior: "auto" });
}

async function completeEmbeddedNavigation(action, discard = false) {
  const workspace = procurementRef.value, identity = procurementIdentity.value;
  navigationChecking.value = true;
  try {
    await workspace?.prepareLeave?.({ discard });
    if (disposed || procurementRef.value !== workspace || procurementIdentity.value !== identity) return;
    if (discard) { businessDirty.value = false; discardConfirmOpen.value = false; }
    await action();
    await nextTick();
  } catch (reason) {
    feedback.warning(reason?.message || "生产排程未确认离开，当前页面仍保留。", { duration: 5200 });
  } finally {
    navigationChecking.value = false;
    if (!disposed && procurementRef.value === workspace && currentPage.value === 'workshopScheduling') workspace?.resume?.();
  }
}

function requestLeave(action, options = {}) {
  if (navigationChecking.value) return false;
  if (pageBusy.value) {
    feedback.warning("正在保存，请完成后再离开。", { duration: 4200 });
    return false;
  }
  if (discardConfirmOpen.value || permissionRefreshConfirmOpen.value) return false;
  const originalAction = action;
  if (!options.inPlace) action = () => { pendingRef.value?.discard(); return originalAction(); };
  const dirty = options.inPlace ? options.dirty === true : (options.dirty ?? businessDirty.value) || pendingDirty.value;
  if (!dirty) {
    if (!options.inPlace && currentPage.value === 'workshopScheduling') void completeEmbeddedNavigation(action);
    else action();
    return true;
  }
  pendingDiscardAction = action;
  pendingDiscardCleanup = options.discard || null;
  pendingDiscardInPlace = Boolean(options.inPlace);
  discardConfirmMessage.value = options.message || "当前页面的修改尚未保存，离开后本次修改不会保留。";
  discardConfirmOpen.value = true;
  return true;
}

function requestPendingLeave(action, options = {}) {
  return requestLeave(action, { ...options, dirty:options.dirty ?? pendingDirty.value, inPlace:true });
}

function continueEditing() {
  if (navigationChecking.value) return;
  pendingDiscardAction = null;
  pendingDiscardCleanup = null;
  discardConfirmOpen.value = false;
}

function discardAndContinue() {
  if (navigationChecking.value) return;
  const action = pendingDiscardAction;
  const cleanup = pendingDiscardCleanup;
  if (!pendingDiscardInPlace && currentPage.value === 'workshopScheduling') {
    if (typeof action === 'function') void completeEmbeddedNavigation(async () => {
      pendingDiscardAction = null; pendingDiscardCleanup = null;
      await action();
    }, true);
    return;
  }
  pendingDiscardAction = null;
  pendingDiscardCleanup = null;
  discardConfirmOpen.value = false;
  if (cleanup) cleanup();
  else if (!pendingDiscardInPlace) {
    procurementRef.value?.discard();
    businessDirty.value = false;
  }
  if (typeof action === "function") action();
}


function handleSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (event?.detail?.remote && currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    window.location.reload();
    return;
  }
  currentIdentityKey = nextIdentityKey;
  session.value = nextSession ? { ...(session.value || {}), ...nextSession } : null;
}

function handleKeepAliveError(reason) {
  if (isAuthenticationError(reason)) redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
}

function traverseHistoryAfterRestore(delta) {
  if (currentPage.value === 'workshopScheduling') {
    return new Promise(resolve => {
      historyCompletion = resolve;
      if (historyRestoreTargetIndex !== null) queuedHistoryDelta = delta;
      else window.history.go(delta);
    });
  }
  if (historyRestoreTargetIndex !== null) {
    queuedHistoryDelta = delta;
    return;
  }
  window.history.go(delta);
}

function restoreCurrentHistoryEntry(nextIndex) {
  const delta = nextIndex - currentHistoryIndex;
  if (!delta) return 0;
  historyRestoreTargetIndex = currentHistoryIndex;
  window.history.go(-delta);
  return delta;
}

function currentPath() { return currentUrl.value; }

function handlePopState(event) {
  const nextIndex = historyStateIndex(event.state);
  if (historyRestoreTargetIndex !== null) {
    if (nextIndex === historyRestoreTargetIndex) {
      currentHistoryIndex = nextIndex;
      historyRestoreTargetIndex = null;
      const delta = queuedHistoryDelta;
      queuedHistoryDelta = null;
      if (delta) window.history.go(delta);
    } else if (nextIndex !== null) {
      window.history.go(historyRestoreTargetIndex - nextIndex);
    }
    return;
  }

  const nextUrl = window.location.pathname + window.location.search + window.location.hash;
  const presentationOnly = isSettingsPresentationNavigation(currentUrl.value, nextUrl, true);
  const guardOptions = procurementRef.value?.navigationGuardOptions?.(currentUrl.value, nextUrl);
  const navigationDirty = (guardOptions?.dirty ?? businessDirty.value) || pendingDirty.value;
  const proceed = action => () => { guardOptions?.onNavigate?.(); return action(); };
  const embeddedLeave = currentPage.value === 'workshopScheduling' && approvedHistoryUrl !== nextUrl;
  if (nextUrl !== currentUrl.value && approvedHistoryUrl !== nextUrl && (embeddedLeave || navigationChecking.value || pageBusy.value || (navigationDirty && (!presentationOnly || pendingDirty.value)))) {
    if (nextIndex !== null) {
      const delta = restoreCurrentHistoryEntry(nextIndex);
      if (delta && !discardConfirmOpen.value && !permissionRefreshConfirmOpen.value) requestLeave(proceed(() => { approvedHistoryUrl = nextUrl; return traverseHistoryAfterRestore(delta); }), guardOptions);
      return;
    }
    currentHistoryIndex += 1;
    window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", currentPath());
    requestLeave(proceed(() => { approvedHistoryUrl = nextUrl; window.history.back(); }), guardOptions);
    return;
  }
  if (nextIndex !== null) currentHistoryIndex = nextIndex;
  guardOptions?.onNavigate?.();
  replaceCurrentPath(window.location.pathname + window.location.search + window.location.hash);
  syncLedgerFromUrl();
  approvedHistoryUrl = null;
  const complete = historyCompletion; historyCompletion = null; complete?.();
}

function handleBeforeUnload(event) {
  if (!pageDirty.value && !pageBusy.value && !navigationChecking.value) return;
  event.preventDefault();
  event.returnValue = "";
}


async function handlePermissionsSaved() {
  try {
    const appSession = await apiGet("/api/procurement-management/session/");
    session.value = { ...(session.value || {}), ...appSession };
    saveLoginSession(session.value, { broadcast: false });
  } catch (reason) {
    if (isAuthenticationError(reason)) redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
  }
}

async function handleLedgerUpdated() {
  await procurementBusiness.reload({ preserveAccount: true });
}

async function logout() {
  requestLeave(async () => {
    try {
      await logoutLoginSession();
      window.location.assign("/auth/");
    } catch (reason) {
      feedback.error(reason instanceof Error ? reason.message : "退出失败");
    }
  });
}

async function stopProxy() {
  if (!session.value?.isProxying || proxyStopping.value) return;
  requestLeave(async () => {
    proxyStopping.value = true;
    try {
      const data = await apiPost("/api/auth/proxy/stop");
      const nextSession = { ...(loadLoginSession() || {}), ...(session.value || {}), ...data };
      session.value = nextSession;
      currentIdentityKey = loginSessionIdentityKey(nextSession);
      saveLoginSession(nextSession);
      window.location.reload();
    } catch (reason) {
      feedback.error(reason instanceof Error ? reason.message : "退出代理失败");
    } finally {
      proxyStopping.value = false;
    }
  });
}

function handlePermissionRefreshConfirmChange(value) { permissionRefreshConfirmOpen.value = Boolean(value); }

watch([
  () => procurementBusiness.ready.value,
  () => procurementBusiness.loading.value,
  () => procurementBusiness.state.value.context?.account,
  procurementIdentity,
  currentUrl,
], syncLedgerFromUrl, { immediate: true });

onMounted(async () => {
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  await nextTick();
  topbarRef.value?.$el?.querySelector?.(".platform-topbar-menu-button")?.setAttribute("aria-label", "打开导航菜单");
  await refresh();
  if (disposed) return;
  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: () => validateLoginSession(loadLoginSession()),
    onValidated: (validatedSession) => {
      const nextSession = { ...(loadLoginSession() || {}), ...validatedSession };
      const nextIdentityKey = loginSessionIdentityKey(nextSession);
      if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
        window.location.reload();
        return;
      }
      currentIdentityKey = nextIdentityKey;
      session.value = nextSession;
      saveLoginSession(nextSession, { broadcast: false });
    },
    onError: handleKeepAliveError,
  });
});

onBeforeUnmount(() => {
  disposed = true;
  window.removeEventListener("popstate", handlePopState);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div class="procurement-app min-h-screen bg-slate-100 text-slate-950" :class="{ 'is-portal-embedded': isPortalEmbedded }">
    <PlatformTopBar
      v-if="!isPortalEmbedded"
      ref="topbarRef"
      fixed
      brand-title="迈杰教育科技"
      :session="session"
      :setting-items="settingItems"
      :show-feedback-action="false"
      :show-menu-button="false"
      :proxy-stopping="proxyStopping"
      @navigate="navigate"
      @logout="logout"
      @stop-proxy="stopProxy"
    />

    <div class="procurement-sidebar-shell">
      <PlatformSidebar
        class="procurement-sidebar-navigation"
        module-title="迈杰采购订单管理"
        module-subtitle="采购协同工作台"
        :module-icon="ShoppingCart"
        :items="visibleSidebarItems"
        :active-item-id="activeSidebarItemId"
        @item-click="navigate"
      />
      <ProcurementLedgerSwitcher
        :state="procurementBusiness.state.value"
        :page="currentPage"
        :shared-scope-hint="supplyScopeHint"
        :loading="loading || procurementBusiness.loading.value"
        :load-error="procurementBusiness.loadError.value"
        :saving="procurementBusiness.busy.value"
        :busy="pageBusy"
        :switching="ledgerSwitching || discardConfirmOpen"
        :error="ledgerError"
        @select="selectLedger"
      />
    </div>

    <main class="procurement-main" :inert="pendingOpen ? true : undefined" :class="{'procurement-main-business':(businessPages.includes(currentPage)), 'procurement-main-tasks':purchaseTaskPages.includes(currentPage)}">
      <section v-if="loading" class="procurement-status-panel">
        <ProcurementLoadingState variant="page" label="正在加载工作台…" :request-key="currentUrl" />
      </section>
      <section v-else-if="error" class="procurement-status-panel procurement-status-error" role="alert">
        <div><p>{{ error }}</p><span>请检查登录状态或稍后重试。</span></div>
        <button type="button" class="procurement-button procurement-button-secondary" @click="refresh"><RotateCcw class="h-4 w-4" />重试</button>
      </section>

      <div v-else class="procurement-workspace">
        <ProcurementBusinessWorkspace v-if="businessPages.includes(currentPage)" ref="procurementRef" :identity="loginSessionIdentityKey(session)" :page="currentPage" :search="currentSearch" :suspended="discardConfirmOpen || navigationChecking || pendingOpen" :can-manage-app="canManageApp" :request-leave="requestLeave" @navigate="performNavigation" @dirty-change="businessDirty=$event" @busy-change="workspaceBusy=$event" @select-ledger="selectLedger" @permissions-saved="handlePermissionsSaved" @permission-confirm-change="handlePermissionRefreshConfirmChange" @ledgers-updated="handleLedgerUpdated" @auth-required="redirectToLogin('登录已失效，请重新登录')" />

      </div>
    </main>

    <FloatingPendingInbox ref="pendingRef" :identity="procurementIdentity" :access="procurementBusiness.ready.value ? procurementBusiness.state.value.server?.access : bootstrapAccess" :enabled="!loading && !error" :blocked="workspaceBusy || navigationChecking || discardConfirmOpen || permissionRefreshConfirmOpen" :suspended="discardConfirmOpen || navigationChecking" :request-leave="requestPendingLeave" @open-change="pendingOpen=$event" @dirty-change="pendingDirty=$event" @busy-change="pendingBusy=$event" />
    <ProcurementToastHost :notices="feedback.notices.value" @dismiss="feedback.dismiss" />
    <UnsavedChangesDialog :open="discardConfirmOpen" :busy="navigationChecking" :message="discardConfirmMessage" fallback-focus-selector=".platform-sidebar-item.active" @cancel="continueEditing" @confirm="discardAndContinue" />
  </div>
</template>
