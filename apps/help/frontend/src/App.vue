<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  HandHelping,
  ListTodo,
  LoaderCircle,
  RotateCcw,
  Settings,
  ShieldAlert,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  PlatformSoftwareSuggestions,
  useSoftwareSuggestionsContext,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import { Lightbulb } from "@lucide/vue";
import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";
import HelpDetailPage from "@/components/help/HelpDetailPage.vue";
import HelpFormPage from "@/components/help/HelpFormPage.vue";
import HelpListPage from "@/components/help/HelpListPage.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { HELP_WORKFLOW_STATES } from "@/lib/help";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/help/";
const NEW_PATH = "/help/new/";
const PERMISSION_SETTINGS_PATH = "/help/settings/permissions/";
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const HISTORY_INDEX_KEY = "__helpHistoryIndex";
const HISTORY_FROM_PATH_KEY = "__helpFromPath";
const BUNDLE_CHECK_QUERY = "__help_bundle_check";
const GLOBAL_HELP_WORKFLOW_CHANGED_EVENT = "platform-help-workflow-changed";
const helpScopeValues = new Set(["responsible", "participating", "mine", "all"]);
const helpPrimaryTabValues = new Set(["responsible", "participating", "mine", "confirm", "helping", "all"]);
const helpListQueryKeys = [
  "view",
  "scope",
  "stage",
  "q",
  "category",
  "requester",
  "helper",
  "year",
  "month",
  "day",
  "page",
  "recycle",
];

const session = ref(loadLoginSession());
const currentRoute = ref(resolveRoute(window.location.pathname));
const loading = ref(true);
const error = ref("");
const actionError = ref("");
const mobileMenuOpen = ref(false);
const permissionDirty = ref(false);
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const suggestionsBusy = ref(false);
useSoftwareSuggestionsContext("help", path => requestDirtyAction(() => {
  performInternalNavigation(new URL(path, window.location.origin).pathname);
  nextTick(() => suggestionsRef.value?.navigate(path));
}));
const permissionRefreshConfirmOpen = ref(false);
const formDirty = ref(false);
const formSaving = ref(false);
const formPartialSave = ref(false);
const drawerEditing = ref(currentRoute.value.name === "edit");
const detailDeleting = ref(false);
const discardConfirmOpen = ref(false);
const discardConfirmMessage = ref("当前页面的修改尚未保存，离开后本次修改不会保留。");
const workflowStateValues = new Set(HELP_WORKFLOW_STATES.map((item) => item.value));
function normalizeWorkflowStates(value) {
  const rawValues = Array.isArray(value) ? value : String(value || "").split(",");
  const firstValidValue = rawValues
    .map((item) => String(item || "").trim().toLowerCase())
    .find((item) => workflowStateValues.has(item));
  return firstValidValue ? [firstValidValue] : [];
}
const initialListUrlState = listStateFromSearch(window.location.search);
const helpListState = reactive({
  tabId: initialListUrlState.tabId,
  page: initialListUrlState.page,
  keyword: initialListUrlState.keyword,
  scope: initialListUrlState.scope,
  recycle: initialListUrlState.recycle,
  workflowStates: initialListUrlState.workflowStates,
  needsConfirmation: initialListUrlState.needsConfirmation,
  categoryFilter: initialListUrlState.categoryFilter,
  requesterFilter: initialListUrlState.requesterFilter,
  helperFilter: initialListUrlState.helperFilter,
  expectedYear: initialListUrlState.expectedYear,
  expectedMonth: initialListUrlState.expectedMonth,
  expectedDay: initialListUrlState.expectedDay,
  explicit: initialListUrlState.explicit,
});
const helpListRefreshVersion = ref(0);

let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let disposed = false;
let pendingDiscardAction = null;
let historyRestoreTargetIndex = null;
let queuedHistoryDelta = null;
let pendingHistoryRestoreAction = null;
let pendingListFocusItemId = "";
let currentHistoryIndex = historyStateIndex();
let bundleCheckPromise = null;
let bundleReloading = false;

if (currentHistoryIndex === null) {
  currentHistoryIndex = 0;
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "");
}

const normalizedInitialPath = String(window.location.pathname || "").replace(/\/+$/, "") || "/";
if (
  currentRoute.value.name === "list"
  && normalizedInitialPath !== APP_PATH.replace(/\/+$/, "")
) {
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "", `${APP_PATH}${window.location.search}${window.location.hash}`);
}

