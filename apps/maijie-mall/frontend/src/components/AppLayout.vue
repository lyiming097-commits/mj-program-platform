<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, shallowRef, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { drawerRouteClosing } from "../router";
import {
  BadgePercent, ClipboardCheck, FolderKanban, KeyRound, LayoutTemplate, PackagePlus, PackageSearch, Settings, ShieldCheck,
  Store, Tags, Lightbulb, TableProperties,
} from "lucide-vue-next";
import { loginSessionIdentityKey, startSessionKeepAlive, PlatformUnsavedChangesDialog, useSoftwareSuggestionsContext, useSoftwareSuggestionsGuard } from "@platform-ui";

import { startBundleFreshnessCheck } from "../features/bundleFreshness.js";
import {
  loginSessionPrincipalKey,
  validateOrRecoverLoginSession,
} from "../features/dingTalkSessionRecovery";
import {
  clearLoginSession,
  hasLoginSessionIdentity,
  loadLoginSession,
  saveLoginSession,
} from "../session";
import { useAuthStore } from "../stores/auth";
import MallSidebarNavigation from "./MallSidebarNavigation.vue";
import { Database, MessageSquareText } from "@lucide/vue";
import RouteDrawer from "./RouteDrawer.vue";

const route = useRoute();
const router = useRouter();
const { suggestionsRef, suggestionsDirty, suggestionsBusy, suggestionsConfirmOpen, requestSuggestionsAction, cancelSuggestionsLeave, confirmSuggestionsLeave } = useSoftwareSuggestionsGuard();
let pendingRouterResolve;
const removeSuggestionGuard = router.beforeEach(() => {
  if (suggestionsBusy.value) return false;
  if (!suggestionsDirty.value) return true;
  if (pendingRouterResolve) return false;
  return new Promise(resolve => {
    pendingRouterResolve = resolve;
    requestSuggestionsAction(() => { pendingRouterResolve = null; resolve(true); });
  });
});
function cancelSuggestionNavigation() {
  cancelSuggestionsLeave();
  pendingRouterResolve?.(false);
  pendingRouterResolve = null;
}
useSoftwareSuggestionsContext("maijie-mall", path => requestSuggestionsAction(async () => {
  const params = new URL(path, window.location.origin).searchParams;
  const failure = await router.push({ path: "/suggestions", query: Object.fromEntries(params) });
  if (failure && route.name !== "SoftwareSuggestions") return;
  await nextTick();
  suggestionsRef.value?.navigate(path);
}));
const authStore = useAuthStore();
const session = shallowRef(loadLoginSession());
const mobileMenuOpen = shallowRef(false);
const loadError = shallowRef("");
const drawerReturnTo = shallowRef("");
const drawerWorkspace = shallowRef("");
let currentIdentityKey = loginSessionIdentityKey(session.value);
let currentPrincipalKey = loginSessionPrincipalKey(session.value);
let currentIdentityEstablished = hasLoginSessionIdentity(session.value);
let stopSessionKeepAlive = null;
let stopBundleFreshnessCheck = null;

const workspaceComponents = {
  "fallback-materials": defineAsyncComponent(() => import("../pages/FallbackMaterials.vue")),
  mall: defineAsyncComponent(() => import("../pages/MallHome.vue")),
  "product-proposals": defineAsyncComponent(() => import("../pages/ProductProposals.vue")),
  projects: defineAsyncComponent(() => import("../pages/MySolutions.vue")),
  "anomaly-reviews": defineAsyncComponent(() => import("../pages/SolutionAnomalyReviews.vue")),
  templates: defineAsyncComponent(() => import("../pages/SolutionTemplates.vue")),
  "discount-products": defineAsyncComponent(() => import("../pages/DiscountProductManage.vue")),
  "custom-products": defineAsyncComponent(() => import("../pages/DiscountProductManage.vue")),
  "temp-products": defineAsyncComponent(() => import("../pages/TempProducts.vue")),
  "project-products": defineAsyncComponent(() => import("../pages/ProjectProducts.vue")),
  "temp-review": defineAsyncComponent(() => import("../pages/TempProductReview.vue")),
  catalogs: defineAsyncComponent(() => import("../pages/MallCategoryManage.vue")),
  permissions: defineAsyncComponent(() => import("../pages/SystemRoles.vue")),
  "price-password": defineAsyncComponent(() => import("../pages/MallPricePasswordSettings.vue")),
};

