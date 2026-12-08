<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, shallowRef, useTemplateRef, watch } from "vue";
import {
  BarChart3,
  BellRing,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  FilePlus2,
  Files,
  Lightbulb,
  LoaderCircle,
  ReceiptText,
  RotateCcw,
  Settings2,
  TriangleAlert,
  UserX,
} from "lucide-vue-next";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  PlatformSoftwareSuggestions,
  PlatformTopBar,
  startSessionKeepAlive,
  useSoftwareSuggestionsContext,
} from "@platform-ui";

import { apiDelete, apiGet, apiPatch, apiPost, apiUpload } from "@/api";
import ExpenseApplicationPage from "@/components/expense/ExpenseApplicationPage.vue";
import ExpenseApprovalsPage from "@/components/expense/ExpenseApprovalsPage.vue";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import ExpenseDocumentsPage from "@/components/expense/ExpenseDocumentsPage.vue";
import ExpenseReportsPage from "@/components/expense/ExpenseReportsPage.vue";
import ExpenseSettingsPage from "@/components/expense/ExpenseSettingsPage.vue";
import { useExpenseWorkspace } from "@/composables/useExpenseWorkspace";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  logoutLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/maijie-expense/";
const PAGE_PATHS = {
  application: APP_PATH,
  documents: `${APP_PATH}documents/`,
  approvals: `${APP_PATH}approvals/`,
  cc: `${APP_PATH}cc/`,
  reports: `${APP_PATH}reports/`,
  settings: `${APP_PATH}settings/`,
  suggestions: `${APP_PATH}suggestions/`,
};
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const SETTINGS_HANDOVER_PATH = "/auth/settings/handover";

const isPortalEmbedded = (() => {
  try {
    // The Portal owns the top bar for marked frames. Inactive tabs can start
    // with a zero-width viewport, so their width cannot identify the shell.
    return window.parent !== window
      && window.frameElement?.dataset.portalEmbed === "true";
  } catch {
    return false;
  }
})();

const workspace = useExpenseWorkspace();
const previewMode = import.meta.env.DEV && new URLSearchParams(window.location.search).get("preview") === "1";
const session = shallowRef(loadLoginSession());
const currentPage = shallowRef(resolvePage(window.location.pathname));
const loading = shallowRef(!previewMode);
const error = shallowRef("");
const accessDenied = shallowRef(false);
const actionError = shallowRef("");
const proxyStopping = shallowRef(false);
const mobileMenuOpen = shallowRef(false);
const topBarCloseKey = shallowRef(0);
const pageDirty = shallowRef(false);
const childBusy = shallowRef(false);
const operationBusy = shallowRef(false);
const pageBusy = computed(() => childBusy.value || operationBusy.value);
const suggestionsRef = shallowRef(null);
let editorGeneration = 0;
const discardConfirmOpen = shallowRef(false);
const applicationResetKey = shallowRef(0);
const editingClaim = shallowRef(null);
const documentTargetClaim = shallowRef(null);
const topbarRef = useTemplateRef("topbar");
let pendingAction = null;
let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let disposed = false;

if (previewMode) {
  session.value = {
    userId: "preview-user",
    name: "用户",
    canUseSystemAdmin: true,
    isProxying: false,
  };
}

const isProxying = computed(() => Boolean(session.value?.isProxying));
const canUseSystemAdmin = computed(() => Boolean(session.value?.canUseSystemAdmin));
const canApplyExpense = computed(() => session.value?.canApplyExpense !== false);
const canManageApp = computed(() => canUseSystemAdmin.value || Boolean(session.value?.canManageApp));
const showLogoutAction = computed(() => !isDingTalkEnvironment());
const pendingApprovalCount = computed(() => workspace.pendingApprovalCount.value);
let workspaceRefreshTimer = null;
async function refreshLists() {
  if (previewMode || disposed || accessDenied.value || document.hidden) return;
  try { await workspace.loadWorkspace(); } catch (reason) {
    if (reason?.code === "EXPENSE_ACCESS_REQUIRED") {
      accessDenied.value = true;
      error.value = reason.message;
      closeMobileMenu();
      return;
    }
    workspace.showNotification(reason?.message || "更新单据失败，请稍后刷新", "warning");
  }
}

