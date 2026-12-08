<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, provide, ref, watch } from "vue";
import {
  LayoutDashboard,
  ListTodo,
  LoaderCircle,
  Network,
  NotebookPen,
  RotateCcw,
  Settings,
  ShieldAlert,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet } from "@/api";
import { taskApi } from "@/taskApi";
import { createExternalTaskSync, externalSyncKey } from "@/taskExternalSync";
import { taskCardViewerKey } from "@/taskNodePresentation";
import { loadTaskLastView, normalizeTaskWorkspaceView } from "@/taskLastViewState";
import { continueAfterTaskProcessClose } from "@/taskProcessEditor";
const AdminPermissionSettings = defineAsyncComponent(() => import("@/components/AdminPermissionSettings.vue"));
const DepartmentSettings = defineAsyncComponent(() => import("@/components/CustomDepartmentSettings.vue"));
import TaskNoticeToast from "@/components/TaskNoticeToast.vue";
const TaskWorkspace = defineAsyncComponent(() => import("@/components/TaskWorkspace.vue"));
const TaskDashboard = defineAsyncComponent(() => import("@/components/TaskDashboard.vue"));
const TextMindMapWorkspace = defineAsyncComponent(() => import("@/components/TextMindMapWorkspace.vue"));
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  clearTaskNodeClipboard,
  loadTaskNodeClipboard,
  taskNodeClipboardStorageKey,
} from "@/taskNodeClipboard";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/task-management/";
const DASHBOARD_PATH = "/task-management/workbench/";
const DASHBOARD_SECTIONS = new Set(["todo", "required", "initiated", "handled", "notifications", "report", "due_today", "overdue", "confirmation", "extension"]);
function normalizeDashboardSection(value) {
  const section = ({ mine: "todo", outgoing: "initiated", unread: "notifications" })[value] || value;
  return DASHBOARD_SECTIONS.has(section) ? section : "todo";
}
const TEXT_MAP_PATH = "/task-management/text-mindmaps/";
const PERMISSION_SETTINGS_PATH = "/task-management/settings/permissions/";
const LEGACY_SETTINGS_PATH = "/task-management/settings/";
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const HISTORY_INDEX_KEY = "__taskManagementHistoryIndex";
const APP_SETTINGS_TABS = new Set(["permissions", "departments"]);
const entryRoute = `${window.location.pathname}${window.location.search}`;
const entryHasView = new URLSearchParams(window.location.search).has("view");
const VIEW_OPTIONS = [
  { id: "personal", label: "工作计划" },
  { id: "archive", label: "任务归档" },
  { id: "department", label: "部门任务" },
  { id: "company", label: "公司任务" },
];

const session = ref(loadLoginSession() || { nick: "当前用户", userId: "" });
provide(taskCardViewerKey, computed(() => String(session.value?.userId || session.value?.id || "")));
const currentPage = ref(resolvePage(window.location.pathname));
const activeView = ref(readViewFromUrl());
const appSettingsTab = ref(readAppSettingsTab());
const taskWorkspaceRef = ref(null);
const dashboardRef = ref(null);
const dashboardDirty = ref(false);
const dashboardBusy = ref(false);
const dashboardSection = ref(readDashboardFilters().section);
const dashboardSearch = ref(readDashboardFilters().search);
const dashboardTaskRequest = ref(null);
const dashboardDetailRef = ref(null);
const dashboardDetailMounted = ref(false);
const dashboardDetailOpen = ref(false);
watch(currentPage, (page, previousPage) => {
  if (previousPage !== "dashboard" || page === "dashboard") return;
  dashboardDetailMounted.value = false;
  dashboardDetailOpen.value = false;
  if (!dashboardTaskRequest.value?.locateSource) dashboardTaskRequest.value = null;
});
const textMapRef = ref(null);
const textMapId = ref(new URLSearchParams(window.location.search).get("map") || "");
const textMapDirty = ref(false);
const textMapBusy = ref(false);
const workspaceClipboard = ref(null);
const sessionLoading = ref(true);
const sessionError = ref("");
const permissionDirty = ref(false);
const departmentScopeBusy = ref(false);
const workspaceDetailDirty = ref(false);
const workspaceDetailSaving = ref(false);
const discardConfirmOpen = ref(false);
const pendingNavigation = ref(null);
const notification = ref(null);
let notificationSequence = 0;
let currentIdentityKey = loginSessionIdentityKey(loadLoginSession());
let stopSessionKeepAlive = null;
let disposed = false;
let sessionRefreshSequence = 0;
let historyRestoreTargetIndex = null;
let queuedHistoryDelta = null;
let currentHistoryIndex = historyStateIndex();
let entryViewResolved = false;

if (currentHistoryIndex === null) {
  currentHistoryIndex = 0;
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "");
}

