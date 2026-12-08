<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  Boxes,
  LayoutDashboard,
  RotateCcw,
  ScanLine,
  Settings,
  Warehouse,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet, apiPut } from "@/api";
import {lazyView} from "@/components/common/lazyView.js";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import WarehouseOperationFeedback from '@/components/common/WarehouseOperationFeedback.vue';
import WarehouseToastHost from '@/components/common/WarehouseToastHost.vue';
import WarehouseConfirmDialog from '@/components/common/WarehouseConfirmDialog.vue';
import WarehouseSearchSelect from "@/components/common/WarehouseSearchSelect.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

import { useWarehouseStore, loadWarehouseWorkspace, clearWarehouseWorkspace } from "@/data/warehouseStore.js";
import {
  readWarehouseCompanyPreference,
  resolveStartupCompanyScope as resolveStartupCompanyScopeValue,
  saveWarehouseCompanyPreference,
} from "@/data/companyPreference.js";
import { PAGE_PATHS, warehouseRoute } from "@/data/warehouseRoutes.js";
import { createWarehouseToast, provideWarehouseToast } from "@/composables/useWarehouseToast.js";
import { createWarehouseConfirm, provideWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";

const { state: warehouseState, queries: warehouseQueries } = useWarehouseStore();
const feedback = provideWarehouseToast(createWarehouseToast());
const confirmation = provideWarehouseConfirm(createWarehouseConfirm());
const confirmationOpen = computed(() => confirmation.open.value);

const APP_PATH = "/warehouse-management/";
const INBOUND_PATH = PAGE_PATHS.inbound;
const OUTBOUND_PATH = PAGE_PATHS.outbound;
const INVENTORY_PATH = "/warehouse-management/inventory/";
const OPERATIONS_PATH = "/warehouse-management/operations/";
const SETTINGS_PATH = "/warehouse-management/settings/";
const HISTORY_INDEX_KEY = "__warehouseManagementHistoryIndex";
const WarehouseOverviewPage = lazyView(() => import('@/pages/WarehouseOverviewPage.vue'));
const WarehouseMovementPage = lazyView(() => import('@/pages/WarehouseMovementPage.vue'));
const PAGE_COMPONENTS = {
  overview: WarehouseOverviewPage,
  inbound: WarehouseMovementPage,
  outbound: WarehouseMovementPage,
  inventory: lazyView(() => import('@/pages/WarehouseInventoryPage.vue')),
  operations: lazyView(() => import('@/pages/WarehouseOperationsPage.vue')),
  settings: lazyView(() => import('@/pages/WarehouseSettingsPage.vue')),
};

const initialRoute = warehouseRoute(window.location.href);
if (initialRoute.path !== `${window.location.pathname}${window.location.search}${window.location.hash}`) window.history.replaceState(window.history.state, "", initialRoute.path);
const session = ref(loadLoginSession());
const currentPage = ref(resolvePage(window.location.pathname));
const initialSearchParams = new URLSearchParams(window.location.search);
const hasExplicitCompanyScope = initialSearchParams.has("companyId");
const companyId = ref(initialSearchParams.get("companyId") || "all");
const scopeLoading = ref(false);
const pageLoading = ref(false);
const pageLoadError = ref("");
const pageRevision = ref(0);
const loading = ref(true);
const error = ref("");
const actionError = ref("");
const businessPageDirty = ref(false);
const activeBusinessPage = ref(null);
// Company loading remounts the page; retain only this section's UI state.
const overviewSupportingState = ref(null);
watch(currentPage, () => { overviewSupportingState.value = null; });
const pageBusy = ref(false);
const settingsConfirmOpen = ref(false);
const discardConfirmOpen = ref(false);
const companyPreferenceError = ref("");
const companyPreferenceSaving = ref(false);
const companyPreferenceRetryable = ref(false);
const companyPreferenceRetryScope = ref("");

let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let disposed = false;
let pendingDiscardAction = null;
let historyRestoreTargetIndex = null;
let queuedHistoryDelta = null;
let currentHistoryIndex = historyStateIndex();
let scopeRequest = 0;
let pageRequest = 0;
let preferenceSaveSequence = 0;
let preferenceSaveChain = Promise.resolve();

if (currentHistoryIndex === null) {
  currentHistoryIndex = 0;
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "");
}

