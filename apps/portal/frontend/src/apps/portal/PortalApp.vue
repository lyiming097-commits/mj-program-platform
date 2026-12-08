<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Archive,
  ArrowUpRight,
  Award,
  Bell,
  Briefcase,
  BriefcaseBusiness,
  Building2,
  ClipboardCheck,
  ClipboardList,
  HandHelping,
  Home,
  Image,
  LayoutGrid,
  ListTodo,
  Megaphone,
  MessageSquareWarning,
  PanelsTopLeft,
  Radar,
  ReceiptText,
  ShieldCheck,
  ShoppingCart,
  Store,
  Wallet,
  Warehouse,
  Workflow,
  Wrench,
  X,
} from "@lucide/vue";
import { loginSessionIdentityKey, PLATFORM_FEEDBACK_CREATED_EVENT, PlatformNotificationReminder, PlatformSidebar, PlatformTopBar, startSessionKeepAlive } from "@platform-ui";
import { apiGet, apiPost } from "@/api";
import NotificationAttachmentPreview from "./NotificationAttachmentPreview.vue";
import PortalApprovalPanel from "./PortalApprovalPanel.vue";
import PortalApprovalRecordDrawer from "./PortalApprovalRecordDrawer.vue";
import PortalApprovalLauncher from "./PortalApprovalLauncher.vue";
import { approvalEntry, usePortalApprovals } from "./usePortalApprovals";
import { createTaskLocationBridge } from "./task-location-bridge.js";
import { clearPendingNotification, readNotificationTarget } from "./notification-entry.js";
import {
  LOGIN_SESSION_CHANGE_EVENT,
  clearLoginSession,
  loadLoginSession,
  logoutLoginSession,
  saveLoginSession,
  validateLoginSession,
} from "@/session";

const session = ref(loadLoginSession());
const loading = ref(true);
const error = ref("");
const platformSession = ref(null);
const portalModules = ref([]);
const proxyStopping = ref(false);
const activeCategoryId = ref("product-management");
const openTabIds = ref([]);
const openTabOrder = ref([]);
const tabOpenedAt = ref({});
const tabLastUsedAt = ref({});
const activeTabId = ref("home");
const approvalRecordPath = ref('');
const approvalRecordDrawer = ref(null);
const APPROVAL_EDITOR_TAB_ID = "form-designer-editor";
const approvalEditorState = ref({ open: false, active: false, busy: false });
const selectedWorkspaceTabId = computed(() => activeTabId.value === 'form-designer' && approvalEditorState.value.open && approvalEditorState.value.active
  ? APPROVAL_EDITOR_TAB_ID : activeTabId.value);
watch(() => openTabIds.value.includes('form-designer'), open => {
  if (!open) approvalEditorState.value = { open: false, active: false, busy: false };
});
const loadedFrames = ref({});
const appFrameEntryPaths = ref({});
const feedbackEntryPath = ref("");
const feedbackDetailItemId = ref("");
let pendingFeedbackPath = "";
let pendingSuggestionNavigation = null;
const suggestionContexts = ref({});
const pendingCloseTabId = ref("");
const pendingReplacementTabId = ref("");
const closeCancelButton = ref(null);
const tabMenu = ref(null);
const tabMenuCloseButton = ref(null);
const draggingTabId = ref("");
const dropTargetId = ref("");
const dropAfter = ref(false);
const isMobileViewport = window.matchMedia("(max-width: 767px)").matches;
const approvalAvailable = computed(() => portalModules.value.some(item => item.id === 'form-designer' && sameOriginPath(item.path)));
const approvals = usePortalApprovals({
  active: computed(() => !loading.value && !error.value && activeTabId.value === 'home'),
  available: approvalAvailable,
  identity: computed(() => loginSessionIdentityKey(session.value)),
});
const BUNDLE_CHECK_QUERY = "__portal_bundle_check";
const TAB_QUERY_PARAM = "app";
const FEEDBACK_ITEM_QUERY_PARAM = "itemId";
const notificationTargetId = ref(isMobileViewport ? "" : readNotificationTarget());

function finishNotificationTarget(id) {
  if (notificationTargetId.value !== id) return;
  notificationTargetId.value = "";
  clearPendingNotification();
  const url = new URL(window.location.href);
  url.searchParams.delete("noticeId");
  window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
}
const ADMIN_WORKSPACE_ID = "auth-settings";
const ADMIN_SETTINGS_PATH = "/auth/settings/organization";
const TEMPLATE_WORKSPACE_ID = "starter-app";
const templateWorkspaceAllowed = ref(false);
const TAB_STORAGE_KEY = "mj_portal_workspace_tabs";
const MAX_APP_TABS = 6;
let currentIdentityKey = loginSessionIdentityKey(session.value);
let stopSessionKeepAlive = null;
let bundleCheckPromise = null;
let bundleReloading = false;
let closeReturnFocus = null;
let pendingCloseAction = null;
let pendingCloseCancel = null;
let tabMenuTrigger = null;
let tabPointer = null;
let suppressTabClickId = "";
let tabUsageTimer = null;
const TAB_MOVE_THRESHOLD = 8;

const MODULE_ICONS = Object.freeze({
  Archive,
  Award,
  Bell,
  Briefcase,
  BriefcaseBusiness,
  Building2,
  ClipboardCheck,
  ClipboardList,
  HandHelping,
  Image,
  LayoutGrid,
  ListTodo,
  Megaphone,
  MessageSquareWarning,
  PanelsTopLeft,
  Radar,
  ReceiptText,
  ShieldCheck,
  ShoppingCart,
  Store,
  Warehouse,
  Workflow,
  Wrench,
});

const MODULE_DISPLAY_NAMES = Object.freeze({
  crm: "CRM管理",
  "dev-management": "开发管理",
  competitive: "竞品调查",
  "after-sales-2": "迈杰服务",
  "production-order-new": "商务管理系统",
  "procurement-management": "采购订单管理",
  "maijie-expense": "财务报销",
  "warehouse-management": "库存状况管理",
  "form-designer": "审批中心",
});

const SIDEBAR_OWNER_SURNAMES = Object.freeze({
  crm: "江",
  "cable-mall": "江",
  "maijie-mall": "苏",
  "product-archive": "江",
  competitive: "陈",
  "procurement-intelligence": "江",
  "dev-management": "朱",
  "production-order-new": "江",
  "maijie-expense": "刘",
  "task-management": "江",
  "starter-app": "江",
  "prototype-management": "江",
  feedback: "江",
  help: "朱",
  reward: "朱",
});

const APPLICATION_CATEGORY_DEFINITIONS = Object.freeze([
  {
    id: "product-management",
    label: isMobileViewport ? "产品管理" : "产研管理",
    moduleIds: ["dev-management", "product-archive", "competitive"],
  },
  {
    id: "sales-management",
    label: "销售管理",
    moduleIds: ["maijie-mall", "cable-mall", "crm", "after-sales-2", "procurement-intelligence"],
  },
  {
    id: "order-management",
    label: "订单管理",
    moduleIds: ["production-order-new", "procurement-management", "production-scheduling", "warehouse-management"],
    placeholders: [
      { id: "sales-order-management", label: "销售订单管理（未开发）", icon: ClipboardList },
    ],
  },
  {
    id: "finance-management",
    label: "财务管理",
    moduleIds: ["maijie-expense"],
    desktopOnly: true,
    placeholders: [
      { id: "finance-management", label: "财务管理（未开发）", icon: Wallet },
    ],
  },
  {
    id: "internal-management",
    label: "内部管理",
    moduleIds: ["task-management", "starter-app", "feedback", "help", "reward", "form-designer"],
  },
]);

const isProxying = computed(() => Boolean(session.value?.isProxying));
const showLogoutAction = computed(() => !isDingTalkEnvironment());

const settingItems = [{ id: "organization", label: "组织架构", path: ADMIN_SETTINGS_PATH, icon: Building2 }];

function resolveModuleIcon(iconName) {
  return MODULE_ICONS[String(iconName || "").trim()] || PanelsTopLeft;
}

function resolveModuleStatusLabel(status) {
  if (status === "planned") return "规划中";
  if (status === "disabled") return "停用标记";
  return "";
}

function sameOriginPath(path) {
  if (!path) return "";
  try {
    const url = new URL(path, window.location.origin);
    return url.origin === window.location.origin ? `${url.pathname}${url.search}${url.hash}` : "";
  } catch {
    return "";
  }
}

const subsystemItems = computed(() => portalModules.value.filter(item => item.id !== "after-sales"
  && (!isMobileViewport || item.id !== "warehouse-management")
  && item.id !== "approval-center"
  && (item.id !== "production-scheduling" || session.value?.canUseSystemAdmin === true)).map((item) => {
  const path = sameOriginPath(item.path);
  const entry = item.id === "form-designer" && approvalAvailable.value ? approvalEntry('workspace') : path;
  return {
    ...item,
    label: MODULE_DISPLAY_NAMES[item.id] || item.label,
    icon: resolveModuleIcon(item.icon),
    statusLabel: resolveModuleStatusLabel(item.status),
    disabled: !path,
    // Approval links stay in the current authenticated WebView on mobile too.
    ...(item.id === "form-designer" ? { href: entry } : moduleNavigation(entry)),
  };
}));

const workspaceItems = computed(() => [
  ...subsystemItems.value,
  { id: ADMIN_WORKSPACE_ID, label: "后台管理", href: ADMIN_SETTINGS_PATH, disabled: false },
  ...(!isMobileViewport && templateWorkspaceAllowed.value && !subsystemItems.value.some(item => item.id === TEMPLATE_WORKSPACE_ID)
    ? [{ id: TEMPLATE_WORKSPACE_ID, label: "应用模板", href: "/starter-app/", icon: PanelsTopLeft, disabled: false }] : []),
]);
const openTabItems = computed(() => openTabIds.value
  .map((id) => workspaceItems.value.find((item) => item.id === id && !item.disabled))
  .filter(Boolean));
const pendingCloseTab = computed(() => openTabItems.value.find((item) => item.id === pendingCloseTabId.value));

const applicationCategories = computed(() => {
  const modulesById = new Map(subsystemItems.value.map((item) => [item.id, item]));
  const assignedIds = new Set();

  const definitions = APPLICATION_CATEGORY_DEFINITIONS.filter((category) => !category.desktopOnly || !isMobileViewport);
  const categories = definitions.map((category) => {
    const apps = category.moduleIds
      .map((moduleId) => modulesById.get(moduleId))
      .filter(Boolean);
    apps.forEach((item) => assignedIds.add(item.id));
    if (!isMobileViewport) {
      apps.push(...(category.placeholders || []).map((item) => ({ ...item, disabled: true, isPlaceholder: true })));
    }
    return { ...category, apps };
  });

  const unassignedApps = subsystemItems.value.filter((item) => !assignedIds.has(item.id));
  if (!isMobileViewport) {
    categories.find((category) => category.id === "product-management").apps.push(...unassignedApps);
  } else if (unassignedApps.length) {
    categories.push({
      id: "unassigned",
      label: "其他应用",
      moduleIds: unassignedApps.map((item) => item.id),
      apps: unassignedApps,
    });
  }

  return categories;
});

const activeCategory = computed(() => (
  applicationCategories.value.find((category) => category.id === activeCategoryId.value)
  || applicationCategories.value[0]
  || null
));

