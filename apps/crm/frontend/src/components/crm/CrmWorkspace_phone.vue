<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  BriefcaseBusiness,
  Building2,
  Home,
  MapPinned,
  Settings,
  TrendingUp,
  Users,
  UserX,
} from "@lucide/vue";
import { PlatformTopBar } from "@platform-ui";
import { apiPost } from "@/api";
import { markMobileBackHandled, MOBILE_BACK_REQUEST_EVENT, MOBILE_CLOSE_PAGE_PICKERS_EVENT, MOBILE_HEADER_CONTEXT_EVENT, MOBILE_MENU_EVENT } from "@/router-lite";
import { LOGIN_SESSION_CHANGE_EVENT, hasLoginSessionIdentity, loadLoginSession, logoutLoginSession, saveLoginSession } from "@/session";
import CrmCustomerManagement from "@/components/crm/CrmCustomerManagement_phone.vue";
import CrmPermissionSettings from "@/components/crm/CrmPermissionSettings_phone.vue";
import CrmOpportunityFunnel from "@/components/crm/CrmOpportunityFunnel_phone.vue";
import CrmVisitManagement from "@/components/crm/CrmVisitManagement_phone.vue";
import { loadCurrentCrmPermission } from "@/components/crm/crm-api_phone";

const CRM_PHONE_MENU_EVENT = "mj-program-crm-phone-menu";
const CRM_PHONE_SELECT_PAGE_EVENT = "mj-program-crm-phone-select-page";
const CRM_PHONE_INITIAL_PAGE_STORAGE_KEY = "mj-program-crm-phone-initial-page";
const CRM_WORKSPACE_LEAVE_EVENT = "mj-crm-request-leave";

const baseNavGroups = [
  {
    id: "customers",
    label: "客户管理",
    shortLabel: "客户",
    icon: Users,
    component: CrmCustomerManagement,
    tabs: [
      { id: "crm-customer-list", label: "客户列表" },
      { id: "crm-customer-public", label: "公海客户" },
      { id: "crm-customer-map", label: "客户地图" },
    ],
  },
  {
    id: "visits",
    label: "拜访管理",
    shortLabel: "拜访",
    icon: MapPinned,
    component: CrmVisitManagement,
    tabs: [
      { id: "crm-visit-list", label: "拜访记录" },
      { id: "crm-visit-stats", label: "拜访统计" },
    ],
  },
  {
    id: "opportunities",
    label: "商机管理",
    shortLabel: "商机",
    icon: TrendingUp,
    component: CrmOpportunityFunnel,
    tabs: [
      { id: "crm-opportunity-overview", label: "商机看板" },
      { id: "crm-opportunity-list", label: "商机列表" },
    ],
  },
];

const session = ref(loadLoginSession());
const permissionLoading = ref(true);
const permissionError = ref("");
const crmPermission = ref({
  canAccessCrm: Boolean(session.value?.canAccessCrm || session.value?.canManageCrm),
  canManageCrm: Boolean(session.value?.canManageCrm),
  hasAttendancePermission: Boolean(session.value?.hasAttendancePermission),
  hasOpportunityReadOnlyPermission: Boolean(session.value?.hasOpportunityReadOnlyPermission),
  hasSolutionPermission: Boolean(session.value?.hasSolutionPermission),
  canViewAllOpportunities: Boolean(session.value?.canViewAllOpportunities),
  canViewAllVisits: Boolean(session.value?.canViewAllVisits),
  attendanceOnly: Boolean(session.value?.attendanceOnly || session.value?.crmPermission === "attendance"),
  opportunityReadOnly: Boolean(session.value?.opportunityReadOnly || session.value?.crmPermission === "opportunity"),
  solutionOnly: Boolean(session.value?.solutionOnly || session.value?.crmPermission === "solution"),
  permission: session.value?.crmPermission || "",
});
let pendingCrmPermissionSessionPatch = null;
const initialOpportunityId = new URLSearchParams(window.location.search).get("opportunityId")?.trim() || "";
let initialOpportunityHandled = false;

const settingsNavGroup = {
  id: "settings",
  label: "设置",
  shortLabel: "设置",
  icon: Settings,
  component: CrmPermissionSettings,
  tabs: [
    { id: "crm-sales-org-management", label: "销售组织管理" },
    { id: "crm-permission-settings", label: "权限分配" },
  ],
};