const canManageApp = computed(() => Boolean(session.value?.canManageApp));
const hasUnsavedChanges = computed(() => businessPageDirty.value);
const activeSettingsTab = ref(new URLSearchParams(window.location.search).get("tab") || "");
const isSettingsPage = computed(() => currentPage.value === "settings");
const isPermissionSettingsPage = computed(() => isSettingsPage.value && activeSettingsTab.value === "permissions");
const companyScopeLabel = computed(() => companyId.value === "all"
  ? "全部公司"
  : warehouseState.companies.find(company => company.id === companyId.value)?.name || "公司范围");
const activePageComponent = computed(() => PAGE_COMPONENTS[currentPage.value] || WarehouseOverviewPage);
const activePageProps = computed(() => ["inbound", "outbound"].includes(currentPage.value)
  ? { kind: currentPage.value }
  : currentPage.value === "overview" ? { supportingState: overviewSupportingState.value } : currentPage.value === 'settings' ? {canManage:canManageApp.value} : {});
const sidebarItems = computed(() => [
  {
    id: "overview",
    label: "仓储总览",
    path: APP_PATH,
    icon: LayoutDashboard,
  },
  {
    id: "inbound",
    label: "入库管理",
    path: INBOUND_PATH,
    icon: ArrowDownToLine,
  },
  {
    id: "outbound",
    label: "出库管理",
    path: OUTBOUND_PATH,
    icon: ArrowUpFromLine,
  },
  {
    id: "inventory",
    label: "库存台账",
    path: INVENTORY_PATH,
    icon: Boxes,
  },
  {
    id: "operations",
    label: "盘点与调拨",
    path: OPERATIONS_PATH,
    icon: ScanLine,
  },
  {
    id: "settings",
    label: "设置",
    path: SETTINGS_PATH,
    icon: Settings,
  },
]);
const activeSidebarItemId = computed(() => (
  isSettingsPage.value ? "settings" : currentPage.value
));

function resolvePage(pathname) {
  return warehouseRoute(pathname, window.location.origin).page;
}

function pathForPage(page) {
  return scopedPath(PAGE_PATHS[page] || APP_PATH);
}

function scopedPath(path, scope = companyId.value) {
  const url = new URL(path, window.location.origin);
  const normalized = new URL(warehouseRoute(url.href).path, window.location.origin);
  normalized.searchParams.set("companyId", scope);
  return `${normalized.pathname}${normalized.search}${normalized.hash}`;
}

function replaceScopeInUrl(scope) {
  const nextPath = scopedPath(window.location.href, scope);
  const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (nextPath !== currentPath) {
    window.history.replaceState(normalizedHistoryState(window.history.state), "", nextPath);
  }
}

async function resolveStartupCompanyScope() {
  try {
    return await resolveStartupCompanyScopeValue({
      hasExplicitCompanyScope,
      explicitCompanyId: companyId.value,
      readPreference: () => readWarehouseCompanyPreference(apiGet),
      listCompanies: () => apiGet("/api/warehouse-management/master-data/companies"),
    });
  } catch (reason) {
    companyPreferenceRetryable.value = false;
    companyPreferenceError.value = `默认公司范围读取失败，已使用全部公司：${reason?.message || "请稍后重试"}`;
    return "all";
  }
}

function persistCompanyPreference(scope) {
  const sequence = ++preferenceSaveSequence;
  const identityKey = currentIdentityKey;
  companyPreferenceError.value = "";
  companyPreferenceRetryable.value = false;
  companyPreferenceRetryScope.value = scope;
  companyPreferenceSaving.value = true;
  const request = preferenceSaveChain
    .catch(() => {})
    .then(() => identityKey === currentIdentityKey
      ? saveWarehouseCompanyPreference(apiPut, scope)
      : null);
  preferenceSaveChain = request.catch(() => {});
  request.catch((reason) => {
    if (sequence !== preferenceSaveSequence) return;
    companyPreferenceRetryable.value = true;
    companyPreferenceError.value = `默认公司范围保存失败，当前范围未回滚：${reason?.message || "请点击重试"}`;
  }).finally(() => {
    if (sequence === preferenceSaveSequence) companyPreferenceSaving.value = false;
  });
}

function retryCompanyPreference() {
  if (companyPreferenceRetryScope.value) persistCompanyPreference(companyPreferenceRetryScope.value);
}