const settingItems = computed(() => {
  const items = [{ id: "organization", label: "组织架构", path: SETTINGS_ORGANIZATION_PATH, icon: Building2 }];
  if (canUseSystemAdmin.value) items.push({ id: "handover", label: "离职交接", path: SETTINGS_HANDOVER_PATH, icon: UserX });
  return items;
});

const sidebarItems = computed(() => [
  ...(canApplyExpense.value ? [{ id: "application", label: "我要报销", path: PAGE_PATHS.application, icon: FilePlus2 }] : []),
  { id: "documents", label: "我的单据", path: PAGE_PATHS.documents, icon: Files },
  { id: "approvals", label: "待我审批", path: PAGE_PATHS.approvals, icon: ClipboardCheck, badge: pendingApprovalCount.value || undefined },
  ...(workspace.ccAccess.value.canView ? [{ id: "cc", label: "抄送给我", path: PAGE_PATHS.cc, icon: BellRing, badge: workspace.ccAccess.value.unreadCount || undefined }] : []),
  { id: "reports", label: "查询报表", path: PAGE_PATHS.reports, icon: BarChart3 },
  ...(canManageApp.value ? [{ id: "settings", label: "审批设置", path: PAGE_PATHS.settings, icon: Settings2 }] : []),
  { id: "suggestions", label: "本软件优化建议", path: PAGE_PATHS.suggestions, icon: Lightbulb },
]);
const desktopSidebarItems = computed(() => sidebarItems.value.map(item => item.id === "documents"
  ? { ...item, badge: workspace.returnedClaimCount.value ? `待修改 ${workspace.returnedClaimCount.value}` : undefined }
  : item));

function resolvePage(pathname) {
  const normalized = `${String(pathname || "").replace(/\/+$/, "")}/`;
  const match = Object.entries(PAGE_PATHS).find(([, path]) => path === normalized);
  return match?.[0] || "application";
}

function isDingTalkEnvironment() {
  if (/dingtalk/i.test(navigator.userAgent || "")) return true;
  const loginType = String(session.value?.loginType || "").trim().toLowerCase();
  if (["workbench", "free", "silent"].includes(loginType)) return true;
  const platform = window.dd?.env?.platform || window.DingTalkPC?.env?.platform || "";
  return Boolean(platform && platform !== "notInDingTalk");
}

function redirectToLogin(message = "") {
  clearLoginSession();
  const params = new URLSearchParams();
  if (message) params.set("error", message);
  window.location.assign(params.toString() ? `/auth/?${params}` : "/auth/");
}

function isAuthenticationError(reason) {
  const status = Number(reason?.status || 0);
  const message = reason instanceof Error ? reason.message : "";
  return status === 401 || message.includes("Missing auth token") || message.includes("登录已失效");
}

async function refresh() {
  if (previewMode) {
    loading.value = false;
    return;
  }
  loading.value = true;
  error.value = "";
  accessDenied.value = false;
  try {
    const cachedSession = loadLoginSession();
    const validated = await validateLoginSession(cachedSession);
    const appSession = await apiGet("/api/maijie-expense/session/");
    const nextSession = { ...(cachedSession || {}), ...validated, ...appSession, expenseDateRangeVersion: Number(appSession.expenseDateRangeVersion || 0),
      expenseMatterGroupsVersion: Number(appSession.expenseMatterGroupsVersion || 0), expenseRecipientsVersion: Number(appSession.expenseRecipientsVersion || 0), expenseAttributionVersion: Number(appSession.expenseAttributionVersion || 0), expenseCashSubjectVersion: Number(appSession.expenseCashSubjectVersion || 0),
      expenseAccountingSubjectVersion: Number(appSession.expenseAccountingSubjectVersion || 0),
      expenseAccountingSubjects: appSession.expenseAccountingSubjects,
      canApplyExpense: appSession.canApplyExpense !== false,
      expenseAccountingSubjectDefaults: appSession.expenseAccountingSubjectDefaults, invoiceTaxRulesVersion: Number(appSession.invoiceTaxRulesVersion || 0) };
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    saveLoginSession(nextSession);
    await workspace.loadWorkspace();
  } catch (reason) {
    if (reason?.code === "EXPENSE_ACCESS_REQUIRED") accessDenied.value = true;
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
      return;
    }
    error.value = reason instanceof Error ? reason.message : "页面加载失败";
  } finally {
    loading.value = false;
  }
}

