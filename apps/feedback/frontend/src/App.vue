<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  ChartColumn,
  ListTodo,
  LoaderCircle,
  MessageSquareWarning,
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
import FeedbackDetailPage from "@/components/feedback/FeedbackDetailPage.vue";
import FeedbackFormPage from "@/components/feedback/FeedbackFormPage.vue";
import FeedbackListPage from "@/components/feedback/FeedbackListPage.vue";
import FeedbackStatisticsPage from "@/components/feedback/FeedbackStatisticsPage.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { FEEDBACK_WORKFLOW_STATES } from "@/lib/feedback";
import { normalizeActionSort, normalizeCategoryFilter, normalizeDateSort } from "@/lib/feedback-list-preferences";
import {
  FEEDBACK_TASK_CHANGED_MESSAGE,
  FEEDBACK_TASK_CLOSE_MESSAGE,
  FEEDBACK_TASK_CLOSED_MESSAGE,
  FEEDBACK_TASK_STATE_MESSAGE,
  isFeedbackTaskEmbedded,
} from "@platform-ui/feedback-task-embed.js";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/feedback/";
const NEW_PATH = "/feedback/new/";
const STATISTICS_PATH = "/feedback/statistics/";
const PERMISSION_SETTINGS_PATH = "/feedback/settings/permissions/";
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const HISTORY_INDEX_KEY = "__feedbackHistoryIndex";
const HISTORY_FROM_PATH_KEY = "__feedbackFromPath";
const BUNDLE_CHECK_QUERY = "__feedback_bundle_check";
const GLOBAL_FEEDBACK_CREATED_EVENT = "platform-feedback-created";
const GLOBAL_FEEDBACK_WORKFLOW_CHANGED_EVENT = "platform-feedback-workflow-changed";
const feedbackScopeValues = new Set(["assigned", "participating", "mine", "following", "all"]);
const feedbackPrimaryTabValues = new Set(["assigned", "participating", "mine", "following", "confirm", "executing", "all"]);
const feedbackListQueryKeys = [
  "view",
  "scope",
  "stage",
  "q",
  "category",
  "actionSort",
  "dateSort",
  "createdYear",
  "createdMonth",
  "createdDay",
  "acceptedYear",
  "acceptedMonth",
  "acceptedDay",
  "creator",
  "assignee",
  "year",
  "month",
  "day",
  "page",
  "recycle",
];

const session = ref(loadLoginSession());
const appAccess = ref(null);
const currentRoute = ref(resolveRoute(window.location.pathname));
const statisticsSearch = ref(currentRoute.value.name === "statistics" ? window.location.search : "");
const embeddedTaskDetail = isFeedbackTaskEmbedded();
const embeddedTaskId = embeddedTaskDetail ? Number(currentRoute.value.id) : 0;
const detailPageRef = ref(null);
const embeddedDetailReady = ref(false);
if (embeddedTaskDetail) document.documentElement.classList.add("feedback-task-embed");
const loading = ref(true);
const error = ref("");
const actionError = ref("");
const mobileMenuOpen = ref(false);
const permissionDirty = ref(false);
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const suggestionsBusy = ref(false);
useSoftwareSuggestionsContext("feedback", path => requestDirtyAction(() => {
  performInternalNavigation(new URL(path, window.location.origin).pathname);
  nextTick(() => suggestionsRef.value?.navigate(path));
}));
const permissionRefreshConfirmOpen = ref(false);
const formDirty = ref(false);
const formSaving = ref(false);
const formPartialSave = ref(false);
const drawerEditing = ref(currentRoute.value.name === "edit");
const drawerProcessing = ref(false);
const detailDeleting = ref(false);
const discardConfirmOpen = ref(false);
const discardConfirmMessage = ref("当前页面的修改尚未保存，离开后本次修改不会保留。");
const workflowStateValues = new Set(FEEDBACK_WORKFLOW_STATES.map((item) => item.value));
function normalizeWorkflowStates(value) {
  const rawValues = Array.isArray(value) ? value : String(value || "").split(",");
  return [...new Set(rawValues
    .map((item) => String(item || "").trim().toLowerCase())
    .filter((item) => workflowStateValues.has(item)))];
}
const initialListUrlState = listStateFromSearch(window.location.search);
const feedbackListState = reactive({
  tabId: initialListUrlState.tabId,
  page: initialListUrlState.page,
  keyword: initialListUrlState.keyword,
  scope: initialListUrlState.scope,
  recycle: initialListUrlState.recycle,
  workflowStates: initialListUrlState.workflowStates,
  needsConfirmation: initialListUrlState.needsConfirmation,
  categoryFilter: initialListUrlState.categoryFilter,
  actionSort: initialListUrlState.actionSort,
  dateSort: initialListUrlState.dateSort,
  creatorFilter: initialListUrlState.creatorFilter,
  assigneeFilter: initialListUrlState.assigneeFilter,
  createdYear: initialListUrlState.createdYear,
  createdMonth: initialListUrlState.createdMonth,
  createdDay: initialListUrlState.createdDay,
  acceptedYear: initialListUrlState.acceptedYear,
  acceptedMonth: initialListUrlState.acceptedMonth,
  acceptedDay: initialListUrlState.acceptedDay,
  expectedYear: initialListUrlState.expectedYear,
  expectedMonth: initialListUrlState.expectedMonth,
  expectedDay: initialListUrlState.expectedDay,
  explicit: initialListUrlState.explicit,
});
const feedbackListRefreshVersion = ref(0);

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
const feedbackListPreferenceOwner = computed(() => {
  const effectiveUserId = String(session.value?.userId || "").trim();
  const actorUserId = String(session.value?.actorUserId || effectiveUserId).trim();
  if (!effectiveUserId && !actorUserId) return "";
  return isProxying.value
    ? `proxy:${actorUserId}:as:${effectiveUserId || actorUserId}`
    : `direct:${effectiveUserId || actorUserId}`;
});
const canManageApp = computed(() => appAccess.value?.identityKey === loginSessionIdentityKey(session.value) && appAccess.value.canManageApp);
const canUseApp = computed(() => appAccess.value?.identityKey === loginSessionIdentityKey(session.value) && appAccess.value.canUseApp);