function preloadPageComponent(page = currentPage.value) {
  const component = PAGE_COMPONENTS[page] || WarehouseOverviewPage;
  // The async component keeps ownership of its visible error and retry UI.
  void component.preload().catch(() => {});
}

async function loadCompany(scope) {
  const sequence = ++scopeRequest;
  pageRequest += 1;
  companyId.value = scope;
  scopeLoading.value = true;
  pageLoading.value = false;
  pageLoadError.value = "";
  businessPageDirty.value = false;
  actionError.value = "";
  preloadPageComponent();
  try { await loadWarehouseWorkspace(scope, currentPage.value); }
  catch(reason) { if (sequence === scopeRequest) actionError.value = reason.message || "公司数据加载失败，请重试"; }
  finally { if (sequence === scopeRequest) scopeLoading.value = false; }
}

async function loadPageData(scope, page) {
  const sequence = ++pageRequest;
  pageLoading.value = true;
  pageLoadError.value = "";
  preloadPageComponent(page);
  try {
    await loadWarehouseWorkspace(scope, page);
  } catch (reason) {
    if (sequence === pageRequest) pageLoadError.value = reason.message || "当前页面数据加载失败";
  } finally {
    if (sequence === pageRequest) pageLoading.value = false;
  }
}

function needsWarehouseWorkspace(page = currentPage.value) {
  return true;
}

function fetchCompanyOptions(params) {
  return warehouseQueries.suggestions('master-data/companies', { candidateField: 'name', ...params });
}

function selectCompany(scope) {
  scope = String(scope || "all");
  if (scope === companyId.value) return;
  requestPageAction(() => {
    currentHistoryIndex += 1;
    window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", scopedPath(window.location.href,scope));
    loadCompany(scope);
    persistCompanyPreference(scope);
  });
}

function normalizedHistoryState(state) {
  return state && typeof state === "object" ? state : {};
}

function historyStateIndex(state = window.history.state) {
  const value = Number(normalizedHistoryState(state)[HISTORY_INDEX_KEY]);
  return Number.isInteger(value) ? value : null;
}

function redirectToLogin(message = "") {
  clearWarehouseWorkspace();
  clearLoginSession();
  const params = new URLSearchParams();
  if (message) params.set("error", message);
  window.location.assign(params.toString() ? `/auth/?${params.toString()}` : "/auth/");
}

function isAuthenticationError(reason) {
  const status = Number(reason?.status || 0);
  const message = reason instanceof Error ? reason.message : "";
  return status === 401
    || status === 403
    || message.includes("Missing auth token")
    || message.includes("登录已失效");
}

async function refresh() {
  loading.value = true;
  overviewSupportingState.value = null;
  error.value = "";
  actionError.value = "";
  pageLoadError.value = "";
  const cachedSession = loadLoginSession();
  try {
    const validated = await validateLoginSession(cachedSession);
    const appSession = await apiGet("/api/warehouse-management/session/");
    const nextSession = {
      ...(cachedSession || {}),
      ...validated,
      ...appSession,
    };
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    saveLoginSession(nextSession);
    const startupScope = await resolveStartupCompanyScope();
    companyId.value = startupScope;
    if (!hasExplicitCompanyScope) replaceScopeInUrl(startupScope);
    preloadPageComponent();
    if (needsWarehouseWorkspace()) await loadWarehouseWorkspace(startupScope, currentPage.value);
  } catch (reason) {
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
  const targetPage = item.path.startsWith(APP_PATH) ? resolvePage(item.path) : "";
  if (targetPage && targetPage === currentPage.value && !new URL(item.path, window.location.origin).search) return;
  requestPageAction(() => performNavigation(item));
}

function performNavigation(item) {
  actionError.value = "";
  if (!item.path.startsWith(APP_PATH)) {
    window.location.assign(item.path);
    return;
  }
  currentHistoryIndex += 1;
  const requestedCompany = new URL(item.path, window.location.origin).searchParams.get("companyId") || companyId.value;
  const targetPage = resolvePage(item.path);
  window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", scopedPath(item.path, requestedCompany));
  currentPage.value = targetPage;
  pageRevision.value += 1;
  if (requestedCompany !== companyId.value) loadCompany(requestedCompany);
  else if (needsWarehouseWorkspace(targetPage)) loadPageData(requestedCompany, targetPage);
  else { pageRequest += 1; pageLoading.value = false; pageLoadError.value = ""; }
}

function requestPageAction(action) {
  if (pageBusy.value || scopeLoading.value || pageLoading.value || warehouseState.workingCount > 0) {
    actionError.value = scopeLoading.value ? '正在切换公司，请稍候再离开。'
      : pageLoading.value ? '正在加载页面数据，请稍候再离开。'
      : warehouseState.operation?.phase === 'refreshing' ? '操作已成功，正在刷新数据，请稍候再离开。'
      : '正在提交当前业务，请完成后再离开。';
    feedback.warning(actionError.value, { duration: 4200 });
    return false;
  }
  if (discardConfirmOpen.value || settingsConfirmOpen.value) return false;
  if (!hasUnsavedChanges.value) {
    action();
    return true;
  }
  pendingDiscardAction = action;
  discardConfirmOpen.value = true;
  return true;
}

function continueEditing() {
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
}

function discardAndContinue() {
  const action = pendingDiscardAction;
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
  businessPageDirty.value = false;
  activeBusinessPage.value?.discardPendingChanges?.();
  if (typeof action === "function") action();
}

async function handlePermissionsSaved() {
  actionError.value = "";
  try {
    const appSession = await apiGet("/api/warehouse-management/session/");
    const nextSession = { ...(session.value || {}), ...appSession };
    session.value = nextSession;
    saveLoginSession(nextSession, { broadcast: false });
  } catch (reason) {
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
    }
  }
}

