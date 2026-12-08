<script setup>
import { employeeSearchFields, matchesEmployeeSearch, filterEmployeeOptions } from './employee-search.js';
import { matchesRegion, regionDirectory, regionOptions, canonicalProvinceName, useRegionDirectory } from './region-directory.js';
useRegionDirectory();
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  BarChart3,
  Bold,
  Building2,
  ChevronDown,
  Check,
  Download,
  ExternalLink,
  History,
  Image,
  Italic,
  List,
  Lock,
  Loader2,
  Package,
  Paperclip,
  Plus,
  Pencil,
  RotateCcw,
  Search,
  Star,
  Target,
  Trash2,
  Unlock,
  Upload,
  User,
  X,
  Zap,
} from '@lucide/vue';
import { cities, customerContacts, provinces } from './mock-data_web.js';
import { keepKeyboardHighlightVisible, resetKeyboardMenuScroll } from './keyboard-scroll_web.js';
import { anomalyNoteFilterCount, mallOpportunityQuotationAmount, mallSolutionStatus, matchesMallAnomalyNoteFilters } from './mall-opportunity-amounts_web.js';
import CrmOpportunityAnomalyNotes from './CrmOpportunityAnomalyNotes_web.vue';
import CrmOpportunityFinance from './CrmOpportunityFinance_web.vue';
import CrmOpportunityMoreFilters from './CrmOpportunityMoreFilters_web.vue';
import CrmOpportunityStageCreate from './CrmOpportunityStageCreate_web.vue';
import { opportunityStageCreateOptions } from './opportunity-stage-create_web.js';
import {
  deleteOpportunity,
  downloadOpportunityOtherBusinessAttachment,
  downloadOpportunityContractAttachment,
  exportOpportunities as exportOpportunitiesFile,
  exportSolutionProducts as exportSolutionProductsFile,
  loadDeletedOpportunities,
  loadCrmEmployeeDirectory,
  loadCrmRegions,
  loadCrmSalespersonInfo,
  loadCrmDealers,
  loadHistoricalContracts,
  loadCustomer,
  loadCustomerContacts,
  loadCustomers,
  loadMallOpportunityAmounts,
  loadOpportunitySolutionProducts,
  openOrCreateMallSolution,
  loadOpportunity,
  loadOpportunityQuickCards,
  loadOpportunityOtherBusiness,
  loadOpportunities,
  loadProcurementAnnouncement,
  loadProcurementAnnouncements,
  reviewOpportunityContract,
  restoreOpportunity,
  saveCustomerContacts,
  saveOpportunity,
  saveOpportunityOtherBusinessAttachment,
  saveOpportunityOtherBusinessContributor,
  saveProcurementAnnouncementStatus,
  saveOpportunityStar,
  uploadOpportunityContractAttachments,
  updateOpportunityQuickCards,
  updateOpportunityDuplicateReview,
} from './crm-api_web.js';
import CrmHistoryDrawer from './CrmHistoryDrawer_web.vue';
import { createDepartmentOrderMap, departmentOrderValue, sortDepartmentNamesByOrder, sortDepartmentsByOrder } from './department-order_web.js';
import { loadLoginSession } from '@/session';
import { GLOBAL_FILTER_DISMISS_EVENT } from '@/router-lite';
import PlatformDetailDrawer from '@platform-ui/PlatformDetailDrawer.vue';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';

const CrmCustomerManagement = defineAsyncComponent(() => import('./CrmCustomerManagement_web.vue'));
const CrmHistoricalContract = defineAsyncComponent(() => import('./CrmHistoricalContract_web.vue'));
const CrmWorkbenchContracts = defineAsyncComponent(() => import('./CrmWorkbenchContracts_web.vue'));
const CrmSpecialPrice = defineAsyncComponent(() => import('./CrmSpecialPrice_web.vue'));

const props = defineProps({
  drawerOnly: { type: Boolean, default: false },
  procurementMyPending: { type: Boolean, default: false },
  procurementCountKey: { type: String, default: '' },
  initialWorkbenchTask: { type: Object, default: null },
  subPage: String,
  customerId: String,
  initialOpportunityId: {
    type: String,
    default: '',
  },
  crmDepartments: {
    type: Array,
    default: () => [],
  },
  enabledCrmDepartments: {
    type: Array,
    default: () => [],
  },
  procurementProcessStatus: {
    type: String,
    default: '',
  },
  crmPermission: {
    type: Object,
    default: () => ({}),
  },
});
const emit = defineEmits(['procurement-status-updated', 'procurement-count-updated', 'detail-open-change', 'detail-open-error', 'task-completed']);

const systemOpportunityStages = new Set(['采购预公告池', '采购结果池']);
const stageOrder = ['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同', '失败/放弃'];
const stageCreate = ref('');
const stageCreateRef = ref(null);
const stageCreateDraft = ref(null);
const stageCreateRecord = ref(null);
const historicalContractOpen = ref(false);
const historicalContractRef = ref(null);
const historicalContractDraft = ref(null);
const historicalContractDrafts = ref([]);
const historicalDraftsLoading = ref(false);
const historicalDraftsError = ref('');
const directContractOpen = ref(false);
const directContractDiscardOpen = ref(false);
const directContractRef = ref(null);
const boardContractOpportunity = ref(null);
const stageDrafts = ref([]);
const stageDraftLoading = ref(false);
const stageDraftError = ref('');
const draggingStageDraft = ref(null);
const stageDraftByStage = computed(() => {
  const byStage = {};
  for (const draft of stageDrafts.value) (byStage[draft.stage] ??= []).push(draft);
  return byStage;
});
let stageCreateTrigger = null;
const manualStageOrder = stageOrder.filter(stage => !systemOpportunityStages.has(stage));
const manualStageSet = new Set(manualStageOrder);
const opportunityBidInfoStages = new Set(['方案渗透', '标前准备', '挂网投标']);
const opportunitySuccessStages = new Set(['中标待签', '待审合同', '已签合同']);
const opportunityMallBreakdownStages = new Set([
  '方案渗透', '标前准备', '挂网投标', '中标待签', '待审合同', '已签合同',
]);
const opportunityContractAmountStages = new Set(['待审合同', '已签合同']);
const opportunityCustomerPartnerStages = new Set(['在跟线索', '确认商机', '方案渗透', '标前准备', '挂网投标']);
const opportunityStatusValues = ['进行中', '失败/放弃'];
const opportunityStatusSet = new Set(opportunityStatusValues);
const crmUnassignedDepartmentLabel = '未分配部门';
const opportunityProjectRequiredStages = new Set(['挂网投标', '中标待签', '待审合同', '已签合同']);
const opportunityOrderTypeValues = ['产品销售', '项目销售'];
const integrationWorkTypeOptions = [
  { value: '工程', label: '工程', field: 'integrationEngineeringArea', inputLabel: '工程：施工面积(㎡)' },
  { value: '布线', label: '布线', field: 'integrationWiringClassrooms', inputLabel: '布线：教室(间)' },
  { value: '设备', label: '设备', field: 'integrationEquipmentClassrooms', inputLabel: '设备：教室(间)' },
  { value: '家具', label: '家具', field: 'integrationFurnitureClassrooms', inputLabel: '家具：教室(间)' },
];
const integrationWorkTypeValues = integrationWorkTypeOptions.map(option => option.value);
const integrationWorkFieldKeys = integrationWorkTypeOptions.map(option => option.field);
const integrationRequiredFieldKeys = ['integrationWorkTypes', ...integrationWorkFieldKeys, 'expectedCompletionStartDate', 'expectedCompletionEndDate', 'deadlineMustFinish'];
const integrationWorkPresetOptions = [
  { label: '工程+设备+家具', values: ['工程', '设备', '家具'] },
  { label: '工程+设备', values: ['工程', '设备'] },
  { label: '工程+家具', values: ['工程', '家具'] },
  { label: '布线+设备', values: ['布线', '设备'] },
  { label: '布线+家具', values: ['布线', '家具'] },
  { label: '工程', values: ['工程'] },
];
const stageStyles = {
  '采购预公告池': { bg: 'bg-[#f6f7f9]', dot: 'bg-[#94a3b8]', border: 'border-slate-200', text: 'text-slate-600' },
  '采购结果池': { bg: 'bg-[#f1f7f4]', dot: 'bg-[#22c55e]', border: 'border-emerald-100', text: 'text-emerald-700' },
  '在跟线索': { bg: 'bg-[#f4f7fa]', dot: 'bg-[#60a5fa]', border: 'border-blue-100', text: 'text-blue-600' },
  '确认商机': { bg: 'bg-[#fcf8f3]', dot: 'bg-[#fbbf24]', border: 'border-amber-100', text: 'text-amber-600' },
  '方案渗透': { bg: 'bg-[#fcf6f0]', dot: 'bg-[#fb923c]', border: 'border-orange-100', text: 'text-orange-500' },
  '标前准备': { bg: 'bg-[#fdf9f3]', dot: 'bg-[#facc15]', border: 'border-yellow-100', text: 'text-yellow-600' },
  '挂网投标': { bg: 'bg-[#f7fbef]', dot: 'bg-[#84cc16]', border: 'border-lime-100', text: 'text-lime-700' },
  '中标待签': { bg: 'bg-[#f2fbf5]', dot: 'bg-[#34d399]', border: 'border-emerald-100', text: 'text-emerald-600' },
  '待审合同': { bg: 'bg-[#fff8ed]', dot: 'bg-[#f59e0b]', border: 'border-amber-100', text: 'text-amber-700' },
  '已签合同': { bg: 'bg-[#effaf6]', dot: 'bg-[#2dd4bf]', border: 'border-teal-100', text: 'text-teal-600' },
  '失败/放弃': { bg: 'bg-[#fef2f2]', dot: 'bg-[#ef4444]', border: 'border-red-200', text: 'text-red-600' },
};
const opportunityBoardCardStageKeys = {
  '采购预公告池': 'purchase-pre-announcement-pool',
  '采购结果池': 'purchase-result-pool',
  '在跟线索': 'following-lead',
  '确认商机': 'confirmed-opportunity',
  '方案渗透': 'solution-penetration',
  '标前准备': 'pre-bid-ready',
  '挂网投标': 'tender-online',
  '中标待签': 'winning-confirm',
  '待审合同': 'contract-review',
  '已签合同': 'contract-signing',
  '失败/放弃': 'failed-or-abandoned',
};
const opportunityBoardCardDefaultConfig = {
  amountRows: ['ourAmount', 'mallAmount', 'totalAmount'],
  detailRows: ['projectTime', 'separator', 'customerName', 'customerArea', 'integrators'],
  footerLeft: ['owner'],
  footerBadges: ['projectSituation', 'orderType'],
};
const opportunityMallBreakdownAmountRows = [
  'expectedOrderTotal',
  'ownProductAmount',
  'cooperativeProductAmount',
  'grossProfit',
  'grossMarginRate',
];
const opportunityMallBreakdownDetailRows = ['separator', 'customerName', 'integrators'];
const opportunityMallSuccessDetailRows = ['separator', 'customerName', 'dealerCustomer'];
const opportunityMallContractDetailRows = ['separator', 'signingCustomer', 'customerName', 'dealerCustomer'];
const opportunityBoardCardConfigByStage = {
  '采购预公告池': createOpportunityBoardCardConfig('采购预公告池', {
    amountRows: ['procurementAmount', 'procurementType'],
    detailRows: ['procurementPurchaser', 'procurementReleasedTime', 'procurementArea', 'separator', 'procurementProjectCode', 'procurementProducts'],
    footerLeft: ['procurementSource'],
    footerBadges: ['procurementStage'],
  }),
  '采购结果池': createOpportunityBoardCardConfig('采购结果池', {
    amountRows: ['procurementAmount', 'procurementType'],
    detailRows: ['procurementPurchaser', 'procurementSupplier', 'procurementReleasedTime', 'procurementArea', 'separator', 'procurementProjectCode', 'procurementProducts'],
    footerLeft: ['procurementSource'],
    footerBadges: ['procurementStage'],
  }),
  '在跟线索': createOpportunityBoardCardConfig('在跟线索', { footerBadges: ['orderType'] }),
  '确认商机': createOpportunityBoardCardConfig('确认商机', { footerBadges: ['orderType'] }),
  '方案渗透': createOpportunityBoardCardConfig('方案渗透', {
    amountRows: opportunityMallBreakdownAmountRows,
    detailRows: opportunityMallBreakdownDetailRows,
  }),
  '标前准备': createOpportunityBoardCardConfig('标前准备', {
    amountRows: opportunityMallBreakdownAmountRows,
    detailRows: ['projectTime', ...opportunityMallBreakdownDetailRows],
  }),
  '挂网投标': createOpportunityBoardCardConfig('挂网投标', {
    amountRows: opportunityMallBreakdownAmountRows,
    detailRows: ['bidTime', ...opportunityMallBreakdownDetailRows],
  }),
  '中标待签': createOpportunityBoardCardConfig('中标待签', {
    amountRows: opportunityMallBreakdownAmountRows,
    detailRows: opportunityMallSuccessDetailRows,
  }),
  '待审合同': createOpportunityBoardCardConfig('待审合同', {
    amountRows: opportunityMallBreakdownAmountRows,
    detailRows: opportunityMallContractDetailRows,
  }),
  '已签合同': createOpportunityBoardCardConfig('已签合同', {
    amountRows: opportunityMallBreakdownAmountRows,
    detailRows: opportunityMallContractDetailRows,
  }),
  '失败/放弃': createOpportunityBoardCardConfig('失败/放弃'),
};
const integratorFields = ['name', 'ability', 'accept', 'vote'];
const opportunityFieldLabels = {
  name: '项目名称',
  probability: '成功率',
  projectSituation: '项目主被动情况',
  bidControlLevel: '控标参数',
  bidScoreLevel: '评分标准',
  bidStrategy: '攻防逻辑',
  ourAmount: '我方金额',
  totalAmount: '项目总金额',
  projectTime: '项目时间',
  expectedCompletionStartDate: '预计完成开始日期',
  expectedCompletionEndDate: '预计完成结束日期',
  deadlineMustFinish: '是否期限内必须完成',
  owner: '业务员',
  dept: '所属部门',
  customerName: '终端用户',
  orderType: '订单类型',
  bidTime: '投标时间',
  bidRemark: '投标备注',
  winRecord: '中标记录',
  contractInfo: '合同记录',
  contractAmountUppercaseReview: '总金额（大写）审核',
  failureReason: '失败放弃说明',
  purchaseNeed: '项目采购需求内容',
  classroomCount: '涉及教室间数',
  canParticipate: '我方可以参与产品',
  cannotParticipate: '不能参与产品及原因',
  integrationWorkTypes: '项目销售内容',
  integrationEngineeringArea: '工程施工面积',
  integrationWiringClassrooms: '布线教室',
  integrationEquipmentClassrooms: '设备教室',
  integrationFurnitureClassrooms: '家具教室',
};
const CONTRACT_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024;

const session = ref(loadLoginSession() || {});
function currentSessionUserId() {
  return String(session.value?.userId || session.value?.id || '').trim();
}
function currentSessionUserName() {
  return String(session.value?.name || '').trim();
}
const otherBusinessContributorFallbacks = [
  { userId: '206514330527487610', name: '售后' },
  { userId: '02451107558808', name: '淘宝' },
  { userId: '0948391413839855', name: '外加工' },
  { userId: '066417351920640805', name: '外贸' },
];
const otherBusinessContributorUserIds = new Set(otherBusinessContributorFallbacks.map(item => item.userId));
const selectedOpp = ref(null);
const specialPriceTarget = ref(null), specialPriceDirty = ref(false), specialPriceBusy = ref(false);
const opportunityDialogRef = ref(null);
function handleDetailKeydown(event) {
  if (event.defaultPrevented || specialPriceTarget.value || contractReviewOpen.value || customerDrawerMounted.value || opportunityHistoryOpen.value || closeConfirmOpen.value || deleteConfirmOpen.value || procurementIgnoreConfirmOpen.value) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    requestCloseOpportunityDrawer();
  } else if (event.key === 'Tab') {
    const nodes = [...opportunityDialogRef.value.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]')]
      .filter(node => node.getClientRects().length && !node.closest('[inert]'));
    const first = nodes[0], last = nodes.at(-1);
    if (!first) { event.preventDefault(); return; }
    if (event.shiftKey && (document.activeElement === first || document.activeElement === opportunityDialogRef.value)) {
      event.preventDefault(); last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault(); first.focus();
    }
  }
}
const opportunityDetailTab = ref('project');
const contractTypeOptions = ['标准合同', '非标合同'];
const auxiliaryExpenseDefinitions = [
  { key: 'transport', name: '运输费用' },
  { key: 'unloading', name: '卸货费用' },
  { key: 'upstairs', name: '搬楼费用' },
  { key: 'installation', name: '安装费用' },
  { key: 'onsiteDebug', name: '上门调试费用' },
];
const auxiliaryExpensePayerOptions = ['客户承担', '我方承担'];
const auxiliaryExpensePayerSet = new Set(auxiliaryExpensePayerOptions);
function resizeAuxiliaryExpenseNoteTextarea(element) {
  if (!(element instanceof HTMLTextAreaElement)) return;
  element.style.height = 'auto';
  const styles = window.getComputedStyle(element);
  const lineHeight = Number.parseFloat(styles.lineHeight) || 20;
  const verticalPadding = (Number.parseFloat(styles.paddingTop) || 0) + (Number.parseFloat(styles.paddingBottom) || 0);
  const verticalBorder = (Number.parseFloat(styles.borderTopWidth) || 0) + (Number.parseFloat(styles.borderBottomWidth) || 0);
  const minHeight = lineHeight + verticalPadding + verticalBorder;
  const maxHeight = (lineHeight * 3) + verticalPadding + verticalBorder;
  const contentHeight = element.scrollHeight + verticalBorder;
  element.style.height = `${Math.ceil(Math.min(Math.max(contentHeight, minHeight), maxHeight))}px`;
  element.style.overflowY = contentHeight > maxHeight ? 'auto' : 'hidden';
}
function onAuxiliaryExpenseNoteInput(key, event) {
  updateAuxiliaryExpense(key, 'note', event.target.value);
  resizeAuxiliaryExpenseNoteTextarea(event.target);
}
const drawerDetailsReady = ref(false);
const pendingStage = ref(null);
const stageReason = ref('');
const integratorsMap = reactive({});
const competitorsMap = reactive({});
const isEditing = ref(false);
const isNew = ref(false);
function hasStandardCrmPermission(permissionData) {
  const permission = permissionData?.permission || '';
  return Boolean(permissionData?.canManageCrm || permission === 'admin' || permission === 'user');
}
const opportunityReadOnlyMode = computed(() => Boolean(
  props.crmPermission?.opportunityReadOnly
  || props.crmPermission?.permission === 'opportunity'
  || (
    props.crmPermission?.hasOpportunityReadOnlyPermission
    && !hasStandardCrmPermission(props.crmPermission)
  )
));
const solutionOnlyMode = computed(() => Boolean(
  props.crmPermission?.solutionOnly
  || props.crmPermission?.permission === 'solution'
  || (
    props.crmPermission?.hasSolutionPermission
    && !hasStandardCrmPermission(props.crmPermission)
  )
));
function canEditOpportunityRecord(opp) {
  if (!opp) return false;
  if (opp.canEdit === true) return true;
  return !opportunityReadOnlyMode.value && opp.canEdit !== false;
}
function canApplySpecialPrice(opp) {
  return hasStandardCrmPermission(props.crmPermission) && !isProcurementOpportunity(opp) && !isOpportunityFailed(opp)
    && ['方案渗透', '标前准备'].includes(effStage(opp)) && canEditOpportunityRecord(opp);
}
function openSpecialPrice(opp) {
  if (specialPriceTarget.value || isEditing.value) return;
  specialPriceTarget.value = { id: String(opp.id), readOnly: !canApplySpecialPrice(opp) };
}
function updatedSpecialPrice(item) {
  if (item?.id) {
    mergeOpportunityRow(item);
    void refreshMallOpportunityAmounts();
    if (selectedOpp.value?.id === item.id) void loadSelectedMallSolutionProducts({ force: true });
  }
}
const canEditSelectedOpportunity = computed(() => canEditOpportunityRecord(selectedOpp.value));
const canCreateOpportunity = computed(() => !opportunityReadOnlyMode.value && !solutionOnlyMode.value);
const canUseQuickCards = computed(() => isOpportunityBoardPage() && canCreateOpportunity.value && props.crmPermission.canCreateOpportunityByStage === true);
const canRecordHistoricalContract = computed(() => isOpportunityBoardPage() && canCreateOpportunity.value && props.crmPermission.canRecordHistoricalContracts === true);
const canDeleteSelectedOpportunity = computed(() => canEditSelectedOpportunity.value && !solutionOnlyMode.value);
const canAdministerOtherBusiness = computed(() => Boolean(
  props.crmPermission?.canManageCrm || props.crmPermission?.permission === 'admin'
));
const canAccessOtherBusiness = computed(() => Boolean(
  !solutionOnlyMode.value
  && (
    canAdministerOtherBusiness.value
    || props.crmPermission?.canAccessOtherBusiness
    || otherBusinessContributorUserIds.has(currentSessionUserId())
  )
));
const canAccessContractReview = computed(() => !solutionOnlyMode.value);
const canEditOpportunityChildren = computed(() => canEditSelectedOpportunity.value && !opportunityRecycleMode.value && (isEditing.value || isPersistedOpportunityId(selectedOpp.value.id)));
const canEditOpportunityCustomerData = computed(() => canEditSelectedOpportunity.value && !opportunityReadOnlyMode.value && selectedOpp.value?.canEditCustomerData !== false);
const canSelectOpportunityContact = computed(() => canEditSelectedOpportunity.value && !opportunityRecycleMode.value && isEditing.value);
const canEditOpportunityContacts = computed(() => canSelectOpportunityContact.value && canEditOpportunityCustomerData.value);
const canEditSelectedOpportunityOwner = computed(() => canEditSelectedOpportunity.value && (isNew.value || selectedOpp.value?.canEditOwner !== false));
const canEditSelectedOpportunitySolutionOwner = computed(() => (
  canEditSelectedOpportunity.value
  && (isNew.value || selectedOpp.value?.canEditSolutionOwner !== false)
));
const solutionEmployeeOptions = computed(() => solutionEmployees.value.map(employee => ({
  value: employee.userId,
  label: employee.name,
  searchText: [
    employee.rawName,
    employee.group,
    ...(employee.departments || []).map(department => department.name),
  ].filter(Boolean).join(' '),
})));
const showOpportunityContactsTable = computed(() => Boolean(selectedOpp.value));
const selectedIsProcurement = computed(() => isProcurementOpportunity(selectedOpp.value));
const selectedHasLecaiLeadPanel = computed(() => Boolean(selectedLecaiLead.value) && !selectedIsProcurement.value);
const selectedOpportunityEffective = computed(() => getEffective(selectedOpp.value));
const activeRichRecordDisplayHtml = computed(() => {
  const field = activeRichRecordField();
  return field ? contractInfoDisplayHtml(selectedOpportunityEffective.value[field]) : '';
});
const draft = ref(null);
const editingIntegratorId = ref(null);
const editingCompetitorId = ref(null);
const integratorEditing = computed(() => Boolean(editingIntegratorId.value));
const competitorEditing = computed(() => Boolean(editingCompetitorId.value));
const fieldErrors = ref(new Set());
const integratorFieldErrors = ref(new Set());
const statsOpen = ref(false);
const filterStarred = ref(false);
const selectedStatsStages = ref(new Set(['方案渗透', '标前准备', '挂网投标']));
const currentYear = String(new Date().getFullYear());
const otherBusinessTypes = [
  { key: 'non_funnel', label: '非漏斗业务' },
  { key: 'other', label: '其他业务' },
];
const otherBusinessMonths = Array.from({ length: 12 }, (_, index) => ({
  month: index + 1,
  label: `${index + 1}月`,
}));
const yearFilter = ref(currentYear);
const provinceFilter = ref('');
const deptFilter = ref('');
const ownerFilter = ref('');
const orderTypeFilter = ref('');
const solutionStatusFilter = ref([]);
const anomalyNoteFilters = ref({});
const activeAnomalyNoteFilterCount = computed(() => anomalyNoteFilterCount(anomalyNoteFilters.value));
const hasMallFilters = computed(() => solutionStatusFilter.value.length > 0 || activeAnomalyNoteFilterCount.value > 0);
const search = ref('');
const scrollRef = ref(null);
const boardCardBaseWidth = 320;
const boardCardMinScale = 75;
const boardCardMaxScale = 150;
const boardCardStorageKey = computed(() => `crm-opportunity-card-settings:${currentSessionUserId()}`);
const boardCardSettings = ref({ scale: 100, fit: true, lockedWidth: null });
const boardCardSpace = ref({ width: 0, gap: 0 });
const boardCardSettingsError = ref(false);
const clampBoardCardScale = value => Math.min(boardCardMaxScale, Math.max(boardCardMinScale, Math.round(value)));
const boardCardWidth = computed(() => {
  const { scale, fit, lockedWidth } = boardCardSettings.value;
  if (lockedWidth !== null) return lockedWidth;
  const width = Math.round(scale * boardCardBaseWidth / 100);
  const { width: space, gap } = boardCardSpace.value;
  if (!fit || !space) return width;
  const min = boardCardMinScale * boardCardBaseWidth / 100;
  const max = boardCardMaxScale * boardCardBaseWidth / 100;
  const columns = Math.max(1, Math.min(stageOrder.length, Math.floor((space + gap) / (min + gap)), Math.round((space + gap) / (width + gap))));
  return Math.min(max, Math.max(min, Math.floor((space + gap) / columns - gap)));
});
const boardCardScale = computed(() => clampBoardCardScale(boardCardWidth.value * 100 / boardCardBaseWidth));

watch(boardCardStorageKey, key => {
  let stored;
  try { stored = JSON.parse(localStorage.getItem(key)); } catch { stored = null; }
  boardCardSettings.value = {
    scale: Number.isFinite(stored?.scale) ? clampBoardCardScale(stored.scale) : 100,
    fit: typeof stored?.fit === 'boolean' ? stored.fit : true,
    lockedWidth: Number.isFinite(stored?.lockedWidth) && stored.lockedWidth >= 240 && stored.lockedWidth <= 480 ? stored.lockedWidth : null,
  };
}, { immediate: true });

watch(scrollRef, (element, _, cleanup) => {
  if (!element) return;
  const measure = () => {
    const style = getComputedStyle(element);
    boardCardSpace.value = {
      width: element.clientWidth - (parseFloat(style.paddingLeft) || 0) - (parseFloat(style.paddingRight) || 0),
      gap: parseFloat(style.columnGap) || 0,
    };
  };
  measure();
  const observer = new ResizeObserver(measure);
  observer.observe(element);
  cleanup(() => observer.disconnect());
}, { flush: 'post' });

function saveBoardCardSettings() {
  if (!currentSessionUserId()) return;
  try {
    localStorage.setItem(boardCardStorageKey.value, JSON.stringify(boardCardSettings.value));
    boardCardSettingsError.value = false;
  } catch {
    boardCardSettingsError.value = true;
  }
}

function resizeBoardCards(event, save = false) {
  if (boardCardSettings.value.lockedWidth !== null || !Number.isFinite(event.target.valueAsNumber)) return;
  Object.assign(boardCardSettings.value, { scale: clampBoardCardScale(event.target.valueAsNumber), fit: false });
  if (save) saveBoardCardSettings();
}

function toggleBoardCardLock() {
  boardCardSettings.value.lockedWidth = boardCardSettings.value.lockedWidth === null ? boardCardWidth.value : null;
  saveBoardCardSettings();
}

function toggleBoardCardFit() {
  boardCardSettings.value.fit = !boardCardSettings.value.fit;
  saveBoardCardSettings();
}
const statsRef = ref(null);
const drawerStageRail = ref(null);
const viewProvinceSearchInput = ref(null);
const viewOwnerSearchInput = ref(null);
const oppCustomerSearchInput = ref(null);
const signingCustomerSearchInput = ref(null);
const contractInfoEditor = ref(null);
const contractInfoFileInput = ref(null);
const otherBusinessFileInput = ref(null);
const contractInfoView = ref(null);
const procurementFirstAnnTypeSearchInput = ref(null);
const procurementSecondAnnTypeSearchInput = ref(null);
const procurementProvinceSearchInput = ref(null);
const procurementReleasedYearSearchInput = ref(null);
const procurementReleasedMonthSearchInput = ref(null);
const procurementReleasedDaySearchInput = ref(null);
const procurementInfoFilterRefs = reactive({});
const stageColumnRefs = reactive({});
const stageListRefs = reactive({});
const stageWindowStarts = reactive({});
const stageWindowSizes = reactive({});
const convertedBoardScrollRef = ref(null);
const convertedBoardStatsRef = ref(null);
const convertedBoardStageColumnRefs = reactive({});
const convertedBoardStageListRefs = reactive({});
const convertedBoardStageWindowStarts = reactive({});
const convertedBoardStageWindowSizes = reactive({});
const convertedBoardRows = ref([]);
const convertedBoardSearch = ref('');
const convertedBoardYearFilter = ref(currentYear);
const convertedBoardProvinceFilter = ref('');
const convertedBoardDeptFilter = ref('');
const convertedBoardOwnerFilter = ref('');
const convertedBoardOrderTypeFilter = ref('');
const convertedBoardFilterStarred = ref(false);
const convertedBoardStatsOpen = ref(false);
const convertedBoardSelectedStatsStages = ref(new Set(['方案渗透', '标前准备', '挂网投标']));
const convertedBoardFilterOpen = ref('');
const convertedBoardFilterSearch = reactive({ year: '', province: '', dept: '', owner: '', orderType: '' });
const convertedBoardFilterActiveIndex = reactive({ year: 0, province: 0, dept: 0, owner: 0, orderType: 0 });
const viewFilterOpen = ref('');
const viewFilterSearch = reactive({ year: '', province: '', dept: '', owner: '', orderType: '' });
const viewFilterActiveIndex = reactive({ year: 0, province: 0, dept: 0, owner: 0, orderType: 0 });
const oppListPage = ref(1);
const oppListExporting = ref(false);
const oppListDragged = ref(false);
const oppListFilters = reactive({
  name: '',
  customer: '',
  stage: [],
  projectSituation: '',
  year: '',
  month: [],
  province: '',
  dept: '',
  owner: '',
  businessUserId: '',
  orderType: '',
  integrationWorkPreset: '',
});
const oppFilterOpen = ref('');
const oppFilterSearch = reactive({});
const oppFilterActiveIndex = reactive({});
const oppCustomerFocused = ref(false);
const oppCustomerSearch = ref('');
const oppCustomerActiveIndex = ref(0);
const oppCustomerLoading = ref(false);
const signingCustomerFocused = ref(false);
const signingCustomerSearch = ref('');
const signingCustomerActiveIndex = ref(0);
const signingCustomerLoading = ref(false);
const dealerCustomerFocused = ref(false);
const dealerCustomerSearch = ref('');
const dealerCustomerActiveIndex = ref(0);
const dealerCustomerLoading = ref(false);
const procurementInfoCopyState = reactive({});
const procurementIgnoreConfirmOpen = ref(false);
const procurementIgnoreSaving = ref(false);
const procurementIgnoreReason = ref('');
const procurementIgnoreUserIds = ref([]);
const otherBusinessRecords = reactive(Object.fromEntries(otherBusinessTypes.map(item => [item.key, null])));
const otherBusinessLoadingByType = reactive(Object.fromEntries(otherBusinessTypes.map(item => [item.key, false])));
const activeOtherBusinessType = ref('other');
const activeOtherBusinessTab = ref('all');
const otherBusinessSaving = ref(false);
const otherBusinessDownloading = ref(false);
const otherBusinessModalOpen = ref(false);
const otherBusinessError = ref('');
const otherBusinessSelectedFile = ref(null);
const otherBusinessDraftAmounts = reactive(Object.fromEntries(otherBusinessMonths.map(item => [String(item.month), 0])));
const selectedLecaiLead = ref(null);
let oppCustomerSearchTimer = null;
let oppCustomerSearchSeq = 0;
let signingCustomerSearchTimer = null;
let signingCustomerSearchSeq = 0;
let dealerCustomerSearchTimer = null;
let oppContactLoadTimer = null;
let integratorSearchTimer = null;
let procurementInfoSearchTimer = null;
let drawerDetailsTimer = null;
const otherBusinessRequestSequences = Object.fromEntries(otherBusinessTypes.map(item => [item.key, 0]));
const procurementInfoCopyTimers = new Map();
const oppEditFilterOpen = ref('');
const oppEditFilterSearch = reactive({ owner: '', dept: '', probability: '', projectSituation: '', bidControlLevel: '', bidScoreLevel: '', orderType: '' });
const oppEditFilterActiveIndex = reactive({ owner: 0, dept: 0, probability: 0, projectSituation: 0, bidControlLevel: 0, bidScoreLevel: 0, orderType: 0 });
const oppProjectTimeYear = ref(new Date().getFullYear());
const oppParticipantPickerRef = ref(null);
const oppParticipantSearchInput = ref(null);
const oppParticipantSearch = ref('');
const oppParticipantPickerOpen = ref(false);
const oppParticipantActiveIndex = ref(0);
const oppContactRows = ref([]);
const oppContactOriginalIds = ref(new Set());
const oppContactDeleteIds = ref(new Set());
const oppContactsDirty = ref(false);
const loadingContactCustomerIds = ref(new Set());
const customerContactLoadPromises = new Map();
const oppContactEditor = reactive({
  selectedId: '',
  editingId: null,
  form: { name: '', phone: '', wechat: '', position: '' },
  newContact: null,
  confirmDeleteId: null,
});
const integratorPicker = reactive({
  rowId: null,
  search: '',
  activeIndex: 0,
  loading: false,
});
const crmEmployees = ref([]);
const opportunityFilterEmployees = ref([]);
const solutionEmployees = ref([]);
const crmSalesOrgSettings = ref([]);
const crmSalesOrgPeople = ref([]);
const crmDirectoryLoading = ref(false);
const crmDirectoryLoaded = ref(false);
const crmSalesOrgLoaded = ref(false);
const crmDepartmentScope = ref([]);
const crmEnabledDepartmentOrder = ref([]);
const crmEditableOwnerNames = ref([]);
const crmRegions = ref([]);
const crmRegionsLoaded = ref(false);
const customerRows = ref([]);
const oppCustomerOptions = ref([]);
const signingCustomerOptions = ref([]);
const dealerCustomerRows = ref([]);
const opportunityRows = ref([]);
let crmDirectoryLoadPromise = null;
let crmSalesOrgLoadPromise = null;
let crmRegionsLoadPromise = null;
let crmDeferredMetadataTimer = null;
let crmComponentUnmounted = false;
let opportunityEffectiveCache = new WeakMap();
let opportunityDepartmentNamesCache = new WeakMap();
let opportunityDerivedCache = new WeakMap();
const opportunityIntegratorRowsByOpportunityId = computed(() => {
  const map = new Map();
  opportunityIntegratorRows.value.forEach(row => {
    const opportunityId = String(row?.opportunityId || '').trim();
    if (!opportunityId || !String(row?.name || '').trim()) return;
    if (!map.has(opportunityId)) map.set(opportunityId, []);
    map.get(opportunityId).push(row);
  });
  return map;
});
const opportunityCompetitorRowsByOpportunityId = computed(() => {
  const map = new Map();
  opportunityCompetitorRows.value.forEach(row => {
    const opportunityId = String(row?.opportunityId || '').trim();
    if (!opportunityId || !(String(row?.vendor || '').trim() || String(row?.detail || '').trim())) return;
    if (!map.has(opportunityId)) map.set(opportunityId, []);
    map.get(opportunityId).push(row);
  });
  return map;
});
const procurementPoolState = reactive({});
const procurementPoolLoading = reactive({});
const procurementInfoRows = ref([]);
const procurementInfoTotal = ref(0);
const procurementInfoPage = ref(1);
const procurementInfoPageSize = 20;
const procurementInfoSearch = ref('');
const procurementInfoProcessFilter = ref(props.procurementProcessStatus || '招采情报池');
const procurementInfoColumnFilters = reactive({
  title: '',
  firstAnnType: '',
  secondAnnType: '',
  province: '',
  relatedUserId: '',
  pendingUserId: props.procurementMyPending ? currentSessionUserId() : '',
  releasedDate: '',
  releasedYear: '',
  releasedMonth: '',
  releasedDay: '',
});
const procurementInfoFilterSearch = reactive({
  firstAnnType: '',
  secondAnnType: '',
  province: '',
  relatedUser: '',
  pendingUser: '',
  releasedYear: '',
  releasedMonth: '',
  releasedDay: '',
});
const procurementInfoFilterOptions = reactive({
  firstAnnTypes: [],
  secondAnnTypes: [],
  provinces: [],
  relatedUsers: [],
  pendingUsers: [],
  releasedYears: [],
});
const procurementInfoFilterOpen = ref('');
const procurementInfoFilterActiveIndex = reactive({
  firstAnnType: 0,
  secondAnnType: 0,
  province: 0,
  relatedUser: 0,
  pendingUser: 0,
  releasedYear: 0,
  releasedMonth: 0,
  releasedDay: 0,
});
const procurementInfoLoading = ref(false);
const procurementInfoError = ref('');
const procurementInfoDragged = ref(false);
const procurementInfoSelectedColumns = [
  { key: 'released_time', label: '发布时间', width: 190 },
  { key: 'title', label: '标题', width: 360 },
  { key: 'ann_type', label: '公告类型', width: 190 },
  { key: 'purchaser_org_name', label: '采购单位', width: 260 },
  { key: 'content', label: '正文', width: 380 },
  { key: 'province_name', label: '省份', width: 100 },
  { key: 'related_user_names', label: '负责销售', width: 160 },
  { key: 'pending_user_names', label: '未处理销售', width: 160 },
];
const procurementInfoDbColumns = procurementInfoSelectedColumns;
const procurementInfoActionColumnWidth = 136;
const procurementInfoTableMinWidth = computed(() => (
  48 + procurementInfoDbColumns.reduce((sum, column) => sum + Number(column.width || 160), 0) + procurementInfoActionColumnWidth
));
const deletedOpportunityRows = ref([]);
const opportunityIntegratorRows = ref([]);
const opportunityCompetitorRows = ref([]);
const crmLoading = ref(false);
const crmError = ref('');
const mallOpportunityAmounts = ref(new Map());
const mallOpportunityAmountsLoading = ref(false);
const mallOpportunityAmountsError = ref('');
const mallOpportunityAmountsLoaded = ref(false);
let mallOpportunityAmountsRequestSequence = 0;
const mallSolutionOpeningIds = reactive(new Set());
const mallSolutionEntryUrls = reactive({});
const mallSolutionProductsState = reactive({
  opportunityId: '',
  loading: false,
  error: '',
  payload: null,
});
let mallSolutionProductsRequestSequence = 0;
const selectedMallSolution = computed(() => mallSolutionProductsState.payload?.solution || null);
const selectedMallSolutionProducts = computed(() => (
  Array.isArray(mallSolutionProductsState.payload?.products) ? mallSolutionProductsState.payload.products : []
));
const customerDetailTarget = ref(null);
const nestedCustomerComponentRef = ref(null);
const customerCreateRequest = ref(null);
const customerDrawerMounted = computed(() => Boolean(customerDetailTarget.value || customerCreateRequest.value));
const contractReviewCustomerCreateActive = computed(() => String(customerCreateRequest.value?.target || '').startsWith('contract-review-'));
const opportunityRecycleMode = ref(false);
const opportunityRecycleLoading = ref(false);
const opportunityRecycleError = ref('');
const restoringOpportunityId = ref('');
const savingOpportunity = ref(false);
const savingOpportunityChildren = ref(false);
const contractReviewOpen = ref(false);
const contractReviewTarget = ref(null);
const contractReviewContractNoInput = ref(null);
const contractReviewDraft = reactive({
  customerId: '',
  customerName: '',
  dealerCustomerId: '',
  dealerCustomerName: '',
  signingCustomerId: '',
  signingCustomerName: '',
  contractNo: '',
  orderTime: '',
  ourAmount: '',
  totalAmount: '',
});
const contractReviewCustomerPicker = reactive({
  field: '',
  search: '',
  rows: [],
  loading: false,
  activeIndex: 0,
});
const contractReviewSaving = ref(false);
const contractReviewLoading = ref(false);
const contractReviewError = ref('');
const contractReviewSnapshot = ref(''), contractReviewDiscardOpen = ref(false);
watch(() => Boolean(selectedOpp.value || contractReviewOpen.value), open => {
  emit('detail-open-change', open);
  if (selectedOpp.value) nextTick(() => opportunityDialogRef.value?.focus({ preventScroll: true }));
});
const uploadingContractInfoFile = ref(false);
const downloadingContractAttachmentId = ref('');
const deletingOpportunity = ref(false);
const deleteConfirmOpen = ref(false);
const closeConfirmOpen = ref(false);
const closeConfirmMode = ref('close');
const opportunityHistoryOpen = ref(false);
const opportunityEditSnapshot = ref(null);
const contractInfoObjectUrls = new Set();
let contractReviewCustomerSearchTimer = null;
let contractReviewCustomerSearchSequence = 0;

function normalizeCrmEmployee(item) {
  const userId = String(item.userId || item.id || '').trim();
  const name = item.rawName || item.name || userId;
  const departmentsForEmployee = (Array.isArray(item.departments) ? item.departments : [])
    .map(department => ({
      id: String(department.deptId ?? department.id ?? '').trim(),
      name: department.name || String(department.deptId ?? department.id ?? '').trim(),
    }))
    .filter(department => department.id || department.name);
  return {
    ...employeeSearchFields(item),
    id: userId,
    userId,
    name,
    rawName: item.rawName || item.name || userId,
    group: departmentsForEmployee[0]?.name || crmUnassignedDepartmentLabel,
    departments: departmentsForEmployee,
    avatarUrl: item.avatarUrl || '',
    status: item.status || '',
    accountStatus: item.accountStatus || '',
  };
}

function normalizeCrmDepartment(item) {
  const id = String(item.deptId ?? item.id ?? '').trim();
  const name = String(item.name || id).trim();
  const sortOrder = Number(item.sortOrder);
  return id || name ? { id, name, sortOrder: Number.isFinite(sortOrder) ? sortOrder : 0 } : null;
}

function normalizeCrmDepartments(items = []) {
  const seen = new Set();
  return (Array.isArray(items) ? items : [])
    .map(normalizeCrmDepartment)
    .filter(Boolean)
    .filter(department => {
      const key = department.id || department.name;
      if (!key || seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}


function normalizeRegionProvinceName(value) {
  return canonicalProvinceName(value);
}

function normalizeRegionCityName(value) {
  return String(value || '').trim();
}

function normalizeCrmRegion(item) {
  const name = normalizeRegionProvinceName(item?.name);
  if (!name) return null;
  const regionCities = Array.isArray(item?.cities) ? item.cities : [];
  return {
    id: String(item?.id || '').trim(),
    name,
    cities: regionCities
      .map(city => normalizeRegionCityName(city?.name || city))
      .filter(Boolean),
  };
}

const allowedCrmDepartmentNames = computed(() => new Set(
  (crmDepartmentScope.value.length ? crmDepartmentScope.value : normalizeCrmDepartments(props.crmDepartments))
    .map(department => department.name)
    .filter(Boolean),
));
const crmDepartmentOrderMap = computed(() => createDepartmentOrderMap(
  crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : normalizeCrmDepartments(props.enabledCrmDepartments),
));

function clearOpportunityDerivedCaches() {
  opportunityEffectiveCache = new WeakMap();
  opportunityDepartmentNamesCache = new WeakMap();
  opportunityDerivedCache = new WeakMap();
}

function filterDepartmentsByCrmScope(departmentsForEmployee = []) {
  const allowedNames = allowedCrmDepartmentNames.value;
  if (!allowedNames.size) return [];
  return sortDepartmentsByOrder(departmentsForEmployee.filter(department => allowedNames.has(department.name)), crmDepartmentOrderMap.value);
}

async function loadCrmDirectory() {
  crmDirectoryLoading.value = true;
  try {
    const data = await loadCrmEmployeeDirectory();
    crmEmployees.value = (data.items || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    opportunityFilterEmployees.value = (data.opportunityFilterEmployees || []).map(normalizeCrmEmployee).filter(employee => employee.name);
    solutionEmployees.value = (data.solutionEmployees || []).map(normalizeCrmEmployee).filter(employee => employee.userId && employee.name);
    crmDepartmentScope.value = normalizeCrmDepartments(data.crmDepartments || []);
    crmEditableOwnerNames.value = Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : [];
    if (Array.isArray(data.enabledCrmDepartments)) {
      crmEnabledDepartmentOrder.value = normalizeCrmDepartments(data.enabledCrmDepartments);
    }
    crmDirectoryLoaded.value = true;
    clearOpportunityDerivedCaches();
    return true;
  } catch {
    crmEmployees.value = [];
    opportunityFilterEmployees.value = [];
    solutionEmployees.value = [];
    crmDirectoryLoaded.value = false;
    return false;
  } finally {
    crmDirectoryLoading.value = false;
  }
}

function ensureCrmDirectoryLoaded() {
  if (crmDirectoryLoaded.value) return Promise.resolve(true);
  if (crmDirectoryLoadPromise) return crmDirectoryLoadPromise;
  crmDirectoryLoadPromise = loadCrmDirectory().finally(() => {
    crmDirectoryLoadPromise = null;
  });
  return crmDirectoryLoadPromise;
}

async function loadCrmSalesOrgBusinessDirectory() {
  try {
    const data = await loadCrmSalespersonInfo();
    crmSalesOrgSettings.value = Array.isArray(data.salesOrgSettings) ? data.salesOrgSettings : [];
    crmSalesOrgPeople.value = (Array.isArray(data.salesOrgPeople) ? data.salesOrgPeople : [])
      .map(normalizeCrmEmployee)
      .filter(employee => employee.userId && employee.name);
    crmSalesOrgLoaded.value = true;
    return true;
  } catch {
    crmSalesOrgSettings.value = [];
    crmSalesOrgPeople.value = [];
    crmSalesOrgLoaded.value = false;
    return false;
  }
}

function ensureCrmSalesOrgLoaded() {
  if (crmSalesOrgLoaded.value) return Promise.resolve(true);
  if (crmSalesOrgLoadPromise) return crmSalesOrgLoadPromise;
  crmSalesOrgLoadPromise = loadCrmSalesOrgBusinessDirectory().finally(() => {
    crmSalesOrgLoadPromise = null;
  });
  return crmSalesOrgLoadPromise;
}

async function loadCrmRegionDirectory() {
  try {
    const data = await loadCrmRegions();
    crmRegions.value = Array.isArray(data.items) ? data.items : [];
    crmRegionsLoaded.value = true;
    return true;
  } catch {
    crmRegions.value = [];
    crmRegionsLoaded.value = false;
    return false;
  }
}

function ensureCrmRegionsLoaded() {
  if (crmRegionsLoaded.value) return Promise.resolve(true);
  if (crmRegionsLoadPromise) return crmRegionsLoadPromise;
  crmRegionsLoadPromise = loadCrmRegionDirectory().finally(() => {
    crmRegionsLoadPromise = null;
  });
  return crmRegionsLoadPromise;
}

function clearDeferredCrmMetadataLoad() {
  window.clearTimeout(crmDeferredMetadataTimer);
  crmDeferredMetadataTimer = null;
}

function scheduleDeferredCrmMetadataLoad() {
  clearDeferredCrmMetadataLoad();
  nextTick(() => {
    if (crmComponentUnmounted) return;
    crmDeferredMetadataTimer = window.setTimeout(() => {
      crmDeferredMetadataTimer = null;
      if (crmComponentUnmounted) return;
      ensureCrmDirectoryLoaded();
      ensureCrmRegionsLoaded();
    }, 80);
  });
}

function ensureCrmMetadataForFilter(key) {
  if (key === 'province') ensureCrmRegionsLoaded();
  if (key === 'dept' || key === 'owner') ensureCrmDirectoryLoaded();
  if (key === 'businessUserId') ensureCrmSalesOrgLoaded();
}

onMounted(() => {
  resetStageRenderLimits();
  if (!isOpportunityBoardPage()) {
    ensureCrmDirectoryLoaded();
    ensureCrmRegionsLoaded();
  }
  if (isContractManagementPage()) {
    ensureCrmSalesOrgLoaded();
  }
});

function normalizeLoadedOpportunityItems(items = []) {
  return (Array.isArray(items) ? items : []).filter(item => !isProcurementOpportunity(item));
}

function isProcurementConvertedPage() {
  return props.subPage === 'crm-procurement-converted';
}

function isProcurementInfoPage() {
  return props.subPage === 'crm-procurement-intelligence'
    || props.subPage === 'crm-procurement-my-pending'
    || props.subPage === 'crm-procurement-intelligence-pool'
    || props.subPage === 'crm-procurement-unrelated'
    || props.subPage === 'crm-opportunity-procurement';
}

function isOpportunityBoardPage() {
  return props.subPage === 'crm-opportunity-overview';
}

function contractManagementStage() {
  if (props.subPage === 'crm-contract-review') return '待审合同';
  if (props.subPage === 'crm-contract-signing') return '已签合同';
  return '';
}

function isContractManagementPage() {
  return Boolean(contractManagementStage());
}

function isOpportunityListPage() {
  return props.subPage === 'crm-opportunity-list' || isContractManagementPage();
}

async function loadCrmData() {
  if (isProcurementInfoPage()) {
    crmLoading.value = false;
    crmError.value = '';
    return;
  }
  crmLoading.value = true;
  crmError.value = '';
  try {
    if (isProcurementConvertedPage()) {
      const [opportunitiesData] = await Promise.all([
        loadOpportunities({ leadSource: '乐采' }),
      ]);
      convertedBoardRows.value = normalizeLoadedOpportunityItems(opportunitiesData.items);
      opportunityRows.value = [];
      opportunityIntegratorRows.value = Array.isArray(opportunitiesData.opportunityIntegrators) ? [...opportunitiesData.opportunityIntegrators] : [];
      opportunityCompetitorRows.value = Array.isArray(opportunitiesData.opportunityCompetitors) ? [...opportunitiesData.opportunityCompetitors] : [];
      syncProcurementPoolState(opportunitiesData.procurementPools);
    } else if (props.customerId) {
      const [customer, opportunitiesData] = await Promise.all([
        loadCustomer(props.customerId),
        loadOpportunities({ customerId: props.customerId }),
        loadCustomerContacts(props.customerId).catch(() => []),
      ]);
      customerRows.value = customer && !customer.deleted ? [customer] : [];
      dealerCustomerRows.value = customerRows.value.filter(isDealerCustomer);
      opportunityRows.value = normalizeLoadedOpportunityItems(opportunitiesData.items);
      opportunityIntegratorRows.value = Array.isArray(opportunitiesData.opportunityIntegrators) ? [...opportunitiesData.opportunityIntegrators] : [];
      opportunityCompetitorRows.value = Array.isArray(opportunitiesData.opportunityCompetitors) ? [...opportunitiesData.opportunityCompetitors] : [];
      syncProcurementPoolState(opportunitiesData.procurementPools);
    } else {
      const [opportunitiesData] = await Promise.all([
        loadOpportunities(isOpportunityBoardPage() ? { view: 'board' } : {}),
      ]);
      opportunityRows.value = normalizeLoadedOpportunityItems(opportunitiesData.items);
      opportunityIntegratorRows.value = Array.isArray(opportunitiesData.opportunityIntegrators) ? [...opportunitiesData.opportunityIntegrators] : [];
      opportunityCompetitorRows.value = Array.isArray(opportunitiesData.opportunityCompetitors) ? [...opportunitiesData.opportunityCompetitors] : [];
      syncProcurementPoolState(opportunitiesData.procurementPools);
    }
  } catch (error) {
    crmError.value = error?.message || 'CRM 数据加载失败';
  } finally {
    crmLoading.value = false;
  }
}

async function refreshMallOpportunityAmounts() {
  if (!isOpportunityBoardPage() || crmComponentUnmounted) return;
  const requestSequence = ++mallOpportunityAmountsRequestSequence;
  mallOpportunityAmountsLoading.value = true;
  mallOpportunityAmountsError.value = '';
  try {
    const amounts = await loadMallOpportunityAmounts();
    if (requestSequence !== mallOpportunityAmountsRequestSequence || crmComponentUnmounted) return;
    mallOpportunityAmounts.value = amounts;
    mallOpportunityAmountsLoaded.value = true;
  } catch (error) {
    if (requestSequence !== mallOpportunityAmountsRequestSequence || crmComponentUnmounted) return;
    mallOpportunityAmounts.value = new Map();
    mallOpportunityAmountsLoaded.value = false;
    mallOpportunityAmountsError.value = error?.message || '商城金额读取失败';
  } finally {
    if (requestSequence === mallOpportunityAmountsRequestSequence) mallOpportunityAmountsLoading.value = false;
  }
}

function syncProcurementPoolState(pools = {}) {
  systemOpportunityStages.forEach(stage => {
    const meta = pools?.[stage] || {};
    procurementPoolState[stage] = {
      total: Number(meta.total || 0),
      loaded: Number(meta.loaded || 0),
      offset: Number(meta.offset || 0),
      limit: Number(meta.limit || 120),
    };
  });
}

const procurementRelatedUserSearchInput = ref(null);
const procurementPendingUserSearchInput = ref(null);
const procurementRelatedUserOptions = computed(() => {
  const employeeById = new Map(crmEmployees.value.map(employee => [String(employee.userId || employee.id || '').trim(), employee]));
  const rows = Array.isArray(procurementInfoFilterOptions.relatedUsers) ? procurementInfoFilterOptions.relatedUsers : [];
  return rows
    .map(row => {
      const userId = String(row?.userId || row?.id || '').trim();
      const employee = employeeById.get(userId);
      const name = String(employee?.name || row?.name || userId).trim();
      if (!userId || !name) return null;
      const label = employee && isInactiveEmployee(employee) ? `${name}(离)` : name;
      return {
        ...employeeSearchFields(row),
        value: userId,
        label,
        searchText: [label, name, userId, employee?.rawName].filter(Boolean).join(' '),
      };
    })
    .filter(Boolean);
});
const filteredProcurementRelatedUserOptions = computed(() => filterEmployeeOptions(procurementRelatedUserOptions.value, procurementInfoFilterSearch.relatedUser, crmEmployees.value));
const procurementPendingUserOptions = computed(() => {
  const employeeById = new Map(crmEmployees.value.map(employee => [String(employee.userId || employee.id || '').trim(), employee]));
  const rows = Array.isArray(procurementInfoFilterOptions.pendingUsers) ? procurementInfoFilterOptions.pendingUsers : [];
  return rows
    .map(row => {
      const userId = String(row?.userId || row?.id || '').trim();
      const employee = employeeById.get(userId);
      const name = String(employee?.name || row?.name || userId).trim();
      if (!userId || !name) return null;
      const label = employee && isInactiveEmployee(employee) ? `${name}(离)` : name;
      return {
        ...employeeSearchFields(row),
        value: userId,
        label,
        searchText: [label, name, userId, employee?.rawName].filter(Boolean).join(' '),
      };
    })
    .filter(Boolean);
});
const filteredProcurementPendingUserOptions = computed(() => filterEmployeeOptions(procurementPendingUserOptions.value, procurementInfoFilterSearch.pendingUser, crmEmployees.value));
function procurementRelatedUserFilterLabel() {
  const selected = procurementRelatedUserOptions.value.find(option => option.value === procurementInfoColumnFilters.relatedUserId);
  return selected?.label || '负责销售';
}
function procurementPendingUserFilterLabel() {
  const pendingUserId = String(procurementInfoColumnFilters.pendingUserId || '').trim();
  const selected = procurementPendingUserOptions.value.find(option => option.value === pendingUserId);
  if (selected?.label) return selected.label;
  if (pendingUserId && pendingUserId === currentSessionUserId()) return currentSessionUserName() || pendingUserId;
  return pendingUserId || '未处理销售';
}
function procurementInfoNameList(value) {
  const values = Array.isArray(value) ? value : String(value || '').split(/[、,，;；]/);
  return [...new Set(values.map(item => String(item || '').trim()).filter(Boolean))];
}
function procurementInfoRelatedUserIds(opp) {
  const procurement = procurementData(opp);
  const dbFields = procurementInfoDbFields(opp);
  const rawIds = Array.isArray(dbFields.related_user_ids)
    ? dbFields.related_user_ids
    : Array.isArray(procurement.relatedUserIds)
      ? procurement.relatedUserIds
      : [];
  return [...new Set(rawIds.map(item => String(item || '').trim()).filter(Boolean))];
}

const procurementInfoTotalPages = computed(() => Math.max(1, Math.ceil(procurementInfoTotal.value / procurementInfoPageSize)));
const procurementInfoSafePage = computed(() => Math.min(procurementInfoPage.value, procurementInfoTotalPages.value));
const procurementInfoActiveFilterCount = computed(() => [
  !props.procurementMyPending && procurementInfoProcessFilter.value === '无关联信息' ? procurementInfoProcessFilter.value : '',
  procurementInfoColumnFilters.title,
  procurementInfoColumnFilters.firstAnnType,
  procurementInfoColumnFilters.secondAnnType,
  procurementInfoColumnFilters.province,
  procurementInfoColumnFilters.relatedUserId,
  procurementInfoColumnFilters.pendingUserId,
  procurementInfoColumnFilters.releasedDate,
  procurementInfoColumnFilters.releasedYear,
  procurementInfoColumnFilters.releasedMonth,
  procurementInfoColumnFilters.releasedDay,
  procurementInfoSearch.value,
].filter(Boolean).length);
const filteredProcurementFirstAnnTypeOptions = computed(() => filterProcurementOptions(procurementInfoFilterOptions.firstAnnTypes, procurementInfoFilterSearch.firstAnnType));
const filteredProcurementSecondAnnTypeOptions = computed(() => filterProcurementOptions(procurementInfoFilterOptions.secondAnnTypes, procurementInfoFilterSearch.secondAnnType));
const filteredProcurementProvinceOptions = computed(() => filterProcurementOptions(procurementInfoFilterOptions.provinces, procurementInfoFilterSearch.province));
const procurementReleasedYearOptions = computed(() => {
  const current = String(new Date().getFullYear());
  const years = [...new Set((procurementInfoFilterOptions.releasedYears || []).map(value => String(value || '').trim()).filter(Boolean))];
  return years.length ? years : [current];
});
const procurementReleasedMonthOptions = computed(() => Array.from({ length: 12 }, (_, index) => String(index + 1)));
const procurementReleasedDayCount = computed(() => {
  const year = Number(procurementInfoColumnFilters.releasedYear || new Date().getFullYear());
  const month = Number(procurementInfoColumnFilters.releasedMonth || 1);
  if (!procurementInfoColumnFilters.releasedMonth || !Number.isFinite(year) || !Number.isFinite(month)) return 31;
  return new Date(year, month, 0).getDate();
});
const procurementReleasedDayOptions = computed(() => Array.from({ length: procurementReleasedDayCount.value }, (_, index) => String(index + 1)));
const filteredProcurementReleasedYearOptions = computed(() => filterProcurementOptions(procurementReleasedYearOptions.value, procurementInfoFilterSearch.releasedYear));
const filteredProcurementReleasedMonthOptions = computed(() => filterProcurementOptions(procurementReleasedMonthOptions.value, procurementInfoFilterSearch.releasedMonth));
const filteredProcurementReleasedDayOptions = computed(() => filterProcurementOptions(procurementReleasedDayOptions.value, procurementInfoFilterSearch.releasedDay));

function procurementInfoStageLabel(value) {
  if (value === '采购预公告池') return '采购预公告';
  if (value === '采购结果池') return '采购结果';
  return '全部';
}

function filterProcurementOptions(options, searchText = '') {
  const term = String(searchText || '').trim().toLowerCase();
  const values = Array.isArray(options) ? options : [];
  if (!term) return values;
  return values.filter(option => String(option || '').toLowerCase().includes(term));
}

function procurementInfoOptionLabel(value, placeholder) {
  return value || placeholder;
}

function provinceLabel(value) {
  return String(value || '').trim();
}

function procurementDateFilterLabel(value, placeholder) {
  return value ? String(value) : placeholder;
}

function procurementFilterOptionsFor(key) {
  if (key === 'firstAnnType') return filteredProcurementFirstAnnTypeOptions.value;
  if (key === 'secondAnnType') return filteredProcurementSecondAnnTypeOptions.value;
  if (key === 'province') return filteredProcurementProvinceOptions.value;
  if (key === 'relatedUser') return filteredProcurementRelatedUserOptions.value;
  if (key === 'pendingUser') return filteredProcurementPendingUserOptions.value;
  if (key === 'releasedYear') return filteredProcurementReleasedYearOptions.value;
  if (key === 'releasedMonth') return filteredProcurementReleasedMonthOptions.value;
  if (key === 'releasedDay') return filteredProcurementReleasedDayOptions.value;
  return [];
}

function setProcurementInfoFilterRef(key, el) {
  if (el) procurementInfoFilterRefs[key] = el;
}

function focusProcurementInfoFilterInput(key) {
  const inputMap = {
    firstAnnType: procurementFirstAnnTypeSearchInput,
    secondAnnType: procurementSecondAnnTypeSearchInput,
    province: procurementProvinceSearchInput,
    relatedUser: procurementRelatedUserSearchInput,
    pendingUser: procurementPendingUserSearchInput,
    releasedYear: procurementReleasedYearSearchInput,
    releasedMonth: procurementReleasedMonthSearchInput,
    releasedDay: procurementReleasedDaySearchInput,
  };
  const activateInput = () => {
    const rawInput = inputMap[key]?.value;
    const directInput = Array.isArray(rawInput) ? rawInput[0] : rawInput;
    const input = procurementInfoFilterRefs[key]?.querySelector?.('.crm-filter-search') || directInput;
    input?.focus?.({ preventScroll: true });
    input?.select?.();
  };
  nextTick(() => {
    activateInput();
    window.requestAnimationFrame?.(activateInput);
    window.setTimeout(activateInput, 30);
  });
}

function toggleProcurementInfoFilter(key) {
  if (props.procurementMyPending && key === 'pendingUser') return;
  if (key === 'secondAnnType' && !procurementInfoColumnFilters.firstAnnType) return;
  if (key === 'releasedMonth' && !procurementInfoColumnFilters.releasedYear) return;
  if (key === 'releasedDay' && !procurementInfoColumnFilters.releasedMonth) return;
  const nextOpen = procurementInfoFilterOpen.value === key ? '' : key;
  procurementInfoFilterOpen.value = nextOpen;
  if (nextOpen) {
    procurementInfoFilterSearch[key] = '';
    procurementInfoFilterActiveIndex[key] = 0;
    resetKeyboardMenuScroll();
    focusProcurementInfoFilterInput(key);
  }
}

function setProcurementInfoColumnFilter(key, value) {
  if (props.procurementMyPending && key === 'pendingUser') return;
  if (key === 'relatedUser') {
    procurementInfoColumnFilters.relatedUserId = typeof value === 'object' ? String(value?.value || '').trim() : String(value || '').trim();
  } else if (key === 'pendingUser') {
    procurementInfoColumnFilters.pendingUserId = typeof value === 'object' ? String(value?.value || '').trim() : String(value || '').trim();
  } else {
    procurementInfoColumnFilters[key] = value;
  }
  if (key === 'firstAnnType') {
    procurementInfoColumnFilters.secondAnnType = '';
    procurementInfoFilterSearch.secondAnnType = '';
  }
  if (key === 'releasedYear') {
    procurementInfoColumnFilters.releasedMonth = '';
    procurementInfoColumnFilters.releasedDay = '';
    procurementInfoFilterSearch.releasedMonth = '';
    procurementInfoFilterSearch.releasedDay = '';
  }
  if (key === 'releasedMonth') {
    procurementInfoColumnFilters.releasedDay = '';
    procurementInfoFilterSearch.releasedDay = '';
  }
  if (key in procurementInfoFilterSearch) procurementInfoFilterSearch[key] = '';
  if (key in procurementInfoFilterActiveIndex) procurementInfoFilterActiveIndex[key] = 0;
  procurementInfoFilterOpen.value = '';
  reloadProcurementInfoFromFirstPage();
}

function clearProcurementInfoColumnFilter(key) {
  if (props.procurementMyPending && key === 'pendingUser') return;
  if (key === 'relatedUser') {
    procurementInfoColumnFilters.relatedUserId = '';
  } else if (key === 'pendingUser') {
    procurementInfoColumnFilters.pendingUserId = '';
  } else {
    procurementInfoColumnFilters[key] = '';
  }
  if (key in procurementInfoFilterSearch) procurementInfoFilterSearch[key] = '';
  if (key === 'firstAnnType') {
    procurementInfoColumnFilters.secondAnnType = '';
    procurementInfoFilterSearch.secondAnnType = '';
  }
  if (key === 'releasedYear') {
    procurementInfoColumnFilters.releasedMonth = '';
    procurementInfoColumnFilters.releasedDay = '';
    procurementInfoFilterSearch.releasedMonth = '';
    procurementInfoFilterSearch.releasedDay = '';
  }
  if (key === 'releasedMonth') {
    procurementInfoColumnFilters.releasedDay = '';
    procurementInfoFilterSearch.releasedDay = '';
  }
  if (key in procurementInfoFilterActiveIndex) procurementInfoFilterActiveIndex[key] = 0;
  reloadProcurementInfoFromFirstPage();
}

function clampProcurementInfoFilterActiveIndex(key) {
  const options = procurementFilterOptionsFor(key);
  procurementInfoFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(procurementInfoFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function onProcurementInfoFilterKeydown(event, key) {
  if (!['ArrowDown', 'ArrowUp', 'Enter', 'Escape'].includes(event.key)) return;
  if (event.key === 'Escape') {
    procurementInfoFilterOpen.value = '';
    return;
  }
  const options = procurementFilterOptionsFor(key);
  if (!options.length) return;
  const currentIndex = Number(procurementInfoFilterActiveIndex[key] || 0);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    procurementInfoFilterActiveIndex[key] = Math.min(options.length - 1, currentIndex + 1);
    keepKeyboardHighlightVisible(event, procurementInfoFilterActiveIndex[key]);
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    procurementInfoFilterActiveIndex[key] = Math.max(0, currentIndex - 1);
    keepKeyboardHighlightVisible(event, procurementInfoFilterActiveIndex[key]);
    return;
  }
  event.preventDefault();
  const option = options[currentIndex] || options[0];
  if (option) setProcurementInfoColumnFilter(key, option);
}

function resetProcurementInfoColumnFilters() {
  procurementInfoColumnFilters.title = '';
  procurementInfoColumnFilters.firstAnnType = '';
  procurementInfoColumnFilters.secondAnnType = '';
  procurementInfoColumnFilters.province = '';
  procurementInfoColumnFilters.relatedUserId = '';
  procurementInfoColumnFilters.pendingUserId = props.procurementMyPending ? currentSessionUserId() : '';
  procurementInfoColumnFilters.releasedDate = '';
  procurementInfoColumnFilters.releasedYear = '';
  procurementInfoColumnFilters.releasedMonth = '';
  procurementInfoColumnFilters.releasedDay = '';
  procurementInfoFilterSearch.firstAnnType = '';
  procurementInfoFilterSearch.secondAnnType = '';
  procurementInfoFilterSearch.province = '';
  procurementInfoFilterSearch.relatedUser = '';
  procurementInfoFilterSearch.pendingUser = '';
  procurementInfoFilterSearch.releasedYear = '';
  procurementInfoFilterSearch.releasedMonth = '';
  procurementInfoFilterSearch.releasedDay = '';
  Object.keys(procurementInfoFilterActiveIndex).forEach(key => {
    procurementInfoFilterActiveIndex[key] = 0;
  });
  procurementInfoFilterOpen.value = '';
}

function procurementInfoRowData(opp) {
  const procurement = procurementData(opp);
  const type = [procurement.firstAnnTypeName, procurement.secondAnnTypeName].filter(Boolean).join(' / ');
  const area = [procurement.provinceName, procurement.cityName].filter(Boolean).join(' / ');
  return {
    procurement,
    type,
    area,
    amountLabel: procurementPrimaryAmountLabel(procurement),
    amountValue: procurementAmountDisplay(procurementPrimaryAmount(procurement)),
    content: procurement.contentPreview || '',
  };
}

function procurementInfoDbFields(opp) {
  const procurement = procurementData(opp);
  return procurement.dbFields && typeof procurement.dbFields === 'object' ? procurement.dbFields : {};
}

function procurementInfoLecaiUrl(opp) {
  const procurement = procurementData(opp);
  const dbFields = procurementInfoDbFields(opp);
  const directUrl = firstUrlFromText(dbFields.lecai_url || procurement.lecaiUrl || procurement.lecai_url || '');
  if (directUrl) return directUrl;
  const announcementId = String(dbFields.announcement_id || procurement.announcementId || procurement.announcement_id || '').trim();
  if (!announcementId) return '';
  return `https://bx.lecaiyun.com/bx-index/pure/announcement-detail/${encodeURIComponent(announcementId)}`;
}

function firstUrlFromText(value) {
  const text = String(value || '').trim();
  const match = text.match(/https?:\/\//);
  if (!match) return '';
  const start = match.index || 0;
  const nextIndex = text.slice(start + match[0].length).search(/https?:\/\//);
  const end = nextIndex >= 0 ? start + match[0].length + nextIndex : text.length;
  let candidate = text.slice(start, end).trim().replace(/[，,]+$/, '');
  if (!candidate.includes('{') && candidate.includes(',')) {
    candidate = candidate.split(',')[0].trim();
  }
  return candidate.replace(/^["']+|["']+$/g, '');
}

function procurementInfoFieldValue(opp, key) {
  if (key === 'lecai_url') {
    return procurementInfoLecaiUrl(opp) || '-';
  }
  if (key === 'announcement_url') {
    const procurement = procurementData(opp);
    const value = procurementInfoDbFields(opp)[key]
      || procurement.announcementUrl
      || procurement.announcement_url
      || procurement.originalUrl
      || procurement.original_url
      || '';
    return firstUrlFromText(value) || '-';
  }
  if (key === 'ann_type') {
    const firstType = procurementInfoFieldValue(opp, 'first_ann_type_name');
    const secondType = procurementInfoFieldValue(opp, 'second_ann_type_name');
    return [firstType, secondType].filter(value => value && value !== '-').join(' / ') || '-';
  }
  if (key === 'related_user_names') {
    const names = procurementInfoRelatedNames(opp);
    return names.length ? names.join('、') : '-';
  }
  if (key === 'pending_user_names') {
    const names = procurementInfoPendingNames(opp);
    return names.length ? names.join('、') : '-';
  }
  if (key === 'ignore_reasons') {
    return procurementInfoIgnoreReasonText(opp) || '-';
  }
  const procurement = procurementData(opp);
  const dbValue = procurementInfoDbFields(opp)[key];
  const apiFallbacks = {
    title: procurement.title || opp?.name,
    first_ann_type_name: procurement.firstAnnTypeName || procurement.first_ann_type_name,
    second_ann_type_name: procurement.secondAnnTypeName || procurement.second_ann_type_name,
    province_name: procurement.provinceName || procurement.province_name,
    released_time: procurement.releasedTime || procurement.released_time,
    subscription_name: procurement.subscriptionName || procurement.sourceGroup || procurement.source_group,
    purchaser_org_name: procurement.purchaserOrgName || procurement.purchaser_org_name,
    content: procurement.content || procurement.contentPreview || opp?.overview,
  };
  const value = dbValue === null || dbValue === undefined || dbValue === '' ? apiFallbacks[key] : dbValue;
  if (value === null || value === undefined || value === '') return '-';
  if (typeof value === 'object') {
    if (Array.isArray(value)) {
      const values = value.map(item => String(item || '').trim()).filter(Boolean);
      return values.length ? values.join('、') : '-';
    }
    try {
      const text = JSON.stringify(value);
      return text === '{}' || text === '[]' ? '-' : text;
    } catch {
      return String(value);
    }
  }
  if (key === 'content' || key === 'title') {
    return stripHtmlText(value) || '-';
  }
  return String(value);
}

function procurementInfoRelatedNames(opp) {
  const procurement = procurementData(opp);
  const dbFields = procurementInfoDbFields(opp);
  const rawNames = [
    dbFields.related_user_names,
    procurement.relatedUserNames,
    procurement.related_user_names,
    procurement.responsibleSalesNames,
    procurement.responsibleSales,
  ].find(value => (Array.isArray(value) ? value.length : String(value || '').trim())) || [];
  return procurementInfoNameList(rawNames);
}

function procurementInfoPendingNames(opp) {
  const procurement = procurementData(opp);
  const dbFields = procurementInfoDbFields(opp);
  const rawNames = [
    dbFields.pending_user_names,
    procurement.pendingUserNames,
    procurement.pending_user_names,
    procurement.unprocessedSalesNames,
    procurement.unprocessedSales,
  ].find(value => (Array.isArray(value) ? value.length : String(value || '').trim())) || [];
  return procurementInfoNameList(rawNames);
}

function procurementInfoPendingUserRows(opp) {
  const procurement = procurementData(opp);
  const dbFields = procurementInfoDbFields(opp);
  const rawIds = Array.isArray(dbFields.pending_user_ids)
    ? dbFields.pending_user_ids
    : Array.isArray(procurement.pendingUserIds)
      ? procurement.pendingUserIds
      : [];
  const rawNames = Array.isArray(dbFields.pending_user_names)
    ? dbFields.pending_user_names
    : Array.isArray(procurement.pendingUserNames)
      ? procurement.pendingUserNames
      : [];
  const rows = [];
  const seen = new Set();
  rawIds.forEach((rawId, index) => {
    const userId = String(rawId || '').trim();
    const name = String(rawNames[index] || userId).trim();
    if (!userId || seen.has(userId)) return;
    seen.add(userId);
    rows.push({ userId, name: name || userId });
  });
  return rows;
}

function procurementIgnoreCandidateRows(opp = selectedOpp.value) {
  const procurement = procurementData(opp);
  const source = Array.isArray(procurement.ignoreCandidates) && procurement.ignoreCandidates.length
    ? procurement.ignoreCandidates
    : procurementInfoPendingUserRows(opp);
  const rows = [];
  const seen = new Set();
  source.forEach(row => {
    const userId = String(row?.userId || row?.id || '').trim();
    const name = String(row?.name || userId).trim();
    if (!userId || seen.has(userId)) return;
    seen.add(userId);
    rows.push({ userId, name: name || userId });
  });
  return rows;
}

function defaultProcurementIgnoreUserIds(opp = selectedOpp.value) {
  const rows = procurementIgnoreCandidateRows(opp);
  const currentUserId = currentSessionUserId();
  const defaultUserId = rows.find(row => row.userId === currentUserId)?.userId || rows[0]?.userId || '';
  return defaultUserId ? [defaultUserId] : [];
}

function procurementIgnoreUserSelected(userId) {
  const normalizedUserId = String(userId || '').trim();
  return Boolean(normalizedUserId && procurementIgnoreUserIds.value.includes(normalizedUserId));
}

function toggleProcurementIgnoreUserId(userId) {
  if (procurementIgnoreSaving.value) return;
  const normalizedUserId = String(userId || '').trim();
  if (!normalizedUserId) return;
  procurementIgnoreUserIds.value = procurementIgnoreUserSelected(normalizedUserId)
    ? procurementIgnoreUserIds.value.filter(item => item !== normalizedUserId)
    : [...procurementIgnoreUserIds.value, normalizedUserId];
}

function procurementInfoIgnoreReasons(opp) {
  const procurement = procurementData(opp);
  const dbFields = procurementInfoDbFields(opp);
  const rows = Array.isArray(dbFields.ignore_reasons)
    ? dbFields.ignore_reasons
    : Array.isArray(procurement.ignoreReasons)
      ? procurement.ignoreReasons
      : [];
  return rows
    .filter(row => row && typeof row === 'object')
    .map(row => ({
      userId: String(row.userId || '').trim(),
      name: String(row.name || row.userId || '').trim(),
      reason: String(row.reason || '').trim(),
    }))
    .filter(row => row.name || row.reason);
}

function procurementInfoIgnoreReasonText(opp) {
  return procurementInfoIgnoreReasons(opp)
    .map(row => `${row.name || row.userId || '-'}：${row.reason || '-'}`)
    .join('\n');
}

function procurementCanOperate(opp) {
  const procurement = procurementData(opp);
  return procurement.canOperate !== false;
}

function procurementCanIgnore(opp) {
  if (!procurementCanOperate(opp)) return false;
  if (procurementData(opp).canIgnore === false) return false;
  const status = String(procurementData(opp).processStatus || props.procurementProcessStatus || '').trim();
  return status !== '无关联信息';
}

function procurementInfoDateOnly(opp, key = 'released_time') {
  const value = procurementInfoFieldValue(opp, key);
  if (!value || value === '-') return '-';
  return String(value).slice(0, 10);
}

function procurementLeadPanelRows(opp) {
  if (!opp) return [];
  return [
    { key: 'ann_type', label: '公告类型', value: procurementInfoFieldValue(opp, 'ann_type') },
    { key: 'released_time', label: '发布时间', value: procurementInfoDateOnly(opp, 'released_time') },
    { key: 'province_name', label: '省份', value: procurementInfoFieldValue(opp, 'province_name') },
    { key: 'purchaser_org_name', label: '采购人', value: procurementInfoFieldValue(opp, 'purchaser_org_name') },
    { key: 'project_code', label: '项目编号', value: procurementInfoFieldValue(opp, 'project_code') },
    { key: 'project_name', label: '项目名称', value: procurementInfoFieldValue(opp, 'project_name') },
  ];
}

function procurementInfoFirstTypeBadgeClass(opp) {
  const value = procurementInfoFieldValue(opp, 'first_ann_type_name');
  if (value === '采购预告') return 'border-violet-200 bg-violet-100 text-violet-700';
  if (value === '采购公告') return 'border-blue-200 bg-blue-100 text-blue-700';
  if (value === '采购结果') return 'border-emerald-200 bg-emerald-100 text-emerald-700';
  return 'border-slate-200 bg-slate-100 text-slate-700';
}

function procurementInfoDetailRows(opp) {
  const columns = [
    { key: 'title', label: '标题' },
    { key: 'released_time', label: '发布时间' },
    { key: 'ann_type', label: '公告类型' },
    { key: 'purchaser_org_name', label: '采购单位' },
    { key: 'province_name', label: '省份' },
    { key: 'content', label: '正文' },
  ];
  return columns.map(column => ({
    ...column,
    value: procurementInfoFieldValue(opp, column.key),
  }));
}

function procurementInfoUrlValue(opp, key) {
  const value = procurementInfoFieldValue(opp, key);
  return value && value !== '-' ? value : '';
}

function currentProcurementAnnouncementId() {
  if (!selectedOpp.value) return '';
  return String(procurementData(selectedOpp.value).announcementId || selectedOpp.value.id || '').trim();
}

function procurementInfoCopyButtonText(key) {
  return procurementInfoCopyState[key] === 'success' ? '复制成功' : '复制网址';
}

async function copyProcurementInfoUrl(opp, key) {
  const value = procurementInfoUrlValue(opp, key);
  if (!value) return;
  window.clearTimeout(procurementInfoCopyTimers.get(key));
  procurementInfoCopyState[key] = 'copying';
  try {
    if (navigator?.clipboard?.writeText) {
      await navigator.clipboard.writeText(value);
    } else {
      const textarea = document.createElement('textarea');
      textarea.value = value;
      textarea.setAttribute('readonly', '');
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
    }
    window.setTimeout(() => {
      procurementInfoCopyState[key] = 'success';
      const timer = window.setTimeout(() => {
        procurementInfoCopyState[key] = '';
        procurementInfoCopyTimers.delete(key);
      }, 1000);
      procurementInfoCopyTimers.set(key, timer);
    }, 220);
  } catch {
    procurementInfoCopyState[key] = '';
    crmError.value = '复制失败，请手动复制';
  }
}

function requestProcurementConvert() {
  if (!selectedIsProcurement.value || !selectedOpp.value || !procurementCanOperate(selectedOpp.value)) return;
  const lead = selectedOpp.value;
  startCreate({ lecaiLead: lead });
}

function requestProcurementIgnore() {
  if (!selectedIsProcurement.value || procurementIgnoreSaving.value || !procurementCanIgnore(selectedOpp.value)) return;
  procurementIgnoreReason.value = '';
  procurementIgnoreUserIds.value = defaultProcurementIgnoreUserIds(selectedOpp.value);
  if (!procurementIgnoreUserIds.value.length) {
    crmError.value = '请选择要移除的待处理人员';
    return;
  }
  procurementIgnoreConfirmOpen.value = true;
}

function cancelProcurementIgnore() {
  if (procurementIgnoreSaving.value) return;
  procurementIgnoreConfirmOpen.value = false;
  procurementIgnoreReason.value = '';
  procurementIgnoreUserIds.value = [];
}

async function confirmProcurementIgnore() {
  const announcementId = currentProcurementAnnouncementId();
  if (!announcementId || procurementIgnoreSaving.value || !procurementCanIgnore(selectedOpp.value)) return;
  const reason = procurementIgnoreReason.value.trim();
  const ignoredUserIds = procurementIgnoreUserIds.value.map(userId => String(userId || '').trim()).filter(Boolean);
  if (!ignoredUserIds.length) {
    crmError.value = '请选择要移除的待处理人员';
    return;
  }
  if (!reason) {
    crmError.value = '请填写忽略原因';
    return;
  }
  procurementIgnoreSaving.value = true;
  crmError.value = '';
  try {
    const item = await saveProcurementAnnouncementStatus(announcementId, '无关联信息', { ignoreReason: reason, ignoredUserIds });
    if (item?.id) {
      const status = String(procurementData(item).processStatus || '').trim();
      if (status === '无关联信息') {
        procurementInfoRows.value = procurementInfoRows.value.filter(row => row.id !== item.id);
      } else {
        procurementInfoRows.value = procurementInfoRows.value.map(row => (row.id === item.id ? item : row));
      }
      if (selectedOpp.value?.id === item.id) selectedOpp.value = item;
    }
    procurementIgnoreConfirmOpen.value = false;
    procurementIgnoreReason.value = '';
    procurementIgnoreUserIds.value = [];
    const nextStatus = String(procurementData(item).processStatus || '').trim();
    if (nextStatus === '无关联信息') {
      resetDrawerState({ closeSelected: true });
      emit('procurement-status-updated', { processStatus: '无关联信息', item });
    }
    if (isProcurementInfoPage()) {
      await loadProcurementInfoTable();
    }
  } catch (error) {
    crmError.value = error?.message || '状态更新失败';
  } finally {
    procurementIgnoreSaving.value = false;
  }
}

async function loadProcurementInfoTable() {
  procurementInfoLoading.value = true;
  procurementInfoError.value = '';
  try {
    const page = Math.max(1, procurementInfoPage.value);
    const data = await loadProcurementAnnouncements({
      processStatus: procurementInfoProcessFilter.value,
      search: procurementInfoSearch.value.trim(),
      titleSearch: procurementInfoColumnFilters.title.trim(),
      firstAnnType: procurementInfoColumnFilters.firstAnnType,
      secondAnnType: procurementInfoColumnFilters.secondAnnType,
      province: procurementInfoColumnFilters.province,
      relatedUserId: procurementInfoColumnFilters.relatedUserId,
      pendingUserId: props.procurementMyPending ? currentSessionUserId() : procurementInfoColumnFilters.pendingUserId,
      ...(props.procurementMyPending ? { myPending: 1 } : {}),
      releasedDate: procurementInfoColumnFilters.releasedDate,
      releasedYear: procurementInfoColumnFilters.releasedYear,
      releasedMonth: procurementInfoColumnFilters.releasedMonth,
      releasedDay: procurementInfoColumnFilters.releasedDay,
      offset: (page - 1) * procurementInfoPageSize,
      limit: procurementInfoPageSize,
    });
    procurementInfoRows.value = Array.isArray(data.items) ? data.items : [];
    procurementInfoTotal.value = Number(data.total || 0);
    emit('procurement-count-updated', {
      ...(props.procurementMyPending ? { countKey: props.procurementCountKey || '我的待处理' } : {}),
      processStatus: procurementInfoProcessFilter.value,
      total: procurementInfoTotal.value,
    });
    procurementInfoFilterOptions.firstAnnTypes = Array.isArray(data.filterOptions?.firstAnnTypes) ? data.filterOptions.firstAnnTypes : [];
    procurementInfoFilterOptions.secondAnnTypes = Array.isArray(data.filterOptions?.secondAnnTypes) ? data.filterOptions.secondAnnTypes : [];
    procurementInfoFilterOptions.provinces = Array.isArray(data.filterOptions?.provinces) ? data.filterOptions.provinces : [];
    procurementInfoFilterOptions.relatedUsers = Array.isArray(data.filterOptions?.relatedUsers) ? data.filterOptions.relatedUsers : [];
    procurementInfoFilterOptions.pendingUsers = Array.isArray(data.filterOptions?.pendingUsers) ? data.filterOptions.pendingUsers : [];
    procurementInfoFilterOptions.releasedYears = Array.isArray(data.filterOptions?.releasedYears) ? data.filterOptions.releasedYears : [];
    if (page > procurementInfoTotalPages.value) {
      procurementInfoPage.value = procurementInfoTotalPages.value;
      if (procurementInfoPage.value !== page) {
        await loadProcurementInfoTable();
      }
    }
  } catch (error) {
    procurementInfoError.value = error?.message || '招采情报加载失败';
    procurementInfoRows.value = [];
    procurementInfoTotal.value = 0;
  } finally {
    procurementInfoLoading.value = false;
  }
}

function reloadProcurementInfoFromFirstPage() {
  window.clearTimeout(procurementInfoSearchTimer);
  if (procurementInfoPage.value === 1) {
    loadProcurementInfoTable();
    return;
  }
  procurementInfoPage.value = 1;
}

function resetProcurementInfoFilters() {
  if (!props.procurementMyPending) procurementInfoProcessFilter.value = '招采情报池';
  procurementInfoSearch.value = '';
  resetProcurementInfoColumnFilters();
  reloadProcurementInfoFromFirstPage();
}

function openProcurementInfoRow(event, opp) {
  const container = event.currentTarget.closest('.crm-procurement-list-scroll');
  if (container?.dataset.dragged === 'true' || procurementInfoDragged.value) {
    if (container) container.dataset.dragged = 'false';
    procurementInfoDragged.value = false;
    return;
  }
  openOpportunity(opp);
}

function procurementInfoDragStart(event) {
  tableDragStart(event);
  procurementInfoDragged.value = false;
}

function procurementInfoDragMove(event) {
  tableDragMove(event);
  if (event.currentTarget.dataset.dragged === 'true') procurementInfoDragged.value = true;
}

function procurementInfoDragEnd(event) {
  tableDragEnd(event);
  if (event.currentTarget.dataset.dragged === 'true') {
    window.setTimeout(() => {
      event.currentTarget.dataset.dragged = 'false';
      procurementInfoDragged.value = false;
    }, 80);
  }
}

async function loadMoreProcurementPool(stage) {
  if (!isProcurementStage(stage) || procurementPoolLoading[stage]) return;
  const state = procurementPoolState[stage] || {};
  const loaded = Number(state.loaded || opportunityRows.value.filter(opp => effStage(opp) === stage).length);
  const total = Number(state.total || 0);
  if (total && loaded >= total) return;
  procurementPoolLoading[stage] = true;
  try {
    const data = await loadProcurementAnnouncements({
      stage,
      offset: loaded,
      limit: state.limit || 120,
    });
    const existingIds = new Set(opportunityRows.value.map(opp => opp.id));
    const nextItems = data.items.filter(item => item?.id && !existingIds.has(item.id));
    if (nextItems.length) {
      opportunityRows.value = [...opportunityRows.value, ...nextItems];
    }
    procurementPoolState[stage] = {
      total: data.total,
      loaded: loaded + nextItems.length,
      offset: data.offset,
      limit: data.limit || state.limit || 120,
    };
  } catch {
    // Keep scrolling smooth; the user can retry by scrolling again.
  } finally {
    procurementPoolLoading[stage] = false;
  }
}

async function refreshOpportunityRecycleBin() {
  opportunityRecycleLoading.value = true;
  opportunityRecycleError.value = '';
  try {
    const data = await loadDeletedOpportunities();
    deletedOpportunityRows.value = Array.isArray(data.items) ? data.items : [];
    const deletedIds = new Set(deletedOpportunityRows.value.map(opp => opp.id));
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => !deletedIds.has(row.opportunityId)),
      ...(Array.isArray(data.opportunityIntegrators) ? data.opportunityIntegrators : []),
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => !deletedIds.has(row.opportunityId)),
      ...(Array.isArray(data.opportunityCompetitors) ? data.opportunityCompetitors : []),
    ];
  } catch (error) {
    opportunityRecycleError.value = error?.message || '回收站加载失败';
  } finally {
    opportunityRecycleLoading.value = false;
  }
}

function toggleOpportunityRecycleMode() {
  if (solutionOnlyMode.value) return;
  if (restoringOpportunityId.value) return;
  if (opportunityRecycleMode.value) {
    opportunityRecycleMode.value = false;
    opportunityRecycleError.value = '';
    oppListPage.value = 1;
    resetDrawerState({ closeSelected: true });
    return;
  }
  opportunityRecycleMode.value = true;
  oppListPage.value = 1;
  resetDrawerState({ closeSelected: true });
  refreshOpportunityRecycleBin();
}

onMounted(() => {
  if (props.drawerOnly) return;
  if (isProcurementInfoPage()) {
    loadProcurementInfoTable();
    return;
  }
  if (isOpportunityBoardPage()) refreshMallOpportunityAmounts();
  loadCrmData().finally(() => {
    if (isOpportunityBoardPage()) scheduleDeferredCrmMetadataLoad();
  });
});

function findEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return crmEmployees.value.find(employee => employee.name === normalizedName || employee.rawName === normalizedName) || null;
}

function findEmployeeByUserId(userId) {
  const normalizedUserId = String(userId || '').trim();
  if (!normalizedUserId) return null;
  return [
    ...crmEmployees.value,
    ...opportunityFilterEmployees.value,
    ...crmSalesOrgPeople.value,
  ].find(employee => (
    String(employee?.userId || '').trim() === normalizedUserId
    || String(employee?.id || '').trim() === normalizedUserId
  )) || null;
}

function employeeDisplayNameByUserId(userId) {
  const normalizedUserId = String(userId || '').trim();
  if (!normalizedUserId) return '';
  const employee = findEmployeeByUserId(normalizedUserId);
  return String(employee?.name || employee?.rawName || normalizedUserId).trim();
}

function findDepartmentByName(name, source = crmDepartmentScope.value) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return (Array.isArray(source) ? source : []).find(department => department.name === normalizedName) || null;
}

function participantUserIdsForNames(names = []) {
  const values = Array.isArray(names) ? names : [];
  return [...new Set(values
    .map(name => findEmployeeByName(name)?.userId || '')
    .filter(Boolean))];
}

function findCurrentEmployee() {
  const userId = String(session.value?.userId || '').trim();
  if (!userId) return null;
  return crmEmployees.value.find(employee => employee.userId === userId || employee.id === userId) || null;
}

function employeeDepartmentsByName(name) {
  const employee = findEmployeeByName(name);
  if (!employee) return [];
  if (isInactiveEmployee(employee)) return [{ id: crmUnassignedDepartmentLabel, name: crmUnassignedDepartmentLabel }];
  return filterDepartmentsByCrmScope(employee.departments?.length ? employee.departments : [{ id: employee.group, name: employee.group }]);
}

function primaryDepartmentNameForOwner(name) {
  return employeeDepartmentsByName(name)[0]?.name || '';
}

function departmentNamesForOpportunity(opp) {
  if (canCacheOpportunityObject(opp) && opportunityDepartmentNamesCache.has(opp)) {
    return opportunityDepartmentNamesCache.get(opp);
  }
  const owner = String(opp?.owner || '').trim();
  if (owner && hasInactiveEmployeeName(owner)) {
    const names = [crmUnassignedDepartmentLabel];
    if (canCacheOpportunityObject(opp)) {
      opportunityDepartmentNamesCache.set(opp, names);
    }
    return names;
  }
  const boardNames = (Array.isArray(opp?.departmentNames) ? opp.departmentNames : [])
    .map(value => String(value || '').trim())
    .filter(Boolean);
  let names = [];
  if (boardNames.length) {
    names = uniq(boardNames);
  } else {
    const directNames = (Array.isArray(opp?.departments) ? opp.departments : [])
      .map(department => String(department?.name || department?.deptName || department?.department || '').trim())
      .filter(Boolean);
    if (directNames.length) {
      names = uniq(directNames);
    } else {
      const ownerNames = employeeDepartmentsByName(owner).map(department => department.name).filter(Boolean);
      if (ownerNames.length) {
        names = uniq(ownerNames);
      } else {
        const fallback = String(opp?.dept || opp?.department || '').trim();
        names = fallback ? [fallback] : [];
      }
    }
  }
  if (canCacheOpportunityObject(opp)) {
    opportunityDepartmentNamesCache.set(opp, names);
  }
  return names;
}

function departmentLabelForOpportunity(opp) {
  return departmentNamesForOpportunity(opp).join(' / ');
}

function ownerUserIdForOpportunityRow(row) {
  const directUserId = String(row?.opp?.ownerUserId || row?.opp?.owner_user_id || row?.effective?.ownerUserId || '').trim();
  if (directUserId) return directUserId;
  const ownerName = String(row?.derived?.owner || row?.effective?.owner || row?.opp?.owner || '').trim();
  return findOpportunityFilterEmployeeByName(ownerName)?.userId || '';
}

function businessUserIdForOpportunityRow(row) {
  const ownerUserId = ownerUserIdForOpportunityRow(row);
  if (!ownerUserId) return '';
  const opportunityDepartments = new Set(departmentNamesForOpportunity(row?.opp).map(name => String(name || '').trim()).filter(Boolean));
  let fallbackBusinessUserId = '';
  (Array.isArray(crmSalesOrgSettings.value) ? crmSalesOrgSettings.value : []).some(region => (
    (Array.isArray(region?.departments) ? region.departments : []).some(department => {
      const businessUsers = department?.memberBusinessUsers && typeof department.memberBusinessUsers === 'object'
        ? department.memberBusinessUsers
        : {};
      const businessUserId = String(businessUsers[ownerUserId] || '').trim();
      if (!businessUserId) return false;
      if (!fallbackBusinessUserId) fallbackBusinessUserId = businessUserId;
      const departmentName = String(department?.name || '').trim();
      if (!opportunityDepartments.size || opportunityDepartments.has(departmentName)) {
        fallbackBusinessUserId = businessUserId;
        return true;
      }
      return false;
    })
  ));
  return fallbackBusinessUserId;
}

function businessUserNameForOpportunityRow(row) {
  return employeeDisplayNameByUserId(businessUserIdForOpportunityRow(row)) || '-';
}

function opportunityBusinessUserOptions(rows = []) {
  const seen = new Set();
  return (Array.isArray(rows) ? rows : [])
    .map(row => {
      const value = businessUserIdForOpportunityRow(row);
      if (!value || seen.has(value)) return null;
      seen.add(value);
      return { value, label: employeeDisplayNameByUserId(value) || value, ...employeeSearchFields(findEmployeeByUserId(value) || {}) };
    })
    .filter(Boolean)
    .sort((left, right) => String(left.label || '').localeCompare(String(right.label || ''), 'zh-Hans-CN'));
}

function departmentLabelForOpportunityDraft() {
  if (isEditing.value && draft.value) {
    const ownerNames = employeeDepartmentsByName(draft.value.owner).map(department => department.name).filter(Boolean);
    if (ownerNames.length) return uniq(ownerNames).join(' / ');
    return String(draft.value.dept || '').trim();
  }
  return departmentLabelForOpportunity(getEffective(selectedOpp.value));
}

function employeeDepartmentNames(employee) {
  if (isInactiveEmployee(employee)) return [crmUnassignedDepartmentLabel];
  return uniq([
    employee?.group,
    ...(Array.isArray(employee?.departments) ? employee.departments.map(department => department.name) : []),
  ].map(value => String(value || '').trim()));
}

function employeeMatchesDepartment(employee, deptName) {
  const normalizedDept = String(deptName || '').trim();
  if (!normalizedDept) return true;
  return employeeDepartmentNames(employee).includes(normalizedDept);
}

function isInactiveEmployee(employee) {
  const status = String(employee?.status || '').trim();
  const accountStatus = String(employee?.accountStatus || '').trim();
  return status === '离职' || accountStatus === '禁用';
}

function hasInactiveEmployeeName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return false;
  return [
    ...opportunityFilterEmployees.value,
    ...crmEmployees.value,
  ].some(employee => (
    (employee?.name === normalizedName || employee?.rawName === normalizedName)
    && isInactiveEmployee(employee)
  ));
}

function employeeOptionLabel(name) {
  const normalizedName = String(name || '').trim();
  return normalizedName;
}

function findOpportunityFilterEmployeeByName(name) {
  const normalizedName = String(name || '').trim();
  if (!normalizedName) return null;
  return opportunityFilterEmployeeRecords.value.find(employee => (
    employee.name === normalizedName || employee.rawName === normalizedName
  )) || findEmployeeByName(normalizedName);
}

function ownerMatchesDepartment(owner, deptName) {
  const normalizedDept = String(deptName || '').trim();
  if (!normalizedDept) return true;
  const normalizedOwner = String(owner || '').trim();
  if (!normalizedOwner) return false;
  const employee = findOpportunityFilterEmployeeByName(normalizedOwner);
  return employeeMatchesDepartment(employee, normalizedDept);
}

function ownerDepartmentOrderValue(ownerName, rows = allOpportunities.value) {
  const employee = findOpportunityFilterEmployeeByName(ownerName);
  const employeeDepartmentNamesValue = employee ? employeeDepartmentNames(employee) : [];
  if (employeeDepartmentNamesValue.length) {
    const ordered = sortDepartmentNamesByOrder(employeeDepartmentNamesValue, crmDepartmentOrderMap.value);
    return departmentOrderValue({ name: ordered[0] }, crmDepartmentOrderMap.value);
  }
  const normalizedOwner = String(ownerName || '').trim();
  const rowDepartmentNames = sortDepartmentNamesByOrder([...new Set((rows || [])
    .filter(opp => String(deriveOpp(opp).owner || '').trim() === normalizedOwner)
    .flatMap(departmentNamesForOpportunity)
    .filter(Boolean))], crmDepartmentOrderMap.value);
  if (rowDepartmentNames.length) {
    return departmentOrderValue({ name: rowDepartmentNames[0] }, crmDepartmentOrderMap.value);
  }
  return 10_000_000;
}

function sortOwnerNamesByDepartmentOrder(names = [], rows = allOpportunities.value) {
  return [...new Set((Array.isArray(names) ? names : []).map(name => String(name || '').trim()).filter(Boolean))]
    .sort((a, b) => {
      const orderDiff = ownerDepartmentOrderValue(a, rows) - ownerDepartmentOrderValue(b, rows);
      if (orderDiff !== 0) return orderDiff;
      return a.localeCompare(b, 'zh-Hans-CN');
    });
}

function opportunityFixedOrderOwnerNames(deptName = '', rows = allOpportunities.value) {
  const rowOwners = new Set((rows || []).map(row => deriveOpp(row).owner).filter(Boolean));
  const names = [];
  const seen = new Set();
  opportunityFilterEmployeeRecords.value
    .filter(employee => employeeMatchesDepartment(employee, deptName))
    .forEach(employee => {
      const name = String(employee.name || employee.rawName || '').trim();
      if (!name || seen.has(name)) return;
      names.push(name);
      seen.add(name);
    });
  sortOwnerNamesByDepartmentOrder([...rowOwners], rows).forEach(name => {
    if (seen.has(name)) return;
    if (deptName && !ownerMatchesDepartment(name, deptName)) return;
    names.push(name);
    seen.add(name);
  });
  return names;
}

const cloneContact = ct => ({
  id: ct.id,
  name: ct.name || '',
  phone: ct.phone || '',
  wechat: ct.wechat || '',
  position: ct.position || '',
});

function cloneRows(rows) {
  return rows.map(row => ({ ...row }));
}

function cloneContractDetails(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  try {
    return structuredClone(value);
  } catch {
    return JSON.parse(JSON.stringify(value));
  }
}

function rowText(row, key) {
  return String(row?.[key] ?? '').trim();
}

function isPersistedOpportunityId(id) {
  const text = String(id || '');
  return Boolean(text) && !text.startsWith('new-') && !text.startsWith('proc_');
}

function isLecaiOpportunity(opp) {
  return String(opp?.leadSource || '').trim() === '乐采' || String(opp?.lecaiAnnouncementId || '').trim();
}

function opportunityLeadSourceLabel(opp) {
  const value = String(opp?.leadSource || '').trim();
  return value || '-';
}

function opportunityLecaiAnnouncementLabel(opp) {
  const value = String(opp?.lecaiAnnouncementId || '').trim();
  return value || '-';
}

function syncConvertedBoardOpportunity(saved) {
  if (!saved?.id) return;
  if (!isLecaiOpportunity(saved)) {
    convertedBoardRows.value = convertedBoardRows.value.filter(opp => opp.id !== saved.id);
    return;
  }
  convertedBoardRows.value = [
    saved,
    ...convertedBoardRows.value.filter(opp => opp.id !== saved.id),
  ];
}

function syncSelectedOpportunity(saved) {
  if (!saved?.id) return;
  opportunityRows.value = [
    saved,
    ...opportunityRows.value.filter(opp => opp.id !== saved.id),
  ];
  syncConvertedBoardOpportunity(saved);
  selectedOpp.value = saved;
}

function syncOpportunityRow(saved) {
  if (!saved?.id) return;
  opportunityRows.value = [
    saved,
    ...opportunityRows.value.filter(opp => opp.id !== saved.id),
  ];
  syncConvertedBoardOpportunity(saved);
  if (selectedOpp.value?.id === saved.id) {
    selectedOpp.value = saved;
  }
}

function openContractReview(event, opp) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  if (!canAccessContractReview.value || !opp?.canContractReview || effStage(opp) !== '待审合同') return;
  const effective = getEffective(opp);
  contractReviewTarget.value = opp;
  contractReviewDraft.customerId = String(effective.customerId || opp.customerId || '');
  contractReviewDraft.customerName = String(effective.customerName || opp.customerName || '');
  contractReviewDraft.dealerCustomerId = String(effective.dealerCustomerId || opp.dealerCustomerId || '');
  contractReviewDraft.dealerCustomerName = String(effective.dealerCustomerName || opp.dealerCustomerName || '');
  contractReviewDraft.signingCustomerId = String(effective.signingCustomerId || opp.signingCustomerId || '');
  contractReviewDraft.signingCustomerName = String(effective.signingCustomerName || opp.signingCustomerName || '');
  contractReviewDraft.contractNo = String(effective.contractNo || opp.contractNo || '');
  contractReviewDraft.orderTime = String(effective.orderTime || opp.orderTime || '');
  contractReviewDraft.ourAmount = amountInputDisplay(effective.ourAmount);
  contractReviewDraft.totalAmount = amountInputDisplay(effective.totalAmount ?? effective.amount);
  closeContractReviewCustomerPicker();
  contractReviewError.value = '';
  contractReviewSnapshot.value = JSON.stringify(contractReviewDraft);
  contractReviewOpen.value = true;
}

async function openContractReviewFromBoard(opp) {
  if (contractReviewLoading.value || contractReviewSaving.value) return;
  contractReviewLoading.value = true;
  crmError.value = '';
  try {
    const data = await loadOpportunity(opp.id);
    if (crmComponentUnmounted) return;
    if (!data.item?.canContractReview || data.item.stage !== '待审合同') throw new Error('该合同已处理或你已无审核权限，请刷新商机');
    openContractReview(null, data.item);
  } catch (error) {
    if (!crmComponentUnmounted) crmError.value = error?.message || '合同审核读取失败';
  } finally {
    contractReviewLoading.value = false;
  }
}

function resetContractReviewDraft() {
  Object.assign(contractReviewDraft, {
    customerId: '',
    customerName: '',
    dealerCustomerId: '',
    dealerCustomerName: '',
    signingCustomerId: '',
    signingCustomerName: '',
    contractNo: '',
    orderTime: '',
    ourAmount: '',
    totalAmount: '',
  });
}

function closeContractReview() {
  if (contractReviewSaving.value) return;
  if (hasPendingContractReview()) { contractReviewDiscardOpen.value = true; return; }
  discardContractReview();
}

function hasPendingContractReview() {
  return contractReviewOpen.value && JSON.stringify(contractReviewDraft) !== contractReviewSnapshot.value;
}

function discardContractReview() {
  if (contractReviewSaving.value) return;
  contractReviewDiscardOpen.value = false;
  contractReviewOpen.value = false;
  contractReviewTarget.value = null;
  closeContractReviewCustomerPicker();
  resetContractReviewDraft();
  contractReviewError.value = '';
}

function closeContractReviewCustomerPicker() {
  contractReviewCustomerSearchSequence += 1;
  window.clearTimeout(contractReviewCustomerSearchTimer);
  Object.assign(contractReviewCustomerPicker, {
    field: '',
    search: '',
    rows: [],
    loading: false,
    activeIndex: 0,
  });
}

function contractReviewCustomerFieldValue(field) {
  return String(contractReviewDraft[`${field}Name`] || '');
}

async function searchContractReviewCustomers() {
  const field = contractReviewCustomerPicker.field;
  if (!field) return;
  const sequence = ++contractReviewCustomerSearchSequence;
  contractReviewCustomerPicker.loading = true;
  try {
    let rows = [];
    const data = await loadCustomers({
      reference: 1,
      q: contractReviewCustomerPicker.search.trim(),
      ...(field === 'dealerCustomer' ? { categoryLevel1: '经销商' } : {}),
      limit: 40,
      includeMeta: 0,
    });
    rows = Array.isArray(data.customers) ? data.customers : [];
    if (sequence !== contractReviewCustomerSearchSequence || field !== contractReviewCustomerPicker.field) return;
    contractReviewCustomerPicker.rows = rows.filter(customer => !customer.deleted);
    contractReviewCustomerPicker.activeIndex = 0;
  } catch (error) {
    if (sequence === contractReviewCustomerSearchSequence) {
      contractReviewError.value = error?.message || '客户搜索失败';
    }
  } finally {
    if (sequence === contractReviewCustomerSearchSequence) {
      contractReviewCustomerPicker.loading = false;
    }
  }
}

function openContractReviewCustomerPicker(field) {
  window.clearTimeout(contractReviewCustomerSearchTimer);
  contractReviewCustomerPicker.field = field;
  contractReviewCustomerPicker.search = '';
  contractReviewCustomerPicker.rows = [];
  contractReviewCustomerPicker.activeIndex = 0;
  contractReviewError.value = '';
  searchContractReviewCustomers();
}

function updateContractReviewCustomerSearch(field, value) {
  if (contractReviewCustomerPicker.field !== field) {
    contractReviewCustomerPicker.field = field;
  }
  contractReviewCustomerPicker.search = value;
  contractReviewCustomerPicker.activeIndex = 0;
  window.clearTimeout(contractReviewCustomerSearchTimer);
  contractReviewCustomerSearchTimer = window.setTimeout(searchContractReviewCustomers, 180);
}

function selectContractReviewCustomer(field, customer) {
  if (!customer) return;
  contractReviewDraft[`${field}Id`] = String(customer.id || customer.customerId || '');
  contractReviewDraft[`${field}Name`] = String(customer.name || '');
  mergeCustomerRows([customer]);
  if (field === 'dealerCustomer') mergeDealerCustomerRows([customer]);
  closeContractReviewCustomerPicker();
  contractReviewError.value = '';
}

function clearContractReviewCustomer(field) {
  contractReviewDraft[`${field}Id`] = '';
  contractReviewDraft[`${field}Name`] = '';
  closeContractReviewCustomerPicker();
  contractReviewError.value = '';
}

function requestCreateContractReviewCustomer(field) {
  if (!contractReviewOpen.value || !contractReviewTarget.value || !['customer', 'dealerCustomer', 'signingCustomer'].includes(field)) return;
  const label = field === 'dealerCustomer' ? '经销商用户' : field === 'signingCustomer' ? '合同用户' : '终端用户';
  const name = contractReviewCustomerPicker.field === field
    ? String(contractReviewCustomerPicker.search || '').trim()
    : '';
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name,
    ...(field === 'dealerCustomer'
      ? { type: '经销商', categoryLevel1Name: '经销商' }
      : field === 'customer'
        ? { type: '终端用户', categoryLevel1Name: '学校' }
        : {}),
    target: `contract-review-${field}`,
    sourceLabel: label,
    at: Date.now(),
  };
  closeContractReviewCustomerPicker();
}

function onContractReviewCustomerKeydown(field, event) {
  const rows = contractReviewCustomerPicker.rows;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    contractReviewCustomerPicker.activeIndex = Math.min(contractReviewCustomerPicker.activeIndex + 1, Math.max(0, rows.length - 1));
    keepKeyboardHighlightVisible(event, contractReviewCustomerPicker.activeIndex);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    contractReviewCustomerPicker.activeIndex = Math.max(0, contractReviewCustomerPicker.activeIndex - 1);
    keepKeyboardHighlightVisible(event, contractReviewCustomerPicker.activeIndex);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (rows[contractReviewCustomerPicker.activeIndex]) {
      selectContractReviewCustomer(field, rows[contractReviewCustomerPicker.activeIndex]);
    }
  } else if (event.key === 'Escape') {
    closeContractReviewCustomerPicker();
  }
}

function updateContractReviewAmount(key, value) {
  if (!Object.prototype.hasOwnProperty.call(contractReviewDraft, key)) return;
  const raw = String(value ?? '').trim();
  const negative = raw.startsWith('-');
  const formatted = formatAmountInput(negative ? raw.slice(1) : raw);
  contractReviewDraft[key] = negative ? `-${formatted}` : formatted;
  contractReviewError.value = '';
}

async function confirmContractReview() {
  const target = contractReviewTarget.value;
  if (!canAccessContractReview.value || !target?.id || !target.canContractReview || effStage(target) !== '待审合同' || contractReviewSaving.value) return;
  if (!String(contractReviewDraft.contractNo || '').trim()) {
    contractReviewError.value = '合同编号不能为空';
    nextTick(() => contractReviewContractNoInput.value?.focus?.());
    return;
  }
  const ourAmount = parseAmountValue(contractReviewDraft.ourAmount);
  const totalAmount = parseAmountValue(contractReviewDraft.totalAmount);
  contractReviewSaving.value = true;
  contractReviewError.value = '';
  try {
    const saved = await reviewOpportunityContract(target.id, {
      customerId: contractReviewDraft.customerId,
      customerName: contractReviewDraft.customerName,
      dealerCustomerId: contractReviewDraft.dealerCustomerId,
      dealerCustomerName: contractReviewDraft.dealerCustomerName,
      signingCustomerId: contractReviewDraft.signingCustomerId,
      signingCustomerName: contractReviewDraft.signingCustomerName,
      contractNo: contractReviewDraft.contractNo,
      orderTime: contractReviewDraft.orderTime,
      ourAmount,
      totalAmount,
    });
    if (!saved?.id) throw new Error('合同审核失败');
    syncOpportunityRow(saved);
    contractReviewOpen.value = false;
    contractReviewTarget.value = null;
    closeContractReviewCustomerPicker();
    resetContractReviewDraft();
    emit('task-completed', { kind: 'approval', id: saved.id });
  } catch (error) {
    contractReviewError.value = error?.message || '合同审核失败';
  } finally {
    contractReviewSaving.value = false;
  }
}

function mergeOpportunityRow(fresh) {
  if (!fresh?.id) return;
  const mergeRows = rows => rows.map(opp => (
    opp.id === fresh.id ? { ...opp, ...fresh, isBoardLite: false, isDetailLite: false } : opp
  ));
  opportunityRows.value = opportunityRows.value.some(opp => opp.id === fresh.id)
    ? mergeRows(opportunityRows.value)
    : [fresh, ...opportunityRows.value];
  convertedBoardRows.value = convertedBoardRows.value.some(opp => opp.id === fresh.id)
    ? mergeRows(convertedBoardRows.value)
    : convertedBoardRows.value;
  deletedOpportunityRows.value = deletedOpportunityRows.value.some(opp => opp.id === fresh.id)
    ? mergeRows(deletedOpportunityRows.value)
    : deletedOpportunityRows.value;
  if (selectedOpp.value?.id === fresh.id) {
    selectedOpp.value = { ...selectedOpp.value, ...fresh, isBoardLite: false, isDetailLite: false };
  }
}

function mergeOpportunityChildren(oppId, integrators = [], competitors = []) {
  if (!oppId) return;
  opportunityIntegratorRows.value = [
    ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== oppId),
    ...(Array.isArray(integrators) ? integrators : []),
  ];
  opportunityCompetitorRows.value = [
    ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== oppId),
    ...(Array.isArray(competitors) ? competitors : []),
  ];
  delete integratorsMap[oppId];
  delete competitorsMap[oppId];
}

async function hydrateOpportunityDetailsIfNeeded(opp) {
  if (!opp?.id || !isPersistedOpportunityId(opp.id) || isProcurementOpportunity(opp) || !opp.isDetailLite) return;
  try {
    const data = await loadOpportunity(opp.id);
    const fresh = data?.item;
    if (!fresh?.id || selectedOpp.value?.id !== opp.id) return;
    mergeOpportunityChildren(fresh.id, data.integrators, data.competitors);
    mergeOpportunityRow(fresh);
    seedOpportunityChildren(fresh.id);
    scheduleOppContactsLoad(getEffective(fresh).customerId, getEffective(fresh).keyPerson);
    drawerDetailsReady.value = true;
    nextTick(hydrateContractInfoImages);
  } catch (error) {
    if (selectedOpp.value?.id === opp.id) {
      crmError.value = error?.message || '商机详情加载失败';
      drawerDetailsReady.value = true;
    }
  }
}

function getIntegrators(id) {
  if (!id) return [];
  if (!integratorsMap[id]) {
    integratorsMap[id] = cloneRows(opportunityIntegratorRowsByOpportunityId.value.get(String(id)) || []);
  }
  return integratorsMap[id];
}

function getCompetitors(id) {
  if (!id) return [];
  if (!competitorsMap[id]) {
    competitorsMap[id] = cloneRows(opportunityCompetitorRowsByOpportunityId.value.get(String(id)) || []);
  }
  return competitorsMap[id];
}

function normalizeSplitCellValues(rows, key) {
  return rows
    .map(row => String(row?.[key] || '').trim())
    .filter(Boolean);
}

function opportunityListSplitRows(oppId) {
  const competitors = normalizeSplitCellValues(getCompetitors(oppId), 'vendor');
  const integrators = normalizeSplitCellValues(getIntegrators(oppId), 'name');
  const length = Math.max(competitors.length, integrators.length, 1);
  return Array.from({ length }, (_, index) => ({
    competitor: competitors[index] || (competitors.length ? '' : '-'),
    integrator: integrators[index] || (integrators.length ? '' : '-'),
  }));
}

function opportunityListSplitTitle(oppId, key) {
  return opportunityListSplitRows(oppId).map(row => row[key]).join('\n');
}

function getCustomer(opp) {
  if (!opp) return null;
  const cached = customerRows.value.find(c => c.id === opp?.customerId);
  if (cached) return cached;
  return {
    id: opp.customerId || '',
    name: opp.customerName || '',
    province: opp.customerProvince || '',
    city: opp.customerCity || '',
    address: opp.customerAddress || '',
    type: opp.customerType || '',
    level: opp.customerLevel || '',
  };
}

function getEffectiveCustomer(opp) {
  if (!opp) return null;
  const effective = getEffective(opp);
  return customerRows.value.find(c => (
    c.id === effective.customerId ||
    c.id === opp.customerId ||
    c.name === effective.customerName ||
    c.name === opp.customerName
  )) || {
    id: effective.customerId || opp.customerId || '',
    name: effective.customerName || opp.customerName || '',
    province: effective.customerProvince || opp.customerProvince || '',
    city: effective.customerCity || opp.customerCity || '',
    address: effective.customerAddress || opp.customerAddress || '',
    type: effective.customerType || opp.customerType || '',
    level: effective.customerLevel || opp.customerLevel || '',
  };
}

function opportunityCustomerDisplayName(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  const customer = getEffectiveCustomer(opp);
  return String(
    customer?.name
      || effective.customerName
      || opp.customerName
      || '',
  ).trim();
}

function customerDisplayName(customer) {
  return String(customer?.name || '').trim();
}

function opportunityCustomerSearchText(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  return [
    opportunityCustomerDisplayName(opp),
    effective.customerName,
    opp.customerName,
  ].filter(Boolean).join(' ');
}

function mergeCustomerRows(rows = []) {
  const map = new Map();
  [...customerRows.value, ...(Array.isArray(rows) ? rows : [])].forEach(customer => {
    const key = String(customer?.id || customer?.customerId || customer?.name || '').trim();
    if (!key) return;
    map.set(key, customer);
  });
  customerRows.value = [...map.values()];
}

function openCustomerDetail(customer) {
  if (!customer?.id && !customer?.name) return;
  mergeCustomerRows([customer]);
  customerDetailTarget.value = {
    id: customer.id || '',
    name: customer.name || '',
    at: Date.now(),
  };
  if (customer.id) {
    loadCustomer(customer.id)
      .then(freshCustomer => {
        if (!freshCustomer?.id) return;
        mergeCustomerRows([freshCustomer]);
      })
      .catch(() => {});
  }
}

function openOpportunityCustomerDetail(opp = selectedOpp.value) {
  const customer = getEffectiveCustomer(opp);
  if (customer?.id || customer?.name) {
    openCustomerDetail(customer);
  }
}

function getEffectiveSigningCustomer(opp) {
  if (!opp) return null;
  const effective = getEffective(opp);
  return customerRows.value.find(customer => (
    customer.id === effective.signingCustomerId
    || customer.id === opp.signingCustomerId
    || customer.name === effective.signingCustomerName
    || customer.name === opp.signingCustomerName
  )) || {
    id: effective.signingCustomerId || opp.signingCustomerId || '',
    name: effective.signingCustomerName || opp.signingCustomerName || '',
    province: effective.signingCustomerProvince || opp.signingCustomerProvince || '',
    city: effective.signingCustomerCity || opp.signingCustomerCity || '',
  };
}

function opportunitySigningCustomerDisplayName(opp) {
  if (!opp) return '';
  const effective = getEffective(opp);
  const customer = getEffectiveSigningCustomer(opp);
  return String(
    customer?.name
      || effective.signingCustomerName
      || opp.signingCustomerName
      || '',
  ).trim();
}

function openOpportunitySigningCustomerDetail(opp = selectedOpp.value) {
  const customer = getEffectiveSigningCustomer(opp);
  if (customer?.id || customer?.name) {
    openCustomerDetail(customer);
  }
}

async function openIntegratorCustomerDetail(row) {
  const name = String(row?.name || '').trim();
  if (!name) return;
  const matched = [...dealerCustomerRows.value, ...customerRows.value].find(customer => (
    isDealerCustomer(customer) && (customer.id === row.customerId || customer.name === name)
  ));
  if (matched) {
    openCustomerDetail(matched);
    return;
  }
  const fallback = { id: row.customerId || '', name, type: '经销商', deleted: false };
  openCustomerDetail(fallback);
  try {
    const rows = await loadCrmDealers({ q: name, limit: 10, lite: 1 });
    mergeDealerCustomerRows(rows);
    const fresh = rows.find(customer => customer.name === name || (row.customerId && customer.id === row.customerId));
    if (fresh) openCustomerDetail(fresh);
  } catch {
    // Keep the fallback drawer open; the nested customer component will show any permission/load error.
  }
}

function customerByDraft() {
  if (!draft.value) return null;
  return customerRows.value.find(c => c.id === draft.value.customerId || c.name === draft.value.customerName) || {
    id: draft.value.customerId || '',
    name: draft.value.customerName || '',
    province: draft.value.customerProvince || '',
    city: draft.value.customerCity || '',
    address: draft.value.customerAddress || '',
    type: draft.value.customerType || '',
    level: draft.value.customerLevel || '',
  };
}

function signingCustomerByDraft() {
  if (!draft.value) return null;
  return customerRows.value.find(customer => (
    customer.id === draft.value.signingCustomerId
    || customer.name === draft.value.signingCustomerName
  )) || {
    id: draft.value.signingCustomerId || '',
    name: draft.value.signingCustomerName || '',
    province: draft.value.signingCustomerProvince || '',
    city: draft.value.signingCustomerCity || '',
  };
}

function customerDisplayAddress(customer) {
  if (!customer) return '-';
  if (customer.province || customer.city) return `${customer.province || ''}${customer.province && customer.city ? '-' : ''}${customer.city || ''}`;
  return customer.address || '-';
}

function contactDisplay(contact) {
  if (!contact) return '';
  return `${contact.name || ''}${contact.position ? `（${contact.position}）` : ''}${contact.phone ? ` · ${contact.phone}` : ''}`;
}

function parseSelectedContact(text) {
  if (!text) return '';
  return String(text).split('（')[0].split(' · ')[0].trim();
}

const oppCustomerSuggestions = computed(() => {
  if (!oppCustomerFocused.value) return [];
  return oppCustomerOptions.value;
});
const signingCustomerSuggestions = computed(() => {
  if (!signingCustomerFocused.value) return [];
  return signingCustomerOptions.value;
});
const oppCustomerCreateName = computed(() => String(oppCustomerSearch.value || draft.value?.customerName || '').trim());
const canCreateOppCustomer = computed(() => {
  return Boolean(canEditOpportunityCustomerData.value && isEditing.value && draft.value && oppCustomerFocused.value);
});
const signingCustomerCreateName = computed(() => String(signingCustomerSearch.value || draft.value?.signingCustomerName || '').trim());
const canCreateSigningCustomer = computed(() => {
  return Boolean(canEditOpportunityCustomerData.value && isEditing.value && draft.value && signingCustomerFocused.value);
});
const dealerCustomerCreateName = computed(() => String(dealerCustomerSearch.value || '').trim());
const canCreateDealerCustomer = computed(() => {
  return Boolean(canEditOpportunityCustomerData.value && isEditing.value && draft.value && dealerCustomerFocused.value);
});

function requestCreateOppCustomer() {
  if (!canEditOpportunityCustomerData.value) return;
  const name = oppCustomerCreateName.value;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name,
    type: '终端用户',
    target: 'terminal',
    at: Date.now(),
  };
  closeOppCustomerPicker();
}

function requestCreateSigningCustomer() {
  if (!canCreateSigningCustomer.value) return;
  const name = signingCustomerCreateName.value;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name,
    type: '终端用户',
    target: 'signing',
    at: Date.now(),
  };
  closeSigningCustomerPicker();
}

function handleOpportunityCustomerCreated(customer) {
  if (!customer?.id) return;
  const createTarget = customerCreateRequest.value?.target || 'terminal';
  mergeCustomerRows([customer]);
  if (createTarget.startsWith('contract-review-')) {
    const field = createTarget.slice('contract-review-'.length);
    if (field === 'dealerCustomer' && !isDealerCustomer(customer)) {
      contractReviewError.value = '新增客户的一级分类不是经销商，无法选为经销商用户';
    } else if (['customer', 'dealerCustomer', 'signingCustomer'].includes(field)) {
      selectContractReviewCustomer(field, customer);
    }
  } else if (createTarget === 'dealer') {
    if (isDealerCustomer(customer)) {
      mergeDealerCustomerRows([customer]);
      selectDealerCustomer(customer);
    } else {
      crmError.value = '新增客户的一级分类不是经销商，无法选为经销商用户';
    }
  } else if (createTarget === 'signing') {
    selectSigningCustomer(customer);
  } else {
    selectOppCustomer(customer);
  }
  customerCreateRequest.value = null;
  customerDetailTarget.value = null;
}

async function searchOppCustomers() {
  if (!oppCustomerFocused.value) return;
  const requestSeq = ++oppCustomerSearchSeq;
  oppCustomerLoading.value = true;
  oppCustomerOptions.value = [];
  try {
    const data = await loadCustomers({
      reference: 1,
      referenceScope: 'opportunity',
      q: oppCustomerSearch.value.trim(),
      limit: 40,
      includeMeta: 0,
    });
    if (!oppCustomerFocused.value || requestSeq !== oppCustomerSearchSeq) return;
    oppCustomerOptions.value = Array.isArray(data.customers) ? data.customers.filter(customer => !customer.deleted) : [];
  } catch (error) {
    if (requestSeq === oppCustomerSearchSeq) crmError.value = error?.message || '客户搜索失败';
  } finally {
    if (requestSeq === oppCustomerSearchSeq) oppCustomerLoading.value = false;
  }
}

async function searchSigningCustomers() {
  if (!signingCustomerFocused.value) return;
  const requestSeq = ++signingCustomerSearchSeq;
  signingCustomerLoading.value = true;
  signingCustomerOptions.value = [];
  try {
    const data = await loadCustomers({
      reference: 1,
      referenceScope: 'opportunity',
      q: signingCustomerSearch.value.trim(),
      limit: 40,
      includeMeta: 0,
    });
    if (!signingCustomerFocused.value || requestSeq !== signingCustomerSearchSeq) return;
    signingCustomerOptions.value = Array.isArray(data.customers) ? data.customers.filter(customer => !customer.deleted) : [];
  } catch (error) {
    if (requestSeq === signingCustomerSearchSeq) {
      crmError.value = error?.message || '客户搜索失败';
    }
  } finally {
    if (requestSeq === signingCustomerSearchSeq) {
      signingCustomerLoading.value = false;
    }
  }
}

function resetOppContactDrafts() {
  oppContactEditor.editingId = null;
  oppContactEditor.confirmDeleteId = null;
  oppContactEditor.newContact = null;
  Object.assign(oppContactEditor.form, { name: '', phone: '', wechat: '', position: '' });
}

function loadOppContacts(customerId, selectedText = '', options = {}) {
  const rows = (customerContacts.get(customerId) || []).map(cloneContact);
  oppContactRows.value = rows;
  oppContactOriginalIds.value = new Set(rows.map(row => row.id).filter(Boolean));
  oppContactDeleteIds.value = new Set();
  oppContactsDirty.value = false;
  const selectedName = parseSelectedContact(selectedText);
  const selected = rows.find(ct => ct.name === selectedName) || (options.autoSelectFirst ? rows[0] : null);
  oppContactEditor.selectedId = selected?.id || '';
  if (draft.value) draft.value.keyPerson = selected ? contactDisplay(selected) : '';
  resetOppContactDrafts();
}

function clearOppContactRows() {
  oppContactRows.value = [];
  oppContactOriginalIds.value = new Set();
  oppContactDeleteIds.value = new Set();
  oppContactsDirty.value = false;
  resetOppContactDrafts();
}

async function ensureOppContacts(customerId, selectedText = '', options = {}) {
  clearScheduledOppContactsLoad();
  const canApply = () => !options.targetOppId || selectedOpp.value?.id === options.targetOppId;
  if (!customerId) {
    if (canApply()) loadOppContacts('', selectedText, options);
    return [];
  }
  if (customerContacts.has(customerId) || loadingContactCustomerIds.value.has(customerId)) {
    if (!customerContacts.has(customerId) && customerContactLoadPromises.has(customerId)) {
      try {
        await customerContactLoadPromises.get(customerId);
      } catch {
        // The shared request error is handled below if this drawer is still active.
      }
    }
    if (canApply()) loadOppContacts(customerId, selectedText, options);
    return oppContactRows.value;
  }
  loadingContactCustomerIds.value = new Set([...loadingContactCustomerIds.value, customerId]);
  try {
    const loadPromise = loadCustomerContacts(customerId);
    customerContactLoadPromises.set(customerId, loadPromise);
    const contacts = await loadPromise;
    customerContacts.set(customerId, contacts);
    if (canApply()) loadOppContacts(customerId, selectedText, options);
    return contacts;
  } catch (error) {
    if (canApply()) {
      crmError.value = error?.message || '联系人加载失败';
      loadOppContacts(customerId, selectedText, options);
    }
    return [];
  } finally {
    const nextIds = new Set(loadingContactCustomerIds.value);
    nextIds.delete(customerId);
    loadingContactCustomerIds.value = nextIds;
    customerContactLoadPromises.delete(customerId);
  }
}

function clearScheduledOppContactsLoad() {
  window.clearTimeout(oppContactLoadTimer);
  oppContactLoadTimer = null;
}

function scheduleOppContactsLoad(customerId, selectedText = '', options = {}) {
  clearScheduledOppContactsLoad();
  const targetOppId = selectedOpp.value?.id || '';
  oppContactLoadTimer = window.setTimeout(() => {
    oppContactLoadTimer = null;
    if (targetOppId && selectedOpp.value?.id !== targetOppId) return;
    ensureOppContacts(customerId, selectedText, { ...options, targetOppId });
  }, 120);
}

function clearDrawerDetailsDelay() {
  window.clearTimeout(drawerDetailsTimer);
  drawerDetailsTimer = null;
}

function openDrawerDetailsSoon() {
  clearDrawerDetailsDelay();
  drawerDetailsTimer = window.setTimeout(() => {
    drawerDetailsTimer = null;
    drawerDetailsReady.value = true;
    nextTick(hydrateContractInfoImages);
  }, 60);
}

function selectedOpportunityCustomerId() {
  if (draft.value?.customerId) return draft.value.customerId;
  return getEffective(selectedOpp.value).customerId || selectedOpp.value?.customerId || '';
}

function selectedOpportunityKeyPerson() {
  if (draft.value) return draft.value.keyPerson || '';
  return getEffective(selectedOpp.value).keyPerson || '';
}

function selectedOpportunityKeyPersonDisplay() {
  const selected = oppContactRows.value.find(ct => ct.id === oppContactEditor.selectedId);
  return selected ? contactDisplay(selected) : selectedOpportunityKeyPerson();
}

const displayedOpportunityContactRows = computed(() => {
  if (canSelectOpportunityContact.value) return oppContactRows.value;
  const selectedId = oppContactEditor.selectedId;
  if (selectedId) {
    const selected = oppContactRows.value.find(ct => ct.id === selectedId);
    return selected ? [selected] : [];
  }
  const selectedName = parseSelectedContact(selectedOpportunityKeyPerson());
  if (!selectedName) return [];
  const selected = oppContactRows.value.find(ct => ct.name === selectedName);
  return selected ? [selected] : [];
});

async function persistOpportunityChildren(options = {}) {
  const opp = selectedOpp.value;
  if (!canEditSelectedOpportunity.value || !opp?.id || savingOpportunityChildren.value) return null;
  trimBlankChildRows(opp.id);
  if (!validateIntegrators(opp.id)) {
    return null;
  }
  savingOpportunityChildren.value = true;
  crmError.value = '';
  try {
    const payload = opportunityPayloadFromOpp(opp, {
      keyPerson: options.keyPerson ?? selectedOpportunityKeyPerson(),
    });
    const data = await saveOpportunity(payload, {
      integrators: normalizeChildRows(getIntegrators(opp.id), 'integrator'),
      competitors: normalizeChildRows(getCompetitors(opp.id), 'competitor'),
    });
    const saved = data.item;
    if (!saved?.id) throw new Error('商机保存失败');
    syncSelectedOpportunity(saved);
    const savedIntegrators = Array.isArray(data.integrators) ? data.integrators : [];
    const savedCompetitors = Array.isArray(data.competitors) ? data.competitors : [];
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== opp.id),
      ...savedIntegrators,
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== opp.id),
      ...savedCompetitors,
    ];
    integratorsMap[saved.id] = cloneRows(savedIntegrators);
    competitorsMap[saved.id] = cloneRows(savedCompetitors);
    integratorFieldErrors.value = new Set();
    return data;
  } catch (error) {
    crmError.value = error?.message || '商机保存失败';
    return null;
  } finally {
    savingOpportunityChildren.value = false;
  }
}

async function persistOpportunityContacts() {
  if (!canEditOpportunityCustomerData.value) return [];
  const customerId = selectedOpportunityCustomerId();
  if (!customerId) return [];
  try {
    const savedContacts = await saveCustomerContacts(customerId, oppContactRows.value, {
      deleteIds: [...oppContactDeleteIds.value],
    });
    customerContacts.set(customerId, savedContacts);
    oppContactRows.value = savedContacts.map(cloneContact);
    oppContactOriginalIds.value = new Set(oppContactRows.value.map(row => row.id).filter(Boolean));
    oppContactDeleteIds.value = new Set();
    oppContactsDirty.value = false;
    return savedContacts;
  } catch (error) {
    crmError.value = error?.message || '联系人保存失败';
    ensureOppContacts(customerId, selectedOpportunityKeyPerson());
    return [];
  }
}

async function saveOpportunityKeyPerson() {
  if (!canEditSelectedOpportunity.value) return;
  const selected = oppContactRows.value.find(ct => ct.id === oppContactEditor.selectedId);
  const keyPerson = selected ? contactDisplay(selected) : '';
  if (draft.value) {
    draft.value.keyPerson = keyPerson;
    return;
  }
  await persistOpportunityChildren({ keyPerson });
}

function selectOppCustomer(customer) {
  if (!draft.value) return;
  mergeCustomerRows([customer]);
  const previousCustomerId = draft.value.customerId;
  const keepKeyPerson = previousCustomerId && String(previousCustomerId) === String(customer.id) ? draft.value.keyPerson : '';
  draft.value = {
    ...draft.value,
    customerId: customer.id,
    customerName: customer.name,
    customerProvince: customer.province || '',
    customerCity: customer.city || '',
    customerAddress: customer.address || '',
    customerType: customer.categoryLevel1 || '',
    customerLevel: customer.level || '',
    keyPerson: keepKeyPerson,
  };
  closeOppCustomerPicker();
  ensureOppContacts(customer.id, keepKeyPerson);
}

function closeOppCustomerPicker() {
  oppCustomerSearchSeq += 1;
  oppCustomerFocused.value = false;
  oppCustomerSearch.value = '';
  oppCustomerOptions.value = [];
  oppCustomerActiveIndex.value = 0;
  oppCustomerLoading.value = false;
  window.clearTimeout(oppCustomerSearchTimer);
}

function closeSigningCustomerPicker() {
  signingCustomerSearchSeq += 1;
  signingCustomerFocused.value = false;
  signingCustomerSearch.value = '';
  signingCustomerOptions.value = [];
  signingCustomerActiveIndex.value = 0;
  signingCustomerLoading.value = false;
  window.clearTimeout(signingCustomerSearchTimer);
}

function selectSigningCustomer(customer) {
  if (!draft.value || !customer) return;
  draft.value = {
    ...draft.value,
    signingCustomerId: customer.id || '',
    signingCustomerName: customer.name || '',
    signingCustomerName: customer.name || '',
    signingCustomerName: customer.name || '',
    signingCustomerProvince: customer.province || '',
    signingCustomerCity: customer.city || '',
  };
  mergeCustomerRows([customer]);
  closeSigningCustomerPicker();
}

function clearSigningCustomer() {
  if (!draft.value) return;
  draft.value = {
    ...draft.value,
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerName: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
  };
  closeSigningCustomerPicker();
}

function openSigningCustomerPicker() {
  if (!canEditOpportunityCustomerData.value || !isEditing.value || !draft.value) return;
  closeOppCustomerPicker();
  closeDealerCustomerPicker();
  closeIntegratorPicker();
  signingCustomerSearch.value = '';
  signingCustomerOptions.value = [];
  signingCustomerFocused.value = true;
  signingCustomerActiveIndex.value = 0;
  searchSigningCustomers();
  nextTick(() => signingCustomerSearchInput.value?.focus?.());
}

function onSigningCustomerKeydown(event) {
  const options = signingCustomerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    signingCustomerActiveIndex.value = Math.min(signingCustomerActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, signingCustomerActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    signingCustomerActiveIndex.value = Math.max(0, signingCustomerActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, signingCustomerActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[signingCustomerActiveIndex.value]) {
      selectSigningCustomer(options[signingCustomerActiveIndex.value]);
    } else if (canCreateSigningCustomer.value) {
      requestCreateSigningCustomer();
    }
  } else if (event.key === 'Escape') {
    closeSigningCustomerPicker();
  }
}

function selectContractCustomer(customer) {
  if (!customer?.id) return;
  mergeCustomerRows([customer]);
  selectOppCustomer(customer);
}

const dealerCustomerSuggestions = computed(() => {
  if (!dealerCustomerFocused.value) return [];
  const term = dealerCustomerSearch.value.trim().toLowerCase();
  return dealerCustomerOptions.value
    .filter(customer => !term || dealerMatchesSearch(customer, term))
    .slice(0, 40);
});

function closeDealerCustomerPicker() {
  dealerCustomerFocused.value = false;
  dealerCustomerSearch.value = '';
  dealerCustomerActiveIndex.value = 0;
  dealerCustomerLoading.value = false;
  window.clearTimeout(dealerCustomerSearchTimer);
}

async function searchDealerCustomers() {
  if (!dealerCustomerFocused.value) return;
  dealerCustomerLoading.value = true;
  try {
    const rows = await loadCrmDealers({ q: dealerCustomerSearch.value.trim(), limit: 60, lite: 1 });
    mergeDealerCustomerRows(rows);
  } catch (error) {
    crmError.value = error?.message || '经销商搜索失败';
  } finally {
    dealerCustomerLoading.value = false;
  }
}

function scheduleDealerCustomerSearch(delay = 180) {
  window.clearTimeout(dealerCustomerSearchTimer);
  dealerCustomerSearchTimer = window.setTimeout(searchDealerCustomers, delay);
}

function openDealerCustomerPicker() {
  if (!canEditOpportunityCustomerData.value || !isEditing.value || !draft.value) return;
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  closeIntegratorPicker();
  dealerCustomerSearch.value = '';
  dealerCustomerFocused.value = true;
  dealerCustomerActiveIndex.value = 0;
  searchDealerCustomers();
}

function onDealerCustomerSearchInput(value) {
  dealerCustomerSearch.value = value;
  dealerCustomerActiveIndex.value = 0;
  scheduleDealerCustomerSearch();
}

function requestCreateDealerCustomer() {
  if (!canCreateDealerCustomer.value) return;
  const name = dealerCustomerCreateName.value;
  customerDetailTarget.value = null;
  customerCreateRequest.value = {
    name,
    type: '经销商',
    categoryLevel1Name: '经销商',
    target: 'dealer',
    at: Date.now(),
  };
  closeDealerCustomerPicker();
}

function selectDealerCustomer(customer) {
  if (!draft.value || !isDealerCustomer(customer)) return;
  draft.value = {
    ...draft.value,
    dealerCustomerId: customer.id || '',
    dealerCustomerName: customer.name || '',
    dealerCustomerProvince: customer.province || '',
    dealerCustomerCity: customer.city || '',
  };
  mergeDealerCustomerRows([customer]);
  closeDealerCustomerPicker();
}

function clearDealerCustomer() {
  if (!draft.value) return;
  draft.value = {
    ...draft.value,
    dealerCustomerId: '',
    dealerCustomerName: '',
    dealerCustomerProvince: '',
    dealerCustomerCity: '',
  };
  closeDealerCustomerPicker();
}

function onDealerCustomerKeydown(event) {
  const options = dealerCustomerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    dealerCustomerActiveIndex.value = Math.min(dealerCustomerActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, dealerCustomerActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    dealerCustomerActiveIndex.value = Math.max(0, dealerCustomerActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, dealerCustomerActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[dealerCustomerActiveIndex.value]) {
      selectDealerCustomer(options[dealerCustomerActiveIndex.value]);
    } else if (canCreateDealerCustomer.value) {
      requestCreateDealerCustomer();
    }
  } else if (event.key === 'Escape') {
    closeDealerCustomerPicker();
  }
}

function openOppCustomerPicker() {
  if (!canEditOpportunityCustomerData.value || !isEditing.value || !draft.value) return;
  closeSigningCustomerPicker();
  closeDealerCustomerPicker();
  closeIntegratorPicker();
  oppCustomerSearch.value = '';
  oppCustomerOptions.value = [];
  oppCustomerFocused.value = true;
  oppCustomerActiveIndex.value = 0;
  searchOppCustomers();
  nextTick(() => oppCustomerSearchInput.value?.focus?.());
}

function onOppCustomerKeydown(event) {
  const options = oppCustomerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppCustomerActiveIndex.value = Math.min(oppCustomerActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppCustomerActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppCustomerActiveIndex.value = Math.max(0, oppCustomerActiveIndex.value - 1);
    keepKeyboardHighlightVisible(event, oppCustomerActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[oppCustomerActiveIndex.value]) {
      selectOppCustomer(options[oppCustomerActiveIndex.value]);
    } else if (canCreateOppCustomer.value) {
      requestCreateOppCustomer();
    }
  } else if (event.key === 'Escape') {
    closeOppCustomerPicker();
  }
}

async function selectOppContact(id) {
  if (!canSelectOpportunityContact.value) return;
  const nextId = oppContactEditor.selectedId === id ? '' : id;
  const contact = oppContactRows.value.find(ct => ct.id === nextId);
  oppContactEditor.selectedId = nextId;
  if (draft.value) draft.value.keyPerson = contact ? contactDisplay(contact) : '';
  if (!draft.value) await saveOpportunityKeyPerson();
}

function shouldIgnoreOppContactRowSelection(event) {
  const container = event.currentTarget?.closest?.('.crm-data-scroll');
  return Boolean(
    container?.dataset.dragged === 'true'
    || event.target?.closest?.('button,input,textarea,select,[data-opp-contact-action]'),
  );
}

function selectOppContactRow(event, id) {
  if (shouldIgnoreOppContactRowSelection(event)) return;
  selectOppContact(id);
}

function writeOppContacts(rows) {
  const customerId = selectedOpportunityCustomerId();
  if (!customerId) return;
  const cloned = rows.map(cloneContact);
  customerContacts.set(customerId, cloned);
  oppContactRows.value = cloned;
  oppContactsDirty.value = true;
}

function startOppContactEdit(ct) {
  if (!canEditOpportunityContacts.value) return;
  oppContactEditor.editingId = ct.id;
  oppContactEditor.confirmDeleteId = null;
  oppContactEditor.newContact = null;
  Object.assign(oppContactEditor.form, cloneContact(ct));
}

function cancelOppContactEdit() {
  oppContactEditor.editingId = null;
  oppContactEditor.confirmDeleteId = null;
}

async function saveOppContactEdit() {
  if (!canEditOpportunityContacts.value || !oppContactEditor.editingId) return;
  const rows = oppContactRows.value.map(ct => (
    ct.id === oppContactEditor.editingId ? cloneContact({ ...ct, ...oppContactEditor.form, id: ct.id }) : ct
  ));
  writeOppContacts(rows);
  const selected = rows.find(ct => ct.id === oppContactEditor.selectedId);
  if (draft.value && selected) draft.value.keyPerson = contactDisplay(selected);
  resetOppContactDrafts();
  if (!draft.value) {
    await persistOpportunityContacts();
    await saveOpportunityKeyPerson();
  }
}

function startNewOppContact() {
  if (!canEditOpportunityContacts.value || !selectedOpportunityCustomerId() || oppContactEditor.editingId || oppContactEditor.newContact) return;
  oppContactEditor.newContact = { name: '', phone: '', wechat: '', position: '' };
}

async function saveNewOppContact() {
  if (!canEditOpportunityContacts.value || !selectedOpportunityCustomerId() || !oppContactEditor.newContact?.name?.trim()) return;
  const contact = cloneContact({
    ...oppContactEditor.newContact,
    id: `opp-ct-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    name: oppContactEditor.newContact.name.trim(),
    phone: oppContactEditor.newContact.phone?.trim() || '',
    wechat: oppContactEditor.newContact.wechat?.trim() || '',
    position: oppContactEditor.newContact.position?.trim() || '',
  });
  writeOppContacts([...oppContactRows.value, contact]);
  oppContactEditor.selectedId = contact.id;
  if (draft.value) draft.value.keyPerson = contactDisplay(contact);
  oppContactEditor.newContact = null;
  if (!draft.value) {
    await persistOpportunityContacts();
    await saveOpportunityKeyPerson();
  }
}

async function deleteOppContact(id) {
  if (!canEditOpportunityContacts.value) return;
  const rows = oppContactRows.value.filter(ct => ct.id !== id);
  writeOppContacts(rows);
  if (oppContactOriginalIds.value.has(id)) {
    const nextDeleteIds = new Set(oppContactDeleteIds.value);
    nextDeleteIds.add(id);
    oppContactDeleteIds.value = nextDeleteIds;
  }
  if (oppContactEditor.selectedId === id) {
    const next = rows[0];
    oppContactEditor.selectedId = next?.id || '';
    if (draft.value) draft.value.keyPerson = next ? contactDisplay(next) : '';
  }
  resetOppContactDrafts();
  if (!draft.value) {
    await persistOpportunityContacts();
    await saveOpportunityKeyPerson();
  }
}

function isDealerCustomer(customer) {
  return String(customer?.categoryLevel1 || customer?.type || '').trim() === '经销商';
}

function dealerMatchesSearch(customer, term) {
  if (!term) return false;
  return [customer.name, customer.categoryLevel1, customer.province, customer.city, customer.owner]
    .filter(Boolean)
    .some(value => String(value).toLowerCase().includes(term));
}

function dealerCustomerKey(customer) {
  return String(customer?.id || customer?.customerId || customer?.name || '').trim();
}

function mergeDealerCustomerRows(rows = []) {
  const map = new Map();
  [...dealerCustomerRows.value, ...rows].forEach(customer => {
    if (!isDealerCustomer(customer)) return;
    const key = dealerCustomerKey(customer);
    if (!key) return;
    map.set(key, customer);
  });
  dealerCustomerRows.value = [...map.values()];
}

const dealerCustomerOptions = computed(() => {
  const map = new Map();
  [...dealerCustomerRows.value, ...customerRows.value.filter(isDealerCustomer)].forEach(customer => {
    if (!isDealerCustomer(customer)) return;
    const key = dealerCustomerKey(customer);
    if (!key || map.has(key)) return;
    map.set(key, customer);
  });
  return [...map.values()];
});

const integratorCustomerOptions = computed(() => {
  const term = integratorPicker.search.trim().toLowerCase();
  return dealerCustomerOptions.value
    .map((customer, index) => ({ customer, index, matched: dealerMatchesSearch(customer, term) }))
    .sort((left, right) => Number(right.matched) - Number(left.matched) || left.index - right.index)
    .map(item => item.customer);
});

function openIntegratorPicker(row) {
  const nextSearch = row.name || '';
  const searchUnchanged = integratorPicker.search === nextSearch;
  integratorPicker.rowId = row.id;
  integratorPicker.search = nextSearch;
  integratorPicker.activeIndex = 0;
  if (searchUnchanged) {
    scheduleIntegratorCustomerSearch(0);
  }
}

function closeIntegratorPicker() {
  integratorPicker.rowId = null;
  integratorPicker.search = '';
  integratorPicker.activeIndex = 0;
}

function selectIntegratorCustomer(oppId, rowId, customer) {
  updateIntegrator(oppId, rowId, 'name', customer.name);
  closeIntegratorPicker();
}

async function searchIntegratorCustomers() {
  if (!integratorPicker.rowId) return;
  integratorPicker.loading = true;
  try {
    const rows = await loadCrmDealers({
      q: integratorPicker.search.trim(),
      limit: 60,
      lite: 1,
    });
    mergeDealerCustomerRows(rows);
  } catch (error) {
    crmError.value = error?.message || '经销商搜索失败';
  } finally {
    integratorPicker.loading = false;
  }
}

function scheduleIntegratorCustomerSearch(delay = 180) {
  window.clearTimeout(integratorSearchTimer);
  integratorSearchTimer = window.setTimeout(searchIntegratorCustomers, delay);
}

function onIntegratorSearchKeydown(event, oppId, rowId) {
  const options = integratorCustomerOptions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    integratorPicker.activeIndex = Math.min(integratorPicker.activeIndex + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, integratorPicker.activeIndex);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    integratorPicker.activeIndex = Math.max(0, integratorPicker.activeIndex - 1);
    keepKeyboardHighlightVisible(event, integratorPicker.activeIndex);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[integratorPicker.activeIndex]) selectIntegratorCustomer(oppId, rowId, options[integratorPicker.activeIndex]);
  } else if (event.key === 'Escape') {
    closeIntegratorPicker();
  }
}

function contractAttachmentIdFromText(value) {
  let hash = 0;
  String(value || '').split('').forEach(char => {
    hash = ((hash << 5) - hash + char.charCodeAt(0)) | 0;
  });
  return `contract-file-${Math.abs(hash)}`;
}

function filenameFromPath(path) {
  return String(path || '').split(/[\\/]/).filter(Boolean).pop() || '';
}

function normalizeContractAttachmentItem(item) {
  if (!item) return null;
  if (typeof item === 'string') {
    const text = item.trim();
    if (!text) return null;
    return {
      id: contractAttachmentIdFromText(text),
      name: filenameFromPath(text) || text,
      path: text,
      size: 0,
      uploadedAt: '',
      uploadedBy: '',
    };
  }
  if (typeof item !== 'object') return null;
  const path = String(item.path || item.filePath || item.localPath || '').trim();
  const name = String(item.name || item.fileName || filenameFromPath(path) || '').trim();
  if (!path) return null;
  return {
    id: String(item.id || contractAttachmentIdFromText(path)).trim(),
    name: name || filenameFromPath(path) || '合同文件',
    path,
    size: Number(item.size || 0) || 0,
    uploadedAt: item.uploadedAt || '',
    uploadedBy: item.uploadedBy || '',
  };
}

function normalizeContractAttachments(value) {
  let rawItems = [];
  if (Array.isArray(value)) {
    rawItems = value;
  } else if (value && typeof value === 'object') {
    rawItems = [value];
  } else if (typeof value === 'string') {
    const text = value.trim();
    if (!text) return [];
    try {
      return normalizeContractAttachments(JSON.parse(text));
    } catch {
      rawItems = [text];
    }
  }
  const seen = new Set();
  return rawItems
    .map(normalizeContractAttachmentItem)
    .filter(Boolean)
    .filter(item => {
      const key = item.id || item.path;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
}

function formatContractAttachmentSize(size) {
  const bytes = Number(size || 0);
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes}B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)}MB`;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/`/g, '&#96;');
}

function isContractInfoImage(file, attachment = null) {
  const type = String(file?.type || '').toLowerCase();
  if (type.startsWith('image/')) return true;
  return /\.(png|jpe?g|gif|webp|bmp|svg)$/i.test(String(attachment?.name || file?.name || ''));
}

function registerContractInfoObjectUrl(url) {
  if (url) contractInfoObjectUrls.add(url);
  return url;
}

function revokeContractInfoObjectUrls() {
  contractInfoObjectUrls.forEach(url => window.URL.revokeObjectURL(url));
  contractInfoObjectUrls.clear();
}

function contractInfoFileAttrs(attachment) {
  return [
    'data-contract-info-file="1"',
    `data-contract-file-id="${escapeAttr(attachment.id)}"`,
    `data-contract-file-name="${escapeAttr(attachment.name)}"`,
    `data-contract-file-path="${escapeAttr(attachment.path)}"`,
    `data-contract-file-size="${escapeAttr(attachment.size || 0)}"`,
  ].join(' ');
}

function contractInfoAttachmentFromElement(target) {
  const element = target?.closest?.('[data-contract-info-file="1"]');
  if (!element) return null;
  return normalizeContractAttachmentItem({
    id: element.getAttribute('data-contract-file-id') || '',
    name: element.getAttribute('data-contract-file-name') || '',
    path: element.getAttribute('data-contract-file-path') || '',
    size: element.getAttribute('data-contract-file-size') || 0,
  });
}

function sanitizeContractInfoHtml(html, { stripPreviewSrc = false } = {}) {
  if (!html) return '';
  const wrapper = document.createElement('div');
  wrapper.innerHTML = String(html || '');
  wrapper.querySelectorAll('script,style,iframe,object,embed,link,meta').forEach(node => node.remove());
  wrapper.querySelectorAll('*').forEach(node => {
    Array.from(node.attributes).forEach(attr => {
      const name = attr.name.toLowerCase();
      const value = String(attr.value || '');
      if (name.startsWith('on')) {
        node.removeAttribute(attr.name);
        return;
      }
      if ((name === 'href' || name === 'src') && /^\s*javascript:/i.test(value)) {
        node.removeAttribute(attr.name);
      }
    });
    if (node.matches('a[data-contract-info-file="1"]')) {
      node.setAttribute('href', '#');
    }
    if (stripPreviewSrc && node.matches('img[data-contract-info-file="1"]')) {
      const src = String(node.getAttribute('src') || '');
      if (!src || src.startsWith('blob:') || src.startsWith('data:')) {
        node.removeAttribute('src');
      }
    }
  });
  return wrapper.innerHTML.trim();
}

function contractInfoHtmlForSave(value) {
  return sanitizeContractInfoHtml(value, { stripPreviewSrc: true });
}

function contractInfoDisplayHtml(value) {
  return sanitizeContractInfoHtml(value, { stripPreviewSrc: true });
}

function hasContractInfoContent(value) {
  const wrapper = document.createElement('div');
  wrapper.innerHTML = sanitizeContractInfoHtml(value, { stripPreviewSrc: true });
  return Boolean(wrapper.textContent?.trim() || wrapper.querySelector('[data-contract-info-file="1"]'));
}

function activeRichRecordField() {
  if (drawerStatusValue() === '失败/放弃') return 'failureReason';
  const stage = drawerStageValue();
  if (stage === '中标待签') return 'winRecord';
  return '';
}

function richRecordLabel(field = activeRichRecordField()) {
  if (field === 'winRecord') return '中标记录';
  if (field === 'contractInfo') return '合同记录';
  if (field === 'failureReason') return '失败放弃说明';
  return '阶段记录';
}

function syncContractInfoEditorHtml() {
  const field = activeRichRecordField();
  if (!field || !contractInfoEditor.value || !draft.value) return;
  const nextHtml = sanitizeContractInfoHtml(draft.value[field] || '', { stripPreviewSrc: true });
  if (contractInfoEditor.value.innerHTML !== nextHtml) {
    contractInfoEditor.value.innerHTML = nextHtml;
  }
  hydrateContractInfoImages();
}

function onContractInfoInput() {
  const field = activeRichRecordField();
  if (!field || !contractInfoEditor.value) return;
  updateDraft(field, sanitizeContractInfoHtml(contractInfoEditor.value.innerHTML));
}

function runContractInfoCommand(command) {
  if (!contractInfoEditor.value) return;
  contractInfoEditor.value.focus();
  document.execCommand(command, false, null);
  onContractInfoInput();
}

function triggerContractInfoFileUpload() {
  if (!canEditSelectedOpportunity.value || !isEditing.value || !draft.value || uploadingContractInfoFile.value) return;
  contractInfoFileInput.value?.click?.();
}

function buildContractInfoFileHtml(attachment, file = null) {
  const attrs = contractInfoFileAttrs(attachment);
  const name = escapeHtml(attachment.name || '附件');
  const size = formatContractAttachmentSize(attachment.size);
  if (isContractInfoImage(file, attachment)) {
    const objectUrl = file ? registerContractInfoObjectUrl(window.URL.createObjectURL(file)) : '';
    const srcAttr = objectUrl ? ` src="${escapeAttr(objectUrl)}"` : '';
    return `<figure class="crm-contract-info-figure" contenteditable="false"><img ${attrs}${srcAttr} alt="${name}" class="crm-contract-info-image" style="max-width:100%;max-height:240px;border:1px solid #e5e7eb;border-radius:6px;display:block;object-fit:contain;background:#fff;" /><figcaption class="crm-contract-info-caption" style="margin-top:4px;font-size:12px;color:#64748b;">${name}${size ? ` · ${escapeHtml(size)}` : ''}</figcaption></figure><p><br></p>`;
  }
  return `<p><a href="#" ${attrs} class="crm-contract-info-file" contenteditable="false" style="display:inline-flex;max-width:100%;align-items:center;gap:6px;border:1px solid #dbeafe;border-radius:6px;background:#eff6ff;padding:5px 8px;font-size:13px;font-weight:600;color:#2563eb;text-decoration:none;"><span>附件</span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${name}</span>${size ? `<span style="flex-shrink:0;color:#64748b;font-weight:500;">${escapeHtml(size)}</span>` : ''}</a></p>`;
}

function insertContractInfoHtml(html) {
  if (!contractInfoEditor.value || !html) return;
  contractInfoEditor.value.focus();
  document.execCommand('insertHTML', false, html);
  onContractInfoInput();
  hydrateContractInfoImages();
}

async function uploadContractInfoFiles(files) {
  if (!canEditSelectedOpportunity.value || !files.length || !draft.value) return;
  const oversized = files.find(file => file.size > CONTRACT_ATTACHMENT_MAX_SIZE);
  if (oversized) {
    crmError.value = `${richRecordLabel()}文件「${oversized.name}」不能超过10MB`;
    return;
  }
  uploadingContractInfoFile.value = true;
  crmError.value = '';
  try {
    const opportunityId = isPersistedOpportunityId(selectedOpp.value?.id) ? selectedOpp.value.id : '';
    const uploaded = await uploadOpportunityContractAttachments(files, { opportunityId });
    const html = uploaded.map((attachment, index) => buildContractInfoFileHtml(attachment, files[index])).join('');
    insertContractInfoHtml(html);
  } catch (error) {
    crmError.value = error?.message || `${richRecordLabel()}文件上传失败`;
  } finally {
    uploadingContractInfoFile.value = false;
  }
}

async function onContractInfoFilesChange(event) {
  const files = Array.from(event.target?.files || []);
  if (event.target) event.target.value = '';
  await uploadContractInfoFiles(files);
}

function insertContractInfoPlainText(text) {
  const lines = String(text || '').split(/\r?\n/);
  const html = lines.map(line => line.trim() ? `<p>${escapeHtml(line)}</p>` : '<p><br></p>').join('');
  insertContractInfoHtml(html);
}

function onContractInfoPaste(event) {
  const files = Array.from(event.clipboardData?.files || []);
  if (files.length) {
    event.preventDefault();
    uploadContractInfoFiles(files);
    return;
  }
  const text = event.clipboardData?.getData('text/plain') || '';
  if (text) {
    event.preventDefault();
    insertContractInfoPlainText(text);
  }
}

function onContractInfoDrop(event) {
  const files = Array.from(event.dataTransfer?.files || []);
  if (!files.length) return;
  event.preventDefault();
  uploadContractInfoFiles(files);
}

async function downloadContractInfoFile(attachment) {
  if (!selectedOpp.value?.id || !isPersistedOpportunityId(selectedOpp.value.id) || !attachment?.id) return;
  downloadingContractAttachmentId.value = attachment.id;
  crmError.value = '';
  try {
    const data = await downloadOpportunityContractAttachment(selectedOpp.value.id, attachment.id);
    const objectUrl = registerContractInfoObjectUrl(window.URL.createObjectURL(data.blob));
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = data.filename || attachment.name || `${richRecordLabel()}文件`;
    document.body.appendChild(link);
    link.click();
    link.remove();
  } catch (error) {
    crmError.value = error?.message || `${richRecordLabel()}文件下载失败`;
  } finally {
    downloadingContractAttachmentId.value = '';
  }
}

function onContractInfoRichClick(event) {
  const attachment = contractInfoAttachmentFromElement(event.target);
  if (!attachment) return;
  event.preventDefault();
  downloadContractInfoFile(attachment);
}

async function hydrateContractInfoImages() {
  await nextTick();
  const roots = [contractInfoEditor.value, contractInfoView.value].filter(Boolean);
  if (!roots.length || !selectedOpp.value?.id || !isPersistedOpportunityId(selectedOpp.value.id)) return;
  roots.forEach(root => {
    root.querySelectorAll('img[data-contract-info-file="1"]').forEach(async img => {
      const currentSrc = String(img.getAttribute('src') || '');
      if (currentSrc && !currentSrc.startsWith('blob:')) return;
      if (img.dataset.contractImageLoading === '1') return;
      const attachment = contractInfoAttachmentFromElement(img);
      if (!attachment) return;
      img.dataset.contractImageLoading = '1';
      try {
        const data = await downloadOpportunityContractAttachment(selectedOpp.value.id, attachment.id);
        img.src = registerContractInfoObjectUrl(window.URL.createObjectURL(data.blob));
      } catch {
        img.alt = `${attachment.name || '截图'} 加载失败`;
      } finally {
        img.dataset.contractImageLoading = '';
      }
    });
  });
}

function normalizeOpportunityStatus(value) {
  const text = String(value || '').trim();
  return opportunityStatusSet.has(text) ? text : '进行中';
}

function opportunityStatus(opp) {
  if (opp?.stage === '失败/放弃') return '失败/放弃';
  return normalizeOpportunityStatus(opp?.status);
}

function isOpportunityFailed(opp) {
  return opportunityStatus(opp) === '失败/放弃';
}

function normalizeAuxiliaryExpenseBudget(value, { forSave = false } = {}) {
  const raw = String(value ?? '').replace(/[\s,]/g, '').trim();
  if (!raw || !/^(?:\d+(?:\.\d*)?|\.\d*)$/.test(raw)) return '';
  let normalized = raw.startsWith('.') ? `0${raw}` : raw;
  if (normalized.includes('.')) {
    const [integerPart, decimalPart = ''] = normalized.split('.');
    normalized = `${integerPart}.${decimalPart.slice(0, 2)}`;
  }
  if (forSave && normalized.endsWith('.')) normalized = normalized.slice(0, -1);
  const parsed = Number(normalized);
  if (!Number.isFinite(parsed) || parsed < 0) return '';
  return normalized;
}

function normalizeAuxiliaryExpenses(value, { forSave = false } = {}) {
  const sourceRows = Array.isArray(value)
    ? value.filter(row => row && typeof row === 'object')
    : (value && typeof value === 'object'
      ? Object.entries(value).map(([key, row]) => (
        row && typeof row === 'object' ? { ...row, key: row.key || key } : { key, budget: row }
      ))
      : []);
  const usedIndexes = new Set();

  return auxiliaryExpenseDefinitions.map((definition, definitionIndex) => {
    let sourceIndex = sourceRows.findIndex((row, index) => (
      !usedIndexes.has(index) && String(row.key || '').trim() === definition.key
    ));
    if (sourceIndex < 0) {
      sourceIndex = sourceRows.findIndex((row, index) => (
        !usedIndexes.has(index) && String(row.name || '').trim() === definition.name
      ));
    }
    if (sourceIndex < 0) {
      const positionalRow = sourceRows[definitionIndex];
      const hasIdentity = String(positionalRow?.key || positionalRow?.name || '').trim();
      if (positionalRow && !hasIdentity && !usedIndexes.has(definitionIndex)) sourceIndex = definitionIndex;
    }
    if (sourceIndex >= 0) usedIndexes.add(sourceIndex);

    const source = sourceIndex >= 0 ? sourceRows[sourceIndex] : {};
    const payer = String(source.payer || '').trim();
    const normalized = {
      key: definition.key,
      name: definition.name,
      payer: auxiliaryExpensePayerSet.has(payer) ? payer : '',
      budget: normalizeAuxiliaryExpenseBudget(source.budget, { forSave }),
      note: String(source.note || '').trim(),
    };
    if (source.estimate && typeof source.estimate === 'object' && !Array.isArray(source.estimate) && Object.keys(source.estimate).length) {
      normalized.estimate = cloneContractDetails(source.estimate);
    }
    return normalized;
  });
}

function formatAuxiliaryExpenseBudget(value) {
  const normalized = normalizeAuxiliaryExpenseBudget(value, { forSave: true });
  if (!normalized) return '-';
  const [integerPart, decimalPart = ''] = normalized.split('.');
  const groupedInteger = integerPart.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return `¥${groupedInteger}.${decimalPart.padEnd(2, '0')}`;
}

function buildDraft(opp) {
  const owner = opp.owner || '';
  const rawTotalAmount = opp.totalAmount ?? opp.amount;
  const rawOurAmount = opp.ourAmount;
  const totalAmount = rawTotalAmount === undefined || rawTotalAmount === null || rawTotalAmount === '' ? '' : Number(rawTotalAmount);
  const ourAmount = rawOurAmount === undefined || rawOurAmount === null || rawOurAmount === '' ? '' : Number(rawOurAmount);
  const projectMonth = opp.projectTime || opp.expectedCloseDate?.slice(0, 7) || '';
  const rawProbability = opp.probability;
  const rawStage = String(opp.stage || '').trim();
  const status = normalizeOpportunityStatus(opp.status || (rawStage === '失败/放弃' ? '失败/放弃' : '进行中'));
  const stage = rawStage && rawStage !== '失败/放弃' && (manualStageSet.has(rawStage) || systemOpportunityStages.has(rawStage)) ? rawStage : '在跟线索';
  return {
    id: opp.id || '',
    name: opp.name || '',
    contractNo: opp.contractNo || '',
    orderTime: opp.orderTime || '',
    probability: rawProbability === undefined || rawProbability === null || rawProbability === '' ? '' : Number(rawProbability),
    ourAmount,
    totalAmount,
    amount: totalAmount || '',
    projectTime: projectMonth,
    expectedCloseDate: opp.expectedCloseDate || (projectMonth ? `${projectMonth}-01` : ''),
    contractSigningDate: opp.contractSigningDate || '',
    contractType: opp.contractType || '',
    signingCompany: opp.signingCompany || '',
    auxiliaryExpenses: normalizeAuxiliaryExpenses(opp.auxiliaryExpenses),
    contractDetails: cloneContractDetails(opp.contractDetails),
    owner,
    ownerUserId: opp.ownerUserId || '',
    dept: departmentLabelForOpportunity(opp) || primaryDepartmentNameForOwner(owner),
    participants: Array.isArray(opp.participants) ? [...opp.participants] : [],
    solutionOwnerUserId: opp.solutionOwnerUserId || '',
    solutionOwnerName: opp.solutionOwnerName || '',
    customerId: opp.customerId || '',
    customerName: opp.customerName || '',
    customerProvince: opp.customerProvince || '',
    customerCity: opp.customerCity || '',
    customerAddress: opp.customerAddress || '',
    customerType: opp.customerType || '',
    customerLevel: opp.customerLevel || '',
    signingCustomerId: opp.signingCustomerId || '',
    signingCustomerName: opp.signingCustomerName || '',
    signingCustomerName: opp.signingCustomerName || '',
    signingCustomerName: opp.signingCustomerName || '',
    signingCustomerProvince: opp.signingCustomerProvince || '',
    signingCustomerCity: opp.signingCustomerCity || '',
    dealerCustomerId: opp.dealerCustomerId || '',
    dealerCustomerName: opp.dealerCustomerName || '',
    dealerCustomerProvince: opp.dealerCustomerProvince || '',
    dealerCustomerCity: opp.dealerCustomerCity || '',
    stage,
    status,
    statusReason: opp.statusReason || '',
    leadSource: opp.leadSource || '',
    lecaiAnnouncementId: opp.lecaiAnnouncementId || '',
    source: opp.source || '',
    competitor: opp.competitor || '',
    lastFollowTime: opp.lastFollowTime || '',
    starred: Boolean(opp.starred),
    expectedCompletionStartDate: opp.expectedCompletionStartDate || '',
    expectedCompletionEndDate: opp.expectedCompletionEndDate || '',
    deadlineMustFinish: opp.deadlineMustFinish === true ? true : (opp.deadlineMustFinish === false ? false : ''),
    stageDesc: opp.stageDesc || '',
    bidTime: opp.bidTime || '',
    bidRemark: opp.bidRemark || '',
    winRecord: opp.winRecord || '',
    contractAttachment: normalizeContractAttachments(opp.contractAttachment),
    contractInfo: opp.contractInfo || '',
    failureReason: opp.failureReason || '',
    overview: opp.overview || '',
    purchaseNeed: opp.purchaseNeed || '',
    classroomCount: opp.classroomCount || '',
    canParticipate: opp.canParticipate || '',
    cannotParticipate: opp.cannotParticipate || '',
    keyPerson: opp.keyPerson || '',
    projectSituation: opp.projectSituation || '',
    bidControlLevel: opp.bidControlLevel || '',
    bidScoreLevel: opp.bidScoreLevel || '',
    bidStrategy: opp.bidStrategy || '',
    orderType: opp.orderType || '',
    integrationWorkTypes: normalizeIntegrationWorkTypes(opp.integrationWorkTypes),
    integrationEngineeringArea: opp.integrationEngineeringArea || '',
    integrationWiringClassrooms: opp.integrationWiringClassrooms || '',
    integrationEquipmentClassrooms: opp.integrationEquipmentClassrooms || '',
    integrationFurnitureClassrooms: opp.integrationFurnitureClassrooms || '',
    createdAt: opp.createdAt || '',
    updatedAt: opp.updatedAt || '',
  };
}

function canCacheOpportunityObject(opp) {
  return Boolean(opp && typeof opp === 'object');
}

function getEffective(opp) {
  if (!opp) return {};
  if (canCacheOpportunityObject(opp) && opportunityEffectiveCache.has(opp)) {
    return opportunityEffectiveCache.get(opp);
  }
  let effective;
  if (isProcurementOpportunity(opp)) {
    const procurement = procurementData(opp);
    effective = {
      id: opp.id || '',
      name: procurement.title || opp.name || '',
      contractNo: opp.contractNo || '',
      orderTime: opp.orderTime || '',
      stage: opp.stage || procurement.poolStage || '',
      status: '进行中',
      customerName: procurement.purchaserOrgName || opp.customerName || '',
      customerProvince: procurement.provinceName || opp.customerProvince || '',
      customerCity: procurement.cityName || opp.customerCity || '',
      signingCustomerId: opp.signingCustomerId || '',
      signingCustomerName: opp.signingCustomerName || '',
      signingCustomerName: opp.signingCustomerName || '',
      signingCustomerName: opp.signingCustomerName || '',
      signingCustomerProvince: opp.signingCustomerProvince || '',
      signingCustomerCity: opp.signingCustomerCity || '',
      expectedCloseDate: procurement.releasedTime || opp.expectedCloseDate || '',
      projectTime: String(procurement.releasedTime || opp.projectTime || '').slice(0, 7),
      overview: procurement.content || procurement.contentPreview || opp.overview || '',
      purchaseNeed: '',
      keyPerson: '',
      bidTime: procurement.tenderExpireTime || opp.bidTime || '',
      ourAmount: procurementPrimaryAmount(procurement),
      totalAmount: procurementPrimaryAmount(procurement),
      probability: 0,
      owner: '',
      dept: '',
      orderType: '',
      expectedCompletionStartDate: opp.expectedCompletionStartDate || '',
      expectedCompletionEndDate: opp.expectedCompletionEndDate || '',
      deadlineMustFinish: opp.deadlineMustFinish === true ? true : (opp.deadlineMustFinish === false ? false : ''),
      projectSituation: '',
      bidControlLevel: '',
      bidScoreLevel: '',
      bidStrategy: '',
      integrationWorkTypes: [],
      integrationEngineeringArea: '',
      integrationWiringClassrooms: '',
      integrationEquipmentClassrooms: '',
      integrationFurnitureClassrooms: '',
    };
  } else {
    effective = buildDraft(opp);
  }
  if (canCacheOpportunityObject(opp)) {
    opportunityEffectiveCache.set(opp, effective);
  }
  return effective;
}

function isProcurementOpportunity(opp) {
  return opp?.sourceType === 'lecaiProcurement'
    || Boolean(opp?.procurement)
    || Boolean(opp?.announcementId || opp?.announcement_id);
}

function procurementData(opp) {
  if (opp?.procurement && typeof opp.procurement === 'object') return opp.procurement;
  if (opp && typeof opp === 'object' && (
    opp.announcementId
    || opp.announcement_id
    || opp.subscriptionName
    || opp.subscription_name
    || opp.announcementUrl
    || opp.announcement_url
  )) return opp;
  return {};
}

function stripHtmlText(value) {
  const text = String(value || '');
  if (!text) return '';
  return text
    .replace(/<[^>]+>/g, '')
    .replace(/&nbsp;/g, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\s+/g, ' ')
    .trim();
}

function procurementAmountDisplay(value) {
  const raw = Number(value || 0);
  if (!Number.isFinite(raw) || raw <= 0) return '-';
  const yuan = raw >= 1000 ? raw / 100 : raw;
  return yuan.toLocaleString(undefined, {
    minimumFractionDigits: yuan % 1 ? 2 : 0,
    maximumFractionDigits: 2,
  });
}

function procurementPrimaryAmount(procurement) {
  return Number(procurement.bidAmount || 0) || Number(procurement.budgetAmount || 0) || 0;
}

function procurementPrimaryAmountLabel(procurement) {
  return Number(procurement.bidAmount || 0) > 0 ? '成交金额' : '预算金额';
}

function procurementPrimaryUrl(opp) {
  const procurement = procurementData(opp);
  return procurement.announcementUrl || '';
}

function isProcurementStage(stage) {
  return systemOpportunityStages.has(String(stage || '').trim());
}

function procurementGroupAmount(items = []) {
  return items.reduce((sum, opp) => {
    if (!isProcurementOpportunity(opp)) return sum;
    const amount = procurementPrimaryAmount(procurementData(opp));
    if (!Number.isFinite(amount) || amount <= 0) return sum;
    return sum + (amount >= 1000 ? amount / 100 : amount);
  }, 0);
}

function procurementDisplayRows(opp) {
  const procurement = procurementData(opp);
  return [
    ['公告类型', [procurement.firstAnnTypeName, procurement.secondAnnTypeName].filter(Boolean).join(' / ')],
    ['项目编号', procurement.projectCode],
    ['项目名称', procurement.projectName],
    ['采购人', procurement.purchaserOrgName],
    ['成交供应商', procurement.bidSupplierOrgName],
    ['采购方式', procurement.purchaseWayName],
    ['省市区域', [procurement.provinceName, procurement.cityName].filter(Boolean).join('-')],
    ['发布时间', procurement.releasedTime],
    ['报名截止', procurement.applyExpireTime],
    ['投标截止', procurement.tenderExpireTime],
  ].filter(([, value]) => String(value || '').trim());
}

function procurementContentText(opp) {
  const procurement = procurementData(opp);
  return stripHtmlText(procurement.content || getEffective(opp).overview);
}

function opportunityPayloadFromOpp(opp, overrides = {}) {
  const base = buildDraft(opp || {});
  const next = { ...base, ...overrides };
  const projectTime = String(next.projectTime || '').trim();
  const integrationOrder = isIntegrationOrderType(next.orderType);
  return {
    id: next.id || opp?.id || '',
    name: String(next.name || '').trim(),
    contractNo: String(next.contractNo || '').trim(),
    orderTime: String(next.orderTime || '').trim(),
    customerId: next.customerId || '',
    customerName: next.customerName || '',
    customerProvince: next.customerProvince || '',
    customerCity: next.customerCity || '',
    customerAddress: next.customerAddress || '',
    customerType: next.customerType || '',
    customerLevel: next.customerLevel || '',
    signingCustomerId: next.signingCustomerId || '',
    signingCustomerName: next.signingCustomerName || '',
    signingCustomerProvince: next.signingCustomerProvince || '',
    signingCustomerCity: next.signingCustomerCity || '',
    dealerCustomerId: next.dealerCustomerId || '',
    dealerCustomerName: next.dealerCustomerName || '',
    dealerCustomerProvince: next.dealerCustomerProvince || '',
    dealerCustomerCity: next.dealerCustomerCity || '',
    stage: next.stage || '在跟线索',
    status: normalizeOpportunityStatus(next.status),
    statusReason: next.statusReason || '',
    owner: next.owner || '',
    dept: departmentLabelForOpportunity(next) || next.dept || '',
    participants: Array.isArray(next.participants) ? [...next.participants] : [],
    solutionOwnerUserId: next.solutionOwnerUserId || '',
    solutionOwnerName: next.solutionOwnerName || '',
    amount: parseAmountValue(next.totalAmount || next.amount),
    probability: next.probability === '' || next.probability === null || next.probability === undefined ? '' : Number(next.probability),
    leadSource: next.leadSource || '',
    lecaiAnnouncementId: next.lecaiAnnouncementId || '',
    source: next.source || '',
    competitor: next.competitor || '',
    expectedCloseDate: next.expectedCloseDate || (projectTime ? `${projectTime}-01` : ''),
    lastFollowTime: next.lastFollowTime || '',
    starred: Boolean(next.starred),
    ourAmount: parseAmountValue(next.ourAmount),
    totalAmount: parseAmountValue(next.totalAmount || next.amount),
    projectTime,
    expectedCompletionStartDate: integrationOrder ? (next.expectedCompletionStartDate || '') : '',
    expectedCompletionEndDate: integrationOrder ? (next.expectedCompletionEndDate || '') : '',
    deadlineMustFinish: integrationOrder ? (next.deadlineMustFinish === '' ? '' : next.deadlineMustFinish === true) : '',
    stageDesc: next.stageDesc || '',
    bidTime: next.bidTime || '',
    bidRemark: next.bidRemark || '',
    winRecord: contractInfoHtmlForSave(next.winRecord),
    failureReason: contractInfoHtmlForSave(next.failureReason),
    overview: next.overview || '',
    purchaseNeed: next.purchaseNeed || '',
    classroomCount: next.classroomCount || '',
    canParticipate: next.canParticipate || '',
    cannotParticipate: next.cannotParticipate || '',
    keyPerson: next.keyPerson || '',
    projectSituation: next.projectSituation || '',
    bidControlLevel: next.bidControlLevel || '',
    bidScoreLevel: next.bidScoreLevel || '',
    bidStrategy: next.bidStrategy || '',
    orderType: next.orderType || '',
    integrationWorkTypes: integrationOrder ? normalizeIntegrationWorkTypes(next.integrationWorkTypes) : [],
    integrationEngineeringArea: integrationOrder ? (next.integrationEngineeringArea || '') : '',
    integrationWiringClassrooms: integrationOrder ? (next.integrationWiringClassrooms || '') : '',
    integrationEquipmentClassrooms: integrationOrder ? (next.integrationEquipmentClassrooms || '') : '',
    integrationFurnitureClassrooms: integrationOrder ? (next.integrationFurnitureClassrooms || '') : '',
  };
}

function effStage(opp) {
  const stage = String(opp?.stage || '').trim();
  return stage && stage !== '失败/放弃' ? stage : '在跟线索';
}

function boardStage(opp) {
  return isOpportunityFailed(opp) ? '失败/放弃' : effStage(opp);
}

const canChangeOpportunityStage = computed(() => (
  canEditSelectedOpportunity.value
  && isEditing.value
  && !opportunityRecycleMode.value
  && !selectedIsProcurement.value
  && effStage(selectedOpp.value) !== '已签合同'
));

function canSelectOpportunityStage(stage) {
  return canChangeOpportunityStage.value && stage !== '已签合同';
}

function drawerStageValue() {
  return (isEditing.value && draft.value ? draft.value.stage : '') || effStage(selectedOpp.value);
}

function drawerStatusValue() {
  return normalizeOpportunityStatus(isEditing.value && draft.value ? draft.value.status : opportunityStatus(selectedOpp.value));
}

function drawerVisualStageValue() {
  return drawerStageValue();
}

function isOpportunityPreSuccessStage(stage = drawerStageValue()) {
  return opportunityBidInfoStages.has(String(stage || '').trim());
}

function shouldShowCustomerPartnerLists(stage = drawerStageValue()) {
  // 中标后的三个阶段只保留终端用户和单一经销商用户，
  // 前期维护的联系人、经销商明细、竞品明细在这里不再展示。
  return !opportunitySuccessStages.has(String(stage || '').trim());
}

function shouldShowDealerFields(stage = drawerStageValue()) {
  return opportunitySuccessStages.has(String(stage || '').trim());
}

function opportunityOurAmountLabel(stage = drawerStageValue()) {
  return opportunityContractAmountStages.has(String(stage || '').trim()) ? '我方合同金额' : '我方金额';
}

function canFailOpportunityFromStage(stage = drawerStageValue()) {
  return !opportunitySuccessStages.has(String(stage || '').trim());
}

const drawerStageRailOrder = computed(() => (
  isEditing.value && canFailOpportunityFromStage()
    ? manualStageOrder
    : manualStageOrder.filter(stage => stage !== '失败/放弃')
));

function stageLabelLines(stage) {
  const text = String(stage || '');
  if (!text) return [];
  if (text.includes('/')) return text.split('/').filter(Boolean);
  return text.match(/.{1,2}/g) || [text];
}

function expectedCompletionRangeText(record = {}) {
  const start = String(record?.expectedCompletionStartDate || '').trim();
  const end = String(record?.expectedCompletionEndDate || '').trim();
  if (start && end) return `${start} ~ ${end}`;
  if (start) return `${start} ~ -`;
  if (end) return `- ~ ${end}`;
  return '-';
}

function deadlineMustFinishText(record = {}) {
  if (record?.deadlineMustFinish === true) return '必须完成';
  if (record?.deadlineMustFinish === false) return '否';
  return '-';
}

function isOpportunityProjectFieldsRequired(stage) {
  return opportunityProjectRequiredStages.has(String(stage || '').trim());
}

function opportunityProjectFieldHasError(key) {
  return isOpportunityProjectFieldsRequired(drawerStageValue()) && fieldErrors.value.has(key);
}

function isIntegrationFieldsRequired() {
  return true;
}

function integrationFieldHasError(key) {
  return isIntegrationFieldsRequired() && fieldErrors.value.has(key);
}

function opportunityStageButtonClass(stage, index) {
  const currentStage = drawerVisualStageValue();
  const interactive = canSelectOpportunityStage(stage);
  const baseCursor = interactive ? 'cursor-pointer' : 'cursor-default';
  if (stage === '失败/放弃') {
    if (drawerStatusValue() === '失败/放弃') {
      return `${baseCursor} bg-red-600 text-white shadow-[0_4px_12px_rgba(220,38,38,0.34)] ring-2 ring-red-100 ring-offset-2`;
    }
    return interactive
      ? `${baseCursor} border border-gray-100 bg-gray-50 text-gray-400 hover:border-red-200 hover:bg-red-50 hover:text-red-600`
      : `${baseCursor} border border-gray-100 bg-gray-50 text-gray-400`;
  }
  if (currentStage === stage) {
    if (drawerStatusValue() === '失败/放弃' && !isEditing.value) {
      return `${baseCursor} bg-red-600 text-white shadow-[0_4px_12px_rgba(220,38,38,0.34)] ring-2 ring-red-100 ring-offset-2`;
    }
    return `${baseCursor} bg-blue-600 text-white shadow-[0_4px_12px_rgba(37,99,235,0.3)] ring-2 ring-blue-100 ring-offset-2`;
  }
  if (manualStageOrder.indexOf(currentStage) >= index && currentStage !== '失败/放弃') {
    return interactive
      ? `${baseCursor} border border-blue-100 bg-blue-50 text-gray-500 hover:bg-blue-100`
      : `${baseCursor} border border-blue-100 bg-blue-50 text-gray-500`;
  }
  return interactive
    ? `${baseCursor} border border-gray-100 bg-gray-50 text-gray-400 hover:border-blue-100 hover:bg-blue-50 hover:text-blue-500`
    : `${baseCursor} border border-gray-100 bg-gray-50 text-gray-400`;
}

async function toggleStar(event, oppId) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  if (!isPersistedOpportunityId(oppId)) return;
  const current = opportunityRows.value.find(opp => opp.id === oppId);
  if (!current || !canEditOpportunityRecord(current)) return;
  const nextStarred = !current.starred;
  opportunityRows.value = opportunityRows.value.map(opp => opp.id === oppId ? { ...opp, starred: nextStarred } : opp);
  if (selectedOpp.value?.id === oppId) selectedOpp.value = { ...selectedOpp.value, starred: nextStarred };
  try {
    const saved = await saveOpportunityStar(oppId, nextStarred);
    if (saved?.id) syncOpportunityRow(saved);
  } catch (error) {
    opportunityRows.value = opportunityRows.value.map(opp => opp.id === oppId ? { ...opp, starred: !nextStarred } : opp);
    if (selectedOpp.value?.id === oppId) selectedOpp.value = { ...selectedOpp.value, starred: !nextStarred };
    crmError.value = error?.message || '收藏状态保存失败';
  }
}

function isOpportunityStarAction(event) {
  return Boolean(event?.target?.closest?.('[data-opp-star-button]'));
}

function shouldIgnoreOpportunityOpen(event) {
  return isOpportunityStarAction(event);
}

function handleOpportunityStarClick(event, oppId) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  toggleStar(null, oppId);
}

function isIntegrationOrderType(value) {
  return String(value || '').trim() === '项目销售';
}

function normalizeIntegrationWorkTypes(value = []) {
  const rawValues = Array.isArray(value)
    ? value
    : String(value || '').split(/[,，、\s]+/);
  const selected = new Set(rawValues.map(item => String(item || '').trim()).filter(item => integrationWorkTypeValues.includes(item)));
  return integrationWorkTypeValues.filter(item => selected.has(item));
}

function integrationWorkTypeField(type) {
  return integrationWorkTypeOptions.find(option => option.value === type)?.field || '';
}

function selectedIntegrationWorkOptions(source = null) {
  const record = source || (isEditing.value && draft.value ? draft.value : getEffective(selectedOpp.value));
  if (!isIntegrationOrderType(record?.orderType)) return [];
  const selected = normalizeIntegrationWorkTypes(record?.integrationWorkTypes);
  return integrationWorkTypeOptions.filter(option => selected.includes(option.value));
}

function integrationWorkPresetKey(types = []) {
  return normalizeIntegrationWorkTypes(types).join('+');
}

function selectedIntegrationWorkPreset(source = null) {
  const record = source || (isEditing.value && draft.value ? draft.value : getEffective(selectedOpp.value));
  if (!isIntegrationOrderType(record?.orderType)) return null;
  const key = integrationWorkPresetKey(record?.integrationWorkTypes);
  return integrationWorkPresetOptions.find(option => integrationWorkPresetKey(option.values) === key) || null;
}

function integrationWorkPresetFilterValue(source = null) {
  const record = source || (isEditing.value && draft.value ? draft.value : getEffective(selectedOpp.value));
  if (!isIntegrationOrderType(record?.orderType)) return '';
  const preset = selectedIntegrationWorkPreset(record);
  return preset ? integrationWorkPresetKey(preset.values) : '';
}

function integrationWorkPresetDisplay(source = null) {
  const record = source || (isEditing.value && draft.value ? draft.value : getEffective(selectedOpp.value));
  if (!isIntegrationOrderType(record?.orderType)) return '-';
  return selectedIntegrationWorkPreset(record)?.label || '-';
}

function isIntegrationWorkPresetSelected(option) {
  if (!option) return false;
  return integrationWorkPresetKey(draft.value?.integrationWorkTypes) === integrationWorkPresetKey(option.values);
}

function selectIntegrationWorkPreset(option) {
  if (!draft.value || !option) return;
  const nextTypes = normalizeIntegrationWorkTypes(option.values);
  const nextSelected = new Set(nextTypes);
  const nextDraft = { ...draft.value, integrationWorkTypes: nextTypes };
  integrationWorkTypeOptions.forEach(item => {
    if (!nextSelected.has(item.value)) nextDraft[item.field] = '';
  });
  draft.value = nextDraft;
  clearFieldErrors(integrationRequiredFieldKeys);
}

function integrationWorkGridStyle(source = null) {
  const count = Math.max(1, selectedIntegrationWorkOptions(source).length);
  return { gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` };
}

function integrationWorkDisplayText(source, option) {
  const value = String(source?.[option.field] || '').trim();
  return value ? `${option.inputLabel}：${value}` : `${option.inputLabel}：-`;
}

function clearIntegrationWorkFields(nextDraft) {
  return {
    ...nextDraft,
    integrationWorkTypes: [],
    integrationEngineeringArea: '',
    integrationWiringClassrooms: '',
    integrationEquipmentClassrooms: '',
    integrationFurnitureClassrooms: '',
    expectedCompletionStartDate: '',
    expectedCompletionEndDate: '',
    deadlineMustFinish: '',
  };
}

function clearFieldErrors(keys = []) {
  const values = Array.isArray(keys) ? keys : [keys];
  if (!values.some(key => fieldErrors.value.has(key))) return;
  const next = new Set(fieldErrors.value);
  values.forEach(key => next.delete(key));
  fieldErrors.value = next;
}

function updateDraft(key, value) {
  if (!draft.value) return;
  let nextDraft = { ...draft.value, [key]: value };
  if (key === 'orderType' && !isIntegrationOrderType(value)) {
    nextDraft = clearIntegrationWorkFields(nextDraft);
  }
  draft.value = nextDraft;
  const clearKeys = [key];
  if (key === 'orderType' && !isIntegrationOrderType(value)) {
    clearKeys.push(...integrationRequiredFieldKeys);
  }
  if (key === 'contractDetails' && value?.amountUppercaseReviewed === true) {
    clearKeys.push('contractAmountUppercaseReview');
  }
  clearFieldErrors(clearKeys);
}

function sanitizeAuxiliaryExpenseBudgetInput(value) {
  return normalizeAuxiliaryExpenseBudget(value);
}

function onAuxiliaryExpenseBudgetInput(key, event) {
  const normalized = sanitizeAuxiliaryExpenseBudgetInput(event.target.value);
  if (event.target.value !== normalized) event.target.value = normalized;
  updateAuxiliaryExpense(key, 'budget', normalized);
}

function updateAuxiliaryExpense(key, field, value) {
  if (!draft.value || !auxiliaryExpenseDefinitions.some(item => item.key === key)) return;
  if (!['payer', 'budget', 'note'].includes(field)) return;
  let nextValue = value;
  if (field === 'payer') {
    const payer = String(value || '').trim();
    nextValue = auxiliaryExpensePayerSet.has(payer) ? payer : '';
  } else if (field === 'budget') {
    nextValue = sanitizeAuxiliaryExpenseBudgetInput(value);
  } else {
    nextValue = String(value ?? '');
  }
  const rows = normalizeAuxiliaryExpenses(draft.value.auxiliaryExpenses);
  updateDraft('auxiliaryExpenses', rows.map(row => (
    row.key === key ? { ...row, [field]: nextValue } : row
  )));
}

function displayedAuxiliaryExpenses() {
  if (isEditing.value && Array.isArray(draft.value?.auxiliaryExpenses)) {
    return draft.value.auxiliaryExpenses;
  }
  return normalizeAuxiliaryExpenses(getEffective(selectedOpp.value).auxiliaryExpenses);
}

function isIntegrationWorkTypeSelected(type) {
  return normalizeIntegrationWorkTypes(draft.value?.integrationWorkTypes).includes(type);
}

function parseAmountValue(value) {
  const normalized = String(value ?? '').replace(/\s+/g, '').replace(/,/g, '').trim();
  if (!normalized) return 0;
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : 0;
}

function formatAmountInput(value) {
  const raw = String(value ?? '').replace(/\s+/g, '').replace(/,/g, '').replace(/[^\d.]/g, '');
  if (!raw) return '';
  const [integerPart, ...decimalParts] = raw.split('.');
  const groupedInteger = integerPart.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  if (!decimalParts.length) return groupedInteger;
  return `${groupedInteger}.${decimalParts.join('').slice(0, 2)}`;
}

function updateAmountDraft(key, value) {
  updateDraft(key, formatAmountInput(value));
}

function amountInputDisplay(value) {
  return formatAmountInput(value);
}

function formatAmountDetail(value) {
  const parsed = parseAmountValue(value);
  return parsed > 0 ? `¥${parsed.toFixed(2)}元` : '-';
}

function otherBusinessYearValue() {
  const year = Number(yearFilter.value || currentYear);
  return Number.isInteger(year) && year >= 2000 && year <= 2100 ? year : Number(currentYear);
}

function otherBusinessTypeConfig(businessType = activeOtherBusinessType.value) {
  return otherBusinessTypes.find(item => item.key === businessType) || otherBusinessTypes[1];
}

const activeOtherBusinessRecord = computed(() => otherBusinessRecords[activeOtherBusinessType.value] || null);
const activeOtherBusinessLabel = computed(() => otherBusinessTypeConfig().label);
const activeOtherBusinessLoading = computed(() => Boolean(otherBusinessLoadingByType[activeOtherBusinessType.value]));
const activeOtherBusinessIsAll = computed(() => activeOtherBusinessTab.value === 'all');
const activeOtherBusinessContributor = computed(() => (
  activeOtherBusinessRecord.value?.contributors?.find(item => item.userId === activeOtherBusinessTab.value) || null
));
const activeOtherBusinessTabs = computed(() => [
  { key: 'all', label: '全部' },
  ...(activeOtherBusinessRecord.value?.contributors || otherBusinessContributorFallbacks).map(item => ({
    key: item.userId,
    label: item.name,
  })),
]);
const activeOtherBusinessCanEdit = computed(() => Boolean(activeOtherBusinessContributor.value?.canEdit));
const activeOtherBusinessCanEditAttachment = computed(() => Boolean(activeOtherBusinessRecord.value?.canEditAttachment));
const activeOtherBusinessUpdatedAt = computed(() => (
  activeOtherBusinessIsAll.value
    ? activeOtherBusinessRecord.value?.updatedAt
    : activeOtherBusinessContributor.value?.updatedAt
));

const otherBusinessDateTimeFormatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
});

function formatOtherBusinessUpdatedAt(value) {
  const date = new Date(String(value || ''));
  if (Number.isNaN(date.getTime())) return '暂无';
  const parts = Object.fromEntries(
    otherBusinessDateTimeFormatter.formatToParts(date).map(item => [item.type, item.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}

function normalizeOtherBusinessAmounts(source = {}) {
  return Object.fromEntries(otherBusinessMonths.map(({ month }) => [
    String(month),
    Math.max(0, Number(source?.[String(month)] || 0)),
  ]));
}

function normalizeOtherBusinessRecord(data = {}, year = otherBusinessYearValue(), businessType = activeOtherBusinessType.value) {
  const monthlyAmounts = normalizeOtherBusinessAmounts(data?.monthlyAmounts);
  const contributorSource = Array.isArray(data?.contributors) && data.contributors.length
    ? data.contributors
    : otherBusinessContributorFallbacks;
  const contributors = contributorSource.map(item => {
    const contributorAmounts = normalizeOtherBusinessAmounts(item?.monthlyAmounts);
    return {
      userId: String(item?.userId || '').trim(),
      name: String(item?.name || item?.userId || '').trim(),
      monthlyAmounts: contributorAmounts,
      totalAmount: otherBusinessMonths.reduce((total, { month }) => total + contributorAmounts[String(month)], 0),
      revision: String(item?.revision || '0'),
      canEdit: item?.canEdit === true || (
        item?.canEdit === undefined
        && (canAdministerOtherBusiness.value || String(item?.userId || '').trim() === currentSessionUserId())
      ),
      updatedAt: item?.updatedAt || '',
      updatedBy: item?.updatedBy || '',
    };
  }).filter(item => item.userId);
  return {
    businessType: data?.businessType || businessType,
    year: Number(data?.year || year),
    monthlyAmounts,
    totalAmount: otherBusinessMonths.reduce((total, { month }) => total + Number(monthlyAmounts[String(month)] || 0), 0),
    contributors,
    canEditAttachment: data?.canEditAttachment === true || (data?.canEditAttachment === undefined && canAdministerOtherBusiness.value),
    attachment: data?.attachment || null,
    revision: String(data?.revision || '0'),
    updatedAt: data?.updatedAt || '',
    updatedBy: data?.updatedBy || '',
  };
}

function syncOtherBusinessDraft(record = activeOtherBusinessRecord.value) {
  const contributor = record?.contributors?.find(item => item.userId === activeOtherBusinessTab.value);
  const source = contributor?.monthlyAmounts || record?.monthlyAmounts || {};
  otherBusinessMonths.forEach(({ month }) => {
    otherBusinessDraftAmounts[String(month)] = Number(source?.[String(month)] || 0);
  });
}

function selectOtherBusinessTab(tabKey) {
  if (otherBusinessSaving.value) return;
  activeOtherBusinessTab.value = String(tabKey || 'all');
  otherBusinessError.value = '';
  syncOtherBusinessDraft();
}

const otherBusinessDraftTotal = computed(() => (
  otherBusinessMonths.reduce((total, { month }) => (
    total + Math.max(0, Number(otherBusinessDraftAmounts[String(month)] || 0))
  ), 0)
));

function otherBusinessCardTotal(businessType) {
  const record = otherBusinessRecords[businessType];
  return Number(record?.year) === otherBusinessYearValue() ? Number(record?.totalAmount || 0) : 0;
}

function formatOtherBusinessAmount(value, { compact = false } = {}) {
  const amount = Math.max(0, Number(value || 0));
  if (compact) return `¥${(amount / 10000).toFixed(1)}万`;
  return `¥${amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatOtherBusinessFileSize(value) {
  const size = Math.max(0, Number(value || 0));
  if (!size) return '';
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function showOtherBusinessCard(stage) {
  return Boolean(
    canAccessOtherBusiness.value
    && isOpportunityBoardPage()
    && !opportunityRecycleMode.value
    && !hasMallFilters.value
    && stage === '已签合同'
  );
}

async function loadOtherBusinessYear(businessType, { syncDraft = false } = {}) {
  if (!canAccessOtherBusiness.value || !isOpportunityBoardPage()) return null;
  const config = otherBusinessTypeConfig(businessType);
  const year = otherBusinessYearValue();
  const sequence = ++otherBusinessRequestSequences[config.key];
  otherBusinessLoadingByType[config.key] = true;
  otherBusinessError.value = '';
  try {
    const data = await loadOpportunityOtherBusiness(year, config.key);
    if (sequence !== otherBusinessRequestSequences[config.key]) return null;
    const normalized = normalizeOtherBusinessRecord(data, year, config.key);
    otherBusinessRecords[config.key] = normalized;
    if (syncDraft) syncOtherBusinessDraft(normalized);
    return normalized;
  } catch (error) {
    if (sequence === otherBusinessRequestSequences[config.key]) {
      otherBusinessError.value = error?.message || `${config.label}加载失败`;
    }
    return null;
  } finally {
    if (sequence === otherBusinessRequestSequences[config.key]) otherBusinessLoadingByType[config.key] = false;
  }
}

function loadAllOtherBusinessYears() {
  return Promise.all(otherBusinessTypes.map(item => loadOtherBusinessYear(item.key)));
}

async function openOtherBusinessModal(businessType) {
  if (!canAccessOtherBusiness.value) return;
  const config = otherBusinessTypeConfig(businessType);
  activeOtherBusinessType.value = config.key;
  activeOtherBusinessTab.value = 'all';
  otherBusinessModalOpen.value = true;
  otherBusinessError.value = '';
  clearOtherBusinessSelectedFile();
  const record = await loadOtherBusinessYear(config.key, { syncDraft: true });
  if (!record && otherBusinessRecords[config.key]?.year === otherBusinessYearValue()) {
    syncOtherBusinessDraft(otherBusinessRecords[config.key]);
  }
}

function closeOtherBusinessModal() {
  if (otherBusinessSaving.value) return;
  otherBusinessModalOpen.value = false;
  clearOtherBusinessSelectedFile();
  otherBusinessError.value = '';
}

function chooseOtherBusinessAttachment() {
  if (!activeOtherBusinessIsAll.value || !activeOtherBusinessCanEditAttachment.value || otherBusinessSaving.value) return;
  otherBusinessFileInput.value?.click?.();
}

function handleOtherBusinessAttachment(event) {
  otherBusinessSelectedFile.value = event?.target?.files?.[0] || null;
}

function clearOtherBusinessSelectedFile() {
  otherBusinessSelectedFile.value = null;
  if (otherBusinessFileInput.value) otherBusinessFileInput.value.value = '';
}

async function saveOtherBusiness() {
  if (!canAccessOtherBusiness.value || otherBusinessSaving.value) return;
  const contributor = activeOtherBusinessContributor.value;
  if (activeOtherBusinessIsAll.value && (!activeOtherBusinessCanEditAttachment.value || !otherBusinessSelectedFile.value)) return;
  if (!activeOtherBusinessIsAll.value && (!contributor || !contributor.canEdit)) return;
  otherBusinessSaving.value = true;
  otherBusinessError.value = '';
  try {
    const businessType = activeOtherBusinessType.value;
    const year = otherBusinessYearValue();
    const data = activeOtherBusinessIsAll.value
      ? await saveOpportunityOtherBusinessAttachment({
        businessType,
        year,
        revision: activeOtherBusinessRecord.value?.year === year ? activeOtherBusinessRecord.value.revision : '0',
        attachment: otherBusinessSelectedFile.value,
      })
      : await saveOpportunityOtherBusinessContributor({
        businessType,
        year,
        contributorUserId: contributor.userId,
        contributorRevision: contributor.revision,
        monthlyAmounts: Object.fromEntries(otherBusinessMonths.map(({ month }) => [
          String(month),
          Math.max(0, Number(otherBusinessDraftAmounts[String(month)] || 0)),
        ])),
      });
    const normalized = normalizeOtherBusinessRecord(data, year, businessType);
    otherBusinessRecords[businessType] = normalized;
    syncOtherBusinessDraft(normalized);
    clearOtherBusinessSelectedFile();
    otherBusinessModalOpen.value = false;
  } catch (error) {
    otherBusinessError.value = error?.message || `${activeOtherBusinessLabel.value}保存失败`;
  } finally {
    otherBusinessSaving.value = false;
  }
}

async function downloadOtherBusinessAttachment() {
  if (!canAccessOtherBusiness.value || !activeOtherBusinessRecord.value?.attachment || otherBusinessDownloading.value) return;
  otherBusinessDownloading.value = true;
  otherBusinessError.value = '';
  try {
    const data = await downloadOpportunityOtherBusinessAttachment(otherBusinessYearValue(), activeOtherBusinessType.value);
    const objectUrl = URL.createObjectURL(data.blob);
    const link = document.createElement('a');
    link.href = objectUrl;
    link.download = data.filename || activeOtherBusinessRecord.value.attachment.name || `${activeOtherBusinessLabel.value}附件`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(objectUrl);
  } catch (error) {
    otherBusinessError.value = error?.message || `${activeOtherBusinessLabel.value}附件下载失败`;
  } finally {
    otherBusinessDownloading.value = false;
  }
}

function oppEditPlaceholder(key) {
  if (key === 'owner') return '请选择业务员';
  if (key === 'dept') return draft.value?.owner ? '请选择部门' : '请先选择业务员';
  if (key === 'probability') return '请选择成功率';
  if (key === 'projectSituation') return '请选择项目主被动情况';
  if (key === 'bidControlLevel') return '请选择控标参数';
  if (key === 'bidScoreLevel') return '请选择评分标准';
  if (key === 'orderType') return '请选择订单类型';
  return '请选择';
}

function oppEditSearchPlaceholder(key) {
  if (key === 'owner') return '搜索业务员';
  if (key === 'dept') return '搜索部门';
  if (key === 'probability') return '搜索成功率';
  if (key === 'projectSituation') return '搜索项目主被动情况';
  if (key === 'bidControlLevel') return '搜索控标参数';
  if (key === 'bidScoreLevel') return '搜索评分标准';
  if (key === 'orderType') return '搜索订单类型';
  return '搜索';
}

function bidStrategyLabelForSituation(situation) {
  if (situation === '主动项目') return '防守逻辑';
  if (situation === '被动项目') return '进攻逻辑';
  return '攻防逻辑';
}

function formatProjectTime(value) {
  const text = String(value || '').trim();
  const match = text.match(/^(\d{4})-(\d{1,2})/);
  if (!match) return text || '请选择项目时间';
  return `${match[1]}年${String(match[2]).padStart(2, '0')}月`;
}

function normalizeProjectTimeValue(year, month) {
  const normalizedYear = String(year || '').padStart(4, '0');
  const normalizedMonth = String(month || '').padStart(2, '0');
  return `${normalizedYear}-${normalizedMonth}`;
}

function projectTimeMonthFromText(value) {
  const match = String(value || '').trim().match(/^\d{4}-(\d{1,2})/);
  const month = match ? String(match[1] || '').padStart(2, '0') : '';
  return /^(0[1-9]|1[0-2])$/.test(month) ? month : '';
}

function currentProjectTimeYear() {
  return Number(String(draft.value?.projectTime || '').slice(0, 4)) || oppProjectTimeYear.value || new Date().getFullYear();
}

function currentProjectTimeMonth() {
  const match = String(draft.value?.projectTime || '').match(/^\d{4}-(\d{1,2})/);
  return match ? String(match[1]).padStart(2, '0') : '';
}

function oppEditValue(key) {
  if (!draft.value) return '';
  return draft.value[key];
}

function oppEditLabel(key) {
  const value = oppEditValue(key);
  if (value === '' || value === null || value === undefined) return oppEditPlaceholder(key);
  const option = (oppEditOptions.value[key] || []).find(item => String(item.value) === String(value));
  return option?.label || String(value);
}

function filteredOppEditOptions(key) {
  const term = String(oppEditFilterSearch[key] || '').trim().toLowerCase();
  const options = oppEditOptions.value[key] || [];
  if (!term) return options;
  if (key === 'owner') return filterEmployeeOptions(options, term, crmEmployees.value);
  if (key === 'province') return options.filter(option => matchesRegion(term, option.value));
  return options.filter(option => String(option.label).toLowerCase().includes(term));
}

function clampOppEditActiveIndex(key) {
  const options = filteredOppEditOptions(key);
  oppEditFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(oppEditFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function toggleOppEditFilter(key, disabled = false) {
  if (disabled) return;
  const nextOpen = oppEditFilterOpen.value === key ? '' : key;
  oppEditFilterOpen.value = nextOpen;
  if (nextOpen === key && key === 'owner') ensureCrmDirectoryLoaded();
  if (key === 'projectTime') {
    oppProjectTimeYear.value = Number(String(draft.value?.projectTime || '').slice(0, 4)) || new Date().getFullYear();
    return;
  }
  oppEditFilterSearch[key] = '';
  oppEditFilterActiveIndex[key] = 0;
  if (nextOpen === key) {
    nextTick(() => {
      const input = document.querySelector(`[data-opp-edit-filter-key="${key}"] .crm-filter-search`);
      input?.focus?.();
      input?.select?.();
    });
  }
}

function selectOppProjectTime(year, month) {
  if (!draft.value) return;
  const value = normalizeProjectTimeValue(year, month);
  draft.value = { ...draft.value, projectTime: value, expectedCloseDate: `${value}-01` };
  if (fieldErrors.value.has('projectTime')) {
    const next = new Set(fieldErrors.value);
    next.delete('projectTime');
    fieldErrors.value = next;
  }
  oppProjectTimeYear.value = Number(year);
  oppEditFilterOpen.value = '';
}

function setOppProjectTimeYear(year) {
  oppProjectTimeYear.value = Number(year);
}

function handleOppProjectTimeYearChange(year) {
  const nextYear = Number(year) || new Date().getFullYear();
  const month = currentProjectTimeMonth();
  oppProjectTimeYear.value = nextYear;
  if (month) {
    selectOppProjectTime(nextYear, month);
  }
}

function handleOppProjectTimeMonthChange(month) {
  if (!draft.value) return;
  const nextMonth = String(month || '').padStart(2, '0');
  if (!nextMonth || nextMonth === '00') {
    updateDraft('projectTime', '');
    updateDraft('expectedCloseDate', '');
    return;
  }
  selectOppProjectTime(currentProjectTimeYear(), nextMonth);
}

function selectOppEditOption(key, option) {
  if (!draft.value || !option) return;
  if ((key === 'owner' || key === 'dept') && !canEditSelectedOpportunityOwner.value) return;
  updateDraft(key, option.value);
  oppEditFilterOpen.value = '';
  oppEditFilterSearch[key] = '';
  oppEditFilterActiveIndex[key] = 0;
}

function onOppEditFilterKeydown(event, key) {
  const options = filteredOppEditOptions(key);
  clampOppEditActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppEditFilterActiveIndex[key] = Math.min((oppEditFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppEditFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppEditFilterActiveIndex[key] = Math.max((oppEditFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, oppEditFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    selectOppEditOption(key, options[oppEditFilterActiveIndex[key] || 0]);
  } else if (event.key === 'Escape') {
    oppEditFilterOpen.value = '';
  }
}

function clampOppParticipantActiveIndex() {
  const options = oppParticipantSuggestions.value;
  oppParticipantActiveIndex.value = options.length
    ? Math.min(Math.max(oppParticipantActiveIndex.value || 0, 0), options.length - 1)
    : 0;
}

function addOppParticipant(name) {
  if (!draft.value || !name) return;
  const existing = Array.isArray(draft.value.participants) ? draft.value.participants : [];
  if (!existing.includes(name)) {
    updateDraft('participants', [...existing, name]);
  }
  oppParticipantSearch.value = '';
  oppParticipantPickerOpen.value = true;
  oppParticipantActiveIndex.value = 0;
  nextTick(() => oppParticipantSearchInput.value?.focus?.());
}

function removeOppParticipant(name) {
  if (!draft.value || !Array.isArray(draft.value.participants)) return;
  updateDraft('participants', draft.value.participants.filter(item => item !== name));
}

function onOppParticipantSearchKeydown(event) {
  const options = oppParticipantSuggestions.value;
  clampOppParticipantActiveIndex();
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppParticipantActiveIndex.value = Math.min(oppParticipantActiveIndex.value + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppParticipantActiveIndex.value);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppParticipantActiveIndex.value = Math.max(oppParticipantActiveIndex.value - 1, 0);
    keepKeyboardHighlightVisible(event, oppParticipantActiveIndex.value);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (options[oppParticipantActiveIndex.value]) addOppParticipant(options[oppParticipantActiveIndex.value].name);
  } else if (event.key === 'Escape') {
    oppParticipantPickerOpen.value = false;
    oppParticipantSearchInput.value?.blur?.();
  }
}

function resetDrawerState({ closeSelected = false } = {}) {
  clearScheduledOppContactsLoad();
  clearDrawerDetailsDelay();
  crmError.value = '';
  isEditing.value = false;
  isNew.value = false;
  draft.value = null;
  pendingStage.value = null;
  stageReason.value = '';
  editingIntegratorId.value = null;
  editingCompetitorId.value = null;
  deleteConfirmOpen.value = false;
  closeConfirmOpen.value = false;
  procurementIgnoreConfirmOpen.value = false;
  procurementIgnoreSaving.value = false;
  procurementIgnoreReason.value = '';
  procurementIgnoreUserIds.value = [];
  selectedLecaiLead.value = null;
  closeConfirmMode.value = 'close';
  opportunityHistoryOpen.value = false;
  opportunityEditSnapshot.value = null;
  closeIntegratorPicker();
  oppEditFilterOpen.value = '';
  Object.keys(oppEditFilterSearch).forEach(key => {
    oppEditFilterSearch[key] = '';
    oppEditFilterActiveIndex[key] = 0;
  });
  oppParticipantPickerOpen.value = false;
  oppParticipantSearch.value = '';
  oppParticipantActiveIndex.value = 0;
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  closeDealerCustomerPicker();
  clearOppContactRows();
  fieldErrors.value = new Set();
  integratorFieldErrors.value = new Set();
  revokeContractInfoObjectUrls();
  nextTick(hydrateContractInfoImages);
  if (closeSelected) selectedOpp.value = null;
  drawerDetailsReady.value = false;
}

function seedOpportunityChildren(oppId) {
  if (!oppId) return;
  integratorsMap[oppId] = cloneRows(opportunityIntegratorRowsByOpportunityId.value.get(String(oppId)) || []);
  competitorsMap[oppId] = cloneRows(opportunityCompetitorRowsByOpportunityId.value.get(String(oppId)) || []);
}

function prepareOpportunityDrawerOpen() {
  clearScheduledOppContactsLoad();
  clearDrawerDetailsDelay();
  clearOppContactRows();
  drawerDetailsReady.value = false;
}

function startEdit() {
  if (!canEditSelectedOpportunity.value) return;
  if (!selectedOpp.value || opportunityRecycleMode.value || isProcurementOpportunity(selectedOpp.value)) return;
  ensureCrmDirectoryLoaded();
  clearDrawerDetailsDelay();
  drawerDetailsReady.value = true;
  seedOpportunityChildren(selectedOpp.value.id);
  draft.value = buildDraft(selectedOpp.value);
  if (!draft.value.dept) {
    draft.value.dept = primaryDepartmentNameForOwner(draft.value.owner);
  }
  oppProjectTimeYear.value = Number(String(draft.value.projectTime || '').slice(0, 4)) || new Date().getFullYear();
  ensureOppContacts(draft.value.customerId, draft.value.keyPerson);
  isEditing.value = true;
  setOpportunityEditSnapshot();
  nextTick(syncContractInfoEditorHtml);
}

function discardEdit() {
  const shouldClose = isNew.value;
  const current = selectedOpp.value;
  const oppId = current?.id;
  if (!shouldClose && oppId) {
    seedOpportunityChildren(oppId);
  }
  resetDrawerState({ closeSelected: shouldClose });
  if (!shouldClose && current) {
    drawerDetailsReady.value = true;
    ensureOppContacts(getEffective(current).customerId, getEffective(current).keyPerson);
    nextTick(hydrateContractInfoImages);
  }
}

function requestCancelEdit() {
  if (hasPendingOpportunityChanges()) {
    closeConfirmMode.value = 'cancel';
    closeConfirmOpen.value = true;
    return;
  }
  discardEdit();
}

function requestCloseOpportunityDrawer() {
  if (customerDrawerMounted.value || specialPriceTarget.value) return;
  if (savingOpportunity.value || savingOpportunityChildren.value || uploadingContractInfoFile.value || procurementIgnoreSaving.value) return;
  if (hasPendingOpportunityChanges()) {
    closeConfirmMode.value = 'close';
    closeConfirmOpen.value = true;
    return;
  }
  resetDrawerState({ closeSelected: true });
}

function cancelCloseOpportunity() {
  closeConfirmOpen.value = false;
}

function confirmCloseOpportunity() {
  const mode = closeConfirmMode.value;
  closeConfirmOpen.value = false;
  if (mode === 'cancel') {
    discardEdit();
    return;
  }
  resetDrawerState({ closeSelected: true });
}

async function saveAndCloseOpportunity() {
  const mode = closeConfirmMode.value;
  closeConfirmOpen.value = false;
  await validateAndSave();
  if (crmError.value || isEditing.value || draft.value) return;
  if (mode === 'close') {
    resetDrawerState({ closeSelected: true });
  }
}

function opportunitySavePayload() {
  if (!selectedOpp.value || !draft.value) return null;
  const projectTime = String(draft.value.projectTime || '').trim();
  const integrationOrder = isIntegrationOrderType(draft.value.orderType);
  const totalAmount = parseAmountValue(draft.value.totalAmount);
  const ourAmount = parseAmountValue(draft.value.ourAmount);
  const ownerName = canEditSelectedOpportunityOwner.value ? (draft.value.owner || '') : (selectedOpp.value.owner || '');
  const ownerEmployee = findEmployeeByName(ownerName);
  const participantNames = Array.isArray(draft.value.participants) ? [...draft.value.participants] : [];
  const canEditSolutionOwner = canEditSelectedOpportunitySolutionOwner.value;
  const solutionOwnerUserId = canEditSolutionOwner
    ? String(draft.value.solutionOwnerUserId || '').trim()
    : String(selectedOpp.value.solutionOwnerUserId || '').trim();
  const solutionEmployee = solutionEmployees.value.find(employee => employee.userId === solutionOwnerUserId);
  const solutionOwnerName = solutionOwnerUserId
    ? String(solutionEmployee?.name || (canEditSolutionOwner ? draft.value.solutionOwnerName : selectedOpp.value.solutionOwnerName) || '').trim()
    : '';
  return {
    id: isNew.value ? '' : selectedOpp.value.id,
    updatedAt: isNew.value ? '' : (selectedOpp.value.updatedAt || ''),
    name: String(draft.value.name || '').trim(),
    contractNo: String(draft.value.contractNo || '').trim(),
    orderTime: String(draft.value.orderTime || '').trim(),
    customerId: draft.value.customerId || '',
    customerName: draft.value.customerName || '',
    signingCustomerId: draft.value.signingCustomerId || '',
    signingCustomerName: draft.value.signingCustomerName || '',
    signingCustomerProvince: draft.value.signingCustomerProvince || '',
    signingCustomerCity: draft.value.signingCustomerCity || '',
    dealerCustomerId: draft.value.dealerCustomerId || '',
    dealerCustomerName: draft.value.dealerCustomerName || '',
    dealerCustomerProvince: draft.value.dealerCustomerProvince || '',
    dealerCustomerCity: draft.value.dealerCustomerCity || '',
    stage: draft.value.stage || selectedOpp.value.stage || '在跟线索',
    stageReason: draft.value.stageReason || '',
    status: normalizeOpportunityStatus(draft.value.status || selectedOpp.value.status),
    statusReason: draft.value.statusReason || '',
    owner: ownerName,
    ownerUserId: ownerEmployee?.userId || selectedOpp.value.ownerUserId || '',
    participants: participantNames,
    participantUserIds: participantUserIdsForNames(participantNames),
    solutionOwnerUserId,
    solutionOwnerName,
    amount: totalAmount,
    probability: draft.value.probability === '' || draft.value.probability === null || draft.value.probability === undefined ? '' : Number(draft.value.probability),
    leadSource: draft.value.leadSource || selectedOpp.value.leadSource || '',
    lecaiAnnouncementId: draft.value.lecaiAnnouncementId || selectedOpp.value.lecaiAnnouncementId || '',
    source: draft.value.source || selectedOpp.value.source || '',
    competitor: draft.value.competitor || selectedOpp.value.competitor || '',
    expectedCloseDate: projectTime ? `${projectTime}-01` : '',
    lastFollowTime: draft.value.lastFollowTime || selectedOpp.value.lastFollowTime || '',
    starred: Boolean(selectedOpp.value.starred),
    ourAmount,
    totalAmount,
    projectTime,
    expectedCompletionStartDate: integrationOrder ? (draft.value.expectedCompletionStartDate || '') : '',
    expectedCompletionEndDate: integrationOrder ? (draft.value.expectedCompletionEndDate || '') : '',
    deadlineMustFinish: integrationOrder ? (draft.value.deadlineMustFinish === '' ? '' : draft.value.deadlineMustFinish === true) : '',
    stageDesc: draft.value.stageDesc || '',
    bidTime: draft.value.bidTime || '',
    bidRemark: draft.value.bidRemark || '',
    winRecord: contractInfoHtmlForSave(draft.value.winRecord),
    failureReason: contractInfoHtmlForSave(draft.value.failureReason),
    overview: draft.value.overview || '',
    purchaseNeed: draft.value.purchaseNeed || '',
    classroomCount: draft.value.classroomCount || '',
    canParticipate: draft.value.canParticipate || '',
    cannotParticipate: draft.value.cannotParticipate || '',
    keyPerson: draft.value.keyPerson || '',
    projectSituation: draft.value.projectSituation || '',
    bidControlLevel: draft.value.bidControlLevel || '',
    bidScoreLevel: draft.value.bidScoreLevel || '',
    bidStrategy: draft.value.bidStrategy || '',
    orderType: draft.value.orderType || '',
    integrationWorkTypes: integrationOrder ? normalizeIntegrationWorkTypes(draft.value.integrationWorkTypes) : [],
    integrationEngineeringArea: integrationOrder ? (draft.value.integrationEngineeringArea || '') : '',
    integrationWiringClassrooms: integrationOrder ? (draft.value.integrationWiringClassrooms || '') : '',
    integrationEquipmentClassrooms: integrationOrder ? (draft.value.integrationEquipmentClassrooms || '') : '',
    integrationFurnitureClassrooms: integrationOrder ? (draft.value.integrationFurnitureClassrooms || '') : '',
  };
}

function isBlankIntegrator(row) {
  return integratorFields.every(key => !rowText(row, key));
}

function isBlankCompetitor(row) {
  return !rowText(row, 'vendor') && !rowText(row, 'detail');
}

function displayIntegrators(id) {
  const rows = getIntegrators(id);
  return isEditing.value
    ? rows
    : rows.filter(row => !isBlankIntegrator(row) || editingIntegratorId.value === row.id);
}

function displayCompetitors(id) {
  const rows = getCompetitors(id);
  return isEditing.value
    ? rows
    : rows.filter(row => !isBlankCompetitor(row) || editingCompetitorId.value === row.id);
}

function normalizeComparableValue(value) {
  if (Array.isArray(value)) {
    return [...value]
      .map(item => {
        if (item && typeof item === 'object') {
          const ordered = Object.keys(item).sort().reduce((acc, key) => {
            acc[key] = item[key];
            return acc;
          }, {});
          return JSON.stringify(ordered);
        }
        return String(item || '').trim();
      })
      .filter(Boolean)
      .sort();
  }
  return String(value ?? '').trim();
}

function normalizeComparableRows(rows, keys) {
  return (Array.isArray(rows) ? rows : [])
    .map(row => Object.fromEntries(keys.map(key => [key, normalizeComparableValue(row?.[key])])))
    .filter(row => Object.values(row).some(Boolean))
    .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b), 'zh-Hans-CN'));
}

function currentOpportunityEditSnapshot() {
  const oppId = selectedOpp.value?.id || '';
  return JSON.stringify({
    draft: draft.value ? {
      name: normalizeComparableValue(draft.value.name),
      contractNo: normalizeComparableValue(draft.value.contractNo),
      orderTime: normalizeComparableValue(draft.value.orderTime),
      probability: normalizeComparableValue(draft.value.probability),
      ourAmount: normalizeComparableValue(draft.value.ourAmount),
      totalAmount: normalizeComparableValue(draft.value.totalAmount),
      projectTime: normalizeComparableValue(draft.value.projectTime),
      contractSigningDate: normalizeComparableValue(draft.value.contractSigningDate),
      contractType: normalizeComparableValue(draft.value.contractType),
      signingCompany: normalizeComparableValue(draft.value.signingCompany),
      auxiliaryExpenses: normalizeComparableValue(normalizeAuxiliaryExpenses(draft.value.auxiliaryExpenses)),
      contractDetails: JSON.stringify(draft.value.contractDetails || {}),
      expectedCompletionStartDate: normalizeComparableValue(draft.value.expectedCompletionStartDate),
      expectedCompletionEndDate: normalizeComparableValue(draft.value.expectedCompletionEndDate),
      deadlineMustFinish: normalizeComparableValue(draft.value.deadlineMustFinish === '' ? '' : Boolean(draft.value.deadlineMustFinish)),
      owner: normalizeComparableValue(draft.value.owner),
      participants: normalizeComparableValue(draft.value.participants),
      solutionOwnerUserId: normalizeComparableValue(draft.value.solutionOwnerUserId),
      solutionOwnerName: normalizeComparableValue(draft.value.solutionOwnerName),
      customerId: normalizeComparableValue(draft.value.customerId),
      customerName: normalizeComparableValue(draft.value.customerName),
      signingCustomerId: normalizeComparableValue(draft.value.signingCustomerId),
      signingCustomerName: normalizeComparableValue(draft.value.signingCustomerName),
      signingCustomerProvince: normalizeComparableValue(draft.value.signingCustomerProvince),
      signingCustomerCity: normalizeComparableValue(draft.value.signingCustomerCity),
      dealerCustomerId: normalizeComparableValue(draft.value.dealerCustomerId),
      dealerCustomerName: normalizeComparableValue(draft.value.dealerCustomerName),
      dealerCustomerProvince: normalizeComparableValue(draft.value.dealerCustomerProvince),
      dealerCustomerCity: normalizeComparableValue(draft.value.dealerCustomerCity),
      stage: normalizeComparableValue(draft.value.stage),
      status: normalizeComparableValue(normalizeOpportunityStatus(draft.value.status)),
      leadSource: normalizeComparableValue(draft.value.leadSource),
      lecaiAnnouncementId: normalizeComparableValue(draft.value.lecaiAnnouncementId),
      stageDesc: normalizeComparableValue(draft.value.stageDesc),
      bidTime: normalizeComparableValue(draft.value.bidTime),
      bidRemark: normalizeComparableValue(draft.value.bidRemark),
      winRecord: normalizeComparableValue(contractInfoHtmlForSave(draft.value.winRecord)),
      contractAttachment: normalizeComparableValue(normalizeContractAttachments(draft.value.contractAttachment)),
      contractInfo: normalizeComparableValue(contractInfoHtmlForSave(draft.value.contractInfo)),
      failureReason: normalizeComparableValue(contractInfoHtmlForSave(draft.value.failureReason)),
      overview: normalizeComparableValue(draft.value.overview),
      purchaseNeed: normalizeComparableValue(draft.value.purchaseNeed),
      classroomCount: normalizeComparableValue(draft.value.classroomCount),
      canParticipate: normalizeComparableValue(draft.value.canParticipate),
      cannotParticipate: normalizeComparableValue(draft.value.cannotParticipate),
      keyPerson: normalizeComparableValue(draft.value.keyPerson),
      projectSituation: normalizeComparableValue(draft.value.projectSituation),
      bidControlLevel: normalizeComparableValue(draft.value.bidControlLevel),
      bidScoreLevel: normalizeComparableValue(draft.value.bidScoreLevel),
      bidStrategy: normalizeComparableValue(draft.value.bidStrategy),
      orderType: normalizeComparableValue(draft.value.orderType),
      integrationWorkTypes: normalizeComparableValue(isIntegrationOrderType(draft.value.orderType) ? normalizeIntegrationWorkTypes(draft.value.integrationWorkTypes) : []),
      integrationEngineeringArea: normalizeComparableValue(isIntegrationOrderType(draft.value.orderType) ? draft.value.integrationEngineeringArea : ''),
      integrationWiringClassrooms: normalizeComparableValue(isIntegrationOrderType(draft.value.orderType) ? draft.value.integrationWiringClassrooms : ''),
      integrationEquipmentClassrooms: normalizeComparableValue(isIntegrationOrderType(draft.value.orderType) ? draft.value.integrationEquipmentClassrooms : ''),
      integrationFurnitureClassrooms: normalizeComparableValue(isIntegrationOrderType(draft.value.orderType) ? draft.value.integrationFurnitureClassrooms : ''),
    } : null,
    integrators: normalizeComparableRows(getIntegrators(oppId), integratorFields),
    competitors: normalizeComparableRows(getCompetitors(oppId), ['vendor', 'detail']),
    contactsDirty: Boolean(oppContactsDirty.value),
    contactEditor: {
      selectedId: normalizeComparableValue(oppContactEditor.selectedId),
      editingId: normalizeComparableValue(oppContactEditor.editingId),
      newContact: oppContactEditor.newContact ? {
        name: normalizeComparableValue(oppContactEditor.newContact.name),
        phone: normalizeComparableValue(oppContactEditor.newContact.phone),
        wechat: normalizeComparableValue(oppContactEditor.newContact.wechat),
        position: normalizeComparableValue(oppContactEditor.newContact.position),
      } : null,
      form: oppContactEditor.editingId ? {
        name: normalizeComparableValue(oppContactEditor.form.name),
        phone: normalizeComparableValue(oppContactEditor.form.phone),
        wechat: normalizeComparableValue(oppContactEditor.form.wechat),
        position: normalizeComparableValue(oppContactEditor.form.position),
      } : null,
    },
  });
}

function setOpportunityEditSnapshot() {
  opportunityEditSnapshot.value = currentOpportunityEditSnapshot();
}

function hasPendingOpportunityChanges() {
  if (specialPriceDirty.value) return true;
  if (directContractRef.value?.hasPendingChanges()) return true;
  if (stageCreateRef.value?.hasPendingChanges() || historicalContractRef.value?.hasPendingChanges()) return true;
  if (nestedCustomerComponentRef.value?.hasPendingChanges?.() || nestedCustomerComponentRef.value?.isBusy?.()) return true;
  if (hasPendingContractReview()) return true;
  if (!selectedOpp.value) return false;
  if (isEditing.value && currentOpportunityEditSnapshot() !== opportunityEditSnapshot.value) return true;
  if (oppContactEditor.newContact && [oppContactEditor.newContact.name, oppContactEditor.newContact.phone, oppContactEditor.newContact.wechat, oppContactEditor.newContact.position].some(value => String(value || '').trim())) return true;
  if (editingIntegratorId.value || editingCompetitorId.value || oppContactEditor.editingId || oppContactsDirty.value) return true;
  return false;
}

function trimBlankChildRows(oppId) {
  if (!oppId) return;
  integratorsMap[oppId] = getIntegrators(oppId).filter(row => !isBlankIntegrator(row));
  competitorsMap[oppId] = getCompetitors(oppId).filter(row => !isBlankCompetitor(row));
}

function normalizeChildRows(rows, type) {
  return cloneRows(rows)
    .map((row, index) => ({
      ...row,
      id: row.id || `${type}-${Date.now()}-${index}`,
    }))
    .filter(row => type === 'integrator'
      ? !isBlankIntegrator(row)
      : String(row.vendor || '').trim() || String(row.detail || '').trim());
}

function integratorErrorKey(rowId, key) {
  return `${rowId}:${key}`;
}

function hasIntegratorFieldError(rowId, key) {
  return integratorFieldErrors.value.has(integratorErrorKey(rowId, key));
}

function clearIntegratorFieldError(rowId, key) {
  const errorKey = integratorErrorKey(rowId, key);
  if (!integratorFieldErrors.value.has(errorKey)) return;
  const next = new Set(integratorFieldErrors.value);
  next.delete(errorKey);
  integratorFieldErrors.value = next;
}

function scrollIntegratorRowIntoView(rowId) {
  nextTick(() => {
    const target = [...document.querySelectorAll('[data-integrator-row]')]
      .find(el => el.dataset.integratorRow === String(rowId));
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
}

function focusFirstIntegratorError(oppId, errors) {
  const [firstError] = errors;
  if (!firstError) return;
  const [rowId] = String(firstError).split(':');
  editingIntegratorId.value = rowId;
  scrollIntegratorRowIntoView(rowId);
}

function validateIntegrators(oppId) {
  integratorFieldErrors.value = new Set();
  return true;
}

function validateIntegratorRow(oppId, rowId) {
  const existingErrors = new Set(integratorFieldErrors.value);
  integratorFields.forEach(key => existingErrors.delete(integratorErrorKey(rowId, key)));
  const row = getIntegrators(oppId).find(item => item.id === rowId);
  if (row) {
    if (isBlankIntegrator(row)) {
      integratorFieldErrors.value = existingErrors;
      return true;
    }
  }
  integratorFieldErrors.value = existingErrors;
  return Boolean(row);
}

function finishIntegratorEdit(oppId, rowId) {
  if (!canEditOpportunityChildren.value) return;
  const row = getIntegrators(oppId).find(item => item.id === rowId);
  if (row && isBlankIntegrator(row)) {
    deleteIntegrator(oppId, rowId);
    crmError.value = '';
    return;
  }
  validateIntegratorRow(oppId, rowId);
  editingIntegratorId.value = null;
  closeIntegratorPicker();
  if (!isEditing.value) persistOpportunityChildren();
}

async function saveEdit() {
  if (!canEditSelectedOpportunity.value || !selectedOpp.value || !draft.value || savingOpportunity.value) return;
  const payload = opportunitySavePayload();
  if (!payload) return;
  const tempId = selectedOpp.value.id;
  trimBlankChildRows(tempId);
  if (!validateIntegrators(tempId)) {
    return;
  }
  savingOpportunity.value = true;
  crmError.value = '';
  try {
    const nextIntegrators = normalizeChildRows(getIntegrators(tempId), 'integrator');
    const nextCompetitors = normalizeChildRows(getCompetitors(tempId), 'competitor');
    if (draft.value.customerId && oppContactsDirty.value && canEditOpportunityCustomerData.value) {
      const savedContacts = await saveCustomerContacts(draft.value.customerId, oppContactRows.value, {
        deleteIds: [...oppContactDeleteIds.value],
      });
      customerContacts.set(draft.value.customerId, savedContacts);
      const selectedContact = savedContacts.find(contact => contact.id === oppContactEditor.selectedId);
      if (selectedContact) payload.keyPerson = contactDisplay(selectedContact);
    }
    const data = await saveOpportunity(payload, {
      integrators: nextIntegrators,
      competitors: nextCompetitors,
    });
    const saved = data.item;
    if (!saved?.id) throw new Error('商机保存失败');
    syncSelectedOpportunity(saved);
    const savedIntegrators = Array.isArray(data.integrators) ? data.integrators : nextIntegrators.map(row => ({ ...row, opportunityId: saved.id }));
    const savedCompetitors = Array.isArray(data.competitors) ? data.competitors : nextCompetitors.map(row => ({ ...row, opportunityId: saved.id }));
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== tempId),
      ...savedIntegrators,
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== saved.id && row.opportunityId !== tempId),
      ...savedCompetitors,
    ];
    if (tempId !== saved.id) {
      delete integratorsMap[tempId];
      delete competitorsMap[tempId];
    }
    integratorsMap[saved.id] = cloneRows(savedIntegrators);
    competitorsMap[saved.id] = cloneRows(savedCompetitors);
    isEditing.value = false;
    isNew.value = false;
    draft.value = null;
    editingIntegratorId.value = null;
    editingCompetitorId.value = null;
    closeIntegratorPicker();
    oppEditFilterOpen.value = '';
    oppParticipantPickerOpen.value = false;
    oppParticipantSearch.value = '';
    closeOppCustomerPicker();
    closeSigningCustomerPicker();
    closeDealerCustomerPicker();
    oppContactRows.value = [];
    oppContactOriginalIds.value = new Set();
    oppContactDeleteIds.value = new Set();
    oppContactsDirty.value = false;
    resetOppContactDrafts();
    opportunityEditSnapshot.value = null;
    closeConfirmOpen.value = false;
    fieldErrors.value = new Set();
    integratorFieldErrors.value = new Set();
    ensureOppContacts(saved.customerId, saved.keyPerson);
    if (isLecaiOpportunity(saved)) {
      emit('procurement-status-updated', { processStatus: '已转化商机', item: selectedLecaiLead.value });
      if (isProcurementConvertedPage()) {
        await loadCrmData();
      }
    }
  } catch (error) {
    crmError.value = error?.message || '商机保存失败';
  } finally {
    savingOpportunity.value = false;
  }
}

async function validateAndSave() {
  if (!canEditSelectedOpportunity.value) return;
  crmError.value = '';
  if (contractInfoEditor.value && draft.value) {
    onContractInfoInput();
  }
  if (!draft.value) {
    await saveEdit();
    return;
  }
  // Contract signing is a locked success state. Only the backend-authorized
  // business owner or an administrator can enter edit mode here, and their
  // contract corrections must not be blocked by legacy stage-required fields.
  if (effStage(selectedOpp.value) === '已签合同' && canEditSelectedOpportunity.value) {
    fieldErrors.value = new Set();
    trimBlankChildRows(selectedOpp.value?.id);
    await saveEdit();
    return;
  }
  await ensureCrmDirectoryLoaded();
  const missing = new Set();
  if (!draft.value.name?.trim()) missing.add('name');
  if (!parseAmountValue(draft.value.ourAmount) || parseAmountValue(draft.value.ourAmount) <= 0) missing.add('ourAmount');
  if (!parseAmountValue(draft.value.totalAmount) || parseAmountValue(draft.value.totalAmount) <= 0) missing.add('totalAmount');
  if (!draft.value.projectTime?.trim()) missing.add('projectTime');
  const ownerName = canEditSelectedOpportunityOwner.value ? draft.value.owner : selectedOpp.value?.owner;
  const ownerEmployee = findEmployeeByName(ownerName);
  if (!ownerName?.trim() || (crmEmployees.value.length && !ownerEmployee)) missing.add('owner');
  if (ownerEmployee && !employeeDepartmentsByName(ownerName).length) missing.add('owner');
  if (!draft.value.customerId || !draft.value.customerName?.trim()) missing.add('customerName');
  if (isOpportunityPreSuccessStage(draft.value.stage)) {
    if (draft.value.probability === '' || draft.value.probability === undefined || draft.value.probability === null || Number.isNaN(Number(draft.value.probability))) missing.add('probability');
    if (!draft.value.projectSituation) missing.add('projectSituation');
    if (!draft.value.bidControlLevel) missing.add('bidControlLevel');
    if (!draft.value.bidScoreLevel) missing.add('bidScoreLevel');
    if (!draft.value.bidStrategy?.trim()) missing.add('bidStrategy');
  }
  if (!draft.value.orderType) missing.add('orderType');
  if (isIntegrationOrderType(draft.value.orderType) && isIntegrationFieldsRequired(draft.value.stage)) {
    const selectedIntegrationTypes = normalizeIntegrationWorkTypes(draft.value.integrationWorkTypes);
    if (!selectedIntegrationTypes.length || !selectedIntegrationWorkPreset(draft.value)) {
      missing.add('integrationWorkTypes');
    }
    if (!String(draft.value.expectedCompletionStartDate || '').trim()) missing.add('expectedCompletionStartDate');
    if (!String(draft.value.expectedCompletionEndDate || '').trim()) missing.add('expectedCompletionEndDate');
    if (draft.value.deadlineMustFinish !== true && draft.value.deadlineMustFinish !== false) missing.add('deadlineMustFinish');
    integrationWorkTypeOptions.forEach(option => {
      if (selectedIntegrationTypes.includes(option.value) && !String(draft.value[option.field] || '').trim()) {
        missing.add(option.field);
      }
    });
  }
  if (isOpportunityProjectFieldsRequired(draft.value.stage)) {
    if (!draft.value.purchaseNeed?.trim()) missing.add('purchaseNeed');
    if (!draft.value.classroomCount?.toString().trim()) missing.add('classroomCount');
    if (!draft.value.canParticipate?.trim()) missing.add('canParticipate');
    if (!draft.value.cannotParticipate?.trim()) missing.add('cannotParticipate');
  }
  if (draft.value.stage === '挂网投标') {
    if (!draft.value.bidTime?.trim()) missing.add('bidTime');
  }
  if (draft.value.stage === '中标待签') {
    if (!hasContractInfoContent(draft.value.winRecord)) missing.add('winRecord');
  }
  if (normalizeOpportunityStatus(draft.value.status) === '失败/放弃' && !hasContractInfoContent(draft.value.failureReason)) {
    missing.add('failureReason');
  }
  if (missing.size) {
    fieldErrors.value = missing;
    crmError.value = `还有必填项未填：${[...missing].map(key => opportunityFieldLabels[key] || key).join('、')}`;
    setTimeout(() => document.querySelector(`[data-field="${[...missing][0]}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 0);
    return;
  }
  trimBlankChildRows(selectedOpp.value?.id);
  if (!validateIntegrators(selectedOpp.value?.id)) {
    return;
  }
  await saveEdit();
}

async function startCreate(options = {}) {
  if (!canCreateOpportunity.value) return;
  if (opportunityRecycleMode.value) return;
  if (options?.target || (typeof Event !== 'undefined' && options instanceof Event)) options = {};
  await ensureCrmDirectoryLoaded();
  const lecaiLead = options.lecaiLead || null;
  prepareOpportunityDrawerOpen();
  drawerDetailsReady.value = true;
  closeConfirmOpen.value = false;
  closeConfirmMode.value = 'close';
  const id = `new-${Date.now()}`;
  const baseCustomer = props.customerId ? customerRows.value.find(c => c.id === props.customerId) : null;
  const currentEmployee = findCurrentEmployee();
  const defaultOwner = currentEmployee?.name || '';
  const defaultDept = filterDepartmentsByCrmScope(currentEmployee?.departments || [{ id: currentEmployee?.group, name: currentEmployee?.group }])[0]?.name || '';
  const procurement = lecaiLead ? procurementData(lecaiLead) : {};
  const leadAnnouncementId = lecaiLead
    ? String(procurementInfoDbFields(lecaiLead).announcement_id || procurement.announcementId || '').trim()
    : '';
  const leadTitle = procurement.title || getEffective(lecaiLead).name || '';
  const releasedMonth = String(procurement.releasedTime || '').slice(0, 7);
  selectedLecaiLead.value = lecaiLead;
  selectedOpp.value = {
    id,
    name: leadTitle,
    contractNo: '',
    orderTime: '',
    customerId: props.customerId || '',
    customerName: baseCustomer?.name || '',
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
    dealerCustomerId: '',
    dealerCustomerName: '',
    dealerCustomerProvince: '',
    dealerCustomerCity: '',
    stage: '在跟线索',
    status: '进行中',
    owner: defaultOwner,
    dept: defaultDept,
    solutionOwnerUserId: '',
    solutionOwnerName: '',
    amount: '',
    probability: '',
    projectSituation: '',
    bidControlLevel: '',
    bidScoreLevel: '',
    bidStrategy: '',
    integrationWorkTypes: [],
    integrationEngineeringArea: '',
    integrationWiringClassrooms: '',
    integrationEquipmentClassrooms: '',
    integrationFurnitureClassrooms: '',
    expectedCompletionStartDate: '',
    expectedCompletionEndDate: '',
    deadlineMustFinish: '',
    expectedCloseDate: '',
    contractSigningDate: '',
    contractType: '',
    signingCompany: '',
    auxiliaryExpenses: normalizeAuxiliaryExpenses([]),
    contractDetails: {},
    leadSource: lecaiLead ? '乐采' : '',
    lecaiAnnouncementId: leadAnnouncementId,
    source: lecaiLead ? '乐采' : '',
    competitor: '',
    winRecord: '',
    contractAttachment: [],
    contractInfo: '',
    failureReason: '',
    remark: '',
    lastFollowTime: '',
    createdAt: new Date().toISOString(),
  };
  draft.value = {
    name: leadTitle,
    contractNo: '',
    orderTime: '',
    probability: '',
    ourAmount: '',
    totalAmount: procurementPrimaryAmount(procurement) || '',
    projectTime: releasedMonth,
    contractSigningDate: '',
    contractType: '',
    signingCompany: '',
    auxiliaryExpenses: normalizeAuxiliaryExpenses([]),
    contractDetails: {},
    expectedCompletionStartDate: '',
    expectedCompletionEndDate: '',
    deadlineMustFinish: '',
    owner: defaultOwner,
    dept: defaultDept,
    participants: [],
    solutionOwnerUserId: '',
    solutionOwnerName: '',
    customerId: baseCustomer?.id || '',
    customerName: baseCustomer?.name || '',
    customerProvince: baseCustomer?.province || '',
    customerCity: baseCustomer?.city || '',
    customerAddress: baseCustomer?.address || '',
    customerType: baseCustomer?.categoryLevel1 || '',
    customerLevel: baseCustomer?.level || '',
    signingCustomerId: '',
    signingCustomerName: '',
    signingCustomerName: '',
    signingCustomerName: '',
    signingCustomerProvince: '',
    signingCustomerCity: '',
    dealerCustomerId: '',
    dealerCustomerName: '',
    dealerCustomerProvince: '',
    dealerCustomerCity: '',
    stage: '在跟线索',
    status: '进行中',
    statusReason: '',
    stageDesc: '',
    bidTime: '',
    bidRemark: '',
    winRecord: '',
    contractAttachment: [],
    contractInfo: '',
    failureReason: '',
    overview: procurement.content || procurement.contentPreview || '',
    purchaseNeed: '',
    classroomCount: '',
    canParticipate: '',
    cannotParticipate: '',
    keyPerson: '',
    projectSituation: '',
    bidControlLevel: '',
    bidScoreLevel: '',
    bidStrategy: '',
    orderType: '',
    leadSource: lecaiLead ? '乐采' : '',
    lecaiAnnouncementId: leadAnnouncementId,
    source: lecaiLead ? '乐采' : '',
  };
  integratorsMap[id] = [];
  competitorsMap[id] = [];
  oppProjectTimeYear.value = Number(String(draft.value.projectTime || '').slice(0, 4)) || new Date().getFullYear();
  ensureOppContacts(draft.value.customerId, draft.value.keyPerson);
  isEditing.value = true;
  isNew.value = true;
  setOpportunityEditSnapshot();
  nextTick(syncContractInfoEditorHtml);
}

function deriveOpp(opp) {
  if (canCacheOpportunityObject(opp) && opportunityDerivedCache.has(opp)) {
    return opportunityDerivedCache.get(opp);
  }
  let derived;
  if (isProcurementOpportunity(opp)) {
    const procurement = procurementData(opp);
    const projectTimeText = String(procurement.releasedTime || opp?.projectTime || opp?.expectedCloseDate || '');
    derived = {
      year: projectTimeText.slice(0, 4),
      month: projectTimeMonthFromText(projectTimeText),
      province: procurement.provinceName || opp?.customerProvince || '',
      dept: '',
      owner: '',
      orderType: '',
      projectSituation: '',
    };
  } else {
    const effective = getEffective(opp);
    const customer = getEffectiveCustomer(opp);
    const owner = effective.owner || '';
    const province = normalizeRegionProvinceName(effective.customerProvince || customer?.province || '');
    const projectTimeText = String(effective.projectTime || effective.expectedCloseDate || '');
    derived = {
      year: projectTimeText.slice(0, 4),
      month: projectTimeMonthFromText(projectTimeText),
      province,
      dept: departmentLabelForOpportunity(effective) || primaryDepartmentNameForOwner(owner),
      owner,
      orderType: effective.orderType || '',
      projectSituation: effective.projectSituation || '',
    };
  }
  if (canCacheOpportunityObject(opp)) {
    opportunityDerivedCache.set(opp, derived);
  }
  return derived;
}

const allOpportunities = computed(() => opportunityRows.value.filter(opp => !props.customerId || opp.customerId === props.customerId));

function matches(opp, skip) {
  const d = deriveOpp(opp);
  if (skip !== 'year' && yearFilter.value && d.year !== yearFilter.value) return false;
  if (skip !== 'province' && provinceFilter.value && d.province !== provinceFilter.value) return false;
  if (skip !== 'dept' && deptFilter.value && !departmentNamesForOpportunity(opp).includes(deptFilter.value)) return false;
  if (skip !== 'owner' && ownerFilter.value && d.owner !== ownerFilter.value) return false;
  if (skip !== 'orderType' && orderTypeFilter.value && d.orderType !== orderTypeFilter.value) return false;
  return true;
}

function uniq(values) {
  return Array.from(new Set(values.filter(Boolean)));
}

const existingOpportunityOwnerNames = computed(() => uniq(allOpportunities.value.map(opp => deriveOpp(opp).owner)));
const fallbackOwnerRecords = computed(() => existingOpportunityOwnerNames.value.map(name => ({
  id: name,
  userId: name,
  name,
  rawName: name,
  group: primaryDepartmentNameForOwner(name),
  departments: [],
})));
const crmEnabledEmployees = computed(() => crmEmployees.value.filter(employee => filterDepartmentsByCrmScope(employee.departments || []).length));
const opportunityFilterEmployeeRecords = computed(() => {
  const byName = new Map();
  const addEmployee = employee => {
    const name = String(employee?.name || employee?.rawName || '').trim();
    if (!name) return;
    const existing = byName.get(name);
    const departments = Array.isArray(employee?.departments) ? employee.departments : [];
    if (!existing) {
      byName.set(name, {
        ...employee,
        name,
        rawName: employee?.rawName || name,
        group: employee?.group || departments[0]?.name || '',
        departments: [...departments],
      });
      return;
    }
    const seenDepartments = new Set((existing.departments || []).map(department => department.id || department.name).filter(Boolean));
    departments.forEach(department => {
      const key = department.id || department.name;
      if (!key || seenDepartments.has(key)) return;
      seenDepartments.add(key);
      existing.departments.push(department);
    });
    const employeeHasStatus = Boolean(String(employee?.status || employee?.accountStatus || '').trim());
    if (employeeHasStatus && (!isInactiveEmployee(employee) || isInactiveEmployee(existing))) {
      existing.id = employee.id || existing.id;
      existing.userId = employee.userId || existing.userId;
      existing.rawName = employee.rawName || existing.rawName;
      existing.group = employee.group || existing.group;
      existing.avatarUrl = employee.avatarUrl || existing.avatarUrl;
      existing.status = employee.status || existing.status;
      existing.accountStatus = employee.accountStatus || existing.accountStatus;
    }
  };
  crmEnabledEmployees.value.forEach(addEmployee);
  opportunityFilterEmployees.value.forEach(addEmployee);
  fallbackOwnerRecords.value.forEach(addEmployee);
  return Array.from(byName.values());
});
const editableOwnerRecords = computed(() => {
  const source = crmEnabledEmployees.value.length ? crmEnabledEmployees.value : fallbackOwnerRecords.value;
  const allowed = new Set(crmEditableOwnerNames.value);
  if (!allowed.size) return source;
  return source.filter(employee => allowed.has(employee.name));
});
const stageCreateOwners = computed(() => editableOwnerRecords.value.filter(employee =>
  crmEmployees.value.includes(employee) && !isInactiveEmployee(employee)
));

async function reloadStageDrafts() {
  if (!canUseQuickCards.value || stageDraftLoading.value) return;
  stageDraftLoading.value = true;
  stageDraftError.value = '';
  try {
    const data = await loadOpportunityQuickCards();
    if (!crmComponentUnmounted && canUseQuickCards.value) stageDrafts.value = data.drafts || [];
  } catch (error) {
    stageDraftError.value = error?.message || '草稿加载失败';
  } finally {
    stageDraftLoading.value = false;
  }
}

watch(canUseQuickCards, enabled => {
  if (enabled) reloadStageDrafts();
  else stageDrafts.value = [];
}, { immediate: true });

function updateStageDraft(row) {
  stageDrafts.value = [row, ...stageDrafts.value.filter(draft => draft.id !== row.id)];
}

function removeStageDraft(id) {
  stageDrafts.value = stageDrafts.value.filter(draft => draft.id !== id);
}

function stageDraftLines(row) {
  const config = opportunityStageCreateOptions[row.stage];
  const fields = row.fields || {};
  if (!config) return [];
  const lines = [[config.amount, fields.ourAmount === '' || fields.ourAmount == null ? '' : formatAmountDetail(fields.ourAmount)]];
  if (config.total) lines.push(['项目总金额', fields.totalAmount === '' || fields.totalAmount == null ? '' : formatAmountDetail(fields.totalAmount)]);
  const date = row.stage === '挂网投标' ? fields.bidTime : row.stage === '中标待签' ? fields.contractDetails?.delivery?.date : fields.projectTime;
  lines.push([config.date || '预计项目时间', date], ['终端用户', fields.customerName]);
  if (row.stage === '在跟线索') lines.push(['线索来源', fields.leadSource]);
  else if (!config.lead) lines.push(['业务属性', fields.orderType], ['经销商', fields.dealerCustomerName]);
  if (row.stage === '中标待签') lines.push(['合同对象', fields.signingCustomerName || fields.contractDetails?.buyerName]);
  return lines;
}

function canAdvanceStageDraft(row) {
  return canUseQuickCards.value && !stageDraftLoading.value && !stageCreate.value
    && Boolean(opportunityStageCreateOptions[row.stage]?.next)
    && row.canAdvance !== false
    && (!row.duplicateReview || row.duplicateReview.status === 'approved');
}

function dragStageDraft(event, row) {
  if (!canAdvanceStageDraft(row)) {
    event.preventDefault();
    return;
  }
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', row.id);
  draggingStageDraft.value = row;
}

function canAdvanceStageOpportunity(stage, item) {
  return canUseQuickCards.value && !stageDraftLoading.value && !stageCreate.value
    && !directContractOpen.value && !contractReviewLoading.value && !isProcurementOpportunity(item)
    && Boolean(nextOpportunityBoardStage(stage, item));
}

function nextOpportunityBoardStage(stage, item = null) {
  if (!item) return opportunityStageCreateOptions[stage]?.next;
  if (stage === '待审合同') return canAccessContractReview.value && item.canContractReview ? '已签合同' : '';
  if (!canEditOpportunityRecord(item)) return '';
  if (stage === '中标待签') return '待审合同';
  return opportunityStageCreateOptions[stage]?.next;
}

function dragStageOpportunity(event, stage, item) {
  if (!canAdvanceStageOpportunity(stage, item) || event.target.closest('button,a,input,select')) {
    event.preventDefault();
    return;
  }
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', String(item.id));
  draggingStageDraft.value = { stage, item };
}

function stageDraftDragOver(event, stage) {
  const row = draggingStageDraft.value;
  if (!row || nextOpportunityBoardStage(row.stage, row.item) !== stage) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = 'move';
}

function dropStageDraft(event, stage) {
  const row = draggingStageDraft.value;
  draggingStageDraft.value = null;
  if (!row || nextOpportunityBoardStage(row.stage, row.item) !== stage) return;
  event.preventDefault();
  if (row.item) advanceStageOpportunity(row.stage, row.item, event.currentTarget);
  else advanceStageDraft(row, event.currentTarget);
}

async function advanceStageDraft(row, trigger) {
  if (!canAdvanceStageDraft(row)) return;
  stageDraftLoading.value = true;
  stageDraftError.value = '';
  try {
    const fields = row.fields || {};
    const checked = await updateOpportunityDuplicateReview({
      action: 'check', stage: row.stage, targetStage: opportunityStageCreateOptions[row.stage].next, draftId: row.id, fields,
    });
    if (checked.level === 'self') {
      openStageDraft(row.stage, row, trigger);
      return;
    }
    const data = await updateOpportunityQuickCards({ action: 'advanceDraft', id: row.id, revision: row.revision });
    if (crmComponentUnmounted || !canUseQuickCards.value) return;
    if (!data.draft?.id) throw new Error('阶段推进失败');
    updateStageDraft(data.draft);
    if (data.duplicatePending) {
      openStageDraft(data.draft.stage, data.draft, trigger);
      return;
    }
    await nextTick();
    revealStageCard(data.draft.stage, 'quickDraft', data.draft.id);
  } catch (error) {
    stageDraftError.value = error?.message || '阶段推进失败';
  } finally {
    stageDraftLoading.value = false;
  }
}

function openStageDraft(stage, row, trigger) {
  if (crmComponentUnmounted || stageCreate.value) return;
  stageCreateTrigger = trigger;
  stageCreateDraft.value = row;
  stageCreate.value = stage;
  ensureCrmDirectoryLoaded();
}

function switchStageDraft(row) {
  stageCreateRecord.value = null;
  stageCreateDraft.value = row;
  stageCreate.value = row.stage;
}

function revealStageCard(stage, attribute, id) {
  const rows = stageListRefs[stage]?.querySelectorAll('[data-quick-draft], [data-phase-opportunity]');
  [...(rows || [])].find(row => row.dataset[attribute] === String(id))
    ?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

async function editStageDraft(row, trigger) {
  if (!canUseQuickCards.value || stageDraftLoading.value || stageCreate.value) return;
  stageDraftLoading.value = true;
  stageDraftError.value = '';
  try {
    const data = await loadOpportunityQuickCards({ id: row.id });
    if (crmComponentUnmounted || !canUseQuickCards.value || !data.draft) return;
    updateStageDraft(data.draft);
    openStageDraft(data.draft.stage, data.draft, trigger);
  } catch (error) {
    if (error?.status === 404) removeStageDraft(row.id);
    stageDraftError.value = error?.message || '商机草稿读取失败';
  } finally {
    stageDraftLoading.value = false;
  }
}

async function reloadHistoricalDrafts() {
  if (!canRecordHistoricalContract.value || historicalDraftsLoading.value) return;
  historicalDraftsLoading.value = true;
  historicalDraftsError.value = '';
  try {
    const data = await loadHistoricalContracts();
    if (canRecordHistoricalContract.value && !crmComponentUnmounted) historicalContractDrafts.value = data.drafts || [];
  } catch (error) {
    if (canRecordHistoricalContract.value && !crmComponentUnmounted) {
      historicalDraftsError.value = error?.message || '合同草稿加载失败';
    }
  } finally {
    historicalDraftsLoading.value = false;
  }
}

watch(canRecordHistoricalContract, enabled => {
  if (enabled) reloadHistoricalDrafts();
  else {
    historicalContractDrafts.value = [];
    historicalDraftsError.value = '';
  }
}, { immediate: true });

function updateHistoricalDraft(draft) {
  historicalContractDrafts.value = [draft, ...historicalContractDrafts.value.filter(row => row.id !== draft.id)];
}

async function openHistoricalContract(trigger, row = null) {
  if (!canCreateOpportunity.value || historicalContractOpen.value || stageDraftLoading.value) return;
  stageCreateTrigger = trigger;
  historicalContractDraft.value = null;
  if (row) {
    stageDraftLoading.value = true;
    historicalDraftsError.value = '';
    try {
      const data = await loadHistoricalContracts({ requestId: row.requestId });
      if (!data.draft) {
        historicalContractDrafts.value = historicalContractDrafts.value.filter(item => item.id !== row.id);
        throw new Error('历史合同草稿已归档或不存在');
      }
      updateHistoricalDraft(data.draft);
      historicalContractDraft.value = data.draft;
    } catch (error) {
      historicalDraftsError.value = error?.message || '合同草稿加载失败';
      return;
    } finally {
      stageDraftLoading.value = false;
    }
  }
  historicalContractOpen.value = !crmComponentUnmounted;
}

function closeHistoricalContract() {
  historicalContractOpen.value = false;
  historicalContractDraft.value = null;
  closeStageCreate();
}

function finishHistoricalContract(item) {
  syncOpportunityRow(item);
  closeHistoricalContract();
  reloadHistoricalDrafts();
}

function openBoardStageAdd(stage, event) {
  if (stage === '待审合同') {
    if (canUseQuickCards.value) {
      event.currentTarget.focus({ preventScroll: true });
      directContractOpen.value = true;
    }
  } else if (stage === '已签合同') {
    openHistoricalContract(event.currentTarget);
  } else {
    openStageCreate(stage, event);
  }
}

function closeDirectContract() {
  directContractDiscardOpen.value = false;
  directContractOpen.value = false;
  boardContractOpportunity.value = null;
}

function requestCloseDirectContract() {
  if (directContractRef.value?.isBusy()) return;
  if (directContractRef.value?.hasPendingChanges()) directContractDiscardOpen.value = true;
  else closeDirectContract();
}

function handleDirectContractKeydown(event) {
  if (event.target.closest?.('dialog:modal')) event.stopPropagation();
}

function isQuickViewOpportunity(stage, item) {
  return canUseQuickCards.value && Boolean(opportunityStageCreateOptions[stage])
    && stage !== '失败/放弃' && !isProcurementOpportunity(item);
}

async function loadStageOpportunity(stage, item, action, trigger) {
  if (!isQuickViewOpportunity(stage, item) || stageDraftLoading.value || stageCreate.value) return;
  stageDraftLoading.value = true;
  stageDraftError.value = '';
  try {
    const data = await loadOpportunityQuickCards({ opportunityId: item.id });
    if (crmComponentUnmounted || !canUseQuickCards.value) return;
    if (!data.item?.id || !data.revision) throw new Error('商机卡片加载失败');
    if (data.stage !== stage) {
      syncOpportunityRow(data.item);
      if (action !== 'edit') throw new Error('商机阶段已更新，请在当前阶段重新操作');
    }
    if (!opportunityStageCreateOptions[data.stage]) {
      openOpportunity(data.item);
      return;
    }
    if (action === 'contract' && !data.phaseMissing?.length) {
      if (trigger?.isConnected) trigger.focus({ preventScroll: true });
      boardContractOpportunity.value = data.item;
      directContractOpen.value = true;
      return;
    }
    if (action !== 'advance') {
      stageCreateRecord.value = data;
      openStageDraft(data.stage, null, trigger);
      return;
    }
    const checked = await updateOpportunityDuplicateReview({
      action: 'check', stage, targetStage: opportunityStageCreateOptions[stage].next, opportunityId: item.id,
    });
    if (crmComponentUnmounted || !canUseQuickCards.value) return;
    if (checked.level === 'self') {
      stageCreateRecord.value = data;
      openStageDraft(data.stage, null, trigger);
      return;
    }
    const result = await updateOpportunityQuickCards({ action, opportunityId: item.id, revision: data.revision, fields: {} });
    if (crmComponentUnmounted || !canUseQuickCards.value) return;
    if (result.item?.id) {
      syncOpportunityRow({ ...result.item, creatorName: data.creatorName });
      await nextTick();
      revealStageCard(effStage(result.item), 'phaseOpportunity', result.item.id);
    } else if (result.draft?.id) {
      updateStageDraft(result.draft);
      openStageDraft(result.draft.stage, result.draft, trigger);
    }
  } catch (error) {
    if (crmComponentUnmounted || !canUseQuickCards.value) return;
    if (action === 'edit' && (error?.status === 404 || error?.status === 405)) {
      await openOpportunityDetailById(item.id);
      return;
    }
    stageDraftError.value = error?.message || '商机卡片操作失败';
  } finally {
    stageDraftLoading.value = false;
  }
}

function advanceStageOpportunity(stage, item, trigger) {
  if (!canAdvanceStageOpportunity(stage, item)) return;
  if (stage === '待审合同') {
    openContractReviewFromBoard(item);
  } else {
    loadStageOpportunity(stage, item, stage === '中标待签' ? 'contract' : 'advance', trigger);
  }
}

function openStageOpportunity(event, stage, item) {
  if (shouldIgnoreOpportunityOpen(event)) return;
  if (isQuickViewOpportunity(stage, item)) loadStageOpportunity(stage, item, 'edit', event.currentTarget);
  else openOpportunityFromCard(event, item);
}

function activateStageOpportunity(event, stage, item) {
  if (event.target.closest('button, input, summary, details, a')) return;
  openStageOpportunity(event, stage, item);
}

function clickStageOpportunity(event, stage, item) {
  if (!isQuickViewOpportunity(stage, item)) openStageOpportunity(event, stage, item);
  else if (window.matchMedia('(pointer: coarse)').matches) activateStageOpportunity(event, stage, item);
}

async function openStageCreate(stage, event) {
  if (!canCreateOpportunity.value || stageCreate.value || stageDraftLoading.value || !opportunityStageCreateOptions[stage]) return;
  const trigger = event.currentTarget;
  if (!canUseQuickCards.value) {
    openStageDraft(stage, null, trigger);
    return;
  }
  stageDraftLoading.value = true;
  stageDraftError.value = '';
  try {
    const data = await updateOpportunityQuickCards({ action: 'createDraft', stage, fields: {} });
    if (crmComponentUnmounted || !canUseQuickCards.value) return;
    if (!data.draft?.id) throw new Error('新增卡片失败');
    updateStageDraft(data.draft);
    clearFilters();
    await nextTick();
    revealStageCard(stage, 'quickDraft', data.draft.id);
    openStageDraft(stage, data.draft, trigger);
  } catch (error) {
    stageDraftError.value = error?.message || '新增卡片失败';
  } finally {
    stageDraftLoading.value = false;
  }
}

function closeStageCreate(restoreFocus = true) {
  stageCreate.value = '';
  stageCreateDraft.value = null;
  stageCreateRecord.value = null;
  const target = stageCreateTrigger;
  stageCreateTrigger = null;
  if (restoreFocus) nextTick(() => {
    if (target?.isConnected) target.focus({ preventScroll: true });
  });
}

function finishStageCreate(saved) {
  syncOpportunityRow(saved);
  closeStageCreate();
}

function openStageOpportunityDetails(item) {
  closeStageCreate(false);
  openOpportunity(item);
}

const ownerEditOptions = computed(() => editableOwnerRecords.value.map(employee => ({ value: employee.name, label: employee.name })));
const draftDepartmentOptions = computed(() => {
  const owner = String(draft.value?.owner || '').trim();
  const departments = employeeDepartmentsByName(owner);
  if (departments.length) {
    return departments.map(department => ({ value: department.name, label: department.name }));
  }
  if (!crmEmployees.value.length && draft.value?.dept) {
    return [{ value: draft.value.dept, label: draft.value.dept }];
  }
  return [];
});
const oppProbabilityOptions = computed(() => [0, 20, 40, 60, 80, 100].map(value => ({ value, label: `${value}%` })));
const oppProjectSituationOptions = computed(() => ['主动项目', '被动项目'].map(value => ({ value, label: value })));
const oppBidControlLevelOptions = computed(() => ['强控标', '普通', '弱控标'].map(value => ({ value, label: value })));
const oppBidScoreLevelOptions = computed(() => ['强', '中', '弱'].map(value => ({ value, label: value })));
const oppOrderTypeOptions = computed(() => opportunityOrderTypeValues.map(value => ({ value, label: value })));
const oppProjectTimeYears = computed(() => {
  const current = new Date().getFullYear();
  const selected = Number(String(draft.value?.projectTime || '').slice(0, 4)) || current;
  const values = new Set([selected]);
  for (let year = current - 1; year <= current + 5; year += 1) values.add(year);
  return Array.from(values).sort((a, b) => a - b);
});
const oppProjectTimeMonths = Array.from({ length: 12 }, (_, index) => {
  const value = String(index + 1).padStart(2, '0');
  return { value, label: `${index + 1}月` };
});
const STAGE_WINDOW_INITIAL_SIZE = 20;
const STAGE_WINDOW_MAX_SIZE = 80;
const STAGE_WINDOW_STEP = 20;
const STAGE_WINDOW_BACK_THRESHOLD = 20;
const STAGE_WINDOW_EXPAND_FIRST_THRESHOLD = 20;
const STAGE_WINDOW_EXPAND_SECOND_THRESHOLD = 40;
const STAGE_WINDOW_FORWARD_THRESHOLD = 60;
const STAGE_CARD_ESTIMATED_HEIGHT = 230;
const OPPORTUNITY_CARD_ESTIMATED_HEIGHT = STAGE_CARD_ESTIMATED_HEIGHT + 28;
function stageCardEstimatedHeight(stage) {
  return isProcurementStage(stage) ? STAGE_CARD_ESTIMATED_HEIGHT : OPPORTUNITY_CARD_ESTIMATED_HEIGHT;
}
const oppEditOptions = computed(() => ({
  owner: ownerEditOptions.value,
  dept: draftDepartmentOptions.value,
  probability: oppProbabilityOptions.value,
  projectSituation: oppProjectSituationOptions.value,
  bidControlLevel: oppBidControlLevelOptions.value,
  bidScoreLevel: oppBidScoreLevelOptions.value,
  orderType: oppOrderTypeOptions.value,
}));
const oppParticipantSuggestions = computed(() => {
  const selected = new Set(Array.isArray(draft.value?.participants) ? draft.value.participants : []);
  const query = oppParticipantSearch.value.trim().toLowerCase();
  return editableOwnerRecords.value.filter(employee => {
    if (!employee.name || selected.has(employee.name)) return false;
    if (!query || matchesEmployeeSearch(query, employee)) return true;
    return [
      employee.name,
      employee.rawName,
      employee.group,
      ...(Array.isArray(employee.departments) ? employee.departments.map(department => department.name) : []),
    ].filter(Boolean).some(value => String(value).toLowerCase().includes(query));
  });
});
const regionItems = computed(() => regionDirectory.items.map(normalizeCrmRegion).filter(Boolean));
const regionProvinceNames = computed(() => regionItems.value.map(region => region.name));
const fixedOpportunityDepartmentNames = computed(() => (
  uniq([
    ...(crmDepartmentScope.value.length
    ? crmDepartmentScope.value
    : (crmEnabledDepartmentOrder.value.length ? crmEnabledDepartmentOrder.value : normalizeCrmDepartments(props.enabledCrmDepartments)))
    .map(department => department.name)
    .filter(Boolean),
    crmUnassignedDepartmentLabel,
  ])
));
const years = computed(() => uniq(allOpportunities.value.filter(o => matches(o, 'year')).map(o => deriveOpp(o).year)).sort().reverse());
const provinceOptions = computed(() => regionProvinceNames.value);
const deptOptions = computed(() => fixedOpportunityDepartmentNames.value);
const ownerOptions = computed(() => {
  return opportunityFixedOrderOwnerNames(deptFilter.value, allOpportunities.value);
});
const orderTypeOptions = computed(() => opportunityOrderTypeValues);
const yearFilterOptions = computed(() => years.value.map(value => ({ value, label: value })));
const provinceFilterOptions = computed(() => provinceOptions.value.map(value => ({ value, label: value })));
const deptFilterOptions = computed(() => deptOptions.value.map(value => ({ value, label: value })));
const ownerFilterOptions = computed(() => ownerOptions.value.map(value => ({ value, label: employeeOptionLabel(value) })));
const orderTypeFilterOptions = computed(() => orderTypeOptions.value.map(value => ({ value, label: value })));
function convertedBoardMatches(opp, skip) {
  const d = deriveOpp(opp);
  if (skip !== 'year' && convertedBoardYearFilter.value && d.year !== convertedBoardYearFilter.value) return false;
  if (skip !== 'province' && convertedBoardProvinceFilter.value && d.province !== convertedBoardProvinceFilter.value) return false;
  if (skip !== 'dept' && convertedBoardDeptFilter.value && !departmentNamesForOpportunity(opp).includes(convertedBoardDeptFilter.value)) return false;
  if (skip !== 'owner' && convertedBoardOwnerFilter.value && d.owner !== convertedBoardOwnerFilter.value) return false;
  if (skip !== 'orderType' && convertedBoardOrderTypeFilter.value && d.orderType !== convertedBoardOrderTypeFilter.value) return false;
  return true;
}

const convertedBoardYears = computed(() => uniq(convertedBoardRows.value.filter(o => convertedBoardMatches(o, 'year')).map(o => deriveOpp(o).year)).sort().reverse());
const convertedBoardProvinceOptionsRaw = computed(() => regionOptions().map(row => row.value));
const convertedBoardDeptOptionsRaw = computed(() => fixedOpportunityDepartmentNames.value);
const convertedBoardOwnerOptionsRaw = computed(() => {
  return opportunityFixedOrderOwnerNames(convertedBoardDeptFilter.value, convertedBoardRows.value);
});
const convertedBoardOrderTypeOptionsRaw = computed(() => opportunityOrderTypeValues);
const convertedBoardYearOptions = computed(() => convertedBoardYears.value.map(value => ({ value, label: value })));
const convertedBoardProvinceOptions = computed(() => convertedBoardProvinceOptionsRaw.value.map(value => ({ value, label: value })));
const convertedBoardDeptOptions = computed(() => convertedBoardDeptOptionsRaw.value.map(value => ({ value, label: value })));
const convertedBoardOwnerOptions = computed(() => convertedBoardOwnerOptionsRaw.value.map(value => ({ value, label: employeeOptionLabel(value) })));
const convertedBoardOrderTypeOptions = computed(() => convertedBoardOrderTypeOptionsRaw.value.map(value => ({ value, label: value })));
const filteredConvertedBoardYearOptions = computed(() => {
  const term = convertedBoardFilterSearch.year.trim().toLowerCase();
  if (!term) return convertedBoardYearOptions.value;
  return convertedBoardYearOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredConvertedBoardProvinceOptions = computed(() => {
  const term = convertedBoardFilterSearch.province.trim().toLowerCase();
  if (!term) return convertedBoardProvinceOptions.value;
  return convertedBoardProvinceOptions.value.filter(option => matchesRegion(term, option.value));
});
const filteredConvertedBoardDeptOptions = computed(() => {
  const term = convertedBoardFilterSearch.dept.trim().toLowerCase();
  if (!term) return convertedBoardDeptOptions.value;
  return convertedBoardDeptOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredConvertedBoardOwnerOptions = computed(() => {
  const term = convertedBoardFilterSearch.owner.trim().toLowerCase();
  if (!term) return convertedBoardOwnerOptions.value;
  return filterEmployeeOptions(convertedBoardOwnerOptions.value, term, [...crmEmployees.value, ...opportunityFilterEmployees.value]);
});
const filteredConvertedBoardOrderTypeOptions = computed(() => {
  const term = convertedBoardFilterSearch.orderType.trim().toLowerCase();
  if (!term) return convertedBoardOrderTypeOptions.value;
  return convertedBoardOrderTypeOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredViewYearOptions = computed(() => {
  const term = viewFilterSearch.year.trim().toLowerCase();
  if (!term) return yearFilterOptions.value;
  return yearFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredViewProvinceOptions = computed(() => {
  const term = viewFilterSearch.province.trim().toLowerCase();
  if (!term) return provinceFilterOptions.value;
  return provinceFilterOptions.value.filter(option => matchesRegion(term, option.value));
});
const filteredViewDeptOptions = computed(() => {
  const term = viewFilterSearch.dept.trim().toLowerCase();
  if (!term) return deptFilterOptions.value;
  return deptFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});
const filteredViewOwnerOptions = computed(() => {
  const term = viewFilterSearch.owner.trim().toLowerCase();
  if (!term) return ownerFilterOptions.value;
  return filterEmployeeOptions(ownerFilterOptions.value, term, [...crmEmployees.value, ...opportunityFilterEmployees.value]);
});
const filteredViewOrderTypeOptions = computed(() => {
  const term = viewFilterSearch.orderType.trim().toLowerCase();
  if (!term) return orderTypeFilterOptions.value;
  return orderTypeFilterOptions.value.filter(option => option.label.toLowerCase().includes(term));
});

const filtered = computed(() => allOpportunities.value.filter(opp => {
  if (hasMallFilters.value && (
    !mallOpportunityAmountsLoaded.value
    || (solutionStatusFilter.value.length && !solutionStatusFilter.value.includes(mallSolutionStatus(opportunityMallMetrics(opp))))
    || !matchesMallAnomalyNoteFilters(opportunityMallMetrics(opp), anomalyNoteFilters.value)
  )) return false;
  if (filterStarred.value && !opp.starred) return false;
  const effective = getEffective(opp);
  if (search.value && !effective.name.includes(search.value) && !opportunityCustomerSearchText(opp).includes(search.value)) return false;
  const d = deriveOpp(opp);
  if (yearFilter.value && d.year !== yearFilter.value) return false;
  if (provinceFilter.value && d.province !== provinceFilter.value) return false;
  if (deptFilter.value && !departmentNamesForOpportunity(opp).includes(deptFilter.value)) return false;
  if (ownerFilter.value && d.owner !== ownerFilter.value) return false;
  if (orderTypeFilter.value && d.orderType !== orderTypeFilter.value) return false;
  return true;
}));

const convertedBoardFiltered = computed(() => convertedBoardRows.value.filter(opp => {
  if (convertedBoardFilterStarred.value && !opp.starred) return false;
  const effective = getEffective(opp);
  if (convertedBoardSearch.value && !effective.name.includes(convertedBoardSearch.value) && !opportunityCustomerSearchText(opp).includes(convertedBoardSearch.value)) return false;
  const d = deriveOpp(opp);
  if (convertedBoardYearFilter.value && d.year !== convertedBoardYearFilter.value) return false;
  if (convertedBoardProvinceFilter.value && d.province !== convertedBoardProvinceFilter.value) return false;
  if (convertedBoardDeptFilter.value && !departmentNamesForOpportunity(opp).includes(convertedBoardDeptFilter.value)) return false;
  if (convertedBoardOwnerFilter.value && d.owner !== convertedBoardOwnerFilter.value) return false;
  if (convertedBoardOrderTypeFilter.value && d.orderType !== convertedBoardOrderTypeFilter.value) return false;
  return true;
}));

const oppListSource = computed(() => opportunityRecycleMode.value ? deletedOpportunityRows.value : allOpportunities.value);
const opportunityRecycleButtonClass = computed(() => [
  'flex h-8 shrink-0 items-center gap-1.5 rounded-md border px-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60',
  opportunityRecycleMode.value
    ? 'border-red-300 bg-red-50 text-red-700 shadow-[0_0_0_3px_rgba(248,113,113,0.18),0_8px_22px_rgba(248,113,113,0.22)] ring-1 ring-red-200'
    : 'border-slate-300 bg-white text-slate-700 shadow-sm hover:border-slate-400 hover:bg-slate-50',
]);

const oppListBase = computed(() => {
  const fixedStage = contractManagementStage();
  return oppListSource.value
    .map(opp => {
      const effective = getEffective(opp);
      const derived = deriveOpp(opp);
      const customer = getCustomer(opp);
      return {
        opp,
        effective,
        derived,
        customer,
        stage: effStage(opp),
      };
    })
    .filter(row => !fixedStage || row.stage === fixedStage);
});

const oppListOptions = computed(() => ({
  name: uniq(oppListBase.value.map(row => row.effective.name)).map(value => ({ value, label: value })),
  customer: uniq(oppListBase.value.map(row => row.effective.customerName || row.opp.customerName)).map(value => {
    const row = oppListBase.value.find(item => (item.effective.customerName || item.opp.customerName) === value);
    return { value, label: opportunityCustomerDisplayName(row?.opp) || value };
  }),
  stage: stageOrder.map(value => ({ value, label: value })),
  projectSituation: [
    { value: '主动项目', label: '主动' },
    { value: '被动项目', label: '被动' },
  ],
  year: uniq(oppListBase.value.map(row => row.derived.year)).sort().reverse().map(value => ({ value, label: value })),
  month: oppProjectTimeMonths,
  province: regionProvinceNames.value.map(value => ({ value, label: value })),
  dept: fixedOpportunityDepartmentNames.value.map(value => ({ value, label: value })),
  owner: opportunityFixedOrderOwnerNames(oppListFilters.dept, oppListBase.value.map(row => row.opp)).map(value => ({ value, label: employeeOptionLabel(value) })),
  businessUserId: opportunityBusinessUserOptions(oppListBase.value.filter(row => (
    (!oppListFilters.dept || departmentNamesForOpportunity(row.opp).includes(oppListFilters.dept))
    && (!oppListFilters.owner || row.derived.owner === oppListFilters.owner)
  ))),
  orderType: opportunityOrderTypeValues.map(value => ({ value, label: value })),
  integrationWorkPreset: integrationWorkPresetOptions.map(option => ({ value: integrationWorkPresetKey(option.values), label: option.label })),
}));

function oppListTextIncludes(value, term) {
  const keyword = String(term || '').trim().toLowerCase();
  if (!keyword) return true;
  return String(value || '').toLowerCase().includes(keyword);
}

function oppListStageValues() {
  return Array.isArray(oppListFilters.stage)
    ? oppListFilters.stage
    : (oppListFilters.stage ? [oppListFilters.stage] : []);
}

function oppListStageSelected(stage) {
  return oppListStageValues().includes(stage);
}

function oppListAllStagesSelected() {
  const selected = oppListStageValues();
  return selected.length === stageOrder.length && stageOrder.every(stage => selected.includes(stage));
}

function toggleOppListAllStages() {
  oppListFilters.stage = oppListAllStagesSelected() ? [] : [...stageOrder];
}

function toggleOppListStage(stage) {
  const value = String(stage || '').trim();
  if (!value) return;
  const selected = new Set(oppListStageValues());
  if (selected.has(value)) selected.delete(value);
  else selected.add(value);
  oppListFilters.stage = stageOrder.filter(item => selected.has(item));
}

function oppListStageFilterLabel() {
  const selected = oppListStageValues();
  if (!selected.length) return '';
  if (selected.length === 1) return selected[0];
  return `已选${selected.length}项`;
}

function opportunityListTitle() {
  if (isContractManagementPage()) return '合同管理';
  if (isProcurementConvertedPage()) return '已转化商机';
  return opportunityRecycleMode.value ? '商机回收站' : '商机列表';
}

function opportunityListEmptyText() {
  if (isContractManagementPage()) return `暂无${contractManagementStage()}商机`;
  if (isProcurementConvertedPage()) return '暂无已转化商机';
  return opportunityRecycleMode.value ? '回收站暂无商机' : '暂无商机数据';
}

function opportunityListExportStages() {
  const fixedStage = contractManagementStage();
  return fixedStage || oppListStageValues().join(',');
}

function oppListMonthValues() {
  return Array.isArray(oppListFilters.month)
    ? oppListFilters.month
    : (oppListFilters.month ? [oppListFilters.month] : []);
}

function oppListMonthSelected(month) {
  return oppListMonthValues().includes(month);
}

function oppListAllMonthsSelected() {
  const selected = oppListMonthValues();
  return selected.length === oppProjectTimeMonths.length && oppProjectTimeMonths.every(option => selected.includes(option.value));
}

function toggleOppListAllMonths() {
  if (!oppListFilters.year) return;
  oppListFilters.month = oppListAllMonthsSelected() ? [] : oppProjectTimeMonths.map(option => option.value);
}

function toggleOppListMonth(month) {
  if (!oppListFilters.year) return;
  const value = String(month || '').trim().padStart(2, '0');
  if (!/^(0[1-9]|1[0-2])$/.test(value)) return;
  const selected = new Set(oppListMonthValues());
  if (selected.has(value)) selected.delete(value);
  else selected.add(value);
  oppListFilters.month = oppProjectTimeMonths.map(option => option.value).filter(item => selected.has(item));
}

function oppListMonthFilterLabel() {
  const selected = oppListMonthValues();
  if (!selected.length) return '';
  if (selected.length === 1) {
    return oppProjectTimeMonths.find(option => option.value === selected[0])?.label || `${Number(selected[0])}月`;
  }
  return `已选${selected.length}项`;
}

function oppListBusinessUserFilterValue() {
  return isContractManagementPage() ? String(oppListFilters.businessUserId || '').trim() : '';
}

const oppListFiltered = computed(() => oppListBase.value.filter(row => {
  const selectedStages = oppListStageValues();
  const selectedMonths = oppListMonthValues();
  const businessUserIdFilter = oppListBusinessUserFilterValue();
  if (!oppListTextIncludes(row.effective.name, oppListFilters.name)) return false;
  if (!oppListTextIncludes(row.effective.customerName || row.opp.customerName, oppListFilters.customer)) return false;
  if (selectedStages.length && !selectedStages.includes(row.stage)) return false;
  if (oppListFilters.projectSituation && row.derived.projectSituation !== oppListFilters.projectSituation) return false;
  if (oppListFilters.year && row.derived.year !== oppListFilters.year) return false;
  if (selectedMonths.length && !selectedMonths.includes(row.derived.month)) return false;
  if (oppListFilters.province && row.derived.province !== oppListFilters.province) return false;
  if (oppListFilters.dept && !departmentNamesForOpportunity(row.opp).includes(oppListFilters.dept)) return false;
  if (oppListFilters.owner && row.derived.owner !== oppListFilters.owner) return false;
  if (businessUserIdFilter && businessUserIdForOpportunityRow(row) !== businessUserIdFilter) return false;
  if (oppListFilters.orderType && row.derived.orderType !== oppListFilters.orderType) return false;
  if (oppListFilters.integrationWorkPreset && integrationWorkPresetFilterValue(row.effective) !== oppListFilters.integrationWorkPreset) return false;
  return true;
}));

const oppListTotalPages = computed(() => Math.max(1, Math.ceil(oppListFiltered.value.length / 20)));
const oppListSafePage = computed(() => Math.min(oppListPage.value, oppListTotalPages.value));
const oppListPaged = computed(() => oppListFiltered.value.slice((oppListSafePage.value - 1) * 20, oppListSafePage.value * 20));
const oppListActiveFilterCount = computed(() => Object.entries(oppListFilters).filter(([key, value]) => (
  key === 'businessUserId' ? Boolean(oppListBusinessUserFilterValue()) :
  key === 'stage' ? oppListStageValues().length : key === 'month' ? oppListMonthValues().length : Boolean(value)
)).length);

function opportunityTimestamp(opp) {
  if (isProcurementOpportunity(opp)) {
    const procurement = procurementData(opp);
    const source = procurement.releasedTime || opp?.updatedAt || opp?.createdAt || '';
    const time = new Date(String(source).replace(' ', 'T')).getTime();
    return Number.isFinite(time) ? time : 0;
  }
  const source = opp?.updatedAt || opp?.createdAt || opp?.lastFollowTime || opp?.expectedCloseDate || '';
  const time = new Date(String(source).replace(' ', 'T')).getTime();
  return Number.isFinite(time) ? time : 0;
}

function opportunityAmountSortValue(opp) {
  const effective = getEffective(opp);
  const value = Number(effective.ourAmount ?? opp?.ourAmount ?? 0);
  return Number.isFinite(value) ? value : 0;
}

function opportunityDateOnlyTimestamp(value) {
  const text = String(value || '').trim();
  if (!text) return Number.POSITIVE_INFINITY;
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) {
    const fallback = new Date(text.replace(' ', 'T')).getTime();
    return Number.isFinite(fallback) ? fallback : Number.POSITIVE_INFINITY;
  }
  const time = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])).getTime();
  return Number.isFinite(time) ? time : Number.POSITIVE_INFINITY;
}

function todayDateOnlyTimestamp() {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
}

function opportunityBidTimeSortValue(opp) {
  return opportunityDateOnlyTimestamp(getEffective(opp).bidTime);
}

function compareDefaultStageOpportunities(left, right) {
  if (isProcurementOpportunity(left) || isProcurementOpportunity(right)) {
    const timeDiff = opportunityTimestamp(right) - opportunityTimestamp(left);
    if (timeDiff) return timeDiff;
    return String(getEffective(left).name || left?.id || '').localeCompare(String(getEffective(right).name || right?.id || ''), 'zh-CN');
  }
  const recentDiff = Number(isRecent(right)) - Number(isRecent(left));
  if (recentDiff) return recentDiff;
  const amountDiff = opportunityAmountSortValue(right) - opportunityAmountSortValue(left);
  if (amountDiff) return amountDiff;
  const timeDiff = opportunityTimestamp(right) - opportunityTimestamp(left);
  if (timeDiff) return timeDiff;
  return String(getEffective(left).name || left?.id || '').localeCompare(String(getEffective(right).name || right?.id || ''), 'zh-CN');
}

function sortStageOpportunities(items, stage) {
  return [...items].sort((left, right) => {
    if (stage === '挂网投标') {
      const leftBidTime = opportunityBidTimeSortValue(left);
      const rightBidTime = opportunityBidTimeSortValue(right);
      if (leftBidTime !== rightBidTime) return leftBidTime - rightBidTime;
    }
    return compareDefaultStageOpportunities(left, right);
  });
}

function createEmptyStageAmountStats() {
  return {
    totalOurAmount: 0,
    weightedAmount: 0,
    activeOurAmount: 0,
    passiveOurAmount: 0,
    activeWeighted: 0,
    passiveWeighted: 0,
    probabilityAmounts: createStageProbabilityAmountMap(),
    situationProbabilityAmounts: {
      active: createStageProbabilityAmountMap(),
      passive: createStageProbabilityAmountMap(),
    },
  };
}

const stageProbabilityValues = [100, 80, 60, 40, 20, 0];

function stageProbabilityKey(probability) {
  const value = Number(probability || 0);
  return String(Number.isFinite(value) ? value : 0);
}

function createStageProbabilityAmountMap() {
  return Object.fromEntries(stageProbabilityValues.map(value => [String(value), 0]));
}

function addProbabilityAmount(target, probability, amount) {
  const key = stageProbabilityKey(probability);
  target[key] = Number(target[key] || 0) + Number(amount || 0);
}

function createStageAmountStats(items = [], stage = '') {
  return (Array.isArray(items) ? items : []).reduce((summary, opp) => {
    const effective = getEffective(opp);
    const amount = Number(effective.ourAmount || 0);
    const probability = Number(effective.probability || 0);
    const weighted = amount * (probability / 100);
    const situation = String(effective.projectSituation || '').trim();
    summary.totalOurAmount += amount;
    summary.weightedAmount += weighted;
    addProbabilityAmount(summary.probabilityAmounts, probability, amount);
    if (situation === '主动项目') {
      summary.activeOurAmount += amount;
      summary.activeWeighted += weighted;
      addProbabilityAmount(summary.situationProbabilityAmounts.active, probability, amount);
    } else if (situation === '被动项目') {
      summary.passiveOurAmount += amount;
      summary.passiveWeighted += weighted;
      addProbabilityAmount(summary.situationProbabilityAmounts.passive, probability, amount);
    }
    return summary;
  }, createEmptyStageAmountStats());
}

const grouped = computed(() => {
  const stageBuckets = new Map(stageOrder.map(stage => [stage, []]));
  filtered.value.forEach(opp => {
    const stage = boardStage(opp);
    if (!stageBuckets.has(stage)) stageBuckets.set(stage, []);
    stageBuckets.get(stage).push(opp);
  });
  return stageOrder.map(stage => {
    const items = sortStageOpportunities(stageBuckets.get(stage) || [], stage);
    const requestedSize = Math.min(stageWindowSizes[stage] || STAGE_WINDOW_INITIAL_SIZE, STAGE_WINDOW_MAX_SIZE);
    const maxStart = Math.max(0, items.length - requestedSize);
    const start = Math.min(stageWindowStarts[stage] || 0, maxStart);
    if ((stageWindowStarts[stage] || 0) !== start) {
      stageWindowStarts[stage] = start;
    }
    const end = Math.min(items.length, start + requestedSize);
    return {
      stage,
      style: stageStyles[stage],
      items,
      amountStats: createStageAmountStats(items, stage),
      visibleItems: items.slice(start, end),
      windowStart: start,
      windowEnd: end,
      visibleCount: end - start,
      beforeSpacerHeight: start * stageCardEstimatedHeight(stage),
      afterSpacerHeight: Math.max(0, items.length - end) * stageCardEstimatedHeight(stage),
    };
  });
});

const convertedBoardGrouped = computed(() => {
  const stageBuckets = new Map(stageOrder.map(stage => [stage, []]));
  convertedBoardFiltered.value.forEach(opp => {
    const stage = boardStage(opp);
    if (!stageBuckets.has(stage)) stageBuckets.set(stage, []);
    stageBuckets.get(stage).push(opp);
  });
  return stageOrder.map(stage => {
    const items = sortStageOpportunities(stageBuckets.get(stage) || [], stage);
    const requestedSize = Math.min(convertedBoardStageWindowSizes[stage] || STAGE_WINDOW_INITIAL_SIZE, STAGE_WINDOW_MAX_SIZE);
    const maxStart = Math.max(0, items.length - requestedSize);
    const start = Math.min(convertedBoardStageWindowStarts[stage] || 0, maxStart);
    if ((convertedBoardStageWindowStarts[stage] || 0) !== start) {
      convertedBoardStageWindowStarts[stage] = start;
    }
    const end = Math.min(items.length, start + requestedSize);
    return {
      stage,
      style: stageStyles[stage],
      items,
      amountStats: createStageAmountStats(items, stage),
      visibleItems: items.slice(start, end),
      windowStart: start,
      windowEnd: end,
      visibleCount: end - start,
      beforeSpacerHeight: start * STAGE_CARD_ESTIMATED_HEIGHT,
      afterSpacerHeight: Math.max(0, items.length - end) * STAGE_CARD_ESTIMATED_HEIGHT,
    };
  });
});

const splitStageHeaderAmountStages = new Set(['方案渗透', '标前准备', '挂网投标']);
const opportunityEarlySimpleStageSet = new Set(['在跟线索', '确认商机']);

function shouldShowStageHeaderHoverDetail(stage) {
  return !opportunityEarlySimpleStageSet.has(String(stage || '').trim());
}

function otherBusinessStageAmount(group) {
  if (!showOtherBusinessCard(group?.stage)) return 0;
  return otherBusinessTypes.reduce(
    (total, business) => total + otherBusinessCardTotal(business.key),
    0,
  );
}

function stageHeaderAmountStats(group) {
  const stats = group?.amountStats || createEmptyStageAmountStats();
  const otherBusinessAmount = otherBusinessStageAmount(group);
  if (!otherBusinessAmount) return stats;
  const probabilityAmounts = { ...stats.probabilityAmounts };
  const activeProbabilityAmounts = { ...stats.situationProbabilityAmounts.active };
  addProbabilityAmount(probabilityAmounts, 100, otherBusinessAmount);
  addProbabilityAmount(activeProbabilityAmounts, 100, otherBusinessAmount);
  return {
    ...stats,
    totalOurAmount: stats.totalOurAmount + otherBusinessAmount,
    weightedAmount: stats.weightedAmount + otherBusinessAmount,
    activeOurAmount: stats.activeOurAmount + otherBusinessAmount,
    activeWeighted: stats.activeWeighted + otherBusinessAmount,
    probabilityAmounts,
    situationProbabilityAmounts: {
      ...stats.situationProbabilityAmounts,
      active: activeProbabilityAmounts,
    },
  };
}

function stageExpectedOrderTotal(group) {
  return (Array.isArray(group?.items) ? group.items : []).reduce((total, opp) => {
    const rawAmount = opportunityMallExpectedOrderTotal(opp);
    if (rawAmount === null || rawAmount === undefined || rawAmount === '') return total;
    const amount = Number(rawAmount);
    return Number.isFinite(amount) ? total + amount : total;
  }, 0);
}

function stageExpectedOrderTotalText(group) {
  if (!mallOpportunityAmountsLoaded.value) {
    return mallOpportunityAmountsLoading.value ? '读取中' : '-';
  }
  return `¥${(stageExpectedOrderTotal(group) / 10000).toFixed(1)}万`;
}

function stageProbabilitySituationAmount(group, probability, situation) {
  const stats = stageHeaderAmountStats(group);
  const targetSituation = String(situation || '').trim();
  const bucket = targetSituation === '主动项目'
    ? stats.situationProbabilityAmounts.active
    : stats.situationProbabilityAmounts.passive;
  return Number(bucket?.[stageProbabilityKey(probability)] || 0);
}

function stageSituationWeightedAmount(group, situation) {
  const stats = stageHeaderAmountStats(group);
  const targetSituation = String(situation || '').trim();
  if (targetSituation === '主动项目') return stats.activeWeighted;
  if (targetSituation === '被动项目') return stats.passiveWeighted;
  return 0;
}

function stageProbabilityAmount(group, probability) {
  const stats = stageHeaderAmountStats(group);
  return Number(stats.probabilityAmounts?.[stageProbabilityKey(probability)] || 0);
}

const statsData = computed(() => grouped.value
  .filter(group => group.stage !== '失败/放弃' && !systemOpportunityStages.has(group.stage))
  .map(group => ({ stage: group.stage, ...stageHeaderAmountStats(group) })));

const selectedStats = computed(() => statsData.value.filter(item => selectedStatsStages.value.has(item.stage)));
const selectedSituationStats = computed(() => selectedStats.value.filter(item => splitStageHeaderAmountStages.has(item.stage)));
const totalOurAmount = computed(() => selectedStats.value.reduce((sum, item) => sum + item.totalOurAmount, 0));
const totalActiveOurAmount = computed(() => selectedSituationStats.value.reduce((sum, item) => sum + item.activeOurAmount, 0));
const totalPassiveOurAmount = computed(() => selectedSituationStats.value.reduce((sum, item) => sum + item.passiveOurAmount, 0));
const convertedBoardStatsData = computed(() => convertedBoardGrouped.value
  .filter(group => group.stage !== '失败/放弃' && !systemOpportunityStages.has(group.stage))
  .map(group => ({ stage: group.stage, ...group.amountStats })));
const convertedBoardSelectedStats = computed(() => convertedBoardStatsData.value.filter(item => convertedBoardSelectedStatsStages.value.has(item.stage)));
const convertedBoardTotalOurAmount = computed(() => convertedBoardSelectedStats.value.reduce((sum, item) => sum + item.totalOurAmount, 0));
const convertedBoardSituationStats = computed(() => convertedBoardSelectedStats.value.filter(item => splitStageHeaderAmountStages.has(item.stage)));
const convertedBoardTotalActiveOurAmount = computed(() => convertedBoardSituationStats.value.reduce((sum, item) => sum + item.activeOurAmount, 0));
const convertedBoardTotalPassiveOurAmount = computed(() => convertedBoardSituationStats.value.reduce((sum, item) => sum + item.passiveOurAmount, 0));
const activeFilterCount = computed(() => [
  yearFilter.value && yearFilter.value !== currentYear,
  provinceFilter.value,
  deptFilter.value,
  ownerFilter.value,
  orderTypeFilter.value,
  solutionStatusFilter.value.length,
].filter(Boolean).length + activeAnomalyNoteFilterCount.value);
const convertedBoardActiveFilterCount = computed(() => [
  convertedBoardYearFilter.value && convertedBoardYearFilter.value !== currentYear,
  convertedBoardProvinceFilter.value,
  convertedBoardDeptFilter.value,
  convertedBoardOwnerFilter.value,
  convertedBoardOrderTypeFilter.value,
].filter(Boolean).length);

watch(oppListFilters, () => {
  oppListPage.value = 1;
});

watch(deptFilter, deptName => {
  if (ownerFilter.value && !ownerMatchesDepartment(ownerFilter.value, deptName)) {
    ownerFilter.value = '';
  }
});

watch(convertedBoardDeptFilter, deptName => {
  if (convertedBoardOwnerFilter.value && !ownerMatchesDepartment(convertedBoardOwnerFilter.value, deptName)) {
    convertedBoardOwnerFilter.value = '';
  }
});

watch(() => oppListFilters.dept, deptName => {
  if (oppListFilters.owner && !ownerMatchesDepartment(oppListFilters.owner, deptName)) {
    oppListFilters.owner = '';
  }
  if (oppListFilters.businessUserId && !oppListOptions.value.businessUserId.some(option => option.value === oppListFilters.businessUserId)) {
    oppListFilters.businessUserId = '';
  }
});

watch(() => oppListFilters.owner, () => {
  if (oppListFilters.businessUserId && !oppListOptions.value.businessUserId.some(option => option.value === oppListFilters.businessUserId)) {
    oppListFilters.businessUserId = '';
  }
});

watch(() => [
  filterStarred.value,
  search.value,
  yearFilter.value,
  provinceFilter.value,
  deptFilter.value,
  ownerFilter.value,
  orderTypeFilter.value,
  solutionStatusFilter.value.join(','),
  JSON.stringify(anomalyNoteFilters.value),
  hasMallFilters.value ? mallOpportunityAmounts.value : null,
  opportunityRows.value.length,
], () => {
  resetStageRenderLimits();
});

watch(() => [
  convertedBoardFilterStarred.value,
  convertedBoardSearch.value,
  convertedBoardYearFilter.value,
  convertedBoardProvinceFilter.value,
  convertedBoardDeptFilter.value,
  convertedBoardOwnerFilter.value,
  convertedBoardOrderTypeFilter.value,
  convertedBoardRows.value.length,
], () => {
  resetConvertedBoardStageRenderLimits();
});

watch(() => draft.value?.owner, owner => {
  if (!draft.value) return;
  if (!crmEmployees.value.length) return;
  const departments = employeeDepartmentsByName(owner);
  updateDraft('dept', departments.map(department => department.name).filter(Boolean).join(' / '));
});

watch(() => [
  oppEditFilterSearch.owner,
  oppEditFilterSearch.dept,
  oppEditFilterSearch.probability,
  oppEditFilterSearch.projectSituation,
  oppEditFilterSearch.bidControlLevel,
  oppEditFilterSearch.bidScoreLevel,
  oppEditFilterSearch.orderType,
], () => {
  Object.keys(oppEditFilterActiveIndex).forEach(key => {
    oppEditFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(() => [
  filteredOppEditOptions('owner').length,
  filteredOppEditOptions('dept').length,
  filteredOppEditOptions('probability').length,
  filteredOppEditOptions('projectSituation').length,
  filteredOppEditOptions('bidControlLevel').length,
  filteredOppEditOptions('bidScoreLevel').length,
  filteredOppEditOptions('orderType').length,
], () => {
  Object.keys(oppEditFilterActiveIndex).forEach(key => clampOppEditActiveIndex(key));
});

watch(oppParticipantSearch, () => {
  oppParticipantActiveIndex.value = 0;
  resetKeyboardMenuScroll();
});

watch(oppParticipantSuggestions, () => clampOppParticipantActiveIndex());

watch(crmEmployees, () => {
  if (!isNew.value || !draft.value || draft.value.owner) return;
  const currentEmployee = findCurrentEmployee();
  if (!currentEmployee) return;
  updateDraft('owner', currentEmployee.name);
  updateDraft('dept', filterDepartmentsByCrmScope(currentEmployee.departments || [{ id: currentEmployee.group, name: currentEmployee.group }])[0]?.name || '');
});

function toggleStatsStage(stage) {
  const next = new Set(selectedStatsStages.value);
  if (next.has(stage)) next.delete(stage);
  else next.add(stage);
  selectedStatsStages.value = next;
}

function toggleConvertedBoardStatsStage(stage) {
  const next = new Set(convertedBoardSelectedStatsStages.value);
  if (next.has(stage)) next.delete(stage);
  else next.add(stage);
  convertedBoardSelectedStatsStages.value = next;
}

function clearFilters() {
  yearFilter.value = currentYear;
  provinceFilter.value = '';
  deptFilter.value = '';
  ownerFilter.value = '';
  orderTypeFilter.value = '';
  solutionStatusFilter.value = [];
  anomalyNoteFilters.value = {};
  viewFilterOpen.value = '';
  Object.keys(viewFilterSearch).forEach(key => {
    viewFilterSearch[key] = '';
    viewFilterActiveIndex[key] = 0;
  });
}

function clearConvertedBoardFilters() {
  convertedBoardYearFilter.value = currentYear;
  convertedBoardProvinceFilter.value = '';
  convertedBoardDeptFilter.value = '';
  convertedBoardOwnerFilter.value = '';
  convertedBoardOrderTypeFilter.value = '';
  convertedBoardFilterOpen.value = '';
  Object.keys(convertedBoardFilterSearch).forEach(key => {
    convertedBoardFilterSearch[key] = '';
    convertedBoardFilterActiveIndex[key] = 0;
  });
}

function filterLabel(value, options, placeholder = '', key = '') {
  if (!value) return placeholder;
  if (key === 'owner') return employeeOptionLabel(value);
  return options.find(option => option.value === value)?.label || value;
}

function viewFilterButtonClass(key, value) {
  return { 'is-active': Boolean(value), 'is-open': viewFilterOpen.value === key };
}

function convertedBoardFilterButtonClass(key, value) {
  return { 'is-active': Boolean(value), 'is-open': convertedBoardFilterOpen.value === key };
}

function clearViewFilter(key) {
  if (key === 'year') yearFilter.value = '';
  if (key === 'province') provinceFilter.value = '';
  if (key === 'dept') deptFilter.value = '';
  if (key === 'owner') ownerFilter.value = '';
  if (key === 'orderType') orderTypeFilter.value = '';
  if (key in viewFilterSearch) viewFilterSearch[key] = '';
  if (key in viewFilterActiveIndex) viewFilterActiveIndex[key] = 0;
  viewFilterOpen.value = '';
}

function clearConvertedBoardFilter(key) {
  if (key === 'year') convertedBoardYearFilter.value = '';
  if (key === 'province') convertedBoardProvinceFilter.value = '';
  if (key === 'dept') convertedBoardDeptFilter.value = '';
  if (key === 'owner') convertedBoardOwnerFilter.value = '';
  if (key === 'orderType') convertedBoardOrderTypeFilter.value = '';
  if (key in convertedBoardFilterSearch) convertedBoardFilterSearch[key] = '';
  if (key in convertedBoardFilterActiveIndex) convertedBoardFilterActiveIndex[key] = 0;
  convertedBoardFilterOpen.value = '';
}

function setViewFilter(key, value) {
  if (key === 'year') yearFilter.value = value;
  if (key === 'province') provinceFilter.value = value;
  if (key === 'dept') deptFilter.value = value;
  if (key === 'owner') ownerFilter.value = value;
  if (key === 'orderType') orderTypeFilter.value = value;
  if (key in viewFilterSearch) viewFilterSearch[key] = '';
  if (key in viewFilterActiveIndex) viewFilterActiveIndex[key] = 0;
  viewFilterOpen.value = '';
}

function setConvertedBoardFilter(key, value) {
  if (key === 'year') convertedBoardYearFilter.value = value;
  if (key === 'province') convertedBoardProvinceFilter.value = value;
  if (key === 'dept') convertedBoardDeptFilter.value = value;
  if (key === 'owner') convertedBoardOwnerFilter.value = value;
  if (key === 'orderType') convertedBoardOrderTypeFilter.value = value;
  if (key in convertedBoardFilterSearch) convertedBoardFilterSearch[key] = '';
  if (key in convertedBoardFilterActiveIndex) convertedBoardFilterActiveIndex[key] = 0;
  convertedBoardFilterOpen.value = '';
}

function toggleViewFilter(key) {
  const nextOpen = viewFilterOpen.value === key ? '' : key;
  viewFilterOpen.value = nextOpen;
  if (nextOpen === key) ensureCrmMetadataForFilter(key);
  if (nextOpen !== key || !(key in viewFilterActiveIndex)) return;
  viewFilterSearch[key] = '';
  viewFilterActiveIndex[key] = 0;
  nextTick(() => {
    const inputMap = {
      province: viewProvinceSearchInput.value,
      owner: viewOwnerSearchInput.value,
    };
    const input = inputMap[key] || document.querySelector(`[data-view-filter-key="${key}"] .crm-filter-search`);
    input?.focus?.();
    input?.select?.();
  });
}

function toggleConvertedBoardFilter(key) {
  const nextOpen = convertedBoardFilterOpen.value === key ? '' : key;
  convertedBoardFilterOpen.value = nextOpen;
  if (nextOpen === key) ensureCrmMetadataForFilter(key);
  if (nextOpen !== key || !(key in convertedBoardFilterActiveIndex)) return;
  convertedBoardFilterSearch[key] = '';
  convertedBoardFilterActiveIndex[key] = 0;
  nextTick(() => {
    const input = document.querySelector(`[data-converted-board-filter-key="${key}"] .crm-filter-search`);
    input?.focus?.();
    input?.select?.();
  });
}

function viewSearchOptions(key) {
  if (key === 'year') return filteredViewYearOptions.value;
  if (key === 'province') return filteredViewProvinceOptions.value;
  if (key === 'dept') return filteredViewDeptOptions.value;
  if (key === 'owner') return filteredViewOwnerOptions.value;
  if (key === 'orderType') return filteredViewOrderTypeOptions.value;
  return [];
}

function convertedBoardSearchOptions(key) {
  if (key === 'year') return filteredConvertedBoardYearOptions.value;
  if (key === 'province') return filteredConvertedBoardProvinceOptions.value;
  if (key === 'dept') return filteredConvertedBoardDeptOptions.value;
  if (key === 'owner') return filteredConvertedBoardOwnerOptions.value;
  if (key === 'orderType') return filteredConvertedBoardOrderTypeOptions.value;
  return [];
}

function clampViewFilterActiveIndex(key) {
  const options = viewSearchOptions(key);
  viewFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(viewFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function clampConvertedBoardFilterActiveIndex(key) {
  const options = convertedBoardSearchOptions(key);
  convertedBoardFilterActiveIndex[key] = options.length
    ? Math.min(Math.max(convertedBoardFilterActiveIndex[key] || 0, 0), options.length - 1)
    : 0;
}

function onViewFilterSearchKeydown(event, key) {
  const options = viewSearchOptions(key);
  clampViewFilterActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    viewFilterActiveIndex[key] = Math.min((viewFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, viewFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    viewFilterActiveIndex[key] = Math.max((viewFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, viewFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    const option = options[viewFilterActiveIndex[key] || 0];
    if (option) setViewFilter(key, option.value);
  } else if (event.key === 'Escape') {
    viewFilterOpen.value = '';
  }
}

function onConvertedBoardFilterSearchKeydown(event, key) {
  const options = convertedBoardSearchOptions(key);
  clampConvertedBoardFilterActiveIndex(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    convertedBoardFilterActiveIndex[key] = Math.min((convertedBoardFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, convertedBoardFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    convertedBoardFilterActiveIndex[key] = Math.max((convertedBoardFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, convertedBoardFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    const option = options[convertedBoardFilterActiveIndex[key] || 0];
    if (option) setConvertedBoardFilter(key, option.value);
  } else if (event.key === 'Escape') {
    convertedBoardFilterOpen.value = '';
  }
}

function resetOppListFilters() {
  Object.keys(oppListFilters).forEach(key => {
    oppListFilters[key] = key === 'stage' || key === 'month' ? [] : '';
  });
  Object.keys(oppFilterSearch).forEach(key => {
    oppFilterSearch[key] = '';
  });
  oppFilterOpen.value = '';
  oppListPage.value = 1;
}

function toggleOppFilter(key) {
  if (key === 'month' && !oppListFilters.year) return;
  const nextOpen = oppFilterOpen.value === key ? '' : key;
  oppFilterOpen.value = nextOpen;
  if (nextOpen === key) ensureCrmMetadataForFilter(key);
  oppFilterActiveIndex[key] = 0;
  if (!oppFilterSearch[key]) oppFilterSearch[key] = '';
  if (nextOpen === key) {
    oppFilterSearch[key] = '';
    nextTick(() => {
      const input = document.querySelector(`[data-opp-filter-key="${key}"] .crm-filter-search`);
      input?.focus?.();
      input?.select?.();
    });
  }
}

function clearOppFilter(key) {
  oppListFilters[key] = key === 'stage' || key === 'month' ? [] : '';
  if (key === 'year') {
    oppListFilters.month = [];
  }
  oppFilterSearch[key] = '';
  oppFilterActiveIndex[key] = 0;
  oppFilterOpen.value = '';
}

function filteredOppFilterOptions(key) {
  const term = String(oppFilterSearch[key] || '').trim().toLowerCase();
  const options = oppListOptions.value[key] || [];
  if (!term) return options;
  if (key === 'owner' || key === 'businessUserId') return filterEmployeeOptions(options, term, [...crmEmployees.value, ...opportunityFilterEmployees.value]);
  return options.filter(option => String(option.label).toLowerCase().includes(term));
}

function selectOppFilter(key, option) {
  if (!option) return;
  oppListFilters[key] = option.value;
  oppFilterOpen.value = '';
  oppFilterSearch[key] = '';
  oppFilterActiveIndex[key] = 0;
}

function oppFilterDisplay(key, placeholder = '') {
  if (key === 'stage') return oppListStageFilterLabel() || placeholder;
  if (key === 'month') return oppListMonthFilterLabel() || placeholder;
  const value = oppListFilters[key];
  if (!value) return placeholder;
  return oppListOptions.value[key]?.find(option => option.value === value)?.label || value;
}

function onOppFilterKeydown(event, key) {
  const options = filteredOppFilterOptions(key);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    oppFilterActiveIndex[key] = Math.min((oppFilterActiveIndex[key] || 0) + 1, Math.max(0, options.length - 1));
    keepKeyboardHighlightVisible(event, oppFilterActiveIndex[key]);
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    oppFilterActiveIndex[key] = Math.max((oppFilterActiveIndex[key] || 0) - 1, 0);
    keepKeyboardHighlightVisible(event, oppFilterActiveIndex[key]);
  } else if (event.key === 'Enter') {
    event.preventDefault();
    selectOppFilter(key, options[oppFilterActiveIndex[key] || 0]);
  } else if (event.key === 'Escape') {
    oppFilterOpen.value = '';
  }
}

function oppFilterButtonClass(key) {
  return {
    'is-active': key === 'stage'
      ? Boolean(oppListStageValues().length)
      : key === 'month'
        ? Boolean(oppListMonthValues().length)
        : Boolean(oppListFilters[key]),
    'is-open': oppFilterOpen.value === key,
  };
}

function openOppListRow(event, row) {
  if (shouldIgnoreOpportunityOpen(event)) return;
  const container = event.currentTarget.closest('.crm-opp-list-scroll');
  if (container?.dataset.dragged === 'true' || oppListDragged.value) {
    if (container) container.dataset.dragged = 'false';
    oppListDragged.value = false;
    return;
  }
  openOpportunity(row.opp);
}

function openOpportunity(opp) {
  prepareOpportunityDrawerOpen();
  seedOpportunityChildren(opp.id);
  selectedOpp.value = opp;
  isEditing.value = false;
  draft.value = null;
  isNew.value = false;
  deleteConfirmOpen.value = false;
  closeConfirmOpen.value = false;
  opportunityEditSnapshot.value = null;
  selectedLecaiLead.value = null;
  if (opp.isDetailLite) {
    hydrateOpportunityDetailsIfNeeded(opp);
  } else {
    openDrawerDetailsSoon();
    scheduleOppContactsLoad(getEffective(opp).customerId, getEffective(opp).keyPerson);
  }
  if (isProcurementOpportunity(opp)) {
    loadProcurementAnnouncement(procurementData(opp).announcementId || opp.id)
      .then(item => {
        if (!item?.id || selectedOpp.value?.id !== opp.id) return;
        selectedOpp.value = item;
        drawerDetailsReady.value = true;
        nextTick(hydrateContractInfoImages);
      })
      .catch(() => {});
  } else if (isLecaiOpportunity(opp) && String(opp.lecaiAnnouncementId || '').trim()) {
    loadProcurementAnnouncement(opp.lecaiAnnouncementId)
      .then(item => {
        if (!item?.id || selectedOpp.value?.id !== opp.id) return;
        selectedLecaiLead.value = item;
      })
      .catch(() => {});
  }
}

function openOpportunityFromCard(event, opp) {
  if (shouldIgnoreOpportunityOpen(event)) return;
  openOpportunity(opp);
}

function stopOpportunityCardAction(event) {
  event?.stopPropagation?.();
}

function resetMallSolutionProductsState() {
  mallSolutionProductsRequestSequence += 1;
  mallSolutionProductsState.opportunityId = '';
  mallSolutionProductsState.loading = false;
  mallSolutionProductsState.error = '';
  mallSolutionProductsState.payload = null;
}

async function loadSelectedMallSolutionProducts({ force = false } = {}) {
  const opportunityId = String(selectedOpp.value?.id || '').trim();
  if (!opportunityId || !isPersistedOpportunityId(opportunityId) || selectedIsProcurement.value) return;
  if (
    !force
    && mallSolutionProductsState.opportunityId === opportunityId
    && (mallSolutionProductsState.loading || mallSolutionProductsState.payload)
  ) return;

  const requestSequence = ++mallSolutionProductsRequestSequence;
  mallSolutionProductsState.opportunityId = opportunityId;
  mallSolutionProductsState.loading = true;
  mallSolutionProductsState.error = '';
  mallSolutionProductsState.payload = null;
  try {
    const payload = await loadOpportunitySolutionProducts(opportunityId);
    if (requestSequence !== mallSolutionProductsRequestSequence || String(selectedOpp.value?.id || '') !== opportunityId) return;
    mallSolutionProductsState.payload = payload && typeof payload === 'object' ? payload : {};
  } catch (error) {
    if (requestSequence !== mallSolutionProductsRequestSequence || String(selectedOpp.value?.id || '') !== opportunityId) return;
    mallSolutionProductsState.error = error?.message || '商城方案产品加载失败';
  } finally {
    if (requestSequence === mallSolutionProductsRequestSequence) mallSolutionProductsState.loading = false;
  }
}

function selectOpportunityDetailTab(tab) {
  const nextTab = tab === 'solution-products' ? tab : 'project';
  opportunityDetailTab.value = nextTab;
  if (nextTab === 'solution-products') loadSelectedMallSolutionProducts();
}

function mallSolutionProductSnapshot(row) {
  return row?.snapshot && typeof row.snapshot === 'object' ? row.snapshot : {};
}

function mallSolutionProductName(row) {
  const snapshot = mallSolutionProductSnapshot(row);
  return String(row?.productName || row?.label || snapshot.name || '').trim() || '-';
}

function mallSolutionProductSku(row) {
  const snapshot = mallSolutionProductSnapshot(row);
  return String(row?.kingdeeCode || snapshot.sku || snapshot.code || '').trim();
}

function mallSolutionProductBrandModel(row) {
  const snapshot = mallSolutionProductSnapshot(row);
  const brand = String(row?.brand || snapshot.brand || '').trim();
  const model = String(row?.productModel || row?.model || snapshot.model || '').trim();
  return [brand, model].filter(Boolean).join(' / ') || '-';
}

function mallSolutionProductUnit(row) {
  const snapshot = mallSolutionProductSnapshot(row);
  return String(row?.unit || row?.quantityUnit || snapshot.unit || '').trim() || '-';
}

function mallSolutionProductSubtotal(row) {
  return Number(row?.lineAmount || 0);
}

function mallSolutionProjectUrl(value) {
  const rawUrl = String(value || '').trim();
  if (!rawUrl) throw new Error('商城未返回方案地址');
  const url = new URL(rawUrl, window.location.origin);
  if (url.origin !== window.location.origin
    || !['http:', 'https:'].includes(url.protocol)
    || url.pathname !== '/maijie-mall/'
    || !/^#\/opportunity\/[^/?#]+\/solution(?:\/[^/?#]+)?(?:\?.*)?$/.test(url.hash)) {
    throw new Error('商城返回的方案地址无效');
  }
  return url.href;
}

let mallNavigationRequestId = 0;
async function openMallSolutionInWorkspace(value) {
  const url = mallSolutionProjectUrl(value);
  if (window.frameElement?.hasAttribute('data-portal-embed')) {
    const requestId = `crm-mall-${++mallNavigationRequestId}`;
    await new Promise((resolve, reject) => {
      const timer = window.setTimeout(() => {
        window.removeEventListener('message', onResult);
        reject(new Error('门户未响应，商城方案未打开，请刷新首页后重试'));
      }, 10000);
      function onReply(ok, message = '') {
        window.clearTimeout(timer);
        window.removeEventListener('message', onResult);
        if (ok) resolve();
        else reject(new Error(message || '无法打开商城方案'));
      }
      function onResult(event) {
        if (event.source !== window.parent || event.origin !== window.location.origin
          || event.data?.type !== 'mj.portal.app.open.result' || event.data?.requestId !== requestId) return;
        onReply(event.data.ok, event.data.message);
      }
      window.addEventListener('message', onResult);
      let handled = false;
      try {
        handled = !window.frameElement.dispatchEvent(new CustomEvent('mj.portal.app.open', {
          bubbles: true,
          cancelable: true,
          detail: { appId: 'maijie-mall', url, reply: onReply },
        }));
      } catch {
        // Older Portal shells still accept the message channel.
      }
      if (!handled) {
        window.parent.postMessage({ type: 'mj.portal.app.open', appId: 'maijie-mall', url, requestId }, window.location.origin);
      }
    });
    return;
  }
  window.location.assign(url);
}

async function openLoadedMallSolution(event) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  try {
    mallSolutionProductsState.error = '';
    await openMallSolutionInWorkspace(mallSolutionProductsState.payload?.projectDetailUrl);
  } catch (error) {
    mallSolutionProductsState.error = error?.message || '打开商城方案失败';
  }
}

async function openMallOpportunitySolution(event, opp) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  const opportunityId = String(opp?.id || '').trim();
  if (!opportunityId || !isPersistedOpportunityId(opportunityId) || isProcurementOpportunity(opp)) return;
  if (mallSolutionOpeningIds.has(opportunityId)) return;

  crmError.value = '';
  mallSolutionOpeningIds.add(opportunityId);
  try {
    let url = mallSolutionEntryUrls[opportunityId] || opportunityMallMetrics(opp)?.projectDetailUrl;
    if (!url && !isMallSolutionUnavailable(opp)) {
      const solutionPayload = await loadOpportunitySolutionProducts(opportunityId);
      url = solutionPayload?.projectDetailUrl;
    }
    if (url) url = mallSolutionProjectUrl(url);
    if (!url || /\/solution\/?$/.test(new URL(url).hash)) {
      const entry = await openOrCreateMallSolution(opportunityId);
      url = entry?.projectDetailUrl;
    }
    if (!url) throw new Error('商城方案创建失败，请重试');
    mallSolutionEntryUrls[opportunityId] = mallSolutionProjectUrl(url);
    if (!crmComponentUnmounted) await openMallSolutionInWorkspace(url);
  } catch (error) {
    crmError.value = error?.message || '打开商城方案失败';
  } finally {
    mallSolutionOpeningIds.delete(opportunityId);
  }
}

function isMallSolutionUnavailable(opp) {
  return mallOpportunityAmountsLoaded.value && !mallSolutionEntryUrls[String(opp?.id)] && !opportunityMallMetrics(opp);
}

function oppListDragStart(event) {
  if (event.target?.closest?.('button,input,textarea,select,.crm-filter-menu')) return;
  tableDragStart(event);
  oppListDragged.value = false;
}

function oppListDragMove(event) {
  tableDragMove(event);
  if (event.currentTarget.dataset.dragged === 'true') oppListDragged.value = true;
}

function oppListDragEnd(event) {
  tableDragEnd(event);
  if (event.currentTarget.dataset.dragged === 'true') {
    window.setTimeout(() => {
      event.currentTarget.dataset.dragged = 'false';
      oppListDragged.value = false;
    }, 80);
  }
}

function formatInteger(num) {
  return Math.round(num || 0).toLocaleString();
}

function formatProductMoney(value) {
  return `¥${Number(value || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function hasProductMoney(value) {
  if (value === null || value === undefined || String(value).trim() === '') return false;
  return Number.isFinite(Number(String(value).replace(/,/g, '').trim()));
}

function rowNumbers(total, page) {
  if (total <= 7) return Array.from({ length: total }, (_, index) => index + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, '...', total];
  if (page >= total - 3) return [1, '...', total - 4, total - 3, total - 2, total - 1, total];
  return [1, '...', page - 1, page, page + 1, '...', total];
}

function resetStageRenderLimits() {
  stageOrder.forEach(stage => {
    stageWindowStarts[stage] = 0;
    stageWindowSizes[stage] = STAGE_WINDOW_INITIAL_SIZE;
  });
}

function resetConvertedBoardStageRenderLimits() {
  stageOrder.forEach(stage => {
    convertedBoardStageWindowStarts[stage] = 0;
    convertedBoardStageWindowSizes[stage] = STAGE_WINDOW_INITIAL_SIZE;
  });
}

function setStageListRef(stage, el) {
  if (el) stageListRefs[stage] = el;
  else delete stageListRefs[stage];
}

function setConvertedBoardStageListRef(stage, el) {
  if (el) convertedBoardStageListRefs[stage] = el;
  else delete convertedBoardStageListRefs[stage];
}

function stageWindowSize(stage) {
  return Math.min(stageWindowSizes[stage] || STAGE_WINDOW_INITIAL_SIZE, STAGE_WINDOW_MAX_SIZE);
}

function convertedBoardStageWindowSize(stage) {
  return Math.min(convertedBoardStageWindowSizes[stage] || STAGE_WINDOW_INITIAL_SIZE, STAGE_WINDOW_MAX_SIZE);
}

function setStageWindowSize(stage, size) {
  stageWindowSizes[stage] = Math.min(Math.max(size, STAGE_WINDOW_INITIAL_SIZE), STAGE_WINDOW_MAX_SIZE);
}

function setConvertedBoardStageWindowSize(stage, size) {
  convertedBoardStageWindowSizes[stage] = Math.min(Math.max(size, STAGE_WINDOW_INITIAL_SIZE), STAGE_WINDOW_MAX_SIZE);
}

function shiftStageWindow(stage, total, direction) {
  const current = stageWindowStarts[stage] || 0;
  const size = stageWindowSize(stage);
  const maxStart = Math.max(0, total - size);
  const next = direction > 0
    ? Math.min(maxStart, current + STAGE_WINDOW_STEP)
    : Math.max(0, current - STAGE_WINDOW_STEP);
  if (next === current) return;
  stageWindowStarts[stage] = next;
}

function shiftConvertedBoardStageWindow(stage, total, direction) {
  const current = convertedBoardStageWindowStarts[stage] || 0;
  const size = convertedBoardStageWindowSize(stage);
  const maxStart = Math.max(0, total - size);
  const next = direction > 0
    ? Math.min(maxStart, current + STAGE_WINDOW_STEP)
    : Math.max(0, current - STAGE_WINDOW_STEP);
  if (next === current) return;
  convertedBoardStageWindowStarts[stage] = next;
}

function maybeShiftStageWindowByIndex(stage, reachedCount, total) {
  const start = stageWindowStarts[stage] || 0;
  const localCount = reachedCount - start;
  const size = stageWindowSize(stage);
  if (start === 0 && size < 60 && reachedCount >= STAGE_WINDOW_EXPAND_FIRST_THRESHOLD) {
    setStageWindowSize(stage, 60);
    return;
  }
  if (start === 0 && stageWindowSize(stage) < STAGE_WINDOW_MAX_SIZE && reachedCount >= STAGE_WINDOW_EXPAND_SECOND_THRESHOLD) {
    setStageWindowSize(stage, STAGE_WINDOW_MAX_SIZE);
    return;
  }
  if (stageWindowSize(stage) >= STAGE_WINDOW_MAX_SIZE && localCount >= STAGE_WINDOW_FORWARD_THRESHOLD) {
    shiftStageWindow(stage, total, 1);
  } else if (start > 0 && localCount <= STAGE_WINDOW_BACK_THRESHOLD) {
    shiftStageWindow(stage, total, -1);
  }
}

function maybeShiftConvertedBoardStageWindowByIndex(stage, reachedCount, total) {
  const start = convertedBoardStageWindowStarts[stage] || 0;
  const localCount = reachedCount - start;
  const size = convertedBoardStageWindowSize(stage);
  if (start === 0 && size < 60 && reachedCount >= STAGE_WINDOW_EXPAND_FIRST_THRESHOLD) {
    setConvertedBoardStageWindowSize(stage, 60);
    return;
  }
  if (start === 0 && convertedBoardStageWindowSize(stage) < STAGE_WINDOW_MAX_SIZE && reachedCount >= STAGE_WINDOW_EXPAND_SECOND_THRESHOLD) {
    setConvertedBoardStageWindowSize(stage, STAGE_WINDOW_MAX_SIZE);
    return;
  }
  if (convertedBoardStageWindowSize(stage) >= STAGE_WINDOW_MAX_SIZE && localCount >= STAGE_WINDOW_FORWARD_THRESHOLD) {
    shiftConvertedBoardStageWindow(stage, total, 1);
  } else if (start > 0 && localCount <= STAGE_WINDOW_BACK_THRESHOLD) {
    shiftConvertedBoardStageWindow(stage, total, -1);
  }
}

function handleStageListScroll(event, stage, total) {
  const el = event.currentTarget;
  if (!el) return;
  const estimatedHeight = stageCardEstimatedHeight(stage);
  const firstVisibleCount = Math.max(1, Math.min(total, Math.floor(el.scrollTop / estimatedHeight) + 1));
  const lastVisibleCount = Math.max(firstVisibleCount, Math.min(total, Math.ceil((el.scrollTop + el.clientHeight) / estimatedHeight)));
  maybeShiftStageWindowByIndex(stage, lastVisibleCount, total);
  const current = stageWindowStarts[stage] || 0;
  if (current > 0 && firstVisibleCount - current <= STAGE_WINDOW_BACK_THRESHOLD) {
    shiftStageWindow(stage, total, -1);
  }
  if (isProcurementStage(stage)) {
    const state = procurementPoolState[stage] || {};
    const loaded = Number(state.loaded || total);
    const knownTotal = Number(state.total || 0);
    if ((!knownTotal || loaded < knownTotal) && loaded - lastVisibleCount <= STAGE_WINDOW_STEP) {
      loadMoreProcurementPool(stage);
    }
  }
}

function handleConvertedBoardStageListScroll(event, stage, total) {
  const el = event.currentTarget;
  if (!el) return;
  const firstVisibleCount = Math.max(1, Math.min(total, Math.floor(el.scrollTop / STAGE_CARD_ESTIMATED_HEIGHT) + 1));
  const lastVisibleCount = Math.max(firstVisibleCount, Math.min(total, Math.ceil((el.scrollTop + el.clientHeight) / STAGE_CARD_ESTIMATED_HEIGHT)));
  maybeShiftConvertedBoardStageWindowByIndex(stage, lastVisibleCount, total);
  const current = convertedBoardStageWindowStarts[stage] || 0;
  if (current > 0 && firstVisibleCount - current <= STAGE_WINDOW_BACK_THRESHOLD) {
    shiftConvertedBoardStageWindow(stage, total, -1);
  }
}

function isRecent(opp) {
  const time = opportunityTimestamp(opp);
  return Number.isFinite(time) && Date.now() - time <= 7 * 24 * 60 * 60 * 1000;
}

function projectSituationBadge(opp) {
  const value = String(getEffective(opp).projectSituation || '').trim();
  if (value === '主动项目') {
    return {
      label: '主动',
      class: 'border-blue-600 bg-blue-600 text-white shadow-sm',
    };
  }
  if (value === '被动项目') {
    return {
      label: '被动',
      class: 'border-slate-200 bg-slate-50 text-slate-500',
    };
  }
  return {
    label: '-',
    class: 'border-slate-200 bg-slate-50 text-slate-400',
  };
}

function shouldShowProjectSituationBoardBadge(stage, opp) {
  const value = String(stage || effStage(opp) || '').trim();
  return opportunityBidInfoStages.has(value);
}

function orderTypeBadge(opp) {
  const value = String(getEffective(opp).orderType || '').trim();
  if (value === '项目销售') {
    return {
      label: value,
      class: 'border-orange-100 bg-orange-50 text-orange-600',
    };
  }
  if (value === '产品销售') {
    return {
      label: value,
      class: 'border-blue-100 bg-blue-50 text-blue-600',
    };
  }
  return {
    label: value || '-',
    class: 'border-slate-200 bg-slate-50 text-slate-400',
  };
}

function createOpportunityBoardCardConfig(stage, overrides = {}) {
  const copyList = key => (
    Array.isArray(overrides[key])
      ? [...overrides[key]]
      : [...opportunityBoardCardDefaultConfig[key]]
  );
  return {
    key: opportunityBoardCardStageKeys[stage] || 'default',
    amountRows: copyList('amountRows'),
    detailRows: copyList('detailRows'),
    footerLeft: copyList('footerLeft'),
    footerBadges: copyList('footerBadges'),
  };
}

function opportunityBoardCardConfig(stage) {
  return opportunityBoardCardConfigByStage[stage] || {
    key: 'default',
    amountRows: [...opportunityBoardCardDefaultConfig.amountRows],
    detailRows: [...opportunityBoardCardDefaultConfig.detailRows],
    footerLeft: [...opportunityBoardCardDefaultConfig.footerLeft],
    footerBadges: [...opportunityBoardCardDefaultConfig.footerBadges],
  };
}

function opportunityBoardCardStageKey(stage) {
  return opportunityBoardCardConfig(stage).key;
}

function isOpportunityBidOverdue(stage, opp) {
  if ((stage || effStage(opp)) !== '挂网投标') return false;
  const bidTime = opportunityBidTimeSortValue(opp);
  if (usesPhaseBoardCard(stage, opp)) return Number.isFinite(bidTime) && !(opp.hasWinRecord ?? hasContractInfoContent(opp.winRecord)) && todayDateOnlyTimestamp() >= bidTime;
  return Number.isFinite(bidTime) && todayDateOnlyTimestamp() > bidTime;
}

function usesPhaseBoardCard(stage, opp) {
  return canUseQuickCards.value && Boolean(opportunityStageCreateOptions[stage]) && !isProcurementOpportunity(opp);
}

function phaseBoardCardRows(stage, opp) {
  const item = getEffective(opp);
  const config = opportunityStageCreateOptions[stage];
  const date = stage === '挂网投标' ? item.bidTime : stage === '中标待签' ? item.contractDetails?.delivery?.date : item.projectTime;
  const dealers = getIntegrators(opp.id).map(row => row.name).filter(Boolean).join('、') || item.dealerCustomerName;
  const rows = [['终端用户', opportunityCustomerDisplayName(opp)]];
  if (stage === '在跟线索') rows.push(['线索来源', item.leadSource]);
  if (!config.lead) rows.push(['经销商', dealers]);
  if (stage === '中标待签') rows.push(['合同对象', item.contractDetails?.buyerBusinessInfo?.name || item.signingCustomerName]);
  rows.push(['商机填写人', opp.creatorName]);
  const winRecord = opp.winRecordText || stripHtmlText(item.winRecord);
  if (stage === '挂网投标' && winRecord) rows.push(['中标情况', winRecord]);
  const missing = [];
  const quotedAmount = mallOpportunityQuotationAmount(opportunityMallMetrics(opp));
  const amount = quotedAmount ?? Number(item.ourAmount);
  if (!item.name) missing.push('商机名称');
  if (!item.customerId) missing.push('终端用户');
  if (!(amount > 0)) missing.push('我方金额');
  if (!item.ownerUserId) missing.push('负责业务员');
  if (!config.date && !opp.projectTime) missing.push('预计项目时间');
  if (!config.lead && !item.orderType) missing.push('业务属性');
  if (config.total) {
    if (!(Number(item.totalAmount) > 0) || Number(item.totalAmount) < amount) missing.push('项目总金额');
    if (mallOpportunityAmountsLoaded.value && quotedAmount === null) missing.push('方案报价');
  }
  if (['标前准备', '挂网投标', '中标待签'].includes(stage) && !item.dealerCustomerId && !dealers) missing.push('经销商');
  if (stage === '挂网投标' && !item.bidTime) missing.push('投标日期');
  if (stage === '中标待签') {
    if (opp.boardOriginStage !== '中标待签') {
      if (!item.bidTime) missing.push('投标日期');
      if (!(opp.hasWinRecord ?? hasContractInfoContent(item.winRecord))) missing.push('中标情况');
    }
    if (!date) missing.push('交付时间');
    if (!item.signingCustomerId) missing.push('合同对象');
  }
  return { date: [config.date || '预计项目时间', date], details: rows, missing };
}

function phaseBidDateHistoryTitle(entries) {
  const count = entries.filter(entry => entry.delayNumber > 0).length;
  return count ? `第${count}次延期` : '投标日期变更记录';
}

function opportunityMallMetrics(opp) {
  return mallOpportunityAmounts.value.get(String(opp?.id || '')) || null;
}

function opportunityPricingAnomaly(opp) {
  if (isProcurementOpportunity(opp) || !mallOpportunityAmountsLoaded.value) return null;
  const metrics = opportunityMallMetrics(opp);
  if (metrics?.hasPricingAnomaly !== true) return null;
  return metrics.pricingAnomalyReasons.join(' · ');
}

function opportunityMallExpectedOrderTotal(opp) {
  const metrics = opportunityMallMetrics(opp);
  return metrics?.expectedOrderTotal ?? metrics?.salespersonQuoteTotal ?? null;
}

function phaseBoardHasQuotation(opp) {
  return mallOpportunityQuotationAmount(opportunityMallMetrics(opp)) !== null;
}

function isOpportunityBoardCardMissingMallAmount(stage, opp) {
  if (
    !isOpportunityBoardPage()
    || usesPhaseBoardCard(stage, opp)
    || isProcurementOpportunity(opp)
    || stage === '失败/放弃'
    || !manualStageSet.has(stage)
    || isOpportunityBidOverdue(stage, opp)
    || !mallOpportunityAmountsLoaded.value
  ) return false;
  const metrics = opportunityMallMetrics(opp);
  if (opportunityMallExpectedOrderTotal(opp) == null) return true;
  return opportunityMallBreakdownStages.has(stage) && metrics?.breakdownComplete !== true;
}

function opportunityBoardCardShellClass(stage, opp) {
  if (isProcurementOpportunity(opp)) {
    return stage === '采购结果池'
      ? 'border-emerald-100 bg-white shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-emerald-200 hover:shadow-[0_8px_20px_-8px_rgba(16,185,129,0.16)]'
      : 'border-slate-100 bg-white shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-slate-300 hover:shadow-[0_8px_20px_-8px_rgba(15,23,42,0.10)]';
  }
  if (isOpportunityBidOverdue(stage, opp)) {
    return 'border-red-300 bg-red-100/80 shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-red-400 hover:bg-red-100 hover:shadow-[0_8px_20px_-8px_rgba(248,113,113,0.2)]';
  }
  if (isOpportunityBoardCardMissingMallAmount(stage, opp)) {
    return 'border-neutral-300 bg-neutral-200 shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-neutral-400 hover:bg-neutral-200 hover:shadow-[0_8px_20px_-8px_rgba(0,0,0,0.1)]';
  }
  return isOpportunityFailed(opp)
    ? 'border-rose-100 bg-white shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-rose-200 hover:shadow-[0_8px_20px_-8px_rgba(0,0,0,0.1)]'
    : 'border-gray-100 bg-white shadow-[0_2px_8px_-4px_rgba(0,0,0,0.05)] hover:-translate-y-0.5 hover:border-blue-200 hover:shadow-[0_8px_20px_-8px_rgba(0,0,0,0.1)]';
}

function opportunityBoardCardAmountRow(key, opp, stage = '') {
  const effective = getEffective(opp);
  if (isProcurementOpportunity(opp)) {
    const procurement = procurementData(opp);
    const amount = procurementPrimaryAmount(procurement);
    if (key === 'procurementAmount') {
      return {
        key,
        label: procurementPrimaryAmountLabel(procurement),
        value: procurementAmountDisplay(amount),
        labelClass: 'text-[12px] font-medium text-gray-500',
        valueClass: stageStyles[effStage(opp)]?.text
          ? `font-mono text-[18px] font-extrabold tracking-tight ${stageStyles[effStage(opp)].text}`
          : 'font-mono text-[18px] font-extrabold tracking-tight text-slate-700',
      };
    }
    if (key === 'procurementType') {
      return {
        key,
        label: '公告类型',
        value: [procurement.firstAnnTypeName, procurement.secondAnnTypeName].filter(Boolean).join(' / ') || '-',
        rowClass: 'text-[12px]',
        labelClass: 'font-medium text-gray-400',
        valueClass: 'font-medium tracking-tight text-gray-700',
      };
    }
    return null;
  }
  if (key === 'ourAmount') {
    return {
      key,
      label: opportunityOurAmountLabel(stage),
      value: formatInteger(effective.ourAmount),
      labelClass: 'text-[12px] font-medium text-gray-500',
      valueClass: 'font-mono text-[18px] font-extrabold tracking-tight text-blue-600',
    };
  }
  if (key === 'mallAmount') {
    const amount = opportunityMallExpectedOrderTotal(opp);
    return {
      key,
      label: '商城金额',
      value: amount === null || amount === undefined
        ? '-'
        : amount.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
      labelClass: 'text-[12px] font-medium text-gray-500',
      valueClass: 'font-mono text-[18px] font-extrabold tracking-tight text-blue-600',
    };
  }
  if (key === 'totalAmount') {
    return {
      key,
      label: '项目总金额',
      value: formatInteger(effective.totalAmount),
      rowClass: 'text-[12px]',
      labelClass: 'font-medium text-gray-400',
      valueClass: 'font-mono font-medium tracking-tight text-gray-700',
    };
  }
  if (opportunityMallBreakdownAmountRows.includes(key)) {
    const metrics = opportunityMallMetrics(opp);
    const value = metrics?.[key] ?? null;
    const isPercentage = key === 'grossMarginRate';
    const isNegative = value !== null && Number(value) < 0;
    const labels = {
      expectedOrderTotal: '预订单总金额',
      ownProductAmount: '自有产品金额',
      cooperativeProductAmount: '合作产品金额',
      grossProfit: '毛利润',
      grossMarginRate: '毛利率',
    };
    const formattedValue = value === null
      ? '-'
      : isPercentage
        ? `${Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`
        : Number(value).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    let valueClass = 'font-mono text-[13px] font-bold text-slate-700 tabular-nums';
    if (key === 'expectedOrderTotal') {
      valueClass = 'font-mono text-[17px] font-extrabold text-blue-600 tabular-nums';
    } else if (key === 'grossProfit' || key === 'grossMarginRate') {
      valueClass = value === null
        ? 'font-mono text-[13px] font-bold text-slate-400 tabular-nums'
        : `font-mono text-[13px] font-bold tabular-nums ${isNegative ? 'text-red-600' : 'text-emerald-600'}`;
    }
    return {
      key,
      label: labels[key],
      value: formattedValue,
      rowClass: key === 'expectedOrderTotal' ? '' : 'text-[12px]',
      labelClass: key === 'expectedOrderTotal'
        ? 'text-[12px] font-medium text-gray-500'
        : 'font-medium text-gray-400',
      valueClass,
    };
  }
  return null;
}

function opportunityBoardCardAmountRows(stage, opp) {
  return opportunityBoardCardConfig(stage).amountRows
    .map(key => opportunityBoardCardAmountRow(key, opp, stage))
    .filter(Boolean);
}

function opportunityBoardCardDetailRow(key, opp) {
  const effective = getEffective(opp);
  if (isProcurementOpportunity(opp)) {
    const procurement = procurementData(opp);
    if (key === 'separator') {
      return { key, type: 'separator' };
    }
    const procurementRows = {
      procurementPurchaser: ['采购人', procurement.purchaserOrgName],
      procurementSupplier: ['供应商', procurement.bidSupplierOrgName],
      procurementReleasedTime: ['发布时间', procurement.releasedTime],
      procurementArea: ['省市区域', [procurement.provinceName, procurement.cityName].filter(Boolean).join('-')],
      procurementProjectCode: ['项目编号', procurement.projectCode],
      procurementProducts: ['正文', procurement.contentPreview],
    };
    if (procurementRows[key]) {
      const [label, value] = procurementRows[key];
      return {
        key,
        label,
        value: value || '-',
        scrollWidth: key === 'procurementProducts' ? '13rem' : '10rem',
      };
    }
    return null;
  }
  if (key === 'separator') {
    return {
      key,
      type: 'separator',
    };
  }
  if (key === 'projectTime') {
    return {
      key,
      label: '项目时间',
      value: effective.projectTime || '-',
      valueClass: 'rounded-md border border-gray-100/50 bg-gray-50/80 px-1.5 py-0.5 font-bold text-gray-800',
    };
  }
  if (key === 'customerName') {
    return {
      key,
      label: '终端用户',
      value: opportunityCustomerDisplayName(opp) || '-',
      scrollWidth: '10rem',
    };
  }
  if (key === 'signingCustomer') {
    return {
      key,
      label: '合同用户',
      value: opportunitySigningCustomerDisplayName(opp) || '-',
      scrollWidth: '10rem',
    };
  }
  if (key === 'bidTime') {
    return {
      key,
      label: '投标日期',
      value: effective.bidTime || '-',
      valueClass: 'rounded-md border border-lime-100 bg-lime-50/80 px-1.5 py-0.5 font-bold text-lime-700',
    };
  }
  if (key === 'customerArea') {
    return {
      key,
      label: '终端用户省市区域',
      value: customerDisplayAddress(getEffectiveCustomer(opp)),
    };
  }
  if (key === 'integrators') {
    return {
      key,
      label: '经销商',
      type: 'list',
      items: getIntegrators(opp.id).map(item => ({ id: item.id, value: item.name || '-' })),
      scrollWidth: '9rem',
    };
  }
  if (key === 'dealerCustomer') {
    return {
      key,
      label: '经销商',
      value: effective.dealerCustomerName || '-',
      scrollWidth: '10rem',
    };
  }
  return null;
}

function opportunityBoardCardDetailRows(stage, opp) {
  return opportunityBoardCardConfig(stage).detailRows
    .map(key => opportunityBoardCardDetailRow(key, opp))
    .filter(Boolean);
}

function opportunityBoardCardFooterItem(key, opp) {
  const effective = getEffective(opp);
  if (isProcurementOpportunity(opp)) {
    const procurement = procurementData(opp);
    if (key === 'procurementSource') {
      return {
        key,
        type: 'owner',
        label: procurement.subscriptionName || '乐采',
      };
    }
    if (key === 'procurementStage') {
      return {
        key,
        type: 'badge',
        label: procurement.secondAnnTypeName || procurement.firstAnnTypeName || '-',
        class: effStage(opp) === '采购结果池'
          ? 'border-emerald-100 bg-emerald-50 text-emerald-700'
          : 'border-slate-200 bg-slate-50 text-slate-600',
      };
    }
    return null;
  }
  if (key === 'owner') {
    return {
      key,
      type: 'owner',
      label: effective.owner || '-',
    };
  }
  if (key === 'projectSituation') {
    return {
      key,
      type: 'badge',
      ...projectSituationBadge(opp),
    };
  }
  if (key === 'orderType') {
    return {
      key,
      type: 'badge',
      ...orderTypeBadge(opp),
    };
  }
  return null;
}

function opportunityBoardCardFooterLeftItems(stage, opp) {
  return opportunityBoardCardConfig(stage).footerLeft
    .map(key => opportunityBoardCardFooterItem(key, opp))
    .filter(Boolean);
}

function opportunityBoardCardFooterBadgeItems(stage, opp) {
  return opportunityBoardCardConfig(stage).footerBadges
    .filter(key => key !== 'projectSituation' || shouldShowProjectSituationBoardBadge(stage, opp))
    .map(key => opportunityBoardCardFooterItem(key, opp))
    .filter(Boolean);
}

function changeStage(stage) {
  if (!canSelectOpportunityStage(stage)) return;
  if (!manualStageSet.has(stage)) return;
  if (stage === '失败/放弃') {
    if (!canFailOpportunityFromStage()) return;
    if (drawerStatusValue() === '失败/放弃') return;
  } else if (stage === drawerStageValue() && drawerStatusValue() === '进行中') {
    return;
  }
  if (stage === '失败/放弃') {
    pendingStage.value = stage;
    stageReason.value = '';
    return;
  }
  // 普通阶段切换不再要求填写理由，点击后直接更新当前编辑草稿。
  applyStageChange(stage);
}

async function applyStageChange(stage, reason = '') {
  if (!selectedOpp.value || !draft.value || !stage || !canSelectOpportunityStage(stage)) return;
  if (!manualStageSet.has(stage)) return;
  if (stage === '失败/放弃' && !canFailOpportunityFromStage()) return;
  const currentStage = drawerStageValue();
  const nextStatus = stage === '失败/放弃' ? '失败/放弃' : '进行中';
  if (stage !== '失败/放弃' && stage === currentStage && drawerStatusValue() === nextStatus) return;
  draft.value = {
    ...draft.value,
    ...(stage === '失败/放弃' ? {} : { stage }),
    status: nextStatus,
    stageReason: stage === '失败/放弃' ? '' : String(reason || '').trim(),
    statusReason: stage === '失败/放弃' ? String(reason || '').trim() : '',
    ...(stage === '失败/放弃' && !String(draft.value.failureReason || '').trim()
      ? { failureReason: String(reason || '').trim() }
      : {}),
  };
  if (stage !== '失败/放弃' && !isIntegrationFieldsRequired(stage)) {
    clearFieldErrors(integrationRequiredFieldKeys);
  }
  if (stage !== '失败/放弃') clearFieldErrors(['failureReason']);
  pendingStage.value = null;
  stageReason.value = '';
  scrollDrawerStageIntoView(stage);
  if (stage === '失败/放弃' || stage === '中标待签' || stage === '待审合同' || stage === '已签合同') nextTick(syncContractInfoEditorHtml);
}

async function confirmStageChange() {
  const reason = stageReason.value.trim();
  if (!pendingStage.value || (pendingStage.value === '失败/放弃' && !reason)) return;
  await applyStageChange(pendingStage.value, reason);
}

function closeStageModal() {
  pendingStage.value = null;
  stageReason.value = '';
}

function updateIntegrator(oppId, rowId, key, value) {
  if (!canEditOpportunityChildren.value) return;
  clearIntegratorFieldError(rowId, key);
  integratorsMap[oppId] = getIntegrators(oppId).map(row => row.id === rowId ? { ...row, [key]: value } : row);
}

function addIntegrator(oppId) {
  if (!canEditOpportunityChildren.value) return;
  if (integratorEditing.value) return;
  const id = `p${Date.now()}`;
  integratorsMap[oppId] = [...getIntegrators(oppId), { id, name: '', ability: '', accept: '', vote: '' }];
  crmError.value = '';
  editingIntegratorId.value = id;
}

async function deleteIntegrator(oppId, rowId) {
  if (!canEditOpportunityChildren.value) return;
  integratorsMap[oppId] = getIntegrators(oppId).filter(row => row.id !== rowId);
  const nextErrors = new Set(integratorFieldErrors.value);
  ['name', 'ability', 'accept', 'vote'].forEach(key => nextErrors.delete(integratorErrorKey(rowId, key)));
  integratorFieldErrors.value = nextErrors;
  editingIntegratorId.value = null;
  closeIntegratorPicker();
  if (!isEditing.value) await persistOpportunityChildren();
}

function updateCompetitor(oppId, rowId, key, value) {
  if (!canEditOpportunityChildren.value) return;
  competitorsMap[oppId] = getCompetitors(oppId).map(row => row.id === rowId ? { ...row, [key]: value } : row);
}

function addCompetitor(oppId) {
  if (!canEditOpportunityChildren.value) return;
  if (competitorEditing.value) return;
  const id = `c${Date.now()}`;
  competitorsMap[oppId] = [...getCompetitors(oppId), { id, vendor: '', detail: '' }];
  editingCompetitorId.value = id;
}

async function finishCompetitorEdit() {
  if (!canEditOpportunityChildren.value) return;
  editingCompetitorId.value = null;
  if (!isEditing.value) await persistOpportunityChildren();
}

async function deleteCompetitor(oppId, rowId) {
  if (!canEditOpportunityChildren.value) return;
  competitorsMap[oppId] = getCompetitors(oppId).filter(row => row.id !== rowId);
  editingCompetitorId.value = null;
  if (!isEditing.value) await persistOpportunityChildren();
}

async function confirmDeleteOpportunity() {
  const oppId = selectedOpp.value?.id;
  if (!canDeleteSelectedOpportunity.value || !isPersistedOpportunityId(oppId) || deletingOpportunity.value) return;
  deletingOpportunity.value = true;
  crmError.value = '';
  try {
    const data = await deleteOpportunity(oppId);
    const deleted = data?.item || selectedOpp.value;
    opportunityRows.value = opportunityRows.value.filter(opp => opp.id !== oppId);
    deletedOpportunityRows.value = [deleted, ...deletedOpportunityRows.value.filter(opp => opp.id !== oppId)];
    resetDrawerState({ closeSelected: true });
  } catch (error) {
    crmError.value = error?.message || '商机删除失败';
  } finally {
    deletingOpportunity.value = false;
  }
}

async function restoreDeletedOpportunity(opp) {
  const oppId = opp?.id;
  if (solutionOnlyMode.value || !canEditOpportunityRecord(opp) || !oppId || restoringOpportunityId.value) return;
  restoringOpportunityId.value = oppId;
  opportunityRecycleError.value = '';
  try {
    const data = await restoreOpportunity(oppId);
    const restored = data?.item;
    deletedOpportunityRows.value = deletedOpportunityRows.value.filter(item => item.id !== oppId);
    if (restored && !opportunityRows.value.some(item => item.id === restored.id)) {
      opportunityRows.value = [restored, ...opportunityRows.value];
    }
    const savedIntegrators = Array.isArray(data?.integrators) ? data.integrators : [];
    const savedCompetitors = Array.isArray(data?.competitors) ? data.competitors : [];
    opportunityIntegratorRows.value = [
      ...opportunityIntegratorRows.value.filter(row => row.opportunityId !== oppId),
      ...savedIntegrators,
    ];
    opportunityCompetitorRows.value = [
      ...opportunityCompetitorRows.value.filter(row => row.opportunityId !== oppId),
      ...savedCompetitors,
    ];
    integratorsMap[oppId] = cloneRows(savedIntegrators);
    competitorsMap[oppId] = cloneRows(savedCompetitors);
    if (selectedOpp.value?.id === oppId) {
      resetDrawerState({ closeSelected: true });
    }
  } catch (error) {
    opportunityRecycleError.value = error?.message || '商机恢复失败';
  } finally {
    restoringOpportunityId.value = '';
  }
}

function tableDragStart(event) {
  const el = event.currentTarget;
  el.dataset.isDown = 'true';
  el.dataset.dragged = 'false';
  el.dataset.startX = String(event.pageX);
  el.dataset.scrollLeft = String(el.scrollLeft);
}

function tableDragMove(event) {
  const el = event.currentTarget;
  if (el.dataset.isDown !== 'true') return;
  const walk = (event.pageX - Number(el.dataset.startX || 0)) * 1.2;
  if (Math.abs(walk) > 5) el.dataset.dragged = 'true';
  if (el.dataset.dragged === 'true') {
    event.preventDefault();
    el.scrollLeft = Number(el.dataset.scrollLeft || 0) - walk;
  }
}

function tableDragEnd(event) {
  event.currentTarget.dataset.isDown = 'false';
}

function setStageColumnRef(stage, el) {
  if (el) stageColumnRefs[stage] = el;
  else delete stageColumnRefs[stage];
}

function setConvertedBoardStageColumnRef(stage, el) {
  if (el) convertedBoardStageColumnRefs[stage] = el;
  else delete convertedBoardStageColumnRefs[stage];
}

function scrollStageIntoView(stage) {
  nextTick(() => {
    const container = scrollRef.value;
    const el = stageColumnRefs[stage];
    if (!container || !el) return;
    const left = el.offsetLeft - (container.clientWidth - el.offsetWidth) / 2;
    container.scrollTo({ left: Math.max(0, left), behavior: 'smooth' });
  });
}

function scrollConvertedBoardStageIntoView(stage) {
  nextTick(() => {
    const container = convertedBoardScrollRef.value;
    const el = convertedBoardStageColumnRefs[stage];
    if (!container || !el) return;
    const left = el.offsetLeft - (container.clientWidth - el.offsetWidth) / 2;
    container.scrollTo({ left: Math.max(0, left), behavior: 'smooth' });
  });
}

function scrollDrawerStageIntoView(stage) {
  nextTick(() => {
    const container = drawerStageRail.value;
    const el = container?.querySelector(`[data-stage-button="${stage}"]`);
    if (!container || !el) return;
    const left = el.offsetLeft - (container.clientWidth - el.offsetWidth) / 2;
    container.scrollTo({ left: Math.max(0, left), behavior: 'smooth' });
  });
}

function cardPointerDown(event) {
  if (isOpportunityStarAction(event)) return;
  if (event.button !== 0) return;
  const el = scrollRef.value;
  if (!el) return;
  const startX = event.clientX;
  const startScroll = el.scrollLeft;
  let moved = false;
  const onMove = ev => {
    const dx = ev.clientX - startX;
    if (Math.abs(dx) > 4) {
      moved = true;
      el.dataset.dragging = 'true';
    }
    if (moved) {
      ev.preventDefault();
      el.scrollLeft = startScroll - dx;
    }
  };
  const onUp = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp, true);
    window.removeEventListener('pointercancel', onUp, true);
    if (moved) {
      const block = e => {
        e.preventDefault();
        e.stopPropagation();
        window.removeEventListener('click', block, true);
      };
      window.addEventListener('click', block, true);
      setTimeout(() => {
        window.removeEventListener('click', block, true);
        delete el.dataset.dragging;
      }, 150);
    } else {
      delete el.dataset.dragging;
    }
  };
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp, true);
  window.addEventListener('pointercancel', onUp, true);
}

function convertedBoardPointerDown(event) {
  if (isOpportunityStarAction(event)) return;
  if (event.button !== 0) return;
  const el = convertedBoardScrollRef.value;
  if (!el) return;
  const startX = event.clientX;
  const startScroll = el.scrollLeft;
  let moved = false;
  const onMove = ev => {
    const dx = ev.clientX - startX;
    if (Math.abs(dx) > 4) {
      moved = true;
      el.dataset.dragging = 'true';
    }
    if (moved) {
      ev.preventDefault();
      el.scrollLeft = startScroll - dx;
    }
  };
  const onUp = () => {
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp, true);
    window.removeEventListener('pointercancel', onUp, true);
    if (moved) {
      const block = e => {
        e.preventDefault();
        e.stopPropagation();
        window.removeEventListener('click', block, true);
      };
      window.addEventListener('click', block, true);
      setTimeout(() => {
        window.removeEventListener('click', block, true);
        delete el.dataset.dragging;
      }, 150);
    } else {
      delete el.dataset.dragging;
    }
  };
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp, true);
  window.addEventListener('pointercancel', onUp, true);
}

function captureCardClick(event) {
  if (isOpportunityStarAction(event)) {
    return;
  }
  if (scrollRef.value?.dataset.dragging === 'true') {
    event.preventDefault();
    event.stopPropagation();
  }
}

function captureConvertedBoardCardClick(event) {
  if (isOpportunityStarAction(event)) {
    return;
  }
  if (convertedBoardScrollRef.value?.dataset.dragging === 'true') {
    event.preventDefault();
    event.stopPropagation();
  }
}

function handleOutsideStats(event) {
  if (statsOpen.value && statsRef.value && !statsRef.value.contains(event.target)) {
    statsOpen.value = false;
  }
  if (convertedBoardStatsOpen.value && convertedBoardStatsRef.value && !convertedBoardStatsRef.value.contains(event.target)) {
    convertedBoardStatsOpen.value = false;
  }
  if (viewFilterOpen.value && !event.target.closest?.('.crm-view-filter')) {
    viewFilterOpen.value = '';
  }
  if (convertedBoardFilterOpen.value && !event.target.closest?.('.crm-converted-board-filter')) {
    convertedBoardFilterOpen.value = '';
  }
  if (oppFilterOpen.value && !event.target.closest?.('.crm-opp-filter')) {
    oppFilterOpen.value = '';
  }
  if (oppEditFilterOpen.value && !event.target.closest?.('.crm-opp-edit-filter')) {
    oppEditFilterOpen.value = '';
  }
  if (procurementInfoFilterOpen.value && !event.target.closest?.('.crm-procurement-filter')) {
    procurementInfoFilterOpen.value = '';
  }
  if (oppParticipantPickerOpen.value && oppParticipantPickerRef.value && !oppParticipantPickerRef.value.contains(event.target)) {
    oppParticipantPickerOpen.value = false;
    oppParticipantSearch.value = '';
    oppParticipantActiveIndex.value = 0;
  }
  if (signingCustomerFocused.value && !event.target.closest?.('[data-signing-customer-picker]')) {
    closeSigningCustomerPicker();
  }
  if (contractReviewCustomerPicker.field && !event.target.closest?.('[data-contract-review-customer-picker]')) {
    closeContractReviewCustomerPicker();
  }
}

function handleGlobalFilterDismiss() {
  statsOpen.value = false;
  convertedBoardStatsOpen.value = false;
  viewFilterOpen.value = '';
  convertedBoardFilterOpen.value = '';
  oppFilterOpen.value = '';
  oppEditFilterOpen.value = '';
  oppParticipantPickerOpen.value = false;
  oppParticipantSearch.value = '';
  oppParticipantActiveIndex.value = 0;
  closeOppCustomerPicker();
  closeSigningCustomerPicker();
  closeContractReviewCustomerPicker();
  closeIntegratorPicker();
}

function solutionProductExportParams() {
  if (isOpportunityListPage()) {
    return {
      name: oppListFilters.name,
      customerName: oppListFilters.customer,
      stages: opportunityListExportStages(),
      projectSituations: oppListFilters.projectSituation,
      year: oppListFilters.year,
      months: oppListMonthValues().join(','),
      province: oppListFilters.province,
      department: oppListFilters.dept,
      owner: oppListFilters.owner,
      businessUserId: oppListBusinessUserFilterValue(),
      orderType: oppListFilters.orderType,
      integrationWorkPreset: oppListFilters.integrationWorkPreset,
    };
  }
  if (isProcurementConvertedPage()) {
    return {
      leadSource: '乐采',
      year: convertedBoardYearFilter.value,
      province: convertedBoardProvinceFilter.value,
      department: convertedBoardDeptFilter.value,
      owner: convertedBoardOwnerFilter.value,
      orderType: convertedBoardOrderTypeFilter.value,
      q: convertedBoardSearch.value,
      starred: convertedBoardFilterStarred.value ? 1 : '',
    };
  }
  return {
    year: yearFilter.value,
    province: provinceFilter.value,
    department: deptFilter.value,
    owner: ownerFilter.value,
    orderType: orderTypeFilter.value,
    q: search.value,
    starred: filterStarred.value ? 1 : '',
  };
}

function opportunityListExportParams() {
  return {
    name: oppListFilters.name,
    customerName: oppListFilters.customer,
    stages: opportunityListExportStages(),
    projectSituations: oppListFilters.projectSituation,
    year: oppListFilters.year,
    months: oppListMonthValues().join(','),
    province: oppListFilters.province,
    department: oppListFilters.dept,
    owner: oppListFilters.owner,
    businessUserId: oppListBusinessUserFilterValue(),
    orderType: oppListFilters.orderType,
    integrationWorkPreset: oppListFilters.integrationWorkPreset,
    includeDealers: isContractManagementPage() ? 1 : '',
  };
}

async function exportOpportunityList() {
  if (oppListExporting.value || opportunityRecycleMode.value) return;
  crmError.value = '';
  oppListExporting.value = true;
  try {
    await exportOpportunitiesFile(opportunityListExportParams());
  } catch (error) {
    crmError.value = error?.message || '商机列表导出失败';
    throw error;
  } finally {
    oppListExporting.value = false;
  }
}

async function exportSolutionProducts() {
  crmError.value = '';
  try {
    await exportSolutionProductsFile(solutionProductExportParams());
  } catch (error) {
    crmError.value = error?.message || '方案产品导出失败';
    throw error;
  }
}

async function openOpportunityDetailById(opportunityId) {
  const id = String(opportunityId || '').trim();
  if (!id || !isPersistedOpportunityId(id)) return;
  crmError.value = '';
  try {
    const data = await loadOpportunity(id);
    if (crmComponentUnmounted) return;
    const fresh = data?.item;
    if (!fresh?.id) throw new Error('商机不存在或无权查看');
    mergeOpportunityChildren(fresh.id, data.integrators, data.competitors);
    mergeOpportunityRow(fresh);
    openOpportunity({ ...fresh, isDetailLite: false });
  } catch (error) {
    if (crmComponentUnmounted) return;
    crmError.value = error?.message || '商机详情加载失败';
    emit('detail-open-error', error?.status === 403 ? '无权查看该商机' : crmError.value);
  }
}

async function openOpportunitySolutionProductsById(opportunityId) {
  const id = String(opportunityId || '').trim();
  if (!id || !isPersistedOpportunityId(id)) return;
  crmError.value = '';
  try {
    const data = await loadOpportunity(id);
    const fresh = data?.item || { id };
    if (data?.item?.id) {
      mergeOpportunityChildren(fresh.id, data.integrators, data.competitors);
      mergeOpportunityRow(fresh);
    }
    openOpportunity({ ...fresh, isDetailLite: false });
    opportunityDetailTab.value = 'solution-products';
    await loadSelectedMallSolutionProducts({ force: true });
  } catch (error) {
    crmError.value = error?.message || '方案产品加载失败';
  }
}

let openedInitialOpportunityId = '';
watch(() => String(props.initialOpportunityId || '').trim(), (opportunityId) => {
  if (!opportunityId || opportunityId === openedInitialOpportunityId) return;
  openedInitialOpportunityId = opportunityId;
  openOpportunityDetailById(opportunityId);
}, { immediate: true });

let workbenchOpenSequence = 0;
const workbenchOpening = ref(false);
watch(() => props.initialWorkbenchTask, async task => {
  const request = ++workbenchOpenSequence;
  if (!task?.id || !['approval', 'procurement'].includes(task.kind)) return;
  workbenchOpening.value = true;
  try {
    if (task.kind === 'procurement') {
      const item = await loadProcurementAnnouncement(task.id);
      if (crmComponentUnmounted || request !== workbenchOpenSequence) return;
      if (!item?.id) throw new Error('情报不存在或无权查看');
      openOpportunity(item);
    } else {
      const result = await loadOpportunity(task.id);
      if (crmComponentUnmounted || request !== workbenchOpenSequence) return;
      if (!result.item?.canContractReview || result.item.stage !== '待审合同') throw new Error('该合同已处理或你已无审核权限，请刷新事项');
      openContractReview(null, result.item);
    }
  } catch (error) {
    if (!crmComponentUnmounted && request === workbenchOpenSequence) emit('detail-open-error', error?.message || '事项打开失败，请重试');
  } finally { if (!crmComponentUnmounted && request === workbenchOpenSequence) workbenchOpening.value = false; }
}, { immediate: true });

defineExpose({
  exportSolutionProducts,
  hasPendingChanges: hasPendingOpportunityChanges,
  isBusy: () => specialPriceBusy.value || workbenchOpening.value || contractReviewLoading.value || contractReviewSaving.value || savingOpportunity.value || savingOpportunityChildren.value || uploadingContractInfoFile.value || procurementIgnoreSaving.value || stageDraftLoading.value || Boolean(nestedCustomerComponentRef.value?.isBusy?.() || stageCreateRef.value?.isBusy() || historicalContractRef.value?.isBusy() || directContractRef.value?.isBusy()),
  openOpportunityDetailById,
  openOpportunitySolutionProductsById,
});

onMounted(() => {
  document.addEventListener('mousedown', handleOutsideStats);
  window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
});
onBeforeUnmount(() => {
  crmComponentUnmounted = true;
  mallOpportunityAmountsRequestSequence += 1;
  mallSolutionProductsRequestSequence += 1;
  otherBusinessTypes.forEach(item => {
    otherBusinessRequestSequences[item.key] += 1;
  });
  clearDeferredCrmMetadataLoad();
  window.clearTimeout(oppCustomerSearchTimer);
  window.clearTimeout(signingCustomerSearchTimer);
  window.clearTimeout(contractReviewCustomerSearchTimer);
  clearScheduledOppContactsLoad();
  window.clearTimeout(integratorSearchTimer);
  window.clearTimeout(procurementInfoSearchTimer);
  procurementInfoCopyTimers.forEach(timer => window.clearTimeout(timer));
  procurementInfoCopyTimers.clear();
  clearDrawerDetailsDelay();
  revokeContractInfoObjectUrls();
  document.removeEventListener('mousedown', handleOutsideStats);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, handleGlobalFilterDismiss);
});

watch(
  [() => props.subPage, canAccessOtherBusiness, yearFilter],
  ([subPage, canAccess]) => {
    if (subPage === 'crm-opportunity-overview' && canAccess) {
      loadAllOtherBusinessYears();
      return;
    }
    otherBusinessTypes.forEach(item => {
      otherBusinessRequestSequences[item.key] += 1;
      otherBusinessRecords[item.key] = null;
      otherBusinessLoadingByType[item.key] = false;
    });
    otherBusinessModalOpen.value = false;
  },
  { immediate: true },
);

watch(selectedOpp, opp => {
  if (opp) scrollDrawerStageIntoView(effStage(opp));
  nextTick(hydrateContractInfoImages);
});

watch(() => [drawerStageValue(), drawerStatusValue()], ([stage, status]) => {
  if (stage === '中标待签' || stage === '待审合同' || stage === '已签合同' || status === '失败/放弃') {
    nextTick(() => {
      if (isEditing.value) syncContractInfoEditorHtml();
      else hydrateContractInfoImages();
    });
  }
});

watch(() => selectedOpp.value?.id, () => {
  opportunityDetailTab.value = 'project';
  resetMallSolutionProductsState();
});

watch(procurementInfoSearch, () => {
  if (!isProcurementInfoPage()) return;
  window.clearTimeout(procurementInfoSearchTimer);
  procurementInfoSearchTimer = window.setTimeout(() => {
    reloadProcurementInfoFromFirstPage();
  }, 260);
});

watch(() => procurementInfoColumnFilters.title, () => {
  if (!isProcurementInfoPage()) return;
  window.clearTimeout(procurementInfoSearchTimer);
  procurementInfoSearchTimer = window.setTimeout(() => {
    reloadProcurementInfoFromFirstPage();
  }, 260);
});

watch(() => [
  procurementInfoFilterSearch.firstAnnType,
  procurementInfoFilterSearch.secondAnnType,
  procurementInfoFilterSearch.province,
  procurementInfoFilterSearch.relatedUser,
  procurementInfoFilterSearch.pendingUser,
  procurementInfoFilterSearch.releasedYear,
  procurementInfoFilterSearch.releasedMonth,
  procurementInfoFilterSearch.releasedDay,
], () => {
  Object.keys(procurementInfoFilterActiveIndex).forEach(key => {
    procurementInfoFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(() => [
  filteredProcurementFirstAnnTypeOptions.value.length,
  filteredProcurementSecondAnnTypeOptions.value.length,
  filteredProcurementProvinceOptions.value.length,
  filteredProcurementRelatedUserOptions.value.length,
  filteredProcurementPendingUserOptions.value.length,
  filteredProcurementReleasedYearOptions.value.length,
  filteredProcurementReleasedMonthOptions.value.length,
  filteredProcurementReleasedDayOptions.value.length,
], () => {
  Object.keys(procurementInfoFilterActiveIndex).forEach(key => clampProcurementInfoFilterActiveIndex(key));
});

watch(() => props.procurementProcessStatus, status => {
  if (!isProcurementInfoPage() || !status || procurementInfoProcessFilter.value === status) return;
  procurementInfoProcessFilter.value = status;
  reloadProcurementInfoFromFirstPage();
});

watch(procurementInfoPage, (page, previousPage) => {
  if (!isProcurementInfoPage() || page === previousPage) return;
  loadProcurementInfoTable();
});

watch(() => [
  viewFilterSearch.year,
  viewFilterSearch.province,
  viewFilterSearch.dept,
  viewFilterSearch.owner,
  viewFilterSearch.orderType,
], () => {
  Object.keys(viewFilterActiveIndex).forEach(key => {
    viewFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(() => [
  convertedBoardFilterSearch.year,
  convertedBoardFilterSearch.province,
  convertedBoardFilterSearch.dept,
  convertedBoardFilterSearch.owner,
  convertedBoardFilterSearch.orderType,
], () => {
  Object.keys(convertedBoardFilterActiveIndex).forEach(key => {
    convertedBoardFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(() => [
  filteredViewYearOptions.value.length,
  filteredViewProvinceOptions.value.length,
  filteredViewDeptOptions.value.length,
  filteredViewOwnerOptions.value.length,
  filteredViewOrderTypeOptions.value.length,
], () => {
  Object.keys(viewFilterActiveIndex).forEach(key => clampViewFilterActiveIndex(key));
});

watch(() => [
  filteredConvertedBoardYearOptions.value.length,
  filteredConvertedBoardProvinceOptions.value.length,
  filteredConvertedBoardDeptOptions.value.length,
  filteredConvertedBoardOwnerOptions.value.length,
  filteredConvertedBoardOrderTypeOptions.value.length,
], () => {
  Object.keys(convertedBoardFilterActiveIndex).forEach(key => clampConvertedBoardFilterActiveIndex(key));
});

watch(oppFilterSearch, () => {
  Object.keys(oppFilterSearch).forEach(key => {
    oppFilterActiveIndex[key] = 0;
  });
  resetKeyboardMenuScroll();
});

watch(oppCustomerSearch, () => {
  oppCustomerActiveIndex.value = 0;
  resetKeyboardMenuScroll();
  window.clearTimeout(oppCustomerSearchTimer);
  oppCustomerSearchTimer = window.setTimeout(searchOppCustomers, 180);
});

watch(signingCustomerSearch, () => {
  signingCustomerActiveIndex.value = 0;
  resetKeyboardMenuScroll();
  window.clearTimeout(signingCustomerSearchTimer);
  signingCustomerSearchTimer = window.setTimeout(searchSigningCustomers, 180);
});

watch(() => integratorPicker.search, () => {
  integratorPicker.activeIndex = 0;
  resetKeyboardMenuScroll();
  scheduleIntegratorCustomerSearch();
});
</script>

<template>
  <div :class="drawerOnly ? '' : 'flex h-full min-h-0 flex-col space-y-2 overflow-hidden'">
    <template v-if="!drawerOnly">
    <div v-if="isProcurementConvertedPage()" class="rounded-xl border border-gray-100 bg-white px-3 py-2 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
      <div class="flex min-w-0 items-center gap-2">
        <div class="crm-converted-board-filter relative shrink-0" data-converted-board-filter-key="year" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[78px] px-2 text-[13px]" :class="convertedBoardFilterButtonClass('year', convertedBoardYearFilter)" @click="toggleConvertedBoardFilter('year')">
            <span class="crm-filter-value">{{ filterLabel(convertedBoardYearFilter, convertedBoardYearOptions, '年份') }}</span>
            <span v-if="convertedBoardYearFilter" class="crm-filter-clear" @click.stop="clearConvertedBoardFilter('year')">x</span>
          </button>
          <div v-if="convertedBoardFilterOpen === 'year'" class="crm-filter-menu w-[96px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="convertedBoardFilterSearch.year" class="crm-filter-search" placeholder="搜索年份" @click.stop @mousedown.stop @keydown="onConvertedBoardFilterSearchKeydown($event, 'year')" />
            </div>
            <button v-for="(option, index) in filteredConvertedBoardYearOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': convertedBoardFilterActiveIndex.year === index }" @click="setConvertedBoardFilter('year', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredConvertedBoardYearOptions.length" class="crm-filter-empty">无匹配年份</div>
          </div>
        </div>
        <div class="crm-converted-board-filter relative shrink-0" data-converted-board-filter-key="province" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[92px] px-2 text-[13px]" :class="convertedBoardFilterButtonClass('province', convertedBoardProvinceFilter)" @click="toggleConvertedBoardFilter('province')">
            <span class="crm-filter-value">{{ filterLabel(convertedBoardProvinceFilter, convertedBoardProvinceOptions, '省份') }}</span>
            <span v-if="convertedBoardProvinceFilter" class="crm-filter-clear" @click.stop="clearConvertedBoardFilter('province')">x</span>
          </button>
          <div v-if="convertedBoardFilterOpen === 'province'" class="crm-filter-menu w-[150px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="convertedBoardFilterSearch.province" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onConvertedBoardFilterSearchKeydown($event, 'province')" />
            </div>
            <button v-for="(option, index) in filteredConvertedBoardProvinceOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': convertedBoardFilterActiveIndex.province === index }" @click="setConvertedBoardFilter('province', option.value)">
              <span class="truncate">{{ option.label }}</span>
            </button>
            <div v-if="!filteredConvertedBoardProvinceOptions.length" class="crm-filter-empty">无匹配省份</div>
          </div>
        </div>
        <div class="crm-converted-board-filter relative shrink-0" data-converted-board-filter-key="dept" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[96px] px-2 text-[13px]" :class="convertedBoardFilterButtonClass('dept', convertedBoardDeptFilter)" @click="toggleConvertedBoardFilter('dept')">
            <span class="crm-filter-value">{{ filterLabel(convertedBoardDeptFilter, convertedBoardDeptOptions, '部门') }}</span>
            <span v-if="convertedBoardDeptFilter" class="crm-filter-clear" @click.stop="clearConvertedBoardFilter('dept')">x</span>
          </button>
          <div v-if="convertedBoardFilterOpen === 'dept'" class="crm-filter-menu w-[150px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="convertedBoardFilterSearch.dept" class="crm-filter-search" placeholder="搜索部门" @click.stop @mousedown.stop @keydown="onConvertedBoardFilterSearchKeydown($event, 'dept')" />
            </div>
            <button v-for="(option, index) in filteredConvertedBoardDeptOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': convertedBoardFilterActiveIndex.dept === index }" @click="setConvertedBoardFilter('dept', option.value)">
              <span class="truncate">{{ option.label }}</span>
            </button>
            <div v-if="!filteredConvertedBoardDeptOptions.length" class="crm-filter-empty">无匹配部门</div>
          </div>
        </div>
        <div class="crm-converted-board-filter relative shrink-0" data-converted-board-filter-key="owner" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[98px] px-2 text-[13px]" :class="convertedBoardFilterButtonClass('owner', convertedBoardOwnerFilter)" @click="toggleConvertedBoardFilter('owner')">
            <span class="crm-filter-value">{{ filterLabel(convertedBoardOwnerFilter, convertedBoardOwnerOptions, '业务员', 'owner') }}</span>
            <span v-if="convertedBoardOwnerFilter" class="crm-filter-clear" @click.stop="clearConvertedBoardFilter('owner')">x</span>
          </button>
          <div v-if="convertedBoardFilterOpen === 'owner'" class="crm-filter-menu w-[132px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="convertedBoardFilterSearch.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onConvertedBoardFilterSearchKeydown($event, 'owner')" />
            </div>
            <button v-for="(option, index) in filteredConvertedBoardOwnerOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': convertedBoardFilterActiveIndex.owner === index }" @click="setConvertedBoardFilter('owner', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredConvertedBoardOwnerOptions.length" class="crm-filter-empty">无匹配人员</div>
          </div>
        </div>
        <div class="crm-converted-board-filter relative shrink-0" data-converted-board-filter-key="orderType" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[106px] px-2 text-[13px]" :class="convertedBoardFilterButtonClass('orderType', convertedBoardOrderTypeFilter)" @click="toggleConvertedBoardFilter('orderType')">
            <span class="crm-filter-value">{{ filterLabel(convertedBoardOrderTypeFilter, convertedBoardOrderTypeOptions, '订单类型') }}</span>
            <span v-if="convertedBoardOrderTypeFilter" class="crm-filter-clear" @click.stop="clearConvertedBoardFilter('orderType')">x</span>
          </button>
          <div v-if="convertedBoardFilterOpen === 'orderType'" class="crm-filter-menu w-[132px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="convertedBoardFilterSearch.orderType" class="crm-filter-search" placeholder="搜索订单类型" @click.stop @mousedown.stop @keydown="onConvertedBoardFilterSearchKeydown($event, 'orderType')" />
            </div>
            <button v-for="(option, index) in filteredConvertedBoardOrderTypeOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': convertedBoardFilterActiveIndex.orderType === index }" @click="setConvertedBoardFilter('orderType', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredConvertedBoardOrderTypeOptions.length" class="crm-filter-empty">无匹配类型</div>
          </div>
        </div>
        <button v-if="convertedBoardActiveFilterCount" class="inline-flex h-[34px] shrink-0 items-center gap-1 rounded-md border border-transparent px-2 text-[13px] font-medium text-gray-500 transition-all hover:border-red-100 hover:bg-red-50 hover:text-red-600" @click="clearConvertedBoardFilters">
          <X class="h-3.5 w-3.5" />清除 {{ convertedBoardActiveFilterCount }}
        </button>

        <div class="flex h-[34px] min-w-[180px] flex-1 items-center gap-2 rounded-md border border-gray-200 bg-white px-3 transition-all focus-within:border-blue-400 focus-within:ring-[3px] focus-within:ring-blue-100/50" :class="convertedBoardSearch ? 'border-blue-200 bg-blue-50/40' : ''">
          <Search class="h-4 w-4 shrink-0" :class="convertedBoardSearch ? 'text-blue-500' : 'text-gray-400'" />
          <input v-model.trim="convertedBoardSearch" placeholder="搜索商机名称或客户..." class="flex-1 bg-transparent text-[13px] font-medium text-gray-800 outline-none placeholder:font-normal placeholder:text-gray-400" />
          <button v-if="convertedBoardSearch" class="shrink-0 text-gray-400 transition-colors hover:text-gray-600" @click="convertedBoardSearch = ''">
            <X class="h-4 w-4" />
          </button>
        </div>

        <div ref="convertedBoardStatsRef" data-crm-filter-surface class="relative ml-auto flex shrink-0 items-center gap-2">
          <button class="inline-flex h-[34px] items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-all" :class="convertedBoardFilterStarred ? 'border-yellow-200 bg-yellow-50 text-yellow-700' : 'border-gray-200 bg-white text-gray-700 hover:border-yellow-300 hover:text-yellow-600'" @click="convertedBoardFilterStarred = !convertedBoardFilterStarred">
            <Star class="h-4 w-4" :class="convertedBoardFilterStarred ? 'fill-yellow-500 text-yellow-500' : ''" />仅看收藏
          </button>
          <button class="inline-flex h-[34px] items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-all" :class="convertedBoardStatsOpen ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-gray-200 bg-white text-gray-700 hover:border-blue-300 hover:text-blue-600'" @click="convertedBoardStatsOpen = !convertedBoardStatsOpen">
            <BarChart3 class="h-4 w-4" />金额统计
          </button>
          <div v-if="convertedBoardStatsOpen" class="absolute right-0 top-full z-[100] mt-2 w-[520px] overflow-hidden rounded-xl border border-gray-100 bg-white p-1 shadow-xl">
            <div class="flex items-center justify-between border-b border-gray-50 px-3 py-2.5">
              <span class="text-[13px] font-bold text-gray-800">金额统计 (万元)</span>
              <button class="text-gray-400 hover:text-gray-600" @click="convertedBoardStatsOpen = false"><X class="h-3.5 w-3.5" /></button>
            </div>
            <div class="p-1">
              <table class="w-full select-none border-collapse text-[12px]">
                <thead>
                  <tr class="border-b border-gray-100 font-medium text-gray-500">
                    <th class="w-[130px] py-2 pl-2 pr-1 text-center font-medium">阶段</th>
                    <th class="w-[110px] px-2 py-2 text-center font-medium">合计</th>
                    <th class="w-[120px] px-2 py-2 text-center font-medium">我方主动</th>
                    <th class="w-[120px] px-2 py-2 text-center font-medium">我方被动</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in convertedBoardStatsData" :key="item.stage" class="cursor-pointer border-b border-gray-50 transition-colors last:border-0" :class="convertedBoardSelectedStatsStages.has(item.stage) ? 'hover:bg-blue-50/50' : 'bg-gray-50/30 opacity-60 hover:opacity-75'" @click="toggleConvertedBoardStatsStage(item.stage)">
                    <td class="flex items-center justify-center gap-2 py-2 pl-2 pr-1">
                      <div class="flex h-3.5 w-3.5 items-center justify-center rounded border" :class="convertedBoardSelectedStatsStages.has(item.stage) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white'">
                        <Check v-if="convertedBoardSelectedStatsStages.has(item.stage)" class="h-2.5 w-2.5" />
                      </div>
                      <span :class="convertedBoardSelectedStatsStages.has(item.stage) ? 'font-medium text-gray-700' : 'text-gray-400'">{{ item.stage }}</span>
                    </td>
                    <td class="px-2 py-2 text-right font-mono" :class="convertedBoardSelectedStatsStages.has(item.stage) ? 'text-gray-800' : 'text-gray-400'">{{ (item.totalOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2 text-right font-mono" :class="convertedBoardSelectedStatsStages.has(item.stage) && splitStageHeaderAmountStages.has(item.stage) ? 'text-gray-800' : 'text-gray-300'">{{ splitStageHeaderAmountStages.has(item.stage) ? (item.activeOurAmount / 10000).toFixed(2) : '-' }}</td>
                    <td class="px-2 py-2 text-right font-mono" :class="convertedBoardSelectedStatsStages.has(item.stage) && splitStageHeaderAmountStages.has(item.stage) ? 'text-gray-800' : 'text-gray-300'">{{ splitStageHeaderAmountStages.has(item.stage) ? (item.passiveOurAmount / 10000).toFixed(2) : '-' }}</td>
                  </tr>
                </tbody>
                <tfoot class="sticky bottom-0 border-t-2 border-gray-100 bg-gray-50/50">
                  <tr>
                    <td class="py-2.5 pl-2 pr-1 text-center text-[13px] font-bold text-gray-800">合计 ({{ convertedBoardSelectedStatsStages.size }}项)</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-blue-600">{{ (convertedBoardTotalOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-blue-600">{{ (convertedBoardTotalActiveOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-sky-600">{{ (convertedBoardTotalPassiveOurAmount / 10000).toFixed(2) }}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-else-if="subPage === 'crm-opportunity-overview'" class="rounded-xl border border-gray-100 bg-white px-3 py-2 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
      <div class="flex min-w-0 items-center gap-2">
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="year" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[78px] px-2 text-[13px]" :class="viewFilterButtonClass('year', yearFilter)" @click="toggleViewFilter('year')">
            <span class="crm-filter-value">{{ filterLabel(yearFilter, yearFilterOptions, '年份') }}</span>
            <span v-if="yearFilter" class="crm-filter-clear" @click.stop="clearViewFilter('year')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'year'" class="crm-filter-menu w-[96px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="viewFilterSearch.year" class="crm-filter-search" placeholder="搜索年份" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'year')" />
            </div>
            <button v-for="(option, index) in filteredViewYearOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': viewFilterActiveIndex.year === index }" @click="setViewFilter('year', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredViewYearOptions.length" class="crm-filter-empty">无匹配年份</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="province" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[92px] px-2 text-[13px]" :class="viewFilterButtonClass('province', provinceFilter)" @click="toggleViewFilter('province')">
            <span class="crm-filter-value">{{ filterLabel(provinceFilter, provinceFilterOptions, '省份') }}</span>
            <span v-if="provinceFilter" class="crm-filter-clear" @click.stop="clearViewFilter('province')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'province'" class="crm-filter-menu w-[150px]">
            <div class="crm-filter-search-wrap">
              <input ref="viewProvinceSearchInput" v-model.trim="viewFilterSearch.province" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'province')" />
            </div>
            <button v-for="(option, index) in filteredViewProvinceOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': viewFilterActiveIndex.province === index }" @click="setViewFilter('province', option.value)">
              <span class="truncate">{{ option.label }}</span>
            </button>
            <div v-if="!filteredViewProvinceOptions.length" class="crm-filter-empty">无匹配省份</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="dept" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[96px] px-2 text-[13px]" :class="viewFilterButtonClass('dept', deptFilter)" @click="toggleViewFilter('dept')">
            <span class="crm-filter-value">{{ filterLabel(deptFilter, deptFilterOptions, '部门') }}</span>
            <span v-if="deptFilter" class="crm-filter-clear" @click.stop="clearViewFilter('dept')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'dept'" class="crm-filter-menu w-[150px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="viewFilterSearch.dept" class="crm-filter-search" placeholder="搜索部门" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'dept')" />
            </div>
            <button v-for="(option, index) in filteredViewDeptOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': viewFilterActiveIndex.dept === index }" @click="setViewFilter('dept', option.value)">
              <span class="truncate">{{ option.label }}</span>
            </button>
            <div v-if="!filteredViewDeptOptions.length" class="crm-filter-empty">无匹配部门</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="owner" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[98px] px-2 text-[13px]" :class="viewFilterButtonClass('owner', ownerFilter)" @click="toggleViewFilter('owner')">
            <span class="crm-filter-value">{{ filterLabel(ownerFilter, ownerFilterOptions, '业务员', 'owner') }}</span>
            <span v-if="ownerFilter" class="crm-filter-clear" @click.stop="clearViewFilter('owner')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'owner'" class="crm-filter-menu w-[132px]">
            <div class="crm-filter-search-wrap">
              <input ref="viewOwnerSearchInput" v-model.trim="viewFilterSearch.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'owner')" />
            </div>
            <button v-for="(option, index) in filteredViewOwnerOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': viewFilterActiveIndex.owner === index }" @click="setViewFilter('owner', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredViewOwnerOptions.length" class="crm-filter-empty">无匹配人员</div>
          </div>
        </div>
        <div class="crm-view-filter relative shrink-0" data-view-filter-key="orderType" @mousedown.stop @click.stop>
          <button type="button" class="crm-filter-trigger h-[34px] w-[106px] px-2 text-[13px]" :class="viewFilterButtonClass('orderType', orderTypeFilter)" @click="toggleViewFilter('orderType')">
            <span class="crm-filter-value">{{ filterLabel(orderTypeFilter, orderTypeFilterOptions, '订单类型') }}</span>
            <span v-if="orderTypeFilter" class="crm-filter-clear" @click.stop="clearViewFilter('orderType')">x</span>
          </button>
          <div v-if="viewFilterOpen === 'orderType'" class="crm-filter-menu w-[132px]">
            <div class="crm-filter-search-wrap">
              <input v-model.trim="viewFilterSearch.orderType" class="crm-filter-search" placeholder="搜索订单类型" @click.stop @mousedown.stop @keydown="onViewFilterSearchKeydown($event, 'orderType')" />
            </div>
            <button v-for="(option, index) in filteredViewOrderTypeOptions" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': viewFilterActiveIndex.orderType === index }" @click="setViewFilter('orderType', option.value)">
              {{ option.label }}
            </button>
            <div v-if="!filteredViewOrderTypeOptions.length" class="crm-filter-empty">无匹配类型</div>
          </div>
        </div>
        <button v-if="activeFilterCount" class="inline-flex h-[34px] shrink-0 items-center gap-1 rounded-md border border-transparent px-2 text-[13px] font-medium text-gray-500 transition-all hover:border-red-100 hover:bg-red-50 hover:text-red-600" @click="clearFilters">
          <X class="h-3.5 w-3.5" />清除 {{ activeFilterCount }}
        </button>

        <CrmOpportunityMoreFilters
          v-model="solutionStatusFilter"
          v-model:note-filters="anomalyNoteFilters"
          :loading="mallOpportunityAmountsLoading"
          :error="mallOpportunityAmountsError"
          @open="handleGlobalFilterDismiss"
          @retry="refreshMallOpportunityAmounts"
        />
        <div class="flex h-[34px] min-w-[180px] flex-1 items-center gap-2 rounded-md border border-gray-200 bg-white px-3 transition-all focus-within:border-blue-400 focus-within:ring-[3px] focus-within:ring-blue-100/50" :class="search ? 'border-blue-200 bg-blue-50/40' : ''">
          <Search class="h-4 w-4 shrink-0" :class="search ? 'text-blue-500' : 'text-gray-400'" />
          <input v-model.trim="search" placeholder="搜索商机名称或客户..." class="flex-1 bg-transparent text-[13px] font-medium text-gray-800 outline-none placeholder:font-normal placeholder:text-gray-400" />
          <button v-if="search" class="shrink-0 text-gray-400 transition-colors hover:text-gray-600" @click="search = ''">
            <X class="h-4 w-4" />
          </button>
        </div>

        <div ref="statsRef" data-crm-filter-surface class="relative ml-auto flex shrink-0 items-center gap-2">
          <button class="inline-flex h-[34px] items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-all" :class="filterStarred ? 'border-yellow-200 bg-yellow-50 text-yellow-700' : 'border-gray-200 bg-white text-gray-700 hover:border-yellow-300 hover:text-yellow-600'" @click="filterStarred = !filterStarred">
            <Star class="h-4 w-4" :class="filterStarred ? 'fill-yellow-500 text-yellow-500' : ''" />仅看收藏
          </button>
          <button class="inline-flex h-[34px] items-center gap-1.5 rounded-md border px-3 text-[13px] font-medium transition-all" :class="statsOpen ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-gray-200 bg-white text-gray-700 hover:border-blue-300 hover:text-blue-600'" @click="statsOpen = !statsOpen">
            <BarChart3 class="h-4 w-4" />金额统计
          </button>
          <div v-if="statsOpen" class="absolute right-0 top-full z-[100] mt-2 w-[520px] overflow-hidden rounded-xl border border-gray-100 bg-white p-1 shadow-xl">
            <div class="flex items-center justify-between border-b border-gray-50 px-3 py-2.5">
              <span class="text-[13px] font-bold text-gray-800">金额统计 (万元)</span>
              <button class="text-gray-400 hover:text-gray-600" @click="statsOpen = false"><X class="h-3.5 w-3.5" /></button>
            </div>
            <div class="p-1">
              <table class="w-full select-none border-collapse text-[12px]">
                <thead>
                  <tr class="border-b border-gray-100 font-medium text-gray-500">
                    <th class="w-[130px] py-2 pl-2 pr-1 text-center font-medium">阶段</th>
                    <th class="w-[110px] px-2 py-2 text-center font-medium">合计</th>
                    <th class="w-[120px] px-2 py-2 text-center font-medium">我方主动</th>
                    <th class="w-[120px] px-2 py-2 text-center font-medium">我方被动</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in statsData" :key="item.stage" class="cursor-pointer border-b border-gray-50 transition-colors last:border-0" :class="selectedStatsStages.has(item.stage) ? 'hover:bg-blue-50/50' : 'bg-gray-50/30 opacity-60 hover:opacity-75'" @click="toggleStatsStage(item.stage)">
                    <td class="flex items-center justify-center gap-2 py-2 pl-2 pr-1">
                      <div class="flex h-3.5 w-3.5 items-center justify-center rounded border" :class="selectedStatsStages.has(item.stage) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white'">
                        <Check v-if="selectedStatsStages.has(item.stage)" class="h-2.5 w-2.5" />
                      </div>
                      <span :class="selectedStatsStages.has(item.stage) ? 'font-medium text-gray-700' : 'text-gray-400'">{{ item.stage }}</span>
                    </td>
                    <td class="px-2 py-2 text-right font-mono" :class="selectedStatsStages.has(item.stage) ? 'text-gray-800' : 'text-gray-400'">{{ (item.totalOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2 text-right font-mono" :class="selectedStatsStages.has(item.stage) && splitStageHeaderAmountStages.has(item.stage) ? 'text-gray-800' : 'text-gray-300'">{{ splitStageHeaderAmountStages.has(item.stage) ? (item.activeOurAmount / 10000).toFixed(2) : '-' }}</td>
                    <td class="px-2 py-2 text-right font-mono" :class="selectedStatsStages.has(item.stage) && splitStageHeaderAmountStages.has(item.stage) ? 'text-gray-800' : 'text-gray-300'">{{ splitStageHeaderAmountStages.has(item.stage) ? (item.passiveOurAmount / 10000).toFixed(2) : '-' }}</td>
                  </tr>
                </tbody>
                <tfoot class="sticky bottom-0 border-t-2 border-gray-100 bg-gray-50/50">
                  <tr>
                    <td class="py-2.5 pl-2 pr-1 text-center text-[13px] font-bold text-gray-800">合计 ({{ selectedStatsStages.size }}项)</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-blue-600">{{ (totalOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-blue-600">{{ (totalActiveOurAmount / 10000).toFixed(2) }}</td>
                    <td class="px-2 py-2.5 text-right font-mono text-[13px] font-bold text-sky-600">{{ (totalPassiveOurAmount / 10000).toFixed(2) }}</td>
                  </tr>
                </tfoot>
              </table>
            </div>
          </div>
        </div>
      </div>
      <div v-if="isOpportunityBoardPage()" class="mt-2 flex flex-wrap items-center justify-end gap-2 text-xs text-slate-600" role="group" aria-label="商机卡片显示设置">
        <button type="button" class="inline-flex h-7 items-center gap-1.5 rounded-md border border-slate-200 px-2 hover:bg-slate-50"
          :aria-pressed="boardCardSettings.lockedWidth !== null" @click="toggleBoardCardLock">
          <component :is="boardCardSettings.lockedWidth !== null ? Lock : Unlock" class="h-3.5 w-3.5" aria-hidden="true" />
          {{ boardCardSettings.lockedWidth !== null ? '解锁' : '锁定' }}
        </button>
        <label class="inline-flex items-center gap-2 rounded-md border border-slate-200 px-2 py-1">
          <span>卡片大小</span><span aria-hidden="true">小</span>
          <input type="range" class="w-24 accent-blue-600" :min="boardCardMinScale" :max="boardCardMaxScale" :value="boardCardScale"
            :disabled="boardCardSettings.lockedWidth !== null" aria-label="商机卡片大小" :aria-valuetext="`${boardCardScale}%`"
            @input="resizeBoardCards($event)" @change="resizeBoardCards($event, true)" />
          <span aria-hidden="true">大</span><output aria-hidden="true" class="min-w-8 text-right tabular-nums">{{ boardCardScale }}%</output>
        </label>
        <button type="button" class="h-7 rounded-md border border-slate-200 px-2 hover:bg-slate-50 aria-pressed:border-blue-200 aria-pressed:bg-blue-50 disabled:opacity-50"
          :disabled="boardCardSettings.lockedWidth !== null" :aria-pressed="boardCardSettings.fit" @click="toggleBoardCardFit">适应窗口</button>
        <span v-if="boardCardSettingsError" role="status">未能保存卡片设置</span>
      </div>
    </div>

    <div v-if="isOpportunityListPage()" class="customer-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
      <div v-if="crmError && !selectedOpp" class="mx-3 mt-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ crmError }}</div>
      <div v-if="!isProcurementConvertedPage() && opportunityRecycleError" class="mx-3 mt-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ opportunityRecycleError }}</div>
      <div v-if="!isProcurementConvertedPage() && opportunityRecycleLoading" class="mx-3 mt-2 rounded-md border border-blue-100 bg-blue-50 px-3 py-2 text-xs font-medium text-blue-700">回收站加载中...</div>
      <div class="customer-list-toolbar flex items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
        <div class="min-w-0 flex items-center gap-3">
          <div class="text-sm font-semibold text-slate-800">{{ opportunityListTitle() }}</div>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <button v-if="oppListActiveFilterCount" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetOppListFilters">
            <X class="h-4 w-4" /> 重置
          </button>
          <button v-if="!opportunityRecycleMode && !isProcurementConvertedPage()" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 text-sm font-semibold text-slate-700 shadow-sm transition-colors hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="oppListExporting || !oppListFiltered.length" @click="exportOpportunityList">
            <Loader2 v-if="oppListExporting" class="h-4 w-4 animate-spin" />
            <Download v-else class="h-4 w-4" />
            {{ oppListExporting ? '导出中' : '导出' }}
          </button>
          <button v-if="!opportunityReadOnlyMode && !solutionOnlyMode && !isProcurementConvertedPage() && !isContractManagementPage()" :class="opportunityRecycleButtonClass" @click="toggleOpportunityRecycleMode">
            <Trash2 class="h-4 w-4" /> {{ opportunityRecycleMode ? '回收站已选中' : '回收站' }}
          </button>
          <button v-if="canCreateOpportunity && !opportunityRecycleMode && !isProcurementConvertedPage() && !isContractManagementPage()" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm text-white transition-colors hover:bg-blue-700" @click="startCreate">
            <Plus class="h-4 w-4" /> 新增商机
          </button>
        </div>
      </div>

      <div class="crm-opp-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="oppListDragStart" @mousemove="oppListDragMove" @mouseup="oppListDragEnd" @mouseleave="oppListDragEnd">
        <table class="visit-grid-table customer-list-table crm-opp-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: isContractManagementPage() ? '148.625rem' : '141.75rem' }">
          <colgroup>
            <col style="width:48px;min-width:48px" />
            <col style="width:220px;min-width:220px" />
            <col style="width:160px;min-width:160px" />
            <col style="width:190px;min-width:190px" />
            <col style="width:110px;min-width:110px" />
            <col style="width:130px;min-width:130px" />
            <col style="width:110px;min-width:110px" />
            <col v-if="isContractManagementPage()" style="width:110px;min-width:110px" />
            <col style="width:90px;min-width:90px" />
            <col style="width:110px;min-width:110px" />
            <col style="width:160px;min-width:160px" />
            <col style="width:100px;min-width:100px" />
            <col style="width:170px;min-width:170px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:90px;min-width:90px" />
            <col style="width:120px;min-width:120px" />
            <col style="width:220px;min-width:220px" />
          </colgroup>
          <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
            <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs uppercase tracking-wide text-gray-500">
              <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
              <th class="sticky left-[48px] z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">商机名称</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">合同编号</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">客户名称</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">阶段</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">部门</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">业务员</th>
              <th v-if="isContractManagementPage()" class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">商务</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">主被动</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">订单类型</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">项目销售内容</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">省份</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">项目时间</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">项目总金额</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">{{ isContractManagementPage() ? '我方合同金额' : '我方金额' }}</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">成功率</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">权重金额</th>
              <th class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 font-semibold">采购需求</th>
            </tr>
            <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
              <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
              <th class="sticky left-[48px] z-40 border-b border-r border-gray-100 bg-white px-2.5 py-1 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:220px;min-width:220px;max-width:220px">
                <div class="relative" @mousedown.stop @click.stop>
                  <input
                    v-model.trim="oppListFilters.name"
                    class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100"
                    :class="oppListFilters.name ? 'border-blue-300 bg-blue-50/60' : 'border-gray-200'"
                    aria-label="搜索商机名称"
                    @keydown.stop
                  />
                  <button
                    v-if="oppListFilters.name"
                    type="button"
                    class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-white hover:text-slate-600"
                    @click.stop="clearOppFilter('name')"
                  >
                    <X class="h-3 w-3" />
                  </button>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="relative" @mousedown.stop @click.stop>
                  <input
                    v-model.trim="oppListFilters.customer"
                    class="h-6 w-full rounded-md border bg-white px-2 pr-6 text-xs font-medium text-slate-700 outline-none transition-all placeholder:text-slate-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100"
                    :class="oppListFilters.customer ? 'border-blue-300 bg-blue-50/60' : 'border-gray-200'"
                    aria-label="搜索客户名称"
                    @keydown.stop
                  />
                  <button
                    v-if="oppListFilters.customer"
                    type="button"
                    class="absolute right-1 top-1/2 flex h-4 w-4 -translate-y-1/2 items-center justify-center rounded text-slate-400 hover:bg-white hover:text-slate-600"
                    @click.stop="clearOppFilter('customer')"
                  >
                    <X class="h-3 w-3" />
                  </button>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div v-if="isContractManagementPage()" class="h-6 w-full rounded-md border border-amber-100 bg-amber-50 px-2 text-center text-xs font-semibold leading-6 text-amber-700">
                  {{ contractManagementStage() }}
                </div>
                <div v-else class="crm-opp-filter relative" data-opp-filter-key="stage" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('stage')" @click="toggleOppFilter('stage')">
                    <span class="crm-filter-value">{{ oppListStageFilterLabel() }}</span>
                    <span v-if="oppListStageValues().length" class="crm-filter-clear" @click.stop="clearOppFilter('stage')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'stage'" class="absolute left-0 top-full z-[120] mt-1 w-[176px] rounded-lg border border-slate-200 bg-white p-1.5 shadow-xl">
                    <button
                      type="button"
                      class="mb-1 flex h-8 w-full items-center gap-2 rounded-md border px-2 text-xs font-semibold text-slate-950 transition-colors"
                      :class="oppListAllStagesSelected() ? 'border-blue-200 bg-blue-50/80 hover:bg-blue-100/80' : 'border-slate-200 bg-slate-100 hover:bg-slate-200'"
                      @click="toggleOppListAllStages"
                    >
                      <span
                        class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border bg-transparent"
                        :class="oppListAllStagesSelected() ? 'border-blue-600 text-blue-600' : 'border-slate-950 text-transparent'"
                      >
                        <Check class="h-3 w-3" />
                      </span>
                      <span class="truncate">全部</span>
                    </button>
                    <button
                      v-for="option in oppListOptions.stage"
                      :key="option.value"
                      type="button"
                      class="mb-1 flex h-8 w-full items-center gap-2 rounded-md border px-2 text-xs font-semibold text-slate-950 transition-colors last:mb-0"
                      :class="oppListStageSelected(option.value) ? 'border-blue-200 bg-blue-50/80 hover:bg-blue-100/80' : 'border-slate-200 bg-slate-100 hover:bg-slate-200'"
                      @click="toggleOppListStage(option.value)"
                    >
                      <span
                        class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border bg-transparent"
                        :class="oppListStageSelected(option.value) ? 'border-blue-600 text-blue-600' : 'border-slate-950 text-transparent'"
                      >
                        <Check class="h-3 w-3" />
                      </span>
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="dept" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('dept')" @click="toggleOppFilter('dept')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('dept', '') }}</span>
                    <span v-if="oppListFilters.dept" class="crm-filter-clear" @click.stop="clearOppFilter('dept')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'dept'" class="crm-filter-menu w-[150px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.dept" class="crm-filter-search" placeholder="搜索部门" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'dept')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('dept')" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': (oppFilterActiveIndex.dept || 0) === index }" @click="selectOppFilter('dept', option)">
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                    <div v-if="!filteredOppFilterOptions('dept').length" class="crm-filter-empty">无匹配部门</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="owner" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('owner')" @click="toggleOppFilter('owner')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('owner', '') }}</span>
                    <span v-if="oppListFilters.owner" class="crm-filter-clear" @click.stop="clearOppFilter('owner')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'owner'" class="crm-filter-menu w-[132px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.owner" class="crm-filter-search" placeholder="搜索业务员" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'owner')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('owner')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': (oppFilterActiveIndex.owner || 0) === index }" @click="selectOppFilter('owner', option)">{{ option.label }}</button>
                    <div v-if="!filteredOppFilterOptions('owner').length" class="crm-filter-empty">无匹配人员</div>
                  </div>
                </div>
              </th>
              <th v-if="isContractManagementPage()" class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="businessUserId" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('businessUserId')" @click="toggleOppFilter('businessUserId')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('businessUserId', '') }}</span>
                    <span v-if="oppListFilters.businessUserId" class="crm-filter-clear" @click.stop="clearOppFilter('businessUserId')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'businessUserId'" class="crm-filter-menu w-[132px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.businessUserId" class="crm-filter-search" placeholder="搜索商务" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'businessUserId')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('businessUserId')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': (oppFilterActiveIndex.businessUserId || 0) === index }" @click="selectOppFilter('businessUserId', option)">{{ option.label }}</button>
                    <div v-if="!filteredOppFilterOptions('businessUserId').length" class="crm-filter-empty">无匹配商务</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="projectSituation" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('projectSituation')" @click="toggleOppFilter('projectSituation')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('projectSituation', '') }}</span>
                    <span v-if="oppListFilters.projectSituation" class="crm-filter-clear" @click.stop="clearOppFilter('projectSituation')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'projectSituation'" class="crm-filter-menu w-[96px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.projectSituation" class="crm-filter-search" placeholder="搜索类型" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'projectSituation')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('projectSituation')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': (oppFilterActiveIndex.projectSituation || 0) === index }" @click="selectOppFilter('projectSituation', option)">{{ option.label }}</button>
                    <div v-if="!filteredOppFilterOptions('projectSituation').length" class="crm-filter-empty">无匹配类型</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="orderType" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('orderType')" @click="toggleOppFilter('orderType')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('orderType', '') }}</span>
                    <span v-if="oppListFilters.orderType" class="crm-filter-clear" @click.stop="clearOppFilter('orderType')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'orderType'" class="crm-filter-menu w-[132px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.orderType" class="crm-filter-search" placeholder="搜索订单类型" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'orderType')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('orderType')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': (oppFilterActiveIndex.orderType || 0) === index }" @click="selectOppFilter('orderType', option)">{{ option.label }}</button>
	                    <div v-if="!filteredOppFilterOptions('orderType').length" class="crm-filter-empty">无匹配类型</div>
	                  </div>
	                </div>
	              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="integrationWorkPreset" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('integrationWorkPreset')" @click="toggleOppFilter('integrationWorkPreset')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('integrationWorkPreset', '') }}</span>
                    <span v-if="oppListFilters.integrationWorkPreset" class="crm-filter-clear" @click.stop="clearOppFilter('integrationWorkPreset')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'integrationWorkPreset'" class="crm-filter-menu w-[172px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.integrationWorkPreset" class="crm-filter-search" placeholder="搜索集成工作" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'integrationWorkPreset')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('integrationWorkPreset')" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': (oppFilterActiveIndex.integrationWorkPreset || 0) === index }" @click="selectOppFilter('integrationWorkPreset', option)">
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                    <div v-if="!filteredOppFilterOptions('integrationWorkPreset').length" class="crm-filter-empty">无匹配组合</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1">
                <div class="crm-opp-filter relative" data-opp-filter-key="province" @mousedown.stop @click.stop>
                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="oppFilterButtonClass('province')" @click="toggleOppFilter('province')">
                    <span class="crm-filter-value">{{ oppFilterDisplay('province', '') }}</span>
                    <span v-if="oppListFilters.province" class="crm-filter-clear" @click.stop="clearOppFilter('province')">×</span>
                  </button>
                  <div v-if="oppFilterOpen === 'province'" class="crm-filter-menu w-[150px]">
                    <div class="crm-filter-search-wrap">
                      <input v-model.trim="oppFilterSearch.province" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'province')" />
                    </div>
                    <button v-for="(option, index) in filteredOppFilterOptions('province')" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': (oppFilterActiveIndex.province || 0) === index }" @click="selectOppFilter('province', option)">
                      <span class="truncate">{{ option.label }}</span>
                    </button>
                    <div v-if="!filteredOppFilterOptions('province').length" class="crm-filter-empty">无匹配省份</div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2 py-1">
                <div class="flex items-center justify-center gap-1">
                  <div class="crm-opp-filter relative" data-opp-filter-key="year" @mousedown.stop @click.stop>
                    <button type="button" class="crm-filter-trigger h-6 w-[76px] px-2 text-xs" :class="oppFilterButtonClass('year')" @click="toggleOppFilter('year')">
                      <span class="crm-filter-value">{{ oppFilterDisplay('year', '年份') }}</span>
                      <span v-if="oppListFilters.year" class="crm-filter-clear" @click.stop="clearOppFilter('year')">×</span>
                    </button>
                    <div v-if="oppFilterOpen === 'year'" class="crm-filter-menu w-[96px]">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="oppFilterSearch.year" class="crm-filter-search" placeholder="搜索年份" @click.stop @mousedown.stop @keydown="onOppFilterKeydown($event, 'year')" />
                      </div>
                      <button v-for="(option, index) in filteredOppFilterOptions('year')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': (oppFilterActiveIndex.year || 0) === index }" @click="selectOppFilter('year', option)">{{ option.label }}</button>
                      <div v-if="!filteredOppFilterOptions('year').length" class="crm-filter-empty">无匹配年份</div>
                    </div>
                  </div>
                  <div class="crm-opp-filter relative" data-opp-filter-key="month" @mousedown.stop @click.stop>
                    <button type="button" class="crm-filter-trigger h-6 w-[74px] px-2 text-xs disabled:cursor-not-allowed disabled:opacity-50" :disabled="!oppListFilters.year" :class="oppFilterButtonClass('month')" @click="toggleOppFilter('month')">
                      <span class="crm-filter-value">{{ oppFilterDisplay('month', '月份') }}</span>
                      <span v-if="oppListMonthValues().length" class="crm-filter-clear" @click.stop="clearOppFilter('month')">×</span>
                    </button>
                    <div v-if="oppFilterOpen === 'month'" class="absolute right-0 top-full z-[120] mt-1 w-[176px] rounded-lg border border-slate-200 bg-white p-1.5 shadow-xl">
                      <button
                        type="button"
                        class="mb-1 flex h-8 w-full items-center gap-2 rounded-md border px-2 text-xs font-semibold text-slate-950 transition-colors"
                        :class="oppListAllMonthsSelected() ? 'border-blue-200 bg-blue-50/80 hover:bg-blue-100/80' : 'border-slate-200 bg-slate-100 hover:bg-slate-200'"
                        @click="toggleOppListAllMonths"
                      >
                        <span
                          class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border bg-transparent"
                          :class="oppListAllMonthsSelected() ? 'border-blue-600 text-blue-600' : 'border-slate-950 text-transparent'"
                        >
                          <Check class="h-3 w-3" />
                        </span>
                        <span class="truncate">全部</span>
                      </button>
                      <div class="grid grid-cols-3 gap-1">
                        <button
                          v-for="option in oppListOptions.month"
                          :key="option.value"
                          type="button"
                          class="flex h-8 items-center justify-center gap-1.5 rounded-md border px-1 text-xs font-semibold text-slate-950 transition-colors"
                          :class="oppListMonthSelected(option.value) ? 'border-blue-200 bg-blue-50/80 hover:bg-blue-100/80' : 'border-slate-200 bg-slate-100 hover:bg-slate-200'"
                          @click="toggleOppListMonth(option.value)"
                        >
                          <span
                            class="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border bg-transparent"
                            :class="oppListMonthSelected(option.value) ? 'border-blue-600 text-blue-600' : 'border-slate-950 text-transparent'"
                          >
                            <Check class="h-3 w-3" />
                          </span>
                          <span>{{ option.label }}</span>
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
              <th class="border-b border-gray-100 bg-white px-2.5 py-1"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!oppListPaged.length">
              <td :colspan="isContractManagementPage() ? 18 : 17" class="px-4 py-16 text-center text-sm text-slate-400">{{ opportunityListEmptyText() }}</td>
            </tr>
            <tr v-for="(row, idx) in oppListPaged" :key="row.opp.id" class="customer-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40" @click="openOppListRow($event, row)">
              <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (oppListSafePage - 1) * 20 + idx + 1 }}</td>
              <td class="sticky left-[48px] z-20 border-r border-gray-50 bg-white px-3 py-2 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:220px;min-width:220px;max-width:220px">
                <div class="relative pr-5">
	                  <div class="crm-line-clamp-3 break-words text-[13px] font-semibold leading-5 text-blue-700" :title="row.effective.name">{{ row.effective.name }}</div>
	                  <button
	                        v-if="canEditOpportunityRecord(row.opp)"
		                    data-opp-star-button
	                    class="absolute -right-2 -top-2 flex h-9 w-9 items-center justify-center rounded-full text-gray-300 transition-colors hover:bg-gray-100 hover:text-yellow-400"
	                    @pointerdown.stop="stopOpportunityCardAction"
	                    @pointerup.stop="stopOpportunityCardAction"
	                    @mousedown.stop="stopOpportunityCardAction"
	                    @mouseup.stop="stopOpportunityCardAction"
	                    @click.stop.prevent="handleOpportunityStarClick($event, row.opp.id)"
	                  >
                    <Star class="h-4 w-4" :class="row.opp.starred ? 'fill-yellow-400 text-yellow-400' : ''" />
                  </button>
                  <button v-if="!isContractManagementPage() && canApplySpecialPrice(row.opp)" type="button"
                    class="mt-0.5 text-xs font-medium text-blue-700 hover:underline" @click.stop.prevent="openSpecialPrice(row.opp)">特价申请</button>
                </div>
              </td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3 break-all" :title="String(row.effective.contractNo || '').trim() || '-'">{{ String(row.effective.contractNo || '').trim() || '-' }}</div></td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3 break-words" :title="opportunityCustomerDisplayName(row.opp)">{{ opportunityCustomerDisplayName(row.opp) }}</div></td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ row.stage }}</td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600" :title="row.derived.dept || '-'">{{ row.derived.dept || '-' }}</td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ row.derived.owner || '-' }}</td>
              <td v-if="isContractManagementPage()" class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ businessUserNameForOpportunityRow(row) }}</td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center">
                <span class="inline-flex min-h-6 max-w-full items-center justify-center whitespace-normal break-words rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-4" :class="projectSituationBadge(row.opp).class">{{ projectSituationBadge(row.opp).label }}</span>
              </td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center">
                <span class="inline-flex min-h-6 max-w-full items-center justify-center whitespace-normal break-words rounded-full border px-2.5 py-0.5 text-xs font-semibold leading-4" :class="orderTypeBadge(row.opp).class">{{ orderTypeBadge(row.opp).label }}</span>
              </td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ integrationWorkPresetDisplay(row.effective) }}</td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ row.derived.province || '-' }}</td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ row.effective.projectTime || '-' }}</td>
              <td class="whitespace-normal break-all px-3 py-2 text-right font-medium tabular-nums text-gray-600">¥{{ formatInteger(row.effective.totalAmount) }}</td>
              <td class="whitespace-normal break-all px-3 py-2 text-right font-medium tabular-nums text-blue-600">¥{{ formatInteger(row.effective.ourAmount) }}</td>
              <td class="whitespace-normal break-words px-2.5 py-2 text-center text-gray-600">{{ row.effective.probability || 0 }}%</td>
              <td class="whitespace-normal break-all px-3 py-2 text-right font-medium tabular-nums text-emerald-600">¥{{ formatInteger((row.effective.ourAmount || 0) * ((row.effective.probability || 0) / 100)) }}</td>
              <td class="px-2.5 py-2 text-gray-600"><div class="crm-line-clamp-3 break-words" :title="row.effective.purchaseNeed || '-'">{{ row.effective.purchaseNeed || '-' }}</div></td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
        <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ oppListFiltered.length }}</span> 条 · 每页 20 条</div>
        <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
          <button class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="oppListSafePage <= 1" @click="oppListPage = Math.max(1, oppListPage - 1)">上一页</button>
          <template v-for="(p, i) in rowNumbers(oppListTotalPages, oppListSafePage)" :key="`${p}-${i}`">
            <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-slate-400">...</span>
            <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === oppListSafePage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'" @click="oppListPage = p">{{ p }}</button>
          </template>
          <button class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="oppListSafePage >= oppListTotalPages" @click="oppListPage = Math.min(oppListTotalPages, oppListPage + 1)">下一页</button>
        </div>
      </div>
    </div>

    <div v-else-if="isProcurementInfoPage()" class="customer-list-panel flex h-full min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
      <div v-if="procurementInfoError" class="mx-3 mt-2 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ procurementInfoError }}</div>
      <div class="customer-list-toolbar flex items-center gap-3 border-b border-slate-200 px-3 py-2">
        <div class="flex min-w-0 flex-1 items-center justify-between gap-3">
          <div class="min-w-0 flex items-center gap-3">
            <div class="text-sm font-semibold text-slate-800">招采情报</div>
            <div class="hidden text-xs text-slate-500 sm:block">采购预公告、采购公告、采购结果</div>
          </div>
          <div class="flex min-w-0 shrink-0 items-center gap-2">
            <select
              v-if="!procurementMyPending"
              v-model="procurementInfoProcessFilter"
              aria-label="处理状态"
              class="h-8 shrink-0 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-700 outline-none transition-colors hover:border-slate-300 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
              @change="reloadProcurementInfoFromFirstPage"
            >
              <option value="招采情报池">待处理</option>
              <option value="无关联信息">无关联信息</option>
            </select>
            <div class="flex h-8 w-[260px] items-center gap-2 rounded-md border border-slate-200 bg-white px-2.5 transition-all focus-within:border-blue-400 focus-within:ring-[2px] focus-within:ring-blue-100" :class="procurementInfoSearch ? 'border-blue-200 bg-blue-50/40' : ''">
              <Search class="h-3.5 w-3.5 shrink-0" :class="procurementInfoSearch ? 'text-blue-500' : 'text-slate-400'" />
              <input v-model.trim="procurementInfoSearch" class="min-w-0 flex-1 bg-transparent text-xs font-medium text-slate-800 outline-none placeholder:font-normal placeholder:text-slate-400" placeholder="搜索标题、采购人、项目编号..." />
              <button v-if="procurementInfoSearch" type="button" class="shrink-0 text-slate-400 hover:text-slate-600" @click="procurementInfoSearch = ''">
                <X class="h-3.5 w-3.5" />
              </button>
            </div>
            <button v-if="procurementInfoActiveFilterCount" class="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-amber-400 bg-amber-500 px-3 text-sm font-semibold text-white shadow-sm transition-colors hover:border-amber-500 hover:bg-amber-600" @click="resetProcurementInfoFilters">
              <X class="h-4 w-4" /> 重置
            </button>
            <button class="flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60" :disabled="procurementInfoLoading" @click="loadProcurementInfoTable">
              <RotateCcw class="h-4 w-4" /> {{ procurementInfoLoading ? '加载中' : '刷新' }}
            </button>
          </div>
        </div>
      </div>

      <div class="flex min-h-0 flex-1 overflow-hidden bg-white">
        <div class="flex min-w-0 flex-1 flex-col overflow-hidden">
	      <div class="crm-procurement-list-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing" style="scrollbar-width:none" @mousedown="procurementInfoDragStart" @mousemove="procurementInfoDragMove" @mouseup="procurementInfoDragEnd" @mouseleave="procurementInfoDragEnd">
	        <table class="visit-grid-table customer-list-table crm-procurement-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" :style="{ minWidth: `${procurementInfoTableMinWidth}px` }">
	          <colgroup>
	            <col style="width:48px;min-width:48px" />
	            <col
	              v-for="column in procurementInfoDbColumns"
	              :key="column.key"
	              :style="{ width: `${column.width}px`, minWidth: `${column.width}px` }"
	            />
	            <col :style="{ width: `${procurementInfoActionColumnWidth}px`, minWidth: `${procurementInfoActionColumnWidth}px` }" />
	          </colgroup>
	          <thead class="sticky top-0 z-30 bg-white shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
	            <tr class="border-b border-gray-100 bg-gray-50 text-center text-xs text-gray-500">
	              <th class="sticky left-0 z-40 whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-1 py-1.5 text-center font-semibold shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px">序号</th>
	              <th
	                v-for="column in procurementInfoDbColumns"
	                :key="column.key"
	                class="whitespace-nowrap border-b border-r border-gray-100 bg-gray-50 px-2.5 py-1.5 text-center font-semibold"
	                :class="column.sticky ? 'sticky left-[48px] z-40 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]' : ''"
	                :style="column.sticky ? { width: `${column.width}px`, minWidth: `${column.width}px`, maxWidth: `${column.width}px` } : null"
	              >
	                {{ column.label }}
	              </th>
	              <th
	                class="sticky right-0 z-40 whitespace-nowrap border-b border-l border-gray-100 bg-gray-50 px-2.5 py-1.5 text-center font-semibold shadow-[-4px_0_12px_-4px_rgba(0,0,0,0.08)]"
	                :style="{ width: `${procurementInfoActionColumnWidth}px`, minWidth: `${procurementInfoActionColumnWidth}px`, maxWidth: `${procurementInfoActionColumnWidth}px` }"
	              >
	                操作
	              </th>
	            </tr>
	            <tr class="border-b border-gray-100 bg-white text-center text-xs text-gray-500">
	              <th class="sticky left-0 z-40 border-b border-r border-gray-100 bg-white px-1 py-1 text-center shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]" style="width:48px;min-width:48px;max-width:48px"></th>
	              <th
	                v-for="column in procurementInfoDbColumns"
	                :key="`filter-${column.key}`"
	                class="border-b border-r border-gray-100 bg-white px-2.5 py-1 text-left text-[11px] font-medium text-slate-400"
	                :class="column.sticky ? 'sticky left-[48px] z-40 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]' : ''"
	                :style="{ width: `${column.width}px`, minWidth: `${column.width}px`, maxWidth: `${column.width}px` }"
	              >
	                <div v-if="column.key === 'title'" class="flex h-6 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2 focus-within:border-blue-400 focus-within:ring-[2px] focus-within:ring-blue-100" @mousedown.stop @click.stop>
	                  <Search class="h-3 w-3 shrink-0 text-slate-400" />
	                  <input v-model.trim="procurementInfoColumnFilters.title" class="min-w-0 flex-1 bg-transparent text-[11px] font-semibold text-slate-700 outline-none placeholder:font-normal placeholder:text-slate-400" placeholder="搜索标题" />
	                  <button v-if="procurementInfoColumnFilters.title" type="button" class="shrink-0 text-slate-400 hover:text-slate-600" @click.stop="clearProcurementInfoColumnFilter('title')">
	                    <X class="h-3 w-3" />
	                  </button>
	                </div>
	                <div v-else-if="column.key === 'ann_type'" class="grid grid-cols-2 gap-1.5">
	                  <div :ref="el => setProcurementInfoFilterRef('firstAnnType', el)" class="crm-procurement-filter relative min-w-0" @mousedown.stop @click.stop>
	                    <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': procurementInfoColumnFilters.firstAnnType, 'is-open': procurementInfoFilterOpen === 'firstAnnType' }" @mousedown.stop @click="toggleProcurementInfoFilter('firstAnnType')">
	                      <span class="crm-filter-value">{{ procurementInfoOptionLabel(procurementInfoColumnFilters.firstAnnType, '一级') }}</span>
	                      <span v-if="procurementInfoColumnFilters.firstAnnType" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('firstAnnType')">x</span>
	                    </button>
	                    <div v-if="procurementInfoFilterOpen === 'firstAnnType'" class="crm-filter-menu w-[150px]">
	                      <div class="crm-filter-search-wrap">
	                        <input ref="procurementFirstAnnTypeSearchInput" v-model.trim="procurementInfoFilterSearch.firstAnnType" class="crm-filter-search" placeholder="搜索一级" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'firstAnnType')" />
	                      </div>
	                      <button v-for="(option, index) in filteredProcurementFirstAnnTypeOptions" :key="option" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': procurementInfoFilterActiveIndex.firstAnnType === index }" @click="setProcurementInfoColumnFilter('firstAnnType', option)">
	                        <span class="truncate">{{ option }}</span>
	                      </button>
	                      <div v-if="!filteredProcurementFirstAnnTypeOptions.length" class="crm-filter-empty">无匹配类型</div>
	                    </div>
	                  </div>
	                  <div :ref="el => setProcurementInfoFilterRef('secondAnnType', el)" class="crm-procurement-filter relative min-w-0" @mousedown.stop @click.stop>
	                    <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs disabled:cursor-not-allowed disabled:opacity-50" :disabled="!procurementInfoColumnFilters.firstAnnType" :class="{ 'is-active': procurementInfoColumnFilters.secondAnnType, 'is-open': procurementInfoFilterOpen === 'secondAnnType' }" @mousedown.stop @click="toggleProcurementInfoFilter('secondAnnType')">
	                      <span class="crm-filter-value">{{ procurementInfoOptionLabel(procurementInfoColumnFilters.secondAnnType, '二级') }}</span>
	                      <span v-if="procurementInfoColumnFilters.secondAnnType" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('secondAnnType')">x</span>
	                    </button>
	                    <div v-if="procurementInfoFilterOpen === 'secondAnnType'" class="crm-filter-menu w-[150px]" style="left:auto;right:0">
	                      <div class="crm-filter-search-wrap">
	                        <input ref="procurementSecondAnnTypeSearchInput" v-model.trim="procurementInfoFilterSearch.secondAnnType" class="crm-filter-search" placeholder="搜索二级" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'secondAnnType')" />
	                      </div>
	                      <button v-for="(option, index) in filteredProcurementSecondAnnTypeOptions" :key="option" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': procurementInfoFilterActiveIndex.secondAnnType === index }" @click="setProcurementInfoColumnFilter('secondAnnType', option)">
	                        <span class="truncate">{{ option }}</span>
	                      </button>
	                      <div v-if="!filteredProcurementSecondAnnTypeOptions.length" class="crm-filter-empty">无匹配类型</div>
	                    </div>
	                  </div>
	                </div>
	                <div v-else-if="column.key === 'province_name'" :ref="el => setProcurementInfoFilterRef('province', el)" class="crm-procurement-filter relative" @mousedown.stop @click.stop>
	                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': procurementInfoColumnFilters.province, 'is-open': procurementInfoFilterOpen === 'province' }" @mousedown.stop @click="toggleProcurementInfoFilter('province')">
                    <span class="crm-filter-value">{{ procurementInfoColumnFilters.province ? provinceLabel(procurementInfoColumnFilters.province) : '省份' }}</span>
	                    <span v-if="procurementInfoColumnFilters.province" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('province')">x</span>
	                  </button>
	                  <div v-if="procurementInfoFilterOpen === 'province'" class="crm-filter-menu w-[150px]">
	                    <div class="crm-filter-search-wrap">
	                      <input ref="procurementProvinceSearchInput" v-model.trim="procurementInfoFilterSearch.province" class="crm-filter-search" placeholder="搜索省份" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'province')" />
	                    </div>
	                    <button v-for="(option, index) in filteredProcurementProvinceOptions" :key="option" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': procurementInfoFilterActiveIndex.province === index }" @click="setProcurementInfoColumnFilter('province', option)">
                      <span class="truncate" :title="option">{{ provinceLabel(option) }}</span>
	                    </button>
	                    <div v-if="!filteredProcurementProvinceOptions.length" class="crm-filter-empty">无匹配省份</div>
	                  </div>
	                </div>
	                <div v-else-if="column.key === 'related_user_names'" :ref="el => setProcurementInfoFilterRef('relatedUser', el)" class="crm-procurement-filter relative" @mousedown.stop @click.stop>
	                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :class="{ 'is-active': procurementInfoColumnFilters.relatedUserId, 'is-open': procurementInfoFilterOpen === 'relatedUser' }" @mousedown.stop @click="toggleProcurementInfoFilter('relatedUser')">
	                    <span class="crm-filter-value">{{ procurementRelatedUserFilterLabel() }}</span>
	                    <span v-if="procurementInfoColumnFilters.relatedUserId" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('relatedUser')">x</span>
	                  </button>
	                  <div v-if="procurementInfoFilterOpen === 'relatedUser'" class="crm-filter-menu w-[150px]">
	                    <div class="crm-filter-search-wrap">
	                      <input ref="procurementRelatedUserSearchInput" v-model.trim="procurementInfoFilterSearch.relatedUser" class="crm-filter-search" placeholder="搜索人员" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'relatedUser')" />
	                    </div>
	                    <button v-for="(option, index) in filteredProcurementRelatedUserOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': procurementInfoFilterActiveIndex.relatedUser === index }" @click="setProcurementInfoColumnFilter('relatedUser', option)">
	                      <span class="truncate" :title="option.label">{{ option.label }}</span>
	                    </button>
	                    <div v-if="!filteredProcurementRelatedUserOptions.length" class="crm-filter-empty">无匹配人员</div>
	                  </div>
	                </div>
	                <div v-else-if="column.key === 'pending_user_names'" :ref="el => setProcurementInfoFilterRef('pendingUser', el)" class="crm-procurement-filter relative" @mousedown.stop @click.stop>
	                  <button type="button" class="crm-filter-trigger h-6 w-full px-2 text-xs" :disabled="procurementMyPending" :class="{ 'is-active': procurementInfoColumnFilters.pendingUserId, 'is-open': procurementInfoFilterOpen === 'pendingUser', 'cursor-default': procurementMyPending }" @mousedown.stop @click="toggleProcurementInfoFilter('pendingUser')">
	                    <span class="crm-filter-value">{{ procurementPendingUserFilterLabel() }}</span>
	                    <span v-if="!procurementMyPending && procurementInfoColumnFilters.pendingUserId" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('pendingUser')">x</span>
	                  </button>
	                  <div v-if="!procurementMyPending && procurementInfoFilterOpen === 'pendingUser'" class="crm-filter-menu w-[150px]">
	                    <div class="crm-filter-search-wrap">
	                      <input ref="procurementPendingUserSearchInput" v-model.trim="procurementInfoFilterSearch.pendingUser" class="crm-filter-search" placeholder="搜索未处理销售" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'pendingUser')" />
	                    </div>
	                    <button v-for="(option, index) in filteredProcurementPendingUserOptions" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': procurementInfoFilterActiveIndex.pendingUser === index }" @click="setProcurementInfoColumnFilter('pendingUser', option)">
	                      <span class="truncate" :title="option.label">{{ option.label }}</span>
	                    </button>
	                    <div v-if="!filteredProcurementPendingUserOptions.length" class="crm-filter-empty">无匹配未处理销售</div>
	                  </div>
	                </div>
	                <div v-else-if="column.key === 'released_time'" class="flex items-center justify-center gap-1" @mousedown.stop @click.stop>
	                  <div :ref="el => setProcurementInfoFilterRef('releasedYear', el)" class="crm-procurement-filter relative" @mousedown.stop @click.stop>
	                    <button type="button" class="crm-filter-trigger h-6 w-[72px] px-1.5 text-xs" :class="{ 'is-active': procurementInfoColumnFilters.releasedYear, 'is-open': procurementInfoFilterOpen === 'releasedYear' }" @mousedown.stop @click="toggleProcurementInfoFilter('releasedYear')">
	                      <span class="crm-filter-value">{{ procurementDateFilterLabel(procurementInfoColumnFilters.releasedYear, '年') }}</span>
	                      <span v-if="procurementInfoColumnFilters.releasedYear" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('releasedYear')">x</span>
	                    </button>
	                    <div v-if="procurementInfoFilterOpen === 'releasedYear'" class="crm-filter-menu w-[82px]">
	                      <div class="crm-filter-search-wrap">
	                        <input ref="procurementReleasedYearSearchInput" v-model.trim="procurementInfoFilterSearch.releasedYear" class="crm-filter-search" placeholder="年份" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'releasedYear')" />
	                      </div>
	                      <button v-for="(option, index) in filteredProcurementReleasedYearOptions" :key="option" type="button" class="crm-filter-option" :class="{ 'is-selected': procurementInfoFilterActiveIndex.releasedYear === index }" @click="setProcurementInfoColumnFilter('releasedYear', option)">
	                        {{ option }}
	                      </button>
	                      <div v-if="!filteredProcurementReleasedYearOptions.length" class="crm-filter-empty">无匹配年份</div>
	                    </div>
	                  </div>
	                  <div :ref="el => setProcurementInfoFilterRef('releasedMonth', el)" class="crm-procurement-filter relative" @mousedown.stop @click.stop>
	                    <button type="button" class="crm-filter-trigger h-6 w-[42px] px-1 text-xs disabled:cursor-not-allowed disabled:opacity-50" :disabled="!procurementInfoColumnFilters.releasedYear" :class="{ 'is-active': procurementInfoColumnFilters.releasedMonth, 'is-open': procurementInfoFilterOpen === 'releasedMonth' }" @mousedown.stop @click="toggleProcurementInfoFilter('releasedMonth')">
	                      <span class="crm-filter-value">{{ procurementDateFilterLabel(procurementInfoColumnFilters.releasedMonth, '月') }}</span>
	                      <span v-if="procurementInfoColumnFilters.releasedMonth" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('releasedMonth')">x</span>
	                    </button>
	                    <div v-if="procurementInfoFilterOpen === 'releasedMonth'" class="crm-filter-menu w-[58px]">
	                      <div class="crm-filter-search-wrap">
	                        <input ref="procurementReleasedMonthSearchInput" v-model.trim="procurementInfoFilterSearch.releasedMonth" class="crm-filter-search" placeholder="月" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'releasedMonth')" />
	                      </div>
	                      <button v-for="(option, index) in filteredProcurementReleasedMonthOptions" :key="option" type="button" class="crm-filter-option" :class="{ 'is-selected': procurementInfoFilterActiveIndex.releasedMonth === index }" @click="setProcurementInfoColumnFilter('releasedMonth', option)">
	                        {{ option }}
	                      </button>
	                      <div v-if="!filteredProcurementReleasedMonthOptions.length" class="crm-filter-empty">无匹配月份</div>
	                    </div>
	                  </div>
	                  <div :ref="el => setProcurementInfoFilterRef('releasedDay', el)" class="crm-procurement-filter relative" @mousedown.stop @click.stop>
	                    <button type="button" class="crm-filter-trigger h-6 w-[42px] px-1 text-xs disabled:cursor-not-allowed disabled:opacity-50" :disabled="!procurementInfoColumnFilters.releasedMonth" :class="{ 'is-active': procurementInfoColumnFilters.releasedDay, 'is-open': procurementInfoFilterOpen === 'releasedDay' }" @mousedown.stop @click="toggleProcurementInfoFilter('releasedDay')">
	                      <span class="crm-filter-value">{{ procurementDateFilterLabel(procurementInfoColumnFilters.releasedDay, '日') }}</span>
	                      <span v-if="procurementInfoColumnFilters.releasedDay" class="crm-filter-clear" @click.stop="clearProcurementInfoColumnFilter('releasedDay')">x</span>
	                    </button>
	                    <div v-if="procurementInfoFilterOpen === 'releasedDay'" class="crm-filter-menu w-[58px]" style="left:auto;right:0">
	                      <div class="crm-filter-search-wrap">
	                        <input ref="procurementReleasedDaySearchInput" v-model.trim="procurementInfoFilterSearch.releasedDay" class="crm-filter-search" placeholder="日" @click.stop @mousedown.stop @keydown="onProcurementInfoFilterKeydown($event, 'releasedDay')" />
	                      </div>
	                      <button v-for="(option, index) in filteredProcurementReleasedDayOptions" :key="option" type="button" class="crm-filter-option" :class="{ 'is-selected': procurementInfoFilterActiveIndex.releasedDay === index }" @click="setProcurementInfoColumnFilter('releasedDay', option)">
	                        {{ option }}
	                      </button>
	                      <div v-if="!filteredProcurementReleasedDayOptions.length" class="crm-filter-empty">无匹配日期</div>
	                    </div>
	                  </div>
	                </div>
	                <span v-else class="block text-center text-slate-300">-</span>
	              </th>
	              <th
	                class="sticky right-0 z-40 border-b border-l border-gray-100 bg-white px-2.5 py-1 text-center text-[11px] font-medium text-slate-400 shadow-[-4px_0_12px_-4px_rgba(0,0,0,0.08)]"
	                :style="{ width: `${procurementInfoActionColumnWidth}px`, minWidth: `${procurementInfoActionColumnWidth}px`, maxWidth: `${procurementInfoActionColumnWidth}px` }"
	              >
	                网站
	              </th>
	            </tr>
	          </thead>
	          <tbody>
	            <tr v-if="!procurementInfoLoading && !procurementInfoRows.length">
	              <td :colspan="procurementInfoDbColumns.length + 2" class="px-4 py-16 text-center text-sm text-slate-400">暂无招采情报</td>
	            </tr>
	            <tr v-if="procurementInfoLoading && !procurementInfoRows.length">
	              <td :colspan="procurementInfoDbColumns.length + 2" class="px-4 py-16 text-center text-sm text-blue-600">招采情报加载中...</td>
	            </tr>
	            <tr v-for="(opp, idx) in procurementInfoRows" :key="opp.id" class="customer-list-row group cursor-pointer border-t border-gray-50 transition-colors hover:bg-blue-50/40" @click="openProcurementInfoRow($event, opp)">
	              <td class="sticky left-0 z-20 whitespace-nowrap border-r border-gray-50 bg-white px-1 py-2 text-center text-[11px] font-semibold text-slate-400 shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)] transition-colors group-hover:bg-blue-50/40" style="width:48px;min-width:48px;max-width:48px">{{ (procurementInfoSafePage - 1) * procurementInfoPageSize + idx + 1 }}</td>
	              <td
	                v-for="column in procurementInfoDbColumns"
	                :key="column.key"
	                class="border-r border-gray-50 px-2.5 py-2 text-gray-600 transition-colors group-hover:bg-blue-50/40"
	                :class="[column.numeric ? 'whitespace-nowrap text-right tabular-nums' : '', column.sticky ? 'sticky left-[48px] z-20 bg-white shadow-[4px_0_12px_-4px_rgba(0,0,0,0.05)]' : '']"
	                :style="{ width: `${column.width}px`, minWidth: `${column.width}px`, maxWidth: `${column.width}px` }"
	              >
	                <div v-if="column.key === 'ann_type'" class="grid grid-cols-2 divide-x divide-slate-100" :title="procurementInfoFieldValue(opp, column.key)">
	                  <div class="flex min-w-0 justify-center px-1">
	                    <span
	                      v-if="procurementInfoFieldValue(opp, 'first_ann_type_name') !== '-'"
	                      class="inline-flex max-w-full items-center rounded-full border px-2 py-0.5 text-[11px] font-bold leading-5"
	                      :class="procurementInfoFirstTypeBadgeClass(opp)"
	                    >
	                      {{ procurementInfoFieldValue(opp, 'first_ann_type_name') }}
	                    </span>
	                    <span v-else class="text-slate-400">-</span>
	                  </div>
	                  <div class="flex min-w-0 justify-center px-1">
	                    <span
	                      v-if="procurementInfoFieldValue(opp, 'second_ann_type_name') !== '-'"
	                      class="inline-flex max-w-full items-center rounded-full border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-bold leading-5 text-slate-600"
	                    >
	                      {{ procurementInfoFieldValue(opp, 'second_ann_type_name') }}
	                    </span>
	                    <span v-else class="text-slate-400">-</span>
	                  </div>
	                </div>
	                <div v-else-if="column.key === 'released_time'" class="whitespace-nowrap text-center text-[13px] font-bold text-slate-700" :title="procurementInfoFieldValue(opp, column.key)">
	                  {{ procurementInfoDateOnly(opp, column.key) }}
	                </div>
	                <div v-else-if="column.key === 'province_name'" class="text-center text-[12px] font-semibold text-slate-600" :title="procurementInfoFieldValue(opp, column.key)">
	                  {{ procurementInfoFieldValue(opp, column.key) }}
	                </div>
	                <div v-else-if="column.key === 'related_user_names'" class="flex max-h-11 flex-wrap items-center justify-center gap-1 overflow-hidden" :title="procurementInfoFieldValue(opp, column.key)">
	                  <span
	                    v-for="name in procurementInfoRelatedNames(opp)"
	                    :key="`${opp.id}-related-${name}`"
	                    class="inline-flex max-w-full items-center rounded-full border border-blue-100 bg-blue-50 px-1.5 py-0.5 text-[11px] font-bold leading-4 text-blue-600"
	                  >
	                    <span class="truncate">{{ name }}</span>
	                  </span>
	                  <span v-if="!procurementInfoRelatedNames(opp).length" class="text-xs text-slate-400">-</span>
	                </div>
	                <div v-else-if="column.key === 'pending_user_names'" class="flex max-h-11 flex-wrap items-center justify-center gap-1 overflow-hidden" :title="procurementInfoFieldValue(opp, column.key)">
	                  <span
	                    v-for="name in procurementInfoPendingNames(opp)"
	                    :key="`${opp.id}-pending-${name}`"
	                    class="inline-flex max-w-full items-center rounded-full border border-amber-100 bg-amber-50 px-1.5 py-0.5 text-[11px] font-bold leading-4 text-amber-700"
	                  >
	                    <span class="truncate">{{ name }}</span>
	                  </span>
	                  <span v-if="!procurementInfoPendingNames(opp).length" class="text-xs text-slate-400">-</span>
	                </div>
	                <a
	                  v-else-if="column.link && procurementInfoFieldValue(opp, column.key) !== '-'"
	                  :href="procurementInfoFieldValue(opp, column.key)"
	                  target="_blank"
	                  rel="noopener noreferrer"
	                  class="text-[12px] font-semibold leading-5 text-blue-600 hover:text-blue-700 hover:underline" :class="procurementMyPending ? 'crm-line-clamp-3' : 'crm-line-clamp-2'"
	                  :title="procurementInfoFieldValue(opp, column.key)"
	                  @click.stop
	                >
	                  {{ procurementInfoFieldValue(opp, column.key) }}
	                </a>
	                <div
	                  v-else-if="column.key === 'content'"
	                  class="crm-line-clamp-3 text-[12px] leading-5"
	                  :title="procurementInfoFieldValue(opp, column.key)"
	                >
	                  {{ procurementInfoFieldValue(opp, column.key) }}
	                </div>
	                <div v-else :class="[procurementMyPending ? 'crm-line-clamp-3' : 'crm-line-clamp-2', column.key === 'title' ? 'text-[13px] font-semibold leading-5 text-blue-700' : '']" :title="procurementInfoFieldValue(opp, column.key)">
	                  {{ procurementInfoFieldValue(opp, column.key) }}
	                </div>
	              </td>
	              <td
	                class="sticky right-0 z-20 border-l border-gray-100 bg-white px-2 py-2 text-center shadow-[-4px_0_12px_-4px_rgba(0,0,0,0.08)] transition-colors group-hover:bg-blue-50/40"
	                :style="{ width: `${procurementInfoActionColumnWidth}px`, minWidth: `${procurementInfoActionColumnWidth}px`, maxWidth: `${procurementInfoActionColumnWidth}px` }"
	              >
	                <div class="flex items-center justify-center gap-1.5">
	                  <a
	                    v-if="procurementInfoFieldValue(opp, 'announcement_url') !== '-'"
	                    :href="procurementInfoFieldValue(opp, 'announcement_url')"
	                    target="_blank"
	                    rel="noopener noreferrer"
	                    class="inline-flex h-7 items-center rounded-md border border-blue-100 bg-blue-50 px-2 text-[12px] font-bold text-blue-600 transition-colors hover:border-blue-200 hover:bg-blue-100"
	                    @mousedown.stop
	                    @click.stop
	                  >
	                    原网址
	                  </a>
	                  <span v-else class="inline-flex h-7 items-center rounded-md border border-slate-100 bg-slate-50 px-2 text-[12px] font-bold text-slate-300">原网址</span>
	                  <a
	                    v-if="procurementInfoFieldValue(opp, 'lecai_url') !== '-'"
	                    :href="procurementInfoFieldValue(opp, 'lecai_url')"
	                    target="_blank"
	                    rel="noopener noreferrer"
	                    class="inline-flex h-7 items-center rounded-md border border-emerald-100 bg-emerald-50 px-2 text-[12px] font-bold text-emerald-600 transition-colors hover:border-emerald-200 hover:bg-emerald-100"
	                    @mousedown.stop
	                    @click.stop
	                  >
	                    乐采
	                  </a>
	                  <span v-else class="inline-flex h-7 items-center rounded-md border border-slate-100 bg-slate-50 px-2 text-[12px] font-bold text-slate-300">乐采</span>
	                </div>
	              </td>
	            </tr>
	          </tbody>
	        </table>
	      </div>

      <div class="relative flex shrink-0 items-center justify-center rounded-b-xl border-t border-gray-100 bg-white px-4 py-2">
        <div class="absolute left-4 hidden text-xs text-gray-500 sm:block">共 <span class="font-medium text-gray-700">{{ procurementInfoTotal }}</span> 条 · 每页 {{ procurementInfoPageSize }} 条</div>
        <div class="flex items-center gap-1 rounded-md border border-gray-100 bg-gray-50 p-0.5">
          <button class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="procurementInfoSafePage <= 1 || procurementInfoLoading" @click="procurementInfoPage = Math.max(1, procurementInfoPage - 1)">上一页</button>
          <template v-for="(p, i) in rowNumbers(procurementInfoTotalPages, procurementInfoSafePage)" :key="`${p}-${i}`">
            <span v-if="p === '...'" class="px-1.5 py-1 text-xs text-slate-400">...</span>
            <button v-else class="min-w-[28px] rounded-[4px] px-1.5 py-1 text-xs font-medium transition-all" :class="p === procurementInfoSafePage ? 'bg-white text-blue-600 shadow-sm ring-1 ring-slate-200/50' : 'text-slate-600 hover:bg-white hover:text-blue-600'" :disabled="procurementInfoLoading" @click="procurementInfoPage = p">{{ p }}</button>
          </template>
          <button class="rounded-[4px] px-2.5 py-1 text-xs text-slate-600 transition-all hover:bg-white hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-40" :disabled="procurementInfoSafePage >= procurementInfoTotalPages || procurementInfoLoading" @click="procurementInfoPage = Math.min(procurementInfoTotalPages, procurementInfoPage + 1)">下一页</button>
        </div>
      </div>
        </div>
      </div>
    </div>

    <div v-else ref="scrollRef" class="pointer-events-auto relative -mx-2 flex min-h-0 flex-1 select-none gap-4 overflow-x-auto overflow-y-hidden px-2 pt-1 pb-1 scrollbar-none active:cursor-grabbing" style="scrollbar-width:none" @click.capture="captureCardClick" @pointerdown="cardPointerDown">
      <div v-if="isOpportunityBoardPage() && (stageDraftError || historicalDraftsError)" class="absolute inset-x-2 bottom-2 z-50 space-y-1">
        <div v-if="stageDraftError" role="alert" class="flex items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
          <span>{{ stageDraftError }}</span>
          <button type="button" class="rounded border border-red-200 bg-white px-2 py-1 font-semibold" @click.stop="reloadStageDrafts">重试读取商机草稿</button>
        </div>
        <div v-if="historicalDraftsError" role="alert" class="flex items-center justify-between gap-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
          <span>{{ historicalDraftsError }}</span>
          <button type="button" class="rounded border border-red-200 bg-white px-2 py-1 font-semibold" :disabled="historicalDraftsLoading" @click.stop="reloadHistoricalDrafts">重试读取合同草稿</button>
        </div>
      </div>
      <div v-if="crmError && !selectedOpp" role="alert" class="pointer-events-none absolute inset-x-2 top-2 z-20 rounded-md border border-red-100 bg-red-50/95 px-3 py-2 text-xs font-medium text-red-600 shadow-sm">{{ crmError }}</div>
      <div v-if="mallOpportunityAmountsLoading" role="status" class="sr-only">正在读取商城金额</div>
      <div v-if="mallOpportunityAmountsError" role="alert" class="pointer-events-auto absolute inset-x-2 z-50 flex items-center justify-between gap-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-800 shadow-sm" :class="crmError && !selectedOpp ? 'top-12' : 'top-2'">
        <span class="min-w-0 truncate">商城金额未加载：{{ mallOpportunityAmountsError }}</span>
        <button type="button" class="inline-flex shrink-0 items-center gap-1 rounded border border-amber-300 bg-white px-2 py-1 font-semibold hover:bg-amber-100" :disabled="mallOpportunityAmountsLoading" @click.stop="refreshMallOpportunityAmounts">
          <RotateCcw class="h-3.5 w-3.5" />重试
        </button>
      </div>
      <div v-for="group in grouped" :key="group.stage" :ref="el => setStageColumnRef(group.stage, el)" :data-opportunity-stage="group.stage" class="pointer-events-auto relative z-10 flex min-h-0 min-w-[320px] flex-1 flex-col gap-3 transition-all hover:z-[40]"
        :style="isOpportunityBoardPage() ? { width: `${boardCardWidth}px`, minWidth: `${boardCardWidth}px`, flex: 'none' } : undefined"
        @dragover="stageDraftDragOver($event, group.stage)" @drop="dropStageDraft($event, group.stage)">
        <div class="flex shrink-0 flex-col gap-2 rounded-xl border px-4 py-3 shadow-sm transition-all hover:shadow-md" :class="[group.style.border, group.style.bg, { 'ring-2 ring-inset ring-blue-600': draggingStageDraft && nextOpportunityBoardStage(draggingStageDraft.stage, draggingStageDraft.item) === group.stage }]">
          <div class="flex min-h-6 items-center gap-2">
            <span class="whitespace-nowrap text-[15px] font-bold" :class="group.style.text">{{ group.stage }}</span>
            <span class="shrink-0 rounded-full border bg-white/70 px-2 py-0.5 text-xs font-bold shadow-sm" :class="[group.style.text, group.style.border]">{{ isProcurementStage(group.stage) ? (procurementPoolState[group.stage]?.total || group.items.length) : group.items.length }}</span>
            <button
              v-if="isOpportunityBoardPage() && canCreateOpportunity && (group.stage === '已签合同' || (group.stage === '待审合同' && canUseQuickCards) || opportunityStageCreateOptions[group.stage])"
              type="button"
              :data-stage-add="group.stage"
              :aria-label="group.stage === '待审合同' ? '新增合同' : undefined"
              :title="group.stage === '待审合同' ? '新增合同' : undefined"
              :disabled="stageDraftLoading"
              class="ml-auto inline-flex h-6 shrink-0 items-center gap-1 whitespace-nowrap rounded border border-dashed border-slate-300 bg-white px-2 text-xs font-semibold text-slate-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600 disabled:cursor-wait disabled:opacity-50"
              @pointerdown.stop
              @mousedown.stop
              @click.stop="openBoardStageAdd(group.stage, $event)"
            >
              <Plus class="h-3.5 w-3.5" aria-hidden="true" />{{ group.stage === '已签合同' ? '新增已签合同' : group.stage === '待审合同' ? '新增' : opportunityStageCreateOptions[group.stage].label }}
            </button>
          </div>
	          <div class="flex min-h-6 items-center justify-between gap-1.5">
	            <div class="group relative ml-auto flex items-center">
	              <div
	                  v-if="splitStageHeaderAmountStages.has(group.stage)"
	                  class="whitespace-nowrap text-right font-mono text-sm font-bold text-gray-700 tabular-nums"
	                  :class="opportunitySuccessStages.has(group.stage) ? '' : 'cursor-help border-b border-dashed border-gray-400'"
	                  :aria-label="`${group.stage}合同金额合计`"
	                  :title="`${group.stage}合同金额合计`"
	                >
		                {{ stageExpectedOrderTotalText(group) }}
		              </div>
		              <span
                  v-else
                  class="whitespace-nowrap text-sm font-bold text-gray-700"
                  :class="!isProcurementStage(group.stage) && !opportunitySuccessStages.has(group.stage) && shouldShowStageHeaderHoverDetail(group.stage) ? 'cursor-help border-b border-dashed border-gray-400' : ''"
                >
		                {{ isProcurementStage(group.stage) ? `¥${(procurementGroupAmount(group.items) / 10000).toFixed(1)}万` : `¥${(stageHeaderAmountStats(group).totalOurAmount / 10000).toFixed(1)}万` }}
		              </span>
              <div v-if="!isProcurementStage(group.stage) && !opportunitySuccessStages.has(group.stage) && shouldShowStageHeaderHoverDetail(group.stage)" class="invisible absolute left-1/2 top-full z-[100] mt-2 origin-top -translate-x-1/2 scale-95 rounded-2xl border border-blue-100/80 bg-white p-4 text-[13px] text-gray-800 opacity-0 shadow-[0_8px_30px_rgb(0,0,0,0.12)] transition-all duration-300 group-hover:visible group-hover:scale-100 group-hover:opacity-100" :class="splitStageHeaderAmountStages.has(group.stage) ? 'w-80' : 'w-52'">
                <div class="relative z-10">
                  <div class="mb-3 flex items-center gap-1.5 border-b border-gray-100 pb-2.5 text-left font-bold text-gray-900">
                    <div class="h-1.5 w-1.5 rounded-full bg-blue-500" />
                    金额分布 (按成功率)
                  </div>
                  <div v-if="splitStageHeaderAmountStages.has(group.stage)" class="grid grid-cols-2 gap-3">
                    <div>
                      <div class="mb-2 text-center text-xs font-bold text-blue-600">主动</div>
                      <div class="space-y-2">
	                        <div v-for="p in stageProbabilityValues" :key="`active-${p}`" class="flex items-center justify-between">
	                          <span class="rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-500">{{ p }}%</span>
	                          <span class="text-xs font-semibold text-gray-700">¥{{ (stageProbabilitySituationAmount(group, p, '主动项目') / 10000).toFixed(1) }}万</span>
	                        </div>
                      </div>
                    </div>
                    <div>
                      <div class="mb-2 text-center text-xs font-bold text-orange-600">被动</div>
                      <div class="space-y-2">
	                        <div v-for="p in stageProbabilityValues" :key="`passive-${p}`" class="flex items-center justify-between">
	                          <span class="rounded-md bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-500">{{ p }}%</span>
	                          <span class="text-xs font-semibold text-gray-700">¥{{ (stageProbabilitySituationAmount(group, p, '被动项目') / 10000).toFixed(1) }}万</span>
	                        </div>
                      </div>
                    </div>
                  </div>
                  <div v-else class="space-y-2">
	                    <div v-for="p in stageProbabilityValues" :key="p" class="flex items-center justify-between">
	                      <span class="rounded-md bg-gray-50 px-2 py-0.5 text-[11px] font-medium text-gray-500">{{ p }}%</span>
	                      <span class="text-xs font-semibold text-gray-700">¥{{ (stageProbabilityAmount(group, p) / 10000).toFixed(1) }}万</span>
	                    </div>
                  </div>
                  <div class="mt-3.5 border-t border-gray-100/80 pt-3">
                    <div v-if="splitStageHeaderAmountStages.has(group.stage)" class="grid grid-cols-2 gap-3">
	                      <div class="rounded-xl border border-blue-100/50 bg-blue-50/80 px-3 py-2">
	                        <div class="text-[12px] font-bold text-blue-600">主动加权</div>
	                        <div class="mt-1 text-right text-[13px] font-bold text-blue-700">¥{{ (stageSituationWeightedAmount(group, '主动项目') / 10000).toFixed(1) }}万</div>
	                      </div>
	                      <div class="rounded-xl border border-orange-100/60 bg-orange-50/80 px-3 py-2">
	                        <div class="text-[12px] font-bold text-orange-600">被动加权</div>
	                        <div class="mt-1 text-right text-[13px] font-bold text-orange-700">¥{{ (stageSituationWeightedAmount(group, '被动项目') / 10000).toFixed(1) }}万</div>
	                      </div>
                    </div>
	                    <div v-else class="flex items-center justify-between rounded-xl border border-blue-100/50 bg-blue-50/80 px-3 py-2">
	                      <span class="text-[12px] font-bold text-blue-600">加权总额</span>
	                      <span class="text-[13px] font-bold text-blue-700">¥{{ (stageHeaderAmountStats(group).weightedAmount / 10000).toFixed(1) }}万</span>
	                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div :ref="el => setStageListRef(group.stage, el)" class="min-h-0 flex-1 space-y-3 overflow-y-auto pb-2" style="scrollbar-width:none" @scroll="handleStageListScroll($event, group.stage, group.items.length)">
          <template v-if="group.stage === '已签合同'">
            <button
              v-for="row in historicalContractDrafts"
              :key="row.id"
              type="button"
              :disabled="stageDraftLoading"
              class="flex w-full items-start justify-between gap-2 rounded-lg border border-dashed border-blue-300 bg-white p-3 text-left text-sm text-slate-700 hover:bg-blue-50"
              @pointerdown.stop
              @click.stop="openHistoricalContract($event.currentTarget, row)"
            >
              <strong>{{ row.fields?.name || '未命名合同' }}</strong><span class="text-xs text-slate-500">补录草稿</span>
            </button>
          </template>
          <article
            v-for="row in stageDraftByStage[group.stage]"
            :key="row.id"
            :data-quick-draft="row.id"
            :draggable="canAdvanceStageDraft(row)"
            tabindex="0"
            class="cursor-pointer rounded-lg border border-dashed border-blue-300 bg-white p-3 text-xs text-slate-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600"
            title="双击填写商机"
            @pointerdown.stop
            @dragstart.stop="dragStageDraft($event, row)"
            @dragend.stop="draggingStageDraft = null"
            @dblclick.stop="!$event.target.closest('button') && editStageDraft(row, $event.currentTarget)"
            @keydown.enter.self.prevent="editStageDraft(row, $event.currentTarget)"
          >
            <div class="flex items-start justify-between gap-2">
              <strong class="break-words text-sm text-slate-800">{{ row.fields?.name || '未命名商机' }}</strong>
              <span class="shrink-0 rounded-sm bg-amber-50 px-1 text-amber-700">
                {{ { unsubmitted: '待提交领导确认', pending: '待领导确认', approved: '领导已确认', rejected: '领导已驳回' }[row.duplicateReview?.status] || '待填写' }}
              </span>
            </div>
            <div v-for="[label, value] in stageDraftLines(row)" :key="label" class="mt-2 flex justify-between gap-2"><span class="shrink-0">{{ label }}</span><span class="min-w-0 break-words text-right">{{ value }}</span></div>
            <button v-if="row.phaseMissing?.length" type="button" class="mt-2 w-full rounded border border-amber-200 bg-amber-50 px-2 py-1 text-left text-amber-800"
              @click.stop="editStageDraft(row, $event.currentTarget)">异常 · 待补充：{{ row.phaseMissing.join('、') }}</button>
            <p v-if="row.duplicateReview?.deadlineAt && row.duplicateReview.status !== 'approved'" class="mt-2 text-amber-800">
              截止 {{ new Date(row.duplicateReview.deadlineAt).toLocaleString('zh-CN', { hour12: false }) }}
            </p>
            <div class="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
              <span>商机填写人 {{ row.creatorName || currentSessionUserName() }}</span>
              <div class="flex gap-1">
                <button type="button" class="rounded bg-blue-50 px-2 py-1 font-semibold text-blue-700 hover:bg-blue-100" title="填写商机" @click.stop="editStageDraft(row, $event.currentTarget)">填写</button>
                <button v-if="canAdvanceStageDraft(row)" type="button" class="rounded bg-blue-50 px-2 py-1 font-semibold text-blue-700 hover:bg-blue-100" @click.stop="advanceStageDraft(row, $event.currentTarget)">推进到下一阶段</button>
              </div>
            </div>
          </article>
          <template v-if="showOtherBusinessCard(group.stage)">
            <button
              v-for="business in otherBusinessTypes"
              :key="business.key"
              type="button"
              class="group relative w-full rounded-xl border border-yellow-200 bg-gradient-to-br from-amber-50 to-white p-4 text-left shadow-sm transition-all duration-300 hover:-translate-y-0.5 hover:border-yellow-300 hover:shadow-md"
              @click="openOtherBusinessModal(business.key)"
            >
              <div class="flex items-center justify-between gap-3">
                <div class="flex items-center gap-2">
                  <div class="flex h-8 w-8 items-center justify-center rounded-lg border border-yellow-200 bg-white text-yellow-600 shadow-sm">
                    <Paperclip class="h-4 w-4" />
                  </div>
                  <div>
                    <div class="text-[14px] font-bold text-gray-900 transition-colors group-hover:text-yellow-700">{{ business.label }}</div>
                    <div class="mt-0.5 text-[11px] font-medium text-gray-400">{{ otherBusinessYearValue() }} 年</div>
                  </div>
                </div>
                <span class="rounded-full border border-yellow-200 bg-white/80 px-2 py-0.5 text-[10px] font-bold text-yellow-700">置顶</span>
              </div>
              <div class="mt-5 flex items-end justify-between border-t border-yellow-100 pt-3">
                <span class="text-xs font-medium text-gray-400">总金额</span>
                <span class="font-mono text-[18px] font-bold text-blue-600 tabular-nums">
                  {{ otherBusinessLoadingByType[business.key] ? '加载中...' : formatOtherBusinessAmount(otherBusinessCardTotal(business.key)) }}
                </span>
              </div>
            </button>
          </template>
          <div v-if="!group.items.length && !stageDraftByStage[group.stage]?.length && !(group.stage === '已签合同' && historicalContractDrafts.length) && !showOtherBusinessCard(group.stage)" class="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-gray-200 bg-gray-50/50 py-10 text-center text-xs text-gray-400">
            <div class="mb-1 flex h-8 w-8 items-center justify-center rounded-full bg-gray-100">
              <Zap class="h-4 w-4 text-gray-300" />
            </div>
            暂无商机
          </div>
          <div v-if="group.beforeSpacerHeight" aria-hidden="true" :style="{ height: `${group.beforeSpacerHeight}px` }" />

	          <div
	            v-for="(opp, oppIndex) in group.visibleItems"
	            :key="opp.id"
	            class="group relative isolate cursor-pointer rounded-xl border p-4 transition-all duration-300"
	            :class="opportunityBoardCardShellClass(group.stage, opp)"
	            :data-board-card-template="opportunityBoardCardStageKey(group.stage)"
	            :data-board-stage="group.stage"
              :data-phase-opportunity="opp.id"
              :tabindex="isQuickViewOpportunity(group.stage, opp) ? 0 : undefined"
              :draggable="canAdvanceStageOpportunity(group.stage, opp)"
	            @mouseenter="maybeShiftStageWindowByIndex(group.stage, group.windowStart + oppIndex + 1, group.items.length)"
	            @focusin="maybeShiftStageWindowByIndex(group.stage, group.windowStart + oppIndex + 1, group.items.length)"
              @pointerdown="canAdvanceStageOpportunity(group.stage, opp) && $event.stopPropagation()"
              @dragstart.stop="dragStageOpportunity($event, group.stage, opp)"
              @dragend.stop="draggingStageDraft = null"
	            @click="clickStageOpportunity($event, group.stage, opp)"
              @dblclick="isQuickViewOpportunity(group.stage, opp) && activateStageOpportunity($event, group.stage, opp)"
              @keydown.enter.self.prevent="openStageOpportunity($event, group.stage, opp)"
          >
            <div
              v-if="opportunityPricingAnomaly(opp) !== null"
              class="crm-pricing-watermark"
              role="img"
              :aria-label="`价格异常${opportunityPricingAnomaly(opp) ? `：${opportunityPricingAnomaly(opp)}` : ''}`"
            >
              <div class="crm-pricing-watermark__stamp" aria-hidden="true">
                <div class="crm-pricing-watermark__title">异常</div>
                <div class="crm-pricing-watermark__reason">{{ opportunityPricingAnomaly(opp) }}</div>
              </div>
            </div>
            <div class="mb-2 pr-10">
              <button
			                v-if="canEditOpportunityRecord(opp) && !isProcurementOpportunity(opp)"
	                data-opp-star-button
	                class="absolute right-2 top-2 z-10 flex h-9 w-9 items-center justify-center rounded-full transition-colors hover:bg-gray-50"
	                :class="isOpportunityBoardCardMissingMallAmount(group.stage, opp) ? 'grayscale' : ''"
	                @pointerdown.stop="stopOpportunityCardAction"
	                @pointerup.stop="stopOpportunityCardAction"
	                @mousedown.stop="stopOpportunityCardAction"
	                @mouseup.stop="stopOpportunityCardAction"
	                @click.stop.prevent="handleOpportunityStarClick($event, opp.id)"
	              >
                <Star class="h-4.5 w-4.5 transition-colors" :class="opp.starred ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300 hover:text-gray-400'" />
              </button>
              <h4 class="text-[14px] font-bold leading-[1.4] text-gray-900 transition-colors group-hover:text-blue-600" :class="isOpportunityBoardCardMissingMallAmount(group.stage, opp) ? 'grayscale' : ''">
                <span class="mr-1.5 inline-flex items-center gap-1 align-[1px]">
                  <span class="inline-flex items-center justify-center rounded-[4px] border border-slate-200 bg-slate-50 px-[5px] py-[2px] text-[10px] font-bold leading-none text-slate-500">{{ group.windowStart + oppIndex + 1 }}</span>
                  <span v-if="isRecent(opp)" class="inline-flex items-center justify-center rounded-[4px] border border-orange-100/80 bg-orange-50 px-[5px] py-[2px] text-[10px] font-bold leading-none text-orange-500">新</span>
                </span>
                <span>{{ getEffective(opp).name }}</span>
              </h4>
            </div>
            <button
              v-if="canAdvanceStageOpportunity(group.stage, opp)"
              type="button"
              class="mb-2 rounded bg-blue-50 px-2 py-1 text-xs font-semibold text-blue-700 hover:bg-blue-100"
              :title="`推进到${nextOpportunityBoardStage(group.stage, opp)}`"
              @pointerdown.stop
              @click.stop="advanceStageOpportunity(group.stage, opp, $event.currentTarget)"
            >推进到下一阶段</button>
	            <div class="space-y-1" :class="isOpportunityBoardCardMissingMallAmount(group.stage, opp) ? 'grayscale' : ''">
	              <CrmOpportunityFinance v-if="!isProcurementOpportunity(opp)" :metrics="opportunityMallMetrics(opp)"
                  :stage-config="usesPhaseBoardCard(group.stage, opp) ? opportunityStageCreateOptions[group.stage] : null"
                  :board-amount="opp.ourAmount" :project-total="opp.totalAmount" @edit="openStageOpportunity($event, group.stage, opp)" />
	              <template v-else>
	              <div v-for="row in opportunityBoardCardAmountRows(group.stage, opp)" :key="row.key" class="flex items-center justify-between" :class="row.rowClass">
	                <span :class="row.labelClass">{{ row.label }}</span>
	                <span :class="row.valueClass">{{ row.value }}</span>
	              </div>
	              </template>
                <template v-if="usesPhaseBoardCard(group.stage, opp)">
                  <template v-for="{ date, details, missing } in [phaseBoardCardRows(group.stage, opp)]" :key="opp.id">
                    <div class="flex items-start justify-between gap-2 text-xs">
                      <span class="shrink-0 text-slate-500">{{ date[0] }}</span><span class="min-w-0 break-words text-right text-slate-800">{{ date[1] }}</span>
                    </div>
                    <details v-if="group.stage === '挂网投标' && opp.bidDateHistory?.length" class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-xs text-amber-800" @pointerdown.stop>
                      <summary class="cursor-pointer font-semibold">{{ phaseBidDateHistoryTitle(opp.bidDateHistory) }}</summary>
                      <ol class="mt-1 space-y-1.5">
                        <li v-for="entry in opp.bidDateHistory" :key="entry.id" class="border-t border-amber-200 pt-1">
                          <div class="flex flex-wrap items-center justify-between gap-x-2"><strong>{{ entry.delayNumber ? `第${entry.delayNumber}次延期` : '日期调整' }}</strong><span>{{ entry.oldDate }} → {{ entry.newDate }}</span></div>
                          <small v-if="entry.actorName || entry.createdAt" class="block">{{ [entry.actorName, entry.createdAt?.slice(0, 16).replace('T', ' ')].filter(Boolean).join(' · ') }}</small>
                        </li>
                      </ol>
                    </details>
                    <div v-for="[label, value] in details" :key="label" class="flex items-start justify-between gap-2 text-xs">
                      <span class="shrink-0 text-slate-500">{{ label }}</span><span class="min-w-0 break-words text-right text-slate-800">{{ value }}</span>
                    </div>
                    <button v-if="missing.length && group.stage !== '失败/放弃'" type="button" class="w-full rounded border border-amber-200 bg-amber-50 px-2 py-1 text-left text-xs text-amber-800"
                      @pointerdown.stop @click.stop="openStageOpportunity($event, group.stage, opp)">异常 · 待补充：{{ missing.join('、') }}</button>
                  </template>
                  <button v-if="isOpportunityBidOverdue(group.stage, opp)" type="button" class="w-full rounded border border-red-200 bg-red-50 px-2 py-1 text-left text-xs text-red-700"
                    @pointerdown.stop @click.stop="openStageOpportunity($event, group.stage, opp)">投标已到期，请填写中标情况</button>
                </template>
	              <template v-else v-for="row in opportunityBoardCardDetailRows(group.stage, opp)" :key="row.key">
	                <div v-if="row.type === 'separator'" class="my-1 h-px w-full bg-gray-100" />
	                <div v-else class="flex items-start justify-between gap-4 text-[12px]">
	                  <span class="mt-[1px] shrink-0 font-medium text-gray-400">{{ row.label }}</span>
	                  <div v-if="row.type === 'list'" class="flex min-w-0 flex-col gap-0.5 text-right font-medium text-gray-700">
	                    <span v-for="item in row.items" :key="item.id"><span class="crm-scroll-x" :style="{ '--crm-scroll-width': row.scrollWidth }" :title="item.value"><span class="crm-scroll-x__inner">{{ item.value }}</span></span></span>
	                  </div>
	                  <span v-else-if="row.scrollWidth" class="min-w-0 text-right font-medium text-gray-700"><span class="crm-scroll-x" :style="{ '--crm-scroll-width': row.scrollWidth }" :title="row.value"><span class="crm-scroll-x__inner">{{ row.value }}</span></span></span>
	                  <span v-else class="text-right font-medium text-gray-700" :class="row.valueClass">{{ row.value }}</span>
	                </div>
	              </template>
	            </div>
	            <div class="mt-2 flex items-center justify-between border-t border-gray-50 pt-2">
	              <div class="flex min-w-0 items-center gap-1.5">
	                <div v-for="item in opportunityBoardCardFooterLeftItems(group.stage, opp)" :key="item.key" class="flex items-center gap-1.5 rounded-lg bg-gray-50/80 px-2 py-1 text-[12px] font-semibold text-gray-600">
	                  <div class="flex h-5 w-5 items-center justify-center rounded-full border border-gray-100 bg-white shadow-sm">
	                    <User class="h-3 w-3 text-gray-400" />
	                  </div>
	                  {{ item.label }}
	                </div>
	              </div>
	              <div class="flex shrink-0 items-center gap-1.5">
	                <span v-for="item in opportunityBoardCardFooterBadgeItems(group.stage, opp)" :key="item.key" class="rounded-full border px-2.5 py-1 text-[11px] font-bold tracking-wide" :class="item.class">{{ item.label }}</span>
		                <button
		                  v-if="canAccessContractReview && group.stage === '待审合同' && opp.canContractReview"
		                  type="button"
		                  class="inline-flex items-center rounded-md bg-blue-600 px-2.5 py-1 text-[11px] font-bold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
		                  :disabled="contractReviewLoading || contractReviewSaving"
		                  @click.stop.prevent="openContractReviewFromBoard(opp)"
		                >
		                  审核
		                </button>
	              </div>
	            </div>
              <CrmOpportunityAnomalyNotes v-if="!isProcurementOpportunity(opp) && mallOpportunityAmountsLoaded" :metrics="opportunityMallMetrics(opp)" />
	            <div v-if="!isProcurementOpportunity(opp) && (!usesPhaseBoardCard(group.stage, opp) || !opportunityStageCreateOptions[group.stage].lead)" class="-mx-4 -mb-4 mt-3 border-t border-gray-100">
                  <button v-if="usesPhaseBoardCard(group.stage, opp) && group.stage === '中标待签'" type="button"
                    class="flex h-9 w-full items-center justify-center gap-1.5 bg-blue-50/60 text-xs font-semibold text-blue-700 hover:bg-blue-100 disabled:opacity-40"
                    :disabled="!canAdvanceStageOpportunity(group.stage, opp)" @pointerdown.stop
                    @click.stop="advanceStageOpportunity(group.stage, opp, $event.currentTarget)">合同签订</button>
	              <button
	                v-if="!usesPhaseBoardCard(group.stage, opp) || group.stage !== '中标待签' || (mallOpportunityAmountsLoaded && !phaseBoardHasQuotation(opp))"
	                type="button"
	                class="flex h-10 w-full items-center justify-center gap-1.5 rounded-b-xl bg-blue-50/60 text-[12px] font-bold text-blue-600 transition-colors hover:bg-blue-100 disabled:cursor-not-allowed disabled:text-blue-300"
	                :class="isOpportunityBoardCardMissingMallAmount(group.stage, opp) ? 'grayscale' : ''"
	                :disabled="mallSolutionOpeningIds.has(String(opp.id)) || (mallOpportunityAmountsLoading && !mallOpportunityAmountsLoaded)"
	                :title="isMallSolutionUnavailable(opp) ? '点击新建商城方案并打开' : '在迈杰商城中打开方案'"
	                @pointerdown.stop="stopOpportunityCardAction"
	                @pointerup.stop="stopOpportunityCardAction"
	                @mousedown.stop="stopOpportunityCardAction"
	                @mouseup.stop="stopOpportunityCardAction"
	                @click.stop.prevent="openMallOpportunitySolution($event, opp)"
	              >
	                <Loader2 v-if="mallSolutionOpeningIds.has(String(opp.id))" class="h-3.5 w-3.5 animate-spin" />
	                <span v-else-if="usesPhaseBoardCard(group.stage, opp) && group.stage !== '中标待签'" class="grid h-3.5 w-3.5 place-items-center rounded border border-blue-400" role="img"
                    :aria-label="phaseBoardHasQuotation(opp) ? '已完成方案报价' : '待完成方案报价'"><Check v-if="phaseBoardHasQuotation(opp)" class="h-3 w-3" aria-hidden="true" /></span>
                  <ExternalLink v-else class="h-3.5 w-3.5" />
	                {{ mallSolutionOpeningIds.has(String(opp.id)) ? '正在打开...' : (mallOpportunityAmountsLoading && !mallOpportunityAmountsLoaded) ? '方案加载中...' : usesPhaseBoardCard(group.stage, opp) ? (group.stage === '中标待签' ? '补做方案报价' : '方案报价') : isMallSolutionUnavailable(opp) ? '暂无方案' : '打开方案' }}
	              </button>
                  <button v-if="canApplySpecialPrice(opp)" type="button"
                    class="flex h-8 w-full items-center justify-center border-t border-blue-100 text-xs font-semibold text-blue-700 hover:bg-blue-50"
                    @pointerdown.stop="stopOpportunityCardAction" @pointerup.stop="stopOpportunityCardAction"
                    @mousedown.stop="stopOpportunityCardAction" @mouseup.stop="stopOpportunityCardAction"
                    @click.stop.prevent="openSpecialPrice(opp)">特价申请</button>
	            </div>
	          </div>
          <div v-if="group.afterSpacerHeight" aria-hidden="true" :style="{ height: `${group.afterSpacerHeight}px` }" />
          <div v-if="isProcurementStage(group.stage) && procurementPoolLoading[group.stage]" class="rounded-lg border border-blue-100 bg-blue-50/70 px-3 py-2 text-center text-xs font-semibold text-blue-600">加载中...</div>
        </div>
      </div>
    </div>

    </template>
    <PlatformDetailDrawer :open="Boolean(canAccessContractReview && contractReviewOpen && contractReviewTarget)" labelled-by="contract-review-title"
      :suspended="customerDrawerMounted || contractReviewDiscardOpen" :close-on-escape="!contractReviewCustomerPicker.field" @close="closeContractReview">
        <template v-if="contractReviewTarget">
          <div class="flex items-start justify-between gap-4 border-b border-gray-100 px-5 py-4">
            <div class="min-w-0">
              <h3 id="contract-review-title" class="text-base font-bold text-gray-900">合同审核</h3>
              <p class="mt-1 truncate text-xs text-gray-500" :title="getEffective(contractReviewTarget).name">{{ getEffective(contractReviewTarget).name || '未命名商机' }}</p>
            </div>
            <button type="button" class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-gray-100 hover:text-gray-700 disabled:cursor-not-allowed disabled:opacity-50" :disabled="contractReviewSaving" aria-label="关闭合同审核" @click="closeContractReview">
              <X class="h-4 w-4" />
            </button>
          </div>

          <fieldset :disabled="contractReviewSaving" class="min-h-0 flex-1 space-y-4 overflow-y-auto border-0 px-5 py-5">
            <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label class="block">
                <span class="mb-1.5 block text-xs font-semibold text-gray-600">合同编号<span class="ml-0.5 text-red-500" aria-hidden="true">*</span></span>
                <input ref="contractReviewContractNoInput" v-model="contractReviewDraft.contractNo" :readonly="contractReviewTarget.contractReviewSubmitted" required maxlength="128" :aria-invalid="contractReviewError === '合同编号不能为空'" :aria-describedby="contractReviewError === '合同编号不能为空' ? 'contract-review-contract-no-error' : undefined" class="h-10 w-full rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-900 outline-none placeholder:text-gray-300 read-only:bg-slate-50 focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="请输入合同编号" @input="contractReviewError = ''" @keydown.enter.prevent="confirmContractReview" />
                <span v-if="contractReviewError === '合同编号不能为空'" id="contract-review-contract-no-error" class="mt-1 block text-xs text-red-600">合同编号不能为空</span>
              </label>
              <label class="block">
                <span class="mb-1.5 block text-xs font-semibold text-gray-600">订单时间</span>
                <input v-model="contractReviewDraft.orderTime" type="date" class="h-10 w-full rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold tabular-nums text-gray-900 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="contractReviewError = ''" @keydown.enter.prevent="confirmContractReview" />
              </label>
            </div>
            <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label class="block">
                <span class="mb-1.5 block text-xs font-semibold text-gray-600">我方合同金额</span>
                <div class="flex h-10 items-center rounded-md border border-gray-200 bg-white px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
                  <span class="mr-2 text-sm font-semibold text-gray-400">¥</span>
                  <input :value="contractReviewDraft.ourAmount" :readonly="contractReviewTarget.contractReviewSubmitted" inputmode="decimal" class="min-w-0 flex-1 bg-transparent text-sm font-semibold text-gray-900 outline-none" placeholder="请输入我方合同金额" @input="updateContractReviewAmount('ourAmount', $event.target.value)" @keydown.enter.prevent="confirmContractReview" />
                </div>
              </label>
              <label class="block">
                <span class="mb-1.5 block text-xs font-semibold text-gray-600">项目总金额</span>
                <div class="flex h-10 items-center rounded-md border border-gray-200 bg-white px-3 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
                  <span class="mr-2 text-sm font-semibold text-gray-400">¥</span>
                  <input :value="contractReviewDraft.totalAmount" :readonly="contractReviewTarget.contractReviewSubmitted" inputmode="decimal" class="min-w-0 flex-1 bg-transparent text-sm font-semibold text-gray-900 outline-none" placeholder="请输入项目总金额" @input="updateContractReviewAmount('totalAmount', $event.target.value)" @keydown.enter.prevent="confirmContractReview" />
                </div>
              </label>
            </div>
            <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div
                v-for="field in [
                  { key: 'customer', label: '终端用户' },
                  { key: 'dealerCustomer', label: '经销商用户' },
                  { key: 'signingCustomer', label: '合同用户' },
                ]"
                :key="field.key"
                class="block"
                data-contract-review-customer-picker
              >
                <span class="mb-1.5 block text-xs font-semibold text-gray-600">{{ field.label }}</span>
                <div>
                  <div class="relative">
                  <input
                    :value="contractReviewCustomerPicker.field === field.key ? contractReviewCustomerPicker.search : contractReviewCustomerFieldValue(field.key)"
                    :aria-label="field.label"
                    role="combobox"
                    aria-autocomplete="list"
                    :aria-expanded="contractReviewCustomerPicker.field === field.key"
                    class="h-10 w-full rounded-md border border-gray-200 bg-white px-3 pr-9 text-sm font-semibold text-gray-900 outline-none placeholder:text-gray-300 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    placeholder="搜索选择客户"
                    @focus="openContractReviewCustomerPicker(field.key)"
                    @input="updateContractReviewCustomerSearch(field.key, $event.target.value)"
                    @keydown="onContractReviewCustomerKeydown(field.key, $event)"
                  />
                  <button
                    v-if="field.key !== 'customer' && contractReviewCustomerFieldValue(field.key)"
                    type="button"
                    class="absolute right-1 top-1 flex h-8 w-8 items-center justify-center rounded-md text-gray-400 hover:bg-gray-100 hover:text-gray-700"
                    :title="`清空${field.label}`"
                    :aria-label="`清空${field.label}`"
                    @mousedown.prevent
                    @click="clearContractReviewCustomer(field.key)"
                  >
                    <X class="h-4 w-4" />
                  </button>
                  </div>
                  <div
                    v-if="contractReviewCustomerPicker.field === field.key"
                    data-keyboard-menu
                    role="listbox"
                    :aria-label="`${field.label}选项`"
                    class="mt-1 max-h-56 overflow-y-auto rounded-md border border-gray-200 bg-white py-1 shadow-xl"
                  >
                    <button
                      type="button"
                      class="flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-semibold text-blue-600 transition-colors hover:bg-blue-50"
                      @mousedown.prevent
                      @click="requestCreateContractReviewCustomer(field.key)"
                    >
                      <Plus class="h-4 w-4" />
                      新增{{ field.label }}
                    </button>
                    <button
                      v-for="(customer, index) in contractReviewCustomerPicker.rows"
                      :key="customer.id || customer.customerId || `${customer.name}-${index}`"
                      data-keyboard-option
                      type="button"
                      role="option"
                      :aria-selected="contractReviewCustomerPicker.activeIndex === index"
                      class="block w-full px-3 py-2 text-left transition-colors"
                      :class="contractReviewCustomerPicker.activeIndex === index ? 'bg-blue-50' : 'hover:bg-gray-50'"
                      @mousedown.prevent
                      @click="selectContractReviewCustomer(field.key, customer)"
                    >
                      <span class="block truncate text-sm font-semibold text-gray-800">{{ customer.name }}</span>
                      <span class="mt-0.5 block truncate text-xs text-gray-400">{{ customer.name || '-' }} · {{ customerDisplayAddress(customer) }}</span>
                    </button>
                    <div v-if="contractReviewCustomerPicker.loading" class="px-3 py-3 text-center text-xs font-medium text-gray-400">搜索中...</div>
                    <div v-else-if="!contractReviewCustomerPicker.rows.length" class="px-3 py-3 text-center text-xs font-medium text-gray-400">无匹配客户</div>
                  </div>
                </div>
              </div>
            </div>
            <div v-if="contractReviewError && contractReviewError !== '合同编号不能为空'" role="alert" class="rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600">{{ contractReviewError }}</div>
          </fieldset>

          <div class="flex shrink-0 items-center justify-center gap-2 border-t border-gray-100 bg-white px-5 py-3.5">
            <button type="button" class="h-9 rounded-md border border-gray-200 bg-white px-4 text-sm font-semibold text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="contractReviewSaving" @click="closeContractReview">取消</button>
            <button type="button" class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-5 text-sm font-bold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="contractReviewSaving" @click="confirmContractReview">
              <Loader2 v-if="contractReviewSaving" class="h-4 w-4 animate-spin" />
              {{ contractReviewSaving ? '审核中...' : '确认审核' }}
            </button>
          </div>
        </template>
    </PlatformDetailDrawer>
    <PlatformUnsavedChangesDialog :open="contractReviewDiscardOpen" @cancel="contractReviewDiscardOpen = false" @confirm="discardContractReview" />
    <CrmSpecialPrice v-if="specialPriceTarget" :key="specialPriceTarget.id" :opportunity-id="specialPriceTarget.id"
      :read-only="specialPriceTarget.readOnly" @close="specialPriceTarget = null" @changed="updatedSpecialPrice"
      @busy-change="specialPriceBusy = $event" @dirty-change="specialPriceDirty = $event" />
    <CrmOpportunityStageCreate
      v-if="stageCreate"
      :key="`${stageCreate}:${stageCreateDraft?.id || stageCreateRecord?.item?.id || ''}`"
      ref="stageCreateRef"
      :stage="stageCreate"
      :draft="stageCreateDraft"
      :existing="stageCreateRecord"
      :can-save="canUseQuickCards"
      :creator-id="currentSessionUserId()"
      :creator-name="stageCreateRecord ? stageCreateRecord.creatorName || '' : stageCreateDraft?.creatorName || currentSessionUserName()"
      :owners="stageCreateOwners"
      :owners-loading="crmDirectoryLoading"
      :directory-error="!crmDirectoryLoading && !crmDirectoryLoaded"
      @close="closeStageCreate"
      @saved="finishStageCreate"
      @open-details="openStageOpportunityDetails"
      @draft-changed="updateStageDraft"
      @open-draft="switchStageDraft"
      @draft-deleted="removeStageDraft"
      @retry-directory="ensureCrmDirectoryLoaded"
    />
    <CrmHistoricalContract
      v-if="historicalContractOpen"
      ref="historicalContractRef"
      :existing-draft="historicalContractDraft"
      :can-save="canRecordHistoricalContract"
      :owner-user-id="currentSessionUserId()"
      :owner="currentSessionUserName()"
      @close="closeHistoricalContract"
      @saved="finishHistoricalContract"
      @draft-changed="updateHistoricalDraft"
    />
    <PlatformDetailDrawer :open="directContractOpen" labelled-by="crm-direct-contract-title"
      :suspended="directContractDiscardOpen || directContractRef?.discardConfirmOpen" :close-on-backdrop="false"
      restore-focus-prevent-scroll @close="requestCloseDirectContract">
      <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-3.5 py-2.5">
        <h2 id="crm-direct-contract-title" class="text-base font-bold text-slate-800">合同签订</h2>
        <button type="button" class="grid h-7 w-7 place-items-center rounded bg-slate-100 text-slate-600 hover:bg-slate-200 disabled:opacity-50"
          aria-label="关闭合同签订" :disabled="directContractRef?.isBusy()" @click="requestCloseDirectContract"><X class="h-4 w-4" aria-hidden="true" /></button>
      </header>
      <div class="min-h-0 flex-1 overflow-auto p-3" @keydown="handleDirectContractKeydown">
        <CrmWorkbenchContracts v-if="directContractOpen" ref="directContractRef" :create-direct="!boardContractOpportunity"
          :opportunity="boardContractOpportunity" :crm-permission="crmPermission"
          @close="closeDirectContract" @opportunity-updated="syncOpportunityRow" />
      </div>
    </PlatformDetailDrawer>
    <PlatformUnsavedChangesDialog :open="directContractDiscardOpen" @cancel="directContractDiscardOpen = false" @confirm="closeDirectContract" />

    <Teleport to="body">
      <div v-if="otherBusinessModalOpen && canAccessOtherBusiness" class="fixed inset-0 z-[190] flex items-center justify-center p-4">
        <div class="absolute inset-0 bg-black/35 backdrop-blur-[1px]" v-backdrop-dismiss="closeOtherBusinessModal" />
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="other-business-dialog-title"
          class="relative flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-gray-100 bg-white shadow-2xl"
          @click.stop
        >
          <div class="flex shrink-0 items-start justify-between border-b border-gray-100 px-6 py-5">
            <div>
              <div class="flex items-center gap-2">
                <div class="flex h-9 w-9 items-center justify-center rounded-xl border border-yellow-200 bg-yellow-50 text-yellow-600">
                  <Paperclip class="h-4.5 w-4.5" />
                </div>
                <div>
                  <h3 id="other-business-dialog-title" class="text-lg font-bold text-gray-900">{{ activeOtherBusinessLabel }}</h3>
                  <p class="mt-0.5 text-xs font-medium text-gray-400">{{ otherBusinessYearValue() }} 年 · 按月维护金额</p>
                </div>
              </div>
            </div>
            <button type="button" aria-label="关闭其他业务" class="rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" :disabled="otherBusinessSaving" @click="closeOtherBusinessModal">
              <X class="h-5 w-5" />
            </button>
          </div>

          <div class="min-h-0 flex-1 overflow-y-auto px-6 py-5" style="scrollbar-width:none">
            <div role="tablist" aria-label="业务类别" class="mb-5 flex gap-1 overflow-x-auto border-b border-gray-200" style="scrollbar-width:none">
              <button
                v-for="tab in activeOtherBusinessTabs"
                :key="tab.key"
                type="button"
                role="tab"
                class="relative h-10 shrink-0 px-4 text-sm font-bold transition-colors"
                :class="activeOtherBusinessTab === tab.key ? 'text-blue-600' : 'text-gray-400 hover:text-gray-700'"
                :aria-selected="activeOtherBusinessTab === tab.key"
                :disabled="otherBusinessSaving"
                @click="selectOtherBusinessTab(tab.key)"
              >
                {{ tab.label }}
                <span v-if="activeOtherBusinessTab === tab.key" class="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-blue-600" />
              </button>
            </div>

            <div class="mb-5 flex flex-col gap-2 rounded-xl border border-blue-100 bg-blue-50/70 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div class="min-w-0">
                <div class="text-sm font-semibold text-blue-700">{{ activeOtherBusinessIsAll ? '全部年度总金额' : `${activeOtherBusinessContributor?.name || ''}年度金额` }}</div>
                <div class="mt-1 text-xs font-medium text-blue-500">最新更新时间：{{ formatOtherBusinessUpdatedAt(activeOtherBusinessUpdatedAt) }}</div>
              </div>
              <span class="self-end font-mono text-xl font-bold text-blue-700 tabular-nums sm:self-auto">{{ formatOtherBusinessAmount(otherBusinessDraftTotal) }}</span>
            </div>

            <div v-if="activeOtherBusinessLoading" class="flex items-center justify-center gap-2 rounded-xl border border-gray-100 bg-gray-50 py-12 text-sm font-medium text-gray-400">
              <Loader2 class="h-4 w-4 animate-spin" />正在加载
            </div>
            <template v-else>
              <div class="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">
                <div
                  v-for="item in otherBusinessMonths"
                  :key="item.month"
                  class="rounded-xl border border-gray-100 bg-gray-50/60 p-3"
                >
                  <div class="mb-2 flex h-5 items-center">
                    <span class="text-xs font-bold text-gray-500">{{ item.label }}</span>
                  </div>
                  <div class="flex h-9 items-center rounded-md border border-gray-200 px-2.5" :class="activeOtherBusinessIsAll || !activeOtherBusinessCanEdit ? 'bg-gray-50' : 'bg-white focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'">
                    <span class="mr-1 text-xs font-semibold text-gray-400">¥</span>
                    <span v-if="activeOtherBusinessIsAll" class="min-w-0 flex-1 truncate text-right font-mono text-sm font-semibold text-gray-800">{{ Number(otherBusinessDraftAmounts[String(item.month)] || 0).toFixed(2) }}</span>
                    <input
                      v-else
                      v-model="otherBusinessDraftAmounts[String(item.month)]"
                      type="number"
                      min="0"
                      step="0.01"
                      :aria-label="`${activeOtherBusinessContributor?.name || '业务类别'}${item.label}金额`"
                      class="min-w-0 flex-1 bg-transparent text-right font-mono text-sm font-semibold outline-none"
                      :class="activeOtherBusinessCanEdit ? 'text-gray-800' : 'cursor-not-allowed text-gray-500'"
                      :disabled="!activeOtherBusinessCanEdit || otherBusinessSaving"
                      @keydown.stop
                    />
                  </div>
                </div>
              </div>

              <div v-if="activeOtherBusinessIsAll" class="mt-6 rounded-xl border border-gray-200 bg-white p-4">
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div class="flex items-center gap-2 text-sm font-bold text-gray-800">
                      <Paperclip class="h-4 w-4 text-gray-500" />附件
                    </div>
                    <p class="mt-1 text-xs text-gray-400">每个年份保留一个附件，新附件保存后直接覆盖旧附件。</p>
                  </div>
                  <button v-if="activeOtherBusinessCanEditAttachment" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-bold text-blue-700 hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-50" :disabled="otherBusinessSaving" @click="chooseOtherBusinessAttachment">
                    <Upload class="h-3.5 w-3.5" />
                    {{ activeOtherBusinessRecord?.attachment ? '替换附件' : '上传附件' }}
                  </button>
                  <input ref="otherBusinessFileInput" type="file" class="hidden" accept=".bmp,.csv,.doc,.docx,.gif,.jpeg,.jpg,.pdf,.png,.ppt,.pptx,.rar,.txt,.webp,.xls,.xlsx,.zip" @change="handleOtherBusinessAttachment" />
                </div>

                <div v-if="otherBusinessSelectedFile" class="mt-3 flex items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5">
                  <div class="min-w-0">
                    <div class="truncate text-sm font-semibold text-amber-800">待上传：{{ otherBusinessSelectedFile.name }}</div>
                    <div class="mt-0.5 text-xs text-amber-600">{{ formatOtherBusinessFileSize(otherBusinessSelectedFile.size) }}</div>
                  </div>
                  <button type="button" class="shrink-0 text-xs font-bold text-amber-700 hover:text-amber-900" @click="clearOtherBusinessSelectedFile">取消</button>
                </div>
                <div v-else-if="activeOtherBusinessRecord?.attachment" class="mt-3 flex items-center justify-between gap-3 rounded-lg border border-gray-100 bg-gray-50 px-3 py-2.5">
                  <div class="min-w-0">
                    <div class="truncate text-sm font-semibold text-gray-700">{{ activeOtherBusinessRecord.attachment.name }}</div>
                    <div class="mt-0.5 text-xs text-gray-400">{{ formatOtherBusinessFileSize(activeOtherBusinessRecord.attachment.size) }}</div>
                  </div>
                  <button type="button" class="inline-flex h-7 shrink-0 items-center gap-1 rounded-md border border-gray-200 bg-white px-2.5 text-xs font-bold text-gray-600 hover:border-blue-200 hover:text-blue-600" :disabled="otherBusinessDownloading" @click="downloadOtherBusinessAttachment">
                    <Loader2 v-if="otherBusinessDownloading" class="h-3.5 w-3.5 animate-spin" />
                    <Download v-else class="h-3.5 w-3.5" />下载
                  </button>
                </div>
                <div v-else class="mt-3 rounded-lg border border-dashed border-gray-200 bg-gray-50/60 px-3 py-5 text-center text-xs text-gray-400">暂未上传附件</div>
              </div>
            </template>

            <div v-if="otherBusinessError" class="mt-4 rounded-lg border border-red-100 bg-red-50 px-3 py-2.5 text-sm font-medium text-red-600">{{ otherBusinessError }}</div>
          </div>

          <div class="flex shrink-0 items-center justify-end gap-2 border-t border-gray-100 bg-gray-50/70 px-6 py-4">
            <button type="button" class="h-9 rounded-md border border-gray-200 bg-white px-4 text-sm font-semibold text-gray-600 hover:bg-gray-50 disabled:opacity-50" :disabled="otherBusinessSaving" @click="closeOtherBusinessModal">{{ activeOtherBusinessCanEdit || (activeOtherBusinessIsAll && otherBusinessSelectedFile) ? '取消' : '关闭' }}</button>
            <button
              v-if="activeOtherBusinessCanEdit || (activeOtherBusinessIsAll && activeOtherBusinessCanEditAttachment && otherBusinessSelectedFile)"
              class="inline-flex h-9 items-center gap-1.5 rounded-md bg-blue-600 px-5 text-sm font-bold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
              type="button"
              :disabled="activeOtherBusinessLoading || otherBusinessSaving"
              @click="saveOtherBusiness"
            >
              <Loader2 v-if="otherBusinessSaving" class="h-4 w-4 animate-spin" />
              {{ otherBusinessSaving ? '保存中...' : (activeOtherBusinessIsAll ? '保存附件' : '保存') }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="selectedOpp" data-crm-overlay-root class="fixed inset-0 z-[150] flex justify-end">
        <div class="absolute inset-0 bg-black/20 transition-opacity" v-backdrop-dismiss="requestCloseOpportunityDrawer" />
        <div ref="opportunityDialogRef" role="dialog" aria-modal="true" :aria-label="`商机详情：${getEffective(selectedOpp).name || '未命名商机'}`" tabindex="-1" :inert="customerDrawerMounted || opportunityHistoryOpen || specialPriceTarget ? true : undefined" class="crm-drawer-slide-in relative flex h-full w-full flex-col bg-[#f8fafc] shadow-2xl" :class="opportunityDetailTab === 'solution-products' ? 'md:w-[88vw] xl:w-[84vw] 2xl:w-[1480px]' : selectedHasLecaiLeadPanel ? 'md:w-[78vw] xl:w-[72vw] 2xl:w-[1180px]' : 'md:w-1/2'" @keydown="handleDetailKeydown">
          <div class="z-10 flex shrink-0 flex-col gap-5 border-b border-gray-100 bg-white px-6 py-5 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]">
            <div class="flex items-start justify-between">
              <div class="flex items-center gap-3">
                <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border shadow-sm" :class="selectedIsProcurement ? 'border-emerald-100 bg-emerald-50' : 'border-blue-100/50 bg-blue-50'">
                  <Target class="h-5 w-5" :class="selectedIsProcurement ? 'text-emerald-600' : 'text-blue-600'" />
                </div>
                <div>
                  <h2 class="line-clamp-1 text-[16px] font-bold leading-tight text-gray-900" :title="(isEditing && draft ? draft.name : getEffective(selectedOpp).name)">{{ (isEditing && draft ? draft.name : getEffective(selectedOpp).name) || '未命名商机' }}</h2>
                  <p v-if="selectedIsProcurement" class="mt-1 text-xs font-medium text-gray-400">{{ procurementData(selectedOpp).firstAnnTypeName || '-' }} / {{ procurementData(selectedOpp).secondAnnTypeName || '-' }}</p>
                </div>
              </div>
              <div class="flex shrink-0 items-center gap-1">
                <button v-if="canEditSelectedOpportunity && !selectedIsProcurement" class="flex h-10 w-10 items-center justify-center rounded-full text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="toggleStar($event, selectedOpp.id)">
                  <Star class="h-6 w-6 transition-colors" :class="selectedOpp.starred ? 'fill-yellow-400 text-yellow-400' : 'text-gray-300 hover:text-gray-400'" />
                </button>
                <button aria-label="关闭商机详情" class="-mr-2 rounded-full p-2 text-gray-400 transition-colors hover:bg-gray-100 hover:text-gray-700" @click="requestCloseOpportunityDrawer">
                  <X class="h-5 w-5" />
                </button>
              </div>
            </div>
            <div v-if="!selectedIsProcurement" ref="drawerStageRail" class="overflow-x-auto pt-2" style="scrollbar-width:none">
              <div class="flex w-full items-center pb-1">
                <template v-for="(stage, i) in drawerStageRailOrder" :key="stage">
                  <button :data-stage-button="stage" class="flex min-w-[46px] shrink-0 items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-center text-[12px] font-bold leading-none transition-all" :class="opportunityStageButtonClass(stage, i)" :disabled="!canSelectOpportunityStage(stage)" @click="changeStage(stage)">
                    <span class="flex flex-col items-center justify-center leading-[1.08]">
                      <span v-for="(line, lineIndex) in stageLabelLines(stage)" :key="`${line}-${lineIndex}`">{{ line }}</span>
                    </span>
                  </button>
                  <div v-if="i < drawerStageRailOrder.length - 1 && drawerStageRailOrder[i + 1] !== '失败/放弃'" class="mx-1.5 h-0 min-w-[8px] flex-1 border-t-2 transition-colors" :class="manualStageOrder.indexOf(stage) < manualStageOrder.indexOf(drawerVisualStageValue()) ? 'border-solid border-blue-400' : 'border-dashed border-gray-200'" />
                  <div v-else-if="i < drawerStageRailOrder.length - 1" class="mx-4 h-8 w-px shrink-0 rounded-full bg-gray-200" />
                </template>
              </div>
            </div>
          </div>

          <div v-if="!selectedIsProcurement" class="z-10 shrink-0 border-b border-gray-200 bg-white px-6">
            <div role="tablist" aria-label="商机详情" class="flex h-11 items-stretch gap-6">
              <button
                type="button"
                role="tab"
                class="relative min-w-[72px] px-1 text-sm font-semibold transition-colors"
                :class="opportunityDetailTab === 'project' ? 'text-blue-600' : 'text-gray-500 hover:text-gray-800'"
                :aria-selected="opportunityDetailTab === 'project'"
                @click="selectOpportunityDetailTab('project')"
              >
                项目信息
                <span v-if="opportunityDetailTab === 'project'" class="absolute inset-x-0 bottom-0 h-0.5 rounded-full bg-blue-600" />
              </button>
              <button
                v-if="isPersistedOpportunityId(selectedOpp.id) && !opportunityRecycleMode"
                type="button"
                role="tab"
                class="relative min-w-[72px] px-1 text-sm font-semibold transition-colors"
                :class="opportunityDetailTab === 'solution-products' ? 'text-blue-600' : 'text-gray-500 hover:text-gray-800'"
                :aria-selected="opportunityDetailTab === 'solution-products'"
                @click="selectOpportunityDetailTab('solution-products')"
              >
                方案产品
                <span v-if="opportunityDetailTab === 'solution-products'" class="absolute inset-x-0 bottom-0 h-0.5 rounded-full bg-blue-600" />
              </button>
            </div>
          </div>

          <div v-if="crmError" class="z-10 mx-6 mt-4 shrink-0 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-xs font-medium text-red-600 shadow-sm">{{ crmError }}</div>

          <div v-if="!selectedIsProcurement && opportunityDetailTab === 'solution-products'" class="min-h-0 flex-1 overflow-y-auto p-6">
            <div class="mx-auto flex min-h-full max-w-[1320px] flex-col">
              <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div class="flex min-w-0 items-center gap-3">
                  <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-blue-100 bg-blue-50 text-blue-600">
                    <Package class="h-4.5 w-4.5" />
                  </div>
                  <div class="min-w-0">
                    <h3 class="text-[15px] font-bold text-gray-900">方案产品</h3>
                    <p v-if="selectedMallSolution" class="mt-0.5 truncate text-xs font-medium text-gray-500" :title="selectedMallSolution.name">
                      {{ selectedMallSolution.name || '未命名方案' }} · {{ selectedMallSolutionProducts.length }} 项
                    </p>
                    <p v-else class="mt-0.5 text-xs font-medium text-gray-400">{{ mallSolutionProductsState.loading ? '正在读取商城方案' : mallSolutionProductsState.error ? '商城方案读取失败' : '暂无审核通过方案' }}</p>
                  </div>
                </div>
                <div class="flex shrink-0 items-center gap-2">
                  <button
                    type="button"
                    class="flex h-8 w-8 items-center justify-center rounded-md border border-gray-200 bg-white text-gray-500 transition-colors hover:border-blue-200 hover:bg-blue-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-50"
                    title="刷新方案产品"
                    :disabled="mallSolutionProductsState.loading"
                    @click="loadSelectedMallSolutionProducts({ force: true })"
                  >
                    <RotateCcw class="h-4 w-4" :class="mallSolutionProductsState.loading ? 'animate-spin' : ''" />
                  </button>
                  <button
                    v-if="mallSolutionProductsState.payload?.projectDetailUrl"
                    type="button"
                    class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-bold text-white transition-colors hover:bg-blue-700"
                    @click="openLoadedMallSolution"
                  >
                    <ExternalLink class="h-3.5 w-3.5" />
                    打开商城方案
                  </button>
                  <button v-if="hasStandardCrmPermission(crmPermission) && !opportunityRecycleMode && !isEditing" type="button"
                    class="h-8 rounded-md border border-slate-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:bg-blue-50"
                    @click="openSpecialPrice(selectedOpp)">{{ canApplySpecialPrice(selectedOpp) ? '特价申请' : '当前方案' }}</button>
                </div>
              </div>
              <p v-if="mallSolutionProductsState.payload?.specialPricing" class="mb-3 text-xs text-slate-600">
                CRM 核准总价 {{ formatProductMoney(mallSolutionProductsState.payload.specialPricing.total / 100) }}
                <template v-if="mallSolutionProductsState.payload.specialPricing.sourceChanged"> · 当前商城方案已有新版本</template>
              </p>

              <div v-if="mallSolutionProductsState.error" role="alert" class="mb-4 flex items-center justify-between gap-3 rounded-md border border-red-100 bg-red-50 px-3 py-2.5 text-sm font-medium text-red-600">
                <span>{{ mallSolutionProductsState.error }}</span>
                <button type="button" class="shrink-0 rounded-md border border-red-200 bg-white px-2.5 py-1 text-xs font-bold text-red-600 hover:bg-red-100" @click="loadSelectedMallSolutionProducts({ force: true })">重试</button>
              </div>

              <div v-if="mallSolutionProductsState.loading" class="flex min-h-[280px] flex-1 items-center justify-center rounded-md border border-gray-200 bg-white text-sm font-medium text-gray-400 shadow-sm">
                <Loader2 class="mr-2 h-4 w-4 animate-spin text-blue-500" />正在加载方案产品...
              </div>

              <div v-else-if="mallSolutionProductsState.payload && !selectedMallSolution" class="flex min-h-[280px] flex-1 flex-col items-center justify-center rounded-md border border-dashed border-gray-200 bg-white px-6 text-center shadow-sm">
                <Package class="h-8 w-8 text-gray-300" />
                <div class="mt-3 text-sm font-semibold text-gray-600">暂无审核通过的方案产品</div>
                <button v-if="mallSolutionProductsState.payload?.projectDetailUrl" type="button" class="mt-4 inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-100 bg-blue-50 px-3 text-xs font-bold text-blue-600 hover:bg-blue-100" @click="openLoadedMallSolution">
                  <ExternalLink class="h-3.5 w-3.5" />打开商城项目
                </button>
              </div>

              <div v-else-if="mallSolutionProductsState.payload" class="overflow-hidden rounded-md border border-gray-200 bg-white shadow-sm">
                <div class="overflow-auto">
                  <table class="w-full min-w-[1120px] border-separate border-spacing-0 text-sm">
                    <thead class="sticky top-0 z-10 bg-gray-50 text-xs font-semibold text-gray-500">
                      <tr>
                        <th class="w-14 border-b border-gray-200 px-3 py-2.5 text-center">序号</th>
                        <th class="w-36 border-b border-gray-200 px-3 py-2.5 text-center">所属空间</th>
                        <th class="min-w-[250px] border-b border-gray-200 px-3 py-2.5 text-left">产品</th>
                        <th class="w-48 border-b border-gray-200 px-3 py-2.5 text-left">品牌 / 型号</th>
                        <th class="w-24 border-b border-gray-200 px-3 py-2.5 text-center">数量</th>
                        <th class="w-20 border-b border-gray-200 px-3 py-2.5 text-center">单位</th>
                        <th class="w-32 border-b border-gray-200 px-3 py-2.5 text-right">方案单价</th>
                        <th class="w-32 border-b border-gray-200 px-3 py-2.5 text-right">行金额</th>
                        <th class="w-52 border-b border-gray-200 px-3 py-2.5 text-left">备注</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="(row, index) in selectedMallSolutionProducts" :key="row.id || `${row.productKey}-${index}`" class="transition-colors hover:bg-blue-50/40">
                        <td class="border-b border-gray-100 px-3 py-3 text-center text-xs font-semibold text-gray-400">{{ index + 1 }}</td>
                        <td class="border-b border-gray-100 px-3 py-3 text-center font-medium text-gray-600">{{ row.classroomType || '未分组' }}</td>
                        <td class="border-b border-gray-100 px-3 py-3">
                          <div class="font-semibold text-gray-800">{{ mallSolutionProductName(row) }}</div>
                          <div v-if="mallSolutionProductSku(row)" class="mt-0.5 font-mono text-[11px] text-gray-400">{{ mallSolutionProductSku(row) }}</div>
                        </td>
                        <td class="border-b border-gray-100 px-3 py-3 text-gray-600">{{ mallSolutionProductBrandModel(row) }}</td>
                        <td class="border-b border-gray-100 px-3 py-3 text-center font-mono font-semibold tabular-nums text-gray-700">{{ Number(row.quantity || 0).toLocaleString() }}</td>
                        <td class="border-b border-gray-100 px-3 py-3 text-center text-gray-500">{{ mallSolutionProductUnit(row) }}</td>
                        <td class="border-b border-gray-100 px-3 py-3 text-right font-mono font-semibold tabular-nums text-gray-700">{{ formatProductMoney(row.salespersonPrice ?? row.unitPrice) }}</td>
                        <td class="border-b border-gray-100 px-3 py-3 text-right font-mono font-bold tabular-nums text-blue-600">{{ formatProductMoney(mallSolutionProductSubtotal(row)) }}</td>
                        <td class="border-b border-gray-100 px-3 py-3 text-gray-500"><span class="line-clamp-3 whitespace-pre-wrap" :title="row.remark || ''">{{ row.remark || '-' }}</span></td>
                      </tr>
                      <tr v-if="!selectedMallSolutionProducts.length">
                        <td colspan="9" class="px-3 py-12 text-center text-sm text-gray-400">当前方案暂无产品</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>

          <div v-else-if="!drawerDetailsReady" class="flex-1 overflow-y-auto p-6">
            <div class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="h-4 w-28 rounded bg-gray-100" />
              <div class="mt-4 grid grid-cols-2 gap-3">
                <div v-for="i in 6" :key="i" class="h-12 rounded-md border border-gray-100 bg-gray-50" />
              </div>
            </div>
          </div>

          <div v-else-if="selectedIsProcurement" class="flex-1 space-y-5 overflow-y-auto p-6">
            <div class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="grid grid-cols-2 gap-3">
                <div
                  v-for="row in procurementInfoDetailRows(selectedOpp)"
                  :key="row.key"
                  class="rounded-md border border-gray-100 bg-gray-50 px-3 py-2"
                  :class="row.key === 'title' || row.key === 'content' ? 'col-span-2' : ''"
                >
                  <p class="mb-1 text-xs font-medium text-gray-400">{{ row.label }}</p>
                  <a
                    v-if="row.link && row.value && row.value !== '-'"
                    :href="row.value"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="crm-line-clamp-2 break-all text-sm font-semibold text-blue-600 hover:text-blue-700"
                    :title="row.value"
                  >
                    {{ row.value }}
                  </a>
                  <p
                    v-else-if="!['related_user_names', 'pending_user_names'].includes(row.key)"
                    class="whitespace-pre-wrap text-sm font-semibold leading-6 text-gray-800"
                    :class="row.key === 'content' ? 'max-h-[360px] overflow-auto' : row.key === 'ignore_reasons' ? 'max-h-[160px] overflow-auto' : 'crm-line-clamp-2'"
                    :title="row.value"
                    style="scrollbar-width:none"
                  >
                    {{ row.value || '-' }}
                  </p>
                  <div v-else-if="row.key === 'related_user_names'" class="flex flex-wrap gap-1" :title="row.value">
                    <span
                      v-for="name in procurementInfoRelatedNames(selectedOpp)"
                      :key="`detail-related-${name}`"
                      class="inline-flex max-w-full items-center rounded-full border border-blue-100 bg-blue-50 px-2 py-0.5 text-xs font-bold leading-5 text-blue-600"
                    >
                      <span class="truncate">{{ name }}</span>
                    </span>
                    <span v-if="!procurementInfoRelatedNames(selectedOpp).length" class="text-sm font-semibold text-gray-400">-</span>
                  </div>
                  <div v-else class="flex flex-wrap gap-1" :title="row.value">
                    <span
                      v-for="name in procurementInfoPendingNames(selectedOpp)"
                      :key="`detail-pending-${name}`"
                      class="inline-flex max-w-full items-center rounded-full border border-amber-100 bg-amber-50 px-2 py-0.5 text-xs font-bold leading-5 text-amber-700"
                    >
                      <span class="truncate">{{ name }}</span>
                    </span>
                    <span v-if="!procurementInfoPendingNames(selectedOpp).length" class="text-sm font-semibold text-gray-400">-</span>
                  </div>
                </div>
              </div>
              <div class="mt-3 grid grid-cols-2 gap-3">
                <div class="min-w-0 rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                  <div class="flex min-w-0 items-center justify-between gap-3">
                    <div class="min-w-0 flex-1">
                      <p class="mb-1 text-xs font-medium text-gray-400">源网址</p>
                      <p class="min-w-0 truncate text-xs font-medium text-slate-500" :title="procurementInfoUrlValue(selectedOpp, 'announcement_url')">{{ procurementInfoUrlValue(selectedOpp, 'announcement_url') || '-' }}</p>
                    </div>
                    <div class="flex shrink-0 items-center justify-end gap-2">
                      <button
                        type="button"
                        class="inline-flex h-7 w-[74px] shrink-0 items-center justify-center rounded-md px-2 text-[12px] font-bold transition-colors"
                        :class="procurementInfoUrlValue(selectedOpp, 'announcement_url') ? 'border border-blue-100 bg-blue-50 text-blue-600 hover:bg-blue-100' : 'cursor-not-allowed border border-slate-100 bg-slate-100 text-slate-300'"
                        :disabled="!procurementInfoUrlValue(selectedOpp, 'announcement_url')"
                        @click="copyProcurementInfoUrl(selectedOpp, 'announcement_url')"
                      >
                        <Loader2 v-if="procurementInfoCopyState.announcement_url === 'copying'" class="h-3.5 w-3.5 animate-spin" />
                        <span v-else>{{ procurementInfoCopyButtonText('announcement_url') }}</span>
                      </button>
                      <a
                        v-if="procurementInfoUrlValue(selectedOpp, 'announcement_url')"
                        :href="procurementInfoUrlValue(selectedOpp, 'announcement_url')"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="inline-flex h-7 shrink-0 items-center rounded-md border border-blue-100 bg-blue-50 px-2 text-[12px] font-bold text-blue-600 transition-colors hover:bg-blue-100"
                      >
                        打开网站
                      </a>
                      <span v-else class="inline-flex h-7 shrink-0 items-center rounded-md border border-slate-100 bg-slate-100 px-2 text-[12px] font-bold text-slate-300">打开网站</span>
                    </div>
                  </div>
                </div>
                <div class="min-w-0 rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
                  <div class="flex min-w-0 items-center justify-between gap-3">
                    <div class="min-w-0 flex-1">
                      <p class="mb-1 text-xs font-medium text-gray-400">乐采</p>
                      <p class="min-w-0 truncate text-xs font-medium text-slate-500" :title="procurementInfoUrlValue(selectedOpp, 'lecai_url')">{{ procurementInfoUrlValue(selectedOpp, 'lecai_url') || '-' }}</p>
                    </div>
                    <div class="flex shrink-0 items-center justify-end gap-2">
                      <button
                        type="button"
                        class="inline-flex h-7 w-[74px] shrink-0 items-center justify-center rounded-md px-2 text-[12px] font-bold transition-colors"
                        :class="procurementInfoUrlValue(selectedOpp, 'lecai_url') ? 'border border-emerald-100 bg-emerald-50 text-emerald-600 hover:bg-emerald-100' : 'cursor-not-allowed border border-slate-100 bg-slate-100 text-slate-300'"
                        :disabled="!procurementInfoUrlValue(selectedOpp, 'lecai_url')"
                        @click="copyProcurementInfoUrl(selectedOpp, 'lecai_url')"
                      >
                        <Loader2 v-if="procurementInfoCopyState.lecai_url === 'copying'" class="h-3.5 w-3.5 animate-spin" />
                        <span v-else>{{ procurementInfoCopyButtonText('lecai_url') }}</span>
                      </button>
                      <a
                        v-if="procurementInfoUrlValue(selectedOpp, 'lecai_url')"
                        :href="procurementInfoUrlValue(selectedOpp, 'lecai_url')"
                        target="_blank"
                        rel="noopener noreferrer"
                        class="inline-flex h-7 shrink-0 items-center rounded-md border border-emerald-100 bg-emerald-50 px-2 text-[12px] font-bold text-emerald-600 transition-colors hover:bg-emerald-100"
                      >
                        打开网站
                      </a>
                      <span v-else class="inline-flex h-7 shrink-0 items-center rounded-md border border-slate-100 bg-slate-100 px-2 text-[12px] font-bold text-slate-300">打开网站</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div v-else class="flex min-h-0 flex-1 overflow-hidden">
            <aside v-if="selectedHasLecaiLeadPanel" class="hidden w-[310px] shrink-0 overflow-y-auto border-r border-slate-200 bg-white p-4 md:block" style="scrollbar-width:none">
              <div class="mb-3 flex items-center justify-between gap-2">
                <div class="min-w-0">
                  <div class="text-[13px] font-bold text-slate-900">乐采线索</div>
                  <div class="mt-0.5 text-[11px] font-semibold text-slate-400">{{ opportunityLecaiAnnouncementLabel(selectedOpp) }}</div>
                </div>
                <span class="shrink-0 rounded-full border border-emerald-100 bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-emerald-600">乐采</span>
              </div>
              <div class="space-y-2">
                <div class="rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
                  <p class="mb-1 text-[11px] font-semibold text-slate-400">标题</p>
                  <p class="crm-line-clamp-3 text-[13px] font-bold leading-5 text-blue-700" :title="procurementInfoFieldValue(selectedLecaiLead, 'title')">{{ procurementInfoFieldValue(selectedLecaiLead, 'title') }}</p>
                </div>
                <div v-for="row in procurementLeadPanelRows(selectedLecaiLead)" :key="row.key" class="rounded-md border border-slate-100 bg-white px-3 py-2">
                  <p class="mb-1 text-[11px] font-semibold text-slate-400">{{ row.label }}</p>
                  <p class="crm-line-clamp-2 text-[12px] font-semibold leading-5 text-slate-700" :title="row.value">{{ row.value || '-' }}</p>
                </div>
                <div class="rounded-md border border-slate-100 bg-white px-3 py-2">
                  <p class="mb-1 text-[11px] font-semibold text-slate-400">正文</p>
                  <p class="max-h-[180px] overflow-y-auto whitespace-pre-wrap text-[12px] font-medium leading-5 text-slate-700" style="scrollbar-width:none" :title="procurementInfoFieldValue(selectedLecaiLead, 'content')">{{ procurementInfoFieldValue(selectedLecaiLead, 'content') }}</p>
                </div>
                <div class="grid grid-cols-2 gap-2 pt-1">
                  <a
                    v-if="procurementInfoUrlValue(selectedLecaiLead, 'announcement_url')"
                    :href="procurementInfoUrlValue(selectedLecaiLead, 'announcement_url')"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="inline-flex h-8 items-center justify-center rounded-md border border-blue-100 bg-blue-50 px-2 text-[12px] font-bold text-blue-600 transition-colors hover:bg-blue-100"
                  >
                    源网址
                  </a>
                  <span v-else class="inline-flex h-8 items-center justify-center rounded-md border border-slate-100 bg-slate-50 px-2 text-[12px] font-bold text-slate-300">源网址</span>
                  <a
                    v-if="procurementInfoUrlValue(selectedLecaiLead, 'lecai_url')"
                    :href="procurementInfoUrlValue(selectedLecaiLead, 'lecai_url')"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="inline-flex h-8 items-center justify-center rounded-md border border-emerald-100 bg-emerald-50 px-2 text-[12px] font-bold text-emerald-600 transition-colors hover:bg-emerald-100"
                  >
                    乐采
                  </a>
                  <span v-else class="inline-flex h-8 items-center justify-center rounded-md border border-slate-100 bg-slate-50 px-2 text-[12px] font-bold text-slate-300">乐采</span>
                </div>
              </div>
            </aside>

            <div class="min-w-0 flex-1 space-y-5 overflow-y-auto p-6">
            <div class="rounded-lg border border-gray-200 bg-white p-4 shadow-sm">
              <div class="grid grid-cols-2 gap-3">
                <div data-field="owner" class="flex min-h-[50px] items-center justify-between gap-4 rounded-md border bg-gray-50 px-4 py-2.5" :class="fieldErrors.has('owner') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-200'">
                  <div class="flex items-center gap-2" :class="fieldErrors.has('owner') ? 'text-red-500' : 'text-gray-500'">
                    <User class="h-4 w-4" />
                    <span class="text-xs font-medium">业务员<span class="ml-0.5 text-red-500">*</span></span>
                  </div>
                  <div v-if="isEditing && draft && canEditSelectedOpportunityOwner" class="crm-opp-edit-filter relative w-40" data-opp-edit-filter-key="owner" @mousedown.stop @click.stop>
                    <button type="button" class="crm-filter-trigger h-8 w-full px-3 text-sm" :class="{ 'is-active': draft.owner, 'is-open': oppEditFilterOpen === 'owner' }" @click="toggleOppEditFilter('owner')">
                      <span class="crm-filter-value">{{ oppEditLabel('owner') }}</span>
                      <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                    </button>
                    <div v-if="oppEditFilterOpen === 'owner'" class="crm-filter-menu z-[120] w-48">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="oppEditFilterSearch.owner" class="crm-filter-search" :placeholder="oppEditSearchPlaceholder('owner')" @click.stop @mousedown.stop @keydown="onOppEditFilterKeydown($event, 'owner')" />
                      </div>
                      <button v-for="(option, index) in filteredOppEditOptions('owner')" :key="option.value" type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': oppEditFilterActiveIndex.owner === index }" @click="selectOppEditOption('owner', option)">
                        <span class="truncate">{{ option.label }}</span>
                      </button>
                      <div v-if="!filteredOppEditOptions('owner').length" class="crm-filter-empty">无匹配人员</div>
                    </div>
                  </div>
                  <div v-else class="min-w-0 max-w-[13rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="(isEditing && draft ? draft.owner : getEffective(selectedOpp).owner) || '-'">{{ (isEditing && draft ? draft.owner : getEffective(selectedOpp).owner) || '-' }}</div>
                </div>

                <div data-field="dept" class="flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="flex items-center gap-2 text-gray-500">
                    <Building2 class="h-4 w-4" />
                    <span class="text-xs font-medium">所属部门</span>
                  </div>
                  <div class="min-w-0 max-w-[15rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="departmentLabelForOpportunityDraft() || '-'">{{ departmentLabelForOpportunityDraft() || '-' }}</div>
                </div>

                <div class="col-span-2 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="mb-2 flex items-center gap-2 text-gray-500">
                    <User class="h-4 w-4" />
                    <span class="text-xs font-medium">参与人员</span>
                  </div>
                  <div v-if="isEditing && draft" ref="oppParticipantPickerRef" class="relative">
                    <div class="flex min-h-[34px] flex-wrap items-center gap-1.5 rounded-md border border-gray-200 bg-white px-2 py-1.5 shadow-sm">
                      <span v-for="name in draft.participants || []" :key="name" class="inline-flex items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2 py-0.5 text-xs font-medium text-blue-700">
                        {{ name }}
                        <button type="button" class="rounded-sm px-0.5 text-blue-400 hover:bg-blue-100 hover:text-blue-700" @click.stop="removeOppParticipant(name)">×</button>
                      </span>
                      <input ref="oppParticipantSearchInput" v-model.trim="oppParticipantSearch" class="h-6 min-w-[8rem] flex-1 bg-transparent px-1 text-xs text-gray-700 outline-none" placeholder="搜索或选择人员" @focus="oppParticipantPickerOpen = true" @keydown="onOppParticipantSearchKeydown" />
                    </div>
                    <div v-if="oppParticipantPickerOpen" data-keyboard-menu class="crm-filter-menu z-[120] max-h-[276px] w-full min-w-[260px] overscroll-contain" @wheel.stop>
                      <button v-for="(employee, index) in oppParticipantSuggestions" :key="employee.userId || employee.name" data-keyboard-option type="button" class="crm-filter-option justify-start" :class="{ 'is-selected': oppParticipantActiveIndex === index }" @mousedown.prevent @click="addOppParticipant(employee.name)">
                        <span class="min-w-0 flex-1 truncate text-left">{{ employee.name }}</span>
                        <span class="ml-2 shrink-0 truncate text-[11px] font-medium" :class="oppParticipantActiveIndex === index ? 'text-blue-100' : 'text-slate-400'">
                          {{ employee.departments?.map(department => department.name).join(' / ') || employee.group || '未分配部门' }}
                        </span>
                      </button>
                      <div v-if="!oppParticipantSuggestions.length" class="crm-filter-empty">无可选人员</div>
                    </div>
                  </div>
                  <div v-else class="flex min-h-[1.75rem] flex-wrap items-center gap-1.5">
                    <span v-for="name in getEffective(selectedOpp).participants || []" :key="name" class="rounded-md border border-blue-100 bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700">{{ name }}</span>
                    <span v-if="!(getEffective(selectedOpp).participants || []).length" class="text-sm text-gray-400">-</span>
                  </div>
                </div>

                <div class="col-span-2 flex min-h-[50px] items-center justify-between gap-4 rounded-md border border-gray-200 bg-gray-50 px-4 py-2.5">
                  <div class="flex items-center gap-2 text-gray-500">
                    <User class="h-4 w-4" />
                    <span class="text-xs font-medium">负责方案</span>
                  </div>
                  <CrmSearchableSelect
                    v-if="isEditing && draft && canEditSelectedOpportunitySolutionOwner"
                    :model-value="draft.solutionOwnerUserId"
:options="solutionEmployeeOptions"
                    :employee-directory="solutionEmployees"
                    class="w-56"
                    placeholder="请选择方案人员"
                    search-placeholder="搜索方案人员"
                    empty-text="暂无方案人员"
                    aria-label="负责方案"
                    @change="draft.solutionOwnerUserId = String($event || ''); draft.solutionOwnerName = solutionEmployees.find(employee => employee.userId === String($event || ''))?.name || ''"
                  />
                  <div v-else class="min-w-0 max-w-[15rem] truncate text-right text-[15px] font-semibold text-gray-800" :title="(isEditing && draft ? draft.solutionOwnerName : getEffective(selectedOpp).solutionOwnerName) || '-'">
                    {{ (isEditing && draft ? draft.solutionOwnerName : getEffective(selectedOpp).solutionOwnerName) || '-' }}
                  </div>
                </div>
              </div>
            </div>

            <div class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">商机信息</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div data-field="name" class="col-span-2 border-b py-2" :class="fieldErrors.has('name') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('name') ? 'text-red-500' : 'text-gray-400'">项目名称 <span class="text-red-500">*</span></p>
                  <input v-if="isEditing && draft" v-model="draft.name" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <div v-else class="min-w-0 truncate text-[15px] font-semibold text-gray-800" :title="getEffective(selectedOpp).name || '-'">{{ getEffective(selectedOpp).name || '-' }}</div>
                </div>
                <div v-if="drawerStageValue() === '已签合同'" data-field="contractNo" class="col-span-2 border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">合同编号</p>
                  <input v-if="isEditing && draft" v-model="draft.contractNo" maxlength="128" aria-label="合同编号" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <div v-else class="min-w-0 truncate text-[15px] font-semibold text-gray-800" :title="getEffective(selectedOpp).contractNo || '-'">{{ getEffective(selectedOpp).contractNo || '-' }}</div>
                </div>
                <div v-if="drawerStageValue() === '已签合同'" data-field="orderTime" class="col-span-2 border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">订单时间</p>
                  <input v-if="isEditing && draft" v-model="draft.orderTime" type="date" aria-label="订单时间" class="w-full max-w-[14rem] rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <div v-else class="text-[15px] font-semibold text-gray-800">{{ getEffective(selectedOpp).orderTime || '-' }}</div>
                </div>
                <div v-if="isOpportunityPreSuccessStage()" data-field="probability" class="border-b py-2" :class="fieldErrors.has('probability') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('probability') ? 'text-red-500' : 'text-gray-400'">成功率 <span class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="crm-opp-edit-filter relative max-w-[12rem]" data-opp-edit-filter-key="probability" @mousedown.stop @click.stop>
                    <button type="button" class="crm-filter-trigger h-8 w-full px-3 text-sm" :class="{ 'is-active': draft.probability !== '' && draft.probability !== undefined && draft.probability !== null, 'is-open': oppEditFilterOpen === 'probability' }" @click="toggleOppEditFilter('probability')">
                      <span class="crm-filter-value">{{ oppEditLabel('probability') }}</span>
                      <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                    </button>
                    <div v-if="oppEditFilterOpen === 'probability'" class="crm-filter-menu z-[120] w-32">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="oppEditFilterSearch.probability" class="crm-filter-search" :placeholder="oppEditSearchPlaceholder('probability')" @click.stop @mousedown.stop @keydown="onOppEditFilterKeydown($event, 'probability')" />
                      </div>
                      <button v-for="(option, index) in filteredOppEditOptions('probability')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': oppEditFilterActiveIndex.probability === index }" @click="selectOppEditOption('probability', option)">{{ option.label }}</button>
                      <div v-if="!filteredOppEditOptions('probability').length" class="crm-filter-empty">无匹配成功率</div>
                    </div>
                  </div>
                  <div v-else class="font-mono text-[15px] font-semibold text-blue-600">{{ getEffective(selectedOpp).probability === '' || getEffective(selectedOpp).probability === undefined || getEffective(selectedOpp).probability === null ? '-' : `${getEffective(selectedOpp).probability}%` }}</div>
                </div>
                <div v-if="isOpportunityPreSuccessStage()" data-field="projectSituation" class="border-b py-2" :class="fieldErrors.has('projectSituation') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('projectSituation') ? 'text-red-500' : 'text-gray-400'">项目主被动情况 <span class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="crm-opp-edit-filter relative max-w-[12rem]" data-opp-edit-filter-key="projectSituation" @mousedown.stop @click.stop>
                    <button type="button" class="crm-filter-trigger h-8 w-full px-3 text-sm" :class="{ 'is-active': draft.projectSituation, 'is-open': oppEditFilterOpen === 'projectSituation' }" @click="toggleOppEditFilter('projectSituation')">
                      <span class="crm-filter-value">{{ oppEditLabel('projectSituation') }}</span>
                      <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
                    </button>
                    <div v-if="oppEditFilterOpen === 'projectSituation'" class="crm-filter-menu z-[120] w-40">
                      <div class="crm-filter-search-wrap">
                        <input v-model.trim="oppEditFilterSearch.projectSituation" class="crm-filter-search" :placeholder="oppEditSearchPlaceholder('projectSituation')" @click.stop @mousedown.stop @keydown="onOppEditFilterKeydown($event, 'projectSituation')" />
                      </div>
                      <button v-for="(option, index) in filteredOppEditOptions('projectSituation')" :key="option.value" type="button" class="crm-filter-option" :class="{ 'is-selected': oppEditFilterActiveIndex.projectSituation === index }" @click="selectOppEditOption('projectSituation', option)">{{ option.label }}</button>
                      <div v-if="!filteredOppEditOptions('projectSituation').length" class="crm-filter-empty">无匹配项目主被动情况</div>
                    </div>
	                  </div>
	                  <div v-else>
	                    <span class="inline-flex h-7 items-center justify-center rounded-full border px-3 text-xs font-semibold" :class="projectSituationBadge(selectedOpp).class">{{ projectSituationBadge(selectedOpp).label }}</span>
	                  </div>
	                </div>
                <div v-if="isOpportunityPreSuccessStage()" data-field="bidControlLevel" class="border-b py-2" :class="fieldErrors.has('bidControlLevel') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-1 text-xs" :class="fieldErrors.has('bidControlLevel') ? 'text-red-500' : 'text-gray-400'">控标参数 <span class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="grid max-w-[18rem] grid-cols-3 gap-1.5">
                    <button
                      v-for="option in oppBidControlLevelOptions"
                      :key="option.value"
                      type="button"
                      class="h-8 rounded-md border px-2 text-xs font-semibold transition-colors"
                      :class="draft.bidControlLevel === option.value ? 'border-blue-500 bg-blue-50 text-blue-700 shadow-sm' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50'"
                      @click="updateDraft('bidControlLevel', option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                  <div v-else class="text-[15px] font-semibold text-gray-800">{{ getEffective(selectedOpp).bidControlLevel || '-' }}</div>
                </div>
                <div v-if="isOpportunityPreSuccessStage()" data-field="bidScoreLevel" class="border-b py-2" :class="fieldErrors.has('bidScoreLevel') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-1 text-xs" :class="fieldErrors.has('bidScoreLevel') ? 'text-red-500' : 'text-gray-400'">评分标准 <span class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="grid max-w-[14rem] grid-cols-3 gap-1.5">
                    <button
                      v-for="option in oppBidScoreLevelOptions"
                      :key="option.value"
                      type="button"
                      class="h-8 rounded-md border px-2 text-xs font-semibold transition-colors"
                      :class="draft.bidScoreLevel === option.value ? 'border-blue-500 bg-blue-50 text-blue-700 shadow-sm' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50'"
                      @click="updateDraft('bidScoreLevel', option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                  <div v-else class="text-[15px] font-semibold text-gray-800">{{ getEffective(selectedOpp).bidScoreLevel || '-' }}</div>
                </div>
                <div v-if="isOpportunityPreSuccessStage()" data-field="bidStrategy" class="col-span-2 border-b py-2" :class="fieldErrors.has('bidStrategy') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('bidStrategy') ? 'text-red-500' : 'text-gray-400'">{{ bidStrategyLabelForSituation(isEditing && draft ? draft.projectSituation : getEffective(selectedOpp).projectSituation) }} <span class="text-red-500">*</span></p>
                  <textarea
                    v-if="isEditing && draft"
                    v-model="draft.bidStrategy"
                    rows="2"
                    class="w-full resize-none rounded-md border border-gray-200 bg-white px-2 py-1 text-sm leading-relaxed text-gray-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                  />
                  <div v-else class="whitespace-pre-wrap text-sm leading-relaxed text-gray-700">{{ getEffective(selectedOpp).bidStrategy || '-' }}</div>
                </div>
	                <div data-field="ourAmount" class="border-b py-2" :class="fieldErrors.has('ourAmount') ? 'border-red-300' : 'border-gray-50'">
	                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('ourAmount') ? 'text-red-500' : 'text-gray-400'">{{ opportunityOurAmountLabel() }} <span class="text-red-500">*</span></p>
	                  <div v-if="isEditing && draft" class="flex items-center gap-1">
	                    <span class="text-sm font-semibold text-blue-600">¥</span>
	                    <input :value="amountInputDisplay(draft.ourAmount)" type="text" inputmode="decimal" placeholder=" " class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 font-mono text-sm font-semibold text-blue-600 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateAmountDraft('ourAmount', $event.target.value)" />
	                    <span class="text-sm font-semibold text-blue-600">元</span>
	                  </div>
	                  <div v-else class="font-mono text-[15px] font-semibold text-blue-600">{{ formatAmountDetail(getEffective(selectedOpp).ourAmount) }}</div>
	                </div>
	                <div data-field="totalAmount" class="border-b py-2" :class="fieldErrors.has('totalAmount') ? 'border-red-300' : 'border-gray-50'">
	                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('totalAmount') ? 'text-red-500' : 'text-gray-400'">项目总金额 <span class="text-red-500">*</span></p>
	                  <div v-if="isEditing && draft" class="flex items-center gap-1">
	                    <span class="text-sm font-semibold text-gray-700">¥</span>
	                    <input :value="amountInputDisplay(draft.totalAmount)" type="text" inputmode="decimal" placeholder=" " class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 font-mono text-sm font-semibold text-gray-900 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateAmountDraft('totalAmount', $event.target.value)" />
	                    <span class="text-sm font-semibold text-gray-700">元</span>
	                  </div>
	                  <div v-else class="font-mono text-[15px] font-semibold text-gray-800">{{ formatAmountDetail(getEffective(selectedOpp).totalAmount) }}</div>
	                </div>
                <div data-field="projectTime" class="border-b py-2" :class="fieldErrors.has('projectTime') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('projectTime') ? 'text-red-500' : 'text-gray-400'">项目时间 <span class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="flex max-w-[15rem] items-center gap-2">
                    <CrmSearchableSelect
                      :model-value="currentProjectTimeYear()"
                      :options="oppProjectTimeYears.map(year => ({ value: year, label: `${year}年` }))"
                      class="w-[7rem]"
                      :clearable="false"
                      search-placeholder="搜索年份"
                      aria-label="项目年份"
                      @change="handleOppProjectTimeYearChange"
                    />
                    <CrmSearchableSelect
                      :model-value="currentProjectTimeMonth()"
                      :options="oppProjectTimeMonths"
                      class="w-[6.5rem]"
                      placeholder="月份"
                      search-placeholder="搜索月份"
                      aria-label="项目月份"
                      @change="handleOppProjectTimeMonthChange"
                    />
                  </div>
                  <div v-else class="text-[15px] font-semibold text-gray-800">{{ getEffective(selectedOpp).projectTime ? `${getEffective(selectedOpp).projectTime.replace('-', '年')}月` : '-' }}</div>
                </div>
                <div data-field="orderType" class="border-b py-2" :class="fieldErrors.has('orderType') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('orderType') ? 'text-red-500' : 'text-gray-400'">订单类型 <span class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="flex max-w-[18rem] items-center gap-2">
                    <button
                      v-for="option in oppOrderTypeOptions"
                      :key="option.value"
                      type="button"
                      class="h-8 rounded-full border px-4 text-xs font-semibold transition-colors"
                      :class="draft.orderType === option.value ? 'border-blue-600 bg-blue-600 text-white shadow-sm' : 'border-gray-200 bg-gray-100 text-gray-500 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-600'"
                      @click="updateDraft('orderType', option.value)"
                    >
                      {{ option.label }}
                    </button>
	                  </div>
	                  <div v-else>
	                    <span class="inline-flex h-7 items-center justify-center rounded-full border px-3 text-xs font-semibold" :class="orderTypeBadge(selectedOpp).class">{{ orderTypeBadge(selectedOpp).label }}</span>
	                  </div>
	                </div>
              </div>
            </div>

            <div v-if="isIntegrationOrderType(isEditing && draft ? draft.orderType : getEffective(selectedOpp).orderType)" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">集成信息</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div data-field="integrationWorkTypes" class="col-span-2 border-b py-2" :class="integrationFieldHasError('integrationWorkTypes') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-1 text-xs" :class="integrationFieldHasError('integrationWorkTypes') ? 'text-red-500' : 'text-gray-400'">项目销售内容 <span v-if="isIntegrationFieldsRequired()" class="text-red-500">*</span></p>
                  <div v-if="isEditing && draft" class="max-w-[42rem] space-y-2">
                    <div class="grid grid-cols-4 gap-2">
                      <span
                        v-for="option in integrationWorkTypeOptions"
                        :key="option.value"
                        class="flex h-8 cursor-default items-center justify-center rounded-md border px-2 text-xs font-semibold transition-colors"
                        :class="isIntegrationWorkTypeSelected(option.value) ? 'border-blue-200 bg-blue-50 text-blue-700 shadow-sm' : 'border-gray-200 bg-gray-50 text-gray-400'"
                      >
                        {{ option.label }}
                      </span>
                    </div>
                    <div class="grid grid-cols-3 gap-2">
                      <button
                        v-for="option in integrationWorkPresetOptions"
                        :key="option.label"
                        type="button"
                        class="flex h-8 items-center justify-center rounded-md border px-2 text-xs font-semibold transition-colors"
                        :class="isIntegrationWorkPresetSelected(option) ? 'border-blue-600 bg-blue-600 text-white shadow-sm shadow-blue-100' : integrationFieldHasError('integrationWorkTypes') ? 'border-red-200 bg-red-50 text-red-500 hover:border-red-300' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'"
                        @click="selectIntegrationWorkPreset(option)"
                      >
                        {{ option.label }}
                      </button>
                    </div>
                  </div>
                  <div v-else class="flex min-h-[2rem] flex-wrap items-center gap-1.5">
                    <span v-if="selectedIntegrationWorkPreset(getEffective(selectedOpp))" class="rounded-md border border-blue-100 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700">{{ selectedIntegrationWorkPreset(getEffective(selectedOpp)).label }}</span>
                    <template v-else-if="selectedIntegrationWorkOptions(getEffective(selectedOpp)).length">
                      <span v-for="option in selectedIntegrationWorkOptions(getEffective(selectedOpp))" :key="option.value" class="rounded-md border border-blue-100 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700">{{ option.label }}</span>
                    </template>
                    <span v-else class="text-sm text-gray-400">-</span>
                  </div>
                </div>
                <div
                  v-if="selectedIntegrationWorkOptions(isEditing && draft ? draft : getEffective(selectedOpp)).length"
                  class="col-span-2 border-b border-gray-50 py-2"
                >
                  <div class="grid gap-3" :style="integrationWorkGridStyle(isEditing && draft ? draft : getEffective(selectedOpp))">
                    <div v-for="option in selectedIntegrationWorkOptions(isEditing && draft ? draft : getEffective(selectedOpp))" :key="option.value" :data-field="option.field">
                      <p class="mb-1 text-xs" :class="integrationFieldHasError(option.field) ? 'text-red-500' : 'text-gray-400'">{{ option.inputLabel }} <span v-if="isIntegrationFieldsRequired()" class="text-red-500">*</span></p>
                      <input
                        v-if="isEditing && draft"
                        :value="draft[option.field]"
                        class="h-8 w-full rounded-md border bg-white px-2 text-sm font-semibold text-gray-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                        :class="integrationFieldHasError(option.field) ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-200'"
                        @input="updateDraft(option.field, $event.target.value)"
                      />
                      <div v-else class="min-h-8 rounded-md border border-gray-100 bg-gray-50 px-2 py-1.5 text-sm font-semibold text-gray-700">{{ getEffective(selectedOpp)[option.field] || '-' }}</div>
                    </div>
                  </div>
                </div>
                <div
                  class="col-span-2 grid grid-cols-2 gap-x-8 border-b py-2"
                  :class="integrationFieldHasError('expectedCompletionStartDate') || integrationFieldHasError('expectedCompletionEndDate') || integrationFieldHasError('deadlineMustFinish') ? 'border-red-300' : 'border-gray-50'"
                >
                  <div data-field="expectedCompletionStartDate">
                    <p class="mb-0.5 text-xs" :class="integrationFieldHasError('expectedCompletionStartDate') || integrationFieldHasError('expectedCompletionEndDate') ? 'text-red-500' : 'text-gray-400'">预计完成时间 <span v-if="isIntegrationFieldsRequired()" class="text-red-500">*</span></p>
                    <div v-if="isEditing && draft" class="flex max-w-[24rem] items-center gap-2">
                      <input
                        :value="draft.expectedCompletionStartDate"
                        type="date"
                        class="h-8 w-[11rem] rounded-md border border-gray-200 bg-white px-2 text-sm font-semibold text-gray-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                        :class="integrationFieldHasError('expectedCompletionStartDate') ? 'border-red-400 ring-2 ring-red-100 focus:border-red-400 focus:ring-red-100' : 'border-gray-200'"
                        @input="updateDraft('expectedCompletionStartDate', $event.target.value)"
                      />
                      <span class="text-xs font-semibold text-gray-400">~</span>
                      <input
                        data-field="expectedCompletionEndDate"
                        :value="draft.expectedCompletionEndDate"
                        type="date"
                        class="h-8 w-[11rem] rounded-md border border-gray-200 bg-white px-2 text-sm font-semibold text-gray-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                        :class="integrationFieldHasError('expectedCompletionEndDate') ? 'border-red-400 ring-2 ring-red-100 focus:border-red-400 focus:ring-red-100' : 'border-gray-200'"
                        @input="updateDraft('expectedCompletionEndDate', $event.target.value)"
                      />
                    </div>
                    <div v-else class="text-[15px] font-semibold text-gray-800">{{ expectedCompletionRangeText(getEffective(selectedOpp)) }}</div>
                  </div>
                  <div data-field="deadlineMustFinish">
                    <p class="mb-0.5 text-xs" :class="integrationFieldHasError('deadlineMustFinish') ? 'text-red-500' : 'text-gray-400'">是否期限内必须完成 <span v-if="isIntegrationFieldsRequired()" class="text-red-500">*</span></p>
                    <div v-if="isEditing && draft" class="grid max-w-[15rem] grid-cols-2 gap-1.5">
                      <button
                        type="button"
                        class="h-8 rounded-md border px-2 text-xs font-semibold transition-colors"
                        :class="draft.deadlineMustFinish === true ? 'border-blue-500 bg-blue-50 text-blue-700 shadow-sm' : integrationFieldHasError('deadlineMustFinish') ? 'border-red-200 bg-red-50 text-red-500 hover:border-red-300' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50'"
                        @click="updateDraft('deadlineMustFinish', true)"
                      >
                        必须完成
                      </button>
                      <button
                        type="button"
                        class="h-8 rounded-md border px-2 text-xs font-semibold transition-colors"
                        :class="draft.deadlineMustFinish === false ? 'border-blue-500 bg-blue-50 text-blue-700 shadow-sm' : integrationFieldHasError('deadlineMustFinish') ? 'border-red-200 bg-red-50 text-red-500 hover:border-red-300' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50'"
                        @click="updateDraft('deadlineMustFinish', false)"
                      >
                        否
                      </button>
                    </div>
                    <div v-else class="text-[15px] font-semibold text-gray-800">{{ deadlineMustFinishText(getEffective(selectedOpp)) }}</div>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="drawerStageValue() === '挂网投标'" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">投标信息</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div data-field="bidTime" class="border-b py-2" :class="fieldErrors.has('bidTime') ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="fieldErrors.has('bidTime') ? 'text-red-500' : 'text-gray-400'">投标时间 <span class="text-red-500">*</span></p>
                  <input v-if="isEditing && draft" v-model="draft.bidTime" type="date" class="w-full max-w-[14rem] rounded-md border bg-white px-2 py-1 text-sm outline-none focus:ring-2" :class="fieldErrors.has('bidTime') ? 'border-red-400 ring-2 ring-red-100 focus:border-red-400 focus:ring-red-100' : 'border-gray-200 focus:border-blue-400 focus:ring-blue-100'" />
                  <div v-else class="text-[15px] font-semibold text-gray-800">{{ getEffective(selectedOpp).bidTime || '-' }}</div>
                </div>
                <div data-field="bidRemark" class="col-span-2 border-b border-gray-50 py-2">
                  <p class="mb-0.5 text-xs text-gray-400">投标备注</p>
                  <textarea v-if="isEditing && draft" v-model="draft.bidRemark" rows="2" class="w-full resize-none rounded-md border border-gray-200 bg-white px-2 py-1 text-sm leading-relaxed text-gray-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <div v-else class="text-sm leading-relaxed text-gray-700">{{ getEffective(selectedOpp).bidRemark || '-' }}</div>
                </div>
              </div>
            </div>

            <div v-if="drawerStatusValue() !== '失败/放弃' && drawerStageValue() === '中标待签'" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">中标待签</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div data-field="winRecord" class="col-span-2 border-b py-2" :class="fieldErrors.has('winRecord') ? 'border-red-300' : 'border-gray-50'">
                  <div class="mb-1.5 flex items-center justify-between gap-3">
                    <p class="text-xs" :class="fieldErrors.has('winRecord') ? 'text-red-500' : 'text-gray-400'">中标记录 <span class="text-red-500">*</span></p>
                    <span v-if="uploadingContractInfoFile" class="text-xs font-medium text-blue-500">上传中...</span>
                  </div>
                  <div v-if="isEditing && draft" class="rounded-md border bg-white" :class="fieldErrors.has('winRecord') ? 'border-red-300 ring-2 ring-red-100' : 'border-gray-200 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'">
                    <div class="flex items-center gap-1 border-b border-gray-100 bg-gray-50 px-2 py-1.5">
                      <button type="button" class="rounded-md p-1.5 text-gray-500 hover:bg-white hover:text-blue-600" title="加粗" @mousedown.prevent @click="runContractInfoCommand('bold')">
                        <Bold class="h-3.5 w-3.5" />
                      </button>
                      <button type="button" class="rounded-md p-1.5 text-gray-500 hover:bg-white hover:text-blue-600" title="斜体" @mousedown.prevent @click="runContractInfoCommand('italic')">
                        <Italic class="h-3.5 w-3.5" />
                      </button>
                      <button type="button" class="rounded-md p-1.5 text-gray-500 hover:bg-white hover:text-blue-600" title="列表" @mousedown.prevent @click="runContractInfoCommand('insertUnorderedList')">
                        <List class="h-3.5 w-3.5" />
                      </button>
                      <div class="mx-1 h-4 w-px bg-gray-200" />
                      <button
                        type="button"
                        class="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
                        :disabled="uploadingContractInfoFile"
                        @mousedown.prevent
                        @click="triggerContractInfoFileUpload"
                      >
                        <Image class="h-3.5 w-3.5" />
                        截图/附件
                      </button>
                      <input ref="contractInfoFileInput" type="file" multiple class="hidden" @change="onContractInfoFilesChange" />
                    </div>
                    <div
                      ref="contractInfoEditor"
                      class="min-h-[150px] overflow-auto px-3 py-2 text-sm leading-6 text-gray-700 outline-none"
                      contenteditable="true"
                      @input="onContractInfoInput"
                      @blur="onContractInfoInput"
                      @paste="onContractInfoPaste"
                      @drop="onContractInfoDrop"
                      @dragover.prevent
                    />
                  </div>
	                  <div v-else ref="contractInfoView" class="min-h-[2.5rem] rounded-md border border-gray-100 bg-gray-50/60 px-3 py-2 text-sm leading-6 text-gray-700" @click="onContractInfoRichClick">
	                    <div v-if="activeRichRecordDisplayHtml" v-html="activeRichRecordDisplayHtml" />
                    <span v-else class="text-gray-400">-</span>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="drawerStatusValue() === '失败/放弃'" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-rose-500" />
                <h4 class="text-[13px] font-semibold text-gray-900">失败/放弃</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div data-field="failureReason" class="col-span-2 border-b py-2" :class="fieldErrors.has('failureReason') ? 'border-red-300' : 'border-gray-50'">
                  <div class="mb-1.5 flex items-center justify-between gap-3">
                    <p class="text-xs" :class="fieldErrors.has('failureReason') ? 'text-red-500' : 'text-gray-400'">失败放弃说明 <span class="text-red-500">*</span></p>
                    <span v-if="uploadingContractInfoFile" class="text-xs font-medium text-blue-500">上传中...</span>
                  </div>
                  <div v-if="isEditing && draft" class="rounded-md border bg-white" :class="fieldErrors.has('failureReason') ? 'border-red-300 ring-2 ring-red-100' : 'border-gray-200 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100'">
                    <div class="flex items-center gap-1 border-b border-gray-100 bg-gray-50 px-2 py-1.5">
                      <button type="button" class="rounded-md p-1.5 text-gray-500 hover:bg-white hover:text-blue-600" title="加粗" @mousedown.prevent @click="runContractInfoCommand('bold')">
                        <Bold class="h-3.5 w-3.5" />
                      </button>
                      <button type="button" class="rounded-md p-1.5 text-gray-500 hover:bg-white hover:text-blue-600" title="斜体" @mousedown.prevent @click="runContractInfoCommand('italic')">
                        <Italic class="h-3.5 w-3.5" />
                      </button>
                      <button type="button" class="rounded-md p-1.5 text-gray-500 hover:bg-white hover:text-blue-600" title="列表" @mousedown.prevent @click="runContractInfoCommand('insertUnorderedList')">
                        <List class="h-3.5 w-3.5" />
                      </button>
                      <div class="mx-1 h-4 w-px bg-gray-200" />
                      <button
                        type="button"
                        class="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300"
                        :disabled="uploadingContractInfoFile"
                        @mousedown.prevent
                        @click="triggerContractInfoFileUpload"
                      >
                        <Image class="h-3.5 w-3.5" />
                        截图/附件
                      </button>
                      <input ref="contractInfoFileInput" type="file" multiple class="hidden" @change="onContractInfoFilesChange" />
                    </div>
                    <div
                      ref="contractInfoEditor"
                      class="min-h-[150px] overflow-auto px-3 py-2 text-sm leading-6 text-gray-700 outline-none"
                      contenteditable="true"
                      @input="onContractInfoInput"
                      @blur="onContractInfoInput"
                      @paste="onContractInfoPaste"
                      @drop="onContractInfoDrop"
                      @dragover.prevent
                    />
                  </div>
	                  <div v-else ref="contractInfoView" class="min-h-[2.5rem] rounded-md border border-gray-100 bg-gray-50/60 px-3 py-2 text-sm leading-6 text-gray-700" @click="onContractInfoRichClick">
	                    <div v-if="activeRichRecordDisplayHtml" v-html="activeRichRecordDisplayHtml" />
                    <span v-else class="text-gray-400">-</span>
                  </div>
                </div>
              </div>
            </div>

            <div class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2">
                <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
                <h4 class="text-[13px] font-semibold text-gray-900">项目情况</h4>
              </div>
              <div class="grid grid-cols-2 gap-x-8 gap-y-3">
                <div v-for="field in [
                  ['purchaseNeed', '项目采购需求内容'],
                  ['classroomCount', '涉及教室间数'],
                  ['canParticipate', '我方可以参与产品'],
                  ['cannotParticipate', '不能参与产品及原因'],
                ]" :key="field[0]" :data-field="field[0]" class="border-b py-2" :class="opportunityProjectFieldHasError(field[0]) ? 'border-red-300' : 'border-gray-50'">
                  <p class="mb-0.5 text-xs" :class="opportunityProjectFieldHasError(field[0]) ? 'text-red-500' : 'text-gray-400'">{{ field[1] }} <span v-if="isOpportunityProjectFieldsRequired(drawerStageValue())" class="text-red-500">*</span></p>
                  <textarea v-if="isEditing && draft && field[0] !== 'classroomCount'" :value="draft[field[0]]" rows="2" class="w-full resize-none rounded-md border border-gray-200 bg-white px-2 py-1 text-sm leading-relaxed text-gray-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @input="updateDraft(field[0], $event.target.value)" />
                  <input v-else-if="isEditing && draft" v-model="draft.classroomCount" class="w-full rounded-md border border-gray-200 bg-white px-2 py-1 text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" />
                  <div v-else class="text-sm leading-relaxed text-gray-700">{{ getEffective(selectedOpp)[field[0]] || '-' }}</div>
                </div>
              </div>
            </div>

            <div>
              <h4 class="mb-3 flex items-center gap-1.5 text-[13px] font-bold text-gray-900"><Building2 class="h-4 w-4 text-blue-500" /> 客户与伙伴</h4>
              <div class="grid grid-cols-2 gap-3 rounded-2xl border border-gray-100 bg-gray-50/50 p-4 shadow-sm">
                <div data-field="customerName" class="rounded-xl border bg-white p-3 shadow-sm" :class="fieldErrors.has('customerName') ? 'border-red-400 ring-2 ring-red-100' : 'border-gray-100'">
                  <p class="mb-1 text-[12px] font-medium" :class="fieldErrors.has('customerName') ? 'text-red-500' : 'text-gray-500'">终端用户<span class="ml-0.5 text-red-500">*</span></p>
                  <div v-if="isEditing && draft && canEditOpportunityCustomerData" class="relative" data-opp-customer-picker>
                    <input
                      ref="oppCustomerSearchInput"
                      :value="oppCustomerFocused ? oppCustomerSearch : draft.customerName"
                      class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择客户"
                      @focus="openOppCustomerPicker"
                      @input="oppCustomerSearch = $event.target.value"
                      @keydown="onOppCustomerKeydown"
                    />
                    <div v-if="oppCustomerFocused" data-keyboard-menu class="absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg">
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateOppCustomer"
                          type="button"
                          class="flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
                          @mousedown.prevent
                          @click="requestCreateOppCustomer"
                        >
                          <Plus class="h-3.5 w-3.5 shrink-0" />
                          <span class="min-w-0 truncate">{{ oppCustomerCreateName ? `新增终端用户：${oppCustomerCreateName}` : '新增终端用户' }}</span>
                        </button>
                        <button
                          v-for="(customer, index) in oppCustomerSuggestions"
                          :key="customer.id"
                          data-keyboard-option
                          type="button"
                          class="w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="oppCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectOppCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customerDisplayName(customer) }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="oppCustomerLoading" class="px-4 py-3 text-center text-sm text-gray-400">搜索中...</div>
                        <div v-else-if="!oppCustomerSuggestions.length && !canCreateOppCustomer" class="px-4 py-3 text-center text-sm text-gray-400">无匹配客户</div>
                      </div>
                    </div>
                  </div>
                  <button
                    v-else
                    type="button"
                    class="block max-w-full truncate text-left text-[13px] font-bold text-blue-600 transition-colors hover:text-blue-700 hover:underline"
                    @click="openOpportunityCustomerDetail(selectedOpp)"
                  >
                    {{ opportunityCustomerDisplayName(selectedOpp) || '-' }}
                  </button>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">终端用户省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress(customerByDraft()) : customerDisplayAddress(getEffectiveCustomer(selectedOpp)) }}</p>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm" data-field="signingCustomerName">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">签订单位</p>
                  <div v-if="isEditing && draft && canEditOpportunityCustomerData" class="relative" data-signing-customer-picker>
                    <input
                      ref="signingCustomerSearchInput"
                      :value="signingCustomerFocused ? signingCustomerSearch : draft.signingCustomerName"
                      aria-label="签订单位"
                      class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 pr-8 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择客户"
                      @focus="openSigningCustomerPicker"
                      @input="signingCustomerSearch = $event.target.value"
                      @keydown="onSigningCustomerKeydown"
                    />
                    <button v-if="draft.signingCustomerName" type="button" class="absolute right-1 top-1 rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="清空签订单位" aria-label="清空签订单位" @mousedown.prevent @click="clearSigningCustomer"><X class="h-3.5 w-3.5" /></button>
                    <div v-if="signingCustomerFocused" data-keyboard-menu class="absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg">
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateSigningCustomer"
                          type="button"
                          class="flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
                          @mousedown.prevent
                          @click="requestCreateSigningCustomer"
                        >
                          <Plus class="h-3.5 w-3.5 shrink-0" />
                          <span class="min-w-0 truncate">{{ signingCustomerCreateName ? `新增签订单位：${signingCustomerCreateName}` : '新增签订单位' }}</span>
                        </button>
                        <button
                          v-for="(customer, index) in signingCustomerSuggestions"
                          :key="customer.id"
                          data-keyboard-option
                          type="button"
                          class="w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="signingCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectSigningCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customerDisplayName(customer) }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="signingCustomerLoading" class="px-4 py-3 text-center text-sm text-gray-400">搜索中...</div>
                        <div v-else-if="!signingCustomerSuggestions.length && !canCreateSigningCustomer" class="px-4 py-3 text-center text-sm text-gray-400">无匹配客户</div>
                      </div>
                    </div>
                  </div>
                  <button
                    v-else
                    type="button"
                    class="block max-w-full truncate text-left text-[13px] font-bold text-blue-600 transition-colors hover:text-blue-700 hover:underline disabled:cursor-default disabled:text-gray-900 disabled:no-underline"
                    :disabled="!getEffectiveSigningCustomer(selectedOpp)?.id && !getEffectiveSigningCustomer(selectedOpp)?.name"
                    @click="openOpportunitySigningCustomerDetail(selectedOpp)"
                  >
                    {{ opportunitySigningCustomerDisplayName(selectedOpp) || '-' }}
                  </button>
                </div>
                <div class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">签订单位省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress(signingCustomerByDraft()) : customerDisplayAddress(getEffectiveSigningCustomer(selectedOpp)) }}</p>
                </div>
                <div v-if="shouldShowDealerFields()" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm" data-field="dealerCustomerName">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">经销商用户</p>
                  <div v-if="isEditing && draft && canEditOpportunityCustomerData" class="relative" data-dealer-customer-picker>
                    <input
                      :value="dealerCustomerFocused ? dealerCustomerSearch : draft.dealerCustomerName"
                      aria-label="经销商用户"
                      class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-[13px] font-bold text-gray-900 shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                      placeholder="搜索选择经销商"
                      @focus="openDealerCustomerPicker"
                      @input="onDealerCustomerSearchInput($event.target.value)"
                      @keydown="onDealerCustomerKeydown"
                    />
                    <button v-if="draft.dealerCustomerName" type="button" class="absolute right-1 top-1 rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="清空" @mousedown.prevent @click="clearDealerCustomer"><X class="h-3.5 w-3.5" /></button>
                    <div v-if="dealerCustomerFocused" data-keyboard-menu class="absolute left-0 right-0 top-full z-[120] mt-1 flex max-h-[252px] flex-col overflow-hidden rounded-xl border border-gray-200 bg-white shadow-lg">
                      <div data-keyboard-scroll class="flex-1 overflow-y-auto" style="scrollbar-width:none">
                        <button
                          v-if="canCreateDealerCustomer"
                          type="button"
                          class="flex w-full items-center gap-2 border-b border-gray-100 px-3 py-2 text-left text-sm font-medium text-blue-600 transition-colors hover:bg-blue-50"
                          @mousedown.prevent
                          @click="requestCreateDealerCustomer"
                        >
                          <Plus class="h-3.5 w-3.5 shrink-0" />
                          <span class="min-w-0 truncate">{{ dealerCustomerCreateName ? `新增经销商用户：${dealerCustomerCreateName}` : '新增经销商用户' }}</span>
                        </button>
                        <button
                          v-for="(customer, index) in dealerCustomerSuggestions"
                          :key="customer.id"
                          data-keyboard-option
                          type="button"
                          class="w-full px-3 py-2 text-left text-sm transition-colors"
                          :class="dealerCustomerActiveIndex === index ? 'bg-blue-50' : 'hover:bg-blue-50'"
                          @mousedown.prevent
                          @click="selectDealerCustomer(customer)"
                        >
                          <div class="truncate font-medium text-gray-800">{{ customerDisplayName(customer) }}</div>
                          <div class="truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</div>
                        </button>
                        <div v-if="dealerCustomerLoading" class="px-4 py-3 text-center text-sm text-gray-400">搜索中...</div>
                        <div v-else-if="!dealerCustomerSuggestions.length && !canCreateDealerCustomer" class="px-4 py-3 text-center text-sm text-gray-400">无匹配经销商</div>
                      </div>
                    </div>
                  </div>
                  <p v-else class="truncate text-[13px] font-bold text-gray-900">{{ getEffective(selectedOpp).dealerCustomerName || '-' }}</p>
                </div>
                <div v-if="shouldShowDealerFields()" class="rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <p class="mb-1 text-[12px] font-medium text-gray-500">经销商省市区域</p>
                  <p class="truncate text-[13px] font-bold text-gray-900">{{ isEditing && draft ? customerDisplayAddress({ province: draft.dealerCustomerProvince, city: draft.dealerCustomerCity }) : customerDisplayAddress({ province: getEffective(selectedOpp).dealerCustomerProvince, city: getEffective(selectedOpp).dealerCustomerCity }) }}</p>
                </div>
                <div v-if="shouldShowCustomerPartnerLists()" class="col-span-2 rounded-xl border border-gray-100 bg-white p-3 shadow-sm">
                  <div class="mb-1.5 flex items-center justify-between">
                    <p class="text-[12px] font-medium text-gray-500">终端用户关键人</p>
                    <span class="text-[11px] text-gray-400">{{ canSelectOpportunityContact ? (selectedOpportunityCustomerId() ? '单选联系人' : '请先选择客户') : '只读' }}</span>
                  </div>
                  <template v-if="showOpportunityContactsTable">
                    <div class="crm-data-scroll overflow-auto rounded-lg border border-gray-200 bg-white" :class="canSelectOpportunityContact ? 'cursor-grab active:cursor-grabbing' : ''" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
                      <table class="w-full min-w-[780px] table-fixed border-separate border-spacing-0 text-xs">
                        <colgroup>
                          <col style="width:56px;min-width:56px" />
                          <col style="width:140px;min-width:140px" />
                          <col style="width:160px;min-width:160px" />
                          <col style="width:170px;min-width:170px" />
                          <col style="width:130px;min-width:130px" />
                          <col style="width:124px;min-width:124px" />
                        </colgroup>
                        <thead class="bg-gray-50 text-gray-500">
                          <tr>
                            <th class="sticky left-0 z-20 border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-center font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">选中</th>
                            <th class="sticky left-[56px] z-20 border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium shadow-[4px_0_12px_-5px_rgba(15,23,42,0.14)]">联系人</th>
                            <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">手机</th>
                            <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">微信</th>
                            <th class="border-b border-r border-gray-200 bg-gray-50 px-2 py-2 text-left font-medium">职位</th>
                            <th class="sticky right-0 z-20 border-b border-l border-gray-200 bg-gray-50 px-2 py-2 text-center font-medium shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.14)]">操作</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr
                            v-for="ct in displayedOpportunityContactRows"
                            :key="ct.id"
                            class="group"
                            :class="[canSelectOpportunityContact ? 'cursor-pointer hover:bg-blue-50' : '', oppContactEditor.selectedId === ct.id ? 'bg-blue-50/70' : '']"
                            @click="selectOppContactRow($event, ct.id)"
                          >
                            <td class="sticky left-0 z-10 border-b border-r border-gray-200 bg-white px-2 py-2 text-center shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <button type="button" class="inline-flex h-4 w-4 items-center justify-center rounded-full border transition-colors" :class="oppContactEditor.selectedId === ct.id ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'" :disabled="!canSelectOpportunityContact" data-opp-contact-action @click.stop="selectOppContact(ct.id)">
                                <Check class="h-3 w-3" />
                              </button>
                            </td>
                            <td class="sticky left-[56px] z-10 border-b border-r border-gray-200 bg-white px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.name" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" />
                              <span v-else class="font-medium text-gray-800">{{ ct.name || '-' }}</span>
                            </td>
                            <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" />
                              <span v-else class="text-gray-600">{{ ct.phone || '-' }}</span>
                            </td>
                            <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" />
                              <span v-else class="text-gray-600">{{ ct.wechat || '-' }}</span>
                            </td>
                            <td class="border-b border-r border-gray-200 bg-white px-2 py-2 transition-colors group-hover:bg-blue-50">
                              <input v-if="oppContactEditor.editingId === ct.id" v-model="oppContactEditor.form.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" />
                              <span v-else class="text-gray-600">{{ ct.position || '-' }}</span>
                            </td>
                            <td class="sticky right-0 z-10 border-b border-l border-gray-200 bg-white px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)] transition-colors group-hover:bg-blue-50">
                              <div v-if="oppContactEditor.editingId === ct.id" class="flex justify-center gap-1">
                                <template v-if="oppContactEditor.confirmDeleteId === ct.id">
                                  <button class="rounded bg-red-50 p-1 text-red-600 hover:bg-red-100" title="确认删除" data-opp-contact-action @click.stop="deleteOppContact(ct.id)"><Check class="h-3.5 w-3.5" /></button>
                                  <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" data-opp-contact-action @click.stop="oppContactEditor.confirmDeleteId = null"><X class="h-3.5 w-3.5" /></button>
                                </template>
                                <template v-else>
                                  <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" data-opp-contact-action @click.stop="saveOppContactEdit"><Check class="h-3.5 w-3.5" /></button>
                                  <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" data-opp-contact-action @click.stop="cancelOppContactEdit"><X class="h-3.5 w-3.5" /></button>
                                  <button class="rounded p-1 text-red-500 hover:bg-red-50" title="删除" data-opp-contact-action @click.stop="oppContactEditor.confirmDeleteId = ct.id"><Trash2 class="h-3.5 w-3.5" /></button>
                                </template>
                              </div>
                              <button v-else-if="canEditOpportunityContacts && !oppContactEditor.newContact" class="mx-auto flex rounded bg-blue-50 p-1 text-blue-600 hover:bg-blue-100" title="编辑" data-opp-contact-action @click.stop="startOppContactEdit(ct)">
                                <Pencil class="h-3.5 w-3.5" />
                              </button>
                              <span v-else class="text-xs text-gray-300">-</span>
                            </td>
                          </tr>
                          <tr v-if="canEditOpportunityContacts && oppContactEditor.newContact" class="bg-blue-50">
                            <td class="sticky left-0 z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 text-center text-blue-500 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><Check class="mx-auto h-3.5 w-3.5" /></td>
                            <td class="sticky left-[56px] z-10 border-b border-r border-blue-100 bg-blue-50 px-2 py-2 shadow-[4px_0_12px_-5px_rgba(15,23,42,0.12)]"><input v-model="oppContactEditor.newContact.name" autofocus class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="姓名" /></td>
                            <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="oppContactEditor.newContact.phone" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="手机号" /></td>
                            <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="oppContactEditor.newContact.wechat" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="微信" /></td>
                            <td class="border-b border-r border-blue-100 bg-blue-50 px-2 py-2"><input v-model="oppContactEditor.newContact.position" class="w-full rounded border border-blue-200 px-2 py-1 outline-none focus:ring-1 focus:ring-blue-100" placeholder="职位" /></td>
                            <td class="sticky right-0 z-10 border-b border-l border-blue-100 bg-blue-50 px-2 py-2 shadow-[-4px_0_12px_-5px_rgba(15,23,42,0.12)]">
                              <div class="flex justify-center gap-1">
                                <button class="rounded bg-green-50 p-1 text-green-600 hover:bg-green-100" title="保存" @click="saveNewOppContact"><Check class="h-3.5 w-3.5" /></button>
                                <button class="rounded bg-gray-100 p-1 text-gray-500 hover:bg-gray-200" title="取消" @click="oppContactEditor.newContact = null"><X class="h-3.5 w-3.5" /></button>
                              </div>
                            </td>
                          </tr>
                          <tr v-else-if="canEditOpportunityContacts && selectedOpportunityCustomerId() && !oppContactEditor.editingId" class="cursor-pointer border-t border-dashed border-gray-200 hover:bg-blue-50/40" @click="startNewOppContact">
                            <td colspan="6" class="px-3 py-2 text-center text-xs font-medium text-blue-600">
                              <span class="inline-flex items-center gap-1.5"><Plus class="h-3.5 w-3.5" /> 新增联系人</span>
                            </td>
                          </tr>
                          <tr v-if="!selectedOpportunityCustomerId()">
                            <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">选择客户后显示联系人</td>
                          </tr>
                          <tr v-else-if="!displayedOpportunityContactRows.length && !oppContactEditor.newContact">
                            <td colspan="6" class="px-3 py-5 text-center text-xs text-gray-400">{{ canEditOpportunityContacts ? '暂无联系人，可新增' : '暂无联系人' }}</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </template>
                </div>
                <div v-if="shouldShowCustomerPartnerLists()" class="col-span-2 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
                  <div class="mb-3 flex items-center justify-between gap-3">
                    <div class="flex items-center gap-2"><div class="h-3.5 w-1 rounded-full bg-blue-500" /><h4 class="text-[12px] font-semibold uppercase tracking-wide text-gray-800">经销商</h4></div>
                  </div>
                  <div class="overflow-visible rounded-xl border border-gray-100/80 bg-white">
                    <div class="grid grid-cols-[minmax(0,1.25fr)_minmax(0,0.72fr)_minmax(0,0.86fr)_minmax(0,0.86fr)_64px] border-b border-gray-100 bg-gray-50/80 text-xs text-gray-500">
                      <div class="min-w-0 px-2 py-2.5 font-medium">名称</div>
                      <div class="min-w-0 px-2 py-2.5 font-medium">渠道能力</div>
                      <div class="min-w-0 px-2 py-2.5 font-medium">是否认可报价</div>
                      <div class="min-w-0 px-2 py-2.5 font-medium">是否投我们产品</div>
                      <div class="px-2 py-2.5 text-center font-medium">操作</div>
                    </div>
                    <div class="divide-y divide-gray-50">
                      <div v-for="row in displayIntegrators(selectedOpp.id)" :key="row.id" :data-integrator-row="row.id" class="grid grid-cols-[minmax(0,1.25fr)_minmax(0,0.72fr)_minmax(0,0.86fr)_minmax(0,0.86fr)_64px] items-start text-sm text-gray-800 transition-colors hover:bg-blue-50/30">
                        <div class="min-w-0 px-2 py-2.5">
                          <div v-if="canEditOpportunityChildren && editingIntegratorId === row.id">
                              <input
                                :value="row.name"
                                class="w-full rounded-md border bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100"
                                :class="hasIntegratorFieldError(row.id, 'name') ? 'border-red-400 ring-2 ring-red-100' : 'border-blue-200'"
                                placeholder="请输入经销商名称"
                                @input="updateIntegrator(selectedOpp.id, row.id, 'name', $event.target.value)"
                              />
                          </div>
                          <span v-else class="block max-w-full truncate font-medium text-gray-700" :title="row.name">{{ row.name || '-' }}</span>
                        </div>
                        <div class="min-w-0 px-2 py-2.5"><CrmSearchableSelect v-if="canEditOpportunityChildren && editingIntegratorId === row.id" :model-value="row.ability" :options="['较强', '一般', '较弱']" :invalid="hasIntegratorFieldError(row.id, 'ability')" aria-label="经销商能力" @change="updateIntegrator(selectedOpp.id, row.id, 'ability', $event)" /><span v-else class="inline-flex items-center rounded-md bg-gray-50 px-2 py-0.5 text-xs text-gray-600">{{ row.ability || '-' }}</span></div>
                        <div class="min-w-0 px-2 py-2.5"><CrmSearchableSelect v-if="canEditOpportunityChildren && editingIntegratorId === row.id" :model-value="row.accept" :options="['是', '否']" :invalid="hasIntegratorFieldError(row.id, 'accept')" aria-label="经销商接受情况" @change="updateIntegrator(selectedOpp.id, row.id, 'accept', $event)" /><span v-else class="inline-flex items-center rounded-md px-2 py-0.5 text-xs" :class="row.accept === '是' ? 'bg-green-50 text-green-600' : row.accept === '否' ? 'bg-red-50 text-red-600' : 'bg-gray-50 text-gray-500'">{{ row.accept || '-' }}</span></div>
                        <div class="min-w-0 px-2 py-2.5"><CrmSearchableSelect v-if="canEditOpportunityChildren && editingIntegratorId === row.id" :model-value="row.vote" :options="['是', '否']" :invalid="hasIntegratorFieldError(row.id, 'vote')" aria-label="经销商认投情况" @change="updateIntegrator(selectedOpp.id, row.id, 'vote', $event)" /><span v-else class="inline-flex items-center rounded-md px-2 py-0.5 text-xs" :class="row.vote === '是' ? 'bg-green-50 text-green-600' : row.vote === '否' ? 'bg-red-50 text-red-600' : 'bg-gray-50 text-gray-500'">{{ row.vote || '-' }}</span></div>
                        <div class="px-2 py-2.5">
                          <div v-if="canEditOpportunityChildren && editingIntegratorId === row.id" class="flex items-center gap-1.5">
                              <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" @click="finishIntegratorEdit(selectedOpp.id, row.id)"><Check class="h-3.5 w-3.5" /></button>
                              <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" @click="deleteIntegrator(selectedOpp.id, row.id)"><Trash2 class="h-3.5 w-3.5" /></button>
                          </div>
                          <button v-else-if="canEditOpportunityChildren && !integratorEditing" class="shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" @click="editingIntegratorId = row.id"><Pencil class="h-3.5 w-3.5" /></button>
                          <span v-else class="text-xs text-gray-300">-</span>
                        </div>
                      </div>
                      <button v-if="canEditOpportunityChildren && !integratorEditing" type="button" class="group flex w-full items-center justify-center gap-2 border-t border-dashed border-gray-200 px-3 py-2.5 text-sm font-medium text-gray-400 transition-colors hover:bg-blue-50/40 hover:text-blue-600" @click="addIntegrator(selectedOpp.id)">
                        <span class="rounded-full bg-gray-100 p-1 transition-colors group-hover:bg-blue-100"><Plus class="h-3.5 w-3.5" /></span>
                        添加经销商
                      </button>
                    </div>
                  </div>
                </div>

                <div v-if="shouldShowCustomerPartnerLists()" class="col-span-2 rounded-2xl border border-gray-100 bg-white p-4 shadow-sm">
                  <div class="mb-3 flex items-center gap-2"><div class="h-3.5 w-1 rounded-full bg-blue-500" /><h4 class="text-[12px] font-semibold uppercase tracking-wide text-gray-800">竞品情况</h4></div>
                  <div class="crm-data-scroll cursor-grab overflow-auto rounded-xl border border-gray-100/80 active:cursor-grabbing" style="scrollbar-width:none" @mousedown="tableDragStart" @mousemove="tableDragMove" @mouseup="tableDragEnd" @mouseleave="tableDragEnd">
                    <table class="w-full select-none text-sm">
                      <thead class="bg-gray-50/80">
                        <tr class="border-b border-gray-100 text-xs text-gray-500"><th class="px-3 py-2.5 text-left font-medium">竞品厂商</th><th class="px-3 py-2.5 text-left font-medium">竞品跟进情况及价格</th><th class="w-24 px-3 py-2.5 text-left font-medium">操作</th></tr>
                      </thead>
                      <tbody>
                        <tr v-for="row in displayCompetitors(selectedOpp.id)" :key="row.id" class="border-b border-gray-50 text-gray-800 transition-colors last:border-0 hover:bg-blue-50/30">
                          <td class="whitespace-nowrap px-3 py-2.5"><input v-if="canEditOpportunityChildren && editingCompetitorId === row.id" :value="row.vendor" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateCompetitor(selectedOpp.id, row.id, 'vendor', $event.target.value)" /><span v-else class="font-medium"><span class="crm-scroll-x" style="--crm-scroll-width: 10rem" :title="row.vendor"><span class="crm-scroll-x__inner">{{ row.vendor }}</span></span></span></td>
                          <td class="whitespace-nowrap px-3 py-2.5"><input v-if="canEditOpportunityChildren && editingCompetitorId === row.id" :value="row.detail" class="w-full rounded-md border border-blue-200 bg-white px-2 py-1 text-sm shadow-sm outline-none focus:ring-2 focus:ring-blue-100" @input="updateCompetitor(selectedOpp.id, row.id, 'detail', $event.target.value)" /><span v-else class="text-gray-600"><span class="crm-scroll-x" style="--crm-scroll-width: 16rem" :title="row.detail"><span class="crm-scroll-x__inner">{{ row.detail }}</span></span></span></td>
                          <td class="px-3 py-2.5">
                            <div v-if="canEditOpportunityChildren && editingCompetitorId === row.id" class="flex items-center gap-1.5">
                              <button class="shrink-0 rounded-md bg-green-50 p-1.5 text-green-600 transition-colors hover:bg-green-100" @click="finishCompetitorEdit"><Check class="h-3.5 w-3.5" /></button>
                              <button class="shrink-0 rounded-md p-1.5 text-red-500 transition-colors hover:bg-red-50 hover:text-red-600" @click="deleteCompetitor(selectedOpp.id, row.id)"><Trash2 class="h-3.5 w-3.5" /></button>
                            </div>
                            <button v-else-if="canEditOpportunityChildren && !competitorEditing" class="shrink-0 rounded-md bg-blue-50/50 p-1.5 text-blue-600 transition-colors hover:bg-blue-100" @click="editingCompetitorId = row.id"><Pencil class="h-3.5 w-3.5" /></button>
                            <span v-else class="text-xs text-gray-300">-</span>
                          </td>
                        </tr>
                        <tr v-if="canEditOpportunityChildren && !competitorEditing" class="group cursor-pointer border-t border-dashed border-gray-200 transition-colors hover:bg-blue-50/40" @click="addCompetitor(selectedOpp.id)">
                          <td colspan="3" class="px-3 py-2.5"><div class="flex items-center justify-center gap-2 text-gray-400 transition-colors group-hover:text-blue-600"><div class="rounded-full bg-gray-100 p-1 transition-colors group-hover:bg-blue-100"><Plus class="h-3.5 w-3.5" /></div><span class="text-sm font-medium">添加竞品</span></div></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>

              </div>
            </div>

            <div class="h-4" />
            </div>
          </div>

          <div v-if="opportunityDetailTab !== 'solution-products'" class="z-10 flex shrink-0 justify-center gap-2 border-t border-gray-100 bg-white px-4 py-2 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
            <template v-if="selectedIsProcurement">
              <button class="rounded-lg bg-blue-600 px-7 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="!procurementCanOperate(selectedOpp)" @click="requestProcurementConvert">转为商机</button>
              <button v-if="procurementCanIgnore(selectedOpp)" class="rounded-lg bg-orange-500 px-7 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-orange-600 disabled:cursor-not-allowed disabled:bg-gray-300 disabled:opacity-100 disabled:shadow-none" :disabled="procurementIgnoreSaving" @click="requestProcurementIgnore">{{ procurementIgnoreSaving ? '处理中...' : '无相关忽略' }}</button>
            </template>
            <template v-else-if="isEditing">
              <button class="rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 hover:shadow-[0_4px_12px_rgba(37,99,235,0.2)] disabled:cursor-not-allowed disabled:opacity-60" :disabled="savingOpportunity || uploadingContractInfoFile" @click="validateAndSave">{{ savingOpportunity ? '保存中...' : uploadingContractInfoFile ? '上传中...' : '保存' }}</button>
              <button class="rounded-lg bg-gray-100 px-6 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200" @click="requestCancelEdit">取消</button>
            </template>
            <template v-else-if="opportunityRecycleMode">
              <button v-if="isPersistedOpportunityId(selectedOpp.id)" class="rounded-lg border border-gray-200 bg-white px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-50" @click="opportunityHistoryOpen = true">
                <span class="inline-flex items-center gap-1.5"><History class="h-3.5 w-3.5" />历史记录</span>
              </button>
              <button v-if="!solutionOnlyMode && canEditSelectedOpportunity" class="rounded-lg bg-blue-600 px-8 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300" :disabled="restoringOpportunityId === selectedOpp.id" @click="restoreDeletedOpportunity(selectedOpp)">
                <span class="inline-flex items-center gap-1.5"><RotateCcw class="h-3.5 w-3.5" />{{ restoringOpportunityId === selectedOpp.id ? '恢复中...' : '恢复' }}</span>
              </button>
            </template>
            <template v-else>
              <button v-if="isPersistedOpportunityId(selectedOpp.id)" class="rounded-lg border border-gray-200 bg-white px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-50" @click="opportunityHistoryOpen = true">
                <span class="inline-flex items-center gap-1.5"><History class="h-3.5 w-3.5" />历史记录</span>
              </button>
	              <button v-if="canDeleteSelectedOpportunity && deleteConfirmOpen" class="rounded-lg border border-red-200 bg-red-50 px-5 py-1.5 text-[13px] font-bold text-red-600 transition-all hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-60" :disabled="deletingOpportunity" @click="confirmDeleteOpportunity">{{ deletingOpportunity ? '删除中...' : '确认删除' }}</button>
	              <button v-if="canDeleteSelectedOpportunity && deleteConfirmOpen" class="rounded-lg bg-gray-100 px-5 py-1.5 text-[13px] font-bold text-gray-600 transition-all hover:bg-gray-200" @click="deleteConfirmOpen = false">取消删除</button>
	              <button v-else-if="canDeleteSelectedOpportunity && isPersistedOpportunityId(selectedOpp.id)" class="rounded-lg border border-red-100 bg-white px-5 py-1.5 text-[13px] font-bold text-red-500 transition-all hover:bg-red-50" @click="deleteConfirmOpen = true">删除</button>
	              <button v-if="canEditSelectedOpportunity" class="rounded-lg bg-blue-600 px-6 py-1.5 text-[13px] font-bold text-white shadow-sm transition-all hover:bg-blue-700 hover:shadow-[0_4px_12px_rgba(37,99,235,0.2)] disabled:cursor-not-allowed disabled:bg-gray-300 disabled:shadow-none" :disabled="!drawerDetailsReady" @click="startEdit">编辑</button>
            </template>
          </div>
        </div>
      </div>
    </Teleport>

    <CrmHistoryDrawer
      :open="opportunityHistoryOpen"
      module="opportunity"
      :target-id="selectedOpp?.id || ''"
      :title="selectedOpp?.name || '商机记录'"
      @close="opportunityHistoryOpen = false"
    />

    <CrmCustomerManagement
      v-if="customerDrawerMounted"
      ref="nestedCustomerComponentRef"
      drawer-only
      sub-page="crm-customer-list"
      :detail-target="customerDetailTarget"
      :create-request="customerCreateRequest"
      :external-customers="customerRows"
      :crm-departments="crmDepartmentScope"
      :enabled-crm-departments="crmEnabledDepartmentOrder"
      :read-only="(opportunityReadOnlyMode || solutionOnlyMode) && !contractReviewCustomerCreateActive"
      @customer-created="handleOpportunityCustomerCreated"
      @customer-saved="mergeCustomerRows([$event])"
      @close="customerDetailTarget = null; customerCreateRequest = null"
    />

    <Teleport to="body">
      <div v-if="closeConfirmOpen" class="fixed inset-0 z-[190] flex items-center justify-center bg-black/20" v-backdrop-dismiss="cancelCloseOpportunity">
        <div class="w-[400px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <div class="text-sm font-semibold text-gray-900">是否放弃修改</div>
          <p class="mt-2 text-xs leading-5 text-gray-500">当前商机信息存在未保存的修改，关闭后这些内容不会保留。</p>
          <div class="mt-5 flex justify-end gap-2">
            <button class="rounded-md bg-blue-600 px-4 py-1.5 text-sm text-white hover:bg-blue-700" @click="cancelCloseOpportunity">继续编辑</button>
            <button class="rounded-md bg-red-600 px-4 py-1.5 text-sm text-white hover:bg-red-700" @click="confirmCloseOpportunity">确认放弃</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="procurementIgnoreConfirmOpen" class="fixed inset-0 z-[190] flex items-center justify-center bg-black/20" v-backdrop-dismiss="cancelProcurementIgnore">
        <div class="w-[420px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl" @click.stop>
          <div class="text-sm font-semibold text-gray-900">填写忽略原因</div>
          <p class="mt-2 text-xs leading-5 text-gray-500">确认后，仅将选中的人员从待处理人员中移除；所有待处理人员都忽略后，这条情报才会进入“无关联信息”。</p>
          <div class="mt-4">
            <div class="mb-2 text-xs font-semibold text-gray-600">移除人员（可多选） <span class="text-orange-500">*</span></div>
            <div class="flex flex-wrap gap-2">
              <button
                v-for="candidate in procurementIgnoreCandidateRows()"
                :key="candidate.userId"
                type="button"
                class="rounded-full border px-3 py-1.5 text-xs font-semibold transition-all"
                :class="procurementIgnoreUserSelected(candidate.userId) ? 'border-orange-400 bg-orange-50 text-orange-700 shadow-sm' : 'border-gray-200 bg-white text-gray-600 hover:border-orange-200 hover:bg-orange-50/60'"
                :disabled="procurementIgnoreSaving"
                @click="toggleProcurementIgnoreUserId(candidate.userId)"
              >
                {{ candidate.name }}
                <span v-if="candidate.userId === currentSessionUserId()" class="ml-1 text-[11px] text-orange-500">自己</span>
              </button>
              <div v-if="!procurementIgnoreCandidateRows().length" class="rounded-md border border-orange-100 bg-orange-50 px-3 py-2 text-xs text-orange-700">没有可移除的待处理人员</div>
            </div>
          </div>
          <textarea
            v-model.trim="procurementIgnoreReason"
            class="mt-4 h-28 w-full resize-none rounded-md border border-gray-200 bg-white px-3 py-2 text-sm font-medium text-gray-800 outline-none transition-all placeholder:text-gray-300 focus:border-orange-300 focus:ring-2 focus:ring-orange-100"
            placeholder="请输入忽略原因"
            maxlength="500"
            @keydown.stop
          />
          <div class="mt-5 flex justify-end gap-2">
            <button class="rounded-md bg-gray-100 px-4 py-1.5 text-sm font-semibold text-gray-600 hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-60" :disabled="procurementIgnoreSaving" @click="cancelProcurementIgnore">取消</button>
            <button class="rounded-md bg-orange-500 px-4 py-1.5 text-sm font-semibold text-white hover:bg-orange-600 disabled:cursor-not-allowed disabled:opacity-60" :disabled="procurementIgnoreSaving || !procurementIgnoreUserIds.length || !procurementIgnoreReason.trim()" @click="confirmProcurementIgnore">{{ procurementIgnoreSaving ? '处理中...' : '确认忽略' }}</button>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="pendingStage === '失败/放弃' && selectedOpp" class="fixed inset-0 z-[190] flex items-center justify-center p-4">
        <div class="absolute inset-0 bg-black/40 backdrop-blur-sm transition-opacity" v-backdrop-dismiss="closeStageModal" />
        <div class="relative flex w-full max-w-md flex-col gap-4 rounded-2xl bg-white p-6 shadow-xl">
          <div class="flex items-center justify-between">
            <h3 class="text-lg font-bold text-gray-900">{{ pendingStage === '失败/放弃' ? '填写失败/放弃原因' : `切换阶段至「${pendingStage}」` }}</h3>
            <button class="text-gray-400 hover:text-gray-700" @click="closeStageModal"><X class="h-5 w-5" /></button>
          </div>
          <div class="text-[12px] text-gray-500">
            当前阶段：<span class="font-bold text-gray-700">{{ drawerVisualStageValue() }}</span>
            <span class="mx-1.5 text-gray-300">→</span>
            <span class="font-bold" :class="pendingStage === '失败/放弃' ? 'text-rose-600' : 'text-blue-600'">{{ pendingStage }}</span>
          </div>
          <div>
            <label class="mb-2 block text-[13px] font-medium text-gray-700">{{ pendingStage === '失败/放弃' ? '原因说明' : '切换理由' }}</label>
            <textarea v-model="stageReason" autofocus class="h-32 w-full resize-none rounded-xl border border-gray-200 bg-gray-50 p-3 text-[13px] text-gray-800 shadow-sm outline-none transition-all focus:bg-white focus:ring-2" :class="pendingStage === '失败/放弃' ? 'focus:border-rose-400 focus:ring-rose-100' : 'focus:border-blue-400 focus:ring-blue-100'" :placeholder="pendingStage === '失败/放弃' ? '请详细描述失败或放弃的原因...' : `请填写切换到「${pendingStage}」的理由...`" />
          </div>
          <div class="mt-2 flex justify-end gap-3">
            <button class="rounded-xl border border-gray-200 bg-white px-5 py-2.5 text-[13px] font-bold text-gray-600 shadow-sm transition-colors hover:bg-gray-50" @click="closeStageModal">取消</button>
            <button class="rounded-xl px-5 py-2.5 text-[13px] font-bold text-white shadow-sm transition-all hover:-translate-y-0.5 disabled:cursor-not-allowed disabled:opacity-50" :class="pendingStage === '失败/放弃' ? 'bg-rose-500 hover:bg-rose-600 shadow-[0_4px_12px_rgba(244,63,94,0.3)]' : 'bg-blue-600 hover:bg-blue-700 shadow-[0_4px_12px_rgba(37,99,235,0.3)]'" :disabled="!stageReason.trim()" @click="confirmStageChange">
              {{ pendingStage === '失败/放弃' ? '确认放弃' : '确认切换' }}
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
:global(.platform-detail-drawer-root:has(#crm-direct-contract-title)) {
  align-items: center;
  justify-content: center;
}

:global(.platform-detail-drawer-panel:has(> header #crm-direct-contract-title)) {
  width: min(1180px, calc(100vw - 32px));
  height: calc(100dvh - 40px);
  min-width: min(340px, calc(100vw - 32px));
  max-width: calc(100vw - 32px);
  overflow: hidden;
  resize: horizontal;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  animation: none;
}

/* A background watermark only: foreground text and card actions stay opaque. */
.crm-pricing-watermark {
  --watermark-angle: -30deg;
  --watermark-opacity: 0.13;
  --watermark-title-size: 76px;
  position: absolute;
  inset: 0;
  z-index: -1;
  display: grid;
  place-items: center;
  overflow: hidden;
  border-radius: inherit;
  pointer-events: none;
  user-select: none;
  color: var(--color-red-600, #dc2626);
}

.crm-pricing-watermark__stamp {
  width: 82%;
  text-align: center;
  transform: rotate(var(--watermark-angle));
  opacity: var(--watermark-opacity);
}

.crm-pricing-watermark__title {
  font-size: var(--watermark-title-size);
  font-weight: 900;
  line-height: 1.1;
}

.crm-pricing-watermark__reason {
  margin-top: 8px;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
</style>
