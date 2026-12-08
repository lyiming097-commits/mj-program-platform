<script setup>
import { startSessionKeepAlive } from "@platform-ui";
import { PAGE_UPDATE_REQUIRED_EVENT } from "@/page-update";
import { APP_HISTORY_EVENT } from "@/navigation.js";
import { LOGIN_SESSION_CHANGE_EVENT } from "@/session";
import { onMounted, onBeforeUnmount } from 'vue';

import { computed, nextTick, ref, watch } from "vue";
import {
  LoaderCircle,
  Lightbulb,
  FileClock,
  PanelsTopLeft,
  RotateCcw,
  Settings,
  ShieldAlert,
  Trash2,
} from "@lucide/vue";
import { loginSessionIdentityKey, PlatformSidebar, PlatformSoftwareSuggestions, useSoftwareSuggestionsContext } from "@platform-ui";

import { apiGet, apiPost, apiPatch, apiUpload, apiDelete, bindBusinessIdentity, blockBusinessWrites } from "@/api";

import { previewBlobCache } from './preview-blob-cache.js';
import AttachmentTaskPanel from "@/components/AttachmentTaskPanel.vue";

import LegacyProposalRedirect from "@/components/LegacyProposalRedirect.vue";
import { projectNavigation, projectNavigationIdentity } from "@/ui/project-navigation.js";
import { attachmentTasks } from "@/ui/attachment-tasks.js";
import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";

import { normalizeRetiredLocation, clearRetiredStructureDrafts } from "@/retired-structure.js";
import SchoolWorkspace from "@/school/SchoolWorkspace.vue";
import PreviewPageHost from '@/components/PreviewPageHost.vue';
import ProjectRecycleWorkspace from "@/school/ProjectRecycleWorkspace.vue";
import AuditLogBoard from "@/audit/AuditLogBoard.vue";
import { auditApi } from "@/audit/api.js";
import McpGrantSettings from "@/components/McpGrantSettings.vue";
import LinkedAccountSettings from "@/school/LinkedAccountSettings.vue";
import SchoolEntry from "@/school/SchoolEntry.vue";
import { query as schoolQuery } from "@/school/api";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";

import { clearLoginSession, loadLoginSession, previewCacheIdentity, saveLoginSession, validateLoginSession } from "@/session";

const APP_PATH = "/prototype-management/";
const INTERNAL_PATH = "/prototype-management/internal-prototypes/";
const REQUIREMENTS_PATH = "/prototype-management/";
const SCHOOL_PROPOSALS_PATH = "/prototype-management/school-proposals/";
const SCHOOL_ENTRY_PATH = "/prototype-management/school-entry/";
const SCHOOL_SETTINGS_PATH = "/prototype-management/settings/schools/";
const SUGGESTIONS_PATH = "/prototype-management/suggestions/";
const PERMISSION_SETTINGS_PATH = "/prototype-management/settings/permissions/";
const LINKED_ACCOUNTS_PATH = "/prototype-management/settings/linked-accounts/";
const MCP_SETTINGS_PATH = "/prototype-management/settings/mcp/";
const mcpClient = { get: path => apiGet(`/api/prototype-management/workspace/${path}`), post: (path, data) => apiPost(`/api/prototype-management/workspace/${path}`, data), remove: path => apiDelete(`/api/prototype-management/workspace/${path}`) };
const AUDIT_SETTINGS_PATH = "/prototype-management/settings/audit/";
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const HISTORY_INDEX_KEY = "__prototype_managementHistoryIndex";

const session = ref(loadLoginSession());
clearRetiredStructureDrafts();
normalizeBrowserLocation();
watch(() => previewCacheIdentity(session.value), () => attachmentTasks.clear(), { flush: "sync" });
watch(() => projectNavigationIdentity(session.value), identity => projectNavigation.setIdentity(identity), { immediate: true, flush: "sync" });
const currentPage = ref(resolvePage(window.location.pathname + window.location.search));
const loading = ref(true);
const error = ref("");
const actionError = ref("");
const pageUpdateRequired = ref(false);