function handlePageSaved(data) {
  if (isPermissionSettingsPage.value) handlePermissionsSaved(data);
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
  if (isAuthenticationError(reason)) {
    redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
  }
}

function traverseHistoryAfterRestore(delta) {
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

  const nextPage = resolvePage(window.location.pathname);
  const nextCompany = new URLSearchParams(window.location.search).get("companyId") || "all";
  if (hasUnsavedChanges.value || pageBusy.value || scopeLoading.value) {
    if (nextIndex !== null) {
      const delta = restoreCurrentHistoryEntry(nextIndex);
      if (delta && !discardConfirmOpen.value && !settingsConfirmOpen.value) {
        requestPageAction(() => traverseHistoryAfterRestore(delta));
      }
      return;
    }
    currentHistoryIndex += 1;
    window.history.pushState(
      { [HISTORY_INDEX_KEY]: currentHistoryIndex },
      "",
      pathForPage(currentPage.value),
    );
    requestPageAction(() => window.history.back());
    return;
  }

  if (nextIndex !== null) currentHistoryIndex = nextIndex;
  currentPage.value = nextPage;
  pageRevision.value += 1;
  if (nextCompany !== companyId.value) loadCompany(nextCompany);
  else if (needsWarehouseWorkspace(nextPage)) loadPageData(nextCompany, nextPage);
  else { pageRequest += 1; pageLoading.value = false; pageLoadError.value = ""; }
}

function handleBeforeUnload(event) {
  if (!hasUnsavedChanges.value && !pageBusy.value) return;
  event.preventDefault();
  event.returnValue = "";
}