const navGroups = computed(() => {
  if (crmPermission.value.canManageCrm) {
    return [...baseNavGroups, settingsNavGroup];
  }
  const standardPermission = crmPermission.value.permission === "user" || crmPermission.value.permission === "admin";
  if (standardPermission) {
    return baseNavGroups;
  }
  const groups = [];
  if (crmPermission.value.hasAttendancePermission || crmPermission.value.attendanceOnly || crmPermission.value.permission === "attendance") {
    groups.push(baseNavGroups.find((group) => group.id === "visits"));
  }
  if (
    crmPermission.value.hasOpportunityReadOnlyPermission
    || crmPermission.value.opportunityReadOnly
    || crmPermission.value.permission === "opportunity"
    || crmPermission.value.hasSolutionPermission
    || crmPermission.value.solutionOnly
    || crmPermission.value.permission === "solution"
  ) {
    groups.push(baseNavGroups.find((group) => group.id === "opportunities"));
  }
  return groups.filter(Boolean);
});

const activeGroupId = ref(baseNavGroups[0].id);
const activeTabId = ref(baseNavGroups[0].tabs[0].id);
const pagePickerOpen = ref(false);
const topBarCloseKey = ref(0);
const isDingTalkEnvironment = ref(false);
const proxyStopConfirmOpen = ref(false);
const proxyActionRunning = ref(false);
const headerError = ref("");
const proxyCancelButtonRef = ref(null);
const settingsDirty = ref(false);
const activeComponentRef = ref(null);
const discardConfirmOpen = ref(false);
const pendingNavigation = ref(null);
const tabRailRef = ref(null);
const tabDragState = ref({
  active: false,
  dragged: false,
  startX: 0,
  scrollLeft: 0,
});

const activeGroup = computed(() => navGroups.value.find((item) => item.id === activeGroupId.value) || navGroups.value[0] || null);
const headerSettingsItems = computed(() => [
  { id: "organization", label: "组织架构", icon: Building2, path: "/auth/settings/organization" },
  ...((session.value?.canUseSystemAdmin && !session.value?.isProxying)
    ? [{ id: "handover", label: "离职交接", icon: UserX, path: "/auth/settings/handover" }]
    : []),
]);
const mobileHeaderContext = computed(() => ({
  leftTitle: "CRM",
  centerTitle: activeGroup.value?.label || "CRM",
  menuEvent: CRM_PHONE_MENU_EVENT,
}));
const activeTabs = computed(() => activeGroup.value?.tabs || []);
const activeTab = computed(() => activeTabs.value.find((item) => item.id === activeTabId.value) || activeTabs.value[0] || null);
const activeComponent = computed(() => activeTab.value?.component || activeGroup.value?.component || null);
const componentProps = computed(() => {
  return {
    subPage: activeTab.value?.id || "",
    procurementProcessStatus: activeTab.value?.procurementStatus || "",
    crmDepartments: crmPermission.value.crmDepartments || [],
    enabledCrmDepartments: crmPermission.value.enabledCrmDepartments || [],
    crmPermission: crmPermission.value,
    initialOpportunityId: activeGroup.value?.id === "opportunities" ? initialOpportunityId : "",
  };
});
const componentKey = computed(() => `${activeGroup.value?.id || "none"}:${activeTab.value?.id || "none"}`);
const contentClass = computed(() => {
  if (["customers", "visits", "opportunities"].includes(activeGroup.value?.id)) {
    return "overflow-hidden";
  }
  return "overflow-y-auto";
});
const canShowCrm = computed(() => crmPermission.value.canAccessCrm);

function emitHeaderContext() {
  window.dispatchEvent(
    new CustomEvent(MOBILE_HEADER_CONTEXT_EVENT, {
      detail: mobileHeaderContext.value,
    }),
  );
}

function clearHeaderContext() {
  window.dispatchEvent(new CustomEvent(MOBILE_HEADER_CONTEXT_EVENT));
}

function activePageIsDirty() {
  if (activeGroupId.value === "settings" && settingsDirty.value) return true;
  return Boolean(activeComponentRef.value?.hasPendingChanges?.());
}

function handleBeforeUnload(event) {
  if (!activePageIsDirty()) return;
  event.preventDefault();
  event.returnValue = "";
}

