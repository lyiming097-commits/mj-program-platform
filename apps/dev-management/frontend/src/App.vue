<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { installTaskSourceLocation } from "@/data/task-source-location.js";
import {
  Archive,
  ChartColumn,
  Calendar,
  Code2,
  Cpu,
  FolderKanban,
  ListChecks,
  PanelsTopLeft,
  RotateCcw,
  Settings,
  ShieldAlert,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import { Lightbulb } from "@lucide/vue";
import { PlatformSoftwareSuggestions, isSoftwareSuggestionsPath, useSoftwareSuggestionsContext } from "@platform-ui";
import { APP_CAPABILITIES, hasAppCapability } from "@/access";
import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";
import AttachmentUploadPanel from "@/components/AttachmentUploadPanel.vue";
import AuditLogBoard from "@/components/AuditLogBoard.vue";
import GeneralSettingsBoard from "@/components/GeneralSettingsBoard.vue";
import DevManagementLoadingState from "@/components/DevManagementLoadingState.vue";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import DevManagementToast from "@/components/DevManagementToast.vue";
import WorkspacePageStack from "@/components/product-development/WorkspacePageStack.vue";
import { useAttachmentUploadQueue } from "@/components/product-development/useAttachmentUploadQueue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useDevManagementNotifications } from "@/data/useDevManagementNotifications";
import { setBusinessPeopleIdentity } from "@/data/useDevManagementDirectories";
import { installDesktopLayout } from "@/data/desktop-layout.js";
import { applyCanvasAppearance } from "@/data/canvas-appearance";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";
import {
  acknowledgeParticipantPermissionNotice,
  getPermissionNoticeStorage,
  resolveParticipantPermissionNotice,
} from "@/data/permission-notice";

const MallStatisticsBoard = defineAsyncComponent(() => import("@/components/MallStatisticsBoard.vue"));
const PersonnelBoard = defineAsyncComponent(() => import("@/components/PersonnelBoard.vue"));
const APP_PATH = "/dev-management/";
const SUGGESTIONS_PATH = "/dev-management/suggestions/";
const REQUIREMENTS_PATH = "/dev-management/requirements/";
const SOFTWARE_DEFECTS_PATH = "/dev-management/software-defects/";
const SCHEDULE_PATH = "/dev-management/schedule/";
const PROJECTS_PATH = "/dev-management/projects/";
const TASKS_PATH = "/dev-management/tasks/";
const VERSIONS_PATH = "/dev-management/versions/";
const STATISTICS_PATH = "/dev-management/statistics/";
const TEMPLATE_SETTINGS_PATH = "/dev-management/settings/templates/";
const GENERAL_SETTINGS_PATH = "/dev-management/settings/general/";
const PERSONNEL_SETTINGS_PATH = "/dev-management/settings/personnel/";
const PERMISSION_SETTINGS_PATH = "/dev-management/settings/permissions/";
const MAIN_PERMISSION_SETTINGS_PATH = "/dev-management/settings/main-permissions/";
const INTEGRATED_MAIN_PERMISSION_PATH = `${PERMISSION_SETTINGS_PATH}?item=main-permissions`;
const AUDIT_SETTINGS_PATH = "/dev-management/settings/audit/";

const HISTORY_INDEX_KEY = "__dev_managementHistoryIndex";
const RETIRED_DEMO_STORAGE_KEY = "dev-management-demo-v1";

const restoreLayoutPolicy = installDesktopLayout(document);
onBeforeUnmount(restoreLayoutPolicy);

const startupSession = loadLoginSession();
applyCanvasAppearance(startupSession?.canvasAppearance);
const session = ref(startupSession);

normalizeMainPermissionLocation();
const currentPage = ref(resolvePage(window.location.pathname));
const permissionItem = ref(new URLSearchParams(window.location.search).get("item") || (currentPage.value === "main-permissions" ? "main-permissions" : ""));
const loading = ref(true);
const bootstrapped = ref(hasCachedAppSession(startupSession));
const error = ref("");
const actionError = ref("");

const permissionDirty = ref(false);
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const suggestionsBusy = ref(false);
useSoftwareSuggestionsContext("dev-management", path => requestPermissionAction(() => {
  performNavigation({ path: new URL(path, window.location.origin).pathname });
  nextTick(() => suggestionsRef.value?.navigate(path));
}));
const permissionRefreshConfirmOpen = ref(false);
const generalConfirmOpen = ref(false);
const discardConfirmOpen = ref(false);
const discardConfirmMessage = ref("当前页面的修改尚未保存，离开后本次修改不会保留。");
const workspacePageStackRef = ref(null);
const generalSettingsRef = ref(null);
const personnelRef = ref(null);
const permissionsRef = ref(null);
const statisticsRef = ref(null);
const createdCustomTree = ref(null);
const { toastMessage } = useDevManagementNotifications();
const attachmentUploadQueue = useAttachmentUploadQueue();
const uploadExitConfirmOpen = ref(false);
const participantPermissionNoticeOpen = ref(false);
const permissionNoticeStorage = getPermissionNoticeStorage(window);

let currentIdentityKey = loginSessionIdentityKey(session.value);
watch(() => loginSessionIdentityKey(session.value), setBusinessPeopleIdentity, { immediate: true, flush: "sync" });
let stopSessionKeepAlive = null;
let disposed = false;
let pendingDiscardAction = null;
let pendingUploadExitAction = null;
let historyRestoreTargetIndex = null;
let queuedHistoryDelta = null;
let currentHistoryIndex = historyStateIndex();
let permissionNoticeRole = "";
let permissionNoticeDismissedThisVisit = false;

if (currentHistoryIndex === null) {
  currentHistoryIndex = 0;
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "");
}