function updateAppAccess(appSession, identityKey) {
  const permission = String(appSession?.appPermission || "").trim().toLowerCase();
  appAccess.value = {
    identityKey,
    canManageApp: appSession?.canManageApp === true || permission === "admin",
    canUseApp: appSession?.canUseApp === true || ["admin", "user"].includes(permission),
  };
}
const showNewDrawer = computed(() => (
  !loading.value && !error.value && canUseApp.value && currentRoute.value.name === "new"
));
const showDetailPage = computed(() => (
  !loading.value
  && !error.value
  && canUseApp.value
  && ["detail", "edit"].includes(currentRoute.value.name)
));
const isFeedbackWorkspaceRoute = computed(() => (
  ["list", "new", "detail", "edit", "suggestions", "statistics"].includes(currentRoute.value.name)
));
const hasPageOverlay = computed(() => showNewDrawer.value || showDetailPage.value);
const hasUnsavedChanges = computed(() => (
  (currentRoute.value.name === "permissions" && permissionDirty.value)
  || suggestionsDirty.value || suggestionsBusy.value
  || (
    (["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value || drawerProcessing.value)
    && (formDirty.value || formSaving.value)
  )
));

function postTaskMessage(type, detail = {}) {
  if (embeddedTaskDetail) window.parent.postMessage({ type, itemId: embeddedTaskId, ...detail }, window.location.origin);
}

function publishTaskState() {
  postTaskMessage(FEEDBACK_TASK_STATE_MESSAGE, {
    ready: showDetailPage.value && embeddedDetailReady.value,
    dirty: formDirty.value,
    busy: formSaving.value || detailDeleting.value,
    error: loading.value ? "" : error.value || (!canUseApp.value ? "暂无使用权限，请联系应用管理员。" : ""),
  });
}

function handleEmbeddedTaskMessage(event) {
  if (!embeddedTaskDetail || event.origin !== window.location.origin || event.source !== window.parent
    || event.data?.type !== FEEDBACK_TASK_CLOSE_MESSAGE || event.data.itemId !== embeddedTaskId) return;
  if (detailPageRef.value) detailPageRef.value.requestClose();
  else postTaskMessage(FEEDBACK_TASK_CLOSED_MESSAGE);
}

watch(showDetailPage, (visible) => { if (!visible) embeddedDetailReady.value = false; });
watch([loading, error, canUseApp, showDetailPage, embeddedDetailReady, formDirty, formSaving, detailDeleting], publishTaskState, { flush: "post" });


const sidebarItems = computed(() => [
  { id: "feedback", label: "提议列表", path: APP_PATH, icon: ListTodo },
  { id: "statistics", label: "提议统计", path: `${STATISTICS_PATH}${statisticsSearch.value}`, icon: ChartColumn },
  ...(canManageApp.value ? [{ id: "settings", label: "设置", path: PERMISSION_SETTINGS_PATH, icon: Settings }] : []),
  { id: "suggestions", label: "本软件优化建议", path: "/feedback/suggestions/", icon: Lightbulb },
]);
const activeSidebarItemId = computed(() => {
  if (currentRoute.value.name === "statistics") return "statistics";
  if (currentRoute.value.name === "suggestions") return "suggestions";
  if (currentRoute.value.name === "permissions") return "settings";
  return "feedback";
});

function resolveRoute(pathname) {
  if (String(pathname).replace(/\/+$/, "") === "/feedback/suggestions") return { name: "suggestions", id: "" };
  const normalized = String(pathname || "").replace(/\/+$/, "") || "/";
  if (normalized === STATISTICS_PATH.replace(/\/+$/, "")) return { name: "statistics", id: "" };
  if (normalized === PERMISSION_SETTINGS_PATH.replace(/\/+$/, "")) return { name: "permissions", id: "" };
  if (normalized === NEW_PATH.replace(/\/+$/, "")) return { name: "new", id: "" };
  const editMatch = normalized.match(/^\/feedback\/items\/(\d+)\/edit$/);
  if (editMatch) return { name: "edit", id: editMatch[1] };
  const detailMatch = normalized.match(/^\/feedback\/items\/(\d+)$/);
  if (detailMatch) return { name: "detail", id: detailMatch[1] };
  return { name: "list", id: "" };
}

function listDatePartsFromSearch(params, prefix = "") {
  const yearValue = String(params.get(prefix ? `${prefix}Year` : "year") || "").trim();
  const monthValue = String(params.get(prefix ? `${prefix}Month` : "month") || "").trim();
  const dayValue = String(params.get(prefix ? `${prefix}Day` : "day") || "").trim();
  const year = /^\d{4}$/.test(yearValue) ? yearValue : "";
  const month = year && /^(?:[1-9]|1[0-2])$/.test(monthValue) ? monthValue : "";
  const maxDay = year && month
    ? new Date(Number(year), Number(month), 0).getDate()
    : 0;
  const day = month
    && /^\d{1,2}$/.test(dayValue)
    && Number(dayValue) >= 1
    && Number(dayValue) <= maxDay
    ? String(Number(dayValue))
    : "";
  return { year, month, day };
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
      : feedbackScopeValues.has(requestedScope) ? requestedScope : "assigned";
  const needsConfirmation = !recycle && (confirmationTabRequested || mineConfirmationRequested);
  const workflowStates = normalizeWorkflowStates(params.get("stage"));
  const tabId = confirmationTabRequested
    ? "confirm"
    : mineConfirmationRequested
      ? "mine"
      : requestedView === "executing"
        ? "executing"
    : scope === "assigned"
      && workflowStates.length === 1
      && workflowStates[0] === "processing"
      && requestedView !== "assigned"
      ? "executing"
      : scope;
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 ? requestedPage : 1;
  const keyword = String(params.get("q") || "").slice(0, 200);
  const categoryFilter = normalizeCategoryFilter(params.get("category"));
  const creatorFilter = String(params.get("creator") || "").trim().slice(0, 128);
  const assigneeFilter = String(params.get("assignee") || "").trim().slice(0, 128);
  const expectedDateParts = listDatePartsFromSearch(params);
  const createdDateParts = listDatePartsFromSearch(params, "created");
  const acceptedDateParts = listDatePartsFromSearch(params, "accepted");
  return {
    tabId,
    page,
    keyword,
    scope,
    recycle,
    needsConfirmation,
    workflowStates,
    categoryFilter,
    actionSort: tabId === "all" && !recycle && !normalizeDateSort(params.get("dateSort")) ? normalizeActionSort(params.get("actionSort")) : "",
    dateSort: normalizeDateSort(params.get("dateSort")),
    creatorFilter,
    assigneeFilter,
    createdYear: createdDateParts.year,
    createdMonth: createdDateParts.month,
    createdDay: createdDateParts.day,
    acceptedYear: acceptedDateParts.year,
    acceptedMonth: acceptedDateParts.month,
    acceptedDay: acceptedDateParts.day,
    expectedYear: expectedDateParts.year,
    expectedMonth: expectedDateParts.month,
    expectedDay: expectedDateParts.day,
    explicit: feedbackListQueryKeys.some((key) => params.has(key)),
  };
}

function applyListUrlState(search = window.location.search) {
  const nextState = listStateFromSearch(search);
  feedbackListState.tabId = nextState.tabId;
  feedbackListState.scope = nextState.scope;
  feedbackListState.needsConfirmation = nextState.needsConfirmation;
  feedbackListState.workflowStates = [...nextState.workflowStates];
  feedbackListState.page = nextState.page;
  feedbackListState.keyword = nextState.keyword;
  feedbackListState.recycle = nextState.recycle;
  feedbackListState.categoryFilter = nextState.categoryFilter;
  feedbackListState.actionSort = nextState.actionSort;
  feedbackListState.dateSort = nextState.dateSort;
  feedbackListState.creatorFilter = nextState.creatorFilter;
  feedbackListState.assigneeFilter = nextState.assigneeFilter;
  feedbackListState.createdYear = nextState.createdYear;
  feedbackListState.createdMonth = nextState.createdMonth;
  feedbackListState.createdDay = nextState.createdDay;
  feedbackListState.acceptedYear = nextState.acceptedYear;
  feedbackListState.acceptedMonth = nextState.acceptedMonth;
  feedbackListState.acceptedDay = nextState.acceptedDay;
  feedbackListState.expectedYear = nextState.expectedYear;
  feedbackListState.expectedMonth = nextState.expectedMonth;
  feedbackListState.expectedDay = nextState.expectedDay;
  feedbackListState.explicit = nextState.explicit;
}

function sameRoute(left, right) {
  return left?.name === right?.name && String(left?.id || "") === String(right?.id || "");
}

function pathForRoute(route) {
  if (route?.name === "statistics") return `${STATISTICS_PATH}${statisticsSearch.value}`;
  if (route?.name === "permissions") return PERMISSION_SETTINGS_PATH;
  if (route?.name === "new") return NEW_PATH;
  if (route?.name === "edit" && route.id) return `/feedback/items/${route.id}/edit/`;
  if (route?.name === "detail" && route.id) return `/feedback/items/${route.id}/`;
  return APP_PATH;
}

function normalizedHistoryState(state) {
  return state && typeof state === "object" ? state : {};
}

function historyStateIndex(state = window.history.state) {
  const value = Number(normalizedHistoryState(state)[HISTORY_INDEX_KEY]);
  return Number.isInteger(value) ? value : null;
}

function isPortalEmbedded() {
  return window.parent !== window
    && Boolean(window.frameElement?.hasAttribute("data-portal-embed"));
}

function publishPortalLocation() {
  if (!isPortalEmbedded()) return;
  const itemId = ["detail", "edit"].includes(currentRoute.value.name) ? Number(currentRoute.value.id) : null;
  window.parent.postMessage({ type: "mj.portal.feedback.location", itemId }, window.location.origin);
}

watch(currentRoute, publishPortalLocation, { flush: "post" });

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
    const appSession = await apiGet("/api/feedback/session/");
    const nextSession = { ...(cachedSession || {}), ...validated, ...appSession };
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    updateAppAccess(appSession, currentIdentityKey);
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
  if (["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value || drawerProcessing.value) return "form";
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
  if (["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value || drawerProcessing.value) {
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

function handleGlobalFeedbackCreated() {
  feedbackListRefreshVersion.value += 1;
}

function loadedBundlePath() {
  const script = [...document.scripts].find((element) => (
    element.src && /\/feedback\/assets\/index-[^/]+\.js(?:[?#].*)?$/.test(element.src)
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
      const match = html.match(/\/feedback\/assets\/index-[^/"']+\.js/);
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
  if (nextRoute.name === "statistics") statisticsSearch.value = targetUrl.search;
  currentRoute.value = nextRoute;
  drawerEditing.value = nextRoute.name === "edit";
  drawerProcessing.value = false;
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
  if ((["new", "detail", "edit"].includes(currentRoute.value.name) || drawerEditing.value || drawerProcessing.value) && formSaving.value) return false;
  if (!hasUnsavedChanges.value) {
    action();
    return true;
  }
  pendingDiscardAction = action;
  discardConfirmMessage.value = options.message || (formPartialSave.value
    ? "已成功保存的任务内容会保留；此后未保存的修改和未完成的视频附件变更不会保留。"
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
    const appSession = await apiGet("/api/feedback/session/");
    const nextSession = { ...(session.value || {}), ...appSession };
    session.value = nextSession;
    updateAppAccess(appSession, loginSessionIdentityKey(nextSession));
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

function handleFeedbackListStateChange(state) {
  const nextPage = Number(state?.page || 1);
  feedbackListState.tabId = feedbackPrimaryTabValues.has(state?.tabId) ? state.tabId : "assigned";
  feedbackListState.recycle = state?.recycle === true;
  feedbackListState.needsConfirmation = state?.needsConfirmation === true && !feedbackListState.recycle;
  feedbackListState.page = Number.isInteger(nextPage) && nextPage > 0 ? nextPage : 1;
  feedbackListState.keyword = String(state?.keyword || "").slice(0, 200);
  const nextScope = feedbackScopeValues.has(state?.scope) ? state.scope : "assigned";
  feedbackListState.scope = feedbackListState.needsConfirmation && !["mine", "all"].includes(nextScope)
    ? "mine"
    : nextScope;
  feedbackListState.workflowStates = normalizeWorkflowStates(
    state?.workflowStates ?? state?.workflowState,
  );
  feedbackListState.categoryFilter = normalizeCategoryFilter(state?.categoryFilter);
  feedbackListState.dateSort = normalizeDateSort(state?.dateSort);
  feedbackListState.actionSort = feedbackListState.dateSort ? "" : normalizeActionSort(state?.actionSort);
  feedbackListState.creatorFilter = String(state?.creatorFilter || "").trim().slice(0, 128);
  feedbackListState.assigneeFilter = String(state?.assigneeFilter || "").trim().slice(0, 128);
  feedbackListState.createdYear = String(state?.createdYear || "").trim();
  feedbackListState.createdMonth = String(state?.createdMonth || "").trim();
  feedbackListState.createdDay = String(state?.createdDay || "").trim();
  feedbackListState.acceptedYear = String(state?.acceptedYear || "").trim();
  feedbackListState.acceptedMonth = String(state?.acceptedMonth || "").trim();
  feedbackListState.acceptedDay = String(state?.acceptedDay || "").trim();
  feedbackListState.expectedYear = String(state?.expectedYear || "").trim();
  feedbackListState.expectedMonth = String(state?.expectedMonth || "").trim();
  feedbackListState.expectedDay = String(state?.expectedDay || "").trim();
  if (currentRoute.value.name === "list") {
    const url = new URL(window.location.href);
    if (feedbackListState.tabId === "confirm") url.searchParams.set("view", "confirm");
    else if (feedbackListState.tabId === "mine" && feedbackListState.needsConfirmation) {
      url.searchParams.set("view", "mine-confirm");
    }
    else if (
      feedbackListState.tabId === "assigned"
      && feedbackListState.scope === "assigned"
      && feedbackListState.workflowStates.length === 1
      && feedbackListState.workflowStates[0] === "processing"
    ) url.searchParams.set("view", "assigned");
    else url.searchParams.delete("view");
    url.searchParams.set("scope", feedbackListState.scope);
    if (feedbackListState.workflowStates.length) url.searchParams.set("stage", feedbackListState.workflowStates.join(","));
    else url.searchParams.delete("stage");
    const setOptionalParam = (key, value) => {
      if (value) url.searchParams.set(key, String(value));
      else url.searchParams.delete(key);
    };
    setOptionalParam("q", feedbackListState.keyword.trim());
    setOptionalParam("category", feedbackListState.categoryFilter);
    setOptionalParam("actionSort", feedbackListState.actionSort);
    setOptionalParam("dateSort", feedbackListState.dateSort);
    setOptionalParam("creator", feedbackListState.creatorFilter);
    setOptionalParam("assignee", feedbackListState.assigneeFilter);
    setOptionalParam("createdYear", feedbackListState.createdYear);
    setOptionalParam("createdMonth", feedbackListState.createdMonth);
    setOptionalParam("createdDay", feedbackListState.createdDay);
    setOptionalParam("acceptedYear", feedbackListState.acceptedYear);
    setOptionalParam("acceptedMonth", feedbackListState.acceptedMonth);
    setOptionalParam("acceptedDay", feedbackListState.acceptedDay);
    setOptionalParam("year", feedbackListState.expectedYear);
    setOptionalParam("month", feedbackListState.expectedMonth);
    setOptionalParam("day", feedbackListState.expectedDay);
    setOptionalParam("page", feedbackListState.page > 1 ? feedbackListState.page : "");
    setOptionalParam("recycle", feedbackListState.recycle ? "1" : "");
    feedbackListState.explicit = true;
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    if (nextUrl !== `${window.location.pathname}${window.location.search}${window.location.hash}`) {
      window.history.replaceState(normalizedHistoryState(window.history.state), "", nextUrl);
    }
  }
}

function handleWorkflowChanged() {
  feedbackListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_FEEDBACK_WORKFLOW_CHANGED_EVENT));
  postTaskMessage(FEEDBACK_TASK_CHANGED_MESSAGE);
}

function handleFollowChanged() {
  feedbackListRefreshVersion.value += 1;
}

function handleFormSaved(item) {
  const wasDrawerEditing = drawerEditing.value;
  const wasDrawerProcessing = drawerProcessing.value;
  formDirty.value = false;
  formSaving.value = false;
  formPartialSave.value = false;
  feedbackListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_FEEDBACK_WORKFLOW_CHANGED_EVENT, { detail: item }));
  postTaskMessage(FEEDBACK_TASK_CHANGED_MESSAGE);
  const detailPath = `/feedback/items/${item.id}/`;
  if (wasDrawerEditing || wasDrawerProcessing) {
    drawerEditing.value = false;
    drawerProcessing.value = false;
    if (currentRoute.value.name === "edit") {
      performInternalNavigation(detailPath, { replace: true });
    }
    return;
  }
  performInternalNavigation(detailPath, { replace: true });
}

function startInlineEdit() {
  if (!showDetailPage.value || drawerEditing.value || drawerProcessing.value) return;
  formDirty.value = false;
  formSaving.value = false;
  formPartialSave.value = false;
  drawerEditing.value = true;
}

function startInlineProcessing() {
  if (!showDetailPage.value || drawerEditing.value || drawerProcessing.value) return;
  formDirty.value = false;
  formSaving.value = false;
  formPartialSave.value = false;
  drawerProcessing.value = true;
}

function handleDetailDeleted() {
  detailDeleting.value = false;
  feedbackListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_FEEDBACK_WORKFLOW_CHANGED_EVENT));
  if (embeddedTaskDetail) {
    postTaskMessage(FEEDBACK_TASK_CHANGED_MESSAGE);
    postTaskMessage(FEEDBACK_TASK_CLOSED_MESSAGE);
    return;
  }
  const finishDeleteNavigation = () => performInternalNavigation(listPathFromHistory(), { replace: true });
  if (historyRestoreTargetIndex !== null) {
    pendingHistoryRestoreAction = finishDeleteNavigation;
    return;
  }
  finishDeleteNavigation();
}

function handleDetailRestored() {
  feedbackListState.recycle = false;
  feedbackListRefreshVersion.value += 1;
  window.dispatchEvent(new CustomEvent(GLOBAL_FEEDBACK_WORKFLOW_CHANGED_EVENT));
  if (embeddedTaskDetail) {
    postTaskMessage(FEEDBACK_TASK_CHANGED_MESSAGE);
    postTaskMessage(FEEDBACK_TASK_CLOSED_MESSAGE);
    return;
  }
  performInternalNavigation(listPathFromHistory(), { replace: true });
}

function restorePendingListFocus() {
  const itemId = pendingListFocusItemId;
  pendingListFocusItemId = "";
  if (!itemId) return;
  nextTick(() => {
    window.setTimeout(() => {
      const target = [...document.querySelectorAll("[data-feedback-item-id]")]
        .find((element) => (
          element.dataset.feedbackItemId === String(itemId)
          && element.getClientRects().length > 0
        ));
      target?.focus?.({ preventScroll: true });
    }, 0);
  });
}

function closeDetailPage() {
  if (embeddedTaskDetail) {
    if (!detailDeleting.value) requestDirtyAction(() => postTaskMessage(FEEDBACK_TASK_CLOSED_MESSAGE));
    return;
  }
  pendingListFocusItemId = String(currentRoute.value.id || "");
  const fallbackPath = listPathFromHistory();
  returnFromPage(fallbackPath, (route) => route.name === "list");
}

function listPathFromHistory() {
  return APP_PATH;
}

function cancelForm() {
  if (drawerEditing.value || drawerProcessing.value) {
    requestDirtyAction(() => {
      formDirty.value = false;
      formSaving.value = false;
      formPartialSave.value = false;
      drawerEditing.value = false;
      drawerProcessing.value = false;
      if (currentRoute.value.name === "edit") {
        performInternalNavigation(`/feedback/items/${currentRoute.value.id}/`, { replace: true });
      }
    });
    return;
  }
  const path = currentRoute.value.name === "edit" && currentRoute.value.id
    ? `/feedback/items/${currentRoute.value.id}/`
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
    const canReturnToFromPath = Boolean(
      fromRoute
      && (typeof acceptsRoute !== "function" || acceptsRoute(fromRoute)),
    );
    if (isPortalEmbedded()) {
      // An iframe's back traversal participates in the portal's joint history
      // and can reactivate a previously used App tab. Keep drawer dismissal
      // inside the feedback frame while preserving the originating list URL.
      performInternalNavigation(canReturnToFromPath ? fromPath : fallbackPath, { replace: true });
      return;
    }
    if (
      currentHistoryIndex > 0
      && canReturnToFromPath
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
  if (nextRoute.name === "statistics") statisticsSearch.value = window.location.search;
  if (nextRoute.name === "list") applyListUrlState();
  drawerEditing.value = nextRoute.name === "edit";
  drawerProcessing.value = false;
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

function handlePortalNavigation(event) {
  if (event.origin !== window.location.origin || event.source !== window.parent
    || event.data?.type !== "mj.portal.feedback.navigate"
    || !window.frameElement?.hasAttribute("data-portal-embed")) return;
  const path = event.data.path;
  const detailMatch = typeof path === "string" ? path.match(/^\/feedback\/items\/([1-9]\d*)\/(?:\?scope=all)?$/) : null;
  if (path === APP_PATH || path === NEW_PATH
    || path === "/feedback/?scope=all&view=confirm"
    || path === "/feedback/?scope=assigned&stage=processing"
    || (detailMatch && Number.isSafeInteger(Number(detailMatch[1])))) {
    navigateInternal(path);
  }
}

watch(mobileMenuOpen, (open) => document.body.classList.toggle("app-mobile-menu-open", open));

onMounted(async () => {
  publishPortalLocation();
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("resize", handleResize);
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("pageshow", handlePageShow);
  window.addEventListener(GLOBAL_FEEDBACK_CREATED_EVENT, handleGlobalFeedbackCreated);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener("message", handlePortalNavigation);
  window.addEventListener("message", handleEmbeddedTaskMessage);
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
  window.removeEventListener(GLOBAL_FEEDBACK_CREATED_EVENT, handleGlobalFeedbackCreated);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener("message", handlePortalNavigation);
  window.removeEventListener("message", handleEmbeddedTaskMessage);
  if (embeddedTaskDetail) document.documentElement.classList.remove("feedback-task-embed");
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div
    class="min-h-screen bg-[#eef3f9] text-slate-950"
    :class="{ 'feedback-task-embedded-shell': embeddedTaskDetail }"
    :inert="hasPageOverlay ? true : undefined"
    :aria-hidden="hasPageOverlay ? 'true' : undefined"
  >

    <PlatformSidebar
      v-if="!embeddedTaskDetail"
      fixed
      module-title="我要提议"
      module-subtitle="意见反馈"
      :module-icon="MessageSquareWarning"
      :items="sidebarItems"
      :active-item-id="activeSidebarItemId"
      @item-click="navigate"
    />

    <div v-if="mobileMenuOpen" class="app-mobile-sidebar-mask" aria-hidden="true" v-backdrop-dismiss="closeMobileMenu" />
    <div v-if="mobileMenuOpen" class="app-mobile-sidebar-panel" role="dialog" aria-modal="true" aria-label="我要提议导航">
      <PlatformSidebar
        class="app-mobile-sidebar"
        module-title="我要提议"
        module-subtitle="意见反馈"
        :module-icon="MessageSquareWarning"
        :items="sidebarItems.filter(item => !['suggestions', 'statistics'].includes(item.id))"
        :active-item-id="activeSidebarItemId"
        @item-click="navigate"
      />
    </div>

    <main class="app-main min-w-0" :class="isFeedbackWorkspaceRoute ? 'feedback-workspace-main' : 'min-h-screen'">
      <div
        :class="isFeedbackWorkspaceRoute
          ? 'feedback-workspace-shell'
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

        <section v-else-if="currentRoute.name === 'permissions' && !canManageApp" class="flex min-h-[260px] flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm">
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600"><ShieldAlert class="h-5 w-5" /></span>
          <h1 class="mt-4 text-base font-semibold text-slate-900">暂无管理员权限</h1>
          <p class="mt-1 text-sm text-slate-500">请联系应用管理员为当前账号分配权限。</p>
        </section>

        <AdminPermissionSettings
          v-else-if="currentRoute.name === 'permissions'"
          @dirty-change="handlePermissionDirtyChange"
          @confirm-open-change="handlePermissionRefreshConfirmChange"
          @saved="handlePermissionsSaved"
        />

        <section v-else-if="!canUseApp" class="flex min-h-[300px] flex-col items-center justify-center px-6 py-12 text-center">
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600"><ShieldAlert class="h-5 w-5" /></span>
          <h1 class="mt-4 text-base font-semibold text-slate-900">暂无使用权限</h1>
          <p class="mt-1 text-sm text-slate-500">请联系应用管理员添加普通用户权限。</p>
        </section>

        <PlatformSoftwareSuggestions v-else-if="currentRoute.name === 'suggestions'" ref="suggestionsRef"
          app-id="feedback" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete"
          :suspended="discardConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestDirtyAction($event)" />

        <FeedbackStatisticsPage
          v-else-if="currentRoute.name === 'statistics'"
          :search="statisticsSearch"
          @state-change="navigateInternal(`${STATISTICS_PATH}?${$event}`, { replace: true })"
        />

        <FeedbackListPage
          v-else-if="isFeedbackWorkspaceRoute && !embeddedTaskDetail && currentRoute.name !== 'suggestions'"
          :key="`feedback-list:${feedbackListPreferenceOwner}`"
          class="min-h-0 flex-1"
          :active-item-id="['detail', 'edit'].includes(currentRoute.name) ? currentRoute.id : ''"
          :initial-page="feedbackListState.page"
          :initial-keyword="feedbackListState.keyword"
          :initial-scope="feedbackListState.scope"
          :initial-tab-id="feedbackListState.tabId"
          :initial-recycle="feedbackListState.recycle"
          :initial-workflow-states="feedbackListState.workflowStates"
          :initial-needs-confirmation="feedbackListState.needsConfirmation"
          :initial-category-filter="feedbackListState.categoryFilter"
          :initial-action-sort="feedbackListState.actionSort"
          :initial-date-sort="feedbackListState.dateSort"
          :initial-creator-filter="feedbackListState.creatorFilter"
          :initial-assignee-filter="feedbackListState.assigneeFilter"
          :initial-created-year="feedbackListState.createdYear"
          :initial-created-month="feedbackListState.createdMonth"
          :initial-created-day="feedbackListState.createdDay"
          :initial-accepted-year="feedbackListState.acceptedYear"
          :initial-accepted-month="feedbackListState.acceptedMonth"
          :initial-accepted-day="feedbackListState.acceptedDay"
          :initial-expected-year="feedbackListState.expectedYear"
          :initial-expected-month="feedbackListState.expectedMonth"
          :initial-expected-day="feedbackListState.expectedDay"
          :initial-state-explicit="feedbackListState.explicit"
          :preference-owner="feedbackListPreferenceOwner"
          :refresh-version="feedbackListRefreshVersion"
          :can-manage-app="canManageApp"
          @create="navigateInternal(NEW_PATH)"
          @open="navigateInternal(`/feedback/items/${$event}/`)"
          @state-change="handleFeedbackListStateChange"
        />

        <FeedbackDetailPage
          v-if="showDetailPage"
          ref="detailPageRef"
          :item-id="currentRoute.id"
          :editing="drawerEditing"
          :include-deleted="feedbackListState.recycle"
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
          @follow-changed="handleFollowChanged"
          @workflow-changed="handleWorkflowChanged"
          @ready-change="embeddedDetailReady = $event"
        />
      </div>
    </main>

    <FeedbackFormPage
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
      :layer="detailPageRef?.acceptanceDialogOpen ? 340 : 220"
      :message="discardConfirmMessage"
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />
  </div>
</template>