const canManageApp = computed(() => Boolean(session.value?.canManageApp));
const hasLoginSession = computed(() => Boolean(
  session.value?.sessionId || session.value?.userId || session.value?.actorUserId,
));
const externalErrors = ref([]);
let externalSync = null;
provide(externalSyncKey, { errors: externalErrors, refresh: () => externalSync?.run({ force: true }) });
watch(() => [sessionLoading.value, sessionError.value, hasLoginSession.value, sessionContextKey(session.value)], () => {
  externalSync?.dispose(); externalSync = null; externalErrors.value = [];
  if (sessionLoading.value || sessionError.value || !hasLoginSession.value) return;
  externalSync = createExternalTaskSync({ api: taskApi, coordinationKey: sessionContextKey(session.value),
    onState: value => { externalErrors.value = value; },
    onRefresh: () => {
      if (!dashboardDirty.value && !dashboardBusy.value) dashboardRef.value?.reload?.({ silent: true });
      window.dispatchEvent(new Event('task-external-updated'));
    } });
  void externalSync.run();
}, { immediate: true });
function refreshExternalSources() { if (!document.hidden) void externalSync?.run(); }
const externalTimer = window.setInterval(refreshExternalSources, 30_000);
document.addEventListener('visibilitychange', refreshExternalSources);
onBeforeUnmount(() => {
  externalSync?.dispose(); window.clearInterval(externalTimer);
  document.removeEventListener('visibilitychange', refreshExternalSources);
});
watch(() => loginSessionIdentityKey(session.value), (identity, previous) => {
  if (identity === previous) return;
  dashboardTaskRequest.value = null;
  clearTaskNodeClipboard(previous);
  workspaceClipboard.value = null;
});
watch(() => sessionContextKey(session.value), (context, previous) => {
  if (context === previous) return;
  if (dashboardDetailMounted.value) {
    workspaceDetailDirty.value = false;
    workspaceDetailSaving.value = false;
    discardConfirmOpen.value = false;
    pendingNavigation.value = null;
  }
  dashboardTaskRequest.value = null;
  dashboardDetailMounted.value = false;
  dashboardDetailOpen.value = false;
});

function handleWorkspaceClipboardChange(value) {
  workspaceClipboard.value = value ? { ...value } : null;
}

function handleWorkspaceClipboardStorage(event) {
  const owner = loginSessionIdentityKey(session.value);
  if (event.key === taskNodeClipboardStorageKey(owner)) {
    workspaceClipboard.value = loadTaskNodeClipboard(owner);
  }
}
const sidebarItems = computed(() => [
  { id: "dashboard", label: "工作台", icon: LayoutDashboard, path: dashboardUrl() },
  { id: "workspace", label: "任务脑图", icon: Network, path: workspaceUrl(), contentTab: "mindmap" },
  { id: "text-mindmaps", label: "文本脑图", icon: NotebookPen, path: TEXT_MAP_PATH },
  ...(canManageApp.value
    ? [{ id: "settings", label: "设置", icon: Settings, path: permissionSettingsUrl("permissions"), tab: "permissions" }]
    : []),
]);

function resolvePage(pathname) {
  const normalized = String(pathname || "").replace(/\/+$/, "") || "/";
  if (normalized === DASHBOARD_PATH.replace(/\/+$/, "")) return "dashboard";
  if (normalized === TEXT_MAP_PATH.replace(/\/+$/, "")) return "text-mindmaps";
  if (normalized === PERMISSION_SETTINGS_PATH.replace(/\/+$/, "")) return "permissions";
  if (isLegacySettingsPath(pathname)) return "permissions";
  return "workspace";
}

function isLegacySettingsPath(pathname = window.location.pathname) {
  return String(pathname || "").replace(/\/+$/, "") === LEGACY_SETTINGS_PATH.replace(/\/+$/, "");
}

function normalizedHistoryState(state) {
  return state && typeof state === "object" ? state : {};
}

function historyStateIndex(state = window.history.state) {
  const value = Number(normalizedHistoryState(state)[HISTORY_INDEX_KEY]);
  return Number.isInteger(value) ? value : null;
}

function readViewFromUrl() {
  const value = normalizeTaskWorkspaceView(new URLSearchParams(window.location.search).get("view"));
  // Older links used mind/person; keep them usable after the view rename.
  if (value === "mind") return "company";
  if (value === "person") return "personal";
  return VIEW_OPTIONS.some((item) => item.id === value) || /^custom:\d+$/.test(value || "")
    ? value : "company";
}

function readAppSettingsTab() {
  const value = new URLSearchParams(window.location.search).get("tab");
  if (isLegacySettingsPath() && value !== "tags") return "departments";
  return APP_SETTINGS_TABS.has(value) ? value : "permissions";
}