const workspacePaths = {
  "fallback-materials": "/fallback-materials",
  mall: "/mall",
  "product-proposals": "/product-proposals",
  projects: "/projects",
  "anomaly-reviews": "/projects/anomaly-reviews",
  templates: "/solution-templates",
  "discount-products": "/admin/discount-products",
  "custom-products": "/admin/custom-products",
  "temp-products": "/temp-products",
  "project-products": "/project-products",
  "temp-review": "/temp-products/review",
  catalogs: "/admin/mall-categories",
  permissions: "/system/roles",
  "price-password": "/system/mall-price-password",
};

const isDrawerRoute = computed(() => route.meta.drawer === true);
const effectiveWorkspace = computed(() => (
  isDrawerRoute.value
    ? (drawerWorkspace.value || route.meta.drawerBase || "mall")
    : (route.meta.workspace || "")
));
const drawerBackgroundComponent = computed(() => workspaceComponents[effectiveWorkspace.value] || null);

const settingsTabs = computed(() => {
  const items = [];
  if (authStore.hasPermission("catalog.admin")) {
    items.push({ id: "catalogs", label: "商城类目", icon: Tags, path: "/admin/mall-categories" });
  }
  if (authStore.hasPermission("system.menu")) {
    items.push({ id: "permissions", label: "权限设置", icon: ShieldCheck, path: "/system/roles" });
    items.push({ id: "price-password", label: "密码设置", icon: KeyRound, path: "/system/mall-price-password" });
  }
  return items.map((item) => ({ ...item, active: activeSettingsTabId.value === item.id }));
});

const sidebarItems = computed(() => {
  const items = [];
  if (authStore.hasPermission("mall.menu")) {
    items.push({ id: "mall", label: "迈杰商城", icon: Store, path: "/mall" });
    items.push({ id: "product-proposals", label: "产品提议", icon: MessageSquareText, path: "/product-proposals", desktopOnly: true });
  }
  if (authStore.hasPermission("opportunity.menu")) {
    const projectItem = {
      id: "project-management",
      label: "我的项目",
      icon: FolderKanban,
      path: "/projects?scope=mine",
    };
    items.push(projectItem);
    items.push({ id: "templates", label: "方案模板", icon: LayoutTemplate, path: "/solution-templates?tab=company" });
  }
  if (authStore.hasPermission("product.admin")) {
    const productChildren = [
      { id: "discount-products", label: "折扣商品管理", icon: BadgePercent, path: "/admin/discount-products" },
      { id: "custom-products", label: "定制商品管理", icon: PackagePlus, path: "/admin/custom-products" },
    ];
    if (authStore.hasPermission("temp_product.review")) {
      productChildren.push({ id: "temp-review", label: "商品审核", icon: ClipboardCheck, path: "/temp-products/review" });
    }
    items.push({
      id: "product-management",
      label: "商品管理",
      icon: PackageSearch,
      path: "/admin/discount-products",
      children: productChildren,
    });
  }
  if (authStore.hasPermission("temp_product.edit")) {
    items.push({ id: "temp-products", label: "我的临时商品", icon: PackagePlus, path: "/temp-products" });
  }
  if (authStore.hasPermission("opportunity.menu")) {
    items.push({ id: "project-products", label: "项目产品统计", icon: TableProperties, path: "/project-products", desktopOnly: true });
  }
  if (settingsTabs.value.length) {
    items.push({ id: "settings", label: "设置", icon: Settings, children: settingsTabs.value });
  }
  if (authStore.hasPermission("fallback_price.view") || authStore.hasPermission("fallback_price.manage")) {
    items.push({ id: "fallback-materials", label: "兜底库", icon: Database, path: "/fallback-materials", desktopOnly: true });
  }
  items.push({ id: "suggestions", label: "本软件优化建议", icon: Lightbulb, path: "/suggestions" });
  return items;
});

