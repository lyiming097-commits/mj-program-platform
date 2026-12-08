<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  LoaderCircle,
  Lightbulb,
  DraftingCompass,
  PanelsTopLeft,
  RotateCcw,
  Settings,
  ShieldAlert,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  PlatformSoftwareSuggestions,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";
import DesignWorkspace from "@/components/DesignWorkspace.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useModalFocus } from "@/composables/useModalFocus";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = import.meta.env.BASE_URL;
const EXAMPLE_TABLE_PATH = `${APP_PATH}tasks/`;
const SUGGESTIONS_PATH = `${APP_PATH}suggestions/`;
const PERMISSION_SETTINGS_PATH = `${APP_PATH}settings/permissions/`;
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const HISTORY_INDEX_KEY = "__design_managementHistoryIndex";

const session = ref(loadLoginSession());
const currentPage = ref(resolvePage(window.location.pathname));
const currentLocation = ref(`${window.location.pathname}${window.location.search}`);
const loading = ref(true);
const error = ref("");
const actionError = ref("");
const mobileMenuOpen = ref(false);
const permissionDirty = ref(false);
const examplesRef = ref(null);
const examplesDirty = ref(false);
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const pageBusy = ref(false);
const pageDirty = computed(() => permissionDirty.value || examplesDirty.value || suggestionsDirty.value);
const mobileMenuPanel = ref(null);
useModalFocus(mobileMenuOpen, mobileMenuPanel, { onEscape: closeMobileMenu });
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


const sidebarItems = computed(() => [
  {
    id: "examples",
    label: "设计任务",
    path: EXAMPLE_TABLE_PATH,
    icon: DraftingCompass,
  },
  ...(canManageApp.value ? [{
    id: "settings",
    label: "设置",
    path: PERMISSION_SETTINGS_PATH,
    icon: Settings,
  }] : []),
  { id: "suggestions", label: "本软件优化建议", path: SUGGESTIONS_PATH, icon: Lightbulb },
]);
const activeSidebarItemId = computed(() => (
  currentPage.value === "permissions"
    ? "settings"
    : currentPage.value === "suggestions" ? "suggestions" : "examples"
));