function permissionSettingsUrl(tab = appSettingsTab.value) {
  const normalizedTab = APP_SETTINGS_TABS.has(tab) ? tab : "permissions";
  return `${PERMISSION_SETTINGS_PATH}?tab=${encodeURIComponent(normalizedTab)}`;
}

function workspaceUrl(view = activeView.value) {
  const params = new URLSearchParams();
  if (view !== "company") params.set("view", view);
  const query = params.toString();
  return `${APP_PATH}${query ? `?${query}` : ""}`;
}

function currentPageUrl() {
  if (currentPage.value === "dashboard") return dashboardUrl();
  if (currentPage.value === "text-mindmaps") return textMapUrl(textMapId.value);
  if (currentPage.value === "permissions") return permissionSettingsUrl(appSettingsTab.value);
  return workspaceUrl(activeView.value);
}

function readDashboardFilters() {
  const params = new URLSearchParams(window.location.search);
  return { section: normalizeDashboardSection(params.get("section")),
    search: (params.get("search") || "").slice(0, 200) };
}

function dashboardUrl() {
  const params = new URLSearchParams();
  if (dashboardSection.value !== "todo") params.set("section", dashboardSection.value);
  if (dashboardSearch.value) params.set("search", dashboardSearch.value);
  return `${DASHBOARD_PATH}${params.size ? `?${params}` : ""}`;
}

function handleDashboardFilters({ section, search }) {
  dashboardSection.value = normalizeDashboardSection(section);
  dashboardSearch.value = String(search || "").slice(0, 200);
  if (currentPage.value === "dashboard") replaceAppHistory(dashboardUrl());
}

function textMapUrl(id = "") {
  return `${TEXT_MAP_PATH}${id ? `?map=${encodeURIComponent(id)}` : ""}`;
}

function handleTextMapChange(id) {
  textMapId.value = id;
  if (currentPage.value === "text-mindmaps") replaceAppHistory(textMapUrl(id));
}

function pushAppHistory(path) {
  if (`${window.location.pathname}${window.location.search}` === path) return false;
  currentHistoryIndex += 1;
  window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", path);
  return true;
}

function replaceAppHistory(path) {
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "", path);
}

function isAuthenticationError(reason) {
  const status = Number(reason?.status || 0);
  const message = reason instanceof Error ? reason.message : "";
  return status === 401
    || status === 403
    || message.includes("Missing auth token")
    || message.includes("登录已失效");
}

function sessionContextKey(value) {
  return [
    loginSessionIdentityKey(value),
    String(value?.canManageApp ?? ""),
    String(value?.appPermission ?? ""),
    String(value?.isSystemAdmin ?? ""),
    String(value?.authVersion ?? ""),
    String(value?.nick ?? value?.name ?? ""),
  ].join("|");
}

function redirectToLogin(message = "") {
  clearLoginSession();
  const params = new URLSearchParams();
  if (message) params.set("error", message);
  window.location.assign(params.toString() ? `/auth/?${params}` : "/auth/");
}

async function refreshSession() {
  const sequence = ++sessionRefreshSequence;
  sessionLoading.value = true;
  sessionError.value = "";
  const cachedSession = loadLoginSession();
  const requestContextKey = sessionContextKey(cachedSession);
  const isCurrentRefresh = () => (
    !disposed
    && sequence === sessionRefreshSequence
    && sessionContextKey(loadLoginSession()) === requestContextKey
  );
  try {
    const validated = await validateLoginSession(cachedSession);
    const appSession = await apiGet("/api/task-management/session/");
    // A login, logout, or proxy switch in another tab can happen while the
    // two validation requests are in flight. Do not let that older response
    // install an obsolete session in the current tab.
    if (!isCurrentRefresh()) return;
    const nextSession = {
      ...(cachedSession || {}),
      ...validated,
      ...appSession,
    };
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    saveLoginSession(nextSession, { broadcast: false });
    // Portal reopens the bare app URL. Restore only after identity validation;
    // explicit view links and browser history keep their own route selection.
    if (!entryViewResolved) {
      entryViewResolved = true;
      if (!entryHasView && `${window.location.pathname}${window.location.search}` === entryRoute) {
        activeView.value = loadTaskLastView(nextSession.userId || nextSession.id) || "company";
        if (currentPage.value === "workspace") replaceAppHistory(workspaceUrl(activeView.value));
      }
    }
  } catch (reason) {
    if (!isCurrentRefresh()) return;
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
      return;
    }
    sessionError.value = reason instanceof Error ? reason.message : "应用权限加载失败";
  } finally {
    if (!disposed && sequence === sessionRefreshSequence) sessionLoading.value = false;
  }
}