function requestNavigation(action) {
  if (!activePageIsDirty()) {
    action();
    return true;
  }
  pendingNavigation.value = action;
  discardConfirmOpen.value = true;
  pagePickerOpen.value = false;
  return true;
}

function handleExternalLeaveRequest(event) {
  const detail = event?.detail;
  if (!detail || typeof detail.action !== "function") return;
  detail.handled = true;
  requestNavigation(detail.action);
}

function continueEditing() {
  pendingNavigation.value = null;
  discardConfirmOpen.value = false;
}

function discardAndClose() {
  const action = pendingNavigation.value;
  pendingNavigation.value = null;
  discardConfirmOpen.value = false;
  settingsDirty.value = false;
  if (typeof action === "function") action();
}

function handleSettingsDirtyChange(dirty) {
  settingsDirty.value = Boolean(dirty);
}

async function handleSettingsSaved() {
  settingsDirty.value = false;
  await refreshCrmPermission({ silent: true });
}

function crmPermissionSessionPatch(data) {
  return {
    crmPermission: data.permission || "",
    canAccessCrm: Boolean(data.canAccessCrm),
    canManageCrm: Boolean(data.canManageCrm),
    hasAttendancePermission: Boolean(data.hasAttendancePermission),
    hasOpportunityReadOnlyPermission: Boolean(data.hasOpportunityReadOnlyPermission),
    hasSolutionPermission: Boolean(data.hasSolutionPermission),
    canViewAllOpportunities: Boolean(data.canViewAllOpportunities),
    canViewAllVisits: Boolean(data.canViewAllVisits),
    canUseSystemAdmin: Boolean(data.canUseSystemAdmin),
    isProxying: Boolean(data.isProxying),
    attendanceOnly: Boolean(data.attendanceOnly),
    opportunityReadOnly: Boolean(data.opportunityReadOnly),
    solutionOnly: Boolean(data.solutionOnly),
  };
}

function saveCrmPermissionToSession(data) {
  const patch = crmPermissionSessionPatch(data);
  const latestSession = loadLoginSession() || {};
  if (!hasLoginSessionIdentity(latestSession)) {
    pendingCrmPermissionSessionPatch = patch;
    session.value = {
      ...(session.value || {}),
      ...patch,
    };
    return;
  }
  pendingCrmPermissionSessionPatch = null;
  const nextSession = {
    ...latestSession,
    ...patch,
  };
  session.value = nextSession;
  saveLoginSession(nextSession, { broadcast: false });
}

function handleLoginSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  if (!nextSession) {
    pendingCrmPermissionSessionPatch = null;
    session.value = null;
    return;
  }
  if (pendingCrmPermissionSessionPatch && hasLoginSessionIdentity(nextSession)) {
    const patch = pendingCrmPermissionSessionPatch;
    pendingCrmPermissionSessionPatch = null;
    const mergedSession = {
      ...nextSession,
      ...patch,
    };
    session.value = mergedSession;
    saveLoginSession(mergedSession, { broadcast: false });
    return;
  }
  session.value = pendingCrmPermissionSessionPatch
    ? { ...nextSession, ...pendingCrmPermissionSessionPatch }
    : nextSession;
}

function selectGroup(group) {
  if (activeGroupId.value === group.id && activeTabId.value === group.tabs[0]?.id) {
    pagePickerOpen.value = false;
    return;
  }
  requestNavigation(() => {
    activeGroupId.value = group.id;
    activeTabId.value = group.tabs[0].id;
    pagePickerOpen.value = false;
  });
}

function applyGroupSelection(groupId, tabId = "", guardDirty = true) {
  const group = navGroups.value.find((item) => item.id === groupId);
  if (!group) {
    return false;
  }
  const nextTabId = group.tabs.some((tab) => tab.id === tabId) ? tabId : group.tabs[0].id;
  if (activeGroupId.value === group.id && activeTabId.value === nextTabId) {
    pagePickerOpen.value = false;
    return true;
  }
  const applySelection = () => {
    activeGroupId.value = group.id;
    activeTabId.value = nextTabId;
    pagePickerOpen.value = false;
  };
  if (guardDirty) {
    requestNavigation(applySelection);
  } else {
    applySelection();
  }
  return true;
}

