<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  FileSearch,
  KeyRound,
  LoaderCircle,
  Radar,
  RotateCcw,
  Settings,
  ShieldAlert,
  Lightbulb,
} from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar,
  PlatformSoftwareSuggestions,
  isSoftwareSuggestionsPath,
  useSoftwareSuggestionsContext,
  startSessionKeepAlive,
} from "@platform-ui";

import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";
import ProcurementIntelligencePage from "@/components/ProcurementIntelligencePage.vue";
import SourceGroupSettings from "@/components/SourceGroupSettings.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/procurement-intelligence/";
const SUGGESTIONS_PATH = "/procurement-intelligence/suggestions/";
const GROUP_SETTINGS_PATH = "/procurement-intelligence/groups/";
const PERMISSION_SETTINGS_PATH = "/procurement-intelligence/settings/permissions/";
const SETTINGS_ORGANIZATION_PATH = "/auth/settings/organization";
const HISTORY_INDEX_KEY = "__procurement_intelligenceHistoryIndex";

const session = ref(loadLoginSession());
const currentPage = ref(resolvePage(window.location.pathname));
const loading = ref(true);
const error = ref("");
const actionError = ref("");
const mobileMenuOpen = ref(false);
const permissionDirty = ref(false);
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const suggestionsBusy = ref(false);
const pageDirty = computed(() => permissionDirty.value || suggestionsDirty.value);
useSoftwareSuggestionsContext("procurement-intelligence", path => requestPermissionAction(() => {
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
const displayName = computed(() => (
  session.value?.nick || session.value?.name || session.value?.userId || "已登录用户"
));
const actorName = computed(() => (
  session.value?.actorDisplay
  || session.value?.actorName
  || session.value?.actorUserId
  || "本人"
));


const sidebarItems = computed(() => [
  {
    id: "intelligence",
    label: "情报列表",
    path: APP_PATH,
    icon: FileSearch,
  },
  ...(canManageApp.value ? [{
    id: "groups",
    label: "分组设置",
    path: GROUP_SETTINGS_PATH,
    icon: KeyRound,
  }] : []),
  ...(canManageApp.value ? [{
    id: "settings",
    label: "设置",
    path: PERMISSION_SETTINGS_PATH,
    icon: Settings,
  }] : []),
  { id: "suggestions", label: "本软件优化建议", path: SUGGESTIONS_PATH, icon: Lightbulb },
]);
const activeSidebarItemId = computed(() => (
  currentPage.value === "suggestions" ? "suggestions" : currentPage.value === "permissions" ? "settings"
    : currentPage.value === "groups" ? "groups"
      : "intelligence"
));
const pageTitle = computed(() => (
  currentPage.value === "permissions"
    ? "设置"
    : "招采情报"
));
const pageSubtitle = computed(() => (
  currentPage.value === "permissions"
    ? "权限分配"
    : "情报列表"
));

function resolvePage(pathname) {
  if (isSoftwareSuggestionsPath("procurement-intelligence", pathname)) return "suggestions";
  const normalized = String(pathname || "").replace(/\/+$/, "") || "/";
  if (normalized === PERMISSION_SETTINGS_PATH.replace(/\/+$/, "")) return "permissions";
  if (normalized === GROUP_SETTINGS_PATH.replace(/\/+$/, "")) return "groups";
  return "home";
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
    const appSession = await apiGet("/api/procurement-intelligence/session/");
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
  const internalTargetPage = item.path.startsWith(APP_PATH) ? resolvePage(item.path) : "";
  if (internalTargetPage && internalTargetPage === currentPage.value) {
    performNavigation(item);
    return;
  }
  requestPermissionAction(() => performNavigation(item));
}

function performNavigation(item) {
  actionError.value = "";
  if (item.path.startsWith(APP_PATH)) {
    if (window.location.pathname !== item.path) {
      currentHistoryIndex += 1;
      window.history.pushState({ [HISTORY_INDEX_KEY]: currentHistoryIndex }, "", item.path);
    }
    currentPage.value = resolvePage(item.path);
    window.scrollTo({ top: 0, behavior: "auto" });
    return;
  }
  window.location.assign(item.path);
}


function requestPermissionAction(action, options = {}) {
  if (suggestionsBusy.value) { actionError.value = "正在保存，请完成后再离开。"; return false; }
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

async function handlePermissionsSaved() {
  permissionDirty.value = false;
  actionError.value = "";
  try {
    const appSession = await apiGet("/api/procurement-intelligence/session/");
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
  if (
    (pageDirty.value || suggestionsBusy.value)
    && (nextPage !== currentPage.value || currentPage.value === "suggestions")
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
      currentPage.value === "suggestions" ? suggestionsRef.value?.getLocation() || SUGGESTIONS_PATH : PERMISSION_SETTINGS_PATH,
    );
    requestPermissionAction(() => window.history.back());
    return;
  }
  if (nextIndex !== null) {
    currentHistoryIndex = nextIndex;
  }
  currentPage.value = nextPage;
  if (nextPage === "suggestions") { const path = window.location.pathname + window.location.search; nextTick(() => suggestionsRef.value?.navigate(path)); }
  closeMobileMenu();
}

function handleBeforeUnload(event) {
  if (!pageDirty.value && !suggestionsBusy.value) {
    return;
  }
  event.preventDefault();
  event.returnValue = "";
}

watch(mobileMenuOpen, (open) => {
  document.body.classList.toggle("app-mobile-menu-open", open);
});

onMounted(async () => {
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("resize", handleResize);
  window.addEventListener("popstate", handlePopState);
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
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div class="min-h-screen bg-[#eef3f9] text-slate-950">

    <PlatformSidebar
      fixed
      module-title="招采情报"
      module-subtitle="应用模块"
      :module-icon="Radar"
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
      role="dialog"
      aria-modal="true"
      aria-label="招采情报导航"
    >
      <PlatformSidebar
        class="app-mobile-sidebar"
        module-title="招采情报"
        module-subtitle="应用模块"
        :module-icon="Radar"
        :items="sidebarItems.filter(item => item.id !== 'suggestions')"
        :active-item-id="activeSidebarItemId"
        @item-click="navigate"
      />
    </div>

    <main
      class="app-main min-w-0"
      :class="currentPage !== 'permissions' ? 'app-workspace-main' : 'min-h-screen'"
    >
      <div
        :class="currentPage !== 'permissions'
          ? 'app-workspace-shell'
          : 'mx-auto max-w-[1160px] px-4 py-6 sm:px-6 lg:px-8'"
      >
        <section v-if="currentPage === 'permissions'" class="mb-5">
          <h1 class="text-2xl font-bold leading-8 text-slate-950">{{ pageTitle }}</h1>
          <p class="mt-1 text-sm text-blue-900/65">{{ pageSubtitle }}</p>
        </section>

        <div
          v-if="actionError"
          class="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
          :class="currentPage !== 'permissions' ? 'mx-3 mt-3 sm:mx-4' : 'mb-4'"
          role="alert"
        >
          {{ actionError }}
        </div>

        <div
          v-if="loading"
          class="flex min-h-[88px] items-center gap-3 rounded-lg border border-slate-200 bg-white px-5 py-4 text-sm text-slate-500 shadow-sm"
          :class="currentPage !== 'permissions' ? 'm-3 sm:m-4' : ''"
          role="status"
        >
          <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
          正在加载...
        </div>

        <div
          v-else-if="error"
          class="flex min-h-[88px] flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-5 py-4 text-sm text-red-700 shadow-sm"
          :class="currentPage !== 'permissions' ? 'm-3 sm:m-4' : ''"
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

        <PlatformSoftwareSuggestions v-else-if="currentPage === 'suggestions'" ref="suggestionsRef"
          app-id="procurement-intelligence" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete"
          :suspended="discardConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestPermissionAction($event)" />

        <section
          v-else-if="currentPage !== 'home' && !canManageApp"
          class="flex min-h-[220px] flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-6 py-10 text-center shadow-sm"
        >
          <span class="flex h-11 w-11 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
            <ShieldAlert class="h-5 w-5" />
          </span>
          <h2 class="mt-4 text-base font-semibold text-slate-900">暂无管理员权限</h2>
          <p class="mt-1 text-sm text-slate-500">请联系应用管理员为当前账号分配权限。</p>
        </section>

        <ProcurementIntelligencePage v-else-if="currentPage === 'home'" />

        <SourceGroupSettings v-else-if="currentPage === 'groups'" />

        <AdminPermissionSettings
          v-else-if="currentPage === 'permissions'"
          @dirty-change="handlePermissionDirtyChange"
          @confirm-open-change="handlePermissionRefreshConfirmChange"
          @saved="handlePermissionsSaved"
        />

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