const navItems = computed(() => subsystemItems.value);
const sidebarItems = computed(() => navItems.value.map((item) => {
  const surname = SIDEBAR_OWNER_SURNAMES[item.id];
  return surname ? { ...item, label: `${item.label}（${surname}）` } : item;
}));
const sidebarSections = computed(() => {
  const itemsById = new Map(sidebarItems.value.map((item) => [item.id, item]));
  return applicationCategories.value.map((category) => ({
    id: category.id,
    label: category.label,
    items: category.apps.map((item) => itemsById.get(item.id) || item),
  }));
});

function go(path) {
  if (!path) return;
  window.location.assign(path);
}

function navigateFromTopBar(item) {
  if (item?.id === "organization" && !isMobileViewport) {
    activateTab(ADMIN_WORKSPACE_ID);
    return;
  }
  go(item?.path);
}

function isMobileDingTalk() {
  const platform = String(window.dd?.env?.platform || window.DingTalkPC?.env?.platform || "").toLowerCase();
  if (platform === "pc" || platform === "notindingtalk") return false;
  return ["ios", "android"].includes(platform)
    || (/dingtalk/i.test(navigator.userAgent || "") && /android|iphone|ipad|ipod|mobile|harmonyos/i.test(navigator.userAgent || ""));
}

function moduleNavigation(path) {
  if (!path) return {};
  if (!isMobileViewport) return { href: path };
  if (!isMobileDingTalk()) return { href: path, target: "_blank" };
  const link = new URL("https://applink.dingtalk.com/page/link");
  link.searchParams.set("url", new URL(path, window.location.origin).href);
  link.searchParams.set("target", "fullScreen");
  return { href: link.href };
}

function normalizeFeedbackItemId(value) {
  const text = String(value || "");
  const id = Number(text);
  return /^[1-9]\d*$/.test(text) && Number.isSafeInteger(id) ? String(id) : "";
}

function feedbackDetailPath(itemId) {
  return `/feedback/items/${itemId}/?scope=all`;
}

function navigateMobileDeepLink(id, itemId = "") {
  const item = subsystemItems.value.find((module) => module.id === id && !module.disabled);
  if (!item) return false;
  window.location.replace(id === "feedback" && itemId ? moduleNavigation(feedbackDetailPath(itemId)).href : item.href);
  return true;
}

function saveWorkspaceTabs() {
  try {
    window.sessionStorage.setItem(TAB_STORAGE_KEY, JSON.stringify({
      identity: loginSessionIdentityKey(session.value),
      ids: openTabIds.value,
      openedOrder: openTabOrder.value,
      openedAt: tabOpenedAt.value,
      lastUsedAt: tabLastUsedAt.value,
    }));
  } catch {
    // Private browsing may disallow session storage; tabs still work until reload.
  }
}

function updateTabUrl(id, method = "pushState") {
  const url = new URL(window.location.href);
  if (id !== "home") {
    url.searchParams.delete("noticeId");
    notificationTargetId.value = "";
  }
  if (id === "home") url.searchParams.delete(TAB_QUERY_PARAM);
  else url.searchParams.set(TAB_QUERY_PARAM, id);
  url.searchParams.delete(FEEDBACK_ITEM_QUERY_PARAM);
  if (id === "feedback" && feedbackDetailItemId.value) url.searchParams.set(FEEDBACK_ITEM_QUERY_PARAM, feedbackDetailItemId.value);
  const next = `${url.pathname}${url.search}${url.hash}`;
  if (next !== `${window.location.pathname}${window.location.search}${window.location.hash}`) {
    window.history[method](window.history.state, "", next);
  }
}

function updateTabUsage() {
  const id = activeTabId.value;
  if (id !== "home" && openTabIds.value.includes(id)) {
    tabLastUsedAt.value = { ...tabLastUsedAt.value, [id]: Date.now() };
  }
}

function stopTabUsage({ record = false } = {}) {
  if (tabUsageTimer !== null) window.clearInterval(tabUsageTimer);
  tabUsageTimer = null;
  if (record && activeTabId.value !== "home" && openTabIds.value.includes(activeTabId.value)) {
    updateTabUsage();
    saveWorkspaceTabs();
  }
}

function startTabUsage() {
  stopTabUsage();
  if (isMobileViewport || document.hidden || activeTabId.value === "home") return;
  updateTabUsage();
  tabUsageTimer = window.setInterval(() => {
    if (document.hidden) return;
    updateTabUsage();
    saveWorkspaceTabs();
  }, 1000);
}

function handleTabVisibilityChange() {
  if (document.hidden) stopTabUsage({ record: true });
  else {
    startTabUsage();
    saveWorkspaceTabs();
    handlePortalResume();
  }
}

function handleTabPageHide() {
  stopTabUsage({ record: !document.hidden });
}

function activateTab(id, { history = "pushState", initialPath = "", activation = null } = {}) {
  if (activation && !activation.isActive()) return;
  if (id !== "home") {
    const item = workspaceItems.value.find((module) => module.id === id && !module.disabled);
    if (!item) return;
    if (!openTabIds.value.includes(id)) {
      if (openTabIds.value.length >= MAX_APP_TABS) {
        const oldestId = openTabOrder.value[0];
        const afterClose = () => {
          if (!activation || activation.isActive()) replaceTab(oldestId, id, history, initialPath);
        };
        if (activation) activation.pendingAction = afterClose;
        requestCloseTab(oldestId, document.getElementById(`portal-tab-${activeTabId.value}`), {
          replacementId: id,
          afterClose,
          onCancel: activation?.cancel,
        });
        return;
      }
      openTabIds.value = [...openTabIds.value, id];
      openTabOrder.value = [...openTabOrder.value, id];
      tabOpenedAt.value = { ...tabOpenedAt.value, [id]: Date.now() };
    }
    if (initialPath) appFrameEntryPaths.value = { ...appFrameEntryPaths.value, [id]: initialPath };
  }
  if (activeTabId.value !== id) {
    stopTabUsage({ record: !document.hidden });
    activeTabId.value = id;
    startTabUsage();
  }
  saveWorkspaceTabs();
  if (history) updateTabUrl(id, history);
  nextTick(() => document.getElementById(`portal-tab-${id}`)?.scrollIntoView({ block: "nearest", inline: "nearest" }));
}

function replaceTab(oldId, newId, history, initialPath = "") {
  if (!openTabIds.value.includes(oldId) || openTabIds.value.includes(newId)) return;
  closeTabMenu();
  stopTabUsage({ record: !document.hidden });
  openTabIds.value = openTabIds.value.map((id) => id === oldId ? newId : id);
  openTabOrder.value = [...openTabOrder.value.filter((id) => id !== oldId), newId];
  const openedAt = { ...tabOpenedAt.value };
  delete openedAt[oldId];
  openedAt[newId] = Date.now();
  tabOpenedAt.value = openedAt;
  const lastUsedAt = { ...tabLastUsedAt.value };
  delete lastUsedAt[oldId];
  tabLastUsedAt.value = lastUsedAt;
  delete loadedFrames.value[oldId];
  const entryPaths = { ...appFrameEntryPaths.value };
  delete entryPaths[oldId];
  if (initialPath) entryPaths[newId] = initialPath;
  appFrameEntryPaths.value = entryPaths;
  activeTabId.value = newId;
  startTabUsage();
  saveWorkspaceTabs();
  if (history) updateTabUrl(newId, history);
  nextTick(() => document.getElementById(`portal-tab-${newId}`)?.scrollIntoView({ block: "nearest", inline: "nearest" }));
}

function formatTabLastUsedTime(id) {
  const lastUsedAt = tabLastUsedAt.value[id];
  if (!Number.isFinite(lastUsedAt)) return "最近使用时间未记录";
  return `最近使用 ${new Intl.DateTimeFormat("zh-CN", { dateStyle: "short", timeStyle: "medium", hour12: false }).format(lastUsedAt)}`;
}

function canonicalServiceTab(id) {
  if (id === "approval-center") return "form-designer";
  return id === "after-sales" ? "after-sales-2" : id;
}

function restoreWorkspaceTabs() {
  const params = new URL(window.location.href).searchParams;
  const requested = notificationTargetId.value ? "home" : canonicalServiceTab(params.get(TAB_QUERY_PARAM));
  const itemId = requested === "feedback" ? normalizeFeedbackItemId(params.get(FEEDBACK_ITEM_QUERY_PARAM)) : "";
  if (isMobileViewport) {
    if (!navigateMobileDeepLink(requested, itemId) && requested) updateTabUrl("home", "replaceState");
    return;
  }
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(TAB_STORAGE_KEY) || "null");
    if (saved?.identity === loginSessionIdentityKey(session.value) && Array.isArray(saved.ids)) {
      const validIds = [...new Set(saved.ids.map(canonicalServiceTab).filter((id) => workspaceItems.value.some((item) => item.id === id && !item.disabled)))];
      const openedOrder = Array.isArray(saved.openedOrder) ? saved.openedOrder.map(canonicalServiceTab).filter((id) => validIds.includes(id)) : [];
      const chronologicalIds = [...new Set([...openedOrder, ...validIds])];
      const retainedIds = new Set(chronologicalIds.slice(-MAX_APP_TABS));
      openTabIds.value = validIds.filter((id) => retainedIds.has(id));
      openTabOrder.value = chronologicalIds.filter((id) => retainedIds.has(id));
      const savedTimes = saved.openedAt && typeof saved.openedAt === "object" && !Array.isArray(saved.openedAt) ? saved.openedAt : {};
      tabOpenedAt.value = Object.fromEntries(openTabOrder.value
        .filter((id) => Number.isFinite(savedTimes[id]) && savedTimes[id] > 0)
        .map((id) => [id, savedTimes[id]]));
      const savedUsage = saved.lastUsedAt || saved.lastLeftAt;
      const savedTimesOfUse = savedUsage && typeof savedUsage === "object" && !Array.isArray(savedUsage) ? savedUsage : {};
      tabLastUsedAt.value = Object.fromEntries(openTabOrder.value
        .filter((id) => Number.isFinite(savedTimesOfUse[id]) && savedTimesOfUse[id] > 0)
        .map((id) => [id, savedTimesOfUse[id]]));
    }
  } catch {
    // Malformed or inaccessible session storage starts with the pinned home tab.
  }
  if (requested && workspaceItems.value.some((item) => item.id === requested && !item.disabled)) {
    if (itemId) {
      feedbackDetailItemId.value = itemId;
      feedbackEntryPath.value = feedbackDetailPath(itemId);
    }
    activateTab(requested, { history: "replaceState" });
  } else {
    activateTab("home", { history: "replaceState" });
  }
}

function handleTabHistory() {
  if (loading.value) return;
  if (approvalRecordPath.value) {
    approvalRecordDrawer.value?.requestClose();
    updateTabUrl('home', 'replaceState');
    return;
  }
  const params = new URL(window.location.href).searchParams;
  if (!isMobileViewport) notificationTargetId.value = (params.get("noticeId") || "").toLowerCase().slice(0, 100);
  const requested = notificationTargetId.value ? "home" : canonicalServiceTab(params.get(TAB_QUERY_PARAM));
  const itemId = requested === "feedback" ? normalizeFeedbackItemId(params.get(FEEDBACK_ITEM_QUERY_PARAM)) : "";
  if (isMobileViewport) {
    if (!navigateMobileDeepLink(requested, itemId) && requested) updateTabUrl("home", "replaceState");
    return;
  }
  if (requested === "feedback" && openTabIds.value.includes(requested) && itemId !== feedbackDetailItemId.value) {
    openFeedbackWorkspace(itemId ? feedbackDetailPath(itemId) : "/feedback/", { history: "replaceState" });
    return;
  }
  activateTab(requested && openTabIds.value.includes(requested) ? requested : "home", { history: "replaceState" });
}