const isProxying = computed(() => Boolean(session.value?.isProxying));
const canManagePermissions = computed(() => (
  hasAppCapability(session.value, APP_CAPABILITIES.PERMISSION_MANAGE)
));
const canManageConfiguration = computed(() => (
  hasAppCapability(session.value, APP_CAPABILITIES.CONFIGURATION_MANAGE)
));
const canManageCustomProductTrees = computed(() => (
  hasAppCapability(session.value, APP_CAPABILITIES.REQUIREMENT_EDIT)
));
const canViewAudit = computed(() => (
  hasAppCapability(session.value, APP_CAPABILITIES.AUDIT_VIEW)
));
const canViewTemplates = computed(() => (
  hasAppCapability(session.value, APP_CAPABILITIES.TEMPLATE_VIEW)
));
const canAccessBusiness = computed(() => (
  hasAppCapability(session.value, APP_CAPABILITIES.BUSINESS_ACCESS)
));
const canViewVersions = computed(() => hasAppCapability(session.value, APP_CAPABILITIES.VERSION_VIEW)
  || Object.values(session.value?.versionMainAccess || {}).some(flags => flags.read));
const canManageMainPermissions = computed(() => session.value?.canUseSystemAdmin === true
  || Object.values(session.value?.versionMainAccess || {}).some(flags => flags.manage));
const canViewStatistics = computed(() => hasAppCapability(session.value, APP_CAPABILITIES.REQUIREMENT_VIEW));
const canManagePersonnel = computed(() => hasAppCapability(session.value, APP_CAPABILITIES.PERSONNEL_MANAGE));
const canAccessCurrentPage = computed(() => currentPage.value === "versions" ? canViewVersions.value
  : currentPage.value === "statistics" ? canViewStatistics.value
  : currentPage.value === "personnel" ? canManagePersonnel.value
  : currentPage.value === "permissions" ? canManagePermissions.value || canManageMainPermissions.value || canAccessBusiness.value
  : currentPage.value === "main-permissions" ? canManageMainPermissions.value : canAccessBusiness.value);
const mainPermissionPath = computed(() => INTEGRATED_MAIN_PERMISSION_PATH);
const canViewSettings = computed(() => (
  canAccessBusiness.value
  || canManageConfiguration.value
  || canViewTemplates.value
  || canManagePermissions.value
  || canViewAudit.value
  || canManageMainPermissions.value
));
const workspacePages = new Set(["requirements", "software-defects", "schedule", "projects", "tasks", "versions", "templates"]);
const settingsPages = new Set(["general", "personnel", "templates", "permissions", "main-permissions", "audit"]);
const isWorkspacePage = computed(() => workspacePages.has(currentPage.value));
const isSettingsPage = computed(() => settingsPages.has(currentPage.value));
const isFullHeightPage = computed(() => isWorkspacePage.value || isSettingsPage.value || ["suggestions", "statistics"].includes(currentPage.value));
const currentPageTitle = computed(() => ({
  requirements: "硬件需求",
  "software-defects": "软件需求",
  schedule: "排期计划",
  projects: "项目管理",
  tasks: "任务管理",
  versions: "资料管理",
  statistics: "数据统计",
  general: "通用",
  personnel: "人员列表",
  templates: "项目模板",
  permissions: "权限分配",
  "main-permissions": "主干权限",
  audit: "操作日志",
}[currentPage.value] || "开发管理"));

const sidebarItems = computed(() => [
  {
    id: "requirements",
    label: "硬件需求",
    path: REQUIREMENTS_PATH,
    icon: Cpu,
  },
  {
    id: "software-defects",
    label: "软件需求",
    path: SOFTWARE_DEFECTS_PATH,
    icon: Code2,
  },
  {
    id: "schedule",
    label: "排期计划",
    path: SCHEDULE_PATH,
    icon: Calendar,
  },
  {
    id: "projects",
    label: "项目管理",
    path: PROJECTS_PATH,
    icon: FolderKanban,
  },
  {
    id: "tasks",
    label: "任务管理",
    path: TASKS_PATH,
    icon: ListChecks,
  },
  {
    id: "versions",
    label: "资料管理",
    path: VERSIONS_PATH,
    icon: Archive,
  },
  ...(canViewSettings.value ? [{
    id: "settings",
    label: "系统设置",
    path: canAccessBusiness.value ? GENERAL_SETTINGS_PATH : canViewTemplates.value ? TEMPLATE_SETTINGS_PATH : mainPermissionPath.value,
    icon: Settings,
  }] : []),
  { id: "statistics", label: "数据统计", path: STATISTICS_PATH, icon: ChartColumn },
  { id: "suggestions", label: "本软件优化建议", path: SUGGESTIONS_PATH, icon: Lightbulb },
].filter(item => item.id === "settings" ? canViewSettings.value
  : item.id === "statistics" ? canViewStatistics.value
  : item.id === "versions" ? canViewVersions.value : canAccessBusiness.value));