const activeSectionId = computed(() => {
  if (["projects", "anomaly-reviews"].includes(effectiveWorkspace.value)) return "project-management";
  if (["discount-products", "custom-products", "temp-review"].includes(effectiveWorkspace.value)) return "product-management";
  if (["catalogs", "permissions", "price-password"].includes(effectiveWorkspace.value)) return "settings";
  return effectiveWorkspace.value;
});

const activeSettingsTabId = computed(() => {
  return ["catalogs", "permissions", "price-password"].includes(effectiveWorkspace.value) ? effectiveWorkspace.value : "";
});

watch(
  () => route.fullPath,
  (_currentPath, previousPath) => {
    if (!isDrawerRoute.value) return;
    const previousRoute = previousPath ? router.resolve(previousPath) : null;
    if (previousRoute && previousRoute.meta.drawer !== true && previousRoute.meta.workspace) {
      drawerReturnTo.value = previousPath;
      drawerWorkspace.value = previousRoute.meta.workspace;
      return;
    }
    if (!drawerWorkspace.value) drawerWorkspace.value = route.meta.drawerBase || "mall";
    if (!drawerReturnTo.value) drawerReturnTo.value = workspacePaths[drawerWorkspace.value] || "/mall";
  },
  { immediate: true },
);

function navigate(item) {
  if (item.disabled) return;
  mobileMenuOpen.value = false;
  if (item.id === "settings") {
    const destination = settingsTabs.value.find((tab) => tab.active) || settingsTabs.value[0];
    if (destination) router.push(destination.path);
  } else if (item.path.startsWith("/auth/")) window.location.assign(item.path);
  else router.push(item.path);
}
function closeRouteDrawer() {
  const projectFallback = route.meta.drawerBase === "projects"
    ? `/projects?scope=${route.query.scope === "all" ? "all" : "mine"}`
    : "";
  const destination = drawerReturnTo.value || projectFallback || workspacePaths[route.meta.drawerBase] || "/mall";
  router.push(destination);
}
function redirectToLoginWithError(reason) {
  clearLoginSession();
  const message = reason instanceof Error ? reason.message : "登录已失效";
  const params = new URLSearchParams();
  if (message) params.set("error", message);
  window.location.assign(params.toString() ? `/auth/?${params.toString()}` : "/auth/");
}

async function initializeSession() {
  const savedSession = loadLoginSession();
  const { session: nextSession } = await validateOrRecoverLoginSession(savedSession);
  session.value = nextSession;
  authStore.session = nextSession;
  currentIdentityKey = loginSessionIdentityKey(nextSession);
  currentPrincipalKey = loginSessionPrincipalKey(nextSession);
  currentIdentityEstablished = hasLoginSessionIdentity(nextSession);
  saveLoginSession(nextSession);

  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: () => validateOrRecoverLoginSession(loadLoginSession()),
    onValidated: ({ session: refreshedSession, recovered }) => {
      const nextIdentityKey = loginSessionIdentityKey(refreshedSession);
      const nextPrincipalKey = loginSessionPrincipalKey(refreshedSession);
      const sameRecoveredPrincipal = recovered
        && currentPrincipalKey
        && nextPrincipalKey === currentPrincipalKey;
      if (currentIdentityEstablished && nextIdentityKey !== currentIdentityKey && !sameRecoveredPrincipal) {
        window.location.reload();
        return;
      }
      currentIdentityKey = nextIdentityKey;
      currentPrincipalKey = nextPrincipalKey;
      currentIdentityEstablished = hasLoginSessionIdentity(refreshedSession);
      session.value = refreshedSession;
      authStore.session = refreshedSession;
      saveLoginSession(refreshedSession, { broadcast: false });
    },
    onError: (reason) => {
      if ([401, 403].includes(Number(reason?.status || 0))) {
        redirectToLoginWithError(reason);
      }
    },
  });
}

onMounted(async () => {
  stopBundleFreshnessCheck = startBundleFreshnessCheck();
  try {
    await initializeSession();
    if (!authStore.user) await authStore.fetchUserInfo();
  } catch (reason) {
    if ([401, 403].includes(Number(reason?.status || 0))) {
      redirectToLoginWithError(reason);
      return;
    }
    loadError.value = reason instanceof Error ? reason.message : "无法加载当前用户";
  }
});