function navigate(item) {
  if (!item?.path) return;
  closeMobileMenu();
  if (!item.path.startsWith(APP_PATH)) {
    requestLeave(() => window.location.assign(item.path));
    return;
  }
  requestLeave(() => performInternalNavigation(resolvePage(item.path), item.path));
}

function performInternalNavigation(page, path = PAGE_PATHS[page], { keepDocumentTarget = false } = {}) {
  editorGeneration += 1;
  pageDirty.value = false;
  childBusy.value = false;
  if (!keepDocumentTarget) documentTargetClaim.value = null;
  if (window.location.pathname !== path) window.history.pushState({}, "", path);
  currentPage.value = page;
  if (page !== "application") void refreshLists();
  window.scrollTo({ top: 0, behavior: "auto" });
}

async function handleViewDocument(claimNumber = "") {
  const target = [...workspace.claims.value, ...workspace.reportClaims.value].find((claim) => claim.claimNumber === claimNumber);
  if (!target) return;
  const generation = editorGeneration;
  let detail;
  try { detail = await workspace.loadClaimDetail(target.recordId); }
  catch (reason) { workspace.showNotification(reason?.message || "单据详情加载失败", "warning"); return; }
  if (disposed || generation !== editorGeneration) return;
  requestLeave(() => {
    documentTargetClaim.value = detail;
    performInternalNavigation("documents", PAGE_PATHS.documents, { keepDocumentTarget: true });
  });
}

function requestLeave(action) {
  if (pageBusy.value) {
    workspace.showNotification("正在处理，请完成后再离开。", "warning");
    return;
  }
  if (!pageDirty.value) {
    action();
    return;
  }
  pendingAction = action;
  discardConfirmOpen.value = true;
}

function navigateToSuggestions(path = PAGE_PATHS.suggestions) {
  let target;
  try {
    target = new URL(path, window.location.origin);
  } catch {
    target = new URL(PAGE_PATHS.suggestions, window.location.origin);
  }
  if (target.origin !== window.location.origin || target.pathname.replace(/\/+$/, "") !== PAGE_PATHS.suggestions.replace(/\/+$/, "")) return;
  requestLeave(() => {
    performInternalNavigation("suggestions", PAGE_PATHS.suggestions);
    nextTick(() => suggestionsRef.value?.navigate(target.href));
  });
}

useSoftwareSuggestionsContext("maijie-expense", navigateToSuggestions);

function continueEditing() {
  pendingAction = null;
  discardConfirmOpen.value = false;
}

function discardAndContinue() {
  if (pageBusy.value) return;
  const action = pendingAction;
  pendingAction = null;
  discardConfirmOpen.value = false;
  pageDirty.value = false;
  action?.();
}

async function handleSave(payload, complete) {
  if (!canApplyExpense.value) { complete?.({ ok: false, error: "没有申报权限，请联系报销管理员" }); return; }
  if (operationBusy.value) return;
  const generation = editorGeneration;
  const identity = currentIdentityKey;
  operationBusy.value = true;
  try {
    const item = await workspace.saveClaim(payload);
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey || currentPage.value !== "application") return;
    editingClaim.value = item;
    pageDirty.value = false;
    complete?.({ ok: true, item });
  } catch (reason) {
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey) return;
    complete?.({ ok: false, error: reason instanceof Error ? reason.message : "草稿保存失败" });
  } finally {
    operationBusy.value = false;
  }
}

