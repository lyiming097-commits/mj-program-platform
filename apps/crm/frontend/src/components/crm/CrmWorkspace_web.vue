<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  BriefcaseBusiness,
  BookOpen,
  ChartNoAxesCombined,
  FileSearch,
  LayoutDashboard,
  MapPinned,
  Settings,
  TrendingUp,
  Users,
} from "@lucide/vue";
import { PlatformSidebar, PlatformSoftwareSuggestions, PlatformUnsavedChangesDialog, isSoftwareSuggestionsPath, useSoftwareSuggestionsContext, useSoftwareSuggestionsGuard, useSoftwareSuggestionsTabNavigation } from "@platform-ui";
import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
import { LOGIN_SESSION_CHANGE_EVENT, hasLoginSessionIdentity, loadLoginSession, saveLoginSession } from "@/session";
import { loadCurrentCrmPermission, loadProcurementAnnouncements } from "@/components/crm/crm-api_web";

const CrmCustomerManagement = defineAsyncComponent(() => import("@/components/crm/CrmCustomerManagement_web.vue"));
const CrmCustomerCompletionQueue = defineAsyncComponent(() => import("@/components/crm/CrmCustomerCompletionQueue_web.vue"));
const completionCustomerName = ref("");
const CrmHome = defineAsyncComponent(() => import("@/components/crm/CrmHome_web.vue"));
const CrmDashboard = defineAsyncComponent(() => import("@/components/crm/CrmDashboard_web.vue"));
const CrmOpportunityFunnel = defineAsyncComponent(() => import("@/components/crm/CrmOpportunityFunnel_web.vue"));
const CrmProductStatistics = defineAsyncComponent(() => import("@/components/crm/CrmProductStatistics_web.vue"));
const CrmSolutionProductStats = defineAsyncComponent(() => import("@/components/crm/CrmSolutionProductStats_web.vue"));
const CrmPermissionSettings = defineAsyncComponent(() => import("@/components/crm/CrmPermissionSettings_web.vue"));
const CrmSpecialPriceSettings = defineAsyncComponent(() => import("@/components/crm/CrmSpecialPriceSettings_web.vue"));
const CrmCompanyAttendanceRules = defineAsyncComponent(() => import("@/components/crm/CrmCompanyAttendanceRules_web.vue"));
const CrmAnnualAssessment = defineAsyncComponent(() => import("@/components/crm/CrmAnnualAssessment_web.vue"));
const CrmExpenseSettings = defineAsyncComponent(() => import("@/components/crm/CrmExpenseSettings_web.vue"));
const CrmProcurementIntelligence = defineAsyncComponent(() => import("@/components/crm/CrmProcurementIntelligence_web.vue"));
const CrmProcurementMyPending = defineAsyncComponent(() => import("@/components/crm/CrmProcurementMyPending_web.vue"));
const CrmProcurementProcessReport = defineAsyncComponent(() => import("@/components/crm/CrmProcurementProcessReport_web.vue"));
const CrmProcurementRuleSettings = defineAsyncComponent(() => import("@/components/crm/CrmProcurementRuleSettings_web.vue"));
const CrmEmployeeManagement = defineAsyncComponent(() => import("@/components/crm/CrmEmployeeManagement_web.vue"));
const CrmSalesTerritories = defineAsyncComponent(() => import("@/components/crm/CrmSalesTerritories_web.vue"));
const territoryUserId = ref("");
const CrmVisitManagement = defineAsyncComponent(() => import("@/components/crm/CrmVisitManagement_web.vue"));
const CrmWorkLogManagement = defineAsyncComponent(() => import("@/components/crm/CrmWorkLogManagement_web.vue"));
const CrmQuestionAnswers = defineAsyncComponent(() => import("@/components/crm/CrmQuestionAnswers_web.vue"));