const legacyProposalState = ref(Object.fromEntries(new URLSearchParams(window.location.search)));
const legacyProposalBlocked = ref(false);
const legacyProposalApi = {
  proposal: id => apiGet(`/api/prototype-management/school/proposals/${encodeURIComponent(id)}/`),
  project: id => apiGet(`/api/prototype-management/school/projects/${encodeURIComponent(id)}/`),
};
const permissionDirty = ref(false);
const workspaceRef = ref(null);
const mcpRef = ref(null), mcpDirty = ref(false);
const linkedRef = ref(null), linkedDirty = ref(false);
const auditState = ref(Object.fromEntries(new URLSearchParams(window.location.search)));
let auditLocation = window.location.pathname + window.location.search;
const linkedState = ref(Object.fromEntries(new URLSearchParams(window.location.search)));
let linkedLocation = window.location.pathname + window.location.search;
const workspaceDirty = ref(false);
const directoryConfirmOpen = ref(false);
const identityRefreshConfirm = ref(false);
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const pageBusy = ref(false);
const pageDirty = computed(() => permissionDirty.value || mcpDirty.value || linkedDirty.value || workspaceDirty.value || suggestionsDirty.value);
useSoftwareSuggestionsContext("prototype-management", path => requestPermissionAction(() => {
  performNavigation({ path: new URL(path, window.location.origin).pathname });
  nextTick(() => suggestionsRef.value?.navigate(path));
}));


const permissionRefreshConfirmOpen = ref(false);
const discardConfirmOpen = ref(false);
const discardConfirmMessage = ref("当前页面的修改尚未保存，离开后本次修改不会保留。");

let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let disposed = false;
let pendingDiscardAction = null;
let historyRestoreTargetIndex = null;
let queuedHistoryDelta = null;
let currentHistoryIndex = historyStateIndex();

if (currentHistoryIndex === null) {
  currentHistoryIndex = 0;
  window.history.replaceState({
    ...normalizedHistoryState(window.history.state),
    [HISTORY_INDEX_KEY]: currentHistoryIndex,
  }, "");
}

const canManageApp = computed(() => Boolean(session.value?.canManageApp));
const canEditApp = computed(() => canManageApp.value);
const isSettingsPage = computed(() => ["permissions", "schools", "linked", "audit", "mcp"].includes(currentPage.value) || (currentPage.value === "school-entry"));


const isProjectPage = computed(() => ['requirements', 'internal-projects'].includes(currentPage.value));
const projectType = computed(() => 'school');
const projectTabsRef = ref(null);
let projectTabReturnFocus = null;
const projectTabs = computed(() => session.value?.canViewApp || session.value?.canViewInternalPrototypes ? [{id:'school',label:'原型管理'}] : []);

const sidebarItems = computed(() => [
  {
    id: "requirements",
    label: "原型管理",
    path: REQUIREMENTS_PATH,
    icon: FileClock,
  },
  ...((canEditApp.value || session.value?.canViewInternalPrototypes || session.value?.canViewApp) ? [{ id: "recycle", label: "原型项目回收站", path: "/prototype-management/recycle/", icon: Trash2 }] : []),
  ...((canEditApp.value || session.value?.canViewApp || session.value?.canViewInternalPrototypes || session.value?.canManageLinkedAccounts) ? [{
    id: "settings",
    label: "系统设置",
    path: canManageApp.value ? SCHOOL_SETTINGS_PATH : session.value?.canManageLinkedAccounts ? LINKED_ACCOUNTS_PATH : MCP_SETTINGS_PATH,
    icon: Settings,
  }] : []),
  { id: "suggestions", label: "本软件优化建议", path: SUGGESTIONS_PATH, icon: Lightbulb },
].filter(item => ["requirements", "recycle", "settings"].includes(item.id) && session.value?.canViewInternalPrototypes || item.id === "settings" && session.value?.canManageLinkedAccounts || session.value?.canViewApp));
const orderedSidebarItems = sidebarItems;