async function handleSubmit(payload, complete) {
  if (!canApplyExpense.value) { complete?.({ ok: false, error: "没有申报权限，请联系报销管理员" }); return; }
  if (operationBusy.value) return;
  const generation = editorGeneration;
  const identity = currentIdentityKey;
  operationBusy.value = true;
  try {
    const item = await workspace.saveClaim(payload, { submit: true });
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey || currentPage.value !== "application") return;
    editingClaim.value = null;
    pageDirty.value = false;
    complete?.({ ok: true, item });
    performInternalNavigation("documents");
  } catch (reason) {
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey) return;
    complete?.({ ok: false, error: reason instanceof Error ? reason.message : "报销单提交失败" });
  } finally {
    operationBusy.value = false;
  }
}

function editClaim(claim) {
  if (!canApplyExpense.value) return;
  if (pageBusy.value) return;
  editingClaim.value = claim;
  pageDirty.value = false;
  performInternalNavigation("application");
}

function startNewClaim() {
  requestLeave(() => {
    editorGeneration += 1;
    editingClaim.value = null;
    applicationResetKey.value += 1;
    pageDirty.value = false;
  });
}

async function handleApprovalDecision({ claimId, decision, note = "", checklist = [], returnItems = [], ...context }, complete) {
  if (operationBusy.value) return;
  operationBusy.value = true;
  try {
    const item = await workspace.decideApproval(claimId, decision, note || (decision === "return" ? "请补充票据与费用说明" : ""), checklist, returnItems, context);
    complete?.({ ok: true, item });
  } catch (reason) {
    const error = reason instanceof Error ? reason.message : "审批操作失败";
    complete?.({ ok: false, error });
    workspace.showNotification(error, "warning");
  } finally {
    operationBusy.value = false;
  }
}

async function handleAddApprover({ claimId, userId, ...context }, complete) {
  if (operationBusy.value) return;
  operationBusy.value = true;
  try {
    const item = await workspace.addApprover(claimId, userId, context);
    complete?.({ ok: true, item });
  } catch (reason) {
    complete?.({ ok: false, error: reason instanceof Error ? reason.message : "新增审批人失败" });
  } finally {
    operationBusy.value = false;
  }
}

async function handleWithdraw(payload, complete) {
  if (operationBusy.value) { complete?.({ ok: false, error: "操作正在进行，请稍后重试" }); return; }
  const generation = editorGeneration;
  const identity = currentIdentityKey;
  operationBusy.value = true;
  try {
    const item = await workspace.withdrawClaim(payload);
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey) return;
    complete?.({ ok: true, item });
  } catch (reason) {
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey) return;
    complete?.({ ok: false, error: reason instanceof Error ? reason.message : "撤回失败，请重试" });
  } finally { operationBusy.value = false; }
}

async function handleDeleteClaim(claim, complete) {
  if (operationBusy.value) { complete?.({ ok: false, error: "操作正在进行，请稍后重试" }); return; }
  const generation = editorGeneration;
  const identity = currentIdentityKey;
  operationBusy.value = true;
  try {
    await workspace.deleteClaim(claim);
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey) return;
    complete?.({ ok: true });
  } catch (reason) {
    if (disposed || generation !== editorGeneration || identity !== currentIdentityKey) return;
    complete?.({ ok: false, error: reason instanceof Error ? reason.message : "删除失败，请重试" });
  } finally { operationBusy.value = false; }
}


function returnToPortal() {
  closeMobileMenu();
  requestLeave(() => window.location.assign("/"));
}

async function logout() {
  requestLeave(async () => {
    actionError.value = "";
    try {
      await logoutLoginSession();
      window.location.assign("/auth/");
    } catch (reason) {
      actionError.value = reason instanceof Error ? reason.message : "退出失败";
    }
  });
}

function stopProxy() {
  requestLeave(performStopProxy);
}

async function performStopProxy() {
  if (!isProxying.value || proxyStopping.value) return;
  proxyStopping.value = true;
  actionError.value = "";
  try {
    const data = await apiPost("/api/auth/proxy/stop");
    const nextSession = { ...(loadLoginSession() || {}), ...(session.value || {}), ...data };
    session.value = nextSession;
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    saveLoginSession(nextSession);
    window.location.reload();
  } catch (reason) {
    actionError.value = reason instanceof Error ? reason.message : "退出代理失败";
  } finally {
    proxyStopping.value = false;
  }
}

