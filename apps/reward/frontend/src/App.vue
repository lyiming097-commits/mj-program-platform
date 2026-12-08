<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { Award, Lightbulb, ListTodo, LoaderCircle, RotateCcw, Settings, ShieldAlert } from "@lucide/vue";
import { PlatformSidebar, PlatformSoftwareSuggestions, PlatformUnsavedChangesDialog, isSoftwareSuggestionsPath, useSoftwareSuggestionsContext, useSoftwareSuggestionsGuard, loginSessionIdentityKey, startSessionKeepAlive } from "@platform-ui";

import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import AdminPermissionSettings from "@/components/AdminPermissionSettings.vue";
import RewardDetailDrawer from "@/components/reward/RewardDetailDrawer.vue";
import RewardFormDrawer from "@/components/reward/RewardFormDrawer.vue";
import RewardWorkspace from "@/components/reward/RewardWorkspace.vue";
import {
  clearLoginSession,
  loadLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const APP_PATH = "/reward/";
const session = ref(loadLoginSession());
const loading = ref(true);
const errorMessage = ref("");
const actionError = ref("");
const mobileMenuOpen = ref(false);
const route = ref(resolveRoute());
const { suggestionsRef, suggestionsDirty, suggestionsBusy, suggestionsConfirmOpen, requestSuggestionsAction, interceptSuggestionsAction, cancelSuggestionsLeave, confirmSuggestionsLeave } = useSoftwareSuggestionsGuard();
useSoftwareSuggestionsContext("reward", path => navigateInternal(path));
const editingApplication = ref(null);
const refreshKey = ref(0);
const detailUpdate = ref(null);
let detailUpdateSequence = 0;
let stopKeepAlive = null;
let currentIdentity = loginSessionIdentityKey(session.value);

const canUseApp = computed(() => session.value?.canUseApp === true);
const canManageApp = computed(() => session.value?.canManageApp === true);
const showApplicationChrome = computed(() => !loading.value && canUseApp.value);
const preferenceOwner = computed(() => loginSessionIdentityKey(session.value));
const sidebarItems = computed(() => [
  { id: "suggestions", label: "本软件优化建议", path: "/reward/suggestions/", icon: Lightbulb },
  { id: "applications", label: "奖励申请", path: APP_PATH, icon: ListTodo },
  ...(canManageApp.value ? [{ id: "permissions", label: "权限配置", path: "/reward/settings/permissions/", icon: Settings }] : []),
]);
const activeSidebarItemId = computed(() => ["suggestions", "permissions"].includes(route.value.name) ? route.value.name : "applications");
const detailOpen = computed(() => ["detail", "edit"].includes(route.value.name));
const formOpen = computed(() => route.value.name === "new" || route.value.name === "edit");
const includeDeleted = computed(() => {
  route.value;
  return new URLSearchParams(window.location.search).get("view") === "recycle";
});

function resolveRoute() {
  const path = String(window.location.pathname || "/").replace(/\/+$/, "") || "/";
  if (path === "/reward/suggestions") return { name: "suggestions", id: "" };
  if (path === "/reward/new") return { name: "new", id: "" };
  if (path === "/reward/settings/permissions") return { name: "permissions", id: "" };
  const edit = path.match(/^\/reward\/applications\/(\d+)\/edit$/);
  if (edit) return { name: "edit", id: edit[1] };
  const detail = path.match(/^\/reward\/applications\/(\d+)$/);
  if (detail) return { name: "detail", id: detail[1] };
  return { name: "list", id: "" };
}

function navigateInternal(path, { replace = false } = {}) {
  if (interceptSuggestionsAction(() => navigateInternal(path, { replace }))) return;
  const target = new URL(path, window.location.origin);
  const method = replace ? "replaceState" : "pushState";
  window.history[method]({}, "", `${target.pathname}${target.search}`);
  route.value = resolveRoute();
  if (route.value.name === "suggestions") nextTick(() => suggestionsRef.value?.navigate(path));
  mobileMenuOpen.value = false;
}

function navigate(item) {
  if (!item?.path) return;
  if (interceptSuggestionsAction(() => navigate(item))) return;
  if (item.path.startsWith(APP_PATH)) navigateInternal(item.path);
  else window.location.assign(item.path);
}

function openNewApplication() {
  navigateInternal(`/reward/new/${window.location.search}`);
}

function openApplication(id) {
  navigateInternal(`/reward/applications/${id}/${window.location.search}`);
}

function closeOverlay() {
  editingApplication.value = null;
  navigateInternal(`${APP_PATH}${window.location.search}`, { replace: true });
}

function closeForm() {
  if (route.value.name === "edit") {
    navigateInternal(`/reward/applications/${route.value.id}/${window.location.search}`, { replace: true });
    return;
  }
  closeOverlay();
}

async function editApplication(item) {
  editingApplication.value = item;
  navigateInternal(`/reward/applications/${item.id}/edit/${window.location.search}`);
}

async function ensureEditingApplication() {
  if (route.value.name !== "edit" || editingApplication.value?.id) return;
  try {
    const data = await apiGet(`/api/reward/applications/${route.value.id}`);
    editingApplication.value = data?.item || null;
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "奖励申请加载失败";
  }
}

function handleSaved(result) {
  const payload = result?.item ? result : { item: result, record: null, action: "" };
  const item = payload.item;
  if (!item?.id) {
    actionError.value = "奖励申请保存结果格式错误";
    return;
  }
  refreshKey.value += 1;
  if (payload.action === "resubmit_materials") {
    detailUpdate.value = {
      sequence: ++detailUpdateSequence,
      item,
      record: payload.record || null,
      action: payload.action,
    };
  }
  editingApplication.value = null;
  navigateInternal(`/reward/applications/${item.id}/${window.location.search}`, { replace: true });
}

function handleChanged() {
  refreshKey.value += 1;
}

function handleDetailChanged(item) {
  handleChanged();
  if (item?.administrativeAction) closeOverlay();
}

function redirectToLogin(message = "") {
  clearLoginSession();
  const query = message ? `?error=${encodeURIComponent(message)}` : "";
  window.location.assign(`/auth/${query}`);
}

async function refreshSession() {
  loading.value = true;
  errorMessage.value = "";
  try {
    const cached = loadLoginSession();
    const validated = await validateLoginSession(cached);
    const appSession = await apiGet("/api/reward/session/");
    const nextSession = { ...(cached || {}), ...validated, ...appSession };
    currentIdentity = loginSessionIdentityKey(nextSession);
    session.value = nextSession;
    saveLoginSession(nextSession);
    if (nextSession.canUseApp === true) {
      await ensureEditingApplication();
    } else {
      editingApplication.value = null;
      mobileMenuOpen.value = false;
    }
  } catch (error) {
    if ([401, 403].includes(Number(error?.status || 0))) {
      redirectToLogin(error instanceof Error ? error.message : "登录已失效");
      return;
    }
    errorMessage.value = error instanceof Error ? error.message : "页面加载失败";
  } finally {
    loading.value = false;
  }
}

function toggleMobileMenu() {
  mobileMenuOpen.value = !mobileMenuOpen.value;
}

function handlePopState() {
  const target = window.location.pathname + window.location.search;
  if (route.value.name === "suggestions" && (suggestionsDirty.value || suggestionsBusy.value)) {
    window.history.pushState(window.history.state, "", suggestionsRef.value?.getLocation() || "/reward/suggestions/");
    requestSuggestionsAction(() => navigateInternal(target));
    return;
  }
  route.value = resolveRoute();
  if (route.value.name === "suggestions") nextTick(() => suggestionsRef.value?.navigate(target));
  editingApplication.value = null;
  ensureEditingApplication();
}

onMounted(async () => {
  window.addEventListener("popstate", handlePopState);
  await refreshSession();
  stopKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: () => validateLoginSession(loadLoginSession()),
    onValidated: (validated) => {
      const next = { ...(loadLoginSession() || {}), ...validated };
      if (currentIdentity && loginSessionIdentityKey(next) !== currentIdentity) window.location.reload();
      session.value = { ...(session.value || {}), ...next };
      saveLoginSession(session.value, { broadcast: false });
    },
    onError: (reason) => [401, 403].includes(Number(reason?.status || 0)) && redirectToLogin("登录已失效"),
  });
});
onBeforeUnmount(() => {
  window.removeEventListener("popstate", handlePopState);
  stopKeepAlive?.();
});
</script>