onBeforeUnmount(() => {
  removeSuggestionGuard();
  pendingRouterResolve?.(false);
  stopBundleFreshnessCheck?.();
  stopSessionKeepAlive?.();
});
</script>

<template>
  <div class="platform-app-shell">

    <div class="platform-app-body">
      <MallSidebarNavigation
        :items="sidebarItems"
        :active-item-id="activeSectionId"
        :mobile-open="mobileMenuOpen"
        @navigate="navigate"
        @close-mobile="mobileMenuOpen = false"
      />
      <main class="platform-app-content">
        <nav v-if="activeSectionId === 'settings' && settingsTabs.length" class="section-tabs" aria-label="设置导航">
          <button
            v-for="tab in settingsTabs"
            :key="tab.id"
            type="button"
            class="section-tab"
            :class="{ active: tab.active }"
            @click="navigate(tab)"
          >
            <component :is="tab.icon" :size="15" />
            <span>{{ tab.label }}</span>
          </button>
        </nav>
        <div class="route-content" :class="{ 'suggestions-content': route.name === 'SoftwareSuggestions' }">
          <div v-if="authStore.loading" class="app-state">正在加载商城工作台...</div>
          <div v-else-if="loadError" class="app-state app-state-error">{{ loadError }}</div>
          <template v-else>
            <KeepAlive>
              <component
                :is="drawerBackgroundComponent"
                v-if="drawerBackgroundComponent"
                :key="effectiveWorkspace"
                class="drawer-background-page"
                ref="suggestionsRef"
                :suspended="suggestionsConfirmOpen"
                @dirty-change="suggestionsDirty=$event"
                @busy-change="suggestionsBusy=$event"
                @request-leave="requestSuggestionsAction($event)"
              />
            </KeepAlive>
            <RouterView v-if="!drawerBackgroundComponent" v-slot="{ Component }">
              <component :is="Component" ref="suggestionsRef" :suspended="suggestionsConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestSuggestionsAction($event)" />
            </RouterView>
            <RouteDrawer
              v-if="isDrawerRoute"
              :title="route.meta.title"
              :closing="drawerRouteClosing"
              :size="route.meta.drawerSize || '86%'"
              :level="route.meta.drawerLevel || 1"
              @close="closeRouteDrawer"
            >
              <RouterView />
            </RouteDrawer>
          </template>
        </div>
      </main>
    </div>

  <PlatformUnsavedChangesDialog :open="suggestionsConfirmOpen" @cancel="cancelSuggestionNavigation" @confirm="confirmSuggestionsLeave" />
  </div>
</template>

<style scoped>
.platform-app-shell { display: flex; height: 100vh; flex-direction: column; overflow: hidden; background: #f1f5f9; color: #0f172a; }
.platform-app-body { display: flex; min-height: 0; flex: 1; overflow: hidden; }
.platform-app-content { display: flex; min-width: 0; flex: 1; flex-direction: column; overflow: hidden; background: #f1f5f9; }
.route-content { min-height: 0; flex: 1; overflow: auto; padding: 12px 16px 16px; }
.suggestions-content { display: flex; flex-direction: column; overflow: hidden; padding: 0; }
.drawer-background-page { min-height: 100%; }
.section-tabs { display: flex; min-height: 49px; flex-shrink: 0; align-items: center; gap: 8px; overflow-x: auto; border-bottom: 1px solid #e2e8f0; background: #fff; padding: 8px 16px; }
.section-tab { display: inline-flex; height: 32px; flex-shrink: 0; align-items: center; gap: 7px; border: 0; border-radius: 6px; background: #f1f5f9; padding: 0 12px; color: #64748b; font-size: 14px; font-weight: 650; transition: background .16s ease, color .16s ease, transform .16s ease; }
.section-tab:hover { background: #e2e8f0; color: #334155; }
.section-tab:active { transform: translateY(1px); }
.section-tab.active { background: #0f172a; color: #fff; }
.app-state { display: flex; min-height: 240px; align-items: center; justify-content: center; color: #64748b; font-size: 14px; }
.app-state-error { color: #be123c; }
@media (max-width: 767px) {
  .route-content { padding: 10px; }
  .section-tabs { min-height: 47px; padding: 7px 10px; }
}
</style>