const settingsSubnavItems = computed(() => [
  ...((session.value?.canViewApp || session.value?.canViewInternalPrototypes) ? [{ id: "mcp", label: "已授权客户端", path: MCP_SETTINGS_PATH }] : []),
  ...(session.value?.canManageLinkedAccounts ? [{ id: "linked", label: "关联管理账号", path: LINKED_ACCOUNTS_PATH }] : []),
  ...(canManageApp.value ? [{ id: "schools", label: "学校管理", path: SCHOOL_SETTINGS_PATH }] : []),
  ...(session.value?.canViewApp ? [{ id: "school-entry", label: "校方入口", path: SCHOOL_ENTRY_PATH }] : []),
  ...(canManageApp.value ? [{ id: "permissions", label: "权限分配", path: PERMISSION_SETTINGS_PATH }] : []),
  ...(canManageApp.value ? [{ id: "audit", label: "操作日志", path: AUDIT_SETTINGS_PATH }] : []),
]);
watch(() => [currentPage.value, previewCacheIdentity(session.value)], rememberProjectLocation, { immediate: true, flush: 'post' });
const activeSidebarItemId = computed(() => (
  isSettingsPage.value
    ? "settings"
    : currentPage.value === "recycle" ? "recycle" : currentPage.value === "school-entry" ? "school-entry" : currentPage.value === "suggestions" ? "suggestions" : "requirements"
));

function rememberProjectLocation() {
  if (isProjectPage.value && projectTabs.value.some(tab => tab.id === projectType.value)) projectNavigation.remember(window.location.pathname + window.location.search);
}

function switchProjectType(type) {
  if (type === projectType.value || !projectTabs.value.some(tab => tab.id === type) || pageBusy.value || discardConfirmOpen.value || directoryConfirmOpen.value || permissionRefreshConfirmOpen.value) return;
  projectTabReturnFocus = document.activeElement;
  requestPermissionAction(() => {
    projectTabReturnFocus = null;
    performNavigation({ path: projectNavigation.target(type) });
    nextTick(() => projectTabsRef.value?.focus(type));
  });
}