function handleSessionChange(event) {
  if (disposed) return;
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (event?.detail?.remote && currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    window.location.reload();
    return;
  }
  currentIdentityKey = nextIdentityKey;
  session.value = nextSession
    ? { ...(session.value || {}), ...nextSession }
    : { nick: "当前用户", userId: "" };
  if (nextSession?.sessionId || nextSession?.userId || nextSession?.actorUserId) {
    // A login event can recover the app while the previous refresh was
    // showing a transient network error. Let the authenticated workspace
    // mount immediately instead of leaving the stale error gate in place.
    sessionError.value = "";
  }
}

function handleKeepAliveError(reason) {
  if (isAuthenticationError(reason)) {
    redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
  }
}

async function validateAppSession() {
  const cachedSession = loadLoginSession();
  const validated = await validateLoginSession(cachedSession);
  const appSession = await apiGet("/api/task-management/session/");
  return {
    ...(cachedSession || {}),
    ...validated,
    ...appSession,
  };
}

function handleKeepAliveValidated(nextSession) {
  if (!nextSession || disposed) return;
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    window.location.reload();
    return;
  }
  currentIdentityKey = nextIdentityKey;
  session.value = { ...(session.value || {}), ...nextSession };
  saveLoginSession(session.value, { broadcast: false });
  sessionError.value = "";
}

function showToast(payload) {
  const options = typeof payload === "string" ? { message: payload } : (payload || {});
  const message = String(options.message || "").trim();
  if (!message) return;
  const requestedTone = options.tone || options.type;
  const tone = ["success", "warning", "error"].includes(requestedTone) ? requestedTone : "success";
  const requestedDuration = Number(options.duration);
  notification.value = {
    key: ++notificationSequence,
    message,
    tone,
    persistent: Boolean(options.persistent),
    duration: Number.isFinite(requestedDuration) && requestedDuration > 0 ? requestedDuration : 3000,
  };
}

function closeNotification(key) {
  if (key != null && notification.value?.key !== key) return;
  notification.value = null;
}

function applyWorkspaceView(view, { replace = false, syncWorkspace = true } = {}) {
  view = normalizeTaskWorkspaceView(view);
  if (!VIEW_OPTIONS.some((item) => item.id === view) && !/^custom:\d+$/.test(view)) return;
  activeView.value = view;
  const path = workspaceUrl(view);
  if (replace) replaceAppHistory(path);
  else pushAppHistory(path);
  if (syncWorkspace) taskWorkspaceRef.value?.selectView?.(view);
}

function performNavigation(item) {
  if (item?.id === "dashboard") {
    dashboardTaskRequest.value = null;
    currentPage.value = "dashboard";
    pushAppHistory(dashboardUrl());
    return;
  }
  if (item?.id === "dashboard-task") {
    const taskId = String(item.task?.taskId || item.task?.id || "");
    if (!/^\d+$/.test(taskId)) return;
    dashboardDetailMounted.value = true;
    dashboardDetailOpen.value = true;
    dashboardTaskRequest.value = { id: taskId, returnFocus: document.activeElement };
    return;
  }
  if (item?.id === "dashboard-task-source") {
    const taskId = String(item.taskId || "");
    if (!/^\d+$/.test(taskId)) return;
    dashboardTaskRequest.value = { id: taskId, locateSource: true };
    dashboardDetailOpen.value = false;
    currentPage.value = "workspace";
    applyWorkspaceView("personal", { syncWorkspace: false });
    return;
  }
  if (item?.id === "text-mindmaps") {
    currentPage.value = "text-mindmaps";
    pushAppHistory(textMapUrl(textMapId.value));
    return;
  }
  if (item?.id === "history-traverse") {
    traverseHistoryAfterRestore(item.delta);
    return;
  }
  if (item?.id === "app-settings-tab") {
    performAppSettingsTab(item.tab);
    return;
  }
  if (item?.id === "settings") {
    if (!canManageApp.value) {
      showToast({ message: "当前账号没有应用权限管理权限", tone: "warning" });
      return;
    }
    currentPage.value = "permissions";
    appSettingsTab.value = APP_SETTINGS_TABS.has(item.tab) ? item.tab : "permissions";
    pushAppHistory(permissionSettingsUrl(appSettingsTab.value));
    return;
  }
  if (item?.id === "workspace") {
    currentPage.value = "workspace";
    if (item.contentTab === "mindmap") taskWorkspaceRef.value?.selectContentTab?.("mindmap");
    applyWorkspaceView(item.view || activeView.value);
    return;
  }
  if (item?.path && !item.path.startsWith(APP_PATH)) {
    window.location.assign(item.path);
    return;
  }
  if (!VIEW_OPTIONS.some((view) => view.id === item?.id) && !/^custom:\d+$/.test(item?.id || "")) return;
  currentPage.value = "workspace";
  applyWorkspaceView(item.id);
}