function consumeInitialPageSelection() {
  let raw = "";
  try {
    raw = window.sessionStorage?.getItem(CRM_PHONE_INITIAL_PAGE_STORAGE_KEY) || "";
    window.sessionStorage?.removeItem(CRM_PHONE_INITIAL_PAGE_STORAGE_KEY);
  } catch {
    raw = "";
  }
  if (!raw) {
    return;
  }
  try {
    const selection = JSON.parse(raw);
    applyGroupSelection(selection?.groupId, selection?.tabId);
  } catch {
    // Ignore invalid stale navigation state.
  }
}

async function openInitialOpportunityDetail() {
  if (!initialOpportunityId || initialOpportunityHandled) return;
  const group = navGroups.value.find((item) => item.id === "opportunities");
  if (!group) return;
  initialOpportunityHandled = true;
  applyGroupSelection(group.id, "crm-opportunity-list", false);
}

function handleExternalPageSelection(event) {
  applyGroupSelection(event?.detail?.groupId, event?.detail?.tabId);
}

function selectTab(tab) {
  if (tabDragState.value.dragged) {
    tabDragState.value.dragged = false;
    return;
  }
  if (activeTabId.value === tab.id) return;
  requestNavigation(() => {
    activeTabId.value = tab.id;
  });
}

function openMobileMenu() {
  pagePickerOpen.value = !pagePickerOpen.value;
  if (pagePickerOpen.value) topBarCloseKey.value += 1;
}

function closePagePicker() {
  pagePickerOpen.value = false;
}

function goHome() {
  requestNavigation(() => window.location.assign("/"));
}

function navigateFromHeader(item) {
  if (item?.path) requestNavigation(() => window.location.assign(item.path));
}

function logout() {
  requestNavigation(async () => {
    try {
      await logoutLoginSession();
      window.location.assign("/auth/");
    } catch (error) {
      headerError.value = error instanceof Error ? error.message : "退出失败，请重试";
    }
  });
}

function closeStopProxyConfirm() {
  if (proxyActionRunning.value) return;
  proxyStopConfirmOpen.value = false;
}

function stopProxy() {
  closeStopProxyConfirm();
  requestNavigation(async () => {
    proxyActionRunning.value = true;
    headerError.value = "";
    try {
      const data = await apiPost("/api/auth/proxy/stop");
      saveLoginSession({ ...(loadLoginSession() || {}), ...data });
      window.location.reload();
    } catch (error) {
      headerError.value = error instanceof Error ? error.message : "退出代理失败，请重试";
    } finally {
      proxyActionRunning.value = false;
    }
  });
}

watch(proxyStopConfirmOpen, async (open) => {
  if (open) {
    pagePickerOpen.value = false;
    await nextTick();
    proxyCancelButtonRef.value?.focus();
  } else {
    await nextTick();
    document.querySelector(".platform-topbar-profile-button")?.focus();
  }
});

function handleMobileBackRequest(event) {
  if (proxyStopConfirmOpen.value) {
    closeStopProxyConfirm();
    markMobileBackHandled(event);
    return;
  }
  if (!pagePickerOpen.value) {
    return;
  }
  pagePickerOpen.value = false;
  markMobileBackHandled(event);
}

function startTabDrag(event) {
  const rail = tabRailRef.value;
  if (!rail) {
    return;
  }
  tabDragState.value = {
    active: true,
    dragged: false,
    startX: event.pageX,
    scrollLeft: rail.scrollLeft,
  };
}

function moveTabDrag(event) {
  const rail = tabRailRef.value;
  if (!rail || !tabDragState.value.active) {
    return;
  }
  const walk = (event.pageX - tabDragState.value.startX) * 1.15;
  if (Math.abs(walk) > 5) {
    tabDragState.value.dragged = true;
  }
  rail.scrollLeft = tabDragState.value.scrollLeft - walk;
}

function endTabDrag() {
  tabDragState.value.active = false;
  window.setTimeout(() => {
    tabDragState.value.dragged = false;
  }, 0);
}