function openModule(event, item) {
  if (item.disabled) {
    event.preventDefault();
    return;
  }
  if (isMobileViewport) return;
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  if (item.id === "form-designer" && approvalAvailable.value) {
    openApprovalWorkspace(event, approvalEntry('workspace'));
    return;
  }
  event.preventDefault();
  if (item.id === "feedback" && !openTabIds.value.includes(item.id)) {
    feedbackEntryPath.value = "";
    feedbackDetailItemId.value = "";
    pendingFeedbackPath = "";
  }
  activateTab(item.id);
}

function openApprovalRecord(event, path) {
  if (isMobileViewport || !approvalAvailable.value || event.defaultPrevented || event.button !== 0
    || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const target = new URL(path, window.location.origin);
  const action = target.searchParams.get('portalAction');
  if (target.origin !== window.location.origin || target.pathname !== '/form-designer/'
    || !['start', 'detail', 'handle'].includes(action)
    || !target.searchParams.get(action === 'start' ? 'workflowId' : 'recordId')) return;
  event.preventDefault();
  target.searchParams.set('portalDisplay', 'record');
  approvalRecordPath.value = target.pathname + target.search;
}
function closeApprovalRecord() {
  approvalRecordPath.value = '';
  void approvals.refresh();
}

function dispatchApprovalNavigation(frame, path) {
  try {
    const event = new CustomEvent('mj.portal.approval.navigate', {
      detail: { path, source: window }, cancelable: true,
    });
    if (frame?.contentWindow && !frame.contentWindow.dispatchEvent(event)) return true;
  } catch { /* Older embedded documents use the existing message route. */ }
  if (!frame?.contentWindow || !loadedFrames.value['form-designer']) return false;
  frame.contentWindow.postMessage({ type: 'mj.portal.approval.navigate', path }, window.location.origin);
  return true;
}

function openApprovalWorkspace(event, path) {
  if (isMobileViewport || !approvalAvailable.value || event.defaultPrevented || event.button !== 0
    || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const target = new URL(path, window.location.origin);
  if (target.origin !== window.location.origin || target.pathname !== '/form-designer/') return;
  event.preventDefault();
  const frame = document.getElementById('portal-frame-form-designer');
  // The app can accept navigation before slower resources finish the frame load.
  if (dispatchApprovalNavigation(frame, target.pathname + target.search)) {
    activateTab('form-designer');
  } else {
    activateTab('form-designer', { initialPath: target.pathname + target.search });
  }
}

const mallWorkspaceCancels = new Set();
const mallWorkspaceMessageRequests = new Map();
let mallNavigationSequence = 0;

function cancelMallWorkspaceRequests() {
  for (const cancel of [...mallWorkspaceCancels]) cancel();
}

function openMallWorkspace(url, reply, { allowHome = false, signal = null } = {}) {
  let settled = false;
  let intervalId = null;
  let timeoutId = null;
  let mallWindow = null;
  let directAccepted = false;
  let messageSent = false;
  let navigationListener = null;
  const navigationId = `portal-mall-${Date.now()}-${++mallNavigationSequence}`;
  const activation = {
    pendingAction: null,
    isActive: () => !settled && !signal?.aborted,
    cancel: () => finish(false, "已取消打开方案系统"),
  };
  function finish(ok, message = "") {
    if (settled) return;
    settled = true;
    window.clearInterval(intervalId);
    window.clearTimeout(timeoutId);
    if (navigationListener) window.removeEventListener("message", navigationListener);
    if (!ok && mallWindow) {
      try {
        const data = { type: "mj.portal.mall.navigate.cancel", requestId: navigationId };
        mallWindow.dispatchEvent(new mallWindow.CustomEvent("mj.portal.mall.navigation", {
          cancelable: true, detail: { source: window, origin: window.location.origin, data, reply: () => {} },
        }));
        mallWindow.postMessage(data, window.location.origin);
      } catch { /* The destination may have been closed or navigated away. */ }
    }
    signal?.removeEventListener("abort", activation.cancel);
    mallWorkspaceCancels.delete(activation.cancel);
    if (activation.pendingAction && pendingCloseAction === activation.pendingAction) cancelCloseTab();
    reply(ok, message);
  }
  if (signal?.aborted) {
    activation.cancel();
    return;
  }
  const item = workspaceItems.value.find((module) => module.id === "maijie-mall" && !module.disabled);
  if (!item) {
    finish(false, "商城入口暂不可用");
    return;
  }
  try {
    const appUrl = new URL(item.href, window.location.origin);
    const target = new URL(url, window.location.origin);
    if (!['http:', 'https:'].includes(target.protocol)
      || target.origin !== window.location.origin
      || target.pathname !== appUrl.pathname
      || target.search
      || !(allowHome && ['', '#/'].includes(target.hash))
        && !/^#\/opportunity\/[^/?#]+\/solution(?:\/[^/?#]+)?(?:\?.*)?$/.test(target.hash)) {
      finish(false, "商城方案地址无效");
      return;
    }
    // Mall's root route redirects here; compare acknowledgments with its final route.
    if (allowHome && ['', '#/'].includes(target.hash)) target.hash = '#/mall';
    mallWorkspaceCancels.add(activation.cancel);
    signal?.addEventListener("abort", activation.cancel, { once: true });
    timeoutId = window.setTimeout(() => finish(false, mallWindow
      ? "等待商城方案超时，未收到商城路由完成确认，请刷新商城后重试"
      : "打开商城方案超时，请重试"), 8500);
    const path = `${appUrl.pathname}${appUrl.search}${target.hash}`;
    const frame = document.getElementById("portal-frame-maijie-mall");
    const mode = frame && loadedFrames.value["maijie-mall"] ? "navigate" : "verify";
    if (mode === "navigate") {
      if (frame.contentWindow.location.hash !== target.hash) {
        const leaveEvent = new frame.contentWindow.Event("beforeunload", { cancelable: true });
        frame.contentWindow.dispatchEvent(leaveEvent);
        if (leaveEvent.defaultPrevented) {
          finish(false, "商城有未保存的修改或正在处理的操作，请先处理后再打开方案");
          return;
        }
      }
      activateTab("maijie-mall", { activation });
    } else {
      activateTab("maijie-mall", { initialPath: path, activation });
    }
    const acceptResult = (data, source) => {
      if (settled || !mallWindow || source !== mallWindow
        || document.getElementById("portal-frame-maijie-mall")?.contentWindow !== mallWindow
        || data?.type !== "mj.portal.mall.navigate.result" || data.requestId !== navigationId
        || typeof data.ok !== "boolean") return;
      if (data.ok && data.path !== target.hash.slice(1)) {
        finish(false, "商城未能打开目标方案，请重试");
        return;
      }
      finish(data.ok, data.ok ? "" : String(data.message || "商城方案暂时无法打开"));
    };
    navigationListener = (event) => {
      if (event.origin === window.location.origin) acceptResult(event.data, event.source);
    };
    window.addEventListener("message", navigationListener);
    const requestWhenLoaded = () => {
      if (settled || directAccepted) return;
      const mallFrame = document.getElementById("portal-frame-maijie-mall");
      if (!mallFrame || !loadedFrames.value["maijie-mall"]) return;
      try {
        const opened = new URL(mallFrame.contentWindow.location.href);
        if (opened.origin !== target.origin || opened.pathname !== target.pathname) return;
        if (mallWindow && mallWindow !== mallFrame.contentWindow) return;
        mallWindow = mallFrame.contentWindow;
        const data = {
          type: "mj.portal.mall.navigate", requestId: navigationId, mode, path: target.hash.slice(1),
        };
        const source = mallWindow;
        directAccepted = !mallWindow.dispatchEvent(new mallWindow.CustomEvent("mj.portal.mall.navigation", {
          cancelable: true, detail: { source: window, origin: window.location.origin, data, reply: result => acceptResult(result, source) },
        }));
        if (!directAccepted && !messageSent && !settled) {
          messageSent = true;
          mallWindow.postMessage(data, window.location.origin);
        }
      } catch {
        finish(false, "商城方案暂时无法打开");
      }
    };
    if (settled) return;
    intervalId = window.setInterval(requestWhenLoaded, 50);
    requestWhenLoaded();
  } catch {
    finish(false, "商城方案暂时无法打开");
  }
}

async function checkTemplateWorkspaceAccess() {
  const identity = loginSessionIdentityKey(session.value);
  const validated = await apiGet("/api/auth/session/validate");
  if (identity !== loginSessionIdentityKey(session.value)) return false;
  templateWorkspaceAllowed.value = Boolean(validated.canConfigurePermissions || validated.canManagePlatformSettings);
  return templateWorkspaceAllowed.value;
}

async function openTemplateWorkspace(reply) {
  try {
    if (!await checkTemplateWorkspaceAccess()) {
      reply(false, "暂无后台管理权限");
      return;
    }
    activateTab(TEMPLATE_WORKSPACE_ID);
    reply(true);
  } catch {
    reply(false, "应用模板暂时无法打开，请重试");
  }
}

function needsTemplateWorkspace() {
  if (new URL(window.location.href).searchParams.get(TAB_QUERY_PARAM) === TEMPLATE_WORKSPACE_ID) return true;
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(TAB_STORAGE_KEY) || "null");
    return saved?.identity === loginSessionIdentityKey(session.value) && saved?.ids?.includes(TEMPLATE_WORKSPACE_ID);
  } catch { return false; }
}

function updateApprovalEditorState(state) {
  if (isMobileViewport || !openTabIds.value.includes('form-designer')
    || typeof state?.open !== 'boolean' || typeof state.active !== 'boolean' || typeof state.busy !== 'boolean') return false;
  const wasOpen = approvalEditorState.value.open;
  approvalEditorState.value = { open: state.open, active: state.open && state.active, busy: state.busy };
  if (activeTabId.value === 'form-designer') nextTick(() => {
    const tab = document.getElementById(`portal-tab-${selectedWorkspaceTabId.value}`);
    tab?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    if (wasOpen && !state.open) tab?.focus();
  });
  return true;
}

function handleApprovalEditorState(event) {
  if (event.target !== document.getElementById('portal-frame-form-designer')) return;
  if (updateApprovalEditorState(event.detail)) event.preventDefault();
}

