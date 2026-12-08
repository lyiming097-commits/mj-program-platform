<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ClipboardList, Lightbulb, LoaderCircle, RotateCcw, Settings } from "@lucide/vue";
import {
  loginSessionIdentityKey,
  PlatformSidebar, PlatformSoftwareSuggestions, isSoftwareSuggestionsPath, useSoftwareSuggestionsContext,
  startSessionKeepAlive,
} from "@platform-ui";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import ProductionOrderLayout from "@/layouts/ProductionOrderLayout.vue";
import ContractManagementPage from "@/pages/ContractManagementPage.vue";
import OpportunityManagementPage from "@/pages/OpportunityManagementPage.vue";
import CrmParityPage from "@/pages/CrmParityPage.vue";
import SettingsPage from "@/pages/SettingsPage.vue";
import { useProductionOrderStore } from "@/stores/useProductionOrderStore";
import { navigationItems } from "@/constants";
import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import {
  useUnsavedChangesGuard,
  allowNextPageUnload,
  cancelPageUnloadBypass,
  hasUnsavedChanges,
  pendingUnsavedChanges,
  shouldBypassPageUnload,
} from "@/composables/useUnsavedChangesGuard";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/production-order-new/";
const PERMISSION_PATH = "/production-order-new/settings/permissions/";
const validModules = new Set(["suggestions", ...navigationItems.map((item) => item.id)]);
const legacyModuleRedirects = new Map([
  ["opportunity-followup", "orders"],
  ["bonus", "orders"],
  ["workshop", "orders"],
  ["tasks", "orders"],
  ["relations", "orders"],
  ["projects", "opportunities"],
  ["orders2", "orders"],
  ["crm-contracts", "orders"],
  ["crm-contract-shipment", "shipping"],
  ["crm-contract-invoice", "invoice"],
  ["crm-contract-payment", "payment"],
  ["crm-contract-expense", "expense"],
  ["completed", "orders"],
]);
function rawModuleFromLocation() {
  return window.location.hash.replace(/^#\/?/, "");
}
function moduleFromLocation() {
  if (isSoftwareSuggestionsPath("production-order-new")) return "suggestions";
  const raw = rawModuleFromLocation();
  return legacyModuleRedirects.get(raw) || raw;
}
function replaceModuleHash(id) {
  const url = new URL(window.location.href);
  url.hash = `/${id}`;
  window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
}
const initialHashModule = moduleFromLocation();
const session = ref(loadLoginSession());
const loading = ref(true);
const error = ref("");
const activeModule = ref(validModules.has(initialHashModule) ? initialHashModule : "orders");
const suggestionsRef = ref(null);
const suggestionsDirty = ref(false);
const suggestionsBusy = ref(false);
useUnsavedChangesGuard(() => suggestionsDirty.value || suggestionsBusy.value);
useSoftwareSuggestionsContext("production-order-new", path => requestNavigation(() => commitModuleNavigation("suggestions", path)));
const mobileMenuOpen = ref(false);
const navigationConfirmOpen = ref(false);
const navigationConfirmMessage = ref("");
const navigationConfirmBlocked = computed(() => Boolean(
  navigationConfirmOpen.value && (suggestionsBusy.value || pendingUnsavedChanges()?.blocked),
));
const store = useProductionOrderStore();
const isPermissionPage = window.location.pathname.replace(/\/+$/, "") === PERMISSION_PATH.replace(/\/+$/, "");
let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let appSessionRefreshInFlight = null;
let disposed = false;
let identityEstablished = false;
let identityResetting = false;
let pendingNavigation = null;
let acceptedModuleUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
let ignoreNextLocationSync = false;
let allowNextLocationSync = false;

const canManageApp = computed(() => Boolean(session.value?.canManageApp));
const moduleRoles = {
  opportunities: ["sales", "handler", "finance", "manager"],
  contracts: ["sales", "handler", "finance", "manager"],
  orders: ["sales", "handler", "production", "finance", "manager"],
  shipping: ["sales", "handler", "manager"],
  invoice: ["sales", "handler", "finance", "manager"],
  payment: ["sales", "handler", "finance", "manager"],
  expense: ["sales", "handler", "finance", "manager"],
  settings: ["manager"],
};
const visibleNavigationItems = computed(() => {
  const available = new Set(store.state.availableRoles || []);
  return [...navigationItems.filter((item) => {
    // Settings is an application-admin surface. A business manager role alone
    // must not expose a read-only settings shell or allow a hash deep-link.
    if (item.id === "settings") return canManageApp.value;
    return (moduleRoles[item.id] || []).some((role) => available.has(role));
  }), { id: "suggestions", label: "本软件优化建议", icon: Lightbulb }];
});
const activeSidebarItemId = computed(() => (isPermissionPage ? "settings" : activeModule.value));

function isAuthenticationError(reason) {
  const status = Number(reason?.status || 0);
  const message = reason instanceof Error ? reason.message : "";
  return status === 401 || status === 403 || message.includes("Missing auth token") || message.includes("登录已失效");
}
function redirectToLogin(message = "") {
  identityResetting = true;
  clearLoginSession();
  const params = new URLSearchParams();
  if (message) params.set("error", message);
  allowNextPageUnload();
  window.location.assign(params.size ? `/auth/?${params}` : "/auth/");
}
function sessionRequestIsCurrent(identityKey) {
  return !disposed && !identityResetting && currentIdentityKey === identityKey
    && loginSessionIdentityKey(loadLoginSession()) === identityKey;
}
async function refreshSession() {
  let requestIdentityKey = currentIdentityKey;
  loading.value = true;
  error.value = "";
  try {
    const cachedSession = loadLoginSession();
    const validated = await validateLoginSession(cachedSession);
    if (!sessionRequestIsCurrent(requestIdentityKey)) return;
    const appSession = await apiGet("/api/production-order-new/session/");
    if (!sessionRequestIsCurrent(requestIdentityKey)) return;
    const nextSession = { ...(cachedSession || {}), ...validated, ...appSession };
    if (identityEstablished && loginSessionIdentityKey(nextSession) !== currentIdentityKey) {
      saveLoginSession(nextSession);
      return;
    }
    currentIdentityKey = loginSessionIdentityKey(nextSession);
    requestIdentityKey = currentIdentityKey;
    identityEstablished = true;
    session.value = nextSession;
    saveLoginSession(nextSession);
    if (!isPermissionPage) {
      store.setAvailableRoles(nextSession.businessRoles || []);
      if (!visibleNavigationItems.value.some((item) => item.id === activeModule.value)) {
        const fallbackModule = visibleNavigationItems.value[0]?.id || "orders";
        activeModule.value = fallbackModule;
        replaceModuleHash(fallbackModule);
        acceptedModuleUrl = currentUrl();
      }
      await store.refresh();
    }
  } catch (reason) {
    if (!sessionRequestIsCurrent(requestIdentityKey)) return;
    if (isAuthenticationError(reason)) return redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
    error.value = reason instanceof Error ? reason.message : "页面加载失败";
  } finally {
    if (sessionRequestIsCurrent(requestIdentityKey)) loading.value = false;
  }
}
async function refreshAppSession() {
  if (disposed || identityResetting || !loadLoginSession()) return null;
  if (appSessionRefreshInFlight) return appSessionRefreshInFlight;
  const requestIdentityKey = currentIdentityKey;

  let request;
  request = apiGet("/api/production-order-new/session/")
    .then((appSession) => {
      if (!sessionRequestIsCurrent(requestIdentityKey)) return null;
      const nextSession = {
        ...(loadLoginSession() || {}),
        ...(session.value || {}),
        ...appSession,
      };
      if (loginSessionIdentityKey(nextSession) !== currentIdentityKey) {
        saveLoginSession(nextSession, { broadcast: false });
        return null;
      }
      session.value = nextSession;
      saveLoginSession(nextSession, { broadcast: false });
      store.setAvailableRoles(nextSession.businessRoles || []);

      if (!isPermissionPage) {
        const available = new Set(nextSession.businessRoles || []);
        const activeStillVisible = activeModule.value === "suggestions" || (activeModule.value === "settings"
          ? Boolean(nextSession.canManageApp)
          : (moduleRoles[activeModule.value] || []).some((role) => available.has(role)));
        const changes = pendingUnsavedChanges();
        if (!activeStillVisible && !changes && !navigationConfirmOpen.value) {
          const fallbackModule = navigationItems.find((item) => (
            item.id === "settings"
              ? Boolean(nextSession.canManageApp)
              : (moduleRoles[item.id] || []).some((role) => available.has(role))
          ))?.id || "orders";
          commitModuleNavigation(fallbackModule);
        }
      }
      return nextSession;
    })
    .catch((reason) => {
      if (!sessionRequestIsCurrent(requestIdentityKey)) return null;
      if (isAuthenticationError(reason)) {
        redirectToLogin(reason instanceof Error ? reason.message : "登录已失效");
      }
      return null;
    })
    .finally(() => {
      if (appSessionRefreshInFlight === request) appSessionRefreshInFlight = null;
    });
  appSessionRefreshInFlight = request;
  return request;
}
async function handlePermissionsSaved() {
  await nextTick();
  if (appSessionRefreshInFlight) await appSessionRefreshInFlight;
  return refreshAppSession();
}
function currentUrl() {
  return `${window.location.pathname}${window.location.search}${window.location.hash}`;
}
function requestNavigation(action, changes = pendingUnsavedChanges()) {
  if (suggestionsBusy.value) return false;
  if (!changes) {
    action();
    return true;
  }
  if (navigationConfirmOpen.value) return false;
  pendingNavigation = action;
  navigationConfirmMessage.value = changes.message || "当前页面的修改尚未保存，离开后本次修改不会保留。";
  navigationConfirmOpen.value = true;
  closeMobileMenu();
  return false;
}
function cancelNavigation() {
  navigationConfirmOpen.value = false;
  navigationConfirmMessage.value = "";
  pendingNavigation = null;
}
function confirmNavigation() {
  if (navigationConfirmBlocked.value) return;
  const action = pendingNavigation;
  navigationConfirmOpen.value = false;
  navigationConfirmMessage.value = "";
  pendingNavigation = null;
  suggestionsRef.value?.discard();
  suggestionsDirty.value = false;
  action?.();
}
function requestLogout() {
  requestNavigation(logout);
}
function requestStopProxy() {
  requestNavigation(stopProxy);
}
function navigateSetting(item) {
  closeMobileMenu();
  if (item?.path) requestNavigation(() => {
    allowNextPageUnload();
    window.location.assign(item.path);
  });
}
function commitModuleNavigation(id, targetUrl = "") {
  activeModule.value = id;
  const url = new URL(targetUrl || window.location.href, window.location.origin);
  if (id === "suggestions") { url.pathname = "/production-order-new/suggestions/"; url.hash = ""; }
  else { url.pathname = APP_PATH; if (!targetUrl) url.search = ""; url.hash = `/${id}`; }
  const nextUrl = `${url.pathname}${url.search}${url.hash}`;
  if (nextUrl !== currentUrl()) {
    window.history.pushState(window.history.state, "", nextUrl);
  }
  acceptedModuleUrl = nextUrl;
  if (id === "suggestions") nextTick(() => suggestionsRef.value?.navigate(nextUrl));
  store.closeOrder();
  closeMobileMenu();
  // pushState does not emit popstate; mounted pages use it to restore their
  // URL-backed tabs and filters after a confirmed module transition.
  allowNextLocationSync = true;
  window.dispatchEvent(new Event("popstate"));
}
function navigateModule(itemOrId) {
  const id = typeof itemOrId === "string" ? itemOrId : itemOrId?.id;
  if (!validModules.has(id) || (id === "settings" && !canManageApp.value)) return;
  if (isPermissionPage) {
    requestNavigation(() => {
      allowNextPageUnload();
      window.location.assign(id === "suggestions" ? `${APP_PATH}suggestions/` : `${APP_PATH}#/${id}`);
    });
    return;
  }
  if (id === activeModule.value) {
    closeMobileMenu();
    return;
  }
  requestNavigation(() => commitModuleNavigation(id));
}
function syncModuleFromLocation() {
  if (isPermissionPage) return;
  if (ignoreNextLocationSync) {
    ignoreNextLocationSync = false;
    return;
  }
  const raw = rawModuleFromLocation();
  const candidate = moduleFromLocation();
  if (!validModules.has(candidate)) return;
  if (candidate === "settings" && !canManageApp.value) {
    const fallback = visibleNavigationItems.value[0]?.id || "orders";
    replaceModuleHash(fallback);
    if (activeModule.value !== fallback) {
      activeModule.value = fallback;
      store.closeOrder();
    }
    acceptedModuleUrl = currentUrl();
    closeMobileMenu();
    return;
  }
  if (candidate !== "suggestions" && raw !== candidate) replaceModuleHash(candidate);
  if (candidate !== activeModule.value || candidate === "suggestions") {
    const changes = pendingUnsavedChanges();
    const bypass = allowNextLocationSync;
    allowNextLocationSync = false;
    if (changes && !bypass) {
      const targetUrl = currentUrl();
      const returnUrl = activeModule.value === "suggestions" ? suggestionsRef.value?.getLocation() || acceptedModuleUrl : changes.returnUrl || acceptedModuleUrl;
      if (returnUrl && returnUrl !== targetUrl) {
        ignoreNextLocationSync = true;
        // The browser has already moved to the target entry. Push the dirty
        // workspace back on top instead of replacing the target, so cancelling
        // keeps Back available and confirming can replay that exact entry.
        window.history.pushState(window.history.state, "", returnUrl);
        // Child workspaces may have consumed the original popstate first.
        // Replay the restored URL so their filters and tabs match the page that
        // remains visible while the confirmation dialog is open.
        window.dispatchEvent(new Event("popstate"));
      }
      requestNavigation(() => {
        allowNextLocationSync = true;
        window.history.back();
      }, changes);
      return;
    }
    activeModule.value = candidate;
    if (candidate === "suggestions" && !bypass) { const path = currentUrl(); nextTick(() => suggestionsRef.value?.navigate(path)); }
    store.closeOrder();
  }
  allowNextLocationSync = false;
  acceptedModuleUrl = currentUrl();
  closeMobileMenu();
}
function toggleMobileMenu() {
  mobileMenuOpen.value = !mobileMenuOpen.value;
}
function closeMobileMenu() { mobileMenuOpen.value = false; }
function handleKeydown(event) { if (event.key === "Escape") closeMobileMenu(); }
function handleResize() { if (window.innerWidth >= 768) closeMobileMenu(); }
function handleWindowFocus() { refreshAppSession(); }
function handleVisibilityChange() {
  if (document.visibilityState === "visible") refreshAppSession();
}
function handleSessionChange(event) {
  if (disposed || identityResetting) return;
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (currentIdentityKey && nextIdentityKey !== currentIdentityKey) {
    // The identity has already changed. Old drafts, requests and detail URLs
    // must not survive under the new account or block its fresh session load.
    identityResetting = true;
    loading.value = true;
    session.value = nextSession;
    store.setAvailableRoles([]);
    cancelNavigation();
    stopSessionKeepAlive?.();
    allowNextPageUnload();
    window.history.replaceState(null, "", `${APP_PATH}#/${activeModule.value}`);
    window.location.reload();
    return;
  }
  currentIdentityKey = nextIdentityKey;
  session.value = nextSession ? { ...(session.value || {}), ...nextSession } : null;
}
function handleBeforeUnload(event) {
  if (shouldBypassPageUnload() || !hasUnsavedChanges()) return;
  event.preventDefault();
  event.returnValue = "";
}

watch(mobileMenuOpen, (open) => {
  document.body.classList.toggle("production-order-mobile-menu-open", open);
});

onMounted(async () => {
  if (initialHashModule !== "suggestions" && (rawModuleFromLocation() !== initialHashModule || !validModules.has(initialHashModule))) {
    replaceModuleHash(validModules.has(initialHashModule) ? initialHashModule : "orders");
  }
  acceptedModuleUrl = currentUrl();
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("resize", handleResize);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener("hashchange", syncModuleFromLocation);
  window.addEventListener("popstate", syncModuleFromLocation);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  await refreshSession();
  if (disposed || identityResetting) return;
  window.addEventListener("focus", handleWindowFocus);
  document.addEventListener("visibilitychange", handleVisibilityChange);
  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => !identityResetting && Boolean(loadLoginSession()),
    validate: async () => {
      const identityKey = currentIdentityKey;
      try { return { identityKey, validated: await validateLoginSession(loadLoginSession()) }; }
      catch (reason) { if (sessionRequestIsCurrent(identityKey)) throw reason; return null; }
    },
    onValidated: (result) => {
      if (!result || !sessionRequestIsCurrent(result.identityKey)) return;
      saveLoginSession({ ...(loadLoginSession() || {}), ...result.validated }, { broadcast: false });
    },
    onError: (reason) => { if (!disposed && !identityResetting && isAuthenticationError(reason)) redirectToLogin("登录已失效"); },
  });
});
onBeforeUnmount(() => {
  disposed = true;
  document.body.classList.remove("production-order-mobile-menu-open");
  window.removeEventListener("keydown", handleKeydown);
  window.removeEventListener("resize", handleResize);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener("hashchange", syncModuleFromLocation);
  window.removeEventListener("popstate", syncModuleFromLocation);
  window.removeEventListener("focus", handleWindowFocus);
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div class="production-order-shell min-h-screen bg-[#eef3f9] text-slate-950">

    <PlatformSidebar
      fixed
      module-title="商务管理系统"
      module-subtitle="全流程业务协同"
      :module-icon="ClipboardList"
      :items="visibleNavigationItems"
      :active-item-id="activeSidebarItemId"
      @item-click="navigateModule"
    />

    <div
      v-if="mobileMenuOpen"
      class="production-order-mobile-sidebar-mask"
      aria-hidden="true"
      v-backdrop-dismiss="closeMobileMenu"
    />
    <div
      v-if="mobileMenuOpen"
      class="production-order-mobile-sidebar-panel"
      role="dialog"
      aria-modal="true"
      aria-label="商务管理系统导航"
    >
      <PlatformSidebar
        class="production-order-mobile-sidebar"
        module-title="商务管理系统"
        module-subtitle="全流程业务协同"
        :module-icon="ClipboardList"
        :items="visibleNavigationItems"
        :active-item-id="activeSidebarItemId"
        @item-click="navigateModule"
      />
    </div>

    <main class="production-order-main">
      <div v-if="loading" class="app-state" role="status"><LoaderCircle class="spinning" /><span>正在读取商务管理系统业务数据</span></div>
      <div v-else-if="error" class="app-state is-error" role="alert"><span>{{ error }}</span><button class="icon-button" type="button" title="重试" @click="refreshSession"><RotateCcw /></button></div>
      <SettingsPage
        v-else-if="isPermissionPage"
        :can-manage="canManageApp"
        inline-tabs
        initial-view="permissions"
        @permissions-saved="handlePermissionsSaved"
      />
      <section v-else-if="activeModule === 'suggestions'" class="platform-suggestions-page"><PlatformSoftwareSuggestions ref="suggestionsRef" app-id="production-order-new" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete" :suspended="navigationConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestNavigation($event)" /></section>
      <ProductionOrderLayout v-else>
        <CrmParityPage
          v-if="['orders', 'shipping', 'invoice', 'payment', 'expense'].includes(activeModule)"
          :key="activeModule"
          :page="activeModule"
          :suspended="navigationConfirmOpen"
        />
        <ContractManagementPage v-else-if="activeModule === 'contracts'" :suspended="navigationConfirmOpen" />
        <OpportunityManagementPage v-else-if="activeModule === 'opportunities'" :suspended="navigationConfirmOpen" />
        <SettingsPage v-else-if="activeModule === 'settings'" :can-manage="canManageApp" @permissions-saved="handlePermissionsSaved" />
      </ProductionOrderLayout>
    </main>
    <UnsavedChangesDialog
      :open="navigationConfirmOpen"
      :title="['suggestions', 'contracts', 'opportunities'].includes(activeModule) ? '是否放弃修改' : '是否离开当前操作'"
      :message="navigationConfirmMessage"
      :confirm-text="['suggestions', 'contracts', 'opportunities'].includes(activeModule) ? '确认放弃' : '放弃并离开'"
      :confirm-disabled="navigationConfirmBlocked"
      @cancel="cancelNavigation"
      @confirm="confirmNavigation"
    />
  </div>
</template>