function requestNavigation(item) {
  if (departmentScopeBusy.value) {
    showToast({ message: "应用部门设置正在保存，请稍候", tone: "warning" });
    return;
  }
  if (workspaceDetailSaving.value || textMapBusy.value || dashboardBusy.value) {
    showToast({ message: "修改尚未保存，请先等待完成或处理保存提示", tone: "warning" });
    return;
  }
  if (!continueAfterTaskProcessClose(() => requestNavigation(item))) return;
  if ((currentPage.value === "permissions" && permissionDirty.value) || workspaceDetailDirty.value || textMapDirty.value || dashboardDirty.value) {
    pendingNavigation.value = item;
    discardConfirmOpen.value = true;
    return;
  }
  performNavigation(item);
}

function performAppSettingsTab(tab) {
  if (!APP_SETTINGS_TABS.has(tab) || !canManageApp.value) return;
  appSettingsTab.value = tab;
  const path = permissionSettingsUrl(tab);
  if (`${window.location.pathname}${window.location.search}` !== path) {
    pushAppHistory(path);
  }
}

function requestAppSettingsTab(tab) {
  if (departmentScopeBusy.value) return;
  if (!APP_SETTINGS_TABS.has(tab) || !canManageApp.value) return;
  if (appSettingsTab.value === tab) return;
  if (permissionDirty.value) {
    pendingNavigation.value = { id: "app-settings-tab", tab };
    discardConfirmOpen.value = true;
    return;
  }
  performAppSettingsTab(tab);
}

function handleSidebarItem(item) {
  requestNavigation(item);
}

function handleWorkspaceViewChange(view) {
  if (currentPage.value !== "workspace" || activeView.value === view) return;
  // The workspace emits this after it has already switched projection (for
  // example while locating another occurrence of the open task). Only sync
  // parent navigation state here; calling selectView() back into the child
  // would cancel that in-flight navigation and close its detail drawer.
  applyWorkspaceView(view, { syncWorkspace: false });
}

function handleWorkspaceError(payload) {
  const options = payload && typeof payload === "object" && !(payload instanceof Error) ? payload : {};
  const message = typeof payload === "string"
    ? payload
    : (payload?.message || "任务工作区操作失败");
  showToast({ ...options, message, tone: "error", persistent: true });
}


function handlePermissionDirtyChange(dirty) {
  permissionDirty.value = Boolean(dirty);
}

function handleWorkspaceDetailDirtyChange(dirty) {
  workspaceDetailDirty.value = Boolean(dirty);
}

function handleWorkspaceDetailSavingChange(saving) {
  workspaceDetailSaving.value = Boolean(saving);
}

function handlePermissionRefreshConfirmChange() {
  // The settings component owns its refresh confirmation dialog.  This hook
  // remains part of the integration contract for parity with other apps.
}

async function handlePermissionsSaved() {
  permissionDirty.value = false;
  // Re-evaluate the effective app permission immediately.  In particular, an
  // administrator may remove their own last rule; waiting for keep-alive would
  // leave the settings screen available until the next scheduled refresh.
  await refreshSession();
}

function continueEditing() {
  pendingNavigation.value = null;
  discardConfirmOpen.value = false;
}

async function discardAndContinue() {
  const item = pendingNavigation.value;
  pendingNavigation.value = null;
  discardConfirmOpen.value = false;
  permissionDirty.value = false;
  workspaceDetailDirty.value = false;
  taskWorkspaceRef.value?.discardNavigationDrafts?.();
  dashboardDetailRef.value?.discardNavigationDrafts?.();
  await textMapRef.value?.discardDraft?.();
  textMapDirty.value = false;
  await dashboardRef.value?.discardDraft?.();
  dashboardDirty.value = false;
  performNavigation(item);
}