function toggleMobileMenu() {
  topBarCloseKey.value += 1;
  mobileMenuOpen.value = !mobileMenuOpen.value;
}

function closeMobileMenu() {
  mobileMenuOpen.value = false;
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

function handlePopState() {
  if (pageDirty.value || pageBusy.value) {
    window.history.pushState({}, "", PAGE_PATHS[currentPage.value]);
    requestLeave(() => window.history.back());
    return;
  }
  const nextPage = resolvePage(window.location.pathname);
  const sameSuggestionPage = nextPage === "suggestions" && currentPage.value === "suggestions";
  performInternalNavigation(nextPage);
  if (sameSuggestionPage) nextTick(() => suggestionsRef.value?.navigate(window.location.href));
  closeMobileMenu();
}

function handleBeforeUnload(event) {
  if (!pageDirty.value && !pageBusy.value) return;
  event.preventDefault();
  event.returnValue = "";
}

function handleKeydown(event) {
  if (event.key === "Escape") closeMobileMenu();
}

watch(mobileMenuOpen, (open) => document.body.classList.toggle("expense-mobile-menu-open", open));

onMounted(async () => {
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  await nextTick();
  const menuButton = topbarRef.value?.$el?.querySelector?.(".platform-topbar-menu-button");
  menuButton?.setAttribute("aria-label", "打开导航菜单");
  menuButton?.setAttribute("title", "打开导航菜单");
  await refresh();
  if (disposed || previewMode) return;
  window.addEventListener("focus", refreshLists);
  workspaceRefreshTimer = window.setInterval(refreshLists, 60000);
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
      // Auth renewal contains platform identity only. Keep the App capabilities
      // already loaded for this same identity; a changed identity reloads above.
      session.value = { ...(session.value || {}), ...nextSession };
      saveLoginSession(nextSession, { broadcast: false });
    },
    onError: (reason) => {
      if (isAuthenticationError(reason)) redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
    },
  });
});

onBeforeUnmount(() => {
  disposed = true;
  document.body.classList.remove("expense-mobile-menu-open");
  window.removeEventListener("keydown", handleKeydown);
  window.removeEventListener("popstate", handlePopState);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
  window.removeEventListener("focus", refreshLists);
  window.clearInterval(workspaceRefreshTimer);
});
</script>