async function refreshCrmPermission({ silent = false } = {}) {
  if (!silent) permissionLoading.value = true;
  permissionError.value = "";
  try {
    const data = await loadCurrentCrmPermission();
    crmPermission.value = data;
    saveCrmPermissionToSession(data);
    if (!navGroups.value.some((group) => group.id === activeGroupId.value)) {
      const fallbackGroup = navGroups.value[0];
      activeGroupId.value = fallbackGroup?.id || "";
      activeTabId.value = fallbackGroup?.tabs?.[0]?.id || "";
    }
    consumeInitialPageSelection();
    if (data.canAccessCrm) {
      await openInitialOpportunityDetail();
    }
  } catch (error) {
    permissionError.value = error instanceof Error ? error.message : "CRM权限校验失败";
    if (!silent) {
      crmPermission.value = {
        canAccessCrm: false,
        canManageCrm: false,
        permission: "",
      };
    }
  } finally {
    if (!silent) permissionLoading.value = false;
  }
}

onMounted(() => {
  const platform = window.dd?.env?.platform || window.DingTalkPC?.env?.platform;
  isDingTalkEnvironment.value = /dingtalk/i.test(navigator.userAgent || "")
    || Boolean(platform && platform !== "notInDingTalk");
  window.addEventListener(MOBILE_MENU_EVENT, openMobileMenu);
  window.addEventListener(CRM_PHONE_MENU_EVENT, openMobileMenu);
  window.addEventListener(MOBILE_CLOSE_PAGE_PICKERS_EVENT, closePagePicker);
  window.addEventListener(CRM_PHONE_SELECT_PAGE_EVENT, handleExternalPageSelection);
  window.addEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest);
  window.addEventListener(CRM_WORKSPACE_LEAVE_EVENT, handleExternalLeaveRequest);
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
  emitHeaderContext();
  refreshCrmPermission();
});

watch(activeGroup, () => {
  emitHeaderContext();
});

onBeforeUnmount(() => {
  window.removeEventListener(MOBILE_MENU_EVENT, openMobileMenu);
  window.removeEventListener(CRM_PHONE_MENU_EVENT, openMobileMenu);
  window.removeEventListener(MOBILE_CLOSE_PAGE_PICKERS_EVENT, closePagePicker);
  window.removeEventListener(CRM_PHONE_SELECT_PAGE_EVENT, handleExternalPageSelection);
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, handleMobileBackRequest);
  window.removeEventListener(CRM_WORKSPACE_LEAVE_EVENT, handleExternalLeaveRequest);
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
  clearHeaderContext();
});
</script>