const settingsSubnavItems = computed(() => [
  ...(canAccessBusiness.value ? [{
    id: "general",
    label: "通用",
    path: GENERAL_SETTINGS_PATH,
  }] : []),
  ...(canViewTemplates.value ? [{
    id: "templates",
    label: "项目模板",
    path: TEMPLATE_SETTINGS_PATH,
  }] : []),
  ...(canManagePermissions.value || (canManageMainPermissions.value) ? [{
    id: "permissions",
    label: "权限分配",
    path: canManagePermissions.value ? PERMISSION_SETTINGS_PATH : INTEGRATED_MAIN_PERMISSION_PATH,
  }] : []),
  ...(canManagePersonnel.value ? [{ id: "personnel", label: "人员列表", path: PERSONNEL_SETTINGS_PATH }] : []),
  ...(canViewAudit.value ? [{
    id: "audit",
    label: "操作日志",
    path: AUDIT_SETTINGS_PATH,
  }] : []),
  ...([]),
]);
const activeSidebarItemId = computed(() => {
  if (settingsPages.has(currentPage.value)) return "settings";
  return currentPage.value;
});

function resolvePage(pathname) {
  pathname = String(pathname || "").split("?")[0];
  if (isSoftwareSuggestionsPath("dev-management", pathname)) return "suggestions";
  const normalized = String(pathname || "").replace(/\/+$/, "") || "/";
  const pathMap = [
    [PERSONNEL_SETTINGS_PATH, "personnel"],
    [GENERAL_SETTINGS_PATH, "general"],
    [AUDIT_SETTINGS_PATH, "audit"],
    [PERMISSION_SETTINGS_PATH, "permissions"],
    [MAIN_PERMISSION_SETTINGS_PATH, "main-permissions"],
    [TEMPLATE_SETTINGS_PATH, "templates"],
    [SCHEDULE_PATH, "schedule"],
    [PROJECTS_PATH, "projects"],
    [TASKS_PATH, "tasks"],
    [VERSIONS_PATH, "versions"],
    [STATISTICS_PATH, "statistics"],
    [SOFTWARE_DEFECTS_PATH, "software-defects"],
    [REQUIREMENTS_PATH, "requirements"],
  ];
  const match = pathMap.find(([path]) => normalized === path.replace(/\/+$/, ""));
  return match?.[1] || "requirements";
}

function normalizeMainPermissionLocation() {
  if (resolvePage(window.location.pathname) === "main-permissions") {
    window.history.replaceState(window.history.state, "", INTEGRATED_MAIN_PERMISSION_PATH);
  }
}