const suggestionsNavGroup = { id: "suggestions", label: "优化建议", icon: BookOpen, tabs: [{ id: "software-suggestions", label: "优化建议" }] };
const baseNavGroups = [
  {
    id: "home",
    label: "工作中台",
    icon: LayoutDashboard,
    component: CrmHome,
    tabs: [{ id: "crm-home", label: "工作中台" }],
  },
  {
    id: "salesperson-info",
    label: "员工管理",
    shortLabel: "员工",
    icon: Users,
    component: CrmEmployeeManagement,
    tabs: [
      { id: "crm-salesperson-info", label: "区域分配" },
    ],
  },
  {
    id: "customers",
    label: "客户管理",
    shortLabel: "客户",
    icon: Users,
    component: CrmCustomerManagement,
    tabs: [
      { id: "crm-customer-map", label: "渠道地图" },
      { id: "crm-customer-list", label: "客户列表" },
      { id: "crm-customer-completion", label: "待完善客户", component: CrmCustomerCompletionQueue },
      { id: "crm-customer-category", label: "分类管理" },
    ],
  },
  {
    id: "visits",
    label: "拜访管理",
    shortLabel: "拜访",
    icon: MapPinned,
    component: CrmVisitManagement,
    tabs: [
      { id: "crm-visit-calendar", label: "拜访记录" },
      { id: "crm-visit-list", label: "拜访明细" },
      { id: "crm-visit-view", label: "拜访视图" },
      { id: "crm-visit-work-logs", label: "工作日志", component: CrmWorkLogManagement },
      { id: "crm-visit-attendance-settings", label: "考勤组设置" },
    ],
  },
  {
    id: "dashboard",
    label: "数据看板",
    shortLabel: "看板",
    icon: ChartNoAxesCombined,
    component: CrmDashboard,
    tabs: [
      { id: "crm-dashboard", label: "数据看板" },
    ],
  },
  {
    id: "procurement-intelligence",
    label: "招采情报",
    shortLabel: "招采",
    icon: FileSearch,
    component: CrmProcurementIntelligence,
    tabs: [
      { id: "crm-procurement-my-pending", label: "我的待处理", procurementStatus: "招采情报池", countKey: "我的待处理", component: CrmProcurementMyPending },
      { id: "crm-procurement-intelligence-pool", label: "招采情报池", procurementStatus: "招采情报池" },
      { id: "crm-procurement-process-report", label: "处理情况", component: CrmProcurementProcessReport },
      { id: "crm-procurement-my-rules", label: "我的规则", component: CrmProcurementRuleSettings },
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
      { id: "crm-solution-product-stats", label: "方案产品统计", component: CrmSolutionProductStats },
      { id: "crm-product-statistics", label: "商品统计", component: CrmProductStatistics },
    ],
  },
  {
    id: "question-answer",
    label: "一问一答",
    shortLabel: "问答",
    icon: BookOpen,
    component: CrmQuestionAnswers,
    tabs: [{ id: "crm-question-answers", label: "一问一答" }],
  },
];