<template>
  <div class="expense-app min-h-screen bg-slate-100 text-slate-950" :class="{ 'is-portal-embedded': isPortalEmbedded }">
    <PlatformTopBar
      v-if="!isPortalEmbedded"
      ref="topbar"
      fixed
      brand-title="迈杰教育科技"
      :session="session"
      :setting-items="settingItems"
      :show-logout-action="showLogoutAction"
      :show-menu-button="!accessDenied"
      :proxy-stopping="proxyStopping"
      :close-key="topBarCloseKey"
      suggestion-app-id="maijie-expense"
      @toggle-menu="toggleMobileMenu"
      @navigate="navigate"
      @suggestion-workspace-navigate="navigateToSuggestions"
      @logout="logout"
      @stop-proxy="stopProxy"
      @profile-open-change="(open) => open && closeMobileMenu()"
    />

    <PlatformSidebar
      v-if="!accessDenied"
      fixed
      module-title="财务报销"
      :module-icon="ReceiptText"
      :items="desktopSidebarItems"
      :active-item-id="currentPage"
      @item-click="navigate"
    />

    <div v-if="mobileMenuOpen" class="expense-mobile-sidebar-mask" aria-hidden="true" v-backdrop-dismiss="closeMobileMenu" />
    <div v-if="mobileMenuOpen" class="expense-mobile-sidebar-panel" role="dialog" aria-modal="true" aria-label="财务报销导航">
      <PlatformSidebar
        class="expense-mobile-sidebar"
        module-title="财务报销"
        :module-icon="ReceiptText"
        :items="sidebarItems"
        :active-item-id="currentPage"
        footer-label="返回上一级"
        @item-click="navigate"
        @footer-click="returnToPortal"
      />
    </div>

    <main class="expense-main" :class="{ 'expense-suggestions-main': currentPage === 'suggestions' }">
      <div v-if="actionError" class="mb-3 flex shrink-0 items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert"><TriangleAlert class="h-4 w-4" />{{ actionError }}</div>

      <section v-if="loading" class="expense-panel flex min-h-[120px] items-center justify-center gap-2 text-sm text-slate-500" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载报销工作台...</section>
      <section v-else-if="error" class="expense-panel flex min-h-[140px] flex-col items-center justify-center gap-3 px-5 text-center" role="alert">
        <TriangleAlert class="h-6 w-6 text-red-500" /><p class="text-sm text-red-700">{{ error }}</p>
        <div v-if="accessDenied" class="md:hidden">
          <button type="button" class="expense-button-secondary" @click="returnToPortal">返回工作台</button>
        </div>
        <button v-else type="button" class="expense-button-secondary" @click="refresh"><RotateCcw class="h-4 w-4" />重试</button>
      </section>

      <div v-else class="expense-workspace">
        <p v-if="currentPage === 'application' && !canApplyExpense" class="p-4 text-sm text-slate-500" role="status">没有申报权限，请联系报销管理员。可在“我的单据”中查看已有报销单。</p>
        <ExpenseApplicationPage v-else-if="currentPage === 'application'" :session="session" :claim="editingClaim" :reset-key="applicationResetKey" @dirty-change="pageDirty = $event" @busy-change="childBusy = $event" @save="handleSave" @submit="handleSubmit" @new-claim="startNewClaim" />
        <ExpenseDocumentsPage v-else-if="currentPage === 'documents'" :claims="workspace.claims.value" :open-claim="documentTargetClaim" :returned-count="workspace.returnedClaimCount.value" :return-notice-error="workspace.returnNoticeError.value" @refresh-return-notice="workspace.refreshReturnedClaimCount" @edit="editClaim" @dirty-change="pageDirty = $event" @busy-change="childBusy = $event" @withdraw="handleWithdraw" @delete="handleDeleteClaim" />
        <ExpenseApprovalsPage :accounting-subject-defaults="session.expenseAccountingSubjectDefaults" :accounting-subjects="session.expenseAccountingSubjects" @busy-change="childBusy = $event" v-else-if="currentPage === 'approvals'" :claims="workspace.approvals.value" @dirty-change="pageDirty = $event" @add-approver="handleAddApprover" @decide="handleApprovalDecision" @withdraw="handleWithdraw" />
        <ExpenseDocumentsPage v-else-if="currentPage === 'cc'" :claims="workspace.ccClaims.value" page-title="抄送给我" read-only-approval @read-cc="workspace.markCcRead" />
        <ExpenseReportsPage v-else-if="currentPage === 'reports'" :claims="workspace.reportClaims.value" :access="workspace.reportAccess.value" :session="session" @view-document="handleViewDocument" />
        <section v-else-if="currentPage === 'suggestions'" class="platform-suggestions-page">
          <PlatformSoftwareSuggestions ref="suggestionsRef"
            app-id="maijie-expense" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch"
            :api-upload="apiUpload" :api-delete="apiDelete" :suspended="discardConfirmOpen"
            @dirty-change="pageDirty = $event" @busy-change="childBusy = $event"
            @request-leave="requestLeave($event)" />
        </section>
        <ExpenseSettingsPage v-else :can-manage="canManageApp" @dirty-change="pageDirty = $event" @busy-change="childBusy = $event" @notify="(message, type) => workspace.showNotification(message, type)" />
      </div>
    </main>

    <Teleport to="body">
      <Transition name="expense-toast">
        <div v-if="workspace.notification.value" class="expense-toast" :class="workspace.notification.value.type === 'warning' ? 'expense-toast-warning' : ''" role="status">
          <CheckCircle2 class="h-4 w-4" />{{ workspace.notification.value.message }}
        </div>
      </Transition>
    </Teleport>

    <ExpenseConfirmDialog :open="discardConfirmOpen" @cancel="continueEditing" @confirm="discardAndContinue" />
  </div>
</template>