const taskLocationBridge = createTaskLocationBridge({ items: () => workspaceItems.value,
  frame: id => document.getElementById(`portal-frame-${id}`),
  activate: (id, activation) => activateTab(id, { activation }),
  cancelActivation: activation => {
    if (activation.pendingAction && pendingCloseAction === activation.pendingAction) cancelCloseTab();
  },
});
function handleAppOpenMessage(event) {
  if (!isMobileViewport && taskLocationBridge.handle(event)) return;
  if (event.data?.type === "mj.portal.approval.editor.state") {
    if (event.origin !== window.location.origin
      || event.source !== document.getElementById('portal-frame-form-designer')?.contentWindow) return;
    updateApprovalEditorState(event.data);
    return;
  }
  if (event.data?.type === "mj.portal.feedback.location") {
    if (isMobileViewport || event.origin !== window.location.origin
      || event.source !== document.getElementById("portal-frame-feedback")?.contentWindow) return;
    const itemId = event.data.itemId;
    if (itemId !== null && (!Number.isSafeInteger(itemId) || itemId < 1)) return;
    feedbackDetailItemId.value = itemId === null ? "" : String(itemId);
    if (activeTabId.value === "feedback") updateTabUrl("feedback", "replaceState");
    return;
  }
  if (!isMobileViewport && event.origin === window.location.origin
    && event.source === document.getElementById(`portal-frame-${ADMIN_WORKSPACE_ID}`)?.contentWindow
    && event.data?.type === "mj.portal.app.open" && event.data?.appId === TEMPLATE_WORKSPACE_ID) {
    const requestId = typeof event.data.requestId === "string" && event.data.requestId.length <= 80 ? event.data.requestId : "";
    void openTemplateWorkspace((ok, message = "") => {
      if (requestId) event.source.postMessage({ type: "mj.portal.app.open.result", requestId, ok, message }, event.origin);
    });
    return;
  }
  if (!isMobileViewport && event.origin === window.location.origin
    && [PLATFORM_FEEDBACK_CREATED_EVENT, "platform-feedback-workflow-changed"].includes(event.data?.type)) {
    const appId = event.data.appId;
    if (typeof appId !== "string" || appId.length > 64) return;
    const app = openTabItems.value.find(item => item.id === appId);
    const itemId = event.data.itemId;
    if (!app || event.source !== document.getElementById(`portal-frame-${appId}`)?.contentWindow
      || !Number.isSafeInteger(itemId) || itemId < 1) return;
    const detail = { id: itemId, appId };
    window.dispatchEvent(new CustomEvent(event.data.type, { detail }));
    // The existing feedback App subscribes to this event to refresh its open list.
    const frame = document.getElementById("portal-frame-feedback");
    if (loadedFrames.value.feedback && frame?.contentDocument && frame.contentWindow) {
      frame.contentWindow.dispatchEvent(new CustomEvent(PLATFORM_FEEDBACK_CREATED_EVENT, { detail }));
    }
    return;
  }
  if (!isMobileViewport && event.origin === window.location.origin && event.data?.type === "mj.portal.suggestions.context") {
    const appId = String(event.data.appId || "");
    const app = openTabItems.value.find(item => item.id === appId);
    if (app && event.source === document.getElementById(`portal-frame-${appId}`)?.contentWindow
      && event.data.path === `/${appId}/suggestions/`) suggestionContexts.value[appId] = event.data.path;
    return;
  }
  const mallSourceApp = ["crm", "production-order-new"].find((appId) =>
    event.source === document.getElementById(`portal-frame-${appId}`)?.contentWindow);
  if (isMobileViewport || event.origin !== window.location.origin || !mallSourceApp
    || !["mj.portal.app.open", "mj.portal.app.open.cancel"].includes(event.data?.type)
    || event.data?.appId !== "maijie-mall") return;

  const requestId = typeof event.data.requestId === "string" && event.data.requestId.length <= 80
    ? event.data.requestId : "";
  if (event.data.type === "mj.portal.app.open.cancel") {
    if (requestId) mallWorkspaceMessageRequests.get(event.source)?.get(requestId)?.abort();
    return;
  }
  const controller = new AbortController();
  if (requestId) {
    mallWorkspaceMessageRequests.get(event.source)?.get(requestId)?.abort();
    if (!mallWorkspaceMessageRequests.has(event.source)) mallWorkspaceMessageRequests.set(event.source, new Map());
    mallWorkspaceMessageRequests.get(event.source).set(requestId, controller);
  }
  openMallWorkspace(event.data.url, (ok, message = "") => {
    const requests = mallWorkspaceMessageRequests.get(event.source);
    if (requests?.get(requestId) === controller) {
      requests.delete(requestId);
      if (!requests.size) mallWorkspaceMessageRequests.delete(event.source);
    }
    if (requestId) event.source.postMessage({ type: "mj.portal.app.open.result", requestId, ok, message }, event.origin);
  }, { allowHome: mallSourceApp === "production-order-new", signal: controller.signal });
}

function handleEmbeddedAppOpen(event) {
  if (!isMobileViewport && event.target === document.getElementById(`portal-frame-${ADMIN_WORKSPACE_ID}`)
    && event.detail?.appId === TEMPLATE_WORKSPACE_ID && typeof event.detail.reply === "function") {
    event.preventDefault();
    void openTemplateWorkspace(event.detail.reply);
    return;
  }
  const mallSourceApp = ["crm", "production-order-new"].find((appId) =>
    event.target === document.getElementById(`portal-frame-${appId}`));
  if (isMobileViewport || !mallSourceApp
    || event.detail?.appId !== "maijie-mall" || typeof event.detail.reply !== "function") return;
  event.preventDefault();
  openMallWorkspace(event.detail.url, event.detail.reply, {
    allowHome: mallSourceApp === "production-order-new", signal: event.detail.signal,
  });
}

function openFeedbackWorkspace(path, { history = "pushState" } = {}) {
  const item = subsystemItems.value.find((module) => module.id === "feedback" && !module.disabled);
  if (!item || isMobileViewport) return;
  pendingFeedbackPath = path;
  if (!openTabIds.value.includes(item.id)) feedbackEntryPath.value = path;
  activateTab(item.id, { history });
  if (loadedFrames.value.feedback) sendFeedbackNavigation(path);
}

function sendFeedbackNavigation(path) {
  const frame = document.getElementById("portal-frame-feedback");
  frame?.contentWindow?.postMessage({ type: "mj.portal.feedback.navigate", path }, window.location.origin);
  pendingFeedbackPath = "";
}

function openSuggestionWorkspace(path) {
  const appId = activeTabId.value;
  if (isMobileViewport || !suggestionContexts.value[appId]) return;
  const target = new URL(String(path || ""), window.location.origin);
  if (target.origin !== window.location.origin || target.pathname !== suggestionContexts.value[appId]) return;
  pendingSuggestionNavigation = { appId, path: `${target.pathname}${target.search}` };
  if (loadedFrames.value[appId]) sendSuggestionNavigation();
}

function sendSuggestionNavigation() {
  if (!pendingSuggestionNavigation) return;
  const { appId, path } = pendingSuggestionNavigation;
  document.getElementById(`portal-frame-${appId}`)?.contentWindow?.postMessage(
    { type: "mj.portal.suggestions.navigate", path }, window.location.origin);
  pendingSuggestionNavigation = null;
}

function handleTabClick(event, id) {
  closeTabMenu();
  if (suppressTabClickId === id) {
    event.preventDefault();
    suppressTabClickId = "";
    return;
  }
  selectWorkspaceTab(id);
}

function dispatchApprovalEditorAction(frame, action) {
  try {
    const event = new CustomEvent('mj.portal.approval.editor.action', {
      detail: { action, source: window }, cancelable: true,
    });
    if (frame?.contentWindow && !frame.contentWindow.dispatchEvent(event)) return;
  } catch { /* Legacy/non-same-origin documents use postMessage. */ }
  frame?.contentWindow?.postMessage({ type: 'mj.portal.approval.editor.action', action }, window.location.origin);
}

function sendApprovalEditorAction(action) {
  if (!approvalEditorState.value.open || approvalEditorState.value.busy) return;
  activateTab('form-designer');
  dispatchApprovalEditorAction(document.getElementById('portal-frame-form-designer'), action);
}

function selectWorkspaceTab(id) {
  if (id === APPROVAL_EDITOR_TAB_ID) sendApprovalEditorAction('resume');
  else if (id === 'form-designer' && approvalEditorState.value.open) sendApprovalEditorAction('workspace');
  else activateTab(id);
}

function resetTabDrag() {
  tabPointer = null;
  draggingTabId.value = "";
  dropTargetId.value = "";
  dropAfter.value = false;
}

function startTabDrag(event, id) {
  if (event.button !== 0 || !event.isPrimary) return;
  resetTabDrag();
  tabPointer = { id, pointerId: event.pointerId, x: event.clientX, y: event.clientY, button: event.currentTarget };
}

function handleTabPointerMove(event) {
  if (!tabPointer || event.pointerId !== tabPointer.pointerId) return;
  if (!draggingTabId.value) {
    if (Math.hypot(event.clientX - tabPointer.x, event.clientY - tabPointer.y) <= TAB_MOVE_THRESHOLD) return;
    draggingTabId.value = tabPointer.id;
    tabPointer.button.setPointerCapture?.(tabPointer.pointerId);
  }
  const strip = document.querySelector(".portal-workspace-tabs");
  const bounds = strip.getBoundingClientRect();
  if (event.clientX < bounds.left + 24) strip.scrollLeft -= 16;
  else if (event.clientX > bounds.right - 24) strip.scrollLeft += 16;
  const target = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-portal-tab-id]");
  const overHome = target?.dataset.portalTabId === "home";
  let id = overHome ? openTabIds.value[0] : target?.dataset.portalTabId;
  if (!id && event.clientY >= bounds.top && event.clientY <= bounds.bottom && event.clientX >= bounds.right - 24) id = openTabIds.value.at(-1);
  dropTargetId.value = id && id !== tabPointer.id && openTabIds.value.includes(id) ? id : "";
  dropAfter.value = !overHome && Boolean(target) && event.clientX > target.getBoundingClientRect().left + target.getBoundingClientRect().width / 2;
  if (!target && dropTargetId.value) dropAfter.value = true;
}

function moveTab(id, targetId, after) {
  if (!id || id === targetId || !openTabIds.value.includes(id) || !openTabIds.value.includes(targetId)) return;
  const next = openTabIds.value.filter((item) => item !== id);
  next.splice(next.indexOf(targetId) + Number(after), 0, id);
  openTabIds.value = next;
  saveWorkspaceTabs();
}

function handleTabPointerEnd(event) {
  if (!tabPointer || event.pointerId !== tabPointer.pointerId) return;
  if (event.type !== "pointercancel" && draggingTabId.value && dropTargetId.value) {
    moveTab(tabPointer.id, dropTargetId.value, dropAfter.value);
  }
  if (draggingTabId.value) {
    suppressTabClickId = tabPointer.id;
    setTimeout(() => { suppressTabClickId = ""; }, 0);
  }
  resetTabDrag();
}

function closeTab(id) {
  closeTabMenu();
  const index = openTabIds.value.indexOf(id);
  if (index < 0) return;
  if (activeTabId.value === id) stopTabUsage();
  const fallback = openTabIds.value[index - 1] || "home";
  openTabIds.value = openTabIds.value.filter((tabId) => tabId !== id);
  openTabOrder.value = openTabOrder.value.filter((tabId) => tabId !== id);
  const openedAt = { ...tabOpenedAt.value };
  delete openedAt[id];
  tabOpenedAt.value = openedAt;
  const lastUsedAt = { ...tabLastUsedAt.value };
  delete lastUsedAt[id];
  tabLastUsedAt.value = lastUsedAt;
  if (activeTabId.value === id) activateTab(fallback, { history: "replaceState" });
  else saveWorkspaceTabs();
  delete loadedFrames.value[id];
  const entryPaths = { ...appFrameEntryPaths.value };
  delete entryPaths[id];
  appFrameEntryPaths.value = entryPaths;
  if (id === "feedback") {
    feedbackEntryPath.value = "";
    feedbackDetailItemId.value = "";
    pendingFeedbackPath = "";
  }
  nextTick(() => document.getElementById(`portal-tab-${activeTabId.value}`)?.focus());
}