<template>
  <div class="min-h-screen bg-[#eef3f9] text-slate-950">
    <PlatformSidebar v-if="showApplicationChrome" fixed module-title="我要奖励" module-subtitle="奖励申请" :module-icon="Award" :items="sidebarItems" :active-item-id="activeSidebarItemId" @item-click="navigate" />
    <div v-if="showApplicationChrome && mobileMenuOpen" class="app-mobile-sidebar-mask" aria-hidden="true" v-backdrop-dismiss="($event) => { mobileMenuOpen = false }" />
    <div v-if="showApplicationChrome && mobileMenuOpen" class="app-mobile-sidebar-panel" role="dialog" aria-modal="true" aria-label="我要奖励导航"><PlatformSidebar class="app-mobile-sidebar" module-title="我要奖励" module-subtitle="奖励申请" :module-icon="Award" :items="sidebarItems.filter(item => item.id !== 'suggestions')" :active-item-id="activeSidebarItemId" @item-click="navigate" /></div>

    <main class="app-main" :class="{ 'is-full-width': !showApplicationChrome }">
      <div v-if="actionError && canUseApp" class="error-banner mx-4 mt-4" role="alert">{{ actionError }}</div>
      <div v-if="loading" class="status-panel m-4" role="status"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载我要奖励...</div>
      <div v-else-if="errorMessage" class="error-banner m-4" role="alert">{{ errorMessage }}<button type="button" class="ml-3 inline-flex items-center gap-1 underline" @click="refreshSession"><RotateCcw class="h-4 w-4" />重试</button></div>
      <section v-else-if="!canUseApp" class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-slate-900" aria-labelledby="reward-access-denied-title" data-ai-section="reward.permission.denied">
        <div class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm">
          <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
            <Award class="h-6 w-6" aria-hidden="true" />
          </div>
          <h1 id="reward-access-denied-title" class="mt-4 text-base font-semibold text-slate-900">暂无我要奖励访问权限</h1>
          <p class="mt-2 text-sm text-slate-500">请联系我要奖励管理员分配普通用户权限或管理员权限。</p>
        </div>
      </section>
      <section v-else-if="route.name === 'suggestions'" class="platform-suggestions-page"><PlatformSoftwareSuggestions ref="suggestionsRef" app-id="reward" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete" :suspended="suggestionsConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestSuggestionsAction($event)" /></section>
      <section v-else-if="route.name === 'permissions' && !canManageApp" class="permission-empty"><ShieldAlert class="h-6 w-6 text-amber-600" /><h1>暂无管理员权限</h1><p>请联系应用管理员为当前账号分配权限。</p></section>
      <AdminPermissionSettings v-else-if="route.name === 'permissions'" />
      <RewardWorkspace v-else :can-manage="canManageApp" :refresh-key="refreshKey" :preference-owner="preferenceOwner" @create="openNewApplication" @open="openApplication" />
    </main>

    <PlatformUnsavedChangesDialog :open="suggestionsConfirmOpen" @cancel="cancelSuggestionsLeave" @confirm="confirmSuggestionsLeave" />
    <RewardDetailDrawer :open="detailOpen && canUseApp" :application-id="route.id" :include-deleted="includeDeleted" :external-update="detailUpdate" @close="closeOverlay" @edit="editApplication" @changed="handleDetailChanged" />
    <RewardFormDrawer :open="formOpen && canUseApp" :application="route.name === 'edit' ? editingApplication : null" @close="closeForm" @saved="handleSaved" />
  </div>
</template>