onMounted(async () => {
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);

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
  <div class="min-h-screen bg-[#eef3f9] text-slate-950" :inert="confirmationOpen ? true : undefined">
    <div class="wm-sidebar-shell">
      <PlatformSidebar
        class="wm-sidebar-navigation"
        module-title="仓储管理"
        module-subtitle="应用模块"
        :module-icon="Warehouse"
        :items="sidebarItems"
        :active-item-id="activeSidebarItemId"
        @item-click="navigate"
      />
      <div class="wm-company-switcher" role="group" aria-label="公司范围选择">
        <label for="wm-company-scope">当前公司</label>
        <WarehouseSearchSelect
          id="wm-company-scope"
          :model-value="companyId"
          placeholder="全部公司"
          :selected-label="companyScopeLabel"
          aria-label="公司范围"
          :options="[{ value: 'all', label: '全部公司' }, ...warehouseState.companies.map(company => ({ value: company.id, label: `${company.name}${company.status === '停用' ? '（停用）' : ''}` }))]"
          :fetch-options="fetchCompanyOptions"
          :disabled="loading || scopeLoading || pageBusy || isPermissionSettingsPage" :disabled-reason="(loading || scopeLoading || pageBusy ? ((loading || scopeLoading ? ((loading ? ('正在加载数据，请稍候') : ('正在切换公司，请稍候'))) : ('正在办理当前业务，请稍候'))) : ('权限分配属于整个 App，不按公司切换'))"
          @update:model-value="selectCompany"
        />
        <p id="wm-company-scope-hint">{{ isPermissionSettingsPage ? '权限分配为全应用范围，不受公司筛选影响。' : '公司仅筛选业务，权限按整个应用生效。' }}</p>
        <p v-if="companyPreferenceSaving" class="wm-company-preference-status" role="status">正在保存默认公司范围...</p>
        <p v-if="companyPreferenceError" class="wm-company-preference-error" role="alert">
          {{ companyPreferenceError }}
          <button v-if="companyPreferenceRetryable" type="button" class="wm-link-button" @click="retryCompanyPreference">重试</button>
        </p>
      </div>
    </div>

    <main class="app-main min-w-0">
      <div :class="isSettingsPage ? 'app-settings-shell' : 'app-workspace-shell'">
        <div
          id="app-settings-panel"
          class="app-workspace-content"
          :role="isSettingsPage ? 'tabpanel' : undefined"
          :aria-label="isSettingsPage ? '仓储设置' : undefined"
        >
          <div v-if="actionError" class="app-action-error" role="alert">
            {{ actionError }}
          </div>
          <WarehouseOperationFeedback v-if="!pageBusy && !loading && !scopeLoading" :busy="warehouseState.workingCount > 0" />
          <WarehouseToastHost :notices="feedback.notices.value" @dismiss="feedback.dismiss" />

          <WarehouseLoadingState v-if="loading || scopeLoading" label="正在加载..." :request-key="`${companyId}:${currentPage}`" />

          <WarehouseLoadingState v-else-if="pageLoading" label="正在加载当前页面…" :request-key="`${companyId}:${currentPage}`" />

          <div v-else-if="pageLoadError" class="app-state-card app-state-card-error" role="alert">
            <span>{{ pageLoadError }}</span>
            <button type="button" class="app-retry-button" @click="loadPageData(companyId, currentPage)">
              <RotateCcw class="h-4 w-4" />重新加载当前页面
            </button>
          </div>

          <div v-else-if="error" class="app-state-card app-state-card-error" role="alert">
            <span>{{ error }}</span>
            <button type="button" class="app-retry-button" @click="refresh">
              <RotateCcw class="h-4 w-4" />
              重试
            </button>
          </div>

          <div v-else-if="warehouseState.loadError && !warehouseState.meta.loaded" class="app-state-card app-state-card-error" role="alert">
            <span>{{ warehouseState.loadError }}</span>
            <button type="button" class="app-retry-button" @click="loadCompany(companyId)"><RotateCcw class="h-4 w-4" />重新加载公司数据</button>
          </div>

          <component
            :is="activePageComponent"
            v-bind="activePageProps"
            :key="`${currentPage}:${companyId}:${pageRevision}`"
            v-else
            ref="activeBusinessPage"
            @dirty-change="businessPageDirty = Boolean($event)"
            @busy-change="pageBusy = Boolean($event)"
            @confirm-open-change="settingsConfirmOpen = Boolean($event)"
            @settings-tab-change="activeSettingsTab = $event"
            @saved="handlePageSaved"
            @navigate="navigate"
            @supporting-state-change="overviewSupportingState = $event"
          />
        </div>
      </div>
    </main>

    <UnsavedChangesDialog
      :open="discardConfirmOpen"
      :message="'当前设置或业务表单尚未保存，离开后本次修改不会保留。'"
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />

    <WarehouseConfirmDialog
      :open="confirmation.open.value"
      :title="confirmation.descriptor.value.title"
      :message="confirmation.descriptor.value.message"
      :tone="confirmation.descriptor.value.tone"
      :confirm-text="confirmation.descriptor.value.confirmText"
      :cancel-text="confirmation.descriptor.value.cancelText"
      :summary="confirmation.descriptor.value.summary"
      :error="confirmation.descriptor.value.error"
      :busy="confirmation.busy.value"
      @cancel="confirmation.cancel"
      @confirm="confirmation.confirm"
    />
  </div>
</template>

<style src="./styles/workspace.css"></style>