<template>
  <PlatformTopBar
    :session="session"
    :setting-items="headerSettingsItems"
    :mobile-context="mobileHeaderContext"
    :show-feedback-action="false"
    :show-logout-action="!isDingTalkEnvironment"
    :proxy-stopping="proxyActionRunning"
    :close-key="topBarCloseKey"
    @toggle-menu="openMobileMenu"
    @center-click="openMobileMenu"
    @navigate="navigateFromHeader"
    @logout="logout"
    @stop-proxy="proxyStopConfirmOpen = true"
    @profile-open-change="$event && closePagePicker()"
  />

  <div v-if="headerError" class="border-b border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700" role="alert">
    {{ headerError }}
  </div>

  <div v-if="permissionLoading" class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-sm text-slate-500">
    正在校验CRM权限...
  </div>

  <div v-else-if="!canShowCrm" class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-slate-900">
    <div class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm">
      <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
        <BriefcaseBusiness class="h-6 w-6" />
      </div>
      <h2 class="mt-4 text-base font-semibold text-slate-900">暂无CRM访问权限</h2>
      <p class="mt-2 text-sm text-slate-500">{{ permissionError || "请联系CRM管理员分配普通权限或管理员权限。" }}</p>
    </div>
  </div>

  <div v-else-if="!activeGroup" class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-slate-900">
    <div class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm">
      <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
        <BriefcaseBusiness class="h-6 w-6" />
      </div>
      <h2 class="mt-4 text-base font-semibold text-slate-900">暂无手机端可用页面</h2>
    </div>
  </div>

  <div v-else class="flex min-h-0 flex-1 flex-col overflow-hidden bg-slate-100 text-slate-900">
    <div
      v-if="pagePickerOpen"
      class="crm-phone-page-mask"
      v-backdrop-dismiss="() => { pagePickerOpen = false }"
    />
    <div
      v-if="pagePickerOpen"
      class="crm-phone-menu-panel crm-phone-page-picker fixed inset-x-0 z-[60] max-h-[58vh] px-2.5 py-2"
    >
      <div class="crm-phone-picker-list">
        <button type="button" class="crm-phone-picker-option" @click="goHome">
          <span class="crm-phone-picker-icon"><Home class="h-4 w-4" aria-hidden="true" /></span>
          <span class="crm-phone-picker-copy"><span class="crm-phone-picker-label">首页</span></span>
        </button>
        <button
          v-for="group in navGroups"
          :key="group.id"
          type="button"
          class="crm-phone-picker-option"
          :class="activeGroupId === group.id ? 'crm-phone-picker-option-active' : ''"
          @click="selectGroup(group)"
        >
          <span class="crm-phone-picker-icon">
            <component :is="group.icon" class="h-4 w-4" />
          </span>
          <span class="crm-phone-picker-copy">
            <span class="crm-phone-picker-label">{{ group.label }}</span>
            <span v-if="group.tabs.length > 1" class="crm-phone-picker-meta">{{ group.tabs.length }} 个页面</span>
          </span>
          <span v-if="activeGroupId === group.id" class="crm-phone-picker-state">当前</span>
        </button>
      </div>
    </div>

    <div v-if="activeTabs.length > 1" class="crm-phone-tab-wrap shrink-0">
      <div
        ref="tabRailRef"
        class="crm-phone-tab-rail flex cursor-grab gap-2 overflow-x-auto active:cursor-grabbing"
        @mousedown="startTabDrag"
        @mousemove="moveTabDrag"
        @mouseup="endTabDrag"
        @mouseleave="endTabDrag"
      >
        <button
          v-for="tab in activeTabs"
          :key="tab.id"
          type="button"
          class="crm-phone-tab-button"
          :class="activeTabId === tab.id ? 'crm-phone-tab-button-active' : 'crm-phone-tab-button-idle'"
          @click="selectTab(tab)"
        >
          {{ tab.label }}
        </button>
      </div>
    </div>

    <section class="min-h-0 flex-1" :class="contentClass">
      <component
        ref="activeComponentRef"
        :is="activeComponent"
        :key="componentKey"
        v-bind="componentProps"
        @dirty-change="handleSettingsDirtyChange"
        @saved="handleSettingsSaved"
      />
    </section>

    <div
      v-if="discardConfirmOpen"
      class="fixed inset-0 z-[2147483646] flex items-center justify-center bg-slate-950/40 p-4"
      v-backdrop-dismiss="continueEditing"
    >
      <div class="w-[360px] max-w-[calc(100vw-32px)] rounded-md border border-slate-200 bg-white shadow-xl" @click.stop>
        <div class="border-b border-slate-100 px-4 py-4">
          <div class="text-base font-semibold text-slate-900">是否放弃修改</div>
          <div class="mt-1 text-sm leading-6 text-slate-500">当前页面的修改尚未保存，离开后本次修改不会保留。</div>
        </div>
        <div class="flex justify-end gap-2 px-4 py-3">
          <button
            type="button"
            class="inline-flex h-9 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700"
            @click="continueEditing"
          >
            继续编辑
          </button>
          <button
            type="button"
            class="inline-flex h-9 items-center rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700"
            @click="discardAndClose"
          >
            确认放弃
          </button>
        </div>
      </div>
    </div>

  </div>

  <div
    v-if="proxyStopConfirmOpen"
    class="fixed inset-0 z-[220] flex items-center justify-center bg-slate-950/40 p-4"
    role="dialog"
    aria-modal="true"
    aria-labelledby="crm-phone-stop-proxy-title"
    v-backdrop-dismiss="closeStopProxyConfirm"
    @keydown.esc.stop="closeStopProxyConfirm"
  >
    <div class="w-[360px] max-w-full rounded-lg border border-slate-200 bg-white shadow-xl" @click.stop>
      <div class="border-b border-slate-100 px-4 py-4">
        <h2 id="crm-phone-stop-proxy-title" class="text-base font-semibold">退出代理</h2>
        <p class="mt-1 text-sm text-slate-500">返回原账号继续操作？</p>
      </div>
      <div class="flex justify-end gap-2 px-4 py-3">
        <button ref="proxyCancelButtonRef" type="button" class="h-10 rounded-md border border-slate-200 px-4 text-sm" :disabled="proxyActionRunning" @click="closeStopProxyConfirm">取消</button>
        <button type="button" class="h-10 rounded-md bg-blue-600 px-4 text-sm text-white" :disabled="proxyActionRunning" @click="stopProxy">确认退出</button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.crm-phone-menu-panel {
  border: 1px solid rgba(226, 232, 240, 0.92);
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
  box-shadow: 0 18px 38px rgba(15, 23, 42, 0.16);
  backdrop-filter: none;
}