function requestCloseTab(id, returnFocus, { replacementId = "", afterClose = () => closeTab(id), onCancel = null } = {}) {
  if (id === 'form-designer' && approvalEditorState.value.busy) return;
  closeReturnFocus = returnFocus || null;
  const frame = document.getElementById(`portal-frame-${id}`);
  function requestConfirmation() {
    const previousCancel = pendingCloseCancel;
    pendingCloseAction = null;
    pendingCloseCancel = null;
    previousCancel?.();
    pendingCloseTabId.value = id;
    pendingReplacementTabId.value = replacementId;
    pendingCloseAction = afterClose;
    pendingCloseCancel = onCancel;
    nextTick(() => closeCancelButton.value?.focus());
  }
  try {
    if (frame?.contentWindow && loadedFrames.value[id]) {
      const leaveEvent = new frame.contentWindow.Event("beforeunload", { cancelable: true });
      frame.contentWindow.dispatchEvent(leaveEvent);
      if (leaveEvent.defaultPrevented) {
        requestConfirmation();
        return;
      }
    }
  } catch {
    requestConfirmation();
    return;
  }
  afterClose();
}

function closeTabMenu({ restoreFocus = false } = {}) {
  const trigger = tabMenuTrigger;
  tabMenu.value = null;
  tabMenuTrigger = null;
  if (restoreFocus) nextTick(() => trigger?.isConnected && trigger.focus());
}

function openTabMenu(event, id) {
  if (!openTabIds.value.includes(id)) return;
  event.preventDefault();
  resetTabDrag();
  const trigger = document.getElementById(`portal-tab-${id}`);
  const bounds = trigger.getBoundingClientRect();
  const keyboard = event.type === "keydown";
  tabMenuTrigger = trigger;
  tabMenu.value = { id, x: keyboard ? bounds.left : event.clientX, y: keyboard ? bounds.bottom : event.clientY };
  nextTick(() => {
    if (tabMenu.value?.id !== id) return;
    const menu = tabMenuCloseButton.value?.parentElement;
    if (!menu) return;
    tabMenu.value = {
      id,
      x: Math.max(8, Math.min(tabMenu.value.x, window.innerWidth - menu.offsetWidth - 8)),
      y: Math.max(8, Math.min(tabMenu.value.y, window.innerHeight - menu.offsetHeight - 8)),
    };
    tabMenuCloseButton.value?.focus();
  });
}

function handleTabMenuKeydown(event, id) {
  if (event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) return;
  openTabMenu(event, id);
}

function handleTabMenuPointerDown(event) {
  if (tabMenu.value && !event.target.closest(".portal-tab-menu")) closeTabMenu();
}

function handleTabMenuEscape(event) {
  if (event.key !== "Escape" || !tabMenu.value) return;
  event.preventDefault();
  event.stopPropagation();
  closeTabMenu({ restoreFocus: true });
}

function closeTabFromMenu() {
  const id = tabMenu.value?.id;
  const trigger = tabMenuTrigger;
  closeTabMenu();
  if (id) requestCloseTab(id, trigger);
}

function cancelCloseTab() {
  const cancel = pendingCloseCancel;
  if (pendingReplacementTabId.value === "feedback" && !openTabIds.value.includes("feedback")) {
    feedbackEntryPath.value = "";
    feedbackDetailItemId.value = "";
    pendingFeedbackPath = "";
  }
  pendingCloseTabId.value = "";
  pendingReplacementTabId.value = "";
  pendingCloseAction = null;
  pendingCloseCancel = null;
  cancel?.();
  nextTick(() => closeReturnFocus?.focus());
}

function confirmCloseTab() {
  const action = pendingCloseAction;
  pendingCloseTabId.value = "";
  pendingReplacementTabId.value = "";
  pendingCloseAction = null;
  pendingCloseCancel = null;
  action?.();
}

function handleCloseDialogKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    cancelCloseTab();
  }
  if (event.key !== "Tab") return;
  const buttons = event.currentTarget.querySelectorAll("button");
  const first = buttons[0];
  const last = buttons[buttons.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function handleTabKeydown(event) {
  if (event.target.getAttribute("role") !== "tab") return;
  if (event.altKey && ["ArrowLeft", "ArrowRight"].includes(event.key)) {
    const id = event.target.id.replace(/^portal-tab-/, "");
    const index = openTabIds.value.indexOf(id);
    if (index < 0) return;
    event.preventDefault();
    const targetId = openTabIds.value[index + (event.key === "ArrowLeft" ? -1 : 1)];
    if (targetId) moveTab(id, targetId, event.key === "ArrowRight");
    nextTick(() => event.target.focus());
    return;
  }
  const ids = ["home", ...openTabIds.value.flatMap(id => id === 'form-designer' && approvalEditorState.value.open ? [id, APPROVAL_EDITOR_TAB_ID] : [id])];
  const index = ids.indexOf(event.target.id.replace(/^portal-tab-/, ""));
  const next = event.key === "ArrowRight" ? ids[(index + 1) % ids.length]
    : event.key === "ArrowLeft" ? ids[(index - 1 + ids.length) % ids.length]
      : event.key === "Home" ? ids[0] : event.key === "End" ? ids[ids.length - 1] : null;
  if (!next) return;
  event.preventDefault();
  selectWorkspaceTab(next);
  nextTick(() => document.getElementById(`portal-tab-${next}`)?.focus());
}

function handleFrameLoad(event, id) {
  loadedFrames.value[id] = true;
  if (id === 'form-designer') dispatchApprovalEditorAction(event.target, 'query');
  try {
    const pathname = new URL(event.target.contentWindow.location.href).pathname;
    if (pathname === "/auth/" || pathname === "/auth" || (id !== ADMIN_WORKSPACE_ID && pathname.startsWith("/auth/"))) goAuth();
    else if (id === "feedback" && pendingFeedbackPath) sendFeedbackNavigation(pendingFeedbackPath);
    else if (id === pendingSuggestionNavigation?.appId) sendSuggestionNavigation();
  } catch {
    // A cross-origin redirect is controlled by the embedded application.
  }
}

function clearWorkspaceTabs() {
  cancelMallWorkspaceRequests();
  templateWorkspaceAllowed.value = false;
  stopTabUsage();
  closeTabMenu();
  resetTabDrag();
  openTabIds.value = [];
  openTabOrder.value = [];
  tabOpenedAt.value = {};
  tabLastUsedAt.value = {};
  activeTabId.value = "home";
  loadedFrames.value = {};
  appFrameEntryPaths.value = {};
  suggestionContexts.value = {};
  pendingSuggestionNavigation = null;
  feedbackEntryPath.value = "";
  feedbackDetailItemId.value = "";
  pendingFeedbackPath = "";
  pendingCloseTabId.value = "";
  pendingReplacementTabId.value = "";
  pendingCloseAction = null;
  pendingCloseCancel = null;
  try {
    window.sessionStorage.removeItem(TAB_STORAGE_KEY);
  } catch {
    // The in-memory tabs are still cleared when storage is unavailable.
  }
  updateTabUrl("home", "replaceState");
}

function goAuth() {
  go("/auth/");
}

function selectCategory(categoryId) {
  activeCategoryId.value = categoryId;
}

function isDingTalkEnvironment() {
  const userAgent = navigator.userAgent || "";
  if (/dingtalk/i.test(userAgent)) {
    return true;
  }
  const loginType = String(session.value?.loginType || "").trim().toLowerCase();
  if (["workbench", "free", "silent"].includes(loginType)) {
    return true;
  }
  const platform = window.dd?.env?.platform || window.DingTalkPC?.env?.platform || "";
  return Boolean(platform && platform !== "notInDingTalk");
}

async function logout() {
  try {
    await logoutLoginSession();
    goAuth();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "退出失败，当前登录状态仍然保留";
  }
}

async function stopProxy() {
  if (!isProxying.value || proxyStopping.value) {
    return;
  }
  proxyStopping.value = true;
  try {
    const data = await apiPost("/api/auth/proxy/stop");
    const nextSession = {
      ...(session.value || {}),
      ...data,
    };
    session.value = nextSession;
    platformSession.value = nextSession;
    saveLoginSession(nextSession);
    if (loginSessionIdentityKey(nextSession) !== currentIdentityKey) clearWorkspaceTabs();
    currentIdentityKey = loginSessionIdentityKey(nextSession);
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "退出代理失败";
  } finally {
    proxyStopping.value = false;
  }
}

async function bootstrap() {
  loading.value = true;
  error.value = "";
  const current = loadLoginSession();

  try {
    // A valid cookie can outlive this tab's sessionStorage. Resolve Auth's full
    // identity before an embedded app publishes it, otherwise adding sessionId
    // on the first approval open looks like an account switch and reloads home.
    const validated = await validateLoginSession(current);
    platformSession.value = await apiGet("/api/portal/session");
    session.value = { ...(current || {}), ...platformSession.value, ...validated };
    // Establish the initial identity before publishing it, so a fresh window
    // keeps its requested app instead of treating login as a session switch.
    currentIdentityKey = loginSessionIdentityKey(session.value);
    saveLoginSession(session.value);
    const modulesData = await apiGet("/api/portal/modules");
    portalModules.value = modulesData.items || [];
    if (import.meta.env.VITE_FRONTEND_PREVIEW) {
      const pending = await apiGet("/__preview/modules");
      const modules = new Map(portalModules.value.map(item => [item.id, item]));
      for (const item of pending.items || []) {
        if (!isMobileViewport || item.id === 'form-designer') modules.set(item.id, item);
      }
      portalModules.value = [...modules.values()];
    } else if (!isMobileViewport) {
      // Publish only the reviewed history entry. The isolated environment keeps
      // its existing server-side admission; other pending apps stay in preview.
      try {
        const pending = await apiGet("/__preview/modules");
        const history = (pending.items || []).find(item => item.id === "after-sales-history");
        if (history) portalModules.value = [...portalModules.value.filter(item => item.id !== history.id), history];
      } catch {
        // Missing admission or an unavailable optional environment must not block Portal.
      }
    }
    // Apply admission after preview metadata is merged, before restoring tabs.
    portalModules.value = portalModules.value.filter(item => item.id !== "production-scheduling"
      || session.value?.canUseSystemAdmin === true);
    if (!isMobileViewport && needsTemplateWorkspace()) await checkTemplateWorkspaceAccess();
    restoreWorkspaceTabs();
    if (!isMobileViewport) clearPendingNotification();
  } catch (reason) {
    const status = Number(reason?.status || 0);
    const message = reason instanceof Error ? reason.message : "门户暂时不可用";
    if (status === 401 || status === 403 || message.includes("Missing auth token") || message.includes("登录已失效")) {
      clearLoginSession();
      goAuth();
      return;
    }
    error.value = message;
  } finally {
    loading.value = false;
  }
}

function handleSessionChange(event) {
  const nextSession = event?.detail?.session ?? loadLoginSession();
  const nextIdentityKey = loginSessionIdentityKey(nextSession);
  if (event?.detail?.remote && nextIdentityKey !== currentIdentityKey) {
    window.location.reload();
    return;
  }
  if (nextIdentityKey !== currentIdentityKey) clearWorkspaceTabs();
  currentIdentityKey = nextIdentityKey;
  session.value = nextSession;
}

// Revoking the effective identity's trial capability also removes a restored
// scheduling frame; an old tab must not reappear when capability changes again.
watch(() => session.value?.canUseSystemAdmin, allowed => {
  if (allowed !== true) closeTab("production-scheduling");
}, { flush: "sync" });

function handleKeepAliveError(reason) {
  if (![401, 403].includes(Number(reason?.status || 0))) {
    return;
  }
  clearLoginSession();
  goAuth();
}

function loadedBundlePath() {
  const script = [...document.scripts].find((element) => (
    element.src && /\/assets\/index-[^/]+\.js(?:[?#].*)?$/.test(element.src)
  ));
  return script ? new URL(script.src, window.location.href).pathname : "";
}

function canRefreshHome() {
  if (approvalRecordPath.value) return false;
  if (activeTabId.value !== "home") return false;
  for (const id of openTabIds.value) {
    const frame = document.getElementById(`portal-frame-${id}`);
    if (!frame || !loadedFrames.value[id]) continue;
    try {
      const leaveEvent = new frame.contentWindow.Event("beforeunload", { cancelable: true });
      frame.contentWindow.dispatchEvent(leaveEvent);
      if (leaveEvent.defaultPrevented) return false;
    } catch {
      return false;
    }
  }
  return true;
}

async function ensureCurrentBundle({ resuming = false } = {}) {
  const currentBundle = loadedBundlePath();
  if (!currentBundle || bundleReloading) return !bundleReloading;
  if (bundleCheckPromise) return bundleCheckPromise;

  const checkUrl = `/?${BUNDLE_CHECK_QUERY}=${Date.now()}`;
  bundleCheckPromise = fetch(checkUrl, {
    cache: "no-store",
    credentials: "same-origin",
    headers: { Accept: "text/html" },
  })
    .then(async (response) => {
      if (!response.ok) return true;
      const html = await response.text();
      const match = html.match(/\/assets\/index-[^/"']+\.js/);
      if (!match) return true;
      const nextBundle = new URL(match[0], window.location.href).pathname;
      if (nextBundle === currentBundle) return true;
      // A resumed home can still contain a hidden app with an unsaved draft.
      if (resuming && !canRefreshHome()) return true;
      bundleReloading = true;
      const nextUrl = new URL(window.location.href);
      nextUrl.searchParams.set(BUNDLE_CHECK_QUERY, String(Date.now()));
      window.location.replace(nextUrl.href);
      return false;
    })
    .catch(() => true)
    .finally(() => {
      bundleCheckPromise = null;
    });
  return bundleCheckPromise;
}

function handlePortalResume() {
  if (isMobileViewport || document.hidden || loading.value || activeTabId.value !== "home") return;
  void ensureCurrentBundle({ resuming: true });
}

async function handlePageShow(event) {
  if (event?.persisted) {
    startTabUsage();
    saveWorkspaceTabs();
    await ensureCurrentBundle({ resuming: !isMobileViewport });
  }
}

onMounted(async () => {
  const entryUrl = new URL(window.location.href);
  if (entryUrl.searchParams.has(BUNDLE_CHECK_QUERY)) {
    entryUrl.searchParams.delete(BUNDLE_CHECK_QUERY);
    window.history.replaceState(window.history.state, "", `${entryUrl.pathname}${entryUrl.search}${entryUrl.hash}`);
  }
  document.addEventListener("visibilitychange", handleTabVisibilityChange);
  window.addEventListener("focus", handlePortalResume);
  window.addEventListener("pagehide", handleTabPageHide);
  document.addEventListener("pointerdown", handleTabMenuPointerDown, true);
  document.addEventListener("keydown", handleTabMenuEscape, true);
  window.addEventListener("resize", closeTabMenu);
  window.addEventListener("blur", closeTabMenu);
  window.addEventListener("scroll", closeTabMenu, true);
  window.addEventListener("pointermove", handleTabPointerMove);
  window.addEventListener("pointerup", handleTabPointerEnd);
  window.addEventListener("pointercancel", handleTabPointerEnd);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  window.addEventListener("pageshow", handlePageShow);
  window.addEventListener("popstate", handleTabHistory);
  window.addEventListener("message", handleAppOpenMessage);
  document.addEventListener('mj.portal.approval.editor.state', handleApprovalEditorState);
  document.addEventListener("mj.portal.app.open", handleEmbeddedAppOpen);
  stopSessionKeepAlive = startSessionKeepAlive({
    shouldRun: () => Boolean(loadLoginSession()),
    validate: () => validateLoginSession(loadLoginSession()),
    onValidated: (validatedSession) => {
      const nextSession = { ...(loadLoginSession() || {}), ...validatedSession };
      const nextIdentityKey = loginSessionIdentityKey(nextSession);
      if (nextIdentityKey !== currentIdentityKey) clearWorkspaceTabs();
      currentIdentityKey = nextIdentityKey;
      session.value = nextSession;
      saveLoginSession(nextSession, { broadcast: false });
    },
    onError: handleKeepAliveError,
  });
  if (await ensureCurrentBundle()) bootstrap();
});

onBeforeUnmount(() => {
  cancelMallWorkspaceRequests();
  stopTabUsage({ record: !document.hidden });
  document.removeEventListener("visibilitychange", handleTabVisibilityChange);
  window.removeEventListener("focus", handlePortalResume);
  window.removeEventListener("pagehide", handleTabPageHide);
  document.removeEventListener("pointerdown", handleTabMenuPointerDown, true);
  document.removeEventListener("keydown", handleTabMenuEscape, true);
  window.removeEventListener("resize", closeTabMenu);
  window.removeEventListener("blur", closeTabMenu);
  window.removeEventListener("scroll", closeTabMenu, true);
  closeTabMenu();
  resetTabDrag();
  window.removeEventListener("pointermove", handleTabPointerMove);
  window.removeEventListener("pointerup", handleTabPointerEnd);
  window.removeEventListener("pointercancel", handleTabPointerEnd);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleSessionChange);
  window.removeEventListener("pageshow", handlePageShow);
  window.removeEventListener("popstate", handleTabHistory);
  window.removeEventListener("message", handleAppOpenMessage);
  taskLocationBridge.dispose();
  document.removeEventListener('mj.portal.approval.editor.state', handleApprovalEditorState);
  document.removeEventListener("mj.portal.app.open", handleEmbeddedAppOpen);
  stopSessionKeepAlive?.();
});
</script>

<template>
  <PortalApprovalRecordDrawer v-if="approvalRecordPath" ref="approvalRecordDrawer" :path="approvalRecordPath" @close="closeApprovalRecord" @changed="approvals.refresh" />
  <div class="portal-app" :inert="approvalRecordPath ? true : undefined" :aria-hidden="approvalRecordPath ? 'true' : undefined">
    <PlatformNotificationReminder v-if="!approvalRecordPath && !isMobileViewport && !loading && !error && session?.userId && platformSession?.userId && activeTabId === 'home'" :notice-id="notificationTargetId" @target-finished="finishNotificationTarget">
      <template #attachment-preview="{ attachment, close }">
        <NotificationAttachmentPreview v-if="attachment" :attachment="attachment" @close="close" />
      </template>
    </PlatformNotificationReminder>
    <PlatformTopBar
      fixed
      brand-title="迈杰教育科技"
      :session="session"
      :setting-items="settingItems"
      :show-logout-action="showLogoutAction"
      :show-feedback-action="true"
      :suggestion-app-id="!isMobileViewport && suggestionContexts[activeTabId] ? activeTabId : ''"
      :feedback-navigation-in-workspace="!isMobileViewport && subsystemItems.some((item) => item.id === 'feedback' && !item.disabled)"
      :proxy-stopping="proxyStopping"
      @navigate="navigateFromTopBar"
      @feedback-workspace-navigate="openFeedbackWorkspace"
      @suggestion-workspace-navigate="openSuggestionWorkspace"
      @logout="logout"
      @stop-proxy="stopProxy"
    >
      <template #workspace>
        <nav v-if="!isMobileViewport" class="portal-workspace-tabs" role="tablist" aria-label="打开的应用" @keydown="handleTabKeydown">
        <div class="portal-workspace-tab" :class="{ 'is-active': activeTabId === 'home' }" role="presentation" data-portal-tab-id="home">
          <button
            id="portal-tab-home"
            type="button"
            role="tab"
            :aria-selected="activeTabId === 'home'"
            aria-controls="portal-panel-home"
            :tabindex="activeTabId === 'home' ? 0 : -1"
            @click="activateTab('home')"
          >
            <Home aria-hidden="true" />
            <span>首页</span>
          </button>
        </div>
        <template v-for="item in openTabItems" :key="item.id">
        <div
          class="portal-workspace-tab"
          :class="{ 'is-active': selectedWorkspaceTabId === item.id, 'is-dragging': draggingTabId === item.id, 'drop-before': dropTargetId === item.id && !dropAfter, 'drop-after': dropTargetId === item.id && dropAfter }"
          role="presentation"
          :data-portal-tab-id="item.id"
        >
          <button
            :id="`portal-tab-${item.id}`"
            type="button"
            role="tab"
            :aria-selected="selectedWorkspaceTabId === item.id"
            :aria-controls="`portal-panel-${item.id}`"
            :tabindex="selectedWorkspaceTabId === item.id ? 0 : -1"
            :disabled="item.id === 'form-designer' && approvalEditorState.open && approvalEditorState.busy"
            :title="formatTabLastUsedTime(item.id)"
            @pointerdown="startTabDrag($event, item.id)"
            @click="handleTabClick($event, item.id)"
            @contextmenu="openTabMenu($event, item.id)"
            @keydown="handleTabMenuKeydown($event, item.id)"
            aria-haspopup="menu"
            :aria-expanded="tabMenu?.id === item.id"
          >
            <span>{{ item.label }}</span>
          </button>
          <button
            type="button"
            class="portal-tab-close"
            :aria-label="`关闭${item.label}`"
            :title="`关闭${item.label}`"
            :disabled="item.id === 'form-designer' && approvalEditorState.busy"
            @pointerdown.stop
            @click.stop="requestCloseTab(item.id, $event.currentTarget)"
          >
            <X aria-hidden="true" />
          </button>
        </div>
        <div v-if="item.id === 'form-designer' && approvalEditorState.open" class="portal-workspace-tab portal-approval-editor-tab"
          :class="{ 'is-active': selectedWorkspaceTabId === APPROVAL_EDITOR_TAB_ID }" role="presentation">
          <button :id="`portal-tab-${APPROVAL_EDITOR_TAB_ID}`" type="button" role="tab"
            :aria-selected="selectedWorkspaceTabId === APPROVAL_EDITOR_TAB_ID" aria-controls="portal-panel-form-designer"
            :tabindex="selectedWorkspaceTabId === APPROVAL_EDITOR_TAB_ID ? 0 : -1" :disabled="approvalEditorState.busy"
            @click="selectWorkspaceTab(APPROVAL_EDITOR_TAB_ID)"><span>流程表单</span></button>
          <button type="button" class="portal-tab-close" aria-label="关闭流程表单" title="关闭流程表单"
            :disabled="approvalEditorState.busy" @click="sendApprovalEditorAction('close')"><X aria-hidden="true" /></button>
        </div>
        </template>
        </nav>
      </template>
    </PlatformTopBar>

    <div class="portal-shell" :class="{ 'is-app-active': activeTabId !== 'home' }">
      <PlatformSidebar
        v-show="activeTabId === 'home'"
        class="portal-home-sidebar"
        fixed
        module-title="首页"
        :module-icon="PanelsTopLeft"
        :items="sidebarItems"
        :sections="isMobileViewport ? [] : sidebarSections"
        :sections-collapsible="!isMobileViewport"
        :sections-accordion="!isMobileViewport"
        :active-item-id="activeTabId"
        @item-click="activateTab($event.id)"
        @link-click="openModule($event.event, $event.item)"
      />

      <main class="portal-main">
        <div id="portal-panel-home" v-show="activeTabId === 'home'" class="portal-content" role="tabpanel" aria-labelledby="portal-tab-home">
          <div v-if="loading" class="portal-state-card" role="status">
            <LayoutGrid class="portal-state-icon is-loading" aria-hidden="true" />
            <span>正在进入门户...</span>
          </div>

          <div v-else-if="error" class="portal-error-card" role="alert">
            <span>{{ error }}</span>
          </div>

          <template v-else>
            <section class="portal-overview-grid" aria-label="门户工作区">
              <PortalApprovalPanel :data="approvals.data.value" :loading="approvals.loading.value"
                :error="approvals.error.value" :available="approvalAvailable" @refresh="approvals.refresh" @open="openApprovalWorkspace" @record="openApprovalRecord" />

              <article class="portal-panel portal-notice-panel" aria-labelledby="notice-panel-title">
                <header class="portal-panel-header">
                  <div class="portal-panel-title">
                    <span class="portal-panel-icon is-amber" aria-hidden="true">
                      <Megaphone />
                    </span>
                    <div>
                      <h2 id="notice-panel-title">通知公告</h2>
                      <p>企业信息发布</p>
                    </div>
                  </div>
                  <span class="portal-panel-more">更多</span>
                </header>
                <div class="portal-empty-state portal-empty-state-compact">
                  <Megaphone class="portal-empty-icon" aria-hidden="true" />
                  <strong>通知公告功能预留中</strong>
                  <span>公告内容上线后将在这里显示</span>
                </div>
              </article>
            </section>

            <PortalApprovalLauncher :data="approvals.data.value" :loading="approvals.loading.value"
              :error="approvals.error.value" :available="approvalAvailable" @refresh="approvals.refresh" @open="openApprovalWorkspace" @start="openApprovalRecord" />

            <section class="portal-app-categories" aria-label="应用分类">
              <div class="portal-category-tabs" aria-label="应用分类选项">
                <button
                  v-for="category in applicationCategories"
                  :id="`category-tab-${category.id}`"
                  :key="category.id"
                  type="button"
                  class="portal-category-tab"
                  :class="{ 'is-active': activeCategory?.id === category.id }"
                  :aria-pressed="activeCategory?.id === category.id ? 'true' : 'false'"
                  :aria-controls="`category-panel-${category.id}`"
                  :data-ai-action="`portal.category.select.${category.id}`"
                  @click="selectCategory(category.id)"
                >
                  <span>{{ category.label }}</span>
                  <small v-if="isMobileViewport">{{ category.apps.length }} 个应用</small>
                </button>
              </div>

              <section
                v-if="activeCategory"
                :id="`category-panel-${activeCategory.id}`"
                class="portal-app-category"
                :aria-labelledby="`category-tab-${activeCategory.id}`"
              >
                <div class="portal-subsection">
                  <div class="portal-subsection-header">
                    <span class="portal-subsection-title">
                      <LayoutGrid aria-hidden="true" />
                      应用
                    </span>
                  </div>
                  <div v-if="activeCategory.apps.length" class="portal-app-grid">
                    <template v-for="item in activeCategory.apps" :key="item.id">
                      <a
                        v-if="!item.disabled"
                        :href="item.href"
                        :target="item.target"
                        :rel="item.target === '_blank' ? 'noopener noreferrer' : undefined"
                        class="portal-app-card"
                        :data-ai-action="`portal.module.open.${item.id}`"
                        :aria-label="`打开${item.label}`"
                        @click="openModule($event, item)"
                      >
                        <span class="portal-app-icon" aria-hidden="true">
                          <component :is="item.icon" />
                        </span>
                        <span class="portal-app-copy">
                          <strong>{{ item.label }}</strong>
                          <span>{{ item.description }}</span>
                          <small v-if="item.statusLabel">{{ item.statusLabel }}</small>
                        </span>
                        <ArrowUpRight class="portal-app-arrow" aria-hidden="true" />
                      </a>
                      <div
                        v-else
                        class="portal-app-card is-disabled"
                        :class="{ 'is-placeholder': item.isPlaceholder }"
                        :aria-label="item.isPlaceholder ? item.label : `${item.label}暂不可用`"
                      >
                        <span class="portal-app-icon" aria-hidden="true">
                          <component :is="item.icon" />
                        </span>
                        <span class="portal-app-copy">
                          <strong>{{ item.label }}</strong>
                          <span v-if="item.description">{{ item.description }}</span>
                          <small v-if="!item.isPlaceholder">入口暂未配置</small>
                        </span>
                      </div>
                    </template>
                  </div>
                  <div v-else class="portal-inline-empty">暂无应用</div>
                </div>

                <div class="portal-subsection portal-flow-subsection">
                  <div class="portal-subsection-header">
                    <span class="portal-subsection-title">
                      <Workflow aria-hidden="true" />
                      流程
                    </span>
                    <span class="portal-subsection-note">暂未配置</span>
                  </div>
                  <div class="portal-inline-empty">暂无流程</div>
                </div>
              </section>
            </section>
          </template>

          <section class="portal-mobile-shortcuts" aria-label="应用导航">
            <a
              v-for="item in navItems"
              :key="`mobile-${item.id}`"
              :href="item.href || item.path || undefined"
              :target="item.target"
              :rel="item.target === '_blank' ? 'noopener noreferrer' : undefined"
              class="portal-mobile-shortcut"
              :class="{ 'is-disabled': item.disabled }"
              :aria-disabled="item.disabled ? 'true' : undefined"
              @click="item.id !== 'home' && openModule($event, item)"
            >
              <component :is="item.icon" aria-hidden="true" />
              <span>{{ item.label }}</span>
            </a>
          </section>
        </div>
        <section
          v-for="item in isMobileViewport ? [] : openTabItems"
          :id="`portal-panel-${item.id}`"
          :key="`panel-${item.id}`"
          v-show="activeTabId === item.id"
          class="portal-frame-panel"
          role="tabpanel"
          :aria-labelledby="`portal-tab-${item.id === 'form-designer' && approvalEditorState.open && approvalEditorState.active ? APPROVAL_EDITOR_TAB_ID : item.id}`"
        >
          <div v-if="!loadedFrames[item.id]" class="portal-frame-loading" role="status">正在打开{{ item.label }}...</div>
          <iframe
            :id="`portal-frame-${item.id}`"
            :src="item.id === 'feedback' ? (feedbackEntryPath || item.href) : (appFrameEntryPaths[item.id] || item.href)"
            :title="`${item.label}应用`"
            data-portal-embed="true"
            :data-portal-dingtalk="isDingTalkEnvironment() ? 'true' : null"
            @load="handleFrameLoad($event, item.id)"
          />
        </section>
      </main>
    </div>
    <Teleport to="body">
      <div
        v-if="tabMenu"
        id="portal-tab-menu"
        class="portal-tab-menu"
        role="menu"
        :aria-label="`${openTabItems.find((item) => item.id === tabMenu.id)?.label || '应用'}操作`"
        :style="{ left: `${tabMenu.x}px`, top: `${tabMenu.y}px` }"
      >
        <p class="portal-tab-last-used-at">{{ formatTabLastUsedTime(tabMenu.id) }}</p>
        <button ref="tabMenuCloseButton" type="button" role="menuitem" @click="closeTabFromMenu">关闭</button>
      </div>
    </Teleport>
    <div v-if="pendingCloseTab" class="portal-close-backdrop">
      <section
        class="portal-close-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="portal-close-title"
        aria-describedby="portal-close-description"
        @keydown="handleCloseDialogKeydown"
      >
        <h2 id="portal-close-title">是否放弃修改</h2>
        <p id="portal-close-description">{{ pendingReplacementTabId ? `打开${workspaceItems.find((item) => item.id === pendingReplacementTabId)?.label}需要关闭${pendingCloseTab.label}，可能丢失未保存的内容。` : `关闭${pendingCloseTab.label}可能丢失未保存的内容。` }}</p>
        <div class="portal-close-actions">
          <button ref="closeCancelButton" type="button" @click="cancelCloseTab">继续编辑</button>
          <button type="button" class="is-danger" @click="confirmCloseTab">确认关闭</button>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.portal-app {
  min-height: 100vh;
  background: #eef3f9;
  color: #0f172a;
}

.portal-workspace-tabs {
  display: flex;
  min-width: 0;
  height: 36px;
  flex: 1 1 0;
  align-items: center;
  gap: 0;
  overflow-x: auto;
  margin: 0 16px;
  scrollbar-width: thin;
  user-select: none;
}

.portal-workspace-tab {
  position: relative;
  display: inline-flex;
  max-width: 190px;
  height: 32px;
  flex: 0 0 auto;
  align-items: center;
  border: 1px solid #cbd5e1;
  border-radius: 0;
  background: #f8fafc;
  color: #475569;
}

.portal-workspace-tab:not(:first-child) { margin-left: -1px; }
.portal-workspace-tab:first-child { border-radius: 4px 0 0 4px; }
.portal-workspace-tab:last-child { border-radius: 0 4px 4px 0; }
.portal-workspace-tab:only-child { border-radius: 4px; }

.portal-workspace-tab.is-active {
  z-index: 1;
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.portal-workspace-tab:hover:not(.is-active) {
  z-index: 2;
  border-color: #94a3b8;
  background: #ffffff;
}

.portal-workspace-tab.is-dragging { opacity: 0.55; }
.portal-workspace-tab.drop-before { box-shadow: -3px 0 #2563eb; }
.portal-workspace-tab.drop-after { box-shadow: 3px 0 #2563eb; }

.portal-workspace-tab > button[role="tab"] {
  display: inline-flex;
  min-width: 0;
  flex: 1 1 auto;
  height: 30px;
  align-items: center;
  gap: 7px;
  border: 0;
  background: transparent;
  padding: 0 10px;
  color: inherit;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
  font-weight: 650;
}

.portal-workspace-tab > button[role="tab"] { touch-action: pan-y; cursor: grab; }
.portal-workspace-tab.is-dragging > button[role="tab"] { cursor: grabbing; }

.portal-workspace-tab > button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: -2px;
}

.portal-workspace-tab > button svg {
  width: 15px;
  height: 15px;
  flex: 0 0 auto;
}

.portal-workspace-tab > button span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.portal-tab-close {
  display: inline-flex;
  width: 22px;
  height: 22px;
  flex: 0 0 22px;
  align-items: center;
  justify-content: center;
  margin-right: 4px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
  opacity: 1;
}

.portal-tab-close svg {
  width: 14px;
  height: 14px;
}

.portal-workspace-tab > button:disabled { cursor: wait; opacity: .55; }
.portal-approval-editor-tab > button[role="tab"]:not(:disabled) { cursor: pointer; }

.portal-tab-close:hover,
.portal-tab-close:focus-visible {
  background: #e2e8f0;
  color: #0f172a;
}

.portal-tab-close:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 1px;
}

.portal-tab-menu {
  position: fixed;
  z-index: 90;
  min-width: 230px;
  padding: 4px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #ffffff;
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.14);
}

.portal-tab-last-used-at {
  margin: 0;
  padding: 6px 10px 4px;
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}

.portal-tab-menu button {
  width: 100%;
  min-height: 34px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 6px 10px;
  text-align: left;
  color: #dc2626;
  cursor: pointer;
  font: inherit;
  font-size: 13px;
}

.portal-tab-menu button:hover,
.portal-tab-menu button:focus-visible {
  outline: none;
  background: #fef2f2;
}

.portal-shell :deep(.platform-sidebar.is-fixed) {
  top: 56px;
}

.portal-shell :deep(.portal-home-sidebar .platform-sidebar-title strong) {
  font-size: 18px;
  line-height: 24px;
}

@media (min-width: 768px) {
  .portal-shell :deep(.portal-home-sidebar) {
    width: var(--portal-sidebar-width);
    min-width: var(--portal-sidebar-width);
  }

  .portal-shell :deep(.portal-home-sidebar .platform-sidebar-nav) {
    scrollbar-width: none;
  }

  .portal-shell :deep(.portal-home-sidebar .platform-sidebar-nav::-webkit-scrollbar) {
    display: none;
  }

  .portal-shell :deep(.portal-home-sidebar .platform-sidebar-section) {
    flex-shrink: 0;
  }
}

.portal-shell {
  --portal-sidebar-width: 240px;
  min-height: 100vh;
}

.portal-main {
  min-width: 0;
  padding-top: 56px;
  padding-left: var(--portal-sidebar-width);
}

.portal-shell.is-app-active .portal-main {
  padding-left: 0;
}

.portal-frame-panel {
  position: relative;
  height: calc(100vh - 56px);
  height: calc(100dvh - 56px);
  min-height: 320px;
  background: #ffffff;
}

.portal-frame-panel iframe {
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
}

.portal-frame-loading {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  background: #ffffff;
  color: #64748b;
  font-size: 14px;
}

.portal-close-backdrop {
  position: fixed;
  inset: 0;
  z-index: 170;
  display: grid;
  place-items: center;
  background: rgba(15, 23, 42, 0.4);
  padding: 16px;
}

.portal-close-dialog {
  width: min(100%, 400px);
  border: 1px solid #dbe3ee;
  border-radius: 12px;
  background: #ffffff;
  padding: 24px;
  box-shadow: 0 16px 36px rgba(15, 23, 42, 0.16);
}

.portal-close-dialog h2 {
  margin: 0;
  font-size: 18px;
  line-height: 26px;
}

.portal-close-dialog p {
  margin: 10px 0 22px;
  color: #475569;
  font-size: 14px;
  line-height: 22px;
}

.portal-close-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.portal-close-actions button {
  min-height: 36px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  padding: 0 14px;
  color: #334155;
  cursor: pointer;
  font: inherit;
  font-size: 14px;
}

.portal-close-actions button:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.portal-close-actions button.is-danger {
  border-color: #dc2626;
  background: #dc2626;
  color: #ffffff;
}

.portal-content {
  width: min(1120px, calc(100% - 32px));
  margin: 0 auto;
  padding: 20px 0 12px;
}

.portal-state-card,
.portal-error-card {
  display: flex;
  min-height: 120px;
  align-items: center;
  justify-content: center;
  gap: 10px;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #ffffff;
  color: #64748b;
  font-size: 14px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.portal-state-icon {
  width: 18px;
  height: 18px;
  color: #2563eb;
}

.portal-state-icon.is-loading {
  animation: portal-spin 1s linear infinite;
}

.portal-error-card {
  border-color: #fecdd3;
  background: #fff1f2;
  color: #be123c;
}

.portal-overview-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.7fr) minmax(300px, 0.8fr);
  gap: 12px;
}

.portal-panel {
  min-height: 286px;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.portal-panel-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 20px 20px 14px;
}

.portal-panel-title {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}

.portal-panel-title h2 {
  margin: 0;
  color: #0f172a;
  font-size: 16px;
  font-weight: 800;
  line-height: 22px;
}

.portal-panel-title p {
  margin: 2px 0 0;
  color: #94a3b8;
  font-size: 12px;
  line-height: 16px;
}

.portal-panel-icon {
  display: inline-flex;
  width: 36px;
  height: 36px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
}

.portal-panel-icon svg {
  width: 18px;
  height: 18px;
}

.portal-panel-icon.is-blue {
  background: #eff6ff;
  color: #2563eb;
}

.portal-panel-icon.is-amber {
  background: #fff7ed;
  color: #d97706;
}

.portal-panel-more {
  flex: 0 0 auto;
  padding-top: 3px;
  color: #94a3b8;
  font-size: 12px;
  line-height: 20px;
}

.portal-approval-tabs {
  display: flex;
  gap: 24px;
  padding: 8px 20px 0;
  border-bottom: 1px solid #eef2f7;
  color: #94a3b8;
  font-size: 13px;
  white-space: nowrap;
}

.portal-approval-tabs span {
  position: relative;
  display: inline-flex;
  min-height: 36px;
  align-items: center;
}

.portal-approval-tabs span.is-active {
  color: #2563eb;
  font-weight: 700;
}

.portal-approval-tabs span.is-active::after {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 2px;
  border-radius: 999px;
  background: #2563eb;
  content: "";
}

.portal-empty-state {
  display: flex;
  min-height: 190px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 20px;
  color: #94a3b8;
  text-align: center;
}

.portal-empty-state-compact {
  min-height: 212px;
}

.portal-empty-icon {
  width: 34px;
  height: 34px;
  margin-bottom: 6px;
  color: #cbd5e1;
}

.portal-empty-state strong {
  color: #64748b;
  font-size: 13px;
  font-weight: 700;
  line-height: 20px;
}

.portal-empty-state span {
  font-size: 12px;
  line-height: 18px;
}

.portal-app-categories {
  margin-top: 16px;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #ffffff;
  padding: 20px 20px 22px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}

.portal-category-count,
.portal-subsection-note {
  color: #94a3b8;
  font-size: 12px;
  line-height: 18px;
}

.portal-category-tabs {
  display: flex;
  gap: 28px;
  overflow-x: auto;
  border-bottom: 1px solid #dbe3ee;
  padding: 0;
  color: #94a3b8;
  font-size: 14px;
  white-space: nowrap;
}

.portal-category-tab {
  position: relative;
  display: inline-flex;
  min-height: 44px;
  align-items: center;
  gap: 8px;
  border: 0;
  background: transparent;
  padding: 0 2px;
  color: inherit;
  cursor: pointer;
  font: inherit;
}

.portal-category-tab:focus-visible {
  border-radius: 4px;
  outline: 2px solid rgba(37, 99, 235, 0.3);
  outline-offset: 2px;
}

.portal-category-tab span {
  font-weight: 800;
}

.portal-category-tab small {
  color: #94a3b8;
  font-size: 12px;
  font-weight: 700;
  line-height: 18px;
}

.portal-category-tab.is-active {
  color: #2563eb;
}

.portal-category-tab.is-active::after {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  height: 2px;
  border-radius: 999px;
  background: #2563eb;
  content: "";
}

.portal-app-category {
  padding: 18px 0 22px;
}

.portal-subsection + .portal-subsection {
  margin-top: 16px;
}

.portal-subsection-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 8px;
}

.portal-subsection-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #334155;
  font-size: 13px;
  font-weight: 800;
  line-height: 20px;
}

.portal-subsection-title svg {
  width: 15px;
  height: 15px;
  color: #2563eb;
}

.portal-app-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.portal-app-card {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: 82px;
  align-items: center;
  gap: 12px;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #ffffff;
  padding: 14px 34px 14px 14px;
  color: inherit;
  text-decoration: none;
  transition: border-color 0.16s ease, box-shadow 0.16s ease, transform 0.16s ease;
}

.portal-app-card:not(.is-placeholder):hover,
.portal-app-card:focus-visible {
  border-color: #93c5fd;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.1);
  outline: 0;
  transform: translateY(-1px);
}

.portal-app-card.is-disabled {
  cursor: not-allowed;
  opacity: 0.62;
}

.portal-app-icon {
  display: inline-flex;
  width: 38px;
  height: 38px;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #eff6ff;
  color: #0284c7;
}

.portal-app-icon svg {
  width: 19px;
  height: 19px;
}

.portal-app-copy {
  display: block;
  min-width: 0;
}

.portal-app-copy strong,
.portal-app-copy span,
.portal-app-copy small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.portal-app-copy strong {
  color: #0f172a;
  font-size: 14px;
  font-weight: 800;
  line-height: 20px;
}

.portal-app-copy span {
  margin-top: 2px;
  color: #64748b;
  font-size: 12px;
  line-height: 18px;
}

.portal-app-copy small {
  width: fit-content;
  max-width: 100%;
  margin-top: 4px;
  border-radius: 4px;
  background: #f1f5f9;
  padding: 1px 5px;
  color: #64748b;
  font-size: 10px;
  font-weight: 700;
  line-height: 15px;
}

.portal-app-arrow {
  position: absolute;
  right: 12px;
  width: 15px;
  height: 15px;
  color: #94a3b8;
}

.portal-app-card:hover .portal-app-arrow,
.portal-app-card:focus-visible .portal-app-arrow {
  color: #2563eb;
}

.portal-inline-empty {
  display: flex;
  min-height: 48px;
  align-items: center;
  border: 1px dashed #cbd5e1;
  border-radius: 6px;
  background: rgba(248, 250, 252, 0.72);
  padding: 0 14px;
  color: #94a3b8;
  font-size: 12px;
}

.portal-flow-subsection .portal-subsection-title svg {
  color: #64748b;
}

.portal-mobile-shortcuts {
  display: none;
}

@keyframes portal-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 1100px) {
  .portal-content {
    width: min(100% - 24px, 960px);
  }

  .portal-app-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 767px) {
  .portal-main {
    padding-top: calc(46px + env(safe-area-inset-top));
    padding-left: 0;
  }

  .portal-content {
    width: calc(100% - 24px);
    padding-top: 12px;
  }

  .portal-overview-grid {
    grid-template-columns: 1fr;
  }

  .portal-panel {
    min-height: 250px;
  }

  .portal-approval-tabs {
    gap: 14px;
    overflow-x: auto;
  }

  .portal-app-categories {
    padding: 16px 12px 18px;
  }

  .portal-category-tabs {
    gap: 18px;
  }

  .portal-app-grid {
    grid-template-columns: 1fr;
  }

  .portal-mobile-shortcuts {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
    margin-top: 20px;
  }

  .portal-mobile-shortcut {
    display: flex;
    min-height: 44px;
    align-items: center;
    gap: 8px;
    border: 1px solid #dbe3ee;
    border-radius: 8px;
    background: #ffffff;
    padding: 0 12px;
    color: #475569;
    font-size: 13px;
    font-weight: 700;
    text-decoration: none;
  }

  .portal-mobile-shortcut svg {
    width: 16px;
    height: 16px;
    flex: 0 0 auto;
    color: #2563eb;
  }

  .portal-mobile-shortcut span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .portal-mobile-shortcut.is-disabled {
    cursor: not-allowed;
    opacity: 0.55;
  }
}
</style>