function traverseHistoryAfterRestore(delta) {
  if (!delta) return;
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

function guardPopNavigation(nextIndex) {
  if (nextIndex !== null) {
    const delta = restoreCurrentHistoryEntry(nextIndex);
    if (!delta) return false;
    if (!continueAfterTaskProcessClose(() => traverseHistoryAfterRestore(delta))) return true;
    if (departmentScopeBusy.value || workspaceDetailSaving.value || textMapBusy.value || dashboardBusy.value) {
      showToast({ message: "修改尚未保存，请先等待完成或处理保存提示", tone: "warning" });
    } else if (!discardConfirmOpen.value) {
      pendingNavigation.value = { id: "history-traverse", delta };
      discardConfirmOpen.value = true;
    }
    return true;
  }

  // Older history entries may predate indexed navigation. Recreate the
  // current entry once, then a confirmed Back can traverse to that entry.
  pushAppHistory(currentPageUrl());
  if (!continueAfterTaskProcessClose(() => traverseHistoryAfterRestore(-1))) return true;
  if (departmentScopeBusy.value || workspaceDetailSaving.value || textMapBusy.value || dashboardBusy.value) {
    showToast({ message: "修改尚未保存，请先等待完成或处理保存提示", tone: "warning" });
  } else if (!discardConfirmOpen.value) {
    pendingNavigation.value = { id: "history-traverse", delta: -1 };
    discardConfirmOpen.value = true;
  }
  return true;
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
  if (departmentScopeBusy.value) {
    guardPopNavigation(nextIndex);
    return;
  }
  if (currentPage.value === "dashboard" && (dashboardDirty.value || dashboardBusy.value || workspaceDetailDirty.value || workspaceDetailSaving.value)) {
    guardPopNavigation(nextIndex);
    return;
  }
  if (currentPage.value === "text-mindmaps" && (textMapDirty.value || textMapBusy.value)) {
    guardPopNavigation(nextIndex);
    return;
  }
  const nextAppTab = nextPage === "permissions" ? readAppSettingsTab() : "";
  const nextUrl = `${window.location.pathname}${window.location.search}`;
  const nextView = nextPage === "workspace" ? readViewFromUrl() : "";
  const hasLegacyDepartmentId = nextView === "department"
    && new URLSearchParams(window.location.search).has("departmentId");
  if (hasLegacyDepartmentId && currentPage.value === "workspace" && activeView.value === "department") {
    if (nextIndex !== null) currentHistoryIndex = nextIndex;
    replaceAppHistory(workspaceUrl("department"));
    return;
  }
  if (nextUrl === currentPageUrl()) {
    if (nextIndex !== null) currentHistoryIndex = nextIndex;
    return;
  }
  if (currentPage.value === "workspace" && (workspaceDetailDirty.value || workspaceDetailSaving.value)) {
    guardPopNavigation(nextIndex);
    return;
  }
  if (
    currentPage.value === "permissions"
    && nextPage === "permissions"
    && nextAppTab !== appSettingsTab.value
    && permissionDirty.value
  ) {
    guardPopNavigation(nextIndex);
    return;
  }
  if (currentPage.value === "permissions" && nextPage !== "permissions" && permissionDirty.value) {
    guardPopNavigation(nextIndex);
    return;
  }
  if (nextIndex !== null) currentHistoryIndex = nextIndex;
  currentPage.value = nextPage;
  dashboardTaskRequest.value = null;
  if (nextPage === "dashboard") {
    const filters = readDashboardFilters();
    dashboardSection.value = filters.section;
    dashboardSearch.value = filters.search;
  }
  if (nextPage === "text-mindmaps") textMapId.value = new URLSearchParams(window.location.search).get("map") || "";
  if (nextPage === "permissions") {
    appSettingsTab.value = nextAppTab;
    if (isLegacySettingsPath()) replaceAppHistory(permissionSettingsUrl());
  } else if (nextPage === "workspace") {
    activeView.value = nextView;
    taskWorkspaceRef.value?.selectView?.(activeView.value);
    if (hasLegacyDepartmentId) replaceAppHistory(workspaceUrl("department"));
  }
}

function handleBeforeUnload(event) {
  if (!departmentScopeBusy.value && !permissionDirty.value && !workspaceDetailDirty.value && !workspaceDetailSaving.value && !textMapDirty.value && !textMapBusy.value && !dashboardDirty.value && !dashboardBusy.value) return;
  event.preventDefault();
  event.returnValue = "";
}

onMounted(async () => {
  window.addEventListener("storage", handleWorkspaceClipboardStorage);
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  if (isLegacySettingsPath()) replaceAppHistory(permissionSettingsUrl());
  if (currentPage.value === "workspace" && activeView.value === "department"
    && new URLSearchParams(window.location.search).has("departmentId")) {
    replaceAppHistory(workspaceUrl("department"));
  }

  await refreshSession();
  if (disposed) return;

  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => hasLoginSession.value,
    validate: validateAppSession,
    onValidated: handleKeepAliveValidated,
    onError: handleKeepAliveError,
  });

});