.crm-phone-page-picker {
  display: flex;
  flex-direction: column;
  top: calc(env(safe-area-inset-top) + 46px);
  border-left: 0;
  border-right: 0;
  border-top: 1px solid rgba(226, 232, 240, 0.95);
  border-bottom: 1px solid rgba(226, 232, 240, 0.95);
  border-radius: 0;
  box-shadow: 0 18px 36px rgba(15, 23, 42, 0.16);
}

.crm-phone-page-mask {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  top: calc(env(safe-area-inset-top) + 46px);
  z-index: 50;
  background: rgba(2, 6, 23, 0.7);
}

.crm-phone-picker-list {
  display: grid;
  min-height: 0;
  overflow-y: auto;
  gap: 0.16rem;
  padding-bottom: 0.32rem;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.crm-phone-picker-list::-webkit-scrollbar {
  display: none;
}

.crm-phone-picker-option {
  display: grid;
  min-height: 2.72rem;
  width: 100%;
  grid-template-columns: 1.82rem minmax(0, 1fr) auto;
  align-items: center;
  gap: 0.56rem;
  border-radius: 8px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  background: rgba(255, 255, 255, 0.96);
  padding: 0.42rem 0.6rem;
  text-align: left;
  box-shadow: 0 5px 12px rgba(148, 163, 184, 0.08);
  transition:
    border-color 160ms ease,
    background 160ms ease,
    box-shadow 160ms ease;
}

.crm-phone-picker-option-active {
  border-color: rgba(37, 99, 235, 0.28);
  background: linear-gradient(180deg, #eff6ff 0%, #ffffff 100%);
  box-shadow: 0 6px 14px rgba(37, 99, 235, 0.1);
}

.crm-phone-picker-icon {
  display: inline-flex;
  height: 1.82rem;
  width: 1.82rem;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  background: #f1f5f9;
  color: #475569;
}

.crm-phone-picker-option-active .crm-phone-picker-icon {
  background: #dbeafe;
  color: #1d4ed8;
}

.crm-phone-picker-copy {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
}

.crm-phone-picker-label {
  min-width: 0;
  overflow: hidden;
  color: #0f172a;
  font-size: 0.84rem;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-phone-picker-meta {
  color: #64748b;
  font-size: 0.68rem;
  line-height: 0.95rem;
}

.crm-phone-picker-state {
  border-radius: 999px;
  background: #2563eb;
  padding: 0.14rem 0.48rem;
  color: #ffffff;
  font-size: 0.66rem;
  line-height: 1rem;
  font-weight: 700;
}

.crm-phone-tab-rail {
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
  width: 100%;
  border-radius: 0;
  border: 0;
  background: #ffffff;
  padding: 0.28rem 0.75rem;
  box-shadow: none;
}

.crm-phone-tab-rail::-webkit-scrollbar {
  display: none;
}

.crm-phone-tab-wrap {
  position: relative;
  z-index: 30;
  border-bottom: 1px solid rgba(148, 163, 184, 0.24);
  background: #ffffff;
  box-shadow: inset 0 -1px 0 rgba(255, 255, 255, 0.72);
}

.crm-phone-tab-button {
  min-height: 1.58rem;
  flex-shrink: 0;
  border-radius: 5px;
  padding: 0 0.72rem;
  font-size: 0.76rem;
  font-weight: 600;
  transition: all 0.18s ease;
}

.crm-phone-tab-button-active {
  background: linear-gradient(135deg, #0284c7 0%, #2563eb 100%);
  color: #ffffff;
  box-shadow: 0 6px 14px rgba(37, 99, 235, 0.18);
}

.crm-phone-tab-button-idle {
  background: rgba(248, 250, 252, 0.96);
  color: rgb(71 85 105);
}
</style>