const session = ref(loadLoginSession());
const CRM_WORKSPACE_LEAVE_EVENT = "mj-crm-request-leave";
const CRM_PERMISSION_TIMEOUT_MS = 15_000;
const permissionLoading = ref(true);
const permissionError = ref("");
let permissionRequest = null;
const crmPermission = ref({
  canAccessCrm: Boolean(session.value?.canAccessCrm || session.value?.canManageCrm),
  canManageCrm: Boolean(session.value?.canManageCrm),
  canManageSalesOrg: Boolean(session.value?.canManageSalesOrg),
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
  label: "基础设置",
  shortLabel: "基础设置",
  icon: Settings,
  component: CrmPermissionSettings,
  tabs: [
    { id: "crm-sales-org-management", label: "组织管理" },
    { id: "crm-sales-territories", label: "区域分配", component: CrmSalesTerritories },
    { id: "crm-permission-settings", label: "权限设置" },
    { id: "crm-special-price-settings", label: "特价设置", component: CrmSpecialPriceSettings },
    { id: "crm-company-attendance-rules", label: "考勤规则", component: CrmCompanyAttendanceRules },
    { id: "crm-annual-assessment", label: "考核设置", component: CrmAnnualAssessment },
    { id: "crm-expense-category-settings", label: "费用设置", component: CrmExpenseSettings },
  ],
};

const salesSettingsTabIds = ["crm-sales-org-management", "crm-sales-territories"];
const lastSalesSettingsTabId = ref(salesSettingsTabIds[0]);
const settingsPrimaryTabs = computed(() => [
  { id: "crm-sales-management", label: "销售管理" },
  ...settingsNavGroup.tabs.filter(tab => !salesSettingsTabIds.includes(tab.id)),
].filter(tab => tab.id === "crm-sales-management" || crmPermission.value.canManageCrm));

function hasStandardCrmPermission(permissionData) {
  const permission = permissionData?.permission || "";
  return Boolean(permissionData?.canManageCrm || permission === "admin" || permission === "user");
}

function hasAttendanceLimitedPermission(permissionData) {
  if (hasStandardCrmPermission(permissionData)) return false;
  return Boolean(
    permissionData?.hasAttendancePermission
    || permissionData?.canViewAllVisits
    || permissionData?.attendanceOnly
    || permissionData?.permission === "attendance",
  );
}

function hasOpportunityLimitedPermission(permissionData) {
  if (hasStandardCrmPermission(permissionData)) return false;
  return Boolean(
    permissionData?.hasOpportunityReadOnlyPermission
    || permissionData?.canViewAllOpportunities
    || permissionData?.opportunityReadOnly
    || permissionData?.permission === "opportunity",
  );
}

function hasSolutionLimitedPermission(permissionData) {
  if (hasStandardCrmPermission(permissionData)) return false;
  return Boolean(
    permissionData?.hasSolutionPermission
    || permissionData?.solutionOnly
    || permissionData?.permission === "solution",
  );
}

function limitedNavGroupsForPermission(permissionData) {
  const groups = [];
  if (hasAttendanceLimitedPermission(permissionData)) {
    groups.push(attendanceVisitNavGroup());
  }
  if (hasOpportunityLimitedPermission(permissionData)) {
    groups.push(opportunityReadOnlyNavGroup());
  }
  if (hasSolutionLimitedPermission(permissionData) && !groups.some((group) => group.id === "opportunities")) {
    groups.push(solutionOpportunityNavGroup());
  }
  if (groups.length) {
    groups.unshift(baseNavGroups.find((group) => group.id === "dashboard"));
    groups.push(baseNavGroups.find((group) => group.id === "question-answer"));
  }
  return groups;
}

function standardNavGroupsForPermission() {
  return baseNavGroups;
}

const navGroups = computed(() => {
  if (!crmPermission.value.canAccessCrm && crmPermission.value.canManageSalesOrg) {
    return [{ ...settingsNavGroup, tabs: settingsNavGroup.tabs.filter(tab => salesSettingsTabIds.includes(tab.id)) }];
  }
  if (crmPermission.value.canManageCrm) {
    return [...baseNavGroups, settingsNavGroup, suggestionsNavGroup];
  }
  const limitedGroups = limitedNavGroupsForPermission(crmPermission.value);
  const managementGroups = crmPermission.value.canManageSalesOrg
    ? [{ ...settingsNavGroup, tabs: settingsNavGroup.tabs.filter(tab => salesSettingsTabIds.includes(tab.id)) }] : [];
  if (limitedGroups.length) {
    return [...limitedGroups, ...managementGroups, suggestionsNavGroup];
  }
  return [...standardNavGroupsForPermission(), ...managementGroups, suggestionsNavGroup].map((group) => (
    group.id === "customers"
      ? { ...group, tabs: group.tabs.filter((tab) => tab.id !== "crm-customer-category") }
      : group
  ));
});

function attendanceVisitNavGroup() {
  const visitsGroup = baseNavGroups.find((group) => group.id === "visits");
  return {
    ...visitsGroup,
    tabs: [...visitsGroup.tabs.filter((tab) => [
      "crm-visit-list",
      "crm-visit-calendar",
      "crm-visit-work-logs",
      "crm-visit-abnormal",
      "crm-visit-view",
    ].includes(tab.id)),
      { id: "crm-visit-abnormal", label: "异常管理" },
      visitsGroup.tabs.find(tab => tab.id === "crm-visit-attendance-settings"),
    ],
  };
}

function opportunityReadOnlyNavGroup() {
  const opportunitiesGroup = baseNavGroups.find((group) => group.id === "opportunities");
  return {
    ...opportunitiesGroup,
    tabs: opportunitiesGroup.tabs.filter((tab) => [
      "crm-opportunity-overview",
      "crm-opportunity-list",
      "crm-solution-product-stats",
    ].includes(tab.id)),
  };
}

function solutionOpportunityNavGroup() {
  return baseNavGroups.find((group) => group.id === "opportunities");
}

const initialQaPage = new URLSearchParams(window.location.search).has("qa");
const activeGroupId = ref(isSoftwareSuggestionsPath("crm") ? "suggestions" : initialQaPage ? "question-answer" : baseNavGroups[0].id);
const { suggestionsRef, suggestionsDirty, suggestionsBusy, suggestionsConfirmOpen, requestSuggestionsAction, interceptSuggestionsAction, cancelSuggestionsLeave, confirmSuggestionsLeave } = useSoftwareSuggestionsGuard();
const activeTabId = ref(initialQaPage ? "crm-question-answers" : baseNavGroups[0].tabs[0].id);
const activeComponentRef = ref(null);
const opportunityDrawerHostRef = ref(null);
const settingsDirty = ref(false);
const discardConfirmOpen = ref(false);
const pendingNavigation = ref(null);
const ruleSettingsDrawerOpen = ref(false);
const ruleSettingsDrawerDirty = ref(false);
const ruleSettingsDrawerRef = ref(null);
const ruleSettingsDrawerRootRef = ref(null);
let ruleSettingsDrawerTrigger = null;
const procurementStatusCounts = ref({
  我的待处理: 0,
  招采情报池: 0,
});
const procurementStatusCountsLoading = ref(false);

const activeGroup = computed(() => navGroups.value.find((item) => item.id === activeGroupId.value) || navGroups.value[0]);
const crmSidebarItems = computed(() => navGroups.value.map((group) => ({
  ...group,
  badge: group.id === "procurement-intelligence" ? procurementNavCountLabel() : "",
})));
const activeComponent = computed(() => activeTab.value.component || activeGroup.value.component);
const activeTabs = computed(() => activeGroup.value.tabs);
const activeTab = computed(() => activeTabs.value.find((item) => item.id === activeTabId.value) || activeTabs.value[0]);
const salesSettingsActive = computed(() => activeGroup.value.id === "settings" && salesSettingsTabIds.includes(activeTab.value.id));
const mainVisitTabs = new Set(["crm-visit-calendar", "crm-visit-list"]);
const otherVisitTabs = computed(() => activeGroup.value.id === "visits" ? activeTabs.value.filter(tab => !mainVisitTabs.has(tab.id)) : []);
const headerTabs = computed(() => {
  if (activeGroup.value.id === "settings") return settingsPrimaryTabs.value;
  if (activeGroup.value.id === "visits") return activeTabs.value.filter(tab => mainVisitTabs.has(tab.id));
  return activeTabs.value;
});
const activeHeaderTabId = computed(() => salesSettingsActive.value ? "crm-sales-management" : activeTab.value.id);
const salesSettingsTabs = computed(() => settingsNavGroup.tabs.filter(tab => salesSettingsTabIds.includes(tab.id)));
const componentProps = computed(() => {
  return {
    subPage: activeTab.value.id,
    procurementProcessStatus: activeTab.value.procurementStatus || "",
    procurementCountKey: activeTab.value.countKey || activeTab.value.procurementStatus || "",
    crmDepartments: crmPermission.value.crmDepartments || [],
    enabledCrmDepartments: crmPermission.value.enabledCrmDepartments || [],
    crmPermission: crmPermission.value,
    personalOnly: activeTab.value.id === "crm-procurement-my-rules",
    financeKind: activeTab.value.financeKind || "",
    initialOpportunityId: activeGroup.value.id === "opportunities" ? initialOpportunityId : "",
    ...(activeTab.value.id === "crm-sales-territories" ? { initialUserId: territoryUserId.value } : {}),
    ...(activeTab.value.id === "crm-visit-work-logs" ? { navigationTarget: "#crm-work-log-header" } : {}),
    ...(activeTab.value.id === "crm-customer-completion" ? { currentUserId: String(session.value?.userId || ""), initialCustomerName: completionCustomerName.value } : {}),
    ...(activeGroup.value.id === "question-answer" ? { navigationSuspended: discardConfirmOpen.value } : {}),
  };
});
const componentKey = computed(() => {
  const key = `${activeGroup.value.id}:${activeTab.value.id}`;
  return activeTab.value.id === 'crm-special-price-settings' ? `${key}:${session.value?.userId || ''}` : key;
});
const opportunityDrawerHostProps = computed(() => ({
  subPage: "crm-opportunity-list",
  crmDepartments: crmPermission.value.crmDepartments || [],
  enabledCrmDepartments: crmPermission.value.enabledCrmDepartments || [],
  crmPermission: crmPermission.value,
}));
const showOpportunityDrawerHost = computed(() => (
  activeGroup.value?.id === "opportunities"
  && ["crm-solution-product-stats", "crm-product-statistics"].includes(activeTab.value?.id)
));
const contentClass = computed(() => {
  if (activeTab.value.id === "crm-sales-territories") return "overflow-hidden";
  if (activeTab.value.id === "crm-sales-org-management") return "overflow-y-auto xl:overflow-hidden";
  if (activeGroup.value.id === "dashboard") {
    return "flex flex-col overflow-hidden bg-slate-100";
  }
  if (["home", "salesperson-info", "customers", "visits", "procurement-intelligence", "opportunities", "question-answer", "suggestions"].includes(activeGroup.value.id)) {
    return "overflow-hidden";
  }
  return "overflow-y-auto";
});
const contentPaddingClass = computed(() => (
  ["dashboard", "question-answer", "suggestions"].includes(activeGroup.value.id)
    ? "p-0"
    : "p-3 sm:p-4"
));
const canShowCrm = computed(() => crmPermission.value.canAccessCrm || crmPermission.value.canManageSalesOrg);

function activePageIsDirty() {
  if (ruleSettingsDrawerOpen.value && (
    ruleSettingsDrawerDirty.value
    || ruleSettingsDrawerRef.value?.hasPendingChanges?.()
  )) return true;
  if (activeGroupId.value === "settings" && settingsDirty.value) return true;
  return Boolean(activeComponentRef.value?.hasPendingChanges?.());
}

function handleBeforeUnload(event) {
  if (!activePageIsDirty()) return;
  event.preventDefault();
  event.returnValue = "";
}

function requestNavigation(action) {
  if (interceptSuggestionsAction(() => requestNavigation(action))) return;
  if (activeComponentRef.value?.isBusy?.()) return;
  const navigationAction = () => {
    closeRuleSettingsDrawerImmediately({ restoreFocus: false });
    action();
  };
  if (!ruleSettingsDrawerOpen.value && activeComponentRef.value?.requestLeave) {
    activeComponentRef.value.requestLeave(navigationAction);
    return;
  }
  if (!activePageIsDirty()) {
    navigationAction();
    return;
  }
  pendingNavigation.value = navigationAction;
  discardConfirmOpen.value = true;
}

function openTerritories(userId) {
  requestNavigation(() => {
    territoryUserId.value = userId;
    settingsDirty.value = false;
    activeGroupId.value = "settings";
    activeTabId.value = "crm-sales-territories";
  });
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

function handleRuleSettingsDrawerDirtyChange(dirty) {
  ruleSettingsDrawerDirty.value = Boolean(dirty);
}

async function openRuleSettingsDrawer(trigger) {
  if (!crmPermission.value.canManageCrm) return;
  ruleSettingsDrawerTrigger = trigger instanceof HTMLElement ? trigger : document.activeElement;
  ruleSettingsDrawerOpen.value = true;
  await nextTick();
  ruleSettingsDrawerRef.value?.focusInitialControl?.();
}

function closeRuleSettingsDrawerImmediately({ restoreFocus = true } = {}) {
  if (!ruleSettingsDrawerOpen.value) return;
  const trigger = ruleSettingsDrawerTrigger;
  ruleSettingsDrawerOpen.value = false;
  ruleSettingsDrawerDirty.value = false;
  ruleSettingsDrawerTrigger = null;
  if (restoreFocus) nextTick(() => trigger?.focus?.());
}

function requestCloseRuleSettingsDrawer() {
  const requestLeave = ruleSettingsDrawerRef.value?.requestLeave;
  if (typeof requestLeave === "function") {
    requestLeave(() => closeRuleSettingsDrawerImmediately());
    return;
  }
  closeRuleSettingsDrawerImmediately();
}

function handleRuleSettingsDrawerKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestCloseRuleSettingsDrawer();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = [...(ruleSettingsDrawerRootRef.value?.querySelectorAll(
    'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
  ) || [])].filter(element => !element.closest('[inert]') && element.getClientRects().length);
  if (!focusable.length) {
    event.preventDefault();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

function handleRuleSettingsDrawerSaved() {
  ruleSettingsDrawerDirty.value = false;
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
    canManageSalesOrg: Boolean(data.canManageSalesOrg),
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

onMounted(() => {
  window.addEventListener("beforeunload", handleBeforeUnload);
  window.addEventListener(CRM_WORKSPACE_LEAVE_EVENT, handleExternalLeaveRequest);
  window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
});
onBeforeUnmount(() => {
  permissionRequest?.abort();
  window.removeEventListener("beforeunload", handleBeforeUnload);
  window.removeEventListener(CRM_WORKSPACE_LEAVE_EVENT, handleExternalLeaveRequest);
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleLoginSessionChange);
});

const { navigateSuggestionsPage } = useSoftwareSuggestionsTabNavigation("crm", {
  activePage: activeGroupId, suggestionsRef, requestNavigation, defaultPage: baseNavGroups[0].id,
  commitPage(id) {
    const group = navGroups.value.find(item => item.id === id) || navGroups.value[0];
    if (activeGroupId.value !== group.id) activeComponentRef.value?.clearNavigationState?.();
    activeGroupId.value = group.id;
    activeTabId.value = group.tabs[0].id;
  },
});
function selectGroup(group) {
  if (activeGroupId.value === group.id) return;
  navigateSuggestionsPage(group.id);
}

function selectTab(tab) {
  if (activeTabId.value === tab.id) return;
  requestNavigation(() => {
    activeTabId.value = tab.id;
  });
}

function navigateFromHome({ groupId, tabId, customerName = "" } = {}) {
  const group = navGroups.value.find(item => item.id === groupId);
  const tab = group?.tabs.find(item => item.id === tabId);
  if (!group || !tab) return;
  requestNavigation(() => { completionCustomerName.value = customerName; activeGroupId.value = group.id; activeTabId.value = tab.id; });
}

function selectHeaderTab(tab) {
  if (tab.id === "crm-sales-management") {
    if (!salesSettingsActive.value) selectTab({ id: lastSalesSettingsTabId.value });
    return;
  }
  selectTab(tab);
}

watch(activeTabId, tabId => {
  if (tabId !== "crm-customer-completion") completionCustomerName.value = "";
  if (salesSettingsTabIds.includes(tabId)) lastSalesSettingsTabId.value = tabId;
});

function waitForComponentTick() {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

async function runOpportunityDrawerAction(methodName, payload = {}) {
  const opportunityId = String(payload.opportunityId || payload.id || "").trim();
  if (!opportunityId) return;
  for (let index = 0; index < 20; index += 1) {
    await nextTick();
    const handler = activeComponentRef.value?.[methodName] || opportunityDrawerHostRef.value?.[methodName];
    if (typeof handler === "function") {
      await handler(opportunityId);
      return;
    }
    await waitForComponentTick();
  }
}

async function openInitialOpportunityDetail() {
  if (!initialOpportunityId || initialOpportunityHandled) return;
  const group = navGroups.value.find((item) => item.id === "opportunities");
  if (!group) return;
  initialOpportunityHandled = true;
  activeGroupId.value = group.id;
  activeTabId.value = group.tabs.find((tab) => tab.id === "crm-opportunity-list")?.id || group.tabs[0]?.id || "";
}

function handleOpenOpportunityDetail(payload) {
  runOpportunityDrawerAction("openOpportunityDetailById", payload);
}

function handleOpenOpportunitySolutionProducts(payload) {
  runOpportunityDrawerAction("openOpportunitySolutionProductsById", payload);
}

function handleProcurementStatusUpdated(payload = {}) {
  loadProcurementStatusCounts();
  const processStatus = String(payload.processStatus || "").trim();
  if (processStatus === "无关联信息") return;
  if (activeTab.value?.procurementStatus === processStatus) return;
  const targetTab = activeTabs.value.find((tab) => tab.procurementStatus === processStatus);
  if (targetTab) {
    activeTabId.value = targetTab.id;
  }
}

function handleProcurementCountUpdated(payload = {}) {
  const countKey = String(payload.countKey || payload.processStatus || "").trim();
  if (!countKey || !(countKey in procurementStatusCounts.value)) return;
  procurementStatusCounts.value = {
    ...procurementStatusCounts.value,
    [countKey]: Number(payload.total || 0),
  };
}

function procurementTabCount(tab) {
  const key = typeof tab === "string" ? tab : (tab?.countKey || tab?.procurementStatus || "");
  return Number(procurementStatusCounts.value?.[key] || 0);
}

function procurementTabCountLabel(tab) {
  const count = procurementTabCount(tab);
  return count > 999 ? "999+" : String(count);
}

function procurementNavCountLabel() {
  const myPending = Number(procurementStatusCounts.value?.我的待处理 || 0);
  return String(Math.max(0, myPending));
}

async function loadProcurementStatusCounts() {
  if (procurementStatusCountsLoading.value) return;
  procurementStatusCountsLoading.value = true;
  try {
    const currentUserId = String(session.value?.userId || session.value?.id || "").trim();
    const [myPendingData, pendingPoolData] = await Promise.all([
      currentUserId
        ? loadProcurementAnnouncements({ processStatus: "招采情报池", pendingUserId: currentUserId, myPending: 1, offset: 0, limit: 1, countOnly: 1 })
        : Promise.resolve({ total: 0 }),
      loadProcurementAnnouncements({ processStatus: "招采情报池", offset: 0, limit: 1, countOnly: 1 }),
    ]);
    procurementStatusCounts.value = {
      我的待处理: Number(myPendingData.total || 0),
      招采情报池: Number(pendingPoolData.total || 0),
    };
  } catch {
    procurementStatusCounts.value = {
      我的待处理: 0,
      招采情报池: 0,
    };
  } finally {
    procurementStatusCountsLoading.value = false;
  }
}

watch(navGroups, (groups) => {
  if (!groups.some((group) => group.id === activeGroupId.value)) {
    activeGroupId.value = groups[0]?.id || "";
    activeTabId.value = groups[0]?.tabs?.[0]?.id || "";
    return;
  }
  const group = groups.find((item) => item.id === activeGroupId.value);
  if (group && !group.tabs.some((tab) => tab.id === activeTabId.value)) {
    activeTabId.value = group.tabs[0]?.id || "";
  }
});

watch(activeGroupId, (groupId) => {
  if (groupId === "procurement-intelligence") {
    loadProcurementStatusCounts();
  }
});

async function refreshCrmPermission({ silent = false } = {}) {
  if (permissionRequest) return;
  const controller = new AbortController();
  permissionRequest = controller;
  if (!silent) permissionLoading.value = true;
  permissionError.value = "";
  try {
    const data = await loadCurrentCrmPermission({ signal: controller.signal, overallTimeoutMs: CRM_PERMISSION_TIMEOUT_MS });
    if (controller.signal.aborted) return;
    crmPermission.value = data;
    saveCrmPermissionToSession(data);
    const limitedGroups = limitedNavGroupsForPermission(data);
    if (limitedGroups.length && activeGroupId.value !== "suggestions" && !(data.canManageSalesOrg && activeGroupId.value === 'settings')) {
      if (!limitedGroups.some((group) => group.id === activeGroupId.value)) {
        activeGroupId.value = limitedGroups[0].id;
        activeTabId.value = limitedGroups[0].tabs[0].id;
      } else {
        const currentGroup = limitedGroups.find((group) => group.id === activeGroupId.value);
        if (currentGroup && !currentGroup.tabs.some((tab) => tab.id === activeTabId.value)) {
          activeTabId.value = currentGroup.tabs[0].id;
        }
      }
    } else if (!data.canManageCrm && !data.canManageSalesOrg && activeGroupId.value === "settings") {
      activeGroupId.value = baseNavGroups[0].id;
      activeTabId.value = baseNavGroups[0].tabs[0].id;
    } else if (!data.canManageCrm && activeGroupId.value === 'settings' && !salesSettingsTabIds.includes(activeTabId.value)) {
      activeTabId.value = salesSettingsTabIds[0];
    }
    if (data.canAccessCrm && hasStandardCrmPermission(data)) {
      loadProcurementStatusCounts();
    }
    if (data.canAccessCrm) {
      await openInitialOpportunityDetail();
    }
  } catch (error) {
    if (controller.signal.aborted) return;
    permissionError.value = error instanceof Error ? error.message : "CRM权限校验失败";
    if (!silent) {
      crmPermission.value = {
        canAccessCrm: false,
        canManageCrm: false,
        permission: "",
      };
    }
  } finally {
    permissionRequest = null;
    if (!silent) permissionLoading.value = false;
  }
}

onMounted(() => {
  refreshCrmPermission();
});
</script>

<template>
  <div v-if="permissionLoading" role="status" class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-sm text-slate-500">
    正在校验CRM权限...
  </div>

  <div v-else-if="!canShowCrm" class="flex min-h-0 flex-1 items-center justify-center bg-slate-100 p-4 text-slate-900">
    <div role="status" class="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm">
      <div class="mx-auto flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
        <BriefcaseBusiness class="h-6 w-6" />
      </div>
      <h2 class="mt-4 text-base font-semibold text-slate-900">{{ permissionError ? "CRM 加载失败" : "暂无CRM访问权限" }}</h2>
      <p class="mt-2 text-sm text-slate-500">{{ permissionError || "请联系CRM管理员启用你所在部门。" }}</p>
      <button
        v-if="permissionError"
        type="button"
        class="mt-4 inline-flex h-9 items-center justify-center rounded-lg bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600"
        @click="refreshCrmPermission()"
      >重新加载</button>
    </div>
  </div>

  <div v-else class="flex min-h-0 flex-1 overflow-hidden bg-slate-100 text-slate-900">
    <PlatformSidebar
      :inert="ruleSettingsDrawerOpen ? '' : undefined"
      module-title="CRM 工作中台"
      :module-icon="BriefcaseBusiness"
      :items="crmSidebarItems"
      :active-item-id="activeGroupId"
      @item-click="selectGroup"
    />

    <main class="flex min-w-0 flex-1 flex-col overflow-hidden" :inert="ruleSettingsDrawerOpen ? '' : undefined">
      <div v-if="!['home', 'dashboard', 'question-answer', 'suggestions'].includes(activeGroup.id)" class="shrink-0 border-b border-slate-200 bg-white" data-testid="crm.workspace.header">
        <div class="flex gap-2 overflow-x-auto px-3 py-2 sm:px-4" role="group" :aria-label="activeGroup.id === 'settings' ? '设置分类' : `${activeGroup.label}页面`">
          <button
            v-for="tab in headerTabs"
            :key="tab.id"
            type="button"
            class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors"
            :class="[activeHeaderTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200', { 'ml-auto': tab.align === 'end' }]"
            :aria-pressed="activeHeaderTabId === tab.id"
            @click="selectHeaderTab(tab)"
          >
            <span>{{ tab.label }}</span>
            <span
              v-if="tab.procurementStatus && tab.procurementStatus !== '无关联信息'"
              class="inline-flex min-w-[30px] justify-center rounded-full px-1.5 py-0.5 text-[11px] font-bold tabular-nums"
              :class="activeTabId === tab.id ? 'bg-white/15 text-white' : 'bg-white text-slate-500'"
            >
              {{ procurementTabCountLabel(tab) }}
            </span>
          </button>
          <select v-if="otherVisitTabs.length" :value="otherVisitTabs.some(tab => tab.id === activeTab.id) ? activeTab.id : ''"
            class="h-8 max-w-40 shrink-0 rounded-md border border-slate-200 bg-white px-2 text-sm text-slate-700" aria-label="更多拜访页面"
            @change="event => { const tab = otherVisitTabs.find(item => item.id === event.target.value); event.target.value = otherVisitTabs.some(item => item.id === activeTab.id) ? activeTab.id : ''; if (tab) selectTab(tab); }">
            <option value="">更多</option>
            <option v-for="tab in otherVisitTabs" :key="tab.id" :value="tab.id">{{ tab.label }}</option>
          </select>
        </div>
        <div v-if="salesSettingsActive" class="flex gap-2 overflow-x-auto border-t border-slate-100 px-3 py-2 sm:px-4" role="group" aria-label="销售管理页面">
          <button v-for="tab in salesSettingsTabs" :key="tab.id" type="button"
            class="inline-flex h-8 shrink-0 items-center rounded-md px-3 text-sm font-medium transition-colors"
            :class="activeTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'"
            :aria-pressed="activeTabId === tab.id" @click="selectTab(tab)">
            {{ tab.label }}
          </button>
        </div>
        <div v-if="activeTab.id === 'crm-visit-work-logs'" id="crm-work-log-header" />
      </div>

      <section class="min-h-0 flex-1" :class="[contentClass, contentPaddingClass]">
        <PlatformSoftwareSuggestions v-if="activeGroupId === 'suggestions'" ref="suggestionsRef" app-id="crm" title="优化建议" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete" :suspended="suggestionsConfirmOpen" @dirty-change="suggestionsDirty=$event" @busy-change="suggestionsBusy=$event" @request-leave="requestSuggestionsAction($event)" />
        <component v-else
          ref="activeComponentRef"
          :is="activeComponent"
          :key="componentKey"
          v-bind="componentProps"
          @procurement-status-updated="handleProcurementStatusUpdated"
          @procurement-count-updated="handleProcurementCountUpdated"
          @open-opportunity-detail="handleOpenOpportunityDetail"
          @open-opportunity-solution-products="handleOpenOpportunitySolutionProducts"
          @dirty-change="handleSettingsDirtyChange"
          @navigate-back="selectGroup(navGroups[0])"
          @open-rule-settings="openRuleSettingsDrawer"
          @open-territories="openTerritories"
          @navigate="navigateFromHome"
          @saved="handleSettingsSaved"
        />
        <div v-if="showOpportunityDrawerHost" class="pointer-events-none absolute h-0 w-0 overflow-hidden opacity-0">
          <CrmOpportunityFunnel
            ref="opportunityDrawerHostRef"
            v-bind="opportunityDrawerHostProps"
          />
        </div>
      </section>
    </main>

    <Teleport to="body">
      <div
        v-if="ruleSettingsDrawerOpen"
        ref="ruleSettingsDrawerRootRef"
        class="fixed inset-0 z-[2147483600] flex justify-end"
        data-crm-overlay-root
        @keydown="handleRuleSettingsDrawerKeydown"
      >
        <div class="absolute inset-0 bg-slate-950/40" data-crm-overlay-backdrop v-backdrop-dismiss="requestCloseRuleSettingsDrawer" />
        <aside
          class="crm-drawer-slide-in relative flex h-full w-[min(1500px,94vw)] flex-col overflow-hidden border-l border-slate-200 bg-white shadow-2xl"
          data-crm-overlay-content
          role="dialog"
          aria-modal="true"
          aria-labelledby="procurement-rule-settings-drawer-title"
        >
          <CrmProcurementRuleSettings
            ref="ruleSettingsDrawerRef"
            :crm-permission="crmPermission"
            in-drawer
            @close="closeRuleSettingsDrawerImmediately"
            @dirty-change="handleRuleSettingsDrawerDirtyChange"
            @saved="handleRuleSettingsDrawerSaved"
          />
        </aside>
      </div>
    </Teleport>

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
            class="inline-flex h-8 items-center rounded-md bg-blue-600 px-3 text-sm font-medium text-white hover:bg-blue-700"
            @click="continueEditing"
          >
            继续编辑
          </button>
          <button
            type="button"
            class="inline-flex h-8 items-center rounded-md bg-red-600 px-3 text-sm font-medium text-white hover:bg-red-700"
            @click="discardAndClose"
          >
            确认放弃
          </button>
        </div>
      </div>
    </div>
  </div>
  <PlatformUnsavedChangesDialog :open="suggestionsConfirmOpen" @cancel="cancelSuggestionsLeave" @confirm="confirmSuggestionsLeave" />
</template>