function resolvePage(pathname) {
  const normalized = String(pathname || "").split(/[?#]/)[0].replace(/\/+$/, "") || "/";
  if (normalized === INTERNAL_PATH.replace(/\/+$/, "")) return "requirements";
  // Old pool bookmarks open the regular list; the workspace restores the pending filter.
  if ([SCHOOL_PROPOSALS_PATH.replace(/\/+$/, ""), SCHOOL_PROPOSALS_PATH + "pool"].includes(normalized)) return "school-proposals";
  if (normalized === SCHOOL_ENTRY_PATH.replace(/\/+$/, "")) return "school-entry";
  if (normalized === MCP_SETTINGS_PATH.replace(/\/+$/, "")) return "mcp";
  if (normalized === AUDIT_SETTINGS_PATH.replace(/\/+$/, "")) return "audit";
  if (normalized === LINKED_ACCOUNTS_PATH.replace(/\/+$/, "")) return "linked";
  if (normalized === SCHOOL_SETTINGS_PATH.replace(/\/+$/, "")) return "schools";
  if (normalized === "/prototype-management/recycle") return "recycle";
  if (normalized === SUGGESTIONS_PATH.replace(/\/+$/, "")) return "suggestions";
  return normalized === PERMISSION_SETTINGS_PATH.replace(/\/+$/, "")
    ? "permissions"
    : "requirements";
}

function normalizeBrowserLocation() {
  if (window.location.pathname.replace(/\/+$/, '') === INTERNAL_PATH.replace(/\/+$/, '')) {
    window.history.replaceState(window.history.state, '', REQUIREMENTS_PATH + window.location.search + window.location.hash);
  }
  const current = window.location.pathname + window.location.search + window.location.hash;
  const next = normalizeRetiredLocation(current, session.value, false);
  if (next !== current) window.history.replaceState(window.history.state, '', next);
}

function normalizedHistoryState(state) {
  return state && typeof state === "object" ? state : {};
}

function historyStateIndex(state = window.history.state) {
  const value = Number(normalizedHistoryState(state)[HISTORY_INDEX_KEY]);
  return Number.isInteger(value) ? value : null;
}

function redirectToLogin(message = "") {
  projectNavigation.setIdentity('');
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

async function refresh() {
  loading.value = true;
  error.value = "";
  actionError.value = "";
  const cachedSession = loadLoginSession();
  try {
    const validated = await validateLoginSession(cachedSession);
    const appSession = await apiGet("/api/prototype-management/session/");
    const nextSession = {
      ...(cachedSession || {}),
      ...validated,
      ...appSession,
    };
    if (appSession.permissionsUnavailable) throw new Error("暂时无法读取应用权限，请稍后重试");
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    normalizeBrowserLocation();
    currentPage.value = resolvePage(window.location.pathname);
    bindBusinessIdentity(nextSession);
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

function navigate(item) {
  if (!item?.path) {
    return;
  }
  if (item.id === 'requirements') {
    if (isProjectPage.value && projectTabs.value.some(tab => tab.id === projectType.value)) return;
    const type = projectNavigation.recent(projectTabs.value.map(tab => tab.id));
    if (!type) return;
    item = { ...item, path: projectNavigation.target(type) };
  }

  const internalTargetPage = item.path.startsWith(APP_PATH) ? resolvePage(item.path) : "";
  if (internalTargetPage && internalTargetPage === currentPage.value && !pageDirty.value && !pageBusy.value && !directoryConfirmOpen.value) {
    performNavigation(item);
    return;
  }
  requestPermissionAction(() => performNavigation(item));
}

function performNavigation(item, { replace = false } = {}) {
  if (item.path.startsWith(APP_PATH)) item = { ...item, path: normalizeRetiredLocation(item.path, session.value, false) };
  actionError.value = "";
  if (item.path.startsWith(APP_PATH)) {
    if (window.location.pathname + window.location.search !== item.path) {
      if (!replace) currentHistoryIndex += 1;
      window.history[replace ? 'replaceState' : 'pushState']({ ...(replace ? normalizedHistoryState(window.history.state) : {}), [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", item.path);
    }
    legacyProposalState.value = Object.fromEntries(new URLSearchParams(window.location.search));
    currentPage.value = resolvePage(item.path);
    rememberProjectLocation();
    if (currentPage.value === "audit") { auditState.value = Object.fromEntries(new URLSearchParams(window.location.search)); auditLocation = window.location.pathname + window.location.search; }
    if (currentPage.value === "linked") { linkedState.value = Object.fromEntries(new URLSearchParams(window.location.search)); linkedLocation = window.location.pathname + window.location.search; }
    if (["requirements", "internal-projects", "school-proposals", "schools", "recycle"].includes(currentPage.value)) nextTick(() => workspaceRef.value?.navigate());
    window.scrollTo({ top: 0, behavior: "auto" });
    return;
  }
  window.location.assign(item.path);
}

function navigateLegacyProposal(query) {
  if (currentPage.value !== 'school-proposals' || legacyProposalBlocked.value) return;
  requestPermissionAction(() => performNavigation({ path: REQUIREMENTS_PATH + (schoolQuery(query) ? '?' + schoolQuery(query) : '') }, { replace: true }));
}

function navigateAudit(patch) {
  const next = { ...auditState.value };
  Object.entries(patch).forEach(([key, value]) => value == null || value === '' ? delete next[key] : next[key] = String(value));
  requestPermissionAction(() => performNavigation({ path: AUDIT_SETTINGS_PATH + (schoolQuery(next) ? '?' + schoolQuery(next) : '') }));
}

function navigateLinkedAccounts(patch) {
  const next = { ...linkedState.value };
  Object.entries(patch).forEach(([key, value]) => value == null || value === '' ? delete next[key] : next[key] = String(value));
  requestPermissionAction(() => performNavigation({ path: LINKED_ACCOUNTS_PATH + (schoolQuery(next) ? '?' + schoolQuery(next) : '') }));
}


function handleSettingsTabKeydown(event, index) {
  const items = settingsSubnavItems.value;
  let nextIndex;
  if (event.key === "ArrowRight") nextIndex = (index + 1) % items.length;
  else if (event.key === "ArrowLeft") nextIndex = (index + items.length - 1) % items.length;
  else if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = items.length - 1;
  else return;
  event.preventDefault();
  const target = items[nextIndex];
  navigate(target);
  nextTick(() => {
    if (currentPage.value === target.id) document.getElementById(`app-${target.id}-settings-tab`)?.focus();
  });
}


function requestPermissionAction(action, options = {}) {
  if (pageBusy.value) {
    actionError.value = "正在保存，请完成后再离开。";
    return false;
  }
  if (discardConfirmOpen.value || permissionRefreshConfirmOpen.value) {
    return false;
  }
  if (options.identityChange && pageDirty.value) {
    pendingDiscardAction = action;
    identityRefreshConfirm.value = true;
    discardConfirmMessage.value = "登录身份已经变化，提交已暂停。刷新会放弃当前页面尚未保存的修改。";
    discardConfirmOpen.value = true;
    return true;
  }
  if (directoryConfirmOpen.value) return false;
  if (!pageDirty.value) {
    action();
    return true;
  }
  pendingDiscardAction = action;
  discardConfirmMessage.value = options.message
    || "当前页面的修改尚未保存，离开后本次修改不会保留。";
  discardConfirmOpen.value = true;
  return true;
}

function continueEditing() {
  const returnFocus = projectTabReturnFocus;
  projectTabReturnFocus = null;
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
  identityRefreshConfirm.value = false;
  // Resume the underlying drawer before returning to its original field.
  if (returnFocus) nextTick(async () => {
    await nextTick();
    if (returnFocus.isConnected && !returnFocus.closest('[inert]')) returnFocus.focus({ preventScroll: true });
  });
}

function discardAndContinue() {
  const action = pendingDiscardAction;
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
  identityRefreshConfirm.value = false;
  permissionDirty.value = false;
  if (workspaceDirty.value) workspaceRef.value?.discard();
  workspaceDirty.value = false;
  if (linkedDirty.value) linkedRef.value?.discard();
  linkedDirty.value = false;
  if (mcpDirty.value) mcpRef.value?.discard();
  mcpDirty.value = false;
  if (suggestionsDirty.value) suggestionsRef.value?.discard();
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

async function handlePermissionsSaved() {
  // Includes changes to exclusions that can leave the role itself unchanged.
  previewBlobCache.clear();
  permissionDirty.value = false;
  actionError.value = "";
  try {
    const appSession = await apiGet("/api/prototype-management/session/");
    const nextSession = { ...(session.value || {}), ...appSession };
    session.value = nextSession;
    saveLoginSession(nextSession, { broadcast: false });
  } catch (reason) {
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
    }
  }
}





function requestIdentityRefresh() {
  legacyProposalBlocked.value = true;
  blockBusinessWrites();
  actionError.value = "登录身份已变化，草稿已保留。请确认后刷新页面再提交。";
  requestPermissionAction(() => window.location.reload(), { identityChange: true });
}

function handleSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    projectNavigation.setIdentity('');
    requestIdentityRefresh();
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
  if (!delta) {
    return 0;
  }
  historyRestoreTargetIndex = currentHistoryIndex;
  window.history.go(-delta);
  return delta;
}

function handleAppHistoryChange(event) {
  if (Number.isInteger(event.detail?.index)) currentHistoryIndex = event.detail.index;
  rememberProjectLocation();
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

  const nextPage = resolvePage(normalizeRetiredLocation(window.location.pathname + window.location.search, session.value, false));
  if (
    (nextPage !== currentPage.value || ["requirements", "internal-projects", "school-proposals", "schools", "recycle", "linked"].includes(currentPage.value))
    && (pageDirty.value || pageBusy.value || directoryConfirmOpen.value)
  ) {
    if (nextIndex !== null) {
      const delta = restoreCurrentHistoryEntry(nextIndex);
      if (
        delta
        && !discardConfirmOpen.value
        && !permissionRefreshConfirmOpen.value
      ) {
        requestPermissionAction(() => traverseHistoryAfterRestore(delta));
      }
      return;
    }

    currentHistoryIndex += 1;
    window.history.pushState(
      { [HISTORY_INDEX_KEY]: currentHistoryIndex },
      "",
      currentPage.value === "audit" ? auditLocation : currentPage.value === "school-entry" ? SCHOOL_ENTRY_PATH : currentPage.value === "linked" ? linkedLocation : currentPage.value === "permissions" ? PERMISSION_SETTINGS_PATH : currentPage.value === "suggestions" ? suggestionsRef.value?.getLocation() || SUGGESTIONS_PATH : ["requirements", "internal-projects", "school-proposals", "schools", "recycle"].includes(currentPage.value) ? workspaceRef.value?.getLocation() || REQUIREMENTS_PATH : REQUIREMENTS_PATH,
    );
    requestPermissionAction(() => window.history.back());
    return;
  }
  if (nextIndex !== null) {
    currentHistoryIndex = nextIndex;
  }
  normalizeBrowserLocation();
  legacyProposalState.value = Object.fromEntries(new URLSearchParams(window.location.search));
  currentPage.value = nextPage;
  rememberProjectLocation();
  if (nextPage === "audit") { auditState.value = Object.fromEntries(new URLSearchParams(window.location.search)); auditLocation = window.location.pathname + window.location.search; }
  if (nextPage === "linked") { linkedState.value = Object.fromEntries(new URLSearchParams(window.location.search)); linkedLocation = window.location.pathname + window.location.search; }
  if (["requirements", "internal-projects", "school-proposals", "schools", "recycle"].includes(nextPage)) nextTick(() => workspaceRef.value?.navigate());
  if (nextPage === "suggestions") { const path = window.location.pathname + window.location.search; nextTick(() => suggestionsRef.value?.navigate(path)); }

}

function handleBeforeUnload(event) {
  if (!pageDirty.value && !pageBusy.value) {
    return;
  }
  event.preventDefault();
  event.returnValue = "";
}

function handlePageUpdateRequired() {
  pageUpdateRequired.value = true;
}

function reloadUpdatedPage() {
  requestPermissionAction(() => window.location.reload());
}






// App-local adapter: shared suggestions keep their original content-pan handler.
function preserveNativeScrollbar(event) {

  const node = event.target.closest('.suggestions-table-scroll');
  if (!node) return;
  const bounds = node.getBoundingClientRect();
  if (event.clientX >= bounds.left + node.clientLeft + node.clientWidth
      || event.clientY >= bounds.top + node.clientTop + node.clientHeight) event.stopPropagation();
}
onMounted(async () => {
  window.addEventListener("popstate", handlePopState);
  window.addEventListener(APP_HISTORY_EVENT, handleAppHistoryChange);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  window.addEventListener(PAGE_UPDATE_REQUIRED_EVENT, handlePageUpdateRequired);

  await refresh();
  if (disposed) {
    return;
  }
  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: async () => {
      const validated = await validateLoginSession(loadLoginSession());
      const appSession = await apiGet("/api/prototype-management/session/");
      return { ...validated, ...appSession };
    },
    onValidated: (validatedSession) => {
      const nextSession = { ...(loadLoginSession() || {}), ...validatedSession };
      const nextIdentityKey = loginSessionIdentityKey(nextSession);
      if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
        requestIdentityRefresh();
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
  window.removeEventListener(APP_HISTORY_EVENT, handleAppHistoryChange);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  window.removeEventListener(PAGE_UPDATE_REQUIRED_EVENT, handlePageUpdateRequired);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <PreviewPageHost/>
  <AttachmentTaskPanel v-if="session && !loading"/>
  <div class="prototype-app-canvas min-h-screen bg-[#eef3f9] text-slate-950">

    <PlatformSidebar
      fixed
      module-title="原型版本管理"
      module-subtitle="应用模块"
      :module-icon="PanelsTopLeft"
      :items="orderedSidebarItems"
      :active-item-id="activeSidebarItemId"
      @item-click="navigate"
    />




    <main
      class="app-main min-w-0"
      @pointerdown.capture="preserveNativeScrollbar"
      :class="isSettingsPage ? 'app-settings-main' : 'app-workspace-main'"
    >
      <div
        :class="isSettingsPage ? 'app-settings-shell' : 'app-workspace-shell'"
      >

        <nav
          v-if="isSettingsPage && settingsSubnavItems.length"
          class="app-settings-subnav"
          aria-label="设置页面"
        >
          <div role="tablist" aria-label="设置页面">
            <button
              v-for="(item, index) in settingsSubnavItems"
              :key="item.id"
              :id="`app-${item.id}-settings-tab`"
              type="button"
              class="app-settings-tab"
              role="tab"
              :aria-selected="currentPage === item.id"
              :tabindex="currentPage === item.id ? 0 : -1"
              :aria-controls="`app-${item.id}-settings-panel`"
              @click="navigate(item)"
              @keydown="handleSettingsTabKeydown($event, index)"
            >
              {{ item.label }}
            </button>
          </div>
        </nav>

        <div
          :id="isSettingsPage ? `app-${currentPage}-settings-panel` : isProjectPage ? 'prototype-projects-panel' : undefined"
          :class="isSettingsPage ? 'app-settings-workspace' : 'contents'"
          :role="isSettingsPage || isProjectPage ? 'tabpanel' : undefined"
          :aria-labelledby="settingsSubnavItems.some(item => item.id === currentPage) ? `app-${currentPage}-settings-tab` : undefined"
        >
          <h1 v-if="currentPage === 'permissions'" class="sr-only">权限分配</h1>

          <div
            v-if="pageUpdateRequired"
            class="app-workspace-state app-workspace-state--action rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800"
            :class="currentPage === 'requirements' ? 'mx-3 mt-3 mx-4' : 'shrink-0'"
            role="alert"
          >
            <span>页面已更新，请刷新后继续操作。未保存的修改会先请求确认。</span>
            <button type="button" class="ml-3 underline" :disabled="pageBusy" @click="reloadUpdatedPage">刷新页面</button>
          </div>

          <div v-if="!loading && session?.internalPrototypesUnavailable" class="app-workspace-state app-workspace-state--action rounded-md border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800 shrink-0" role="alert">
            原型项目查看范围暂时无法确认，请重试。其他已授权功能可继续使用。
            <button type="button" class="ml-3 underline" :disabled="pageBusy" @click="reloadUpdatedPage">重试</button>
          </div>

          <div
            v-if="actionError"
            class="app-workspace-state app-workspace-state--action rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
            :class="currentPage === 'requirements' ? 'mx-3 mt-3 mx-4' : 'shrink-0'"
            role="alert"
          >
            {{ actionError }}
          </div>

          <div
            v-if="loading"
            class="app-workspace-state flex min-h-[88px] items-center gap-3 rounded-lg border border-slate-200 bg-white px-5 py-4 text-sm text-slate-500 shadow-sm"
            :class="currentPage === 'requirements' ? 'm-3 m-4' : 'min-h-0 flex-1'"
            role="status"
          >
            <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
            正在加载...
          </div>

          <div
            v-else-if="error"
            class="app-workspace-state flex min-h-[88px] flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-700 shadow-sm"
            :class="currentPage === 'requirements' ? 'm-3 m-4' : 'min-h-0 flex-1'"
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

          <LegacyProposalRedirect v-else-if="currentPage === 'school-proposals'"
            :state="legacyProposalState" :api="legacyProposalApi" profile="internal" :identity-key="previewCacheIdentity(session)"
            :allowed="Boolean(session?.canViewApp)" :can-create="canEditApp" :suspended="legacyProposalBlocked || discardConfirmOpen || pageBusy"
            @navigate="navigateLegacyProposal"/>

          <section
            v-else-if="currentPage === 'permissions' && !canManageApp"
            class="flex min-h-0 flex-1 flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm"
          >
            <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <ShieldAlert class="h-5 w-5" />
            </span>
            <h2 class="mt-4 text-base font-semibold text-slate-900">暂无管理员权限</h2>
            <p class="mt-1 text-sm text-slate-500">请联系应用管理员为当前账号分配权限。</p>
          </section>

          <SchoolEntry v-else-if="currentPage === 'school-entry'" :allowed="Boolean(session?.canViewApp)" />
          <section v-else-if="currentPage === 'audit' && (!canManageApp)" class="prototype-empty"><h2>{{ '暂无日志查看权限' }}</h2><p>操作日志仅限应用管理员查看。</p></section>
          <AuditLogBoard v-else-if="currentPage === 'audit'" :api="auditApi" :state="auditState" :identity-key="currentIdentityKey" :suspended="discardConfirmOpen" @navigate="navigateAudit"/>
          <ProjectRecycleWorkspace v-else-if="currentPage === 'recycle'" ref="workspaceRef" :session="session"  :suspended="discardConfirmOpen" @busy-change="pageBusy = $event" @confirm-open-change="directoryConfirmOpen = $event"/>
          <section v-else-if="['internal-projects', 'school-proposals', 'schools'].includes(currentPage) && false" class="prototype-empty"><h2>请使用桌面工作台</h2><p>学校管理与提议处理在桌面端使用。</p></section>
          <section v-else-if="currentPage === 'linked' && (!session?.canManageLinkedAccounts)" class="prototype-empty"><h2>{{ '暂无应用访问权限' }}</h2></section>
          <McpGrantSettings v-else-if="currentPage === 'mcp'" ref="mcpRef" :key="previewCacheIdentity(session)" :client="mcpClient" :proxy="session?.isProxying" :suspended="discardConfirmOpen" @dirty-change="mcpDirty = $event" @busy-change="pageBusy = $event"/>
          <LinkedAccountSettings v-else-if="currentPage === 'linked'" ref="linkedRef" :session="session" :state="linkedState" :suspended="discardConfirmOpen" @navigate="navigateLinkedAccounts" @dirty-change="linkedDirty = $event" @busy-change="pageBusy = $event" @confirm-open-change="directoryConfirmOpen = $event"/>
          <SchoolWorkspace v-else-if="['requirements', 'internal-projects', 'school-proposals', 'schools'].includes(currentPage)" ref="workspaceRef" :key="`${currentPage}:${previewCacheIdentity(session)}`" :project-type="currentPage === 'internal-projects' ? 'internal' : 'school'" :session="session"  :mode="currentPage === 'school-proposals' ? 'proposals' : currentPage === 'schools' ? 'settings' : 'projects'"
            :suspended="discardConfirmOpen" @dirty-change="workspaceDirty = $event" @busy-change="pageBusy = $event" @confirm-open-change="directoryConfirmOpen = $event" />

          <section v-else-if="currentPage === 'suggestions' && !session?.canViewApp" class="prototype-empty"><h2>暂无应用访问权限</h2><p>自动查看仅开放有权访问的原型项目。</p></section>
          <PlatformSoftwareSuggestions v-else-if="currentPage === 'suggestions'" ref="suggestionsRef"
            app-id="prototype-management" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch"
            :api-upload="apiUpload" :api-delete="apiDelete"
            :suspended="discardConfirmOpen" @dirty-change="suggestionsDirty = $event"
            @busy-change="pageBusy = $event" @request-leave="requestPermissionAction($event)" />

          <AdminPermissionSettings
            v-else-if="currentPage === 'permissions'"
            class="min-h-0 flex-1"
            @dirty-change="handlePermissionDirtyChange"
            @busy-change="pageBusy = $event"
            @confirm-open-change="handlePermissionRefreshConfirmChange"
            @saved="handlePermissionsSaved"
          />
        </div>
      </div>
    </main>

    <UnsavedChangesDialog
      :open="discardConfirmOpen"
      :message="discardConfirmMessage"
      :title="identityRefreshConfirm ? '登录身份已变化' : '是否放弃修改'"
      :cancel-text="identityRefreshConfirm ? '暂不刷新' : '继续编辑'"
      :confirm-text="identityRefreshConfirm ? '放弃修改并刷新' : '确认放弃'"
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />
  </div>
</template>