onBeforeUnmount(() => {
  disposed = true;
  sessionRefreshSequence += 1;
  window.removeEventListener("storage", handleWorkspaceClipboardStorage);
  window.removeEventListener("popstate", handlePopState);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div class="task-app-shell task-app-shell-desktop" :class="{ 'is-department-scope-page': currentPage === 'permissions' && appSettingsTab === 'departments' }">

    <PlatformSidebar
      fixed
      module-title="任务管理系统"
      module-subtitle="任务协作与工作计划"
      :module-icon="ListTodo"
      :items="sidebarItems"
      :active-item-id="currentPage === 'dashboard' ? 'dashboard' : currentPage === 'text-mindmaps' ? 'text-mindmaps' : currentPage === 'permissions' ? 'settings' : 'workspace'"
      @item-click="handleSidebarItem"
    />

    <main class="task-main task-main-desktop" :class="{ 'is-settings-page': currentPage === 'permissions' }">
      <section v-if="currentPage === 'permissions'" class="task-settings-page">
        <nav class="task-settings-tabs" aria-label="设置页面">
          <div role="tablist" aria-label="设置页面">
            <button
              id="task-permission-settings-tab"
              type="button"
              class="task-settings-tab"
              :class="{ 'is-active': appSettingsTab === 'permissions' }"
              role="tab"
              :aria-selected="appSettingsTab === 'permissions'"
              aria-controls="task-permission-settings-panel"
              data-ai-action="task.settings.app.permissions"
              @click="requestAppSettingsTab('permissions')"
            >权限分配</button>
            <button
              id="task-department-settings-tab"
              type="button"
              class="task-settings-tab"
              :class="{ 'is-active': appSettingsTab === 'departments' }"
              role="tab"
              :aria-selected="appSettingsTab === 'departments'"
              aria-controls="task-department-settings-panel"
              data-ai-action="task.settings.app.departments"
              @click="requestAppSettingsTab('departments')"
            >应用部门设置</button>
          </div>
        </nav>
        <section
          v-if="appSettingsTab === 'permissions'"
          id="task-permission-settings-panel"
          class="task-settings-workspace"
          role="tabpanel"
          aria-labelledby="task-permission-settings-tab"
        >
          <div v-if="sessionLoading" class="task-access-state" role="status">
            <LoaderCircle class="task-access-state-icon task-spin" aria-hidden="true" />
            <strong>正在校验应用权限</strong>
          </div>
          <div v-else-if="sessionError" class="task-access-state task-access-state-error" role="alert">
            <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
            <strong>{{ sessionError }}</strong>
            <button type="button" class="task-access-retry" @click="refreshSession">
              <RotateCcw aria-hidden="true" />重试
            </button>
          </div>
          <div v-else-if="!hasLoginSession" class="task-access-state" role="status">
            <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
            <strong>尚未登录</strong>
            <span>请先登录后再打开任务管理系统。</span>
            <button type="button" class="task-access-retry" @click="redirectToLogin()">去登录</button>
          </div>
          <div v-else-if="!canManageApp" class="task-access-state" role="status">
            <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
            <strong>暂无管理员权限</strong>
            <span>请联系应用管理员为当前账号分配权限。</span>
          </div>
          <AdminPermissionSettings
            v-else
            :session="session"
            @dirty-change="handlePermissionDirtyChange"
            @confirm-open-change="handlePermissionRefreshConfirmChange"
            @saved="handlePermissionsSaved"
            @error="handleWorkspaceError"
          />
        </section>
        <section
          v-else
          id="task-department-settings-panel"
          class="task-settings-workspace"
          role="tabpanel"
          aria-labelledby="task-department-settings-tab"
        >
          <div v-if="sessionLoading" class="task-access-state" role="status">
            <LoaderCircle class="task-access-state-icon task-spin" aria-hidden="true" />
            <strong>正在校验应用权限</strong>
          </div>
          <div v-else-if="sessionError" class="task-access-state task-access-state-error" role="alert">
            <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
            <strong>{{ sessionError }}</strong>
            <button type="button" class="task-access-retry" @click="refreshSession">
              <RotateCcw aria-hidden="true" />重试
            </button>
          </div>
          <div v-else-if="!hasLoginSession" class="task-access-state" role="status">
            <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
            <strong>尚未登录</strong>
            <span>请先登录后再打开任务管理系统。</span>
            <button type="button" class="task-access-retry" @click="redirectToLogin()">去登录</button>
          </div>
          <div v-else-if="!canManageApp" class="task-access-state" role="status">
            <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
            <strong>暂无管理员权限</strong>
            <span>请联系应用管理员为当前账号分配权限。</span>
          </div>
          <DepartmentSettings
            v-else
            :session="session"
            :can-manage="canManageApp"
            @dirty-change="handlePermissionDirtyChange"
            @busy-change="departmentScopeBusy = $event"
            @saved="permissionDirty = false"
            @error="handleWorkspaceError"
          />
        </section>
      </section>

      <section v-else-if="sessionLoading" class="task-access-state" role="status">
        <LoaderCircle class="task-access-state-icon task-spin" aria-hidden="true" />
        <strong>正在校验登录状态</strong>
      </section>
      <section v-else-if="sessionError" class="task-access-state task-access-state-error" role="alert">
        <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
        <strong>{{ sessionError }}</strong>
        <button type="button" class="task-access-retry" @click="refreshSession">
          <RotateCcw aria-hidden="true" />重试
        </button>
      </section>
      <section v-else-if="!hasLoginSession" class="task-access-state" role="status">
        <ShieldAlert class="task-access-state-icon" aria-hidden="true" />
        <strong>尚未登录</strong>
        <span>请先登录后再打开任务管理系统。</span>
        <button type="button" class="task-access-retry" @click="redirectToLogin()">去登录</button>
      </section>
      <template v-else-if="currentPage === 'dashboard'">
      <TaskDashboard
        :key="sessionContextKey(session)"
        ref="dashboardRef"
        :session="session"
        :suspended="discardConfirmOpen || dashboardDetailOpen"
        :initial-section="dashboardSection"
        :initial-search="dashboardSearch"
        @filters-change="handleDashboardFilters"
        @open-task="requestNavigation({ id: 'dashboard-task', task: $event })"
        @navigate="requestNavigation"
        @dirty-change="dashboardDirty = $event"
        @busy-change="dashboardBusy = $event"
        @toast="showToast"
      />
      <TaskWorkspace
        v-if="dashboardDetailMounted"
        :key="`dashboard-detail-${sessionContextKey(session)}`"
        ref="dashboardDetailRef"
        detail-only
        :session="session"
        :session-ready="!sessionLoading && !sessionError && hasLoginSession"
        :open-task-request="dashboardTaskRequest"
        :detail-suspended="discardConfirmOpen"
        @task-opened="dashboardTaskRequest = null"
        @detail-closed="dashboardDetailOpen = false"
        @updated="dashboardRef?.reload?.({ silent: true })"
        @source-navigate="requestNavigation({ id: 'dashboard-task-source', taskId: $event.taskId })"
        @detail-dirty-change="handleWorkspaceDetailDirtyChange"
        @detail-saving-change="handleWorkspaceDetailSavingChange"
        @toast="showToast"
        @error="handleWorkspaceError"
      />
      </template>
      <TextMindMapWorkspace
        v-else-if="currentPage === 'text-mindmaps'"
        :key="loginSessionIdentityKey(session)"
        ref="textMapRef"
        :session="session"
        :initial-id="textMapId"
        :suspended="discardConfirmOpen"
        @document-change="handleTextMapChange"
        @dirty-change="textMapDirty = $event"
        @busy-change="textMapBusy = $event"
        @toast="showToast"
      />
      <TaskWorkspace
        v-else
        ref="taskWorkspaceRef"
        :session="session"
        :session-ready="!sessionLoading && !sessionError && hasLoginSession"
        :shared-clipboard="workspaceClipboard"
        :initial-view="activeView"
        :open-task-request="dashboardTaskRequest"
        :detail-suspended="discardConfirmOpen"
        @task-opened="dashboardTaskRequest = null"
        @view-change="handleWorkspaceViewChange"
        @request-view-change="(view) => requestNavigation({ id: 'workspace', view })"
        @clipboard-change="handleWorkspaceClipboardChange"
        @detail-dirty-change="handleWorkspaceDetailDirtyChange"
        @detail-saving-change="handleWorkspaceDetailSavingChange"
        @toast="showToast"
        @error="handleWorkspaceError"
      />
    </main>

    <UnsavedChangesDialog
      :open="discardConfirmOpen"
      :layer="360"
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />
    <TaskNoticeToast :notice="notification" @close="closeNotification" />
  </div>
</template>

<style scoped>
.task-app-shell-desktop { min-width: 1180px; }
@media (min-width: 768px) {
  .task-app-shell-desktop.is-department-scope-page { min-width: 0; }
}
.task-main-desktop { min-width: 0; }
.task-access-state {
  display: flex;
  min-height: 320px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 32px;
  color: #475569;
  text-align: center;
}
.task-access-state strong { color: #0f172a; font-size: 15px; }
.task-access-state span { color: #64748b; font-size: 13px; }
.task-access-state-icon { width: 28px; height: 28px; color: #64748b; }
.task-access-state-error .task-access-state-icon { color: #b91c1c; }
.task-access-retry {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  padding: 7px 11px;
  color: #334155;
  cursor: pointer;
  font-size: 12px;
  font-weight: 700;
}
.task-access-retry:hover,
.task-access-retry:focus-visible { border-color: #93c5fd; background: #eff6ff; color: #1d4ed8; outline: 0; }
.task-access-retry svg { width: 15px; height: 15px; }
.task-spin { animation: task-spin 1s linear infinite; }
@keyframes task-spin { to { transform: rotate(360deg); } }
</style>