function resolvePage(pathname) {
  const normalized = String(pathname || "").replace(/\/+$/, "") || "/";
  if (normalized === SUGGESTIONS_PATH.replace(/\/+$/, "")) return "suggestions";
  return normalized === PERMISSION_SETTINGS_PATH.replace(/\/+$/, "")
    ? "permissions"
    : "example-table";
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
    let appSession;
    try { appSession = await apiGet("/api/design-management/session/"); }
    catch (reason) {
      if (![404, 502, 503].includes(Number(reason?.status))) throw reason;
      appSession = { canManageApp: false, appPermission: "", roles: [], serviceUnavailable: true };
    }
    const nextSession = {
      ...(cachedSession || {}),
      ...validated,
      ...appSession,
    };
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

function navigate(item) {
  if (!item?.path) {
    return;
  }
  closeMobileMenu();
  if (item.path === currentLocation.value) return;
  requestPermissionAction(() => performNavigation(item));
}

function performNavigation(item) {
  actionError.value = "";
  if (item.path.startsWith(APP_PATH)) {
    if (`${window.location.pathname}${window.location.search}` !== item.path) {
      currentHistoryIndex += 1;
      window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", item.path);
    }
    currentLocation.value = `${window.location.pathname}${window.location.search}`;
    currentPage.value = resolvePage(window.location.pathname);
    window.scrollTo({ top: 0, behavior: "auto" });
    return;
  }
  window.location.assign(item.path);
}


function requestPermissionAction(action, options = {}) {
  if (pageBusy.value) {
    actionError.value = "正在处理，请完成后再离开。";
    return false;
  }
  if (discardConfirmOpen.value || permissionRefreshConfirmOpen.value) {
    return false;
  }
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
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
}

function discardAndContinue() {
  const action = pendingDiscardAction;
  pendingDiscardAction = null;
  discardConfirmOpen.value = false;
  permissionDirty.value = false;
  if (examplesDirty.value) examplesRef.value?.discard();
  examplesDirty.value = false;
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
  permissionDirty.value = false;
  actionError.value = "";
  try {
    const appSession = await apiGet("/api/design-management/session/");
    const nextSession = { ...(session.value || {}), ...appSession };
    session.value = nextSession;
    saveLoginSession(nextSession, { broadcast: false });
  } catch (reason) {
    if (isAuthenticationError(reason)) {
      redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
    }
  }
}

function toggleMobileMenu() {
  mobileMenuOpen.value = !mobileMenuOpen.value;
}

function closeMobileMenu() {
  mobileMenuOpen.value = false;
}

function reloadForIdentityChange() {
  // The effective identity has already changed. Remove the previous user's
  // rendered records immediately; a dirty-form unload prompt cannot retain them.
  loading.value = true;
  session.value = null;
  permissionDirty.value = examplesDirty.value = suggestionsDirty.value = pageBusy.value = false;
  pendingDiscardAction = null;
  discardConfirmOpen.value = permissionRefreshConfirmOpen.value = false;
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.location.reload();
}

function handleSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    reloadForIdentityChange();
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

function handleKeydown(event) {
  if (event.key === "Escape") {
    closeMobileMenu();
  }
}

function handleResize() {
  if (window.innerWidth >= 768) {
    closeMobileMenu();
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

  const nextPage = resolvePage(window.location.pathname);
  const nextPath = `${window.location.pathname}${window.location.search}`;
  if (
    (nextPath !== currentLocation.value || nextPage === "suggestions")
    && (pageDirty.value || pageBusy.value)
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
      currentLocation.value,
    );
    requestPermissionAction(() => window.history.back());
    return;
  }
  if (nextIndex !== null) {
    currentHistoryIndex = nextIndex;
  }
  const nextLocation = window.location.href;
  const sameSuggestionPage = nextPage === "suggestions" && currentPage.value === "suggestions";
  currentPage.value = nextPage;
  currentLocation.value = nextPath;
  if (sameSuggestionPage) suggestionsRef.value?.navigate(nextLocation);
  closeMobileMenu();
}

function handleBeforeUnload(event) {
  if (!pageDirty.value && !pageBusy.value) {
    return;
  }
  event.preventDefault();
  event.returnValue = "";
}

function handleSuggestionNavigation(event) {
  if (window.innerWidth < 768 || event.origin !== window.location.origin || event.source !== window.parent
    || event.data?.type !== "mj.portal.suggestions.navigate") return;
  const target = new URL(String(event.data.path || ""), window.location.origin);
  if (target.origin !== window.location.origin || target.pathname !== SUGGESTIONS_PATH) return;
  requestPermissionAction(async () => {
    performNavigation({ path: SUGGESTIONS_PATH, id: "suggestions" });
    await nextTick();
    suggestionsRef.value?.navigate(target.href);
  });
}

watch(mobileMenuOpen, (open) => {
  document.body.classList.toggle("app-mobile-menu-open", open);
});

onMounted(async () => {
  window.addEventListener("message", handleSuggestionNavigation);
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("resize", handleResize);
  window.addEventListener("popstate", handlePopState);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);

  await refresh();
  if (disposed) {
    return;
  }
  if (window.innerWidth >= 768 && window.parent !== window) {
    window.parent.postMessage({ type: "mj.portal.suggestions.context", appId: "design-management", path: SUGGESTIONS_PATH }, window.location.origin);
  }
  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: () => validateLoginSession(loadLoginSession()),
    onValidated: (validatedSession) => {
      const nextSession = { ...(loadLoginSession() || {}), ...validatedSession };
      const nextIdentityKey = loginSessionIdentityKey(nextSession);
      if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
        reloadForIdentityChange();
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
  window.removeEventListener("message", handleSuggestionNavigation);
  disposed = true;
  document.body.classList.remove("app-mobile-menu-open");
  window.removeEventListener("keydown", handleKeydown);
  window.removeEventListener("resize", handleResize);
  window.removeEventListener("popstate", handlePopState);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div class="min-h-screen bg-[#eef3f9] text-slate-950">

    <PlatformSidebar
      fixed
      module-title="定制设计管理系统"
      module-subtitle="应用模块"
      :module-icon="DraftingCompass"
      :items="sidebarItems"
      :active-item-id="activeSidebarItemId"
      @item-click="navigate"
    />

    <div
      v-if="mobileMenuOpen"
      class="app-mobile-sidebar-mask"
      aria-hidden="true"
      v-backdrop-dismiss="closeMobileMenu"
    />
    <div
      v-if="mobileMenuOpen"
      class="app-mobile-sidebar-panel"
      ref="mobileMenuPanel"
      role="dialog"
      aria-modal="true"
      aria-label="定制设计管理系统导航"
    >
      <PlatformSidebar
        class="app-mobile-sidebar"
        module-title="定制设计管理系统"
        module-subtitle="应用模块"
        :module-icon="DraftingCompass"
        :items="sidebarItems.filter((item) => item.id !== 'suggestions')"
        :active-item-id="activeSidebarItemId"
        @item-click="navigate"
      />
    </div>

    <main
      class="app-main min-w-0"
      :class="currentPage !== 'permissions' ? 'app-workspace-main' : 'app-settings-main'"
    >
      <div
        :class="currentPage !== 'permissions'
          ? 'app-workspace-shell'
          : 'app-settings-shell'"
      >
        <nav
          v-if="currentPage === 'permissions'"
          class="app-settings-subnav"
          aria-label="设置页面"
        >
          <div role="tablist" aria-label="设置页面">
            <button
              id="app-permission-settings-tab"
              type="button"
              class="app-settings-tab"
              role="tab"
              aria-selected="true"
              aria-controls="app-permission-settings-panel"
            >
              权限设置
            </button>
          </div>
        </nav>

        <div
          :id="currentPage === 'permissions' ? 'app-permission-settings-panel' : undefined"
          :class="currentPage === 'permissions' ? 'app-settings-workspace' : 'contents'"
          :role="currentPage === 'permissions' ? 'tabpanel' : undefined"
          :aria-labelledby="currentPage === 'permissions' ? 'app-permission-settings-tab' : undefined"
        >
          <h1 v-if="currentPage === 'permissions'" class="sr-only">权限设置</h1>

          <div
            v-if="actionError"
            class="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
            :class="currentPage === 'example-table' ? 'mx-3 mt-3 sm:mx-4' : 'shrink-0'"
            role="alert"
          >
            {{ actionError }}
          </div>

          <div
            v-if="loading"
            class="flex min-h-[88px] items-center gap-3 rounded-lg border border-slate-200 bg-white px-5 py-4 text-sm text-slate-500 shadow-sm"
            :class="currentPage === 'example-table' ? 'm-3 sm:m-4' : 'min-h-0 flex-1'"
            role="status"
          >
            <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
            正在加载...
          </div>

          <div
            v-else-if="error"
            class="flex min-h-[88px] flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-700 shadow-sm"
            :class="currentPage === 'example-table' ? 'm-3 sm:m-4' : 'min-h-0 flex-1'"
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
            v-else-if="currentPage === 'permissions' && !canManageApp"
            class="flex min-h-0 flex-1 flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm"
          >
            <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <ShieldAlert class="h-5 w-5" />
            </span>
            <h2 class="mt-4 text-base font-semibold text-slate-900">暂无管理员权限</h2>
            <p class="mt-1 text-sm text-slate-500">请联系应用管理员为当前账号分配权限。</p>
          </section>

          <DesignWorkspace :session="session" v-else-if="currentPage === 'example-table'" ref="examplesRef" :key="currentLocation"
            @navigate="navigate({ path: $event })"
            :suspended="discardConfirmOpen" @dirty-change="examplesDirty = $event" @busy-change="pageBusy = $event" />

          <PlatformSoftwareSuggestions v-else-if="currentPage === 'suggestions'" ref="suggestionsRef"
            app-id="design-management" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch"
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
      fallback-focus-selector=".platform-sidebar-item.active"
      @cancel="continueEditing"
      @confirm="discardAndContinue"
    />
  </div>
</template>