function handlePermissionItemChange(item) {
  permissionItem.value = item;
  if (currentPage.value !== "permissions") return;
  const url = new URL(window.location.href);
  url.searchParams.set("item", item);
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}`);
}

function normalizedHistoryState(state) {
  return state && typeof state === "object" ? state : {};
}

function historyStateIndex(state = window.history.state) {
  const value = Number(normalizedHistoryState(state)[HISTORY_INDEX_KEY]);
  return Number.isInteger(value) ? value : null;
}

function redirectToLogin(message = "") {
  attachmentUploadQueue.cancelAll();
  clearLoginSession();
  const params = new URLSearchParams();
  if (message) {
    params.set("error", message);
  }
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

function hasCachedAppSession(value) {
  return Boolean(
    value
    && Array.isArray(value.appCapabilities)
    && Array.isArray(value.appRoles)
    && typeof value.canAccessBusiness === "boolean"
    && typeof value.canManagePermissions === "boolean"
  );
}

async function refresh() {
  loading.value = true;
  error.value = "";
  actionError.value = "";
  const cachedSession = loadLoginSession();
  try {
    const appSession = await apiGet("/api/dev-management/session/");
    const nextSession = {
      ...(cachedSession || {}),
      ...appSession,
    };
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    applyCanvasAppearance(nextSession.canvasAppearance);
    saveLoginSession(nextSession);
    bootstrapped.value = true;
    syncParticipantPermissionNotice(nextSession);
    if (!canAccessBusiness.value && !canAccessCurrentPage.value && currentPage.value === "requirements") {
      const path = canViewVersions.value ? VERSIONS_PATH : canManageMainPermissions.value ? mainPermissionPath.value : null;
      if (path) { currentPage.value = resolvePage(path); permissionItem.value = new URL(path, window.location.origin).searchParams.get("item") || "main-permissions"; window.history.replaceState(window.history.state, "", path); }
    }
  } catch (reason) {
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
      return;
    }
    const message = reason instanceof Error ? reason.message : "页面加载失败";
    if (bootstrapped.value) actionError.value = message;
    else error.value = message;
  } finally {
    loading.value = false;
  }
}

function syncParticipantPermissionNotice(nextSession) {
  const notice = resolveParticipantPermissionNotice(nextSession, permissionNoticeStorage);
  if (notice.role !== permissionNoticeRole) {
    permissionNoticeRole = notice.role;
    permissionNoticeDismissedThisVisit = false;
  }
  participantPermissionNoticeOpen.value = notice.shouldShow && !permissionNoticeDismissedThisVisit;
}

function dismissParticipantPermissionNotice() {
  permissionNoticeDismissedThisVisit = true;
  participantPermissionNoticeOpen.value = false;
}

function confirmParticipantPermissionNotice() {
  acknowledgeParticipantPermissionNotice(session.value, permissionNoticeStorage);
  dismissParticipantPermissionNotice();
}

function navigate(item) {
  if (!item?.path) {
    return;
  }

  const internalTargetPage = item.path.startsWith(APP_PATH) ? resolvePage(item.path) : "";
  if (["permissions", "main-permissions"].includes(currentPage.value) && ["permissions", "main-permissions"].includes(internalTargetPage)) {
    if (permissionsRef.value?.busy) return;
    performNavigation(item);
    return;
  }
  if (internalTargetPage && internalTargetPage === currentPage.value) {
    performNavigation(item);
    return;
  }
  const recordName = currentPage.value === "software-defects" ? "软件需求" : "硬件需求";
  requestPermissionAction(() => performNavigation(item), {
    editorTitle: `前往${item.label || "其他页面"}前保存${recordName}？`,
    editorMessage: `当前${recordName}有未保存的修改。保存后前往“${item.label || "目标页面"}”，或不保存并直接离开。`,
  });
}

function openVersionRequirement(target) {
  if (target?.kind === "software") workspacePageStackRef.value?.openSoftwareDefectDetail?.(target);
  else workspacePageStackRef.value?.openRequirementDetail?.(target);
}

function openRequirementProject(project) {
  if (!canAccessBusiness.value || !/^[1-9]\d*$/.test(String(project?.id ?? ""))) return;
  performNavigation({ path: PROJECTS_PATH, label: "项目" });
  void nextTick(() => workspacePageStackRef.value?.openProjectDetail?.(project));
}

function reloadWorkspacePage() {
  requestPermissionAction(() => requestUploadExit(() => window.location.reload()));
}

function handleRequirementProductChanged(event) {
  const software = event.kind === "software";
  performNavigation({ path: software ? SOFTWARE_DEFECTS_PATH : REQUIREMENTS_PATH, label: software ? "软件需求" : "硬件需求" });
  void nextTick(() => {
    if (software) workspacePageStackRef.value?.openSoftwareDefectDetail?.(event.item);
    else workspacePageStackRef.value?.openRequirementDetail?.(event.item);
  });
}

function openCustomProductTree(tree) {
  const id = Number(tree?.id ?? tree);
  if (!canManageCustomProductTrees.value || !Number.isInteger(id) || id < 1) return;
  const softwareTree = tree?.productType === "software";
  const targetPath = softwareTree ? SOFTWARE_DEFECTS_PATH : REQUIREMENTS_PATH;
  const targetLabel = softwareTree ? "软件需求" : "硬件需求";
  requestPermissionAction(() => {
    performNavigation({ path: targetPath, label: targetLabel });
    void nextTick(() => {
      if (softwareTree) workspacePageStackRef.value?.openSoftwareCustomProductTree?.(id);
      else workspacePageStackRef.value?.openCustomProductTree?.(id);
    });
  }, {
    editorTitle: `前往${targetLabel}前保存修改？`,
    editorMessage: "当前页面有未保存的修改。保存后进入目录树，或不保存并直接离开。",
  });
}

function openProductCatalog() {
  if (!canManageCustomProductTrees.value) return;
  requestPermissionAction(() => {
    performNavigation({ path: REQUIREMENTS_PATH, label: "硬件需求" });
    void nextTick(() => workspacePageStackRef.value?.openProductCatalog?.());
  }, {
    editorTitle: "前往硬件需求前保存修改？",
    editorMessage: "当前页面有未保存的修改。保存后进入产品目录，或不保存并直接离开。",
  });
}

function performNavigation(item) {
  actionError.value = "";
  if (item.path.startsWith(APP_PATH)) {
    const target = new URL(item.path, window.location.origin);
    if (resolvePage(target.pathname) === "main-permissions") {
      target.pathname = PERMISSION_SETTINGS_PATH;
      target.searchParams.set("item", "main-permissions");
    }
    const path = `${target.pathname}${target.search}${target.hash}`;
    if (window.location.pathname + window.location.search + window.location.hash !== path) {
      currentHistoryIndex += 1;
      window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", path);
    }
    currentPage.value = resolvePage(target.pathname);
    if (currentPage.value === "main-permissions") permissionItem.value = "main-permissions";
    else if (currentPage.value === "permissions" && target.searchParams.has("item")) permissionItem.value = target.searchParams.get("item");
    window.scrollTo({ top: 0, behavior: "auto" });
    return;
  }
  requestUploadExit(() => window.location.assign(item.path));
}

function currentWorkspaceEditor() {
  if (currentPage.value === "personnel") return personnelRef.value;
  if (currentPage.value === "statistics") return statisticsRef.value;
  if (["permissions", "main-permissions"].includes(currentPage.value)) return permissionsRef.value;
  if (currentPage.value === "general") return generalSettingsRef.value;
  if (!workspacePages.has(currentPage.value)) return null;
  return {
    hasPendingChanges: () => workspacePageStackRef.value
      ?.hasPendingChanges?.(currentPage.value) ?? false,
    requestLeave: (action, options = {}) => workspacePageStackRef.value
      ?.requestLeave?.(currentPage.value, action, options) ?? false,
  };
}

function hasCurrentWorkspaceChanges() {
  return Boolean(currentWorkspaceEditor()?.hasPendingChanges?.());
}

const stopTaskSourceLocation = installTaskSourceLocation({
  ready: () => bootstrapped.value && !loading.value,
  async locate(taskId, signal) {
    if (!canAccessBusiness.value) throw new Error("没有开发任务查看权限");
    if (hasCurrentWorkspaceChanges() || permissionDirty.value || suggestionsDirty.value || suggestionsBusy.value
      || discardConfirmOpen.value || permissionRefreshConfirmOpen.value || generalConfirmOpen.value
      || uploadExitConfirmOpen.value || attachmentUploadQueue.hasPendingUploads.value) {
      throw new Error("请先保存或关闭开发管理中正在编辑的内容，再打开任务");
    }
    const identity = loginSessionIdentityKey(session.value);
    if (disposed || signal.aborted) return false;
    performNavigation({ path: TASKS_PATH, label: "任务" });
    await nextTick();
    if (disposed || signal.aborted || identity !== loginSessionIdentityKey(session.value) || currentPage.value !== "tasks") return false;
    return workspacePageStackRef.value?.openExternalTask?.(taskId, { signal });
  },
});
onBeforeUnmount(stopTaskSourceLocation);

function requestPermissionAction(action, options = {}) {
  if (suggestionsBusy.value) { actionError.value = "正在保存，请完成后再离开。"; return false; }
  if (discardConfirmOpen.value || permissionRefreshConfirmOpen.value || generalConfirmOpen.value || uploadExitConfirmOpen.value) {
    return false;
  }
  const workspaceEditor = currentWorkspaceEditor();
  if (workspaceEditor?.hasPendingChanges?.()) {
    return workspaceEditor.requestLeave?.(action, {
      title: options.editorTitle,
      message: options.editorMessage,
    }) ?? false;
  }
  const settingsDirty = (currentPage.value === "permissions" && permissionDirty.value) || suggestionsDirty.value;
  if (!settingsDirty) {
    action();
    return true;
  }
  pendingDiscardAction = action;
  discardConfirmMessage.value = options.message
    || "当前页面的修改尚未保存，离开后本次修改不会保留。";
  discardConfirmOpen.value = true;
  return true;
}

function requestUploadExit(action) {
  if (!attachmentUploadQueue.hasPendingUploads.value) {
    action?.();
    return true;
  }
  pendingUploadExitAction = action;
  uploadExitConfirmOpen.value = true;
  return false;
}

function continueUploading() {
  pendingUploadExitAction = null;
  uploadExitConfirmOpen.value = false;
}

function cancelUploadsAndContinue() {
  const action = pendingUploadExitAction;
  pendingUploadExitAction = null;
  uploadExitConfirmOpen.value = false;
  attachmentUploadQueue.cancelAll();
  action?.();
}

function continueEditing() {
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
}

function discardAndContinue() {
  const action = pendingDiscardAction;
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
  permissionDirty.value = false;
  suggestionsRef.value?.discard();
  suggestionsDirty.value = false;
  if (typeof action === "function") {
    action();
  }
}

function handlePermissionDirtyChange(dirty) {
  permissionDirty.value = Boolean(dirty);
}

function handlePermissionRefreshConfirmChange(open) {
  permissionRefreshConfirmOpen.value = Boolean(open);
}

function handleGeneralConfirmChange(open) {
  generalConfirmOpen.value = Boolean(open);
}

function handleCanvasAppearanceChange(appearance) {
  const nextSession = { ...(session.value || {}), canvasAppearance: appearance };
  session.value = nextSession;
  applyCanvasAppearance(appearance);
  saveLoginSession(nextSession, { broadcast: false });
}

function handleCustomTreeCreated(tree) {
  createdCustomTree.value = tree;
}

async function handlePermissionsSaved() {
  actionError.value = "";
  try {
    const appSession = await apiGet("/api/dev-management/session/");
    const nextSession = { ...(session.value || {}), ...appSession };
    session.value = nextSession;
    saveLoginSession(nextSession, { broadcast: false });
    syncParticipantPermissionNotice(nextSession);
  } catch (reason) {
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
    }
  }
}

function handleMainAccessChange(access) {
  session.value = { ...session.value, versionMainAccess: access };
  saveLoginSession(session.value, { broadcast: false });
}

function handleSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (event?.detail?.remote && currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    requestPermissionAction(() => requestUploadExit(() => window.location.reload()), {
      editorTitle: currentPage.value === "software-defects"
        ? "切换账号前保存软件需求？"
        : "切换账号前保存硬件需求？",
      editorMessage: currentPage.value === "software-defects"
        ? "当前软件需求有未保存的修改。保存后切换账号，或不保存并直接切换。"
        : "当前硬件需求有未保存的修改。保存后切换账号，或不保存并直接切换。",
      message: "当前通用设置有未保存的修改。切换账号后本次修改不会保留。",
    });
    return;
  }
  if (nextIdentityKey !== currentIdentityKey) createdCustomTree.value = null;
  currentIdentityKey = nextIdentityKey;
  session.value = nextSession ? { ...(session.value || {}), ...nextSession } : null;
  applyCanvasAppearance(session.value?.canvasAppearance);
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
  if (!delta) {
    return 0;
  }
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
      if (delta) {
        window.history.go(delta);
      }
    } else if (nextIndex !== null) {
      window.history.go(historyRestoreTargetIndex - nextIndex);
    }
    return;
  }

  normalizeMainPermissionLocation();
  const nextPage = resolvePage(window.location.pathname);
  const workspaceDirty = hasCurrentWorkspaceChanges();
  const settingsPageDirty = currentPage.value === "permissions" && permissionDirty.value;
  const samePageProjectDetailNavigation = currentPage.value === "projects" && workspaceDirty;
  const samePageMaterialsMutation = currentPage.value === "versions" && workspaceDirty;
  const samePageStatisticsMutation = currentPage.value === "statistics" && workspaceDirty;
  if (
    ((nextPage !== currentPage.value && !(["permissions", "main-permissions"].includes(nextPage) && ["permissions", "main-permissions"].includes(currentPage.value))) || currentPage.value === "suggestions" || samePageProjectDetailNavigation || samePageStatisticsMutation || samePageMaterialsMutation)
    && (settingsPageDirty || workspaceDirty || suggestionsDirty.value || suggestionsBusy.value)
  ) {
    if (nextIndex !== null) {
      const delta = restoreCurrentHistoryEntry(nextIndex);
      if (
        delta
        && !discardConfirmOpen.value
        && !permissionRefreshConfirmOpen.value
        && !generalConfirmOpen.value
      ) {
        requestPermissionAction(() => traverseHistoryAfterRestore(delta), {
          editorTitle: currentPage.value === "software-defects"
            ? "离开前保存软件需求？"
            : "离开前保存硬件需求？",
          editorMessage: currentPage.value === "software-defects"
            ? "当前软件需求有未保存的修改。保存后继续浏览器导航，或不保存并直接离开。"
            : "当前硬件需求有未保存的修改。保存后继续浏览器导航，或不保存并直接离开。",
        });
      }
      return;
    }

    currentHistoryIndex += 1;
    window.history.pushState(
      { [HISTORY_INDEX_KEY]: currentHistoryIndex },
      "",
      ({
        requirements: REQUIREMENTS_PATH,
        "software-defects": SOFTWARE_DEFECTS_PATH,
        schedule: SCHEDULE_PATH,
        projects: PROJECTS_PATH,
        tasks: TASKS_PATH,
        versions: VERSIONS_PATH,
        templates: TEMPLATE_SETTINGS_PATH,
        general: GENERAL_SETTINGS_PATH,
        permissions: PERMISSION_SETTINGS_PATH,
        "main-permissions": MAIN_PERMISSION_SETTINGS_PATH,
        audit: AUDIT_SETTINGS_PATH,
        personnel: PERSONNEL_SETTINGS_PATH,
        statistics: "/dev-management/statistics/",
        suggestions: suggestionsRef.value?.getLocation() || SUGGESTIONS_PATH,
      })[currentPage.value] || REQUIREMENTS_PATH,
    );
    requestPermissionAction(() => window.history.back(), {
      editorTitle: currentPage.value === "software-defects"
        ? "离开前保存软件需求？"
        : "离开前保存硬件需求？",
      editorMessage: currentPage.value === "software-defects"
        ? "当前软件需求有未保存的修改。保存后继续浏览器导航，或不保存并直接离开。"
        : "当前硬件需求有未保存的修改。保存后继续浏览器导航，或不保存并直接离开。",
    });
    return;
  }
  if (nextIndex !== null) {
    currentHistoryIndex = nextIndex;
  }
  currentPage.value = nextPage;
  if (nextPage === "main-permissions") permissionItem.value = "main-permissions";
  else if (nextPage === "permissions") permissionItem.value = new URLSearchParams(window.location.search).get("item") || permissionItem.value;
  if (nextPage === "suggestions") { const path = window.location.pathname + window.location.search; nextTick(() => suggestionsRef.value?.navigate(path)); }

}

function handleWorkspaceHistoryPush(event) {
  if (Number.isInteger(event.detail?.index)) currentHistoryIndex = event.detail.index;
}

function handleBeforeUnload(event) {
  const workspaceDirty = hasCurrentWorkspaceChanges();
  if (!permissionDirty.value && !workspaceDirty && !suggestionsDirty.value && !suggestionsBusy.value && !attachmentUploadQueue.hasPendingUploads.value) {
    return;
  }
  event.preventDefault();
  event.returnValue = "";
}

onMounted(async () => {
  try {
    window.localStorage.removeItem(RETIRED_DEMO_STORAGE_KEY);
  } catch {
    // Retired demo state is harmless when browser storage is unavailable.
  }

  window.addEventListener("popstate", handlePopState);
  window.addEventListener("dev-management:history-push", handleWorkspaceHistoryPush);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);

  await refresh();
  if (disposed) {
    return;
  }
  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: () => validateLoginSession(loadLoginSession()),
    onValidated: (validatedSession) => {
      const nextSession = { ...(loadLoginSession() || {}), ...validatedSession };
      const nextIdentityKey = loginSessionIdentityKey(nextSession);
      if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
        requestUploadExit(() => window.location.reload());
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
  window.removeEventListener("dev-management:history-push", handleWorkspaceHistoryPush);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
  attachmentUploadQueue.cancelAll();
});
</script>

<template>
  <div class="app-desktop-canvas min-h-screen bg-[#eef3f9] text-slate-950">

    <PlatformSidebar
      fixed
      module-title="产品开发管理系统"
      module-subtitle="应用模块"
      :module-icon="PanelsTopLeft"
      :items="sidebarItems"
      :active-item-id="activeSidebarItemId"
      @item-click="navigate"
    />

    <main
      class="app-main min-w-0"
      :class="isFullHeightPage ? 'app-workspace-main' : 'min-h-screen'"
      :aria-busy="loading"
    >
      <div
        :class="[
          isFullHeightPage
            ? 'app-workspace-shell'
            : 'mx-auto max-w-[1160px]  py-6  px-8',
        ]"
      >
        <div v-if="isSettingsPage" class="shrink-0 border-b border-slate-200 bg-white">
          <nav class="flex gap-2 overflow-x-auto  py-2 px-4" aria-label="系统设置二级导航" role="tablist">
            <button
              v-for="item in settingsSubnavItems"
              :key="item.id"
              type="button"
              class="inline-flex h-8 shrink-0 items-center rounded-md px-3 text-sm font-medium transition-colors"
              :class="currentPage === item.id
                ? 'bg-slate-900 text-white'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'"
              :aria-selected="currentPage === item.id"
              :tabindex="currentPage === item.id ? 0 : -1"
              role="tab"
              @click="navigate(item)"
            >
              <span>{{ item.label }}</span>
            </button>
          </nav>
        </div>

        <div
          v-if="actionError"
          class="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
          :class="isFullHeightPage ? ' mt-3 mx-4' : 'mb-4'"
          role="alert"
        >
          {{ actionError }}
        </div>

        <div
          v-if="error && !bootstrapped"
          class="flex min-h-[88px] flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-700 shadow-sm"
          :class="isFullHeightPage ? ' m-4' : ''"
          role="alert"
        >
          <span>{{ error }}</span>
          <button
            type="button"
            class="inline-flex h-9 items-center gap-2 rounded-lg border border-red-200 bg-white px-3 font-semibold text-red-700 hover:bg-red-100"
            @click="refresh"
          >
            <RotateCcw class="h-4 w-4" />
            重试
          </button>
        </div>

        <section
          v-else-if="loading && !bootstrapped"
          class="flex min-h-0 flex-1 flex-col bg-white"
        >
          <header class="shrink-0 border-b border-slate-200  py-4 px-5">
            <h1 class="text-base font-semibold text-slate-900">{{ currentPageTitle }}</h1>
          </header>
          <DevManagementLoadingState active label="正在加载应用..." />
        </section>

        <section v-else-if="bootstrapped && currentPage === 'personnel' && !canManagePersonnel" class="m-4 rounded-lg border border-slate-200 bg-white p-6 text-center" role="status">
          <h2 class="text-base font-semibold text-slate-900">暂无人员维护权限</h2>
          <p class="mt-2 text-sm text-slate-500">人员列表仅限总管理和项目管理维护。</p>
        </section>
        <div
          v-else-if="bootstrapped && !canAccessCurrentPage"
          class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-slate-900"
          role="status"
        >
          <section
            class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm"
            aria-labelledby="dev-management-no-access-title"
          >
            <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <PanelsTopLeft class="h-6 w-6" aria-hidden="true" />
            </div>
            <h2 id="dev-management-no-access-title" class="mt-4 text-base font-semibold text-slate-900">
              暂无开发管理访问权限
            </h2>
            <p class="mt-2 text-sm leading-6 text-slate-500">
              当前账号或所属部门尚未分配开发管理权限，且当前账号没有可参与的项目。请联系总管理分配角色，或由项目管理将你加入项目、指派项目任务。
            </p>
          </section>
        </div>

        <PlatformSoftwareSuggestions v-else-if="bootstrapped && currentPage === 'suggestions'" ref="suggestionsRef"
          app-id="dev-management" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete"
          :suspended="discardConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestPermissionAction($event)" />
        <section
          v-else-if="bootstrapped && currentPage === 'permissions' && !canManagePermissions && !canManageMainPermissions"
          class="flex min-h-[220px] flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm"
          :class="isFullHeightPage ? ' m-4' : ''"
        >
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
            <ShieldAlert class="h-5 w-5" />
          </span>
          <h2 class="mt-4 text-base font-semibold text-slate-900">暂无管理员权限</h2>
          <p class="mt-1 text-sm text-slate-500">请联系应用管理员为当前账号分配权限。</p>
        </section>

        <section
          v-else-if="bootstrapped && currentPage === 'audit' && !canViewAudit"
          class="flex min-h-[220px] flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm"
          :class="isFullHeightPage ? ' m-4' : ''"
        >
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
            <ShieldAlert class="h-5 w-5" />
          </span>
          <h2 class="mt-4 text-base font-semibold text-slate-900">暂无日志查看权限</h2>
          <p class="mt-1 text-sm text-slate-500">操作日志仅限总管理查看。</p>
        </section>

        <section
          v-else-if="bootstrapped && currentPage === 'templates' && !canViewTemplates"
          class="flex min-h-[220px] flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm"
          :class="isFullHeightPage ? ' m-4' : ''"
        >
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
            <ShieldAlert class="h-5 w-5" />
          </span>
          <h2 class="mt-4 text-base font-semibold text-slate-900">暂无项目模板权限</h2>
          <p class="mt-1 text-sm text-slate-500">项目模板仅限总管理和项目管理查看。</p>
        </section>

        <KeepAlive
          v-else-if="bootstrapped && (isWorkspacePage || settingsPages.has(currentPage) || (currentPage === 'statistics'))"
          :key="loginSessionIdentityKey(session)"
          :max="10"
        >
          <WorkspacePageStack
            v-if="isWorkspacePage"
            :key="session?.userId"
            ref="workspacePageStackRef"
            :current-page="currentPage"
            :session="session"
            :created-custom-tree="createdCustomTree"
            @open-requirement="openVersionRequirement"
            @open-project="openRequirementProject"
            @product-changed="handleRequirementProductChanged"
            @main-access-change="handleMainAccessChange"
            @reload="reloadWorkspacePage"
          />
          <MallStatisticsBoard
            v-else-if="currentPage === 'statistics'"
            ref="statisticsRef"
            :session="session"
            @navigate="navigate({ path: $event })"
          />
          <PersonnelBoard v-else-if="currentPage === 'personnel'" ref="personnelRef" />
          <GeneralSettingsBoard
            v-else-if="currentPage === 'general'"
            ref="generalSettingsRef"
            class="app-settings-general-page"
            :can-manage-configuration="canManageConfiguration"
            :can-manage-custom-product-trees="canManageCustomProductTrees"
            @appearance-change="handleCanvasAppearanceChange"
            @confirm-open-change="handleGeneralConfirmChange"
            @open-custom-tree="openCustomProductTree"
            @open-product-catalog="openProductCatalog"
            @custom-tree-created="handleCustomTreeCreated"
          />
          <AdminPermissionSettings
            v-else-if="currentPage === 'permissions' || currentPage === 'main-permissions'"
            ref="permissionsRef"
            :session="session"
            :initial-item="permissionItem"
            class="app-settings-permission-page"
            @item-change="handlePermissionItemChange"
            @dirty-change="handlePermissionDirtyChange"
            @confirm-open-change="handlePermissionRefreshConfirmChange"
            @saved="handlePermissionsSaved"
          />
          <AuditLogBoard v-else class="app-settings-audit-page" />
        </KeepAlive>

      </div>
    </main>

    <UnsavedChangesDialog
      :open="participantPermissionNoticeOpen"
      title="项目参与者权限说明"
      message="项目负责人、项目成员或任务指派会带来项目参与者权限，可完整管理参与项目，包括任务指派、成员、项目推进、回退、暂停和删除。固定任务可编辑执行内容，结构变化通过模板同步处理。指派可选择全部有效员工及外部人员，外部人员不能成为项目成员。其他项目、全局模板、版本独立权限和系统配置仍按原规则授权。任务完成后仍保留参与权限；最后一个任务被改派、清空或删除后自动重新计算，其他已有授权不受影响。"
      :show-cancel="false"
      confirm-text="我知道了"
      confirm-tone="primary"
      fallback-focus-selector=".platform-sidebar-item.active"
      :z-index="2300"
      @cancel="dismissParticipantPermissionNotice"
      @confirm="confirmParticipantPermissionNotice"
    />

    <UnsavedChangesDialog
      :open="discardConfirmOpen"
      :message="discardConfirmMessage"
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />
    <UnsavedChangesDialog
      :open="uploadExitConfirmOpen"
      title="附件仍在上传"
      message="离开当前系统或切换登录身份会取消所有未完成的附件上传。"
      cancel-text="继续上传"
      confirm-text="取消上传并继续"
      confirm-tone="danger"
      fallback-focus-selector=".platform-sidebar-item.active"
      :z-index="2300"
      @cancel="continueUploading"
      @confirm="cancelUploadsAndContinue"
    />
    <AttachmentUploadPanel />
    <DevManagementToast :message="toastMessage" />
  </div>
</template>