const isProxying = computed(() => Boolean(session.value?.isProxying));
const helpListPreferenceOwner = computed(() => {
  const effectiveUserId = String(session.value?.userId || "").trim();
  const actorUserId = String(session.value?.actorUserId || effectiveUserId).trim();
  if (!effectiveUserId && !actorUserId) return "";
  return isProxying.value
    ? `proxy:${actorUserId}:as:${effectiveUserId || actorUserId}`
    : `direct:${effectiveUserId || actorUserId}`;
});
const canManageApp = computed(() => Boolean(session.value?.canManageApp));
const canUseApp = computed(() => {
  const permission = String(session.value?.appPermission || "").trim().toLowerCase();
  return session.value?.canUseApp === true || ["admin", "user"].includes(permission);
});
const showAccessDenied = computed(() => !loading.value && !error.value && !canUseApp.value);
const showAppNavigation = computed(() => !loading.value && !error.value && canUseApp.value);
const showNewDrawer = computed(() => (
  !loading.value && !error.value && canUseApp.value && currentRoute.value.name === "new"
));
const showDetailPage = computed(() => (
  !loading.value
  && !error.value
  && canUseApp.value
  && ["detail", "edit"].includes(currentRoute.value.name)
));
const isHelpWorkspaceRoute = computed(() => (
  ["list", "new", "detail", "edit", "suggestions"].includes(currentRoute.value.name)
));
const usesFullHeightLayout = computed(() => (
  isHelpWorkspaceRoute.value
  || showAccessDenied.value
  || (currentRoute.value.name === "permissions" && canManageApp.value)
));
const hasPageOverlay = computed(() => showNewDrawer.value || showDetailPage.value);
const hasUnsavedChanges = computed(() => (
  (currentRoute.value.name === "permissions" && permissionDirty.value)
  || suggestionsDirty.value || suggestionsBusy.value
  || (
    (["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value)
    && (formDirty.value || formSaving.value)
  )
));


const sidebarItems = computed(() => [
  { id: "help", label: "求助列表", path: APP_PATH, icon: ListTodo },
  ...(canManageApp.value ? [{ id: "settings", label: "设置", path: PERMISSION_SETTINGS_PATH, icon: Settings }] : []),
  { id: "suggestions", label: "本软件优化建议", path: "/help/suggestions/", icon: Lightbulb },
]);
const activeSidebarItemId = computed(() => {
  if (currentRoute.value.name === "suggestions") return "suggestions";
  if (currentRoute.value.name === "permissions") return "settings";
  return "help";
});

function resolveRoute(pathname) {
  if (String(pathname).replace(/\/+$/, "") === "/help/suggestions") return { name: "suggestions", id: "" };
  const normalized = String(pathname || "").replace(/\/+$/, "") || "/";
  if (normalized === PERMISSION_SETTINGS_PATH.replace(/\/+$/, "")) return { name: "permissions", id: "" };
  if (normalized === NEW_PATH.replace(/\/+$/, "")) return { name: "new", id: "" };
  const editMatch = normalized.match(/^\/help\/items\/(\d+)\/edit$/);
  if (editMatch) return { name: "edit", id: editMatch[1] };
  const detailMatch = normalized.match(/^\/help\/items\/(\d+)$/);
  if (detailMatch) return { name: "detail", id: detailMatch[1] };
  return { name: "list", id: "" };
}

function listStateFromSearch(search = "") {
  const params = new URLSearchParams(search);
  const requestedView = String(params.get("view") || "").trim().toLowerCase();
  const recycle = params.get("recycle") === "1";
  const confirmationTabRequested = requestedView === "confirm";
  const mineConfirmationRequested = requestedView === "mine-confirm";
  const requestedScope = String(params.get("scope") || "").trim().toLowerCase();
  let scope = confirmationTabRequested
    ? "all"
    : mineConfirmationRequested
      ? "mine"
      : helpScopeValues.has(requestedScope) ? requestedScope : "responsible";
  const needsConfirmation = !recycle && (confirmationTabRequested || mineConfirmationRequested);
  const workflowStates = normalizeWorkflowStates(params.get("stage"));
  const tabId = confirmationTabRequested
    ? "confirm"
    : mineConfirmationRequested
      ? "mine"
      : requestedView === "helping"
        ? "helping"
    : scope === "responsible"
      && workflowStates.length === 1
      && workflowStates[0] === "helping"
      && requestedView !== "responsible"
      ? "helping"
      : scope;
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const keyword = String(params.get("q") || "").slice(0, 200);
  const categoryFilter = String(params.get("category") || "").trim().slice(0, 64);
  const requesterFilter = String(params.get("requester") || "").trim().slice(0, 128);
  const helperFilter = String(params.get("helper") || "").trim().slice(0, 128);
  const yearValue = String(params.get("year") || "").trim();
  const monthValue = String(params.get("month") || "").trim();
  const dayValue = String(params.get("day") || "").trim();
  const expectedYear = /^\d{4}$/.test(yearValue) ? yearValue : "";
  const expectedMonth = expectedYear && /^(?:[1-9]|1[0-2])$/.test(monthValue) ? monthValue : "";
  const maxDay = expectedYear && expectedMonth
    ? new Date(Number(expectedYear), Number(expectedMonth), 0).getDate()
    : 0;
  const expectedDay = expectedMonth
    && /^\d{1,2}$/.test(dayValue)
    && Number(dayValue) >= 1
    && Number(dayValue) <= maxDay
    ? String(Number(dayValue))
    : "";
  return {
    tabId,
    page,
    keyword,
    scope,
    recycle,
    needsConfirmation,
    workflowStates,
    categoryFilter,
    requesterFilter,
    helperFilter,
    expectedYear,
    expectedMonth,
    expectedDay,
    explicit: helpListQueryKeys.some((key) => params.has(key)),
  };
}

function applyListUrlState(search = window.location.search) {
  const nextState = listStateFromSearch(search);
  helpListState.tabId = nextState.tabId;
  helpListState.scope = nextState.scope;
  helpListState.needsConfirmation = nextState.needsConfirmation;
  helpListState.workflowStates = [...nextState.workflowStates];
  helpListState.page = nextState.page;
  helpListState.keyword = nextState.keyword;
  helpListState.recycle = nextState.recycle;
  helpListState.categoryFilter = nextState.categoryFilter;
  helpListState.requesterFilter = nextState.requesterFilter;
  helpListState.helperFilter = nextState.helperFilter;
  helpListState.expectedYear = nextState.expectedYear;
  helpListState.expectedMonth = nextState.expectedMonth;
  helpListState.expectedDay = nextState.expectedDay;
  helpListState.explicit = nextState.explicit;
}

function sameRoute(left, right) {
  return left?.name === right?.name && String(left?.id || "") === String(right?.id || "");
}

function pathForRoute(route) {
  if (route?.name === "permissions") return PERMISSION_SETTINGS_PATH;
  if (route?.name === "new") return NEW_PATH;
  if (route?.name === "edit" && route.id) return `/help/items/${route.id}/edit/`;
  if (route?.name === "detail" && route.id) return `/help/items/${route.id}/`;
  return APP_PATH;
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
  loading.value = true;
  error.value = "";
  actionError.value = "";
  const cachedSession = loadLoginSession();
  try {
    const validated = await validateLoginSession(cachedSession);
    const appSession = await apiGet("/api/help/session/");
    const nextSession = { ...(cachedSession || {}), ...validated, ...appSession };
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    saveLoginSession(nextSession);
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

function currentDirtyKind() {
  if (currentRoute.value.name === "permissions") return "permissions";
  if (["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value) return "form";
  return "";
}

function restoreDirty(kind) {
  if (kind === "permissions") permissionDirty.value = true;
  if (kind === "form") formDirty.value = true;
}

function clearCurrentDirty() {
  suggestionsRef.value?.discard();
  suggestionsDirty.value = false;
  if (currentRoute.value.name === "permissions") permissionDirty.value = false;
  if (["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value) {
    formDirty.value = false;
    formPartialSave.value = false;
  }
}

function navigate(item) {
  if (!item?.path) return;
  closeMobileMenu();
  if (item.path.startsWith(APP_PATH)) navigateInternal(item.path);
  else requestDirtyAction(() => window.location.assign(item.path));
}

function loadedBundlePath() {
  const script = [...document.scripts].find((element) => (
    element.src && /\/help\/assets\/index-[^/]+\.js(?:[?#].*)?$/.test(element.src)
  ));
  return script ? new URL(script.src, window.location.href).pathname : "";
}

async function ensureCurrentBundle() {
  const currentBundle = loadedBundlePath();
  if (!currentBundle || bundleReloading) return !bundleReloading;
  if (bundleCheckPromise) return bundleCheckPromise;

  const checkUrl = `${APP_PATH}?${BUNDLE_CHECK_QUERY}=${Date.now()}`;
  bundleCheckPromise = fetch(checkUrl, {
    cache: "no-store",
    credentials: "same-origin",
    headers: { Accept: "text/html" },
  })
    .then(async (response) => {
      if (!response.ok) return true;
      const html = await response.text();
      const match = html.match(/\/help\/assets\/index-[^/"']+\.js/);
      if (!match) return true;
      const nextBundle = new URL(match[0], window.location.href).pathname;
      if (nextBundle === currentBundle) return true;
      bundleReloading = true;
      window.location.reload();
      return false;
    })
    .catch(() => true)
    .finally(() => {
      bundleCheckPromise = null;
    });
  return bundleCheckPromise;
}

async function navigateInternal(path, options = {}) {
  const targetUrl = new URL(path, window.location.href);
  const targetPath = `${targetUrl.pathname}${targetUrl.search}${targetUrl.hash}`;
  const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  const targetRoute = resolveRoute(targetUrl.pathname);
  const repeatsActiveListEntry = targetRoute.name === "list"
    && currentRoute.value.name === "list"
    && targetUrl.pathname === APP_PATH
    && !targetUrl.search
    && !targetUrl.hash;
  if (
    sameRoute(targetRoute, currentRoute.value)
    && (currentPath === targetPath || repeatsActiveListEntry)
  ) return;
  if (hasUnsavedChanges.value) {
    requestDirtyAction(() => performInternalNavigation(targetPath, options));
    return;
  }
  if (!(await ensureCurrentBundle())) return;
  requestDirtyAction(() => performInternalNavigation(targetPath, options));
}

async function handlePageShow(event) {
  // A back/forward-cache restore can revive an older SPA bundle without remounting Vue.
  if (event?.persisted) await ensureCurrentBundle();
}

function performInternalNavigation(path, { replace = false } = {}) {
  const targetUrl = new URL(path, window.location.href);
  const targetPath = `${targetUrl.pathname}${targetUrl.search}${targetUrl.hash}`;
  const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  const nextRoute = resolveRoute(targetUrl.pathname);
  actionError.value = "";
  if (currentPath !== targetPath) {
    if (replace) {
      window.history.replaceState({
        ...normalizedHistoryState(window.history.state),
        [HISTORY_INDEX_KEY]: currentHistoryIndex,
      }, "", targetPath);
    } else {
      currentHistoryIndex += 1;
      window.history.pushState({
        [HISTORY_INDEX_KEY]: currentHistoryIndex,
        [HISTORY_FROM_PATH_KEY]: currentPath,
      }, "", targetPath);
    }
  }
  if (nextRoute.name === "list") applyListUrlState(targetUrl.search);
  currentRoute.value = nextRoute;
  drawerEditing.value = nextRoute.name === "edit";
  formDirty.value = false;
  formSaving.value = false;
  formPartialSave.value = false;
  if (nextRoute.name === "list") restorePendingListFocus();
  if (!["detail", "new", "edit"].includes(nextRoute.name)) {
    window.scrollTo({ top: 0, behavior: "auto" });
  }
}

function requestDirtyAction(action, options = {}) {
  if (suggestionsBusy.value) { actionError.value = "正在保存，请完成后再离开。"; return false; }
  if (discardConfirmOpen.value || permissionRefreshConfirmOpen.value) return false;
  if ((["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value) && formSaving.value) return false;
  if (!hasUnsavedChanges.value) {
    action();
    return true;
  }
  pendingDiscardAction = action;
  discardConfirmMessage.value = options.message || (formPartialSave.value
    ? "已成功保存的求助内容会保留；此后未保存的修改和未完成的视频附件变更不会保留。"
    : "当前页面的修改尚未保存，离开后本次修改不会保留。");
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
  clearCurrentDirty();
  if (typeof action === "function") action();
}

function handlePermissionDirtyChange(dirty) {
  permissionDirty.value = Boolean(dirty);
}

function handlePermissionRefreshConfirmChange(open) {
  permissionRefreshConfirmOpen.value = Boolean(open);
}

async function handlePermissionsSaved() {
  permissionDirty.value = false;
  actionError.value = "";
  try {
    const appSession = await apiGet("/api/help/session/");
    const nextSession = { ...(session.value || {}), ...appSession };
    session.value = nextSession;
    saveLoginSession(nextSession, { broadcast: false });
  } catch (reason) {
    if (isAuthenticationError(reason)) redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
  }
}

function handleFormDirtyChange(dirty) {
  formDirty.value = Boolean(dirty);
}

function handleFormSavingChange(saving) {
  formSaving.value = Boolean(saving);
}

function handleFormPartialSaveChange(partiallySaved) {
  formPartialSave.value = Boolean(partiallySaved);
}

function handleDetailDeletingChange(deleting) {
  detailDeleting.value = Boolean(deleting);
}

function handleHelpListStateChange(state) {
  const nextPage = Number(state?.page || 1);
  helpListState.tabId = helpPrimaryTabValues.has(state?.tabId) ? state.tabId : "responsible";
  helpListState.recycle = state?.recycle === true;
  helpListState.needsConfirmation = state?.needsConfirmation === true && !helpListState.recycle;
  helpListState.page = Number.isInteger(nextPage) && nextPage > 0 ? nextPage : 1;
  helpListState.keyword = String(state?.keyword || "").slice(0, 200);
  const nextScope = helpScopeValues.has(state?.scope) ? state.scope : "responsible";
  helpListState.scope = helpListState.needsConfirmation && !["mine", "all"].includes(nextScope)
    ? "mine"
    : nextScope;
  helpListState.workflowStates = normalizeWorkflowStates(
    state?.workflowStates ?? state?.workflowState,
  );
  helpListState.categoryFilter = String(state?.categoryFilter || "").trim().slice(0, 64);
  helpListState.requesterFilter = String(state?.requesterFilter || "").trim().slice(0, 128);
  helpListState.helperFilter = String(state?.helperFilter || "").trim().slice(0, 128);
  helpListState.expectedYear = String(state?.expectedYear || "").trim();
  helpListState.expectedMonth = String(state?.expectedMonth || "").trim();
  helpListState.expectedDay = String(state?.expectedDay || "").trim();
  if (currentRoute.value.name === "list") {
    const url = new URL(window.location.href);
    if (helpListState.tabId === "confirm") url.searchParams.set("view", "confirm");
    else if (helpListState.tabId === "mine" && helpListState.needsConfirmation) {
      url.searchParams.set("view", "mine-confirm");
    }
    else if (
      helpListState.tabId === "responsible"
      && helpListState.scope === "responsible"
      && helpListState.workflowStates.length === 1
      && helpListState.workflowStates[0] === "helping"
    ) url.searchParams.set("view", "responsible");
    else url.searchParams.delete("view");
    url.searchParams.set("scope", helpListState.scope);
    if (helpListState.workflowStates.length) url.searchParams.set("stage", helpListState.workflowStates.join(","));
    else url.searchParams.delete("stage");
    const setOptionalParam = (key, value) => {
      if (value) url.searchParams.set(key, String(value));
      else url.searchParams.delete(key);
    };
    setOptionalParam("q", helpListState.keyword.trim());
    setOptionalParam("category", helpListState.categoryFilter);
    setOptionalParam("requester", helpListState.requesterFilter);
    setOptionalParam("helper", helpListState.helperFilter);
    setOptionalParam("year", helpListState.expectedYear);
    setOptionalParam("month", helpListState.expectedMonth);
    setOptionalParam("day", helpListState.expectedDay);
    setOptionalParam("page", helpListState.page > 1 ? helpListState.page : "");
    setOptionalParam("recycle", helpListState.recycle ? "1" : "");
    helpListState.explicit = true;
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    if (nextUrl !== `${window.location.pathname}${window.location.search}${window.location.hash}`) {
      window.history.replaceState(normalizedHistoryState(window.history.state), "", nextUrl);
    }
  }
}

function handleWorkflowChanged() {
  helpListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_HELP_WORKFLOW_CHANGED_EVENT));
}

function handleFormSaved(item) {
  const wasDrawerEditing = drawerEditing.value;
  formDirty.value = false;
  formSaving.value = false;
  formPartialSave.value = false;
  helpListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_HELP_WORKFLOW_CHANGED_EVENT, { detail: item }));
  const detailPath = `/help/items/${item.id}/`;
  if (wasDrawerEditing) {
    drawerEditing.value = false;
    if (currentRoute.value.name === "edit") {
      performInternalNavigation(detailPath, { replace: true });
    }
    return;
  }
  performInternalNavigation(detailPath, { replace: true });
}

function startInlineEdit() {
  if (!showDetailPage.value || drawerEditing.value) return;
  formDirty.value = false;
  formSaving.value = false;
  formPartialSave.value = false;
  drawerEditing.value = true;
}

function handleDetailDeleted() {
  detailDeleting.value = false;
  helpListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_HELP_WORKFLOW_CHANGED_EVENT));
  const finishDeleteNavigation = () => performInternalNavigation(listPathFromHistory(), { replace: true });
  if (historyRestoreTargetIndex !== null) {
    pendingHistoryRestoreAction = finishDeleteNavigation;
    return;
  }
  finishDeleteNavigation();
}

function handleDetailRestored() {
  helpListState.recycle = false;
  helpListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_HELP_WORKFLOW_CHANGED_EVENT));
  performInternalNavigation(listPathFromHistory(), { replace: true });
}

function restorePendingListFocus() {
  const itemId = pendingListFocusItemId;
  pendingListFocusItemId = "";
  if (!itemId) return;
  nextTick(() => {
    window.setTimeout(() => {
      const target = [...document.querySelectorAll("[data-help-item-id]")]
        .find((element) => (
          element.dataset.helpItemId === String(itemId)
          && element.getClientRects().length > 0
        ));
      target?.focus?.({ preventScroll: true });
    }, 0);
  });
}

function closeDetailPage() {
  pendingListFocusItemId = String(currentRoute.value.id || "");
  const fallbackPath = listPathFromHistory();
  returnFromPage(fallbackPath, (route) => route.name === "list");
}

function listPathFromHistory() {
  return APP_PATH;
}

function cancelForm() {
  if (drawerEditing.value) {
    requestDirtyAction(() => {
      formDirty.value = false;
      formSaving.value = false;
      formPartialSave.value = false;
      drawerEditing.value = false;
      if (currentRoute.value.name === "edit") {
        performInternalNavigation(`/help/items/${currentRoute.value.id}/`, { replace: true });
      }
    });
    return;
  }
  const path = currentRoute.value.name === "edit" && currentRoute.value.id
    ? `/help/items/${currentRoute.value.id}/`
    : APP_PATH;
  const expectedRoute = currentRoute.value.name === "edit"
    ? (route) => route.name === "detail" && route.id === currentRoute.value.id
    : (route) => route.name === "list";
  returnFromPage(path, expectedRoute);
}

function returnFromPage(fallbackPath, acceptsRoute) {
  requestDirtyAction(() => {
    const fromPath = String(
      normalizedHistoryState(window.history.state)[HISTORY_FROM_PATH_KEY] || "",
    );
    const fromRoute = fromPath.startsWith(APP_PATH) ? resolveRoute(fromPath) : null;
    if (
      currentHistoryIndex > 0
      && fromRoute
      && (typeof acceptsRoute !== "function" || acceptsRoute(fromRoute))
    ) {
      window.history.back();
      return;
    }
    performInternalNavigation(fallbackPath, { replace: true });
  });
}

function toggleMobileMenu() {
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

function handleKeepAliveError(reason) {
  if (isAuthenticationError(reason)) redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
}

function handleKeydown(event) {
  if (event.key === "Escape") closeMobileMenu();
}

function handleResize() {
  if (window.innerWidth >= 768) closeMobileMenu();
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
      const pendingAction = pendingHistoryRestoreAction;
      queuedHistoryDelta = null;
      pendingHistoryRestoreAction = null;
      if (delta) window.history.go(delta);
      else if (typeof pendingAction === "function") pendingAction();
    } else if (nextIndex !== null) {
      window.history.go(historyRestoreTargetIndex - nextIndex);
    }
    return;
  }

  const nextRoute = resolveRoute(window.location.pathname);
  if (
    detailDeleting.value
    && currentRoute.value.name === "detail"
    && !sameRoute(nextRoute, currentRoute.value)
  ) {
    if (nextIndex !== null) {
      restoreCurrentHistoryEntry(nextIndex);
      return;
    }
    currentHistoryIndex += 1;
    window.history.pushState(
      { [HISTORY_INDEX_KEY]: currentHistoryIndex },
      "",
      pathForRoute(currentRoute.value),
    );
    return;
  }
  if (hasUnsavedChanges.value && (!sameRoute(nextRoute, currentRoute.value) || currentRoute.value.name === "suggestions")) {
    if (nextIndex !== null) {
      const delta = restoreCurrentHistoryEntry(nextIndex);
      if (delta && !discardConfirmOpen.value && !permissionRefreshConfirmOpen.value) {
        requestDirtyAction(() => traverseHistoryAfterRestore(delta));
      }
      return;
    }
    currentHistoryIndex += 1;
    window.history.pushState(
      { [HISTORY_INDEX_KEY]: currentHistoryIndex },
      "",
      pathForRoute(currentRoute.value),
    );
    requestDirtyAction(() => window.history.back());
    return;
  }
  if (nextIndex !== null) currentHistoryIndex = nextIndex;
  if (currentRoute.value.name === "detail" && nextRoute.name === "list") {
    pendingListFocusItemId = String(currentRoute.value.id || "");
  }
  currentRoute.value = nextRoute;
  if (nextRoute.name === "suggestions") { const path = window.location.pathname + window.location.search; nextTick(() => suggestionsRef.value?.navigate(path)); }
  if (nextRoute.name === "list") applyListUrlState();
  drawerEditing.value = nextRoute.name === "edit";
  formDirty.value = false;
  formSaving.value = false;
  if (nextRoute.name === "list") restorePendingListFocus();
  closeMobileMenu();
}

function handleBeforeUnload(event) {
  if (!hasUnsavedChanges.value) return;
  event.preventDefault();
  event.returnValue = "";
}

watch(mobileMenuOpen, (open) => document.body.classList.toggle("app-mobile-menu-open", open));
watch(showAppNavigation, (visible) => {
  if (!visible) closeMobileMenu();
});

onMounted(async () => {
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("resize", handleResize);
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("pageshow", handlePageShow);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  if (!(await ensureCurrentBundle()) || disposed) return;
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
  document.body.classList.remove("app-mobile-menu-open");
  window.removeEventListener("keydown", handleKeydown);
  window.removeEventListener("resize", handleResize);
  window.removeEventListener("popstate", handlePopState);
  window.removeEventListener("pageshow", handlePageShow);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div
    class="min-h-screen bg-[#eef3f9] text-slate-950"
    :inert="hasPageOverlay ? true : undefined"
    :aria-hidden="hasPageOverlay ? 'true' : undefined"
  >

    <PlatformSidebar
      v-if="showAppNavigation"
      fixed
      module-title="我要帮助"
      module-subtitle="内部求助"
      :module-icon="HandHelping"
      :items="sidebarItems"
      :active-item-id="activeSidebarItemId"
      @item-click="navigate"
    />

    <div v-if="showAppNavigation && mobileMenuOpen" class="app-mobile-sidebar-mask" aria-hidden="true" v-backdrop-dismiss="closeMobileMenu" />
    <div v-if="showAppNavigation && mobileMenuOpen" class="app-mobile-sidebar-panel" role="dialog" aria-modal="true" aria-label="我要帮助导航">
      <PlatformSidebar
        class="app-mobile-sidebar"
        module-title="我要帮助"
        module-subtitle="内部求助"
        :module-icon="HandHelping"
        :items="sidebarItems.filter(item => item.id !== 'suggestions')"
        :active-item-id="activeSidebarItemId"
        @item-click="navigate"
      />
    </div>

    <main
      class="app-main min-w-0"
      :class="[
        usesFullHeightLayout ? 'help-workspace-main' : 'min-h-screen',
        !showAppNavigation ? 'app-main-without-sidebar' : '',
      ]"
    >
      <div
        :class="usesFullHeightLayout
          ? 'help-workspace-shell'
          : 'flex min-h-[calc(100dvh-var(--platform-shell-top-inset,0px))] w-full flex-1 flex-col px-3 py-3 sm:px-4 sm:py-4 lg:px-6'"
      >
        <div v-if="actionError" class="mb-4 rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">{{ actionError }}</div>

        <div v-if="loading" class="flex min-h-[120px] items-center gap-3 rounded-lg border border-slate-200 bg-white px-5 py-4 text-sm text-slate-500 shadow-sm" role="status">
          <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
          正在加载...
        </div>

        <div v-else-if="error" class="flex min-h-[120px] flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-700 shadow-sm" role="alert">
          <span>{{ error }}</span>
          <button type="button" class="inline-flex h-9 items-center gap-2 rounded-lg border border-red-200 bg-white px-3 font-semibold text-red-700 hover:bg-red-100" @click="refresh"><RotateCcw class="h-4 w-4" />重试</button>
        </div>

        <div
          v-else-if="showAccessDenied"
          class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-slate-900"
          role="status"
        >
          <section
            class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm"
            aria-labelledby="help-access-denied-title"
          >
            <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <HandHelping class="h-6 w-6" aria-hidden="true" />
            </div>
            <h2 id="help-access-denied-title" class="mt-4 text-base font-semibold text-slate-900">
              暂无‘我要帮助’访问权限
            </h2>
            <p class="mt-2 text-sm leading-6 text-slate-500">
              请联系‘我要帮助’管理员分配普通用户权限或管理员权限。
            </p>
          </section>
        </div>

        <PlatformSoftwareSuggestions v-else-if="currentRoute.name === 'suggestions'" ref="suggestionsRef"
          app-id="help" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete"
          :suspended="discardConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestDirtyAction($event)" />

        <section v-else-if="currentRoute.name === 'permissions' && !canManageApp" class="flex min-h-[260px] flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm">
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600"><ShieldAlert class="h-5 w-5" /></span>
          <h1 class="mt-4 text-base font-semibold text-slate-900">暂无管理员权限</h1>
          <p class="mt-1 text-sm text-slate-500">请联系应用管理员为当前账号分配权限。</p>
        </section>

        <AdminPermissionSettings
          v-else-if="currentRoute.name === 'permissions'"
          class="help-settings-permission-page"
          @dirty-change="handlePermissionDirtyChange"
          @confirm-open-change="handlePermissionRefreshConfirmChange"
          @saved="handlePermissionsSaved"
        />

        <HelpListPage
          v-else-if="isHelpWorkspaceRoute && currentRoute.name !== 'suggestions'"
          :key="`help-list:${helpListPreferenceOwner}`"
          class="min-h-0 flex-1"
          :active-item-id="['detail', 'edit'].includes(currentRoute.name) ? currentRoute.id : ''"
          :initial-page="helpListState.page"
          :initial-keyword="helpListState.keyword"
          :initial-scope="helpListState.scope"
          :initial-tab-id="helpListState.tabId"
          :initial-recycle="helpListState.recycle"
          :initial-workflow-states="helpListState.workflowStates"
          :initial-needs-confirmation="helpListState.needsConfirmation"
          :initial-category-filter="helpListState.categoryFilter"
          :initial-requester-filter="helpListState.requesterFilter"
          :initial-helper-filter="helpListState.helperFilter"
          :initial-expected-year="helpListState.expectedYear"
          :initial-expected-month="helpListState.expectedMonth"
          :initial-expected-day="helpListState.expectedDay"
          :initial-state-explicit="helpListState.explicit"
          :preference-owner="helpListPreferenceOwner"
          :refresh-version="helpListRefreshVersion"
          :can-manage-app="canManageApp"
          @create="navigateInternal(NEW_PATH)"
          @open="navigateInternal(`/help/items/${$event}/`)"
          @state-change="handleHelpListStateChange"
        />

        <HelpDetailPage
          v-if="showDetailPage"
          :item-id="currentRoute.id"
          :editing="drawerEditing"
          :include-deleted="helpListState.recycle"
          :suspended="discardConfirmOpen"
          @back="closeDetailPage"
          @cancel-edit="cancelForm"
          @deleted="handleDetailDeleted"
          @restored="handleDetailRestored"
          @deleting-change="handleDetailDeletingChange"
          @dirty-change="handleFormDirtyChange"
          @edit="startInlineEdit"
          @partial-save-change="handleFormPartialSaveChange"
          @saved="handleFormSaved"
          @saving-change="handleFormSavingChange"
          @workflow-changed="handleWorkflowChanged"
        />
      </div>
    </main>

    <HelpFormPage
      v-if="showNewDrawer"
      key="new-drawer"
      drawer
      :suspended="discardConfirmOpen"
      @cancel="cancelForm"
      @dirty-change="handleFormDirtyChange"
      @partial-save-change="handleFormPartialSaveChange"
      @saving-change="handleFormSavingChange"
      @saved="handleFormSaved"
    />

    <UnsavedChangesDialog
      :open="discardConfirmOpen"
      :message="discardConfirmMessage"
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />
  </div>
</template>
