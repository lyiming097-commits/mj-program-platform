<script setup>
import { searchVisitCustomers, visitCustomerSummary } from './visit-customers.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { PlatformConfirmDialog, PlatformImagePreviewDialog, PlatformRichTextEditor, sanitizeRichHtml } from '@platform-ui';
import { worklogPlainText, worklogRichText } from './worklog-rich-text_web.js';
import { formatWorkLogAttachmentName, isWorkLogImage } from './worklog-attachment_web.js';
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue';
import { attachCustomerCheckins, checkinPhotoUrl, checkinTime, customerEntriesFromVisits, normalizeCheckin } from './worklog-customer-entries_web.js';
import { API_BASE_URL } from '@/config';
import { loadCustomerCompleteness } from './customer-completeness-loader_web.js';
import { evaluateCustomerCompletion } from './customer-completion_web.js';
import CrmCustomerCompletionHint from './CrmCustomerCompletionHint_web.vue';
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Download,
  FileText,
  History,
  LoaderCircle,
  MessageSquare,
  Paperclip,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Search,
  Trash2,
  Upload,
  UserRound,
  X,
} from '@lucide/vue';
import CrmSearchableMultiSelect from './CrmSearchableMultiSelect.vue';
import CrmWorkLogQuickFields from './CrmWorkLogQuickFields_web.vue';
import CrmWorkLogDetailSection from './CrmWorkLogDetailSection_web.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import CrmWorkLogContactManager from './CrmWorkLogContactManager_web.vue';
import CrmWorkLogCustomerProfile from './CrmWorkLogCustomerProfile_web.vue';
import CrmWorkLogAttendance from './CrmWorkLogAttendance_web.vue';
import CrmWorkLogComments from './CrmWorkLogComments_web.vue';
import CrmLogCommentDialog from './CrmLogCommentDialog_web.vue';
import CrmWorkLogVisitHistory from './CrmWorkLogVisitHistory_web.vue';
import CrmWorkLogVoiceButton from './CrmWorkLogVoiceButton_web.vue';
import { customerVisitDays } from './worklog-visit-history_web.js';
import { GAIN_TYPES, VISIT_SUMMARY_FIELDS, visitSummaryValue, gainContentText, normalizeEntry } from './worklog-entry_web.js';
import {
  deleteWorkLog,
  deleteWorkLogAttachment,
  downloadWorkLogAttachment,
  loadWorkLog,
  loadWorkLogCustomerContext,
  loadVisitStats,
  loadCustomerCompletionProgress,
  loadVisits,
  loadRecentCustomerOpportunities,
  manageWorkLogContacts,
  markWorkLogOwnerRepliesRead,
  markWorkLogReportRead,
  replyWorkLogReport,
  saveWorkLog,
  uploadWorkLogAttachments,
} from './crm-api_web.js';

const props = defineProps({
  open: { type: Boolean, default: false },
  employeeUserId: { type: String, default: '' },
  employeeName: { type: String, default: '' },
  workDate: { type: String, default: '' },
  visits: { type: Array, default: () => [] },
  employeeOptions: { type: Array, default: () => [] },
  currentUserId: { type: String, default: '' },
  recordTabs: { type: Boolean, default: false },
  initialRecordTab: { type: String, default: 'log' },
  logEnabled: { type: Boolean, default: true },
  autoReadReports: { type: Boolean, default: true },
  suspended: { type: Boolean, default: false },
  commentTarget: { type: Object, default: null },
});

const emit = defineEmits(['close', 'deleted', 'saved', 'status-change', 'record-tab-change', 'return-to-comments']);
const desktopLayout = ref(window.matchMedia('(min-width: 768px)').matches);
const recordTabsEnabled = computed(() => desktopLayout.value && props.recordTabs);
const recordTab = ref('log');
const logPanelVisible = computed(() => !recordTabsEnabled.value || (props.logEnabled && recordTab.value === 'log'));
const customerDetailOpen = ref(false);
const opportunityDetail = shallowRef(null);
const opportunityOpeningId = ref('');
const opportunityOpenError = ref(null);
let opportunityOpenSerial = 0;
let opportunityReturnFocus = null;
const contactPickerOpen = ref(false);
const attendancePhotoPreviewOpen = ref(false);
const commentsRef = ref(null);
const commentPanelRef = ref(null);
const commentToggleRef = ref(null);
const commentsOpen = ref(true);
const commentsMounted = ref(true);
const activityCommentsRef = ref(null);
const activityCommentCounts = ref({});
const activityCommentCountsLoaded = ref(false);
const activityCommentDialog = ref(null);
const activityCommentDiscard = ref(false);
let returnAfterCommentClose = false;
const DRAWER_LAYOUT = { initialRatio: 2 / 3, commentRatio: 1 / 4, minWidth: 600, tabWidth: 32, edgeInset: 8, keyboardStep: 24 };
const viewportWidth = ref(window.innerWidth);
const drawerWidthRatio = ref(DRAWER_LAYOUT.initialRatio);
const resizingDrawer = ref(false);
let stopDrawerResize = null;
const commentsAvailable = computed(() => desktopLayout.value && !loading.value && Boolean(draft.value?.submitted));
const commentsVisible = computed(() => commentsAvailable.value && commentsOpen.value && logPanelVisible.value);
const drawerMaxWidth = computed(() => viewportWidth.value
  - (commentsVisible.value ? viewportWidth.value * DRAWER_LAYOUT.commentRatio : 0)
  - (commentsAvailable.value && logPanelVisible.value ? DRAWER_LAYOUT.tabWidth : 0) - DRAWER_LAYOUT.edgeInset);
const drawerMinWidth = computed(() => Math.min(DRAWER_LAYOUT.minWidth, viewportWidth.value * DRAWER_LAYOUT.initialRatio, drawerMaxWidth.value));
const drawerWidth = computed(() => Math.max(drawerMinWidth.value, Math.min(drawerMaxWidth.value, viewportWidth.value * drawerWidthRatio.value)));
const drawerLayoutStyle = computed(() => desktopLayout.value ? {
  '--worklog-main-width': `${drawerWidth.value}px`,
  '--worklog-comments-width': `${DRAWER_LAYOUT.commentRatio * 100}vw`,
  '--worklog-comment-tab-width': `${DRAWER_LAYOUT.tabWidth}px`,
} : undefined);

function setDrawerWidth(width) {
  drawerWidthRatio.value = Math.max(drawerMinWidth.value, Math.min(drawerMaxWidth.value, width)) / viewportWidth.value;
}
function resizeDrawer(event) {
  if (!desktopLayout.value || event.button !== 0 || externallySuspended.value) return;
  event.preventDefault();
  event.stopPropagation();
  stopDrawerResize?.();
  const handle = event.currentTarget, pointerId = event.pointerId;
  const startX = event.clientX, startWidth = drawerWidth.value;
  resizingDrawer.value = true;
  handle.setPointerCapture(pointerId);
  const move = next => { if (next.pointerId === pointerId) setDrawerWidth(startWidth + startX - next.clientX); };
  const stop = () => {
    handle.removeEventListener('pointermove', move);
    handle.removeEventListener('pointerup', stop);
    handle.removeEventListener('pointercancel', stop);
    handle.removeEventListener('lostpointercapture', stop);
    if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
    resizingDrawer.value = false;
    stopDrawerResize = null;
  };
  stopDrawerResize = stop;
  handle.addEventListener('pointermove', move);
  handle.addEventListener('pointerup', stop);
  handle.addEventListener('pointercancel', stop);
  handle.addEventListener('lostpointercapture', stop);
}
function resizeDrawerKeydown(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const width = event.key === 'Home' ? drawerMinWidth.value : event.key === 'End' ? drawerMaxWidth.value
    : drawerWidth.value + (event.key === 'ArrowLeft' ? DRAWER_LAYOUT.keyboardStep : -DRAWER_LAYOUT.keyboardStep);
  setDrawerWidth(width);
}
function updateDrawerViewport() { viewportWidth.value = window.innerWidth; }
function toggleComments(open = !commentsOpen.value) {
  if (!commentsAvailable.value || commentsRef.value?.busy) return;
  commentsOpen.value = open;
  if (open) commentsMounted.value = true;
  nextTick(() => {
    if (open) commentPanelRef.value?.focus({ preventScroll: true });
    else commentToggleRef.value?.focus({ preventScroll: true });
  });
}
const visitHistoryCustomer = ref(null);
const externallySuspended = computed(() => desktopLayout.value && (props.suspended || customerDetailOpen.value || (Boolean(opportunityDetail.value) && !opportunityOpeningId.value) || contactPickerOpen.value || attendancePhotoPreviewOpen.value || Boolean(onlineRemoveItem.value) || Boolean(visitHistoryCustomer.value) || Boolean(activityCommentDialog.value)));
let logStarted = false;
let suspendedReturnFocus = null;
const activeVisitId = ref('');
const onlineSearches = reactive({});
const onlineSearchTimers = new Map();
let onlineSearchDisposed = false;
const onlineRemoveItem = ref(null);
const ONLINE_PREVIEW_NOTICE = '线上交流统一登记接口尚未发布，当前可预览填写；请勿关闭页面，统一部署后才能保存。';
const visitDialogRef = ref(null);
const companyRatingRef = ref(null);
let companyRatingItemId = '';
const submitDialogOpen = ref(false);
const submitDialogRef = ref(null);
const pendingReportIds = ref([]);
const submitError = ref('');
let submitReturnFocus = null;
const dailyNotesError = ref('');
const visitFileInputRef = ref(null);
const visitUploadContext = ref(null);
const knownContacts = reactive({});
const contactRevisions = reactive({});
const contactPermissions = reactive({});
const contactManagerItem = ref(null);
const contactManagerRef = ref(null);
const visitQuickFieldsRef = ref(null);
const registrationFormRefs = new Map();
const customerProfileRefs = new Map();
const collapsedRegistrations = reactive(new Set());
const customerContactStates = reactive({});
const customerContactRequests = new Map();
let contactManagerReturnFocus = null;
const contactsLoading = ref(false);
const contactsError = ref('');
let contactRequestSerial = 0;
let visitReturnFocus = null;
let discardAction = null;
let stopFloatingDrag = null;

const OBJECT_TYPE_OPTIONS = ['经销商', '终端用户', '教育局', '友商', '设计院', '集成商', '政府/协会', '其他'];
const SALES_RATING_OPTIONS = ['核心客户', '重点客户', '普通客户', '低关联度客户'];
const DIMENSION_RATING_OPTIONS = ['高', '中', '低'];
const ORG_DEPARTMENTS = ['业务部', '采购部', '商务部', '方案部', '工程部'];
const PRODUCT_SERIES = ['智慧黑板', '教学一体机', '录播主机', '互动终端', '扩声系统', '校园管理平台'];
const PROJECT_FIELDS = [
  { key: 'year', label: '年份', width: '88px' },
  { key: 'projectName', label: '项目名称', width: '180px' },
  { key: 'endUser', label: '终端用户', width: '160px' },
  { key: 'dealAmount', label: '成交金额', width: '110px' },
  { key: 'stage', label: '项目阶段', width: '120px' },
  { key: 'scale', label: '项目规模', width: '120px' },
  { key: 'keyTime', label: '关键时间', width: '140px' },
  { key: 'participants', label: '参与人员', width: '150px' },
  { key: 'dealLogic', label: '成交逻辑', width: '180px' },
  { key: 'opportunityPoints', label: '机会点', width: '180px' },
  { key: 'risks', label: '风险', width: '180px' },
  { key: 'competitors', label: '竞品', width: '150px' },
  { key: 'relatedProducts', label: '关联产品', width: '180px' },
  { key: 'note', label: '备注', width: '180px' },
];
const SCORE_DIMENSIONS = [
  ['localStatus', '当地地位'],
  ['businessFit', '业务关联'],
  ['officeScale', '办公与人数'],
  ['annualRevenue', '年度规模'],
  ['techCapability', '技术力量'],
  ['deliveryCapability', '实施力量'],
  ['userRelations', '用户关系'],
  ['cooperationProductRating', '合作产品'],
];

const drawerRef = ref(null);
const closeButtonRef = ref(null);
const fileInputRef = ref(null);
const productFileInputRef = ref(null);
const loading = ref(false);
const saving = ref(false);
const deleting = ref(false);
const uploading = ref(false);
const loadingMessage = ref('');
const errorMessage = ref('');
const successMessage = ref('');
const exists = ref(false);
const revision = ref('');
const reportCandidatePeople = ref([]);
const draft = ref(null);
const checkinSources = ref([]);
const checkinLoading = ref(false);
const checkinError = ref('');
const checkinPhotoFailures = reactive(new Set());
let checkinRequestSerial = 0;
const snapshot = ref('');
const submittedEditSnapshot = ref('');
const editingSubmitted = computed(() => Boolean(submittedEditSnapshot.value));
const editingSummary = ref(false);
const editingVisitIds = ref(new Set());
const customerNameErrors = ref({});
const gainContentErrors = ref({});
const visitFieldErrors = ref({});
const deletingVisitId = ref('');
const discardConfirmOpen = ref(false);
const deleteConfirmOpen = ref(false);
const attachmentDeleteId = ref('');
const attachmentDeleteBusy = ref(false);
const attachmentDeleteError = ref('');
const attachmentPreviewSource = ref('');
let attachmentPreviewObjectUrl = '';
let checkinPhotoReturnFocus = null;
const productUploadContext = ref(null);
const uploadingSlotKey = ref('');
const replyDrafts = reactive({});
const replySaving = reactive({});
const customerCandidates = ref([]);
const customerSearchItems = ref([]);
const customerPickerVisitId = ref('');
const customerPickerActiveIndex = ref(0);
const customerSearchLoading = ref(false);
const customerSearchError = ref('');
const customerSearchHasMore = ref(false);
const fieldHistoryDialog = ref(null);
const fieldHistoryDialogRef = ref(null);
const fieldHistoryCloseButtonRef = ref(null);
const discardDialogRef = ref(null);
const discardContinueButtonRef = ref(null);
const deleteDialogRef = ref(null);
const deleteCancelButtonRef = ref(null);
let fieldHistoryReturnFocus = null;
let discardReturnFocus = null;
let deleteReturnFocus = null;
let customerSearchTimer = null;
let customerSearchSerial = 0;
let loadRequestKey = '';

const DIALOG_FOCUSABLE_SELECTOR = [
  'button:not([disabled])',
  'input:not([disabled])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[href]',
  '[tabindex]:not([tabindex="-1"])',
].join(', ');

function text(value) {
  return String(value ?? '').trim();
}

function dialogFocusableElements(container) {
  return [...(container?.querySelectorAll(DIALOG_FOCUSABLE_SELECTOR) || [])]
    .filter(element => !element.closest('[inert]') && element.getClientRects().length);
}

function constrainDialogFocus(event, container) {
  if (event.key !== 'Tab' || !container) return;
  const focusable = dialogFocusableElements(container);
  if (!focusable.length) {
    event.preventDefault();
    container.focus?.({ preventScroll: true });
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const focusInside = container.contains(document.activeElement);
  if (event.shiftKey && (document.activeElement === first || !focusInside)) {
    event.preventDefault();
    last.focus({ preventScroll: true });
  } else if (!event.shiftKey && (document.activeElement === last || !focusInside)) {
    event.preventDefault();
    first.focus({ preventScroll: true });
  }
}

function focusDialog(container, preferred = null) {
  const target = preferred || dialogFocusableElements(container)[0] || container;
  target?.focus?.({ preventScroll: true });
}

function currentDialogContainer() {
  if (externallySuspended.value) return null;
  if (submitDialogOpen.value) return submitDialogRef.value;
  if (discardConfirmOpen.value) return discardDialogRef.value;
  if (deleteConfirmOpen.value) return deleteDialogRef.value;
  if (contactManagerItem.value) return contactManagerRef.value?.dialog;
  if (fieldHistoryDialog.value) return fieldHistoryDialogRef.value;
  if (desktopLayout.value && activeVisitId.value) return visitDialogRef.value;
  return props.open ? drawerRef.value : null;
}

function assignCompanyRatingRef(itemId, instance) {
  if (instance) {
    companyRatingRef.value = instance;
    companyRatingItemId = itemId;
  } else if (companyRatingItemId === itemId) {
    companyRatingRef.value = null;
    companyRatingItemId = '';
  }
}
async function ensureLogSaved() {
  if (exists.value) return true;
  editingSummary.value = true;
  return Boolean(await saveSection('summary'));
}

async function loadKnownContacts(item) {
  const customerId = item.customerId;
  if (!customerId || !canEdit.value) return;
  const epoch = contactRequestSerial;
  const request = Symbol(customerId);
  customerContactRequests.set(customerId, request);
  customerContactStates[customerId] = { loading: true, error: '' };
  const current = () => epoch === contactRequestSerial && customerContactRequests.get(customerId) === request;
  try {
    const result = await loadWorkLogCustomerContext(props.employeeUserId, props.workDate, customerId);
    if (current()) {
      knownContacts[customerId] = result.contacts || [];
      contactPermissions[customerId] = result.canEditContacts === true;
      contactRevisions[customerId] = result.contactsRevision;
    }
  } catch (error) {
    if (current()) customerContactStates[customerId].error = error?.message || '联系人读取失败';
  } finally {
    if (current()) customerContactStates[customerId].loading = false;
  }
}

function registrationKey(item) {
  return item.registrationUiKey || `${item.activityType || 'offline'}:${item.customerId || item.id}`;
}
function activityCommentKey(item) {
  return item.activityType === 'online' ? `online:${item.id}` : `offline:${item.customerId}`;
}
function openActivityComments(item, target = null) {
  if (!desktopLayout.value || !exists.value || saving.value || uploading.value) return;
  returnAfterCommentClose = false;
  activityCommentDiscard.value = false;
  activityCommentDialog.value = {
    title: item ? `${item.customerName} · 拜访评论` : `${props.workDate} · 日志评论`,
    key: item ? activityCommentKey(item) : target?.activityKey || '',
    target,
    viewOnly: Boolean(target && !item),
  };
}
function finishActivityComments() {
  activityCommentDialog.value = null;
  activityCommentDiscard.value = false;
  if (returnAfterCommentClose) emit('return-to-comments');
  returnAfterCommentClose = false;
}
function closeActivityComments(returnToHistory = false) {
  if (activityCommentsRef.value?.busy) return;
  returnAfterCommentClose = returnToHistory;
  if (activityCommentsRef.value?.dirty) {
    activityCommentDiscard.value = true;
    return;
  }
  finishActivityComments();
}
function updateActivityCommentCounts(data) {
  if (data.activityCounts) {
    activityCommentCounts.value = data.activityCounts;
    activityCommentCountsLoaded.value = true;
  }
}
function registrationCollapsed(item) {
  return collapsedRegistrations.has(registrationKey(item));
}
function toggleRegistration(item, event) {
  if (saving.value || uploading.value) return;
  const rowgroup = event?.currentTarget.closest('tbody');
  const key = registrationKey(item);
  if (collapsedRegistrations.has(key)) collapsedRegistrations.delete(key);
  else collapsedRegistrations.add(key);
  if (rowgroup) nextTick(() => {
    [...rowgroup.querySelectorAll('[data-registration-toggle]')].find(button => button.getClientRects().length)?.focus({ preventScroll: true });
  });
}
function assignRegistrationRef(refs, item, instance) {
  const key = registrationKey(item);
  if (instance) refs.set(key, instance);
  else refs.delete(key);
}
function openCustomerDetail(item, event) {
  if (saving.value || uploading.value || !item.customerId || !canViewActivityCustomer(item.customerId)) return;
  customerProfileRefs.get(registrationKey(item))?.openViewDetail(event);
}
function focusRegistration(item, field = 'purpose') {
  collapsedRegistrations.delete(registrationKey(item));
  if (!customerContactStates[item.customerId]) void loadKnownContacts(item);
  nextTick(() => {
    const section = document.getElementById(`worklog-registration-${item.id}`);
    const target = document.getElementById(`worklog-${field}-${item.id}`) || section;
    target?.scrollIntoView({ block: 'center', behavior: 'auto' });
    target?.focus({ preventScroll: true });
  });
}
function ensureRegistrationContactsSaved() {
  for (const item of registrationItems.value) {
    const form = registrationFormRefs.get(registrationKey(item));
    if (form?.hasUnsavedContact) {
      collapsedRegistrations.delete(registrationKey(item));
      nextTick(() => form.ensureContactSaved());
      return false;
    }
  }
  return true;
}
function openContactManager(item, event) {
  if (!contactPermissions[item.customerId] || saving.value || uploading.value) return;
  contactManagerReturnFocus = event.currentTarget;
  contactManagerItem.value = item;
}
function closeContactManager() {
  contactManagerItem.value = null;
  nextTick(() => contactManagerReturnFocus?.isConnected && contactManagerReturnFocus.focus({preventScroll:true}));
}
function contactsManaged(data) {
  const customerId = data.customerId || contactManagerItem.value.customerId;
  knownContacts[customerId] = data.contacts || [];
  contactRevisions[customerId] = data.contactsRevision;
  const ids = new Set(data.sources.map(row => row.customerContactId).filter(Boolean));
  const signatures = new Set(data.sources.map(row => JSON.stringify([row.name,row.phone || ''])));
  const target = data.contacts.find(row => row.customerContactId === data.targetContactId);
  for (const item of registrationItems.value.filter(row => row.customerId === customerId)) {
    for (const field of ['contacts', 'contactUpdates']) {
      if (!Array.isArray(item.entryDetails[field])) continue;
      const seen = new Set();
      item.entryDetails[field] = item.entryDetails[field].flatMap(person => {
        const affected = ids.has(person.customerContactId) || signatures.has(JSON.stringify([person.name,person.phone || '']));
        if (affected && !target) return [];
        const row = affected ? {...person,...target,id:person.id} : person;
        const key = row.customerContactId || row.id;
        if (seen.has(key)) return [];
        seen.add(key); return [row];
      });
    }
  }
}

async function deleteRegisteredContact(item, person) {
  if (!visitEditable(item) || !contactPermissions[item.customerId] || saving.value || uploading.value) return;
  saving.value = true;
  errorMessage.value = '';
  try {
    const data = await manageWorkLogContacts(props.employeeUserId, props.workDate, {
      customerId: item.customerId, revision: contactRevisions[item.customerId], action: 'delete', keys: [person.contactKey],
    });
    contactsManaged({ ...data, customerId: item.customerId, sources: [person] });
  } catch (error) { errorMessage.value = error?.message || '联系人删除失败，请重新读取后重试'; }
  finally { saving.value = false; }
}

function openVisit(item, event) {
  if (!item.customerId && item.activityType === 'online') return;
  if (desktopLayout.value) { focusRegistration(item); return; }
  visitReturnFocus = event?.currentTarget || document.activeElement;
  activeVisitId.value = item.id;
  item.detailOpen = true;
  if (canEdit.value) editingVisitIds.value.add(item.id);
  loadKnownContacts(item);
  nextTick(() => focusDialog(visitDialogRef.value));
}

function closeVisitNow() {
  activeVisitId.value = '';
  closeCustomerPicker();
  nextTick(() => visitReturnFocus?.isConnected ? visitReturnFocus.focus({ preventScroll: true }) : focusDialog(drawerRef.value));
}

function requestVisitClose() {
  if (externallySuspended.value) return;
  if (saving.value || uploading.value || companyRatingRef.value?.busy) return;
  const item = registrationItems.value.find(row => row.id === activeVisitId.value);
  const key = activityCollection(item);
  const saved = JSON.parse(snapshot.value || '{}')[key]?.find(row => row.id === item?.id);
  const index = draft.value?.[key].indexOf(item);
  if ((item && JSON.stringify(serializeVisitItem(item, index)) !== JSON.stringify(saved)) || companyRatingRef.value?.dirty) {
    openDiscardConfirm(() => { cancelVisitEdit(item); closeVisitNow(); });
  } else closeVisitNow();
}

async function saveVisitAndClose(item) {
  if (externallySuspended.value) return;
  const rating = companyRatingRef.value;
  if (saving.value || uploading.value || rating?.busy) return;
  if (!canEdit.value) { closeVisitNow(); return; }
  if (visitQuickFieldsRef.value?.ensureContactSaved() === false) return;
  if (visitEditable(item) && !await saveActivityEntry(item)) return;
  closeVisitNow();
}

async function saveVisitContacts(item) {
  if (!visitEditable(item)) return false;
  if (desktopLayout.value && editingSubmitted.value) return true;
  if (!(await saveSection('visit', item, { skipVisitRequirements: true }))) return false;
  editingVisitIds.value.add(item.id);
  await loadKnownContacts(item);
  return true;
}

function saveActivityEntry(item) {
  if (externallySuspended.value || !visitEditable(item)) return;
  if (editingSubmitted.value) return saveWholeLog();
  const form = registrationFormRefs.get(registrationKey(item));
  if (form?.ensureContactSaved() === false) return;
  return saveSection('visit', item);
}

function dragFloating(event) {
  if (!desktopLayout.value || event.button !== 0 || event.target.closest('button,input,select,a')) return;
  const panel = event.currentTarget.closest('[role="dialog"]');
  if (!panel) return;
  if (panel === drawerRef.value) return;
  const rect = panel.getBoundingClientRect();
  const startX = event.clientX, startY = event.clientY;
  stopFloatingDrag?.();
  function move(next) {
    panel.style.position = 'fixed'; panel.style.margin = '0';
    panel.style.left = `${Math.max(8, Math.min(window.innerWidth - rect.width - 8, rect.left + next.clientX - startX))}px`;
    panel.style.top = `${Math.max(8, Math.min(window.innerHeight - rect.height - 8, rect.top + next.clientY - startY))}px`;
  }
  function stop() { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', stop); window.removeEventListener('pointercancel', stop); stopFloatingDrag = null; }
  stopFloatingDrag = stop;
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', stop, { once: true });
  window.addEventListener('pointercancel', stop, { once: true });
  event.preventDefault();
}

function chooseVisitAttachments(item, section) {
  visitUploadContext.value = { item, section };
  visitFileInputRef.value?.click();
}

function rejectNonImageUploads(files) {
  if (!desktopLayout.value) return false;
  const unsupported = files.filter(file => !isWorkLogImage(file));
  if (!unsupported.length) return false;
  const names = unsupported.map(file => file.name).filter(Boolean);
  errorMessage.value = names.length
    ? `图片附件仅支持图片文件：${names.join('、')}`
    : '图片附件仅支持图片文件';
  return true;
}

async function uploadVisitAttachments(event) {
  const files = Array.from(event.target.files || []);
  event.target.value = '';
  const context = visitUploadContext.value;
  if (!files.length || !context || !canEdit.value) return;
  errorMessage.value = '';
  successMessage.value = '';
  if (rejectNonImageUploads(files)) return;
  const item = context.item;
  // Persist the attachment's parent draft without requiring a finished registration.
  if (!(await saveSection('visit', item, { skipVisitRequirements: desktopLayout.value }))) return;
  activeVisitId.value = item.id;
  editingVisitIds.value.add(item.id);
  uploading.value = true;
  try {
    const data = await uploadWorkLogAttachments(props.employeeUserId, props.workDate, files, {
      section: context.section, visitDetailId: item.id, revision: revision.value,
    });
    revision.value = text(data.revision || revision.value);
    syncAttachmentMutation(data);
    draft.value.submitted = false;
    draft.value.submittedAt = '';
    successMessage.value = '附件已上传';
    emit('status-change', { employeeUserId: props.employeeUserId, workDate: props.workDate });
  } catch (error) { errorMessage.value = error?.message || '附件上传失败'; }
  finally { uploading.value = false; }
}

function newClientId(prefix = 'worklog') {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

function addMonths(dateText, amount) {
  const match = text(dateText).match(/^(\d{4})-(\d{2})-(\d{2})$/);
  const date = match
    ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]))
    : new Date();
  date.setMonth(date.getMonth() + amount);
  return [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-');
}

function addWorkingDays(dateText, amount = 7) {
  const match = text(dateText).match(/^(\d{4})-(\d{2})-(\d{2})$/);
  const date = match
    ? new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])))
    : new Date();
  let remaining = Math.max(0, Number(amount) || 0);
  while (remaining > 0) {
    date.setUTCDate(date.getUTCDate() + 1);
    const day = date.getUTCDay();
    if (day !== 0 && day !== 6) remaining -= 1;
  }
  return [date.getUTCFullYear(), String(date.getUTCMonth() + 1).padStart(2, '0'), String(date.getUTCDate()).padStart(2, '0')].join('-');
}

function normalizeCustomerOption(value = {}) {
  const source = value && typeof value === 'object' ? value : {};
  const customerId = text(source.customerId || source.id || source.value);
  const name = text(source.name || source.label || source.customerName);
  return {
    id: customerId,
    customerId,
    name,
    label: text(source.label || name),
    owner: text(source.owner),
    ownerUserId: text(source.ownerUserId),
    province: text(source.province),
    city: text(source.city),
    categoryLevel1: text(source.categoryLevel1),
    categoryLevel2: text(source.categoryLevel2),
    sourceVisitRelated: Boolean(source.sourceVisitRelated),
    isOwnCustomer: source.isOwnCustomer,
    isPublic: source.isPublic,
    canViewCustomer: source.canViewCustomer,
  };
}

function normalizeFieldHistory(value = {}) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  return Object.fromEntries(Object.entries(value).map(([key, records]) => [
    key,
    Array.isArray(records) ? records.map(record => ({
      ...(record && typeof record === 'object' ? record : {}),
      date: text(record?.date),
      source: text(record?.source || record?.sourceLabel || record?.sourceType) || '历史记录',
      value: record?.value ?? '',
      lines: Array.isArray(record?.lines)
        ? record.lines.map(line => (
          line && typeof line === 'object'
            ? { label: text(line.label), value: line.value ?? '' }
            : { label: '', value: text(line) }
        )).filter(line => line.label || line.value)
        : [],
    })) : [],
  ]));
}

function displayDate(value) {
  const parts = text(value).split('-');
  return parts.length === 3 ? `${parts[0]}年${Number(parts[1])}月${Number(parts[2])}日` : text(value) || '-';
}

function displayDateTime(value) {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return '-';
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

function normalizeScores(value = {}, includeReasons = true) {
  const source = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const reasons = source.reasons && typeof source.reasons === 'object' && !Array.isArray(source.reasons) ? source.reasons : {};
  return {
    ...Object.fromEntries(SCORE_DIMENSIONS.map(([key]) => [key, text(source[key])])),
    ...(includeReasons ? { reasons: Object.fromEntries(SCORE_DIMENSIONS.map(([key]) => [key, text(reasons[key])])) } : {}),
  };
}

function normalizeDimensions(value = []) {
  return (Array.isArray(value) ? value : []).map(item => ({
    id: text(item?.id) || newClientId('dimension'),
    name: text(item?.name),
    value: text(item?.value),
    rating: DIMENSION_RATING_OPTIONS.includes(text(item?.rating)) ? text(item.rating) : '',
  }));
}

function normalizeOrgPerson(value = {}) {
  const source = value && typeof value === 'object' ? value : {};
  return {
    id: text(source.id) || newClientId('org-person'),
    name: text(source.name),
    phone: text(source.phone || source.mobile || source.tel),
    tag: DIMENSION_RATING_OPTIONS.includes(text(source.tag))
      ? text(source.tag)
      : ['决策人', '骨干', '普通'].includes(text(source.tag)) ? text(source.tag) : '',
  };
}

function normalizeDealerOrg(value = {}, legacyPeople = '') {
  const source = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const departments = Array.isArray(source.departments) ? source.departments : [];
  return {
    manager: normalizeOrgPerson(source.manager),
    departments: ORG_DEPARTMENTS.map(name => {
      const matched = departments.find(item => text(item?.name) === name) || {};
      return {
        name,
        leader: normalizeOrgPerson(matched.leader),
        employees: (Array.isArray(matched.employees) ? matched.employees : []).map(normalizeOrgPerson),
      };
    }),
    legacyNote: text(source.legacyNote || legacyPeople),
  };
}

function normalizeProject(value = {}, defaultYear = '') {
  const source = value && typeof value === 'object' ? value : {};
  return {
    id: text(source.id) || newClientId('project'),
    year: text(source.year || defaultYear),
    projectName: text(source.projectName || source.name),
    endUser: text(source.endUser || source.customerName),
    dealAmount: text(source.dealAmount || source.amount),
    stage: text(source.stage),
    scale: text(source.scale),
    keyTime: text(source.keyTime),
    participants: text(source.participants),
    dealLogic: text(source.dealLogic),
    opportunityPoints: text(source.opportunityPoints),
    risks: text(source.risks),
    competitors: text(source.competitors),
    relatedProducts: text(source.relatedProducts),
    note: text(source.note),
  };
}

function normalizeProjects(value = [], fallback = '', defaultYear = '') {
  const rows = (Array.isArray(value) ? value : []).map(item => normalizeProject(item, defaultYear));
  if (rows.length || !text(fallback)) return rows;
  return [normalizeProject({ note: text(fallback) }, defaultYear)];
}

function normalizeDealerUserRelation(value = {}) {
  const source = value && typeof value === 'object' ? value : {};
  return {
    id: text(source.id) || newClientId('dealer-user'),
    userName: text(source.userName || source.schoolName || source.name),
    relationshipStrength: text(source.relationshipStrength || source.strength),
    relationshipType: text(source.relationshipType || source.type),
    maintainer: text(source.maintainer || source.owner),
    ourEntryLevel: text(source.ourEntryLevel || source.entryLevel),
    relationshipRisk: text(source.relationshipRisk || source.risk),
    note: text(source.note || source.remark),
  };
}

function normalizeDealerUserRelations(value = [], fallback = '') {
  const rows = (Array.isArray(value) ? value : []).map(normalizeDealerUserRelation);
  if (rows.length || !text(fallback)) return rows;
  return [normalizeDealerUserRelation({ note: text(fallback) })];
}

function stableProductSlotKey(value, index) {
  const source = value && typeof value === 'object' ? value : {};
  return text(source.slotKey || source.slot_key || source.id) || `cooperation-product-${index + 1}`;
}

function normalizeCooperationProducts(value = [], legacyProducts = '') {
  const source = Array.isArray(value) ? value : [];
  const names = [...new Set([...PRODUCT_SERIES, ...source.map(item => text(item?.name)).filter(Boolean)])];
  return names.map((name, index) => {
    const matched = source.find(item => text(item?.name) === name) || {};
    const status = ['can', 'cannot', 'unknown'].includes(text(matched.status)) ? text(matched.status) : 'unknown';
    return {
      id: text(matched.id) || stableProductSlotKey(matched, index),
      slotKey: stableProductSlotKey(matched, index),
      name,
      status,
      localCompetitor: text(matched.localCompetitor || matched.competitor),
      reason: text(matched.reason),
      legacyNote: index === 0 ? text(legacyProducts) : '',
    };
  });
}

function visitFieldHistory(value = {}, fallbackHistory = {}, index = 0) {
  if (value?.fieldHistory && typeof value.fieldHistory === 'object') return normalizeFieldHistory(value.fieldHistory);
  if (!fallbackHistory || typeof fallbackHistory !== 'object' || Array.isArray(fallbackHistory)) return {};
  const keys = [value?.id, value?.customerId, index, String(index)].map(text).filter(Boolean);
  for (const key of keys) {
    if (fallbackHistory[key] && typeof fallbackHistory[key] === 'object') {
      return normalizeFieldHistory(fallbackHistory[key]);
    }
  }
  return {};
}

function normalizeVisitItem(value = {}, index = 0, fallbackHistory = {}) {
  const source = value && typeof value === 'object' ? value : {};
  const id = text(source.id) || newClientId('visit-detail');
  const sourceVisitId = Array.isArray(source.sourceVisitIds) ? '' : text(
    source.sourceVisitId || source.visitId || (text(source.id).startsWith('worklog-detail-') ? '' : source.id),
  ).replace(/^stat-/, '');
  return {
    id,
    ...(desktopLayout.value ? {
      activityType: source.activityType === 'online' ? 'online' : 'offline',
      registrationUiKey: source.registrationUiKey || (source.activityType === 'online' ? `online:${id}` : `offline:${source.customerId || id}`),
    } : {}),
    sourceVisitId,
    ...(desktopLayout.value ? { sourceVisitIds: source.sourceVisitIds || (sourceVisitId ? [sourceVisitId] : []), relatedDetailIds: source.relatedDetailIds || [], checkinInfo: source.checkinInfo || {}, registrationSaved: source.registrationSaved === true, sourceCheckinsMissing: source.sourceCheckinsMissing === true } : {}),
    ...(desktopLayout.value ? { checkins: (Array.isArray(source.checkins) ? source.checkins : (Array.isArray(source.checkinInfo?.checkins) ? source.checkinInfo.checkins : [])).map(normalizeCheckin) } : {}),
    sourceStartTime: text(source.sourceStartTime || source.startTime),
    sourceEndTime: text(source.sourceEndTime || source.endTime),
    customerId: text(source.customerId),
    customerName: text(source.customerName || source.name),
    ...(desktopLayout.value ? { canViewCustomer: source.canViewCustomer } : {}),
    companyRatingLevel: Number(source.companyRatingLevel || 0),
    originalCustomerName: text(source.originalCustomerName ?? source.customerName),
    isNewCustomer: Boolean(source.isNewCustomer),
    newCustomerDueDate: text(source.newCustomerDueDate),
    historicalVisitCount: Math.max(0, Number.parseInt(source.historicalVisitCount, 10) || 0),
    objectType: text(source.objectType || source.customerType),
    place: text(source.place || source.address),
    purpose: text(source.purpose || source.visitPurpose),
    result: text(source.result),
    objectRecord: text(source.objectRecord || source.summary || source.content || source.note),
    discoveries: text(source.discoveries),
    problems: text(source.problems),
    nextActions: text(source.nextActions || source.feedback),
    people: text(source.people),
    entryDetails: normalizeEntry(source.entryDetails || {}),
    dealerOrg: normalizeDealerOrg(source.dealerOrg, source.people),
    projects: text(source.projects),
    currentYearProjects: normalizeProjects(source.currentYearProjects, source.projects, text(props.workDate).slice(0, 4)),
    historicalRelatedProjects: normalizeProjects(source.historicalRelatedProjects, source.historicalProjectsText || source.historicalProjects || source.historicalRelatedProjectsNote),
    dealerUsers: text(source.dealerUsers),
    dealerUserRelations: normalizeDealerUserRelations(source.dealerUserRelations, source.dealerUsers),
    products: text(source.products),
    salesRating: text(source.salesRating),
    cooperationProducts: normalizeCooperationProducts(source.cooperationProducts, source.products),
    nextReviewDate: text(source.nextReviewDate) || addMonths(props.workDate, 3),
    ratingReason: text(source.ratingReason),
    ratingScores: normalizeScores(source.ratingScores),
    customDimensions: normalizeDimensions(source.customDimensions),
    fieldHistory: visitFieldHistory(source, fallbackHistory, index),
    visitHistory: Array.isArray(source.visitHistory) ? source.visitHistory : [],
    sortOrder: Number.isFinite(Number(source.sortOrder)) ? Number(source.sortOrder) : index,
    detailOpen: Boolean(source.detailOpen),
  };
}

function normalizeOnlineItem(row, index = 0) {
  if (!desktopLayout.value) return { id: text(row.id), customerId: text(row.customerId), customerName: text(row.customerName), content: text(row.content) };
  return { ...normalizeVisitItem({ ...row, activityType: 'online', sourceVisitId: '', sourceVisitIds: [], checkins: [],
    entryDetails: row.entryDetails || { otherContent: text(row.content) } }, index), content: text(row.content) };
}

function activityCollection(item) { return item?.activityType === 'online' ? 'onlineItems' : 'visitItems'; }

function searchOnlineCustomers(row, query) {
  clearTimeout(onlineSearchTimers.get(row.id));
  const serial = (onlineSearches[row.id]?.serial || 0) + 1;
  onlineSearches[row.id] = { serial, items: [], hasMore: false, loading: true, error: '', query };
  onlineSearchTimers.set(row.id, setTimeout(async () => {
    try {
      const data = await searchVisitCustomers(query, { limit: 50 });
      if (!onlineSearchDisposed && onlineSearches[row.id]?.serial === serial) Object.assign(onlineSearches[row.id], { items: data.items, hasMore: data.hasMore, loading: false });
    } catch (error) {
      if (!onlineSearchDisposed && onlineSearches[row.id]?.serial === serial) Object.assign(onlineSearches[row.id], { items: [], loading: false, error: error.message || '客户读取失败' });
    }
  }, 200));
}
function onlineCustomerOptions(row) {
  const options = (onlineSearches[row.id]?.items || []).map(customer => ({ value: customer.id || customer.customerId, label: customer.name || customer.customerName, description: customer.owner || typeof customer.isOwnCustomer === 'boolean' ? visitCustomerSummary(customer) : '' }));
  if (row.customerId && !options.some(option => option.value === row.customerId)) options.unshift({ value: row.customerId, label: row.customerName });
  return options;
}
function selectOnlineCustomer(row, id) {
  const customer = onlineSearches[row.id]?.items?.find(item => (item.id || item.customerId) === id);
  if (customer) mergeCustomerCandidates([customer]);
  row.customerName = onlineCustomerOptions(row).find(option => option.value === id)?.label || '';
  row.customerId = id;
  row.originalCustomerName = row.customerName;
  row.customerOwnershipLabel = onlineCustomerOptions(row).find(option => option.value === id)?.description || '';
  if (desktopLayout.value) nextTick(() => focusRegistration(row));
}
function addOnlineActivity() {
  if (!canEdit.value || saving.value || uploading.value) return;
  draft.value.onlineItems.push(normalizeOnlineItem({ id: newClientId('online') }));
}
function requestRemoveOnlineActivity(item) {
  errorMessage.value = '';
  onlineRemoveItem.value = item;
}
async function removeOnlineActivity() {
  const item = onlineRemoveItem.value;
  if (!item || saving.value || uploading.value) return;
  if (desktopLayout.value && editingSubmitted.value) {
    draft.value.onlineItems = draft.value.onlineItems.filter(row => row.id !== item.id);
    onlineRemoveItem.value = null;
    return;
  }
  const saved = JSON.parse(snapshot.value || '{}').onlineItems?.find(row => row.id === item.id);
  if (saved) {
    if (!draft.value.unifiedActivities) { errorMessage.value = ONLINE_PREVIEW_NOTICE; onlineRemoveItem.value = null; return; }
    saving.value = true;
    try {
      const data = await saveWorkLog(props.employeeUserId, props.workDate, { saveSection: 'deleteActivity', detailId: item.id, revision: revision.value });
      revision.value = text(data.revision);
      syncAttachmentMutation({ attachments: data.item?.attachments || [] });
      const previous = JSON.parse(snapshot.value);
      previous.onlineItems = previous.onlineItems.filter(row => row.id !== item.id);
      snapshot.value = JSON.stringify(previous);
      draft.value.submitted = Boolean(data.item?.submitted);
      draft.value.updatedAt = text(data.item?.updatedAt);
      emit('saved', { employeeUserId: props.employeeUserId, workDate: props.workDate, item: data.item });
    } catch (error) { errorMessage.value = error.message || '移除失败，请重试'; return; }
    finally { saving.value = false; }
  }
  draft.value.onlineItems = draft.value.onlineItems.filter(row => row.id !== item.id);
  const previous = JSON.parse(snapshot.value);
  previous.onlineItems = previous.onlineItems.map(row => ({ ...row, sortOrder: draft.value.onlineItems.findIndex(item => item.id === row.id) }));
  snapshot.value = JSON.stringify(previous);
  onlineRemoveItem.value = null;
}
onBeforeUnmount(() => { onlineSearchDisposed = true; onlineSearchTimers.forEach(clearTimeout); });

function normalizeAttachment(value = {}) {
  return {
    id: text(value.id),
    name: text(value.name || value.fileName) || '附件',
    size: Math.max(0, Number(value.size || 0)),
    contentType: text(value.contentType || value.type),
    section: text(value.section) || 'other',
    visitDetailId: text(value.visitDetailId),
    slotKey: text(value.slotKey || value.slot_key),
    uploadedAt: text(value.uploadedAt),
    uploadedBy: text(value.uploadedBy),
    url: text(value.url),
  };
}

function normalizeReportTarget(value = {}) {
  return {
    userId: text(value.userId || value.id),
    userName: text(value.userName || value.name || value.userId),
    readAt: text(value.readAt),
    reply: text(value.reply),
    repliedAt: text(value.repliedAt),
    ownerOpinion: text(value.ownerOpinion),
    revision: text(value.revision),
    currentViewer: Boolean(value.currentViewer),
    isUnread: Boolean(value.isUnread),
    ownerReplyReadAt: text(value.ownerReplyReadAt),
    ownerReplyUnread: Boolean(value.ownerReplyUnread),
  };
}

function normalizeLog(value = {}, fallbackVisits = [], fallbackHistory = {}) {
  const source = value && typeof value === 'object' ? value : {};
  const sourceVisitItems = Array.isArray(source.visitItems) && source.visitItems.length
    ? source.visitItems
    : fallbackVisits;
  const rawCustomerItems = desktopLayout.value ? (source.customerItems || customerEntriesFromVisits(sourceVisitItems)) : null;
  const customerItems = desktopLayout.value ? attachCustomerCheckins(rawCustomerItems, [...sourceVisitItems, ...fallbackVisits, ...checkinSources.value]) : null;
  return {
    id: text(source.id || source.logId),
    submitted: Boolean(source.submitted),
    submittedAt: text(source.submittedAt),
    submittedEditSupported: source.submittedEditSupported === true,
    employeeUserId: text(source.employeeUserId || props.employeeUserId),
    employeeName: text(source.employeeName || props.employeeName),
    workDate: text(source.workDate || source.date || props.workDate),
    city: text(source.city),
    companions: text(source.companions),
    otherText: desktopLayout.value ? worklogRichText(source.otherText || source.otherThings?.text) : worklogPlainText(source.otherText || source.otherThings?.text),
    ...(!desktopLayout.value ? { originalOtherText: String(source.otherText || source.otherThings?.text || '') } : {}),
    attendanceExplanation: desktopLayout.value ? text(source.attendanceExplanation) : '',
    unifiedActivities: source.unifiedActivities === true,
    ...(desktopLayout.value ? { originalOnlineItems: JSON.parse(JSON.stringify(source.onlineItems || [])) } : {}),
    onlineItems: (source.onlineItems || []).map(normalizeOnlineItem),
    visitItems: (customerItems || sourceVisitItems).map((item, index) => normalizeVisitItem(item, index, fallbackHistory)),
    ...(desktopLayout.value ? { legacyVisitItems: JSON.parse(JSON.stringify(sourceVisitItems)) } : {}),
    attachments: (Array.isArray(source.attachments) ? source.attachments : []).map(normalizeAttachment),
    reportTargets: (Array.isArray(source.reportTargets) ? source.reportTargets : []).map(normalizeReportTarget).filter(item => item.userId),
    systemRating: text(source.systemRating),
    completeness: Math.max(0, Math.min(100, Number(source.completeness || 0))),
    createdAt: text(source.createdAt),
    updatedAt: text(source.updatedAt),
    canEdit: source.canEdit === undefined ? null : Boolean(source.canEdit),
    canDelete: Boolean(source.canDelete),
    currentViewerUnread: Boolean(source.currentViewerUnread),
    currentOwnerReplyUnread: Boolean(source.currentOwnerReplyUnread),
  };
}

function serializeOrgPerson(value = {}) {
  return {
    name: text(value.name),
    phone: text(value.phone),
    tag: text(value.tag),
  };
}

function serializeDealerOrg(value = {}) {
  const normalized = normalizeDealerOrg(value);
  return {
    manager: serializeOrgPerson(normalized.manager),
    departments: normalized.departments.map(department => ({
      name: department.name,
      leader: serializeOrgPerson(department.leader),
      employees: department.employees.map(serializeOrgPerson)
        .filter(person => person.name || person.phone || person.tag),
    })),
    legacyNote: text(normalized.legacyNote),
  };
}

function serializeProject(value = {}) {
  const project = normalizeProject(value);
  return {
    id: text(project.id),
    year: text(project.year),
    projectName: text(project.projectName),
    endUser: text(project.endUser),
    dealAmount: text(project.dealAmount),
    stage: text(project.stage),
    scale: text(project.scale),
    keyTime: text(project.keyTime),
    participants: text(project.participants),
    dealLogic: text(project.dealLogic),
    opportunityPoints: text(project.opportunityPoints),
    risks: text(project.risks),
    competitors: text(project.competitors),
    relatedProducts: text(project.relatedProducts),
    note: text(project.note),
  };
}

function meaningfulProject(project) {
  return Object.entries(project).some(([key, value]) => key !== 'id' && Boolean(text(value)));
}

function serializeDealerUserRelation(value = {}) {
  const relation = normalizeDealerUserRelation(value);
  return {
    id: text(relation.id),
    userName: text(relation.userName),
    relationshipStrength: text(relation.relationshipStrength),
    relationshipType: text(relation.relationshipType),
    maintainer: text(relation.maintainer),
    ourEntryLevel: text(relation.ourEntryLevel),
    relationshipRisk: text(relation.relationshipRisk),
    note: text(relation.note),
  };
}

function meaningfulDealerUserRelation(relation) {
  return Object.entries(relation).some(([key, value]) => key !== 'id' && Boolean(text(value)));
}

function serializeCooperationProduct(value = {}, index = 0) {
  return {
    id: text(value.id) || stableProductSlotKey(value, index),
    slotKey: text(value.slotKey) || stableProductSlotKey(value, index),
    name: text(value.name),
    status: ['can', 'cannot'].includes(text(value.status)) ? text(value.status) : 'unknown',
    localCompetitor: text(value.localCompetitor),
    reason: text(value.reason || value.legacyNote),
  };
}

function serializeVisitItem(item, index) {
  return {
    id: text(item.id),
    ...(desktopLayout.value ? { activityType: item.activityType === 'online' ? 'online' : 'offline' } : {}),
    sourceVisitId: text(item.sourceVisitId),
    ...(desktopLayout.value ? { sourceVisitIds: [...(item.sourceVisitIds || [])], relatedDetailIds: [...(item.relatedDetailIds || [])] } : {}),
    sourceStartTime: text(item.sourceStartTime),
    sourceEndTime: text(item.sourceEndTime),
    customerId: text(item.customerId),
    customerName: text(item.customerName),
    originalCustomerName: text(item.originalCustomerName),
    isNewCustomer: Boolean(item.isNewCustomer),
    newCustomerDueDate: text(item.newCustomerDueDate),
    historicalVisitCount: Math.max(0, Number.parseInt(item.historicalVisitCount, 10) || 0),
    objectType: text(item.objectType),
    place: text(item.place),
    purpose: text(item.purpose),
    result: text(item.result),
    objectRecord: text(item.objectRecord),
    discoveries: text(item.discoveries),
    problems: text(item.problems),
    nextActions: text(item.nextActions),
    people: text(item.dealerOrg?.legacyNote || item.people),
    entryDetails: normalizeEntry(item.entryDetails),
    dealerOrg: serializeDealerOrg(item.dealerOrg),
    projects: text(item.projects),
    currentYearProjects: (Array.isArray(item.currentYearProjects) ? item.currentYearProjects : [])
      .map(serializeProject)
      .filter(meaningfulProject),
    historicalRelatedProjects: (Array.isArray(item.historicalRelatedProjects) ? item.historicalRelatedProjects : [])
      .map(serializeProject)
      .filter(meaningfulProject),
    dealerUsers: text(item.dealerUsers),
    dealerUserRelations: (Array.isArray(item.dealerUserRelations) ? item.dealerUserRelations : [])
      .map(serializeDealerUserRelation)
      .filter(meaningfulDealerUserRelation),
    products: text(item.products),
    salesRating: text(item.salesRating),
    cooperationProducts: (Array.isArray(item.cooperationProducts) ? item.cooperationProducts : [])
      .map(serializeCooperationProduct),
    nextReviewDate: text(item.nextReviewDate),
    ratingReason: text(item.ratingReason),
    ratingScores: normalizeScores(item.ratingScores, desktopLayout.value),
    customDimensions: normalizeDimensions(item.customDimensions)
      .map(({ name, value, rating }) => ({ name: text(name), value: text(value), ...(desktopLayout.value ? { rating: text(rating) } : {}) }))
      .filter(dimension => dimension.name || dimension.value || (desktopLayout.value && dimension.rating)),
    sortOrder: index,
  };
}

function payloadFor(source = draft.value) {
  if (!source) return null;
  return {
    city: text(source.city),
    companions: text(source.companions),
    otherText: !desktopLayout.value && Object.hasOwn(source, 'originalOtherText')
      && text(source.otherText) === worklogPlainText(source.originalOtherText)
      ? source.originalOtherText : text(source.otherText),
    ...(desktopLayout.value ? { attendanceExplanation: text(source.attendanceExplanation) } : {}),
    onlineItems: (source.onlineItems || []).map((row, index) => desktopLayout.value ? serializeVisitItem(row, index) : { ...row, content: text(row.content) }),
    visitItems: source.visitItems.map(serializeVisitItem),
    reportTargets: source.reportTargets.map(target => ({
      userId: text(target.userId),
      ownerOpinion: text(target.ownerOpinion),
    })).filter(target => target.userId),
  };
}

const replyDraftDirty = computed(() => (draft.value?.reportTargets || []).some(target => (
  target.currentViewer && text(replyDrafts[target.userId]) !== text(target.reply)
)));
const savedOnlineActivityIds = computed(() => {
  if (!desktopLayout.value || !snapshot.value) return new Set();
  return new Set((JSON.parse(snapshot.value).onlineItems || []).map(row => row.id));
});
const dirty = computed(() => Boolean(
  draft.value
  && snapshot.value
  && (JSON.stringify(payloadFor()) !== snapshot.value || replyDraftDirty.value
    || companyRatingRef.value?.dirty || companyRatingRef.value?.busy
    || contactManagerRef.value?.dirty || contactManagerRef.value?.busy
    || commentsRef.value?.dirty || commentsRef.value?.busy
    || activityCommentsRef.value?.dirty || activityCommentsRef.value?.busy)
));
const isOwnLog = computed(() => Boolean(text(props.currentUserId) && text(props.currentUserId) === text(props.employeeUserId)));
const canEditLog = computed(() => {
  if (!draft.value || (desktopLayout.value && !isOwnLog.value)) return false;
  if (draft.value.canEdit !== null) return draft.value.canEdit;
  return isOwnLog.value;
});
const canEdit = computed(() => canEditLog.value
  && (!desktopLayout.value || !draft.value?.submitted || editingSubmitted.value));

function startSubmittedEdit() {
  if (!desktopLayout.value || !draft.value?.submitted || !canEditLog.value || saving.value || uploading.value) return;
  submittedEditSnapshot.value = JSON.stringify(draft.value);
  editingSummary.value = true;
  errorMessage.value = '';
  successMessage.value = '';
  for (const customerId of new Set(registrationItems.value.map(item => item.customerId).filter(Boolean))) {
    if (!customerContactStates[customerId]) void loadKnownContacts({ customerId });
  }
  nextTick(() => drawerRef.value?.querySelector('main textarea:not(:disabled), main [contenteditable="true"]')?.focus({ preventScroll: true }));
}

function cancelSubmittedEdit() {
  if (!editingSubmitted.value || saving.value || uploading.value || !ensureRegistrationContactsSaved()) return;
  const restore = () => {
    draft.value = JSON.parse(submittedEditSnapshot.value);
    submittedEditSnapshot.value = '';
    editingSummary.value = false;
    errorMessage.value = '';
    successMessage.value = '';
    dailyNotesError.value = '';
    customerNameErrors.value = {};
    gainContentErrors.value = {};
    visitFieldErrors.value = {};
    nextTick(() => drawerRef.value?.querySelector('[data-ai-action="work-log.edit"]')?.focus({ preventScroll: true }));
  };
  if (JSON.stringify(payloadFor()) !== snapshot.value) openDiscardConfirm(restore);
  else restore();
}
const visibleVisitItems = computed(() => {
  const items = draft.value?.visitItems || [];
  return desktopLayout.value ? items.filter(item => item.sourceVisitIds?.length || item.registrationSaved) : items;
});
const visitGroups = computed(() => {
  return visibleVisitItems.value.map((item, index) => ({
    key: desktopLayout.value ? item.customerId || item.customerName : `visit:${item.id}`,
    item, visits: [{ item, index }], checkinCount: desktopLayout.value ? item.sourceVisitIds.length : 1,
  }));
});
const registrationItems = computed(() => [...visibleVisitItems.value, ...(desktopLayout.value ? draft.value?.onlineItems || [] : [])]);
const validationItems = computed(() => desktopLayout.value && !draft.value?.unifiedActivities ? visibleVisitItems.value : registrationItems.value);
const onlineGroups = computed(() => (draft.value?.onlineItems || []).map((item, index) => ({ key: registrationKey(item), item, visits: [{ item, index }], checkinCount: 0 })));
const registrationGroups = computed(() => [...visitGroups.value, ...(desktopLayout.value ? onlineGroups.value : [])]);
function canViewActivityCustomer(customerId) {
  const customer = customerCandidates.value.find(row => row.customerId === customerId)
    || registrationItems.value.find(row => row.customerId === customerId);
  return customer?.canViewCustomer !== false;
}
function activityCustomerOwnership(item) {
  const customer = customerCandidates.value.find(row => row.customerId === item.customerId);
  return customer && typeof customer.isOwnCustomer === 'boolean' ? visitCustomerSummary(customer) : item.customerOwnershipLabel || '';
}
const salesActivities = computed(() => [
  { type: 'offline', label: '线下拜访', table: '线下拜访客户', groups: visitGroups.value },
  { type: 'online', label: '线上交流', table: '线上交流客户', groups: onlineGroups.value },
]);
watch(() => [props.commentTarget, props.open, loading.value, exists.value], async ([target, open, busy, saved]) => {
  if (!target || !open || busy || !saved || !desktopLayout.value || activityCommentDialog.value
    || target.employeeUserId !== props.employeeUserId || target.workDate !== props.workDate) return;
  const item = registrationItems.value.find(row => activityCommentKey(row) === target.activityKey);
  await nextTick();
  if (target !== props.commentTarget || !props.open || activityCommentDialog.value) return;
  if (item) {
    const trigger = [...(drawerRef.value?.querySelectorAll('[data-activity-comment]') || [])]
      .find(button => button.dataset.activityComment === target.activityKey);
    trigger?.scrollIntoView({ block: 'nearest' });
  }
  openActivityComments(item, target);
}, { flush: 'post' });
const customerCompleteness = ref({});
const customerRecords = ref({});
const customerOpportunities = ref({});
let completenessSerial = 0;
const customerHistoricalVisits = ref({});
const customerCompletionProgress = ref({});
const completionRequests = new Map(), completenessRequests = new Map();
const completionClock = ref(Date.now());
const completionTimer = window.setInterval(() => { completionClock.value = Date.now(); }, 60000);
onBeforeUnmount(() => window.clearInterval(completionTimer));
async function refreshCustomerCompletion(customerId, request = completenessSerial) {
  if (!customerId || request !== completenessSerial || !desktopLayout.value || !canViewActivityCustomer(customerId)) return;
  const sequence = (completionRequests.get(customerId) || 0) + 1;
  completionRequests.set(customerId, sequence);
  const current = () => request === completenessSerial && completionRequests.get(customerId) === sequence;
  customerCompletionProgress.value[customerId] = { loading: true };
  try {
    const data = await loadCustomerCompletionProgress(customerId);
    if (!data?.item?.completeness) throw new Error('补全要求读取失败');
    if (current()) customerCompletionProgress.value[customerId] = { item: data.item, receivedAt: Date.now() };
  } catch (error) {
    if (!current()) return;
    if (error?.status === 404) {
      // statsOnly strips time-of-day, so it cannot establish an accurate 48-hour deadline.
      try {
        const data = await loadVisits({ customerId });
        if (current()) customerCompletionProgress.value[customerId] = { preview: true, items: Array.isArray(data) ? data : data.items || [] };
      } catch (cause) {
        if (current()) customerCompletionProgress.value[customerId] = { error: cause?.message || '拜访时间读取失败' };
      }
    } else customerCompletionProgress.value[customerId] = { error: error?.message || '补全要求读取失败' };
  }
}
function completionState(customerId) {
  const record = customerCompletionProgress.value[customerId] || { loading: true };
  if (!record.preview) {
    // Advance the deadline locally while the drawer remains open; field counts still come from the server.
    const serverTime = Date.parse(record.item?.evaluatedAt);
    const now = Number.isFinite(serverTime) ? serverTime + Math.max(0, completionClock.value - record.receivedAt) : completionClock.value;
    const progress = record.item ? evaluateCustomerCompletion(record.item.completeness,
      record.item.stages.map(stage => stage.visitedAt), now) : null;
    if (progress) progress.visitCount = record.item.visitCount;
    return { loading: record.loading, error: record.error, progress };
  }
  const score = customerCompleteness.value[customerId];
  return { preview: true, loading: Boolean(score?.loading), error: score?.error,
    progress: record.items ? evaluateCustomerCompletion(score, record.items, completionClock.value) : null };
}
function retryCustomerCompletion(customerId) {
  void refreshCustomerCompletion(customerId);
  void refreshCustomerCompleteness(customerId);
  void refreshCustomerHistoricalVisits(customerId);
}
let historicalVisitsSerial = 0;
async function refreshCustomerCompleteness(customerId, request = completenessSerial) {
  if (!customerId || request !== completenessSerial || !canViewActivityCustomer(customerId)) return;
  const sequence = (completenessRequests.get(customerId) || 0) + 1;
  completenessRequests.set(customerId, sequence);
  const current = () => request === completenessSerial && completenessRequests.get(customerId) === sequence;
  customerCompleteness.value[customerId] = { loading: true };
  try {
    const { customer, completeness, companyRatingLevel } = await loadCustomerCompleteness(customerId);
    if (current()) {
      customerRecords.value[customerId] = customer;
      customerCompleteness.value[customerId] = { ...completeness, companyRatingLevel };
    }
  } catch (error) {
    if (current()) customerCompleteness.value[customerId] = { error: error?.message || '客户信息完整度读取失败' };
  }
}
async function refreshCustomerOpportunities(customerId, request = completenessSerial, keepItems = false) {
  if (!customerId || request !== completenessSerial || !canViewActivityCustomer(customerId)) return;
  if (!keepItems) customerOpportunities.value[customerId] = { loading: true, items: [] };
  try {
    const items = await loadRecentCustomerOpportunities(customerId);
    if (request === completenessSerial) customerOpportunities.value[customerId] = { items };
  } catch (error) {
    if (request === completenessSerial) customerOpportunities.value[customerId] = {
      items: [], error: error?.status === 403 ? '无权查看相关商机' : '商机读取失败',
    };
  }
}
function customerSecondaryCategory(item) {
  const customer = customerRecords.value[item.customerId];
  if (!customer) return '';
  return text(customer.categoryLevel2) || '未分类';
}
function customerProfileSaved(item, customer) {
  if (!customer?.id) return;
  customerRecords.value[customer.id] = customer;
  if (customer.name) registrationItems.value.filter(row => row.customerId === item.customerId).forEach(row => { row.customerName = customer.name; });
}
function opportunityUpdatedLabel(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return '更新时间未记录';
  return `${new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).format(date)} 更新`;
}
function opportunityAmount(value) {
  return value == null || !Number.isFinite(Number(value)) ? '金额未填写' : `¥${Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })}`;
}
async function openRelatedOpportunity(opportunity, customerId) {
  if (!desktopLayout.value || !props.open || opportunityOpeningId.value || saving.value || uploading.value) return;
  const request = ++opportunityOpenSerial;
  opportunityReturnFocus = document.activeElement;
  opportunityOpeningId.value = opportunity.id;
  opportunityOpenError.value = null;
  try {
    const [{ default: component }, permission] = await Promise.all([
      import('./CrmOpportunityFunnel_web.vue'),
      import('./crm-api_web.js').then(api => api.loadCurrentCrmPermission()),
    ]);
    if (request !== opportunityOpenSerial || !props.open) return;
    opportunityDetail.value = { component, permission, id: opportunity.id, customerId };
  } catch (error) {
    if (request !== opportunityOpenSerial) return;
    opportunityOpeningId.value = '';
    opportunityOpenError.value = { id: opportunity.id, message: error?.message || '商机详情加载失败，请重试' };
  }
}
function relatedOpportunityOpenChanged(open) {
  opportunityOpeningId.value = '';
  if (open) return;
  const customerId = opportunityDetail.value?.customerId;
  opportunityDetail.value = null;
  if (customerId) refreshCustomerOpportunities(customerId, completenessSerial, true);
}
function relatedOpportunityOpenFailed(message) {
  opportunityOpenError.value = { id: opportunityDetail.value?.id, message };
  opportunityOpeningId.value = '';
  opportunityDetail.value = null;
}
onBeforeUnmount(() => { opportunityOpenSerial += 1; });
async function refreshCustomerHistoricalVisits(customerId, request = historicalVisitsSerial) {
  if (!customerId || request !== historicalVisitsSerial) return;
  const previous = customerHistoricalVisits.value[customerId];
  customerHistoricalVisits.value = {
    ...customerHistoricalVisits.value,
    [customerId]: { count: previous?.count, loading: true },
  };
  try {
    const data = await loadVisitStats({ customerId });
    if (request !== historicalVisitsSerial) return;
    customerHistoricalVisits.value = {
      ...customerHistoricalVisits.value,
      [customerId]: { count: customerVisitDays(data.items || []).length, items: data.items || [], loading: false },
    };
  } catch (error) {
    if (request === historicalVisitsSerial) {
      customerHistoricalVisits.value = {
        ...customerHistoricalVisits.value,
        [customerId]: { count: previous?.count, loading: false, error: error?.message || '历史拜访读取失败' },
      };
    }
  }
}
function customerHistoricalVisitCount(item) {
  const customerId = text(item?.customerId);
  const record = customerId ? customerHistoricalVisits.value[customerId] : null;
  return Number.isFinite(record?.count) ? record.count : Math.max(0, Number.parseInt(item?.historicalVisitCount, 10) || 0);
}
function openCustomerVisitHistory(item) {
  if (saving.value || uploading.value || !text(item?.customerId)) return;
  visitHistoryCustomer.value = { id: text(item.customerId), name: text(item.customerName) };
}
function updateCustomerVisitCount({ customerId, count }) {
  customerHistoricalVisits.value = { ...customerHistoricalVisits.value, [customerId]: { ...customerHistoricalVisits.value[customerId], count, loading: false } };
  void refreshCustomerHistoricalVisits(customerId);
  void refreshCustomerCompletion(customerId);
}
watch(() => [props.open && desktopLayout.value, props.employeeUserId, props.workDate, ...new Set(registrationItems.value.map(item => item.customerId).filter(Boolean))].join('|'), async () => {
  const request = ++completenessSerial;
  const historicalRequest = ++historicalVisitsSerial;
  customerCompleteness.value = {};
  customerRecords.value = {};
  customerOpportunities.value = {};
  customerHistoricalVisits.value = {};
  customerCompletionProgress.value = {};
  completionRequests.clear(); completenessRequests.clear();
  if (!props.open || !desktopLayout.value) return;
  const queue = [...new Set(registrationItems.value.map(item => item.customerId).filter(Boolean))];
  await Promise.all(Array.from({ length: Math.min(3, queue.length) }, async () => {
    while (queue.length && request === completenessSerial && historicalRequest === historicalVisitsSerial) {
      const customerId = queue.shift();
      await Promise.all([
        refreshCustomerCompleteness(customerId, request),
        refreshCustomerHistoricalVisits(customerId, historicalRequest),
        refreshCustomerCompletion(customerId, request),
        refreshCustomerOpportunities(customerId, request),
        customerContactStates[customerId] ? Promise.resolve() : loadKnownContacts({ customerId }),
      ]);
    }
  }));
}, { immediate: true });
onBeforeUnmount(() => { completenessSerial += 1; historicalVisitsSerial += 1; });
function updateCustomerCompleteness(value) {
  if (value?.customerId) {
    completenessRequests.set(value.customerId, (completenessRequests.get(value.customerId) || 0) + 1);
    customerCompleteness.value[value.customerId] = value;
    void refreshCustomerCompletion(value.customerId);
  }
}
const canDelete = computed(() => !desktopLayout.value && Boolean(exists.value && draft.value?.canDelete));
const summaryEditable = computed(() => canEdit.value && editingSummary.value);
function visitEditable(item) {
  return canEdit.value && (desktopLayout.value || editingVisitIds.value.has(item?.id)) && !saving.value && !uploading.value;
}
const reportSelectedIds = computed(() => (draft.value?.reportTargets || []).map(target => target.userId));
const protectedReportTargets = computed(() => desktopLayout.value
  ? (draft.value?.reportTargets || []).filter(target => target.readAt || text(target.reply)) : []);
const protectedReportIds = computed(() => protectedReportTargets.value.map(target => target.userId));
const protectedReportHint = computed(() => protectedReportTargets.value.length
  ? `${protectedReportTargets.value.map(target => target.userName).join('、')}已读或已回复，不能取消上报或移除，处理记录将保留。` : '');
const employeeSelectOptions = computed(() => {
  const byId = new Map();
  const candidateIds = new Set();
  reportCandidatePeople.value.forEach(item => {
    const userId = text(item?.userId || item?.id || item?.value);
    if (!userId || userId === text(props.employeeUserId)) return;
    candidateIds.add(userId);
    const name = text(item?.userName || item?.name || item?.label || userId);
    byId.set(userId, {
      value: userId,
      label: name,
      searchText: [name, item?.rawName, userId, item?.group].filter(Boolean).join(' '),
    });
  });
  (draft.value?.reportTargets || []).forEach(item => {
    const userId = text(item?.userId || item?.id || item?.value);
    if (!userId || userId === text(props.employeeUserId) || byId.has(userId)) return;
    const name = text(item?.userName || item?.name || item?.label || userId);
    byId.set(userId, {
      value: userId,
      label: name,
      searchText: [name, userId].join(' '),
      disabled: !candidateIds.has(userId),
    });
  });
  return [...byId.values()].sort((left, right) => left.label.localeCompare(right.label, 'zh-Hans-CN'));
});
const attachmentHint = computed(() => {
  if (!canEdit.value) return '当前日志附件只读';
  if (desktopLayout.value) return '仅支持图片附件，可一次上传多张';
  if (!exists.value && !desktopLayout.value) return '先保存日志后即可上传附件';
  return '支持一次上传多个文件';
});
const generalAttachments = computed(() => (draft.value?.attachments || []).filter(attachment => (
  !attachment.slotKey && (!attachment.section || attachment.section === 'other')
)));
const attachmentDeleteTarget = computed(() => draft.value?.attachments?.find(attachment => attachment.id === attachmentDeleteId.value) || null);
const attachmentDeleteMessage = computed(() => attachmentDeleteTarget.value
  ? `确认删除「${attachmentDeleteTarget.value.name || '图片附件'}」？删除后无法恢复。`
  : '确认删除此图片附件？删除后无法恢复。');

function reportUserName(userId) {
  return employeeSelectOptions.value.find(item => item.value === text(userId))?.label || text(userId) || '-';
}

function reportTargetsFor(userIds = []) {
  const existingById = new Map(draft.value.reportTargets.map(target => [target.userId, target]));
  const candidateIds = new Set(reportCandidatePeople.value.map(item => text(item?.userId || item?.id || item?.value)).filter(Boolean));
  return [...new Set([...userIds, ...protectedReportIds.value])].filter(userId => {
    const id = text(userId);
    return candidateIds.has(id) || existingById.has(id);
  }).map(userId => {
    const id = text(userId);
    return existingById.get(id) || normalizeReportTarget({ userId: id, userName: reportUserName(id) });
  }).filter(target => target.userId);
}

function updateReportTargets(userIds = []) {
  if (!draft.value || !canEdit.value) return;
  draft.value.reportTargets = reportTargetsFor(userIds);
}

function openSubmitDialog() {
  if (submitDialogOpen.value) return;
  pendingReportIds.value = [...reportSelectedIds.value];
  submitError.value = '';
  submitReturnFocus = document.activeElement;
  submitDialogOpen.value = true;
  nextTick(() => focusDialog(submitDialogRef.value, submitDialogRef.value));
}

function closeSubmitDialog() {
  if (saving.value || uploading.value) return;
  submitDialogOpen.value = false;
  pendingReportIds.value = [];
  submitError.value = '';
  const trigger = submitReturnFocus;
  submitReturnFocus = null;
  nextTick(() => {
    if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    else focusDialog(drawerRef.value, closeButtonRef.value);
  });
}

async function confirmSubmit() {
  if (saving.value || uploading.value) return;
  submitError.value = '';
  if (await saveWholeLog(true, pendingReportIds.value)) closeSubmitDialog();
  else submitError.value = errorMessage.value || '工作日志未提交，请检查后重试';
}

function updateDailyNotes(value) {
  if (!canEdit.value || saving.value || uploading.value) return;
  draft.value.otherText = sanitizeRichHtml(value.includes('<') ? value : `<p>${value}</p>`);
  if (worklogPlainText(draft.value.otherText)) {
    if (errorMessage.value === dailyNotesError.value) errorMessage.value = '';
    dailyNotesError.value = '';
  }
}

function validateSummary() {
  if (!desktopLayout.value) return true;
  dailyNotesError.value = worklogPlainText(draft.value.otherText) ? '' : '请填写当日小记';
  if (dailyNotesError.value) {
    errorMessage.value = dailyNotesError.value;
    nextTick(() => {
      const editor = document.getElementById('worklog-daily-notes');
      editor?.focus({ preventScroll: true });
      editor?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    });
    return false;
  }
  return true;
}

function mergeCustomerCandidates(items = []) {
  const byId = new Map();
  [...customerCandidates.value, ...(Array.isArray(items) ? items : [])].map(normalizeCustomerOption).forEach(item => {
    if (item.customerId && item.name) byId.set(item.customerId, item);
  });
  customerCandidates.value = [...byId.values()];
}

function customerOptionPool() {
  const byId = new Map();
  [...customerCandidates.value, ...customerSearchItems.value].map(normalizeCustomerOption).forEach(item => {
    if (item.customerId && item.name) byId.set(item.customerId, item);
  });
  return [...byId.values()];
}

function customerOptionsFor(item) {
  const keyword = text(item?.customerName).toLocaleLowerCase('zh-CN');
  const options = customerOptionPool().filter(option => (
    !keyword
    || [option.name, option.label, option.owner, option.province, option.city]
      .some(value => text(value).toLocaleLowerCase('zh-CN').includes(keyword))
  ));
  return options.slice(0, 50);
}

function exactCustomerMatch(value) {
  const normalized = text(value).toLocaleLowerCase('zh-CN');
  if (!normalized) return null;
  return customerOptionPool().find(option => [option.name, option.label]
    .some(name => text(name).toLocaleLowerCase('zh-CN') === normalized)) || null;
}

function setNewCustomerState(item) {
  const hasName = Boolean(text(item?.customerName));
  item.customerId = '';
  item.isNewCustomer = hasName;
  item.newCustomerDueDate = hasName ? addWorkingDays(props.workDate, 7) : '';
  item.historicalVisitCount = 0;
  item.fieldHistory = {};
  item.originalCustomerName = '';
}

function applyCustomerSelection(item, value) {
  const customer = normalizeCustomerOption(value);
  if (!customer.customerId || !customer.name) return;
  const changedCustomer = text(item.customerId) !== customer.customerId;
  item.customerId = customer.customerId;
  item.customerName = customer.name;
  item.originalCustomerName = customer.name;
  item.isNewCustomer = false;
  item.newCustomerDueDate = '';
  if (!item.objectType && OBJECT_TYPE_OPTIONS.includes(customer.categoryLevel1)) {
    item.objectType = customer.categoryLevel1;
  }
  if (changedCustomer) {
    item.historicalVisitCount = 0;
    item.fieldHistory = {};
    if (desktopLayout.value) {
      item.entryDetails.city = [customer.province, customer.city].filter(Boolean).join('');
      item.entryDetails.contacts = [];
      loadKnownContacts(item);
    }
  }
  closeCustomerPicker();
}

function selectNewCustomer(item) {
  setNewCustomerState(item);
  closeCustomerPicker();
}

function applyCustomerInput(item, event) {
  item.customerName = event?.target?.value ?? '';
  customerNameErrors.value = { ...customerNameErrors.value, [item.id]: '' };
  // An existing visit keeps its customer identity while its name is corrected.
  // Choosing a different/new customer is an explicit picker action.
  if (item.customerId) {
    if (customerPickerVisitId.value === item.id) scheduleCustomerSearch(item);
    return;
  }
  const matched = exactCustomerMatch(item.customerName);
  if (matched) applyCustomerSelection(item, matched);
  else setNewCustomerState(item);
  if (customerPickerVisitId.value === item.id) scheduleCustomerSearch(item);
}

async function runCustomerSearch(item) {
  if (!canEdit.value || !item || customerPickerVisitId.value !== item.id) return;
  const requestSerial = ++customerSearchSerial;
  const query = text(item.customerName);
  customerSearchLoading.value = true;
  customerSearchError.value = '';
  try {
    const data = await searchVisitCustomers(query, { limit: 50 });
    if (requestSerial !== customerSearchSerial || customerPickerVisitId.value !== item.id || query !== text(item.customerName)) return;
    customerSearchItems.value = Array.isArray(data.items) ? data.items.map(normalizeCustomerOption) : [];
    customerSearchHasMore.value = Boolean(data.hasMore);
    mergeCustomerCandidates(customerSearchItems.value);
  } catch (error) {
    if (requestSerial !== customerSearchSerial) return;
    customerSearchItems.value = [];
    customerSearchHasMore.value = false;
    customerSearchError.value = error?.message || '客户搜索失败';
  } finally {
    if (requestSerial === customerSearchSerial) customerSearchLoading.value = false;
  }
}

function scheduleCustomerSearch(item, immediate = false) {
  if (customerSearchTimer) window.clearTimeout(customerSearchTimer);
  customerSearchTimer = window.setTimeout(() => {
    customerSearchTimer = null;
    void runCustomerSearch(item);
  }, immediate ? 0 : 220);
}

function openCustomerPicker(item) {
  if (!visitEditable(item)) return;
  customerPickerVisitId.value = item.id;
  customerPickerActiveIndex.value = 0;
  customerSearchItems.value = [];
  scheduleCustomerSearch(item, true);
}

function closeCustomerPicker() {
  customerSearchError.value = '';
  customerPickerVisitId.value = '';
  customerPickerActiveIndex.value = 0;
  customerSearchItems.value = [];
  customerSearchHasMore.value = false;
  customerSearchLoading.value = false;
  customerSearchSerial += 1;
  if (customerSearchTimer) window.clearTimeout(customerSearchTimer);
  customerSearchTimer = null;
}

function handleCustomerPickerKeydown(item, event) {
  const options = customerOptionsFor(item);
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    if (customerPickerVisitId.value !== item.id) openCustomerPicker(item);
    const offset = event.key === 'ArrowDown' ? 1 : -1;
    customerPickerActiveIndex.value = options.length
      ? (customerPickerActiveIndex.value + offset + options.length) % options.length
      : 0;
    return;
  }
  if (event.key === 'Enter' && customerPickerVisitId.value === item.id) {
    event.preventDefault();
    const selected = options[customerPickerActiveIndex.value];
    if (selected) applyCustomerSelection(item, selected);
    else closeCustomerPicker();
    return;
  }
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    closeCustomerPicker();
  }
}

function historyRecords(item, key, label) {
  if (key === 'visitHistory') return (item.visitHistory || []).map(row => ({
    date: `${row.date || ''} · ${row.employeeName || ''}`, source: row.sourceLabel || '历史拜访',
    lines: row.lines || [],
  }));
  const aliases = {
    dealerOrg: ['dealerOrg', 'people'],
    currentYearProjects: ['currentYearProjects', 'projects'],
    historicalRelatedProjects: ['historicalRelatedProjects'],
    dealerUserRelations: ['dealerUserRelations', 'dealerUsers'],
    cooperationProducts: ['cooperationProducts', 'products'],
  };
  const keys = aliases[key] || [key];
  const records = keys.flatMap(historyKey => (
    Array.isArray(item?.fieldHistory?.[historyKey]) ? item.fieldHistory[historyKey] : []
  ));
  return records.map(record => ({
    date: text(record.date),
    source: text(record.source || record.sourceLabel || record.sourceType) || '历史记录',
    lines: record.lines?.length
      ? record.lines.map(line => ({
        label: text(line?.label),
        value: historyValueText(key, line?.value),
      }))
      : [{ label, value: historyValueText(key, record.value) }],
  })).filter(record => record.lines.some(line => text(line?.label) || text(line?.value)));
}

function historyValueText(key, value) {
  if (value === undefined || value === null || value === '') return '';
  if (!Array.isArray(value) && typeof value !== 'object') return String(value).trim();
  if (key === 'dealerOrg') {
    const organization = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
    const manager = normalizeOrgPerson(organization.manager);
    const lines = [];
    if (manager.name || manager.phone || manager.tag) {
      lines.push(['总经理', manager.name, manager.phone, manager.tag].filter(Boolean).join('｜'));
    }
    (Array.isArray(organization.departments) ? organization.departments : []).forEach(department => {
      const leader = normalizeOrgPerson(department?.leader);
      if (leader.name || leader.phone || leader.tag) {
        lines.push([text(department?.name), '负责人', leader.name, leader.phone, leader.tag].filter(Boolean).join('｜'));
      }
      (Array.isArray(department?.employees) ? department.employees : []).forEach(employee => {
        const person = normalizeOrgPerson(employee);
        if (person.name || person.phone || person.tag) {
          lines.push([text(department?.name), person.name, person.phone, person.tag].filter(Boolean).join('｜'));
        }
      });
    });
    return lines.join('\n') || text(organization.legacyNote);
  }
  if (key === 'currentYearProjects' || key === 'historicalRelatedProjects') {
    return (Array.isArray(value) ? value : []).map((project, index) => {
      const normalized = normalizeProject(project);
      const details = PROJECT_FIELDS.map(field => (
        text(normalized[field.key]) ? `${field.label}：${text(normalized[field.key])}` : ''
      )).filter(Boolean);
      return details.length ? `项目${index + 1}｜${details.join('｜')}` : '';
    }).filter(Boolean).join('\n');
  }
  if (key === 'dealerUserRelations') {
    const fields = [
      ['userName', '用户'],
      ['relationshipStrength', '关系强度'],
      ['relationshipType', '关系类型'],
      ['maintainer', '维护人'],
      ['ourEntryLevel', '我方进入程度'],
      ['relationshipRisk', '关系风险'],
      ['note', '备注'],
    ];
    return (Array.isArray(value) ? value : []).map((relation, index) => {
      const normalized = normalizeDealerUserRelation(relation);
      const details = fields.map(([field, fieldLabel]) => (
        text(normalized[field]) ? `${fieldLabel}：${text(normalized[field])}` : ''
      )).filter(Boolean);
      return details.length ? `关系${index + 1}｜${details.join('｜')}` : '';
    }).filter(Boolean).join('\n');
  }
  if (key === 'cooperationProducts') {
    const statuses = { can: '可合作', cannot: '不可合作', unknown: '未确定' };
    return (Array.isArray(value) ? value : []).map(product => [
      text(product?.name),
      statuses[text(product?.status)] || text(product?.status),
      text(product?.localCompetitor) ? `本地竞品：${text(product.localCompetitor)}` : '',
      text(product?.reason) ? `原因：${text(product.reason)}` : '',
    ].filter(Boolean).join('｜')).filter(Boolean).join('\n');
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function historyCount(item, key, label = '') {
  return historyRecords(item, key, label).length;
}

function openVisitPageHistory(item, event) {
  fieldHistoryReturnFocus = event?.currentTarget instanceof HTMLElement ? event.currentTarget : null;
  const labels = {
    people: '联系人记录', objectRecord: '拜访对象记录', discoveries: '商机发现记录', problems: '问题风险',
    nextActions: '下一步动作', dealerOrg: '经销商组织架构', currentYearProjects: '本年项目',
    historicalRelatedProjects: '历史项目', dealerUserRelations: '经销商用户关系', cooperationProducts: '合作产品',
    purpose: '拜访目的', result: '实际结果', otherContent: '补充内容',
  };
  const aliases = { people: 'dealerOrg' };
  const histories = item?.fieldHistory || {};
  const records = Object.keys(histories)
    .filter(key => Array.isArray(histories[key]))
    .filter(key => !aliases[key] || !Array.isArray(histories[aliases[key]]))
    .flatMap(key => historyRecords(item, key, labels[key] || key));
  records.push(...historyRecords(item, 'visitHistory', '历史拜访'));
  records.sort((left, right) => text(right.date).localeCompare(text(left.date)));
  fieldHistoryDialog.value = {
    label: '全部',
    customerName: text(item?.customerName),
    records,
  };
  nextTick(() => fieldHistoryCloseButtonRef.value?.focus?.({ preventScroll: true }));
}

function openFieldHistory(item, key, label, event) {
  fieldHistoryReturnFocus = event?.currentTarget instanceof HTMLElement ? event.currentTarget : null;
  fieldHistoryDialog.value = {
    label,
    customerName: text(item?.customerName),
    records: historyRecords(item, key, label),
  };
  nextTick(() => fieldHistoryCloseButtonRef.value?.focus?.({ preventScroll: true }));
}

function missingGainTypes(item) {
  return [...new Set((item?.entryDetails?.gains || [])
    .filter(gain => !gainContentText(gain))
    .map(gain => text(gain.type))
    .filter(Boolean))];
}

function setGainContentErrors(item, missing) {
  const next = { ...gainContentErrors.value };
  if (missing.length) next[item.id] = missing;
  else delete next[item.id];
  gainContentErrors.value = next;
}

function clearGainContentError(item, type) {
  setGainContentErrors(item, (gainContentErrors.value[item.id] || []).filter(value => value !== type));
}

function setVisitFieldErrors(item, errors) {
  const next = { ...visitFieldErrors.value };
  if (Object.keys(errors).length) next[item.id] = errors;
  else delete next[item.id];
  visitFieldErrors.value = next;
}

function clearVisitFieldError(item, field) {
  const current = { ...(visitFieldErrors.value[item.id] || {}) };
  const hadItemErrors = Object.keys(current).length > 0;
  delete current[field];
  if (hadItemErrors) {
    const remaining = missingVisitFields(item);
    setVisitFieldErrors(item, remaining);
  }

  if (!/拜访目的必填|请至少选择一位本次拜访客户联系人|补充内容必填|问题记录必填|实际结果必填|下一步动作必填/.test(errorMessage.value)) return;
  const firstMissing = registrationItems.value
    .map(row => ({ item: row, errors: missingVisitFields(row) }))
    .find(row => Object.keys(row.errors).length);
  if (!firstMissing) {
    errorMessage.value = '';
    return;
  }
  const summary = Object.values(firstMissing.errors).join('；');
  errorMessage.value = errorMessage.value.includes('：')
    ? `${text(firstMissing.item.customerName) || '该客户'}：${summary}`
    : summary;
}

function missingVisitFields(item) {
  const errors = {};
  if (!text(item?.purpose)) errors.purpose = '拜访目的必填';
  const attendees = Array.isArray(item?.entryDetails?.contacts) ? item.entryDetails.contacts : [];
  if (!attendees.some(person => text(person?.name))) errors.attendees = '请至少选择一位本次拜访客户联系人';
  for (const field of VISIT_SUMMARY_FIELDS) {
    if (!text(visitSummaryValue(item, field.key))) errors[field.key] = `${field.label}必填`;
  }
  return errors;
}

// Read the saved snapshot, not the live form or whole-log submission status.
// Contact maintenance and image uploads may persist an incomplete draft.
const savedActivityItems = computed(() => {
  const saved = JSON.parse(snapshot.value || '{}');
  return new Map([...saved.visitItems || [], ...saved.onlineItems || []].map(item => [item.id, item]));
});

function registrationSummary(item) {
  const saved = savedActivityItems.value.get(item.id);
  if (!saved) return [];
  const entry = saved.entryDetails || {};
  const gains = entry.gains || [];
  const rows = [
    { key: 'purpose', label: '拜访目的', value: text(saved.purpose) },
    { key: 'contacts', label: '本次拜访客户联系人', value: (entry.contacts || []).map(person => {
      const name = text(person.name);
      if (!name) return '';
      const position = text(person.position);
      const phone = text(person.phone);
      const wechat = text(person.wechat);
      const channels = [phone && `手机${phone}`, wechat && `微信${wechat}`].filter(Boolean).join('/');
      return `${name}${position ? `（${position}）` : ''}${channels ? `（${channels}）` : ''}`;
    }).filter(Boolean).join('\n') },
    ...[...new Set(gains.map(gain => text(gain.type)).filter(Boolean))].map(type => ({
      key: `gain-${type}`, label: type, value: gains.filter(gain => text(gain.type) === type).map(gainContentText).filter(Boolean).join('\n'),
    })),
    ...VISIT_SUMMARY_FIELDS.map(field => ({ key: field.key, label: field.label, value: text(visitSummaryValue(saved, field.key)) })),
  ];
  return rows.some(row => row.value) ? rows : [];
}

function registrationAttachments(item) {
  const ids = new Set([item.id, ...(item.relatedDetailIds || [])]);
  return (draft.value?.attachments || []).filter(file => !file.slotKey && ids.has(file.visitDetailId));
}

function validateVisitFields(item) {
  const errors = missingVisitFields(item);
  setVisitFieldErrors(item, errors);
  if (!Object.keys(errors).length) return true;
  errorMessage.value = Object.values(errors).join('；');
  successMessage.value = '';
  focusRegistration(item, Object.keys(errors)[0]);
  return false;
}

function validateAllVisitFields() {
  const nextErrors = {};
  let firstMissing = null;
  for (const item of validationItems.value) {
    const errors = missingVisitFields(item);
    if (!Object.keys(errors).length) continue;
    nextErrors[item.id] = errors;
    firstMissing ||= item;
  }
  visitFieldErrors.value = nextErrors;
  if (!firstMissing) return true;
  const errors = nextErrors[firstMissing.id];
  const customerName = text(firstMissing.customerName) || '该客户';
  errorMessage.value = `${customerName}：${Object.values(errors).join('；')}`;
  successMessage.value = '';
  focusRegistration(firstMissing, Object.keys(errors)[0]);
  return false;
}

function validateGainContent(item) {
  const selected = new Set((item?.entryDetails?.gains || []).map(gain => text(gain.type)).filter(type => GAIN_TYPES.includes(type)));
  const missing = missingGainTypes(item);
  const typeMissing = selected.size === 0;
  setGainContentErrors(item, [...(typeMissing ? ['__type__'] : []), ...missing]);
  if (!typeMissing && !missing.length) return true;
  errorMessage.value = typeMissing ? '请选择收获类型' : `请填写收获内容：${missing.join('、')}`;
  successMessage.value = '';
  focusRegistration(item, 'gain-types');
  return false;
}

function validateAllGainContent() {
  const errors = {};
  let typeMissing = false;
  for (const item of validationItems.value) {
    const selected = new Set((item?.entryDetails?.gains || []).map(gain => text(gain.type)).filter(type => GAIN_TYPES.includes(type)));
    const missing = missingGainTypes(item);
    if (!selected.size) typeMissing = true;
    if (missing.length || !selected.size) errors[item.id] = [...(!selected.size ? ['__type__'] : []), ...missing];
  }
  gainContentErrors.value = errors;
  if (!Object.keys(errors).length) return true;
  const missing = [...new Set(Object.values(errors).flat())];
  errorMessage.value = typeMissing ? '请选择收获类型' : `请填写收获内容：${missing.join('、')}`;
  successMessage.value = '';
  const firstMissing = validationItems.value.find(item => errors[item.id]);
  if (firstMissing) focusRegistration(firstMissing, 'gain-types');
  return false;
}

function closeFieldHistory() {
  const returnFocus = fieldHistoryReturnFocus;
  fieldHistoryDialog.value = null;
  fieldHistoryReturnFocus = null;
  nextTick(() => {
    if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
  });
}

function addVisitItem() {
  if (!draft.value || !canEdit.value || desktopLayout.value) return;
  const item = normalizeVisitItem({}, draft.value.visitItems.length);
  item.detailOpen = true;
  draft.value.visitItems.push(item);
  editingVisitIds.value = new Set([...editingVisitIds.value, item.id]);
  if (desktopLayout.value) openVisit(item);
}

async function removeVisitItem(index) {
  if (!draft.value || !canEdit.value || saving.value) return;
  const item = draft.value.visitItems[index];
  if (!item) return;
  if (item.id.startsWith('worklog-detail-')) {
    if (deletingVisitId.value !== item.id) {
      deletingVisitId.value = item.id;
      return;
    }
    saving.value = true;
    errorMessage.value = '';
    try {
      const data = await saveWorkLog(props.employeeUserId, props.workDate, {
        revision: revision.value, saveSection: 'deleteVisit', detailId: item.id,
      });
      revision.value = text(data.revision);
      draft.value.visitItems.splice(index, 1);
      const saved = JSON.parse(snapshot.value);
      saved.visitItems = saved.visitItems.filter(row => row.id !== item.id).map((row, position) => ({ ...row, sortOrder: position }));
      snapshot.value = JSON.stringify(saved);
      draft.value.updatedAt = text(data.item?.updatedAt);
      draft.value.submitted = Boolean(data.item?.submitted);
      draft.value.submittedAt = text(data.item?.submittedAt);
      successMessage.value = '拜访对象已删除';
      emit('saved', { employeeUserId: props.employeeUserId, workDate: props.workDate, item: data.item });
    } catch (error) {
      errorMessage.value = error?.status === 409 ? '日志已被更新，请重新加载后再删除' : error?.message || '删除失败';
    } finally {
      deletingVisitId.value = '';
      saving.value = false;
    }
    return;
  }
  editingVisitIds.value.delete(item.id);
  draft.value.visitItems.splice(index, 1);
}

function addDimension(item) {
  if (!canEdit.value) return;
  item.customDimensions.push({ id: newClientId('dimension'), name: '', value: '', rating: '' });
}

function removeDimension(item, index) {
  if (!canEdit.value) return;
  item.customDimensions.splice(index, 1);
}

function addOrgEmployee(department) {
  if (!canEdit.value) return;
  department.employees.push(normalizeOrgPerson());
}

function removeOrgEmployee(department, index) {
  if (!canEdit.value) return;
  department.employees.splice(index, 1);
}

function addProject(item, key) {
  if (!canEdit.value) return;
  const defaultYear = key === 'currentYearProjects' ? text(props.workDate).slice(0, 4) : '';
  item[key].push(normalizeProject({}, defaultYear));
}

function removeProject(item, key, index) {
  if (!canEdit.value) return;
  item[key].splice(index, 1);
}

function addDealerUserRelation(item) {
  if (!canEdit.value) return;
  item.dealerUserRelations.push(normalizeDealerUserRelation());
}

function removeDealerUserRelation(item, index) {
  if (!canEdit.value) return;
  item.dealerUserRelations.splice(index, 1);
}

function attachmentsForProduct(item, product) {
  const itemId = text(item?.id);
  const slotKey = text(product?.slotKey);
  return (draft.value?.attachments || []).filter(attachment => (
    text(attachment.slotKey) === slotKey
    && (!attachment.visitDetailId || text(attachment.visitDetailId) === itemId || (desktopLayout.value && item.relatedDetailIds?.includes(attachment.visitDetailId)))
  ));
}

function mergeAttachments(items = []) {
  if (!draft.value) return;
  const byId = new Map(draft.value.attachments.map(item => [item.id, item]));
  (Array.isArray(items) ? items : []).map(normalizeAttachment).forEach(item => {
    if (item.id) byId.set(item.id, item);
  });
  draft.value.attachments = [...byId.values()];
}

function syncAttachmentMutation(data, { deletedAttachmentId = '' } = {}) {
  if (!draft.value) return;
  if (Array.isArray(data?.attachments)) {
    draft.value.attachments = data.attachments.map(normalizeAttachment);
    return;
  }
  if (deletedAttachmentId) {
    const remainingItems = Array.isArray(data?.items) ? data.items : null;
    draft.value.attachments = remainingItems
      ? remainingItems.map(normalizeAttachment)
      : draft.value.attachments.filter(item => item.id !== deletedAttachmentId);
    return;
  }
  mergeAttachments(data?.items?.length ? data.items : data?.item ? [data.item] : []);
}

function chooseProductAttachments(item, product) {
  if (!canEdit.value || !exists.value || uploading.value) return;
  productUploadContext.value = {
    visitDetailId: text(item.id),
    slotKey: text(product.slotKey),
  };
  productFileInputRef.value?.click?.();
}

async function uploadProductAttachments(event) {
  const files = Array.from(event?.target?.files || []);
  if (event?.target) event.target.value = '';
  const context = productUploadContext.value;
  productUploadContext.value = null;
  if (!files.length || !context || !draft.value || !canEdit.value || !exists.value) return;
  if (rejectNonImageUploads(files)) return;
  uploading.value = true;
  uploadingSlotKey.value = context.slotKey;
  errorMessage.value = '';
  successMessage.value = '';
  try {
    const data = await uploadWorkLogAttachments(props.employeeUserId, props.workDate, files, {
      section: 'cooperation_product',
      visitDetailId: context.visitDetailId,
      slotKey: context.slotKey,
      revision: revision.value,
    });
    revision.value = text(data.revision || revision.value);
    syncAttachmentMutation(data);
    draft.value.submitted = false;
    draft.value.submittedAt = '';
    successMessage.value = '产品附件已上传';
    emit('status-change', { employeeUserId: props.employeeUserId, workDate: props.workDate });
  } catch (error) {
    errorMessage.value = error?.message || '产品附件上传失败';
  } finally {
    uploading.value = false;
    uploadingSlotKey.value = '';
  }
}

function rowsHaveBusinessContent(rows, ignoredKeys = new Set()) {
  return (Array.isArray(rows) ? rows : []).some(row => {
    if (!row || typeof row !== 'object') return Boolean(text(row));
    return Object.entries(row).some(([key, value]) => {
      if (ignoredKeys.has(key)) return false;
      if (Array.isArray(value)) return rowsHaveBusinessContent(value, ignoredKeys);
      if (value && typeof value === 'object') return rowsHaveBusinessContent([value], ignoredKeys);
      return Boolean(text(value));
    });
  });
}

function dealerOrgHasBusinessContent(item) {
  const organization = item?.dealerOrg || {};
  return Boolean(
    text(item?.people)
    || text(organization.legacyNote)
    || rowsHaveBusinessContent([organization.manager], new Set(['id']))
    || (Array.isArray(organization.departments) ? organization.departments : []).some(department => (
      rowsHaveBusinessContent([department?.leader], new Set(['id']))
      || rowsHaveBusinessContent(department?.employees, new Set(['id']))
    )),
  );
}

function cooperationProductsHaveBusinessContent(item) {
  if (text(item?.products)) return true;
  return (Array.isArray(item?.cooperationProducts) ? item.cooperationProducts : []).some(product => (
    ['can', 'cannot'].includes(text(product?.status))
    || Boolean(text(product?.localCompetitor) || text(product?.reason) || text(product?.legacyNote))
  ));
}

function isMeaningfulVisit(item) {
  return Boolean(
    [
      item?.customerName,
      item?.objectType,
      item?.place,
      item?.purpose,
      item?.result,
      item?.objectRecord,
      item?.discoveries,
      item?.problems,
      item?.nextActions,
      item?.salesRating,
      item?.ratingReason,
    ].some(value => text(value))
    || dealerOrgHasBusinessContent(item)
    || text(item?.projects)
    || rowsHaveBusinessContent(item?.currentYearProjects, new Set(['id', 'year']))
    || rowsHaveBusinessContent(item?.historicalRelatedProjects, new Set(['id', 'year']))
    || text(item?.dealerUsers)
    || rowsHaveBusinessContent(item?.dealerUserRelations, new Set(['id']))
    || cooperationProductsHaveBusinessContent(item)
    || rowsHaveBusinessContent([item?.ratingScores], new Set())
    || rowsHaveBusinessContent(item?.customDimensions, new Set(['id']))
  );
}

async function markViewerReportsRead() {
  if (!draft.value?.currentViewerUnread) return;
  const targets = draft.value.reportTargets.filter(target => target.currentViewer && target.isUnread && target.userId);
  for (const target of targets) {
    try {
      const data = await markWorkLogReportRead(props.employeeUserId, props.workDate, target.userId, target.revision);
      Object.assign(target, normalizeReportTarget({
        ...target,
        ...(data?.item || data?.reportTarget || {}),
        revision: data?.item?.revision || data?.reportTarget?.revision || data?.revision || target.revision,
        readAt: data?.item?.readAt || data?.reportTarget?.readAt || data?.readAt || new Date().toISOString(),
        isUnread: false,
      }));
    } catch {
      return;
    }
  }
  if (targets.length) {
    draft.value.currentViewerUnread = false;
    emit('status-change', { employeeUserId: props.employeeUserId, workDate: props.workDate, unread: false });
  }
}

async function markOwnerRepliesRead() {
  if (
    !draft.value?.currentOwnerReplyUnread
    || text(props.currentUserId) !== text(props.employeeUserId)
  ) return;
  try {
    const data = await markWorkLogOwnerRepliesRead(props.employeeUserId, props.workDate);
    if (Array.isArray(data?.items)) {
      const existingById = new Map(draft.value.reportTargets.map(target => [target.userId, target]));
      draft.value.reportTargets = data.items.map(item => normalizeReportTarget({
        ...(existingById.get(text(item?.userId || item?.id)) || {}),
        ...item,
      })).filter(target => target.userId);
    }
    draft.value.currentOwnerReplyUnread = Boolean(data?.currentOwnerReplyUnread);
    emit('status-change', {
      employeeUserId: props.employeeUserId,
      workDate: props.workDate,
      currentOwnerReplyUnread: false,
    });
  } catch {
    // Reading a log must remain available even if the explicit read marker fails.
  }
}

async function loadData() {
  const employeeUserId = text(props.employeeUserId);
  const workDate = text(props.workDate);
  if (!props.open || !employeeUserId || !workDate || (recordTabsEnabled.value && !props.logEnabled)) return;
  const requestKey = `${employeeUserId}:${workDate}:${Date.now()}`;
  loadRequestKey = requestKey;
  contactRequestSerial += 1;
  customerContactRequests.clear();
  for (const map of [customerContactStates, knownContacts, contactPermissions, contactRevisions]) {
    Object.keys(map).forEach(key => delete map[key]);
  }
  checkinRequestSerial += 1;
  checkinSources.value = [];
  checkinPhotoFailures.clear();
  checkinLoading.value = false;
  checkinError.value = '';
  loading.value = true;
  submittedEditSnapshot.value = '';
  loadingMessage.value = '正在读取当天拜访与工作日志...';
  errorMessage.value = '';
  successMessage.value = '';
  gainContentErrors.value = {};
  discardConfirmOpen.value = false;
  discardReturnFocus = null;
  deleteConfirmOpen.value = false;
  deleteReturnFocus = null;
  attachmentDeleteId.value = '';
  attachmentDeleteError.value = '';
  closeAttachmentPreview();
  try {
    const data = await loadWorkLog(employeeUserId, workDate);
    if (loadRequestKey !== requestKey) return;
    exists.value = Boolean(data.exists);
    revision.value = text(data.revision);
    reportCandidatePeople.value = Array.isArray(data.people) ? data.people : [];
    customerCandidates.value = (Array.isArray(data.customers) ? data.customers : []).map(normalizeCustomerOption);
    draft.value = normalizeLog(data.item || {}, props.visits, data.history);
    if (desktopLayout.value) void loadCustomerCheckins();
    dailyNotesError.value = '';
    activeVisitId.value = '';
    editingSummary.value = desktopLayout.value && canEdit.value;
    editingVisitIds.value = new Set();
    customerNameErrors.value = {};
    deletingVisitId.value = '';
    if (!desktopLayout.value || props.autoReadReports) await markViewerReportsRead();
    await markOwnerRepliesRead();
    Object.keys(replyDrafts).forEach(key => delete replyDrafts[key]);
    draft.value.reportTargets.forEach(target => {
      replyDrafts[target.userId] = target.reply || '';
    });
    snapshot.value = JSON.stringify(payloadFor());
  } catch (error) {
    if (loadRequestKey !== requestKey) return;
    draft.value = null;
    snapshot.value = '';
    customerCandidates.value = [];
    errorMessage.value = error?.message || '工作日志加载失败';
  } finally {
    if (loadRequestKey === requestKey) {
      loading.value = false;
      loadingMessage.value = '';
      if (logPanelVisible.value && !externallySuspended.value) {
        nextTick(() => closeButtonRef.value?.focus?.({ preventScroll: true }));
      }
    }
  }
}

async function loadCustomerCheckins(options = {}) {
  if (!desktopLayout.value || !props.open || !draft.value || checkinLoading.value) return;
  const items = draft.value.visitItems.filter(item => item.sourceVisitIds?.length);
  if (options.force !== true && !items.some(item => (item.checkins || []).length < item.sourceVisitIds.length
    || item.checkins.some(row => !row.photos.some(customerCheckinPhotoUrl)))) return;
  const request = ++checkinRequestSerial;
  const employeeUserId = text(props.employeeUserId), workDate = text(props.workDate);
  const [year, month, day] = workDate.split('-');
  const isCurrent = () => request === checkinRequestSerial && props.open
    && text(props.employeeUserId) === employeeUserId && text(props.workDate) === workDate;
  checkinLoading.value = true;
  checkinError.value = '';
  try {
    let page = 1;
    const sources = [];
    let total = 0;
    do {
      const data = await loadVisits({ visitorUserId: employeeUserId, year, month, day, page, pageSize: 200, includeMeta: 0 });
      if (!isCurrent()) return;
      const rows = data.items || data.visits || [];
      sources.push(...rows);
      total = Number(data.total || 0);
      if (!rows.length) break;
      page += 1;
    } while (sources.length < total);
    checkinSources.value = sources;
    const enriched = attachCustomerCheckins(draft.value.visitItems, [...props.visits, ...sources]);
    enriched.forEach((item, index) => { draft.value.visitItems[index].checkins = item.checkins; });
  } catch (error) {
    if (isCurrent()) checkinError.value = error?.message || '打卡照片读取失败';
  } finally {
    if (isCurrent()) checkinLoading.value = false;
  }
}

function cancelSummaryEdit() {
  const saved = JSON.parse(snapshot.value || '{}');
  draft.value.city = saved.city || '';
  draft.value.companions = saved.companions || '';
  draft.value.otherText = desktopLayout.value ? saved.otherText || '' : worklogPlainText(saved.otherText);
  if (!desktopLayout.value) draft.value.originalOtherText = saved.otherText || '';
  if (desktopLayout.value) draft.value.attendanceExplanation = saved.attendanceExplanation || '';
  if (!desktopLayout.value) draft.value.onlineItems = structuredClone(saved.onlineItems || []);
  const currentTargets = new Map(draft.value.reportTargets.map(target => [target.userId, target]));
  draft.value.reportTargets = (saved.reportTargets || []).map(target => normalizeReportTarget({
    ...currentTargets.get(target.userId), ...target,
  }));
  editingSummary.value = false;
}

function cancelVisitEdit(item) {
  const key = activityCollection(item);
  const saved = JSON.parse(snapshot.value || '{}')[key]?.find(row => row.id === item.id);
  if (saved) {
    const restored = normalizeVisitItem({ ...saved, detailOpen: item.detailOpen,
      ...(desktopLayout.value ? { checkins: item.checkins, checkinInfo: item.checkinInfo } : {}),
    }, 0);
    Object.assign(item, { ...restored, fieldHistory: item.fieldHistory });
  } else {
    draft.value[key] = draft.value[key].filter(row => row !== item);
  }
  customerNameErrors.value = { ...customerNameErrors.value, [item.id]: '' };
  const nextGainErrors = { ...gainContentErrors.value };
  delete nextGainErrors[item.id];
  gainContentErrors.value = nextGainErrors;
  const nextVisitFieldErrors = { ...visitFieldErrors.value };
  delete nextVisitFieldErrors[item.id];
  visitFieldErrors.value = nextVisitFieldErrors;
  editingVisitIds.value.delete(item.id);
  deletingVisitId.value = '';
  closeCustomerPicker();
}

async function saveSection(section, item = null, { skipVisitRequirements = false } = {}) {
  if (!draft.value || !canEdit.value || saving.value) return;
  if (item?.activityType === 'online' && !draft.value.unifiedActivities) { errorMessage.value = ONLINE_PREVIEW_NOTICE; return false; }
  if (section === 'visit') {
    if (!visitEditable(item)) return;
    if (!text(item.customerName)) {
      customerNameErrors.value = { ...customerNameErrors.value, [item.id]: '客户名称为必填项' };
      return;
    }
    if (desktopLayout.value && !skipVisitRequirements && !validateVisitFields(item)) return;
    if (desktopLayout.value && !skipVisitRequirements && !validateGainContent(item)) return;
  } else if (!summaryEditable.value || !validateSummary()) return;
  saving.value = true;
  errorMessage.value = '';
  successMessage.value = '';
  try {
    const localId = item?.id;
    const key = activityCollection(item);
    const index = section === 'visit' ? draft.value[key].findIndex(row => row.id === localId) : -1;
    const current = payloadFor();
    const data = await saveWorkLog(props.employeeUserId, props.workDate, {
      revision: revision.value,
      saveSection: desktopLayout.value && section === 'visit' ? (draft.value.unifiedActivities ? 'activity' : 'customer') : section,
      ...(section === 'visit'
        ? (desktopLayout.value ? (draft.value.unifiedActivities ? { activityItem: current[key][index] } : { customerItem: current.visitItems[index] }) : { visitItem: current.visitItems[index] })
        : {
          city: current.city,
          companions: current.companions,
          otherText: current.otherText,
          // Desktop activities save through the common registration action.
          // Saving the summary must not commit or mark activity drafts as saved.
          ...(!desktopLayout.value ? { onlineItems: current.onlineItems } : {}),
          reportTargets: current.reportTargets,
          ...(desktopLayout.value ? { attendanceExplanation: current.attendanceExplanation } : {}),
        }),
    });
    exists.value = true;
    revision.value = text(data.revision);
    if (Array.isArray(data.people)) reportCandidatePeople.value = data.people;
    if (Array.isArray(data.customers)) mergeCustomerCandidates(data.customers);
    const saved = JSON.parse(snapshot.value || '{}');
    if (section === 'visit') {
      const serverItem = (desktopLayout.value ? (key === 'onlineItems' ? data.item?.onlineItems : data.item?.customerItems) : data.item?.visitItems)?.find(row => row.id === data.savedDetailId);
      if (!serverItem) throw new Error('拜访已保存，请重新加载核对');
      const enriched = desktopLayout.value && key !== 'onlineItems'
        ? attachCustomerCheckins([{ ...serverItem, checkins: item.checkins }], [...props.visits, ...checkinSources.value])[0] : serverItem;
      const normalized = (key === 'onlineItems' ? normalizeOnlineItem : normalizeVisitItem)({ ...enriched, registrationUiKey: item.registrationUiKey, originalCustomerName: serverItem.customerName, detailOpen: item.detailOpen }, index);
      Object.assign(item, { ...normalized, fieldHistory: item.fieldHistory });
      if (activeVisitId.value === localId) activeVisitId.value = item.id;
      const savedIndex = saved[key].findIndex(row => row.id === localId);
      if (savedIndex >= 0) saved[key][savedIndex] = serializeVisitItem(item, index);
      else saved[key].push(serializeVisitItem(item, index));
      saved[key].sort((a, b) => draft.value[key].findIndex(row => row.id === a.id) - draft.value[key].findIndex(row => row.id === b.id));
      editingVisitIds.value.delete(localId);
      customerNameErrors.value = { ...customerNameErrors.value, [localId]: '' };
      const nextVisitFieldErrors = { ...visitFieldErrors.value };
      delete nextVisitFieldErrors[localId];
      visitFieldErrors.value = nextVisitFieldErrors;
      successMessage.value = desktopLayout.value ? '客户登记信息已保存' : `第${index + 1}条拜访已保存`;
      if (desktopLayout.value && item.customerId) {
        void refreshCustomerCompleteness(item.customerId);
        void refreshCustomerCompletion(item.customerId);
      }
    } else {
      Object.assign(saved, {
        city: current.city,
        companions: current.companions,
        otherText: current.otherText,
        ...(desktopLayout.value ? { attendanceExplanation: current.attendanceExplanation } : {}),
        ...(!desktopLayout.value ? { onlineItems: current.onlineItems } : {}),
        reportTargets: current.reportTargets,
      });
      if (!desktopLayout.value) {
        draft.value.originalOtherText = current.otherText;
        draft.value.otherText = worklogPlainText(current.otherText);
      }
      const byId = new Map((data.item?.reportTargets || []).map(target => [target.userId, target]));
      draft.value.reportTargets = draft.value.reportTargets.map(target => normalizeReportTarget({
        ...target, ...byId.get(target.userId),
      }));
      draft.value.reportTargets.forEach(target => {
        if (!(target.userId in replyDrafts)) replyDrafts[target.userId] = target.reply || '';
      });
      editingSummary.value = false;
      successMessage.value = '公共信息已保存';
    }
    snapshot.value = JSON.stringify(saved);
    draft.value.systemRating = text(data.item?.systemRating);
    draft.value.completeness = Number(data.item?.completeness || 0);
    draft.value.updatedAt = text(data.item?.updatedAt);
    draft.value.submitted = Boolean(data.item?.submitted);
    draft.value.submittedAt = text(data.item?.submittedAt);
    gainContentErrors.value = {};
    emit('saved', {
      employeeUserId: props.employeeUserId,
      workDate: props.workDate,
      item: data.item || draft.value,
    });
    return true;
  } catch (error) {
    errorMessage.value = error?.status === 409
      ? '日志已被更新，请重新加载后再保存'
      : error?.message || '工作日志保存失败';
    return false;
  } finally {
    saving.value = false;
  }
}

async function saveWholeLog(submit = false, reportUserIds = null) {
  if (!draft.value || !canEdit.value || saving.value || uploading.value || commentsRef.value?.busy) return;
  const updatingSubmitted = desktopLayout.value && editingSubmitted.value;
  if (updatingSubmitted && submit) return;
  if (updatingSubmitted && !draft.value.submittedEditSupported) {
    errorMessage.value = '已提交日志的保存接口待统一部署，当前可预览编辑和取消，修改尚未保存';
    return false;
  }
  if (desktopLayout.value && !ensureRegistrationContactsSaved()) return;
  if (desktopLayout.value && !draft.value.unifiedActivities && JSON.stringify(payloadFor().onlineItems) !== JSON.stringify(JSON.parse(snapshot.value || '{}').onlineItems || [])) { errorMessage.value = ONLINE_PREVIEW_NOTICE; return; }
  if (!validateSummary()) return;
  if (desktopLayout.value && !validateAllVisitFields()) return;
  if (desktopLayout.value && !validateAllGainContent()) return;
  if (desktopLayout.value && submit && reportUserIds === null) {
    openSubmitDialog();
    return;
  }
  saving.value = true;
  errorMessage.value = '';
  successMessage.value = '';
  try {
    const data = await saveWorkLog(props.employeeUserId, props.workDate, {
      ...payloadFor(),
      ...(desktopLayout.value && submit ? { reportTargets: reportTargetsFor(reportUserIds).map(target => ({
        userId: target.userId, ownerOpinion: text(target.ownerOpinion),
      })) } : {}),
      ...(desktopLayout.value && !draft.value.unifiedActivities ? { onlineItems: JSON.parse(JSON.stringify(draft.value.originalOnlineItems)) } : {}),
      ...(desktopLayout.value ? { customerItems: payloadFor().visitItems, visitItems: JSON.parse(JSON.stringify(draft.value.legacyVisitItems)) } : {}),
      revision: revision.value,
      submit,
      ...(updatingSubmitted ? { saveSection: 'submitted' } : {}),
    });
    exists.value = true;
    revision.value = text(data.revision);
    if (Array.isArray(data.people)) reportCandidatePeople.value = data.people;
    if (Array.isArray(data.customers)) mergeCustomerCandidates(data.customers);
    const expandedVisits = new Set(draft.value.visitItems.filter(item => item.detailOpen).map(item => text(item.sourceVisitId || item.id)));
    const previousOnlineItems = draft.value.onlineItems;
    draft.value = normalizeLog(data.item || {}, props.visits);
    if (desktopLayout.value) draft.value.onlineItems.forEach((item, index) => {
      const previous = previousOnlineItems.find(row => row.id === item.id)
        || (previousOnlineItems[index]?.customerId === item.customerId ? previousOnlineItems[index] : null);
      if (previous) item.registrationUiKey = previous.registrationUiKey;
    });
    draft.value.visitItems.forEach(item => {
      item.detailOpen = expandedVisits.has(text(item.sourceVisitId || item.id));
    });
    editingSummary.value = false;
    submittedEditSnapshot.value = '';
    editingVisitIds.value = new Set();
    customerNameErrors.value = {};
    visitFieldErrors.value = {};
    snapshot.value = JSON.stringify(payloadFor());
    successMessage.value = submit ? '工作日志已提交' : (desktopLayout.value || updatingSubmitted) ? '工作日志已保存' : '工作日志草稿已保存';
    emit('saved', { employeeUserId: props.employeeUserId, workDate: props.workDate, item: data.item });
    return true;
  } catch (error) {
    errorMessage.value = error?.status === 409
      ? '日志已被更新，请重新加载后再保存'
      : error?.message || (submit ? '工作日志提交失败' : '工作日志保存失败');
    return false;
  } finally {
    saving.value = false;
  }
}

function requestClose() {
  if (externallySuspended.value) return;
  if (submitDialogOpen.value) { closeSubmitDialog(); return; }
  if (recordTabsEnabled.value && recordTabBusy.value) return;
  if (contactManagerItem.value) { contactManagerRef.value?.requestClose(); return; }
  if (companyRatingRef.value?.busy || commentsRef.value?.busy) return;
  if (saving.value || uploading.value) return;
  if (dirty.value) {
    openDiscardConfirm();
    return;
  }
  closeNow();
}

function requestReturnToComments() {
  if (saving.value || uploading.value || commentsRef.value?.busy || companyRatingRef.value?.busy) return;
  if (dirty.value) openDiscardConfirm(() => emit('return-to-comments'));
  else emit('return-to-comments');
}

function openDiscardConfirm(action = null) {
  discardAction = typeof action === 'function' ? action : null;
  discardReturnFocus = document.activeElement instanceof HTMLElement
    ? document.activeElement
    : null;
  discardConfirmOpen.value = true;
  nextTick(() => focusDialog(discardDialogRef.value, discardContinueButtonRef.value));
}

function cancelDiscardConfirm({ restoreFocus = true } = {}) {
  if (!discardConfirmOpen.value) return;
  const returnFocus = discardReturnFocus;
  discardConfirmOpen.value = false;
  discardReturnFocus = null;
  discardAction = null;
  if (restoreFocus) {
    nextTick(() => {
      if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
      else focusDialog(drawerRef.value, closeButtonRef.value);
    });
  }
}

function confirmDiscard() {
  const action = discardAction;
  discardAction = null;
  discardConfirmOpen.value = false;
  if (action) action();
  else closeNow();
}

function openDeleteConfirm(event) {
  if (!canDelete.value || deleting.value) return;
  deleteReturnFocus = event?.currentTarget instanceof HTMLElement
    ? event.currentTarget
    : document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
  deleteConfirmOpen.value = true;
  nextTick(() => focusDialog(deleteDialogRef.value, deleteCancelButtonRef.value));
}

function cancelDeleteConfirm({ restoreFocus = true } = {}) {
  if (!deleteConfirmOpen.value || deleting.value) return;
  const returnFocus = deleteReturnFocus;
  deleteConfirmOpen.value = false;
  deleteReturnFocus = null;
  if (restoreFocus) {
    nextTick(() => {
      if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
      else focusDialog(drawerRef.value, closeButtonRef.value);
    });
  }
}

function closeNow() {
  submittedEditSnapshot.value = '';
  activeVisitId.value = '';
  loadRequestKey = '';
  closeCustomerPicker();
  fieldHistoryDialog.value = null;
  fieldHistoryReturnFocus = null;
  discardConfirmOpen.value = false;
  discardReturnFocus = null;
  deleteConfirmOpen.value = false;
  deleteReturnFocus = null;
  emit('close');
}

async function confirmDelete() {
  if (!canDelete.value || deleting.value) return;
  deleting.value = true;
  errorMessage.value = '';
  try {
    await deleteWorkLog(props.employeeUserId, props.workDate, revision.value);
    exists.value = false;
    snapshot.value = '';
    deleteConfirmOpen.value = false;
    deleteReturnFocus = null;
    emit('deleted', { employeeUserId: props.employeeUserId, workDate: props.workDate });
    closeNow();
  } catch (error) {
    deleting.value = false;
    cancelDeleteConfirm();
    errorMessage.value = error?.status === 409
      ? '日志已被更新，请重新加载后再删除'
      : error?.message || '工作日志删除失败';
  } finally {
    deleting.value = false;
  }
}

async function chooseAttachments() {
  if (!canEdit.value || uploading.value || saving.value) return;
  if (!exists.value && (!desktopLayout.value || !await ensureLogSaved())) return;
  fileInputRef.value?.click?.();
}

async function uploadAttachments(event) {
  const files = Array.from(event?.target?.files || []);
  if (event?.target) event.target.value = '';
  if (!files.length || !draft.value || !canEdit.value || !exists.value) return;
  uploading.value = true;
  errorMessage.value = '';
  successMessage.value = '';
  try {
    const data = await uploadWorkLogAttachments(props.employeeUserId, props.workDate, files, {
      section: 'other',
      revision: revision.value,
    });
    revision.value = text(data.revision || revision.value);
    syncAttachmentMutation(data);
    draft.value.submitted = false;
    draft.value.submittedAt = '';
    successMessage.value = '附件已上传';
    emit('status-change', { employeeUserId: props.employeeUserId, workDate: props.workDate });
  } catch (error) {
    errorMessage.value = error?.message || '附件上传失败';
  } finally {
    uploading.value = false;
  }
}

function formatFileSize(size) {
  const bytes = Number(size || 0);
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

async function downloadAttachment(attachment) {
  errorMessage.value = '';
  try {
    const result = await downloadWorkLogAttachment(props.employeeUserId, props.workDate, attachment.id);
    const url = URL.createObjectURL(result.blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = result.filename || attachment.name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  } catch (error) {
    errorMessage.value = error?.message || '附件下载失败';
  }
}

async function openAttachment(attachment) {
  if (!desktopLayout.value || !isWorkLogImage(attachment)) {
    await downloadAttachment(attachment);
    return;
  }
  checkinPhotoReturnFocus = null;
  errorMessage.value = '';
  try {
    const result = await downloadWorkLogAttachment(props.employeeUserId, props.workDate, attachment.id);
    if (!result?.blob || !isWorkLogImage({ ...attachment, type: result.blob.type })) {
      throw new Error('该附件不是可预览的图片');
    }
    if (attachmentPreviewObjectUrl) URL.revokeObjectURL(attachmentPreviewObjectUrl);
    attachmentPreviewObjectUrl = URL.createObjectURL(result.blob);
    attachmentPreviewSource.value = attachmentPreviewObjectUrl;
  } catch (error) {
    errorMessage.value = error?.message || '图片预览失败';
  }
}

function openCustomerCheckinPhoto(photo, event) {
  const source = customerCheckinPhotoUrl(photo);
  if (!source) return;
  checkinPhotoReturnFocus = event?.currentTarget instanceof HTMLElement ? event.currentTarget : null;
  attachmentPreviewSource.value = source;
}

function customerCheckinPhotoUrl(photo) {
  return checkinPhotoUrl(photo, API_BASE_URL);
}

async function retryCustomerCheckinPhoto(photo) {
  const source = customerCheckinPhotoUrl(photo);
  const request = checkinRequestSerial;
  await loadCustomerCheckins({ force: true });
  // The read above increments once. Do not mutate another employee/day session.
  if (props.open && checkinRequestSerial === request + 1 && !checkinError.value) {
    checkinPhotoFailures.delete(source);
  }
}

function closeAttachmentPreview() {
  attachmentPreviewSource.value = '';
  if (attachmentPreviewObjectUrl) URL.revokeObjectURL(attachmentPreviewObjectUrl);
  attachmentPreviewObjectUrl = '';
  const returnFocus = checkinPhotoReturnFocus;
  checkinPhotoReturnFocus = null;
  if (returnFocus?.isConnected) nextTick(() => returnFocus.focus({ preventScroll: true }));
}

function requestAttachmentDelete(attachment) {
  attachmentDeleteError.value = '';
  attachmentDeleteId.value = text(attachment?.id);
}

function cancelAttachmentDelete() {
  if (attachmentDeleteBusy.value) return;
  attachmentDeleteId.value = '';
  attachmentDeleteError.value = '';
}

async function confirmDeleteAttachment() {
  const attachmentId = text(attachmentDeleteId.value);
  if (!attachmentId || !draft.value || !canEdit.value || attachmentDeleteBusy.value) return;
  errorMessage.value = '';
  attachmentDeleteError.value = '';
  attachmentDeleteBusy.value = true;
  try {
    const data = await deleteWorkLogAttachment(props.employeeUserId, props.workDate, attachmentId, revision.value);
    revision.value = text(data.revision || revision.value);
    syncAttachmentMutation(data, { deletedAttachmentId: attachmentId });
    draft.value.submitted = false;
    draft.value.submittedAt = '';
    successMessage.value = '附件已删除';
    emit('status-change', { employeeUserId: props.employeeUserId, workDate: props.workDate });
  } catch (error) {
    if (desktopLayout.value) attachmentDeleteError.value = error?.message || '附件删除失败';
    else errorMessage.value = error?.message || '附件删除失败';
  } finally {
    attachmentDeleteBusy.value = false;
    if (!attachmentDeleteError.value) attachmentDeleteId.value = '';
  }
}

async function submitReply(target) {
  const userId = text(target?.userId);
  const content = text(replyDrafts[userId]);
  if (!userId || !content || replySaving[userId]) return;
  replySaving[userId] = true;
  errorMessage.value = '';
  try {
    const data = await replyWorkLogReport(props.employeeUserId, props.workDate, userId, content, target.revision);
    const saved = normalizeReportTarget({
      ...target,
      ...(data?.item || data?.reportTarget || {}),
      revision: data?.item?.revision || data?.reportTarget?.revision || data?.revision || target.revision,
      reply: data?.item?.reply || data?.reportTarget?.reply || data?.reply || content,
      repliedAt: data?.item?.repliedAt || data?.reportTarget?.repliedAt || data?.repliedAt || new Date().toISOString(),
    });
    Object.assign(target, saved);
    replyDrafts[userId] = target.reply;
    successMessage.value = '回复已提交';
    emit('status-change', { employeeUserId: props.employeeUserId, workDate: props.workDate });
  } catch (error) {
    errorMessage.value = error?.message || '回复提交失败';
  } finally {
    replySaving[userId] = false;
  }
}

function handleGlobalKeydown(event) {
  if (!props.open || externallySuspended.value || event.defaultPrevented) return;
  if (event.key === 'Tab') {
    constrainDialogFocus(event, currentDialogContainer());
    return;
  }
  if (event.key !== 'Escape') return;
  event.preventDefault();
  event.stopPropagation();
  if (submitDialogOpen.value) { closeSubmitDialog(); return; }
  if (discardConfirmOpen.value) { cancelDiscardConfirm(); return; }
  if (deleteConfirmOpen.value) {
    cancelDeleteConfirm();
    return;
  }
  if (fieldHistoryDialog.value) { closeFieldHistory(); return; }
  if (contactManagerItem.value) { contactManagerRef.value?.requestClose(); return; }
  if (customerPickerVisitId.value) {
    closeCustomerPicker();
    return;
  }
  if (desktopLayout.value && activeVisitId.value) { requestVisitClose(); return; }
  if (commentsVisible.value) { toggleComments(false); return; }
  requestClose();
}

function handleDocumentPointerDown(event) {
  if (
    customerPickerVisitId.value
    && !event.target?.closest?.('[data-worklog-customer-picker]')
  ) closeCustomerPicker();
}

function handleDocumentFocusIn(event) {
  if (externallySuspended.value) return;
  if (
    customerPickerVisitId.value
    && !event.target?.closest?.('[data-worklog-customer-picker]')
  ) closeCustomerPicker();
  const dialog = currentDialogContainer();
  if (!dialog || dialog.contains(event.target)) return;
  nextTick(() => {
    const activeDialog = currentDialogContainer();
    if (activeDialog && !activeDialog.contains(document.activeElement)) focusDialog(activeDialog);
  });
}

const recordTabBusy = computed(() => Boolean(saving.value || uploading.value || deleting.value || submitDialogOpen.value
  || Object.values(replySaving).some(Boolean) || companyRatingRef.value?.busy || contactManagerRef.value?.busy || commentsRef.value?.busy));

function selectRecordTab(tab, focus = false) {
  if (!recordTabsEnabled.value || recordTabBusy.value || (tab === 'log' && !props.logEnabled)) return;
  recordTab.value = tab === 'attendance' ? 'attendance' : 'log';
  if (recordTab.value === 'log' && !logStarted) {
    logStarted = true;
    void loadData();
  }
  emit('record-tab-change', recordTab.value);
  if (focus) nextTick(() => drawerRef.value?.querySelector(`#crm-record-tab-${recordTab.value}`)?.focus());
}

function handleRecordTabKeydown(event) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const next = event.key === 'Home' ? 'log' : event.key === 'End' ? 'attendance'
    : recordTab.value === 'log' ? 'attendance' : 'log';
  selectRecordTab(props.logEnabled ? next : 'attendance', true);
}

watch(externallySuspended, (suspended) => {
  if (!props.open) return;
  if (suspended) suspendedReturnFocus = opportunityDetail.value && opportunityReturnFocus?.isConnected ? opportunityReturnFocus : document.activeElement;
  else nextTick(() => {
    if (!props.open || externallySuspended.value) return;
    if (suspendedReturnFocus?.isConnected) suspendedReturnFocus.focus({ preventScroll: true });
    else focusDialog(drawerRef.value, closeButtonRef.value);
    suspendedReturnFocus = null;
  });
});

watch(
  () => [props.open, props.employeeUserId, props.workDate],
  ([open]) => {
    stopDrawerResize?.();
    collapsedRegistrations.clear();
    commentsOpen.value = true;
    commentsMounted.value = true;
    activityCommentDialog.value = null;
    activityCommentCounts.value = {};
    activityCommentCountsLoaded.value = false;
    drawerWidthRatio.value = DRAWER_LAYOUT.initialRatio;
    submittedEditSnapshot.value = '';
    opportunityOpenSerial += 1;
    opportunityDetail.value = null;
    opportunityOpeningId.value = '';
    opportunityOpenError.value = null;
    opportunityReturnFocus = null;
    visitHistoryCustomer.value = null;
    submitDialogOpen.value = false;
    pendingReportIds.value = [];
    submitReturnFocus = null;
    submitError.value = '';
    checkinRequestSerial += 1;
    checkinLoading.value = false;
    checkinError.value = '';
    checkinSources.value = [];
    checkinPhotoFailures.clear();
    contactManagerItem.value = null;
    contactManagerReturnFocus = null;
    if (open) {
      nextTick(() => focusDialog(drawerRef.value, closeButtonRef.value));
      if (recordTabsEnabled.value) {
        // A new person/date starts a new session; switching tabs keeps the mounted log and its draft.
        loadRequestKey = '';
        draft.value = null;
        snapshot.value = '';
        loading.value = false;
        activeVisitId.value = '';
        companyRatingRef.value = null;
        companyRatingItemId = '';
        errorMessage.value = '';
        successMessage.value = '';
        Object.keys(replyDrafts).forEach(key => delete replyDrafts[key]);
        logStarted = false;
        selectRecordTab(props.logEnabled && props.initialRecordTab !== 'attendance' ? 'log' : 'attendance');
      } else loadData();
    } else {
      closeAttachmentPreview();
      loadRequestKey = '';
      fieldHistoryDialog.value = null;
      fieldHistoryReturnFocus = null;
      discardConfirmOpen.value = false;
      discardReturnFocus = null;
      deleteConfirmOpen.value = false;
      deleteReturnFocus = null;
    }
  },
  { immediate: true },
);

onMounted(() => {
  window.addEventListener('resize', updateDrawerViewport);
  window.addEventListener('keydown', handleGlobalKeydown);
  document.addEventListener('pointerdown', handleDocumentPointerDown, true);
  document.addEventListener('focusin', handleDocumentFocusIn, true);
});
onBeforeUnmount(() => {
  stopDrawerResize?.();
  window.removeEventListener('resize', updateDrawerViewport);
  checkinRequestSerial += 1;
  stopFloatingDrag?.();
  if (attachmentPreviewObjectUrl) URL.revokeObjectURL(attachmentPreviewObjectUrl);
  contactRequestSerial += 1;
  window.removeEventListener('keydown', handleGlobalKeydown);
  document.removeEventListener('pointerdown', handleDocumentPointerDown, true);
  document.removeEventListener('focusin', handleDocumentFocusIn, true);
  if (customerSearchTimer) window.clearTimeout(customerSearchTimer);
});

defineExpose({
  requestClose,
  hasPendingChanges: () => dirty.value,
  isBusy: () => Boolean(saving.value || uploading.value || submitDialogOpen.value || companyRatingRef.value?.busy || commentsRef.value?.busy || activityCommentsRef.value?.busy),
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      id="crm-worklog-overlay-root"
      class="fixed inset-0 z-[220] flex justify-end"
      :class="{ 'worklog-prototype': desktopLayout, 'worklog-record-drawer': desktopLayout, 'is-resizing': resizingDrawer }"
      :style="drawerLayoutStyle"
      data-crm-overlay
      data-testid="crm.work-log.drawer"
    >
      <button
        type="button"
        class="absolute inset-0 bg-slate-950/40"
        aria-label="关闭工作日志"
        :inert="Boolean(externallySuspended || submitDialogOpen || fieldHistoryDialog || discardConfirmOpen || deleteConfirmOpen || activeVisitId)"
        v-backdrop-dismiss="requestClose"
      />
      <aside
        id="crm-work-log-panel"
        ref="drawerRef"
        role="dialog"
        aria-modal="true"
        aria-labelledby="crm-work-log-title"
        :data-platform-detail-presentation="desktopLayout ? 'drawer' : undefined"
        :inert="Boolean(externallySuspended || submitDialogOpen || fieldHistoryDialog || discardConfirmOpen || deleteConfirmOpen || (desktopLayout && (attachmentDeleteId || attachmentPreviewSource)) || (desktopLayout && activeVisitId))"
        class="crm-drawer-slide-in relative flex h-full w-[900px] max-w-full flex-col overflow-hidden border-l border-slate-200 bg-white shadow-2xl sm:max-w-[96vw]"
        tabindex="-1"
      >
        <div v-if="desktopLayout" class="worklog-drawer-resize" role="separator" aria-label="调整日志抽屉宽度" aria-orientation="vertical" aria-controls="crm-work-log-panel" :aria-valuemin="Math.round(drawerMinWidth / viewportWidth * 100)" :aria-valuemax="Math.round(drawerMaxWidth / viewportWidth * 100)" :aria-valuenow="Math.round(drawerWidth / viewportWidth * 100)" :aria-valuetext="`占屏幕${Math.round(drawerWidth / viewportWidth * 100)}%`" tabindex="0" title="拖动调整宽度，双击恢复默认" @pointerdown="resizeDrawer" @keydown="resizeDrawerKeydown" @dblclick="drawerWidthRatio = DRAWER_LAYOUT.initialRatio" />
        <template v-if="commentsAvailable">
          <button v-show="logPanelVisible" ref="commentToggleRef" type="button" class="worklog-comment-tab" :class="{ 'is-open': commentsVisible }" :aria-label="commentsVisible ? '收起评论' : '展开评论'" :aria-expanded="commentsVisible" aria-controls="crm-work-log-comments-panel" :disabled="commentsRef?.busy" @click="toggleComments()"><MessageSquare :size="16" aria-hidden="true" /><span>评论</span><ChevronRight v-if="commentsVisible" :size="14" aria-hidden="true" /><ChevronLeft v-else :size="14" aria-hidden="true" /></button>
          <section v-if="commentsMounted" v-show="commentsVisible" id="crm-work-log-comments-panel" ref="commentPanelRef" class="worklog-comments-drawer" aria-label="日志评论侧栏" tabindex="-1">
            <CrmWorkLogComments ref="commentsRef" :key="`${employeeUserId}:${workDate}`" side-panel :active="commentsVisible && !externallySuspended && !submitDialogOpen && !discardConfirmOpen && !fieldHistoryDialog && !deleteConfirmOpen && !activeVisitId && !attachmentDeleteId && !attachmentPreviewSource" :employee-user-id="employeeUserId" :employee-name="employeeName" :preview-people="reportCandidatePeople.length ? reportCandidatePeople : employeeOptions" :report-targets="draft.reportTargets" :work-date="workDate" :revision="revision" :busy="saving || uploading" @loaded="updateActivityCommentCounts" @published="emit('status-change', $event)">
              <template #header-actions><button type="button" class="worklog-icon-button" aria-label="收起评论侧栏" :disabled="commentsRef?.busy" @click="toggleComments(false)"><ChevronRight :size="16" aria-hidden="true" /></button></template>
            </CrmWorkLogComments>
          </section>
        </template>
        <header class="flex shrink-0 items-center gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-5" @pointerdown="dragFloating">
          <div v-if="desktopLayout" class="worklog-header-icon"><FileText class="h-5 w-5" aria-hidden="true" /></div>
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-2">
              <h2 id="crm-work-log-title" class="text-base font-semibold text-slate-950"><span v-if="desktopLayout" class="worklog-title-owner">{{ employeeName || draft?.employeeName || '-' }}</span>{{ recordTabsEnabled && !logEnabled ? '考勤记录' : '工作日志' }}<span v-if="desktopLayout"> · {{ workDate }}</span></h2>
              <span v-if="!desktopLayout" class="rounded border border-blue-200 bg-blue-50 px-1.5 py-0.5 text-xs font-medium text-blue-700">{{ displayDate(workDate) }}</span>
              <span v-if="!desktopLayout && draft?.systemRating" class="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-xs font-medium text-slate-600">评级 {{ draft.systemRating }}</span>
              <span v-if="!desktopLayout && draft?.completeness" class="rounded border border-emerald-200 bg-emerald-50 px-1.5 py-0.5 text-xs font-medium text-emerald-700">完整度 {{ draft.completeness }}%</span>
              <span v-if="draft?.currentOwnerReplyUnread" class="rounded border border-rose-200 bg-rose-50 px-1.5 py-0.5 text-xs font-medium text-rose-700">有新回复</span>
            </div>
            <p v-if="!desktopLayout" class="mt-0.5 truncate text-xs text-slate-500">{{ employeeName || draft?.employeeName || '-' }}</p>
          </div>
          <button v-if="desktopLayout && commentTarget && !activityCommentDialog" type="button" class="worklog-entry-comment"
            @click="requestReturnToComments"><ChevronLeft :size="15" aria-hidden="true" />返回评论列表</button>
          <span v-if="draft && !canEdit" class="shrink-0 rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-medium text-slate-500">只读</span>
          <button
            ref="closeButtonRef"
            type="button"
            class="flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
            aria-label="关闭工作日志"
            data-ai-action="work-log.close"
            @click="requestClose"
          >
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <div v-if="recordTabsEnabled" role="tablist" aria-label="日志与考勤记录" class="flex shrink-0 gap-2 overflow-x-auto border-b border-slate-200 bg-white px-3 py-2 sm:px-4" @keydown="handleRecordTabKeydown">
          <button v-for="tab in (logEnabled ? [{ id: 'log', label: '日志' }, { id: 'attendance', label: '考勤记录' }] : [{ id: 'attendance', label: '考勤记录' }])"
            :id="`crm-record-tab-${tab.id}`" :key="tab.id" type="button" role="tab"
            :aria-selected="recordTab === tab.id" :aria-controls="`crm-record-panel-${tab.id}`" :tabindex="recordTab === tab.id ? 0 : -1"
            :disabled="recordTabBusy" class="inline-flex h-8 shrink-0 items-center gap-2 rounded-md px-3 text-sm font-medium transition-colors disabled:opacity-50"
            :class="recordTab === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'" @click="selectRecordTab(tab.id)">
            {{ tab.label }}
          </button>
        </div>

        <div v-if="desktopLayout && !contactPickerOpen && !loading && draft && (errorMessage || successMessage)" v-show="logPanelVisible" class="worklog-floating-feedback">
          <p v-if="errorMessage" class="flex items-center gap-2 text-xs font-medium text-rose-600" role="alert">
            <AlertCircle class="h-4 w-4 shrink-0" aria-hidden="true" /><span>{{ errorMessage }}</span>
            <button v-if="errorMessage.includes('重新加载')" type="button" class="ml-auto shrink-0 text-blue-600 hover:text-blue-700" @click="loadData">重新加载</button>
          </p>
          <p v-else class="flex items-center gap-2 text-xs font-medium text-emerald-700" role="status">
            <CheckCircle2 class="h-4 w-4 shrink-0" aria-hidden="true" /><span>{{ successMessage }}</span>
          </p>
        </div>

        <main v-show="logPanelVisible" :id="recordTabsEnabled ? 'crm-record-panel-log' : undefined" :role="recordTabsEnabled ? 'tabpanel' : undefined" :aria-labelledby="recordTabsEnabled ? 'crm-record-tab-log' : undefined" class="min-h-0 flex-1 overflow-y-auto bg-slate-50" style="scrollbar-width: thin">
          <div v-if="loading" class="flex min-h-[360px] flex-col items-center justify-center gap-3 px-6 text-sm text-slate-500" role="status">
            <LoaderCircle class="h-6 w-6 animate-spin text-blue-600" aria-hidden="true" />
            <span>{{ loadingMessage }}</span>
          </div>

          <div v-else-if="!draft" class="flex min-h-[360px] flex-col items-center justify-center gap-3 px-6 text-center">
            <AlertCircle class="h-8 w-8 text-rose-500" aria-hidden="true" />
            <p class="text-sm font-medium text-slate-700">{{ errorMessage || '工作日志无法加载' }}</p>
            <button type="button" class="worklog-secondary-button" data-ai-action="work-log.reload" @click="loadData">
              <RefreshCw class="h-4 w-4" aria-hidden="true" />重新加载
            </button>
          </div>

          <form v-else id="crm-work-log-form" class="mx-auto max-w-[1120px] bg-white" @submit.prevent>
            <input ref="productFileInputRef" type="file" multiple :accept="desktopLayout ? 'image/*' : undefined" class="sr-only" @change="uploadProductAttachments" />
            <input ref="visitFileInputRef" type="file" multiple :accept="desktopLayout ? 'image/*' : undefined" class="sr-only" @change="uploadVisitAttachments" />
            <div v-if="!desktopLayout && (errorMessage || successMessage)" class="sticky top-0 z-10 border-b border-slate-200 bg-white px-4 py-2 sm:px-5">
              <p v-if="errorMessage" class="flex items-center gap-2 text-xs font-medium text-rose-600" role="alert">
                <AlertCircle class="h-4 w-4 shrink-0" aria-hidden="true" />{{ errorMessage }}
                <button v-if="errorMessage.includes('重新加载')" type="button" class="ml-auto text-blue-600 hover:text-blue-700" @click="loadData">重新加载</button>
              </p>
              <p v-else class="flex items-center gap-2 text-xs font-medium text-emerald-700" role="status">
                <CheckCircle2 class="h-4 w-4 shrink-0" aria-hidden="true" />{{ successMessage }}
              </p>
            </div>

            <section v-if="!desktopLayout" class="worklog-section" aria-labelledby="worklog-public-heading">
              <div class="worklog-section-heading">
                <h3 id="worklog-public-heading">当天公共信息</h3>
                <div v-if="canEdit" class="flex flex-wrap items-center gap-2">
                  <template v-if="editingSummary">
                    <button type="button" class="worklog-secondary-button" :disabled="saving" @click="cancelSummaryEdit">取消</button>
                    <button type="button" class="worklog-primary-button" :disabled="saving" data-ai-action="work-log.summary.save" @click="saveSection('summary')">
                      <Save class="h-4 w-4" aria-hidden="true" />{{ saving ? '保存中...' : '保存公共信息' }}
                    </button>
                  </template>
                  <button v-else type="button" class="worklog-secondary-button" data-ai-action="work-log.summary.edit" @click="editingSummary = true">编辑</button>
                </div>
              </div>
              <div class="grid gap-3 md:grid-cols-[180px_minmax(0,1fr)_minmax(0,1.25fr)]">
                <label class="worklog-field">
                  <span>日期</span>
                  <input :value="workDate" type="date" class="worklog-input" disabled />
                </label>
                <label class="worklog-field">
                  <span>出差城市/区域</span>
                  <input v-model="draft.city" class="worklog-input" :disabled="!summaryEditable" placeholder="例如：浙江杭州、金华义乌" data-ai-field="work-log.city" />
                </label>
                <label class="worklog-field">
                  <span>同行人员</span>
                  <input v-model="draft.companions" class="worklog-input" :disabled="!summaryEditable" placeholder="例如：张三、李四" data-ai-field="work-log.companions" />
                </label>
              </div>
            </section>

            <section class="worklog-section" :class="{ 'worklog-module worklog-visit-module': desktopLayout }" aria-labelledby="worklog-visits-heading">
              <div class="worklog-section-heading">
                <h3 id="worklog-visits-heading">{{ desktopLayout ? '销售活动' : '当天拜访对象明细' }}</h3>
                <button v-if="canEdit && !desktopLayout" type="button" class="worklog-secondary-button" data-ai-action="work-log.visit.add" @click="addVisitItem">
                  <Plus class="h-4 w-4" aria-hidden="true" />新增对象
                </button>
              </div>

              <p v-if="desktopLayout && checkinError" class="worklog-checkin-error" role="status">打卡照片读取失败<button type="button" @click="loadCustomerCheckins">重试</button></p>

              <div v-if="!desktopLayout && !visibleVisitItems.length" class="rounded-md border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center text-sm text-slate-400">
                {{ desktopLayout ? '当天没有已登记的打卡拜访' : '当天暂无拜访对象' }}
              </div>

              <div v-else>
                <template v-if="desktopLayout">
                <section v-for="activity in salesActivities" :key="activity.type" class="worklog-activity-section" :aria-label="activity.label">
                  <div class="worklog-activity-heading">
                    <h4>{{ activity.label }}</h4>
                    <CrmWorkLogVoiceButton v-if="activity.type === 'online'" />
                  </div>
                  <p v-if="activity.type === 'online' && !draft.unifiedActivities && canEdit" class="worklog-online-preview-note" role="status">{{ ONLINE_PREVIEW_NOTICE }}</p>
                <div class="worklog-customer-table-scroll" role="region" :aria-label="`${activity.label}客户表格`" tabindex="0">
                  <table class="worklog-customer-table" :aria-label="activity.table">
                    <colgroup><col class="worklog-customer-name-col" /><col /></colgroup>
                    <tbody v-for="(group, groupIndex) in activity.groups" :key="group.key" :aria-label="`${group.item.customerName || '未选择客户'}销售记录`">
                        <tr class="worklog-customer-header-row" :class="{ 'is-collapsed': registrationCollapsed(group.item) }">
                          <td colspan="2">
                            <div class="worklog-customer-card-header">
                              <span class="worklog-customer-index-badge" :aria-label="`序号${groupIndex + 1}`">{{ groupIndex + 1 }}</span>
                              <div class="worklog-customer-header-name" :class="{ 'is-selecting': !group.item.customerId }">
                                <CrmSearchableSelect v-if="activity.type === 'online' && canEdit && !group.item.customerId" :model-value="group.item.customerId" :options="onlineCustomerOptions(group.item)" remote :loading="onlineSearches[group.item.id]?.loading" :disabled="saving || uploading" :clearable="false" :aria-label="`第${groupIndex + 1}条线上日志客户`" placeholder="搜索选择客户" @search="searchOnlineCustomers(group.item, $event)" @change="selectOnlineCustomer(group.item, $event)">
                                  <template #menu-footer>
                                    <p v-if="onlineSearches[group.item.id]?.error" role="alert" class="px-3 text-xs leading-5 text-red-600">{{ onlineSearches[group.item.id].error }} <button type="button" class="text-blue-600" @mousedown.prevent @click="searchOnlineCustomers(group.item, onlineSearches[group.item.id].query)">重试</button></p>
                                    <p v-else class="px-3 text-xs leading-5 text-slate-500">{{ onlineSearches[group.item.id]?.hasMore ? '仅显示前50条，请继续输入缩小范围' : '支持客户名称、ID、业务员和省市搜索' }}</p>
                                  </template>
                                </CrmSearchableSelect>
                                <button v-else-if="group.item.customerId && canViewActivityCustomer(group.item.customerId)" type="button" class="worklog-customer-name" :title="group.item.customerName" :aria-label="`查看${group.item.customerName}客户详情`" aria-haspopup="dialog" :disabled="saving || uploading" @click.stop="openCustomerDetail(group.item, $event)">{{ group.item.customerName }}</button>
                                <span v-else :title="group.item.customerName">{{ group.item.customerName || '未选择客户' }}</span>
                              </div>
                              <span class="worklog-secondary-category" :title="customerSecondaryCategory(group.item)">{{ canViewActivityCustomer(group.item.customerId) ? customerSecondaryCategory(group.item) || '—' : '—' }}</span>
                              <button type="button" class="worklog-entry-comment" :data-activity-comment="activityCommentKey(group.item)"
                                :aria-label="`查看${group.item.customerName || '这条活动'}的评论`"
                                :disabled="!exists || !group.item.customerId || saving || uploading || (activity.type === 'online' && !savedOnlineActivityIds.has(group.item.id))"
                                @click="openActivityComments(group.item)">
                                <MessageSquare :size="14" aria-hidden="true" />评论
                                <span>{{ activityCommentCountsLoaded ? activityCommentCounts[activityCommentKey(group.item)] || 0 : '—' }}</span>
                              </button>
                              <div class="worklog-customer-header-completeness">
                                <CrmWorkLogCustomerProfile v-if="group.item.customerId && canViewActivityCustomer(group.item.customerId)" compact plain label="信息完整度" :ref="instance => assignRegistrationRef(customerProfileRefs, group.item, instance)" :read-only="!canEditLog" :customer-id="group.item.customerId" :customer-name="group.item.customerName" :compact-value="customerCompleteness[group.item.customerId]" :external-busy="saving || uploading" @completeness-change="updateCustomerCompleteness" @detail-open-change="customerDetailOpen = $event" @detail-error="errorMessage = $event" @retry="refreshCustomerCompleteness(group.item.customerId)" @saved="data => customerProfileSaved(group.item, data)" />
                                <span v-else>信息完整度 —</span>
                              </div>
                              <button
                                type="button" class="worklog-customer-toggle-row" data-registration-toggle
                                :aria-label="`${registrationCollapsed(group.item) ? '展开' : '收起'}${group.item.customerName || '未选择客户'}销售记录`"
                                :aria-expanded="!registrationCollapsed(group.item)" :aria-controls="`worklog-customer-expanded-${group.item.id}`"
                                :disabled="saving || uploading" @click="toggleRegistration(group.item, $event)"
                              >{{ registrationCollapsed(group.item) ? '展开' : '收起' }}</button>
                            </div>
                          </td>
                        </tr>
                        <tr v-show="!registrationCollapsed(group.item)" :id="`worklog-customer-expanded-${group.item.id}`" class="worklog-customer-main-row" :aria-label="activity.type === 'online' ? `${group.item.customerName || '未选择客户'} · 线上交流` : `${group.item.customerName || '未命名客户'} · ${group.checkinCount}次打卡，计1次拜访`">
                          <td class="worklog-customer-summary-cell">
                            <div class="worklog-customer-summary" :aria-label="`${group.item.customerName || '未选择客户'}客户摘要`">
                            <p v-if="activityCustomerOwnership(group.item)" class="px-3 text-xs leading-5 text-slate-600" role="status">{{ activityCustomerOwnership(group.item) }}</p>
                            <div v-if="group.item.customerId" :id="`worklog-customer-details-${group.item.id}`" class="worklog-customer-summary-details">
                              <CrmCustomerCompletionHint v-if="canViewActivityCustomer(group.item.customerId)" v-bind="completionState(group.item.customerId)" @retry="retryCustomerCompletion(group.item.customerId)" />
                              <div class="worklog-customer-summary-line">
                                <span>总拜访数</span><button type="button" class="worklog-customer-history" :aria-label="`查看${group.item.customerName || '客户'}的拜访明细`" :disabled="saving || uploading" @click="openCustomerVisitHistory(group.item)">{{ customerHistoricalVisits[group.item.customerId]?.loading ? '读取中…' : customerHistoricalVisits[group.item.customerId]?.error ? '读取失败，重试' : `共 ${customerHistoricalVisitCount(group.item)} 次` }}</button>
                              </div>
                              <section v-if="activity.type === 'offline'" aria-label="今日打卡" class="worklog-customer-checkins">
                                <div v-for="(checkin, checkinIndex) in (group.item.checkins || [])" :key="checkin.id || checkinIndex" class="worklog-customer-checkin" :aria-label="`${checkin.customerName || group.item.customerName || '未命名客户'}打卡记录`">
                                  <div class="worklog-customer-checkin-photos">
                                    <template v-if="checkin.photos?.length">
                                      <template v-for="(photo, photoIndex) in checkin.photos" :key="`${checkin.id || checkinIndex}-photo-${photoIndex}`">
                                        <button v-if="customerCheckinPhotoUrl(photo)" type="button" class="worklog-customer-checkin-photo" :aria-label="`${checkinPhotoFailures.has(customerCheckinPhotoUrl(photo)) ? '重试加载' : '查看'}${checkin.customerName || group.item.customerName || '客户'}打卡照片`" :disabled="checkinLoading && checkinPhotoFailures.has(customerCheckinPhotoUrl(photo))" @click="checkinPhotoFailures.has(customerCheckinPhotoUrl(photo)) ? retryCustomerCheckinPhoto(photo) : openCustomerCheckinPhoto(photo, $event)">
                                          <span v-if="checkinPhotoFailures.has(customerCheckinPhotoUrl(photo))" class="worklog-customer-checkin-photo-retry">{{ checkinLoading ? '读取中…' : '重试' }}</span>
                                          <img v-else :src="customerCheckinPhotoUrl(photo)" alt="" loading="lazy" @error="checkinPhotoFailures.add(customerCheckinPhotoUrl(photo))" />
                                        </button>
                                      </template>
                                    </template>
                                    <span v-if="!checkin.photos?.some(customerCheckinPhotoUrl)" class="worklog-customer-checkin-no-photo">{{ checkinLoading ? '读取中…' : checkinError ? '读取失败' : '无照片' }}</span>
                                  </div>
                                  <div class="worklog-customer-checkin-info">
                                    <div class="worklog-customer-checkin-heading"><span>打卡</span><time class="worklog-customer-checkin-time" :datetime="checkin.sourceStartTime || undefined" :title="`打卡时间：${checkin.sourceStartTime || '未记录'}`">{{ checkinTime(checkin.sourceStartTime) }}</time></div>
                                    <span class="worklog-customer-checkin-place" :title="checkin.place || '未记录地点'">{{ checkin.place || '未记录地点' }}</span>
                                  </div>
                                </div>
                                <p v-if="!group.item.checkins?.length" class="worklog-registration-empty">{{ group.item.sourceCheckinsMissing ? '来源打卡已移除，已保存的登记内容保留' : checkinLoading ? '打卡记录读取中…' : checkinError ? '打卡记录读取失败，请重试' : '暂无打卡详情' }}</p>
                              </section>
                              <section v-if="canViewActivityCustomer(group.item.customerId)" class="worklog-related-opportunities" :aria-label="`${group.item.customerName}相关商机`">
                                <p v-if="!customerOpportunities[group.item.customerId] || customerOpportunities[group.item.customerId].loading" class="worklog-customer-summary-hint" role="status">读取中…</p>
                                <p v-else-if="customerOpportunities[group.item.customerId].error" class="worklog-customer-summary-hint" role="status">{{ customerOpportunities[group.item.customerId].error }} <button type="button" @click="refreshCustomerOpportunities(group.item.customerId)">重试</button></p>
                                <ol v-else-if="customerOpportunities[group.item.customerId].items.length">
                                  <li v-for="opportunity in customerOpportunities[group.item.customerId].items" :key="opportunity.id">
                                    <button type="button" class="worklog-opportunity-item" :aria-label="`查看商机：${opportunity.name || '未命名商机'}`" :aria-busy="opportunityOpeningId === opportunity.id" :disabled="Boolean(opportunityOpeningId) || saving || uploading" @click="openRelatedOpportunity(opportunity, group.item.customerId)">
                                      <span class="worklog-opportunity-title"><strong :title="opportunity.name">{{ opportunity.name || '未命名商机' }}</strong><span class="worklog-opportunity-stage">{{ opportunity.stage || '阶段未填写' }}</span></span>
                                      <span class="worklog-opportunity-meta"><time :datetime="opportunity.updatedAt || undefined">{{ opportunityUpdatedLabel(opportunity.updatedAt) }}</time><span>{{ opportunityAmount(opportunity.ourAmount) }}</span></span>
                                    </button>
                                    <p v-if="opportunityOpenError?.id === opportunity.id" class="worklog-opportunity-error" role="alert">{{ opportunityOpenError.message }} <button type="button" @click="openRelatedOpportunity(opportunity, group.item.customerId)">重试</button></p>
                                  </li>
                                </ol>
                                <p v-else class="worklog-customer-summary-hint">暂无可见商机</p>
                              </section>
                            </div>
                            </div>
                          </td>
                          <td class="worklog-customer-activity-cell">
                            <CrmWorkLogDetailSection :id="`worklog-registration-${group.item.id}`" title="登记" :show-heading="false" class="worklog-customer-registration" tabindex="-1">
                              <template v-if="canEdit && activity.type === 'online'" #actions>
                                <div class="worklog-registration-actions">
                                  <button type="button" class="worklog-danger-button is-solid" :disabled="saving || uploading" :aria-label="`删除第${groupIndex + 1}条线上交流`" @click="requestRemoveOnlineActivity(group.item)">删除</button>
                                </div>
                              </template>
                              <div :id="`worklog-registration-body-${group.item.id}`">
                              <div class="worklog-entry-toolbar">
                                <strong>拜访内容记录</strong>
                                <CrmWorkLogVoiceButton />
                                <button type="button" class="worklog-entry-save" :disabled="!group.item.customerId || !visitEditable(group.item)" @click="saveActivityEntry(group.item)">保存本条</button>
                              </div>
                              <template v-if="group.item.customerId">
                                <CrmWorkLogQuickFields compact :ref="instance => assignRegistrationRef(registrationFormRefs, group.item, instance)" :item="group.item" :editable="visitEditable(group.item)" :busy="saving || uploading" :show-attachments="false" :action-error="errorMessage" @contact-picker-change="contactPickerOpen = $event"
                                  :known-contacts="knownContacts[group.item.customerId] || []" :loading="canEdit && (customerContactStates[group.item.customerId]?.loading ?? true)" :error="customerContactStates[group.item.customerId]?.error || ''"
                                  :save-contacts="() => saveVisitContacts(group.item)" :can-manage-contacts="contactPermissions[group.item.customerId] === true" :local-contacts-only="!canViewActivityCustomer(group.item.customerId)"
                                  :gain-errors="gainContentErrors[group.item.id] || []" :attendee-error="visitFieldErrors[group.item.id]?.attendees || ''" :field-errors="visitFieldErrors[group.item.id] || {}"
                                  @clear-field-error="field => clearVisitFieldError(group.item, field)" @clear-attendee-error="clearVisitFieldError(group.item, 'attendees')" @clear-gain-error="type => clearGainContentError(group.item, type)"
                                  @delete-contact="person => deleteRegisteredContact(group.item, person)" @retry="loadKnownContacts(group.item)" />
                              </template>
                              <p v-else-if="!group.item.customerId" class="worklog-registration-empty">请先选择客户</p>
                              </div>
                            </CrmWorkLogDetailSection>
                          </td>
                        </tr>
                    </tbody>
                    <tbody v-if="!activity.groups.length"><tr><td colspan="2" class="worklog-activity-empty">{{ activity.type === 'offline' ? '当天没有打卡拜访' : '暂无线上交流' }}</td></tr></tbody>
                    <tfoot v-if="activity.type === 'online' && canEdit"><tr><td colspan="2"><button type="button" class="worklog-activity-add" aria-label="新增线上记录" :disabled="saving || uploading" @click="addOnlineActivity"><Plus :size="14" aria-hidden="true" />新增</button></td></tr></tfoot>
                  </table>
                </div>
                </section>
                </template>
                <div v-if="!desktopLayout" class="space-y-3">
                <component :is="desktopLayout ? 'div' : 'article'" v-for="group in registrationGroups" :key="group.key" :class="desktopLayout ? undefined : 'relative rounded-md border border-slate-200 bg-white'">
                  <template v-for="{ item, index } in group.visits" :key="desktopLayout ? (item.customerId || item.id) : item.id">
                  <Teleport to="#crm-worklog-overlay-root" :disabled="!desktopLayout" defer>
                  <div v-if="!desktopLayout || activeVisitId === item.id" :class="desktopLayout ? 'worklog-visit-mask' : ''" :data-crm-overlay="desktopLayout || undefined" v-backdrop-dismiss="desktopLayout ? requestVisitClose : () => {}">
                  <div :ref="element => { if (desktopLayout && element) visitDialogRef = element; }" :class="desktopLayout ? 'worklog-visit-dialog crm-drawer-slide-in' : ''" :role="desktopLayout ? 'dialog' : undefined" :data-platform-detail-presentation="desktopLayout ? 'drawer' : undefined" :aria-modal="desktopLayout || undefined" :aria-label="desktopLayout ? `${item.customerName || '新增客户'} · 登记信息` : undefined" :tabindex="desktopLayout ? -1 : undefined" :inert="desktopLayout && Boolean(externallySuspended || fieldHistoryDialog || discardConfirmOpen || deleteConfirmOpen || contactManagerItem || attachmentDeleteId || attachmentPreviewSource)">
                  <header v-if="desktopLayout" class="worklog-visit-head">
                    <div class="worklog-visit-heading">
                      <span class="worklog-visit-heading-icon"><FileText aria-hidden="true" /></span>
                      <div class="worklog-visit-heading-copy">
                        <h3>登记信息</h3>
                        <div class="worklog-visit-meta"><span>{{ workDate }}</span><span v-if="item.activityType !== 'online'">{{ item.sourceVisitIds.length }}次打卡</span><span v-else>线上交流</span></div>
                      </div>
                    </div>
                    <button type="button" class="worklog-visit-history" aria-label="查看页面历史记录" :disabled="saving || uploading" @click="openVisitPageHistory(item, $event)"><History aria-hidden="true" /><span>历史记录</span></button>
                    <button type="button" class="worklog-visit-close" aria-label="关闭登记信息" :disabled="saving || uploading || companyRatingRef?.busy" @click="requestVisitClose"><X aria-hidden="true" /></button>
                  </header>
                  <div v-if="desktopLayout" class="worklog-visit-customer-completeness">
                    <CrmWorkLogCustomerProfile :ref="instance => assignCompanyRatingRef(item.id, instance)" :read-only="!canEditLog" :customer-id="item.customerId" :customer-name="item.customerName" :external-busy="saving || uploading" @completeness-change="updateCustomerCompleteness" @detail-open-change="customerDetailOpen = $event" @saved="data => { if (data?.name) item.customerName = data.name; loadKnownContacts(item); }" />
                  </div>
                  <div :class="desktopLayout ? 'worklog-visit-body' : ''">
                  <p v-if="desktopLayout && canEdit && item.activityType === 'online' && !draft.unifiedActivities" class="worklog-online-preview-note" role="status">{{ ONLINE_PREVIEW_NOTICE }}</p>
                  <CrmWorkLogDetailSection v-if="desktopLayout" :id="`worklog-section-visit-log-${item.id}`" title="拜访日志" data-worklog-section="visit-log">
                    <div class="worklog-visit-public">
                      <label class="worklog-field worklog-source-wide">
                        <span>拜访目的<span class="worklog-required-mark" aria-label="必填">*</span></span>
                        <input :id="`worklog-purpose-${item.id}`" v-model="item.purpose" class="worklog-input" :disabled="!visitEditable(item) || saving" :required="visitEditable(item)" :aria-invalid="Boolean(visitFieldErrors[item.id]?.purpose)" :aria-describedby="visitFieldErrors[item.id]?.purpose ? `worklog-purpose-error-${item.id}` : undefined" aria-label="拜访目的" placeholder="填写本次拜访目的" maxlength="128" @input="clearVisitFieldError(item, 'purpose')" />
                        <small v-if="visitFieldErrors[item.id]?.purpose" :id="`worklog-purpose-error-${item.id}`" role="alert">{{ visitFieldErrors[item.id].purpose }}</small>
                      </label>
                    </div>
                    <CrmWorkLogQuickFields v-if="desktopLayout" :ref="element => { visitQuickFieldsRef = element; }" mode="all" :item="item" :editable="visitEditable(item)" :busy="saving || uploading" :known-contacts="knownContacts[item.customerId] || []" :loading="contactsLoading" :error="contactsError" :attachments="draft.attachments" :save-contacts="() => saveVisitContacts(item)" :gain-errors="gainContentErrors[item.id] || []" :attendee-error="visitFieldErrors[item.id]?.attendees || ''"
                      :can-manage-contacts="contactPermissions[item.customerId] === true"
                      :field-errors="visitFieldErrors[item.id] || {}" @clear-field-error="field => clearVisitFieldError(item, field)"
                      @delete-contact="person => deleteRegisteredContact(item, person)" @retry="loadKnownContacts(item)" @clear-gain-error="type => clearGainContentError(item, type)" @clear-attendee-error="clearVisitFieldError(item, 'attendees')" @upload="section => chooseVisitAttachments(item, section)" @download="downloadAttachment" @preview="openAttachment" @remove-attachment="requestAttachmentDelete" />
                  </CrmWorkLogDetailSection>
                  <div v-if="!desktopLayout" class="grid gap-3 border-b border-slate-200 bg-slate-50 px-3 py-3 lg:grid-cols-[32px_minmax(150px,1.35fr)_130px_minmax(140px,1fr)_minmax(140px,1fr)_auto]">
                    <span v-if="!desktopLayout" class="flex h-7 w-7 items-center justify-center rounded bg-blue-600 text-xs font-semibold text-white">{{ index + 1 }}</span>
                    <div class="worklog-field relative" data-worklog-customer-picker>
                      <span class="flex min-h-[18px] items-center gap-1.5">
                        对象名称
                        <span v-if="item.customerId" class="worklog-customer-status is-existing">现有客户</span>
                        <span v-else-if="item.isNewCustomer && item.customerName" class="worklog-customer-status is-new">新客户</span>
                      </span>
                      <div class="relative">
                        <input
                          :value="item.customerName"
                          class="worklog-input pr-8"
                          :disabled="!visitEditable(item)"
                          :required="visitEditable(item)"
                          :aria-invalid="Boolean(customerNameErrors[item.id])"
                          aria-label="客户名称"
                          placeholder="选择客户，也可直接输入新客户"
                          role="combobox"
                          aria-autocomplete="list"
                          :aria-expanded="customerPickerVisitId === item.id"
                          :aria-controls="`worklog-customer-options-${item.id}`"
                          :data-ai-field="`work-log.visit.${index}.target-name`"
                          @focus="openCustomerPicker(item)"
                          @click="openCustomerPicker(item)"
                          @input="applyCustomerInput(item, $event)"
                          @blur="closeCustomerPicker"
                          @keydown="handleCustomerPickerKeydown(item, $event)"
                        />
                        <Search class="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" aria-hidden="true" />
                      </div>
                      <div
                        v-if="customerPickerVisitId === item.id"
                        :id="`worklog-customer-options-${item.id}`"
                        class="worklog-customer-menu"
                        role="listbox"
                        :aria-label="`第${index + 1}条拜访的客户选项`"
                      >
                        <button
                          v-for="(customer, customerIndex) in customerOptionsFor(item)"
                          :key="customer.customerId"
                          type="button"
                          class="worklog-customer-option"
                          :class="{ 'is-highlighted': customerPickerActiveIndex === customerIndex, 'is-selected': item.customerId === customer.customerId }"
                          role="option"
                          :aria-selected="item.customerId === customer.customerId"
                          @mouseenter="customerPickerActiveIndex = customerIndex"
                          @mousedown.prevent
                          @click="applyCustomerSelection(item, customer)"
                        >
                          <span class="min-w-0 flex-1">
                            <strong>{{ customer.label || customer.name }}</strong>
                            <small>{{ visitCustomerSummary(customer) }}</small>
                          </span>
                          <span v-if="customer.sourceVisitRelated" class="worklog-customer-related">当天拜访</span>
                        </button>
                        <button
                          v-if="item.customerName && !exactCustomerMatch(item.customerName)"
                          type="button"
                          class="worklog-customer-option is-new-option"
                          role="option"
                          aria-selected="false"
                          @mousedown.prevent
                          @click="selectNewCustomer(item)"
                        >
                          <span class="min-w-0 flex-1">
                            <strong>按当前文字记录为新客户</strong>
                            <small>{{ item.customerName }} · {{ addWorkingDays(workDate, 7) }} 前补全客户档案</small>
                          </span>
                        </button>
                        <p v-if="customerSearchLoading" class="worklog-customer-menu-state" role="status">正在搜索客户...</p>
                        <p v-else-if="customerSearchError" class="worklog-customer-menu-state" role="alert">{{ customerSearchError }} <button type="button" @click="runCustomerSearch(item)">重试</button></p>
                        <p v-else-if="!customerOptionsFor(item).length && !item.customerName" class="worklog-customer-menu-state">暂无可选客户</p>
                        <p v-if="customerSearchHasMore" class="worklog-customer-menu-state">仅显示前 50 条，请继续输入缩小范围</p>
                      </div>
                      <small v-if="customerNameErrors[item.id]" role="alert" class="text-xs text-rose-600">{{ customerNameErrors[item.id] }}</small>
                      <small v-if="item.isNewCustomer && item.customerName" class="text-[11px] leading-4 text-amber-600">客户档案补全截止 {{ item.newCustomerDueDate || addWorkingDays(workDate, 7) }}</small>
                    </div>
                    <label class="worklog-field">
                      <span>对象类型</span>
                      <select v-model="item.objectType" class="worklog-input" :disabled="!visitEditable(item)">
                        <option value="">未选择</option>
                        <option v-for="option in OBJECT_TYPE_OPTIONS" :key="option" :value="option">{{ option }}</option>
                      </select>
                    </label>
                    <label class="worklog-field">
                      <span>拜访目的</span>
                      <input v-model="item.purpose" class="worklog-input" :disabled="!visitEditable(item)" placeholder="陌拜、维护、项目跟进" />
                    </label>
                    <label class="worklog-field">
                      <span>实际结果</span>
                      <input v-model="item.result" class="worklog-input" :disabled="!visitEditable(item)" placeholder="达成事项或结果" />
                    </label>
                    <div v-if="!desktopLayout" class="flex flex-wrap items-end justify-end gap-1">
                      <span class="mb-1 whitespace-nowrap rounded border border-slate-200 bg-white px-2 py-1 text-[11px] text-slate-500">历史 {{ item.historicalVisitCount }} 次</span>
                      <button v-if="canEdit && !visitEditable(item)" type="button" class="worklog-icon-button" :aria-label="`编辑第${index + 1}条拜访`" :title="`编辑第${index + 1}条拜访`" :data-ai-action="`work-log.visit.${index}.edit`" @click="editingVisitIds.add(item.id)"><Pencil class="h-4 w-4" aria-hidden="true" /></button>
                      <template v-if="visitEditable(item)">
                        <button type="button" class="worklog-icon-button" :disabled="saving" :aria-label="`取消编辑第${index + 1}条拜访`" title="取消" :data-ai-action="`work-log.visit.${index}.cancel`" @click="cancelVisitEdit(item)"><X class="h-4 w-4" aria-hidden="true" /></button>
                        <button type="button" class="worklog-icon-button is-primary" :disabled="saving" :aria-label="saving ? '保存中' : `保存第${index + 1}条拜访`" title="保存" :data-ai-action="`work-log.visit.${index}.save`" @click="saveSection('visit', item)"><Save class="h-4 w-4" aria-hidden="true" /></button>
                      </template>
                      <button v-if="!desktopLayout" type="button" class="worklog-icon-button" :aria-label="item.detailOpen ? '收起拜访详情' : '展开拜访详情'" @click="item.detailOpen = !item.detailOpen">
                        <ChevronUp v-if="item.detailOpen" class="h-4 w-4" aria-hidden="true" />
                        <ChevronDown v-else class="h-4 w-4" aria-hidden="true" />
                      </button>
                      <button v-if="canEdit && !item.sourceVisitId" type="button" class="worklog-icon-button is-danger" :aria-label="`删除第${index + 1}条拜访对象`" title="删除拜访对象" @click="removeVisitItem(index)">
                        <Trash2 class="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  </div>
                  <div v-if="deletingVisitId === item.id" class="flex flex-wrap items-center justify-end gap-2 border-b border-rose-100 bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">
                    确认删除此条拜访？
                    <button type="button" class="worklog-secondary-button" :disabled="saving" @click="deletingVisitId = ''">取消</button>
                    <button type="button" class="worklog-danger-button is-solid" :disabled="saving" @click="removeVisitItem(index)">确认删除</button>
                  </div>
                  <div v-if="desktopLayout || item.detailOpen" :class="desktopLayout ? 'worklog-visit-details' : 'divide-y divide-slate-100'">
                    <div v-if="!desktopLayout">
                    <div v-if="!desktopLayout" class="px-3 py-4">
                      <h4 class="worklog-subheading">拜访详情</h4>
                      <div class="mt-3 grid gap-3 md:grid-cols-2">
                        <label v-if="desktopLayout" class="worklog-field"><span>对象类型</span><select v-model="item.objectType" class="worklog-input" :disabled="!visitEditable(item)"><option value="">未选择</option><option v-for="option in OBJECT_TYPE_OPTIONS" :key="option" :value="option">{{ option }}</option></select></label>
                        <label v-if="desktopLayout" class="worklog-field"><span>实际结果</span><input v-model="item.result" class="worklog-input" :disabled="!visitEditable(item)" placeholder="达成事项或结果" /></label>
                        <label v-if="!desktopLayout" class="worklog-field md:col-span-2">
                          <span>地点</span>
                          <input v-model="item.place" class="worklog-input" :disabled="!visitEditable(item)" placeholder="例如：客户办公室、项目现场" />
                        </label>
                        <div class="worklog-field">
                          <div class="worklog-field-label">
                            <span>拜访对象记录</span>
                            <button type="button" class="worklog-history-button" :aria-label="`查看${item.customerName || '当前对象'}的拜访对象记录历史`" @click="openFieldHistory(item, 'objectRecord', '拜访对象记录', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'objectRecord', '拜访对象记录') || '' }}
                            </button>
                          </div>
                          <textarea v-model="item.objectRecord" class="worklog-textarea" :disabled="!visitEditable(item)" placeholder="客户、用户、友商、设计院、集成商等关系记录" />
                        </div>
                        <div class="worklog-field">
                          <div class="worklog-field-label">
                            <span>{{ desktopLayout ? '收获补充' : '商机发现记录' }}</span>
                            <button type="button" class="worklog-history-button" :aria-label="`查看${item.customerName || '当前对象'}的商机发现历史`" @click="openFieldHistory(item, 'discoveries', '商机发现记录', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'discoveries', '商机发现记录') || '' }}
                            </button>
                          </div>
                          <textarea v-model="item.discoveries" class="worklog-textarea" :disabled="!visitEditable(item)" placeholder="新发现的商机、依据、阶段和判断" />
                        </div>
                        <div class="worklog-field">
                          <div class="worklog-field-label">
                            <span>问题风险发现记录</span>
                            <button type="button" class="worklog-history-button" :aria-label="`查看${item.customerName || '当前对象'}的问题风险历史`" @click="openFieldHistory(item, 'problems', '问题风险发现记录', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'problems', '问题风险发现记录') || '' }}
                            </button>
                          </div>
                          <textarea v-model="item.problems" class="worklog-textarea" :disabled="!visitEditable(item)" placeholder="竞品、预算、关键人和关系风险" />
                        </div>
                        <div class="worklog-field">
                          <div class="worklog-field-label">
                            <span>下一步动作</span>
                            <button type="button" class="worklog-history-button" :aria-label="`查看${item.customerName || '当前对象'}的下一步动作历史`" @click="openFieldHistory(item, 'nextActions', '下一步动作', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'nextActions', '下一步动作') || '' }}
                            </button>
                          </div>
                          <textarea v-model="item.nextActions" class="worklog-textarea" :disabled="!visitEditable(item)" placeholder="事项、负责人、截止日期、关联客户或项目" />
                        </div>
                      </div>
                    </div>

                    <div :class="desktopLayout ? 'worklog-profile-group' : 'px-3 py-4'">
                      <h4 :class="desktopLayout ? 'worklog-profile-group-heading' : 'worklog-subheading'">画像补充</h4>

                      <section v-if="!desktopLayout" class="worklog-portrait-section" :aria-labelledby="`worklog-org-${index}`">
                        <div class="worklog-portrait-heading">
                          <h5 :id="`worklog-org-${index}`">经销商组织架构</h5>
                          <button type="button" class="worklog-history-button" @click="openFieldHistory(item, 'dealerOrg', '经销商组织架构', $event)">
                            <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'dealerOrg', '经销商组织架构') || '' }}
                          </button>
                        </div>
                        <div class="worklog-table-scroll">
                          <table class="worklog-structured-table min-w-[720px]">
                            <thead>
                              <tr>
                                <th class="w-[170px]">角色/部门</th>
                                <th>姓名</th>
                                <th>电话</th>
                                <th class="w-[120px]">标签</th>
                                <th class="w-[92px]">操作</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr>
                                <th scope="row">总经理（老板）</th>
                                <td><input v-model="item.dealerOrg.manager.name" class="worklog-table-input" :disabled="!visitEditable(item)" aria-label="总经理姓名" /></td>
                                <td><input v-model="item.dealerOrg.manager.phone" type="tel" class="worklog-table-input" :disabled="!visitEditable(item)" aria-label="总经理电话" /></td>
                                <td>
                                  <select v-model="item.dealerOrg.manager.tag" class="worklog-table-input" :disabled="!visitEditable(item)" aria-label="总经理标签">
                                    <option value="">未标注</option>
                                    <option value="决策人">决策人</option>
                                    <option value="骨干">骨干</option>
                                    <option value="普通">普通</option>
                                  </select>
                                </td>
                                <td class="text-center text-xs text-slate-300">-</td>
                              </tr>
                              <template v-for="department in item.dealerOrg.departments" :key="department.name">
                                <tr>
                                  <th scope="row">{{ department.name }}负责人</th>
                                  <td><input v-model="department.leader.name" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`${department.name}负责人姓名`" /></td>
                                  <td><input v-model="department.leader.phone" type="tel" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`${department.name}负责人电话`" /></td>
                                  <td>
                                    <select v-model="department.leader.tag" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`${department.name}负责人标签`">
                                      <option value="">未标注</option>
                                      <option value="决策人">决策人</option>
                                      <option value="骨干">骨干</option>
                                      <option value="普通">普通</option>
                                    </select>
                                  </td>
                                  <td class="text-center">
                                    <button v-if="visitEditable(item)" type="button" class="worklog-table-action" :aria-label="`为${department.name}增加员工`" @click="addOrgEmployee(department)">
                                      <Plus class="h-3.5 w-3.5" aria-hidden="true" />员工
                                    </button>
                                  </td>
                                </tr>
                                <tr v-for="(employee, employeeIndex) in department.employees" :key="employee.id">
                                  <th scope="row">{{ department.name }}员工 {{ employeeIndex + 1 }}</th>
                                  <td><input v-model="employee.name" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`${department.name}第${employeeIndex + 1}名员工姓名`" /></td>
                                  <td><input v-model="employee.phone" type="tel" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`${department.name}第${employeeIndex + 1}名员工电话`" /></td>
                                  <td>
                                    <select v-model="employee.tag" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`${department.name}第${employeeIndex + 1}名员工标签`">
                                      <option value="">未标注</option>
                                      <option value="决策人">决策人</option>
                                      <option value="骨干">骨干</option>
                                      <option value="普通">普通</option>
                                    </select>
                                  </td>
                                  <td class="text-center">
                                    <button v-if="visitEditable(item)" type="button" class="worklog-icon-button is-danger mx-auto" :aria-label="`删除${department.name}第${employeeIndex + 1}名员工`" @click="removeOrgEmployee(department, employeeIndex)">
                                      <Trash2 class="h-4 w-4" aria-hidden="true" />
                                    </button>
                                  </td>
                                </tr>
                              </template>
                            </tbody>
                          </table>
                        </div>
                        <label v-if="item.dealerOrg.legacyNote" class="worklog-field mt-3">
                          <span>原人员记录</span>
                          <textarea v-model="item.dealerOrg.legacyNote" class="worklog-textarea min-h-[64px]" :disabled="!visitEditable(item)" />
                        </label>
                      </section>

                      <section class="worklog-portrait-section" :id="desktopLayout ? `worklog-section-current-projects-${item.id}` : undefined" :data-worklog-section="desktopLayout ? 'current-projects' : undefined" :aria-labelledby="`worklog-current-projects-${index}`">
                        <div class="worklog-portrait-heading">
                          <h5 :id="`worklog-current-projects-${index}`">本年项目</h5>
                          <div class="flex items-center gap-1.5">
                            <button v-if="!desktopLayout" type="button" class="worklog-history-button" @click="openFieldHistory(item, 'currentYearProjects', '本年项目', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'currentYearProjects', '本年项目') || '' }}
                            </button>
                            <button v-if="visitEditable(item)" type="button" class="worklog-text-button" @click="addProject(item, 'currentYearProjects')">
                              <Plus class="h-3.5 w-3.5" aria-hidden="true" />新增项目
                            </button>
                          </div>
                        </div>
                        <div v-if="!item.currentYearProjects.length" class="worklog-empty-row">暂无本年项目</div>
                        <div v-else class="worklog-table-scroll">
                          <table class="worklog-structured-table worklog-mobile-card-table" style="min-width: 2180px">
                            <thead>
                              <tr>
                                <th v-for="field in PROJECT_FIELDS" :key="field.key" :style="{ width: field.width }">{{ field.label }}</th>
                                <th class="sticky right-0 z-[2] w-[64px] border-l-2 border-l-slate-300 bg-slate-50">操作</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr v-for="(project, projectIndex) in item.currentYearProjects" :key="project.id">
                                <td v-for="field in PROJECT_FIELDS" :key="field.key" :data-label="field.label">
                                  <input v-model="project[field.key]" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`本年第${projectIndex + 1}个项目${field.label}`" />
                                </td>
                                <td class="sticky right-0 border-l-2 border-l-slate-300 bg-white text-center" data-label="操作">
                                  <button v-if="visitEditable(item)" type="button" class="worklog-icon-button is-danger mx-auto" :aria-label="`删除本年第${projectIndex + 1}个项目`" @click="removeProject(item, 'currentYearProjects', projectIndex)">
                                    <Trash2 class="h-4 w-4" aria-hidden="true" />
                                  </button>
                                </td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                      </section>

                      <section class="worklog-portrait-section" :id="desktopLayout ? `worklog-section-historical-projects-${item.id}` : undefined" :data-worklog-section="desktopLayout ? 'historical-projects' : undefined" :aria-labelledby="`worklog-history-projects-${index}`">
                        <div class="worklog-portrait-heading">
                          <h5 :id="`worklog-history-projects-${index}`">历史项目</h5>
                          <div class="flex items-center gap-1.5">
                            <button v-if="!desktopLayout" type="button" class="worklog-history-button" @click="openFieldHistory(item, 'historicalRelatedProjects', '历史项目', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'historicalRelatedProjects', '历史项目') || '' }}
                            </button>
                            <button v-if="visitEditable(item)" type="button" class="worklog-text-button" @click="addProject(item, 'historicalRelatedProjects')">
                              <Plus class="h-3.5 w-3.5" aria-hidden="true" />新增项目
                            </button>
                          </div>
                        </div>
                        <div v-if="!item.historicalRelatedProjects.length" class="worklog-empty-row">暂无历史项目</div>
                        <div v-else class="worklog-table-scroll">
                          <table class="worklog-structured-table worklog-mobile-card-table" style="min-width: 2180px">
                            <thead>
                              <tr>
                                <th v-for="field in PROJECT_FIELDS" :key="field.key" :style="{ width: field.width }">{{ field.label }}</th>
                                <th class="sticky right-0 z-[2] w-[64px] border-l-2 border-l-slate-300 bg-slate-50">操作</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr v-for="(project, projectIndex) in item.historicalRelatedProjects" :key="project.id">
                                <td v-for="field in PROJECT_FIELDS" :key="field.key" :data-label="field.label">
                                  <input v-model="project[field.key]" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`历史第${projectIndex + 1}个项目${field.label}`" />
                                </td>
                                <td class="sticky right-0 border-l-2 border-l-slate-300 bg-white text-center" data-label="操作">
                                  <button v-if="visitEditable(item)" type="button" class="worklog-icon-button is-danger mx-auto" :aria-label="`删除历史第${projectIndex + 1}个项目`" @click="removeProject(item, 'historicalRelatedProjects', projectIndex)">
                                    <Trash2 class="h-4 w-4" aria-hidden="true" />
                                  </button>
                                </td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                      </section>

                      <section class="worklog-portrait-section" :id="desktopLayout ? `worklog-section-dealer-relations-${item.id}` : undefined" :data-worklog-section="desktopLayout ? 'dealer-relations' : undefined" :aria-labelledby="`worklog-relations-${index}`">
                        <div class="worklog-portrait-heading">
                          <h5 :id="`worklog-relations-${index}`">经销商用户关系</h5>
                          <div class="flex items-center gap-1.5">
                            <button v-if="!desktopLayout" type="button" class="worklog-history-button" @click="openFieldHistory(item, 'dealerUserRelations', '经销商用户关系', $event)">
                              <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'dealerUserRelations', '经销商用户关系') || '' }}
                            </button>
                            <button v-if="visitEditable(item)" type="button" class="worklog-text-button" @click="addDealerUserRelation(item)">
                              <Plus class="h-3.5 w-3.5" aria-hidden="true" />新增关系
                            </button>
                          </div>
                        </div>
                        <div v-if="!item.dealerUserRelations.length" class="worklog-empty-row">暂无用户关系</div>
                        <div v-else class="worklog-table-scroll">
                          <table class="worklog-structured-table worklog-mobile-card-table" style="min-width: 1260px">
                            <thead>
                              <tr>
                                <th class="w-[170px]">用户名称</th>
                                <th class="w-[110px]">关系强度</th>
                                <th class="w-[150px]">关系类型</th>
                                <th class="w-[140px]">维护人</th>
                                <th class="w-[120px]">我方进入程度</th>
                                <th class="w-[190px]">关系风险</th>
                                <th class="w-[230px]">备注</th>
                                <th class="sticky right-0 z-[2] w-[64px] border-l-2 border-l-slate-300 bg-slate-50">操作</th>
                              </tr>
                            </thead>
                            <tbody>
                              <tr v-for="(relation, relationIndex) in item.dealerUserRelations" :key="relation.id">
                                <td data-label="用户名称"><input v-model="relation.userName" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条关系用户名称`" /></td>
                                <td data-label="关系强度">
                                  <select v-model="relation.relationshipStrength" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条关系强度`">
                                    <option value="">未填写</option><option value="高">高</option><option value="中">中</option><option value="低">低</option>
                                  </select>
                                </td>
                                <td data-label="关系类型"><input v-model="relation.relationshipType" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条关系类型`" /></td>
                                <td data-label="维护人"><input v-model="relation.maintainer" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条关系维护人`" /></td>
                                <td data-label="我方进入程度">
                                  <select v-model="relation.ourEntryLevel" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条我方进入程度`">
                                    <option value="">未填写</option><option value="高">高</option><option value="中">中</option><option value="低">低</option>
                                  </select>
                                </td>
                                <td data-label="关系风险"><input v-model="relation.relationshipRisk" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条关系风险`" /></td>
                                <td data-label="备注"><input v-model="relation.note" class="worklog-table-input" :disabled="!visitEditable(item)" :aria-label="`第${relationIndex + 1}条关系备注`" /></td>
                                <td class="sticky right-0 border-l-2 border-l-slate-300 bg-white text-center" data-label="操作">
                                  <button v-if="visitEditable(item)" type="button" class="worklog-icon-button is-danger mx-auto" :aria-label="`删除第${relationIndex + 1}条用户关系`" @click="removeDealerUserRelation(item, relationIndex)">
                                    <Trash2 class="h-4 w-4" aria-hidden="true" />
                                  </button>
                                </td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                      </section>

                      <section class="worklog-portrait-section" :id="desktopLayout ? `worklog-section-cooperation-products-${item.id}` : undefined" :data-worklog-section="desktopLayout ? 'cooperation-products' : undefined" :aria-labelledby="`worklog-products-${index}`">
                        <div class="worklog-portrait-heading">
                          <h5 :id="`worklog-products-${index}`">合作产品</h5>
                          <button v-if="!desktopLayout" type="button" class="worklog-history-button" @click="openFieldHistory(item, 'cooperationProducts', '合作产品', $event)">
                            <History class="h-3.5 w-3.5" aria-hidden="true" />历史 {{ historyCount(item, 'cooperationProducts', '合作产品') || '' }}
                          </button>
                        </div>
                        <div v-if="desktopLayout" class="worklog-table-scroll worklog-cooperation-scroll">
                          <table class="worklog-structured-table worklog-cooperation-table" aria-label="合作产品">
                            <colgroup><col style="width:148px" /><col style="width:210px" /><col style="width:210px" /><col style="width:260px" /><col style="width:240px" /></colgroup>
                            <thead><tr><th scope="col" class="worklog-cooperation-sticky">产品</th><th scope="col">合作状态</th><th scope="col">本地竞品</th><th scope="col">原因</th><th scope="col">图片附件</th></tr></thead>
                            <tbody>
                              <tr v-for="product in item.cooperationProducts" :key="product.slotKey">
                                <th scope="row" class="worklog-cooperation-sticky"><strong>{{ product.name }}</strong></th>
                                <td>
                                  <select v-model="product.status" class="worklog-input" :aria-label="`${product.name}合作状态`" :disabled="!visitEditable(item)">
                                    <option value="can">可合作</option>
                                    <option value="cannot">不可合作</option>
                                    <option value="unknown">未确定</option>
                                  </select>
                                </td>
                                <td><input v-model="product.localCompetitor" class="worklog-input" :aria-label="`${product.name}本地竞品`" :disabled="!visitEditable(item)" placeholder="品牌或产品" /></td>
                                <td><textarea v-model="product.reason" class="worklog-textarea min-h-[64px]" :aria-label="`${product.name}原因`" :disabled="!visitEditable(item)" placeholder="合作判断与原因" /></td>
                                <td>
                                  <div class="worklog-cooperation-attachment-cell">
                                    <button v-if="visitEditable(item)" type="button" class="worklog-table-action" :disabled="!exists || uploading" :title="attachmentHint" :aria-label="`上传${product.name}图片附件`" @click="chooseProductAttachments(item, product)">
                                      <LoaderCircle v-if="uploadingSlotKey === product.slotKey" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                                      <Upload v-else class="h-3.5 w-3.5" aria-hidden="true" />
                                      {{ uploadingSlotKey === product.slotKey ? '上传中' : '上传' }}
                                    </button>
                                    <p v-if="!attachmentsForProduct(item, product).length" class="text-xs text-slate-400">暂无附件</p>
                                    <ul v-else class="worklog-cooperation-attachment-list" :aria-label="`${product.name}图片附件`">
                                      <li v-for="attachment in attachmentsForProduct(item, product)" :key="attachment.id">
                                        <Paperclip class="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                                        <button type="button" class="worklog-cooperation-attachment-name" :aria-label="attachment.name" :title="attachment.name" @click="openAttachment(attachment)">{{ formatWorkLogAttachmentName(attachment.name) }}</button>
                                        <button type="button" class="worklog-mini-icon-button" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)"><Download class="h-3.5 w-3.5" aria-hidden="true" /></button>
                                        <template v-if="visitEditable(item)">
                                          <button type="button" class="worklog-mini-icon-button is-danger" :aria-label="`删除${attachment.name}`" @click="requestAttachmentDelete(attachment)"><Trash2 class="h-3.5 w-3.5" aria-hidden="true" /></button>
                                        </template>
                                      </li>
                                    </ul>
                                  </div>
                                </td>
                              </tr>
                            </tbody>
                          </table>
                        </div>
                        <div v-else class="divide-y divide-slate-100 overflow-hidden rounded-md border border-slate-200">
                          <div v-for="product in item.cooperationProducts" :key="product.slotKey" class="worklog-product-row">
                            <div class="min-w-0">
                              <strong class="text-sm text-slate-800">{{ product.name }}</strong>
                              <fieldset class="mt-2">
                                <legend class="sr-only">{{ product.name }}合作状态</legend>
                                <div class="flex flex-wrap gap-1.5">
                                  <label v-for="option in [{ value: 'can', label: '可合作' }, { value: 'cannot', label: '不可合作' }, { value: 'unknown', label: '未确定' }]" :key="option.value" class="worklog-status-option" :class="{ 'is-selected': product.status === option.value, 'is-disabled': !visitEditable(item) }">
                                    <input v-model="product.status" type="radio" class="sr-only" :name="`worklog-product-${item.id}-${product.slotKey}`" :value="option.value" :disabled="!visitEditable(item)" />
                                    <span>{{ option.label }}</span>
                                  </label>
                                </div>
                              </fieldset>
                            </div>
                            <label class="worklog-field">
                              <span>本地竞品</span>
                              <input v-model="product.localCompetitor" class="worklog-input" :disabled="!visitEditable(item)" placeholder="品牌或产品" />
                            </label>
                            <label class="worklog-field">
                              <span>原因</span>
                              <textarea v-model="product.reason" class="worklog-textarea min-h-[64px]" :disabled="!visitEditable(item)" placeholder="合作判断与原因" />
                            </label>
                            <div class="min-w-0">
                              <div class="flex items-center justify-between gap-2">
                                <span class="text-xs font-semibold text-slate-500">附件</span>
                                <button
                                  v-if="visitEditable(item)"
                                  type="button"
                                  class="worklog-table-action"
                                  :disabled="!exists || uploading"
                                  :title="attachmentHint"
                                  :aria-label="`上传${product.name}附件`"
                                  @click="chooseProductAttachments(item, product)"
                                >
                                  <LoaderCircle v-if="uploadingSlotKey === product.slotKey" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                                  <Upload v-else class="h-3.5 w-3.5" aria-hidden="true" />
                                  {{ uploadingSlotKey === product.slotKey ? '上传中' : '上传' }}
                                </button>
                              </div>
                              <p v-if="!attachmentsForProduct(item, product).length" class="mt-2 text-xs text-slate-400">暂无附件</p>
                              <ul v-else class="mt-2 space-y-1.5" :aria-label="`${product.name}附件`">
                                <li v-for="attachment in attachmentsForProduct(item, product)" :key="attachment.id" class="flex min-w-0 items-center gap-1.5 rounded border border-slate-200 bg-slate-50 px-2 py-1.5">
                                  <Paperclip class="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden="true" />
                                  <span class="min-w-0 flex-1 truncate text-xs text-slate-600" :title="attachment.name">{{ attachment.name }}</span>
                                  <button type="button" class="worklog-mini-icon-button" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)">
                                    <Download class="h-3.5 w-3.5" aria-hidden="true" />
                                  </button>
                                  <template v-if="visitEditable(item)">
                                    <button v-if="attachmentDeleteId !== attachment.id" type="button" class="worklog-mini-icon-button is-danger" :aria-label="`删除${attachment.name}`" @click="attachmentDeleteId = attachment.id">
                                      <Trash2 class="h-3.5 w-3.5" aria-hidden="true" />
                                    </button>
                                    <div v-else class="flex items-center gap-1">
                                      <button type="button" class="h-6 rounded bg-rose-600 px-1.5 text-[11px] font-semibold text-white" @click="confirmDeleteAttachment">确认</button>
                                      <button type="button" class="h-6 rounded bg-slate-200 px-1.5 text-[11px] font-semibold text-slate-600" @click="attachmentDeleteId = ''">取消</button>
                                    </div>
                                  </template>
                                </li>
                              </ul>
                            </div>
                          </div>
                        </div>
                      </section>
                    </div>

                    <div :id="desktopLayout ? `worklog-section-customer-rating-${item.id}` : undefined" :data-worklog-section="desktopLayout ? 'customer-rating' : undefined" :class="desktopLayout ? 'worklog-profile-group' : 'px-3 py-4'">
                      <h4 class="worklog-subheading">客户评级</h4>
                      <div class="mt-3 grid gap-3 md:grid-cols-2">
                        <label class="worklog-field">
                          <span>业务员评级</span>
                          <select v-model="item.salesRating" class="worklog-input" :disabled="!visitEditable(item)">
                            <option value="">未评级</option>
                            <option v-for="option in SALES_RATING_OPTIONS" :key="option" :value="option">{{ option }}</option>
                          </select>
                        </label>
                        <label class="worklog-field">
                          <span>下次复评</span>
                          <input v-model="item.nextReviewDate" type="date" class="worklog-input" :disabled="!visitEditable(item)" />
                        </label>
                      </div>
                      <div v-if="desktopLayout" class="mt-3 worklog-table-scroll">
                        <table class="worklog-structured-table worklog-rating-table" aria-label="客户评级维度">
                          <colgroup><col class="worklog-rating-name-col" /><col class="worklog-rating-score-col" /><col /></colgroup>
                          <thead><tr><th scope="col">评级维度</th><th scope="col">评级</th><th scope="col">评级依据</th></tr></thead>
                          <tbody>
                            <tr v-for="([key, label]) in SCORE_DIMENSIONS" :key="key">
                              <th scope="row">{{ label }}</th>
                              <td>
                                <select v-model="item.ratingScores[key]" class="worklog-input" :aria-label="`${label}评级`" :disabled="!visitEditable(item)">
                                  <option value="">未填写</option>
                                  <option v-for="option in DIMENSION_RATING_OPTIONS" :key="option" :value="option">{{ option }}</option>
                                </select>
                              </td>
                              <td><textarea v-model="item.ratingScores.reasons[key]" class="worklog-rating-reason" :aria-label="`${label}评级依据`" :disabled="!visitEditable(item)" rows="1" /></td>
                            </tr>
                            <tr v-for="(dimension, dimensionIndex) in item.customDimensions" :key="dimension.id" class="worklog-rating-custom-row">
                              <td><div class="worklog-rating-custom-name"><input v-model="dimension.name" class="worklog-input" :disabled="!visitEditable(item)" :aria-label="`第${dimensionIndex + 1}个调查维度名称`" placeholder="调查维度" /><button v-if="visitEditable(item)" type="button" class="worklog-icon-button is-danger" :aria-label="`删除第${dimensionIndex + 1}个调查维度`" @click="removeDimension(item, dimensionIndex)"><Trash2 class="h-4 w-4" aria-hidden="true" /></button></div></td>
                              <td><select v-model="dimension.rating" class="worklog-input" :disabled="!visitEditable(item)" :aria-label="`第${dimensionIndex + 1}个调查维度评级`"><option value="">未填写</option><option v-for="option in DIMENSION_RATING_OPTIONS" :key="option" :value="option">{{ option }}</option></select></td>
                              <td><textarea v-model="dimension.value" class="worklog-rating-reason" :disabled="!visitEditable(item)" :aria-label="`第${dimensionIndex + 1}个调查维度依据`" rows="1" /></td>
                            </tr>
                            <tr v-if="item.ratingReason" class="worklog-rating-legacy-row">
                              <th scope="row">历史总评级依据</th><td>—</td><td><textarea v-model="item.ratingReason" class="worklog-rating-reason" :disabled="!visitEditable(item)" aria-label="历史总评级依据" rows="1" /></td>
                            </tr>
                            <tr v-if="visitEditable(item)" class="worklog-rating-add-row" @click="addDimension(item)">
                              <td colspan="3"><button type="button" @click.stop="addDimension(item)"><Plus class="h-3.5 w-3.5" aria-hidden="true" />增加维度</button></td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                      <fieldset v-else class="mt-3">
                        <legend class="text-xs font-semibold text-slate-600">评级维度</legend>
                        <div class="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                          <label v-for="([key, label]) in SCORE_DIMENSIONS" :key="key" class="worklog-field">
                            <span>{{ label }}</span>
                            <select v-model="item.ratingScores[key]" class="worklog-input" :disabled="!visitEditable(item)">
                              <option value="">未填写</option>
                              <option v-for="option in DIMENSION_RATING_OPTIONS" :key="option" :value="option">{{ option }}</option>
                            </select>
                          </label>
                        </div>
                      </fieldset>
                      <label v-if="!desktopLayout" class="worklog-field mt-3">
                        <span>评级依据</span>
                        <textarea v-model="item.ratingReason" class="worklog-textarea" :disabled="!visitEditable(item)" placeholder="说明评级判断依据" />
                      </label>
                    </div>

                    <div v-if="!desktopLayout" class="px-3 py-4">
                      <div class="flex items-center justify-between gap-3">
                        <h4 class="worklog-subheading">自定义调查维度</h4>
                        <button v-if="visitEditable(item)" type="button" class="worklog-text-button" @click="addDimension(item)">
                          <Plus class="h-3.5 w-3.5" aria-hidden="true" />增加维度
                        </button>
                      </div>
                      <div v-if="!item.customDimensions.length" class="mt-3 rounded-md border border-dashed border-slate-200 px-3 py-4 text-center text-xs text-slate-400">暂无自定义维度</div>
                      <div v-else class="mt-3 space-y-2">
                        <div v-for="(dimension, dimensionIndex) in item.customDimensions" :key="dimension.id" class="grid gap-2 sm:grid-cols-[minmax(120px,0.8fr)_minmax(180px,1.7fr)_36px]">
                          <input v-model="dimension.name" class="worklog-input" :disabled="!visitEditable(item)" :aria-label="`第${dimensionIndex + 1}个调查维度名称`" placeholder="调查维度" />
                          <input v-model="dimension.value" class="worklog-input" :disabled="!visitEditable(item)" :aria-label="`第${dimensionIndex + 1}个调查维度内容`" placeholder="记录内容" />
                          <button v-if="visitEditable(item)" type="button" class="worklog-icon-button is-danger" :aria-label="`删除第${dimensionIndex + 1}个调查维度`" @click="removeDimension(item, dimensionIndex)">
                            <Trash2 class="h-4 w-4" aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                    </div>
                    </div>
                  </div>
                  </div>
                  <div v-if="desktopLayout && errorMessage" class="worklog-visit-error" role="alert">{{ errorMessage }}</div>
                  <footer v-if="desktopLayout && canEdit" class="worklog-visit-foot">
                    <button type="button" class="worklog-visit-completeness-link" aria-label="企业信息完善度，去完善" aria-haspopup="dialog" :disabled="!item.customerId || !companyRatingRef || saving || uploading || companyRatingRef.busy" @click="companyRatingRef?.openDetail($event)">
                      <span>企业信息 <strong>{{ companyRatingRef?.completenessText || '—' }}</strong></span><span class="worklog-visit-completeness-action">【去完善】</span>
                    </button>
                    <button type="button" class="worklog-primary-button" :disabled="saving || uploading || companyRatingRef?.busy" @click="saveVisitAndClose(item)"><Save v-if="canEdit" class="h-4 w-4" aria-hidden="true" />{{ saving || companyRatingRef?.busy ? '保存中…' : canEdit ? '保存' : '返回客户列表' }}</button>
                  </footer>
                  </div>
                  </div>
                  </Teleport>
                  </template>
                </component>
                </div>
              </div>
              <div v-if="desktopLayout" class="worklog-field worklog-activity-notes" :class="{ 'is-readonly': !canEdit }">
                <div class="worklog-daily-heading">
                  <label for="worklog-daily-notes">当日小记<span class="worklog-required-mark" aria-label="必填">*</span></label>
                  <CrmWorkLogVoiceButton />
                </div>
                <PlatformRichTextEditor editor-id="worklog-daily-notes" :model-value="draft.otherText" aria-label="当日小记" required :invalid="!!dailyNotesError" :aria-describedby="dailyNotesError ? 'worklog-daily-notes-error' : ''" :disabled="!canEdit || saving || uploading" :show-toolbar="canEdit" :show-paste-button="false" placeholder="记录当天的市场信息、协调事项或需要跟进的问题" @update:model-value="updateDailyNotes" />
                <small v-if="dailyNotesError" id="worklog-daily-notes-error" role="alert" class="text-red-600">{{ dailyNotesError }}</small>
              </div>
            </section>

            <section v-show="!desktopLayout || draft.reportTargets.length" class="worklog-section" :class="{ 'worklog-module': desktopLayout }" aria-labelledby="worklog-other-heading">
              <div class="worklog-section-heading">
                <h3 id="worklog-other-heading">{{ desktopLayout ? '上报记录' : '当天其他事项' }} <span v-if="desktopLayout && draft.reportTargets.some(row => !row.readAt)" class="worklog-unread-badge">上报未读 {{ draft.reportTargets.filter(row => !row.readAt).length }}</span></h3>
                <button v-if="!desktopLayout && canEdit && !editingSummary" type="button" class="worklog-secondary-button" @click="editingSummary = true">编辑</button>
                <button v-else-if="summaryEditable && !desktopLayout" type="button" class="worklog-primary-button" :disabled="saving" @click="saveSection('summary')">保存公共信息</button>
              </div>
              <label v-if="!desktopLayout" class="worklog-field">
                <span>事项记录</span>
                <textarea v-model="draft.otherText" class="worklog-textarea min-h-[110px]" :disabled="!summaryEditable" placeholder="填写当天其他需要记录或跟进的事项" data-ai-field="work-log.other-text" />
              </label>

              <div v-if="!desktopLayout" class="mt-4 border-t border-slate-100 pt-4">
                <div class="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h4 class="worklog-subheading">附件</h4>
                    <p class="mt-0.5 text-xs text-slate-400">{{ attachmentHint }}</p>
                  </div>
                  <input ref="fileInputRef" type="file" multiple class="sr-only" @change="uploadAttachments" />
                  <button type="button" class="worklog-secondary-button" :disabled="!canEdit || (!desktopLayout && !exists) || uploading || saving" data-ai-action="work-log.attachment.upload" @click="chooseAttachments">
                    <LoaderCircle v-if="uploading" class="h-4 w-4 animate-spin" aria-hidden="true" />
                    <Upload v-else class="h-4 w-4" aria-hidden="true" />
                    {{ uploading ? '上传中...' : '上传附件' }}
                  </button>
                </div>
                <div v-if="!generalAttachments.length" class="mt-3 rounded-md border border-dashed border-slate-200 px-3 py-5 text-center text-xs text-slate-400">暂无附件</div>
                <ul v-else class="mt-3 divide-y divide-slate-100 rounded-md border border-slate-200" aria-label="工作日志附件">
                  <li v-for="attachment in generalAttachments" :key="attachment.id" class="flex items-center gap-3 px-3 py-2.5">
                    <Paperclip class="h-4 w-4 shrink-0 text-slate-400" aria-hidden="true" />
                    <div class="min-w-0 flex-1">
                      <p class="truncate text-sm font-medium text-slate-700" :title="attachment.name">{{ attachment.name }}</p>
                      <p class="mt-0.5 text-[11px] text-slate-400">{{ formatFileSize(attachment.size) || '大小未知' }} · {{ displayDateTime(attachment.uploadedAt) }}</p>
                    </div>
                    <button type="button" class="worklog-icon-button" :aria-label="`下载${attachment.name}`" @click="downloadAttachment(attachment)">
                      <Download class="h-4 w-4" aria-hidden="true" />
                    </button>
                    <template v-if="canEdit">
                      <button v-if="attachmentDeleteId !== attachment.id" type="button" class="worklog-icon-button is-danger" :aria-label="`删除${attachment.name}`" @click="attachmentDeleteId = attachment.id">
                        <Trash2 class="h-4 w-4" aria-hidden="true" />
                      </button>
                      <div v-else class="flex items-center gap-1">
                        <button type="button" class="h-7 rounded bg-rose-600 px-2 text-xs font-semibold text-white hover:bg-rose-700" @click="confirmDeleteAttachment">确认</button>
                        <button type="button" class="h-7 rounded bg-slate-100 px-2 text-xs font-semibold text-slate-600 hover:bg-slate-200" @click="attachmentDeleteId = ''">取消</button>
                      </div>
                    </template>
                  </li>
                </ul>
              </div>
            </section>
            <Teleport to="#worklog-public-report-slot" :disabled="!desktopLayout" defer>
            <section :class="{ 'worklog-public-report': desktopLayout, 'worklog-section': !desktopLayout }" :aria-labelledby="desktopLayout ? 'worklog-other-heading' : 'worklog-report-heading'">
              <div v-if="!desktopLayout" class="worklog-section-heading">
                <h3 id="worklog-report-heading">上报与回复</h3>
              </div>
              <div :class="{ 'worklog-report-options': desktopLayout }">
              <label v-if="!desktopLayout && summaryEditable" class="worklog-field worklog-report-people">
                <span>上报对象</span>
                <CrmSearchableMultiSelect
                  :model-value="reportSelectedIds"
                  :fixed-values="protectedReportIds"
                  :options="employeeSelectOptions"
                  :employee-directory="reportCandidatePeople"
                  placeholder="选择上报对象"
                  search-placeholder="搜索姓名"
                  empty-text="无匹配人员"
                  aria-label="工作日志上报对象"
                  :disabled="saving || uploading"
                  @update:model-value="updateReportTargets"
                />
              </label>
              <div v-else-if="desktopLayout && draft.reportTargets.length" class="worklog-report-chips"><span v-for="target in draft.reportTargets" :key="target.userId">{{ target.userName }} · {{ target.readAt ? '已读' : '未读' }}</span></div>
              </div>
              <p v-if="protectedReportHint" id="worklog-report-protected" class="mt-2 text-xs text-slate-500">{{ protectedReportHint }}</p>
              <p v-if="!desktopLayout && !summaryEditable && !draft.reportTargets.length" class="rounded-md border border-dashed border-slate-200 px-3 py-5 text-center text-xs text-slate-400">未选择上报对象</p>

              <div v-if="draft.reportTargets.length" class="mt-3 divide-y divide-slate-100 rounded-md border border-slate-200">
                <component :is="desktopLayout ? 'details' : 'article'" v-for="target in draft.reportTargets" :key="target.userId" class="px-3 py-3">
                  <summary v-if="desktopLayout" class="worklog-process-summary">上报记录 · {{ target.userName }} · {{ target.readAt ? '已读' : '未读' }}</summary>
                  <div class="flex flex-wrap items-center gap-2">
                    <UserRound class="h-4 w-4 text-slate-400" aria-hidden="true" />
                    <strong class="text-sm text-slate-800">{{ target.userName || reportUserName(target.userId) }}</strong>
                    <span class="rounded px-1.5 py-0.5 text-[11px] font-medium" :class="target.readAt ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'">{{ target.readAt ? '已读' : '未读' }}</span>
                    <span v-if="target.readAt" class="text-[11px] text-slate-400">{{ displayDateTime(target.readAt) }}</span>
                  </div>
                  <p v-if="desktopLayout && target.ownerOpinion" class="mt-2 whitespace-pre-wrap text-xs leading-5 text-slate-500">原上报意见：{{ target.ownerOpinion }}</p>
                  <div v-if="!desktopLayout" class="mt-3 grid gap-3 md:grid-cols-2">
                    <label class="worklog-field">
                      <span>上报人回复意见</span>
                      <textarea
                        v-model="replyDrafts[target.userId]"
                        class="worklog-textarea"
                        :disabled="!target.currentViewer"
                        :placeholder="target.currentViewer ? '填写处理意见或要求' : '等待对方回复'"
                        :aria-label="`${target.userName || reportUserName(target.userId)}的回复意见`"
                      />
                      <button
                        v-if="target.currentViewer"
                        type="button"
                        class="worklog-secondary-button mt-2 self-end"
                        :disabled="!text(replyDrafts[target.userId]) || replySaving[target.userId]"
                        :data-ai-action="`work-log.report.${target.userId}.reply`"
                        @click="submitReply(target)"
                      >
                        <LoaderCircle v-if="replySaving[target.userId]" class="h-4 w-4 animate-spin" aria-hidden="true" />
                        <MessageSquare v-else class="h-4 w-4" aria-hidden="true" />
                        {{ replySaving[target.userId] ? '提交中...' : '提交回复' }}
                      </button>
                    </label>
                    <label class="worklog-field">
                      <span>我的意见</span>
                      <textarea v-model="target.ownerOpinion" class="worklog-textarea" :disabled="desktopLayout ? !canEdit : !summaryEditable" placeholder="补充执行情况或后续意见" />
                    </label>
                  </div>
                  <p v-if="!desktopLayout && target.reply" class="mt-2 text-xs leading-5 text-slate-500">最近回复：{{ target.reply }}<span v-if="target.repliedAt"> · {{ displayDateTime(target.repliedAt) }}</span></p>
                </component>
              </div>
            </section>
            </Teleport>
            <CrmWorkLogAttendance v-if="desktopLayout" v-model="draft.attendanceExplanation" :employee-user-id="employeeUserId" :work-date="workDate" :editable="canEdit" :busy="saving || uploading" :revision="revision" evidence-only class="worklog-module worklog-attendance-module" @photo-preview-change="attendancePhotoPreviewOpen = $event" />
            <div v-if="desktopLayout" id="worklog-public-report-slot"></div>
          </form>
        </main>

        <section v-if="recordTabsEnabled" v-show="recordTab === 'attendance'" id="crm-record-panel-attendance" role="tabpanel" aria-labelledby="crm-record-tab-attendance" tabindex="0" class="min-h-0 flex-1 overflow-y-auto bg-slate-50 p-5" style="scrollbar-width: thin">
          <slot name="attendance-records" />
        </section>

        <footer v-if="draft && (!desktopLayout || isOwnLog)" v-show="logPanelVisible" class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-white px-4 py-3 sm:px-5" :class="{ 'worklog-footer-desktop': desktopLayout }">
          <div class="min-w-0 text-xs text-slate-400">
            <span v-if="desktopLayout">{{ draft.submitted ? '已提交' : '未提交' }}<template v-if="draft.updatedAt"> · 最后更新 {{ displayDateTime(draft.updatedAt) }}</template></span>
            <span v-else-if="draft.updatedAt">{{ draft.submitted ? '已提交' : '草稿' }} · 最后更新 {{ displayDateTime(draft.updatedAt) }}</span>
            <span v-else>尚未保存</span>
          </div>
          <div class="flex items-center gap-2" :class="desktopLayout ? 'justify-self-center' : 'ml-auto'">
            <button v-if="canDelete" type="button" class="worklog-danger-button" data-ai-action="work-log.delete" @click="openDeleteConfirm($event)">
              <Trash2 class="h-4 w-4" aria-hidden="true" />删除
            </button>
            <button v-if="!desktopLayout" type="button" class="worklog-secondary-button" @click="requestClose">关闭</button>
            <template v-if="desktopLayout && draft.submitted && canEditLog">
              <template v-if="editingSubmitted">
                <button type="button" class="worklog-secondary-button" :disabled="saving || uploading || commentsRef?.busy" data-ai-action="work-log.cancel-edit" @click="cancelSubmittedEdit">取消</button>
                <button type="button" class="worklog-primary-button" :disabled="saving || uploading || commentsRef?.busy" data-ai-action="work-log.save" @click="saveWholeLog(false)"><LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" aria-hidden="true" /><Save v-else class="h-4 w-4" aria-hidden="true" />{{ saving ? '保存中…' : '保存' }}</button>
              </template>
              <button v-else type="button" class="worklog-primary-button" :disabled="saving || uploading || commentsRef?.busy" data-ai-action="work-log.edit" @click="startSubmittedEdit"><Pencil class="h-4 w-4" aria-hidden="true" />编辑</button>
            </template>
            <template v-else-if="canEdit">
              <button v-if="!desktopLayout || !draft.submitted" type="button" class="worklog-secondary-button" :disabled="saving || uploading || commentsRef?.busy" data-ai-action="work-log.save" @click="saveWholeLog(false)">
                <Save class="h-4 w-4" aria-hidden="true" />保存
              </button>
              <button type="button" class="worklog-primary-button" :disabled="saving || uploading || commentsRef?.busy" data-ai-action="work-log.submit" @click="saveWholeLog(true)">
                <LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" aria-hidden="true" />
                {{ saving ? '处理中...' : '提交' }}
              </button>
            </template>
          </div>
        </footer>
      </aside>
      <CrmLogCommentDialog v-if="activityCommentDialog" :title="activityCommentDialog.title"
        :busy="activityCommentsRef?.busy" @close="closeActivityComments()">
        <p class="worklog-entry-comment-context">{{ employeeName }} · {{ workDate }}</p>
        <div v-if="activityCommentDiscard" role="alert" class="worklog-entry-comment-confirm">
          <span>评论尚未发布，是否放弃？</span>
          <button type="button" @click="activityCommentDiscard = false">继续填写</button>
          <button type="button" @click="activityCommentsRef?.discardDraft(); finishActivityComments()">放弃并关闭</button>
        </div>
        <CrmWorkLogComments ref="activityCommentsRef" side-panel in-dialog :view-only="activityCommentDialog.viewOnly" :allow-preview="false" heading="评论记录"
          :employee-user-id="employeeUserId" :employee-name="employeeName" :work-date="workDate"
          :activity-key="activityCommentDialog.key" :focus-comment-id="activityCommentDialog.target?.id"
          :revision="revision" :active="!activityCommentDiscard" @loaded="updateActivityCommentCounts"
          @published="commentsRef?.reload(); emit('status-change', $event)" />
        <template v-if="activityCommentDialog.target" #footer>
          <button class="worklog-entry-comment" type="button" :disabled="activityCommentsRef?.busy" @click="closeActivityComments(true)">
            <ChevronLeft :size="15" aria-hidden="true" />返回评论列表
          </button>
        </template>
      </CrmLogCommentDialog>

      <component v-if="desktopLayout && opportunityDetail" :is="opportunityDetail.component" :key="opportunityDetail.id" drawer-only sub-page="crm-opportunity-list" :initial-opportunity-id="opportunityDetail.id" :crm-permission="opportunityDetail.permission" :crm-departments="opportunityDetail.permission.crmDepartments || []" :enabled-crm-departments="opportunityDetail.permission.enabledCrmDepartments || []" @detail-open-change="relatedOpportunityOpenChanged" @detail-open-error="relatedOpportunityOpenFailed" />

      <CrmWorkLogVisitHistory v-if="desktopLayout && visitHistoryCustomer" :customer-id="visitHistoryCustomer.id" :customer-name="visitHistoryCustomer.name" @close="visitHistoryCustomer = null" @loaded="updateCustomerVisitCount" />

      <div v-if="desktopLayout && submitDialogOpen" class="worklog-submit-mask" data-crm-overlay v-backdrop-dismiss="closeSubmitDialog">
        <section ref="submitDialogRef" role="dialog" aria-modal="true" aria-labelledby="worklog-submit-title" aria-describedby="worklog-submit-hint worklog-submit-warning" tabindex="-1" class="worklog-submit-dialog" :aria-busy="saving" @click.stop>
          <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
            <h3 id="worklog-submit-title" class="text-base font-semibold text-slate-950">提交工作日志</h3>
            <button type="button" class="worklog-icon-button" aria-label="关闭提交工作日志" :disabled="saving" @click="closeSubmitDialog"><X class="h-4 w-4" aria-hidden="true" /></button>
          </header>
          <div class="space-y-3 p-4">
            <div class="worklog-field">
              <span>上报人员</span>
              <CrmSearchableMultiSelect v-model="pendingReportIds" :fixed-values="protectedReportIds" :options="employeeSelectOptions" :employee-directory="reportCandidatePeople" placeholder="选择上报人员（可不选）" search-placeholder="搜索姓名、拼音或ID" empty-text="无匹配人员" aria-label="上报人员" :disabled="saving" />
            </div>
            <p id="worklog-submit-hint" class="text-xs text-slate-500">可多选，不选择人员则不上报。</p>
            <p id="worklog-submit-warning" class="text-xs font-medium text-amber-700">提交后默认只读，可通过底部“编辑”修改并保存。</p>
            <p v-if="protectedReportHint" class="text-xs text-slate-500">{{ protectedReportHint }}</p>
            <p v-if="submitError" role="alert" class="text-sm text-red-600">{{ submitError }}</p>
          </div>
          <footer class="flex justify-center gap-2 border-t border-slate-200 px-4 py-3">
            <button type="button" class="worklog-secondary-button" :disabled="saving" @click="closeSubmitDialog">取消</button>
            <button type="button" class="worklog-primary-button" :disabled="saving" data-ai-action="work-log.submit.confirm" @click="confirmSubmit"><LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" aria-hidden="true" />{{ saving ? '提交中…' : '提交' }}</button>
          </footer>
        </section>
      </div>

      <PlatformConfirmDialog :open="Boolean(onlineRemoveItem)" title="移除线上交流？" message="将移除这条线上交流及其登记内容，不会删除客户或打卡记录。" confirm-text="确认移除" :busy="saving" :error="errorMessage" @cancel="onlineRemoveItem = null" @confirm="removeOnlineActivity" />

      <div v-if="contactManagerItem" class="worklog-gain-mask" data-crm-overlay v-backdrop-dismiss="() => contactManagerRef?.requestClose()">
        <CrmWorkLogContactManager ref="contactManagerRef" :employee-user-id="employeeUserId" :work-date="workDate" :item="contactManagerItem" :inert="discardConfirmOpen" @close="closeContactManager" @confirm="openDiscardConfirm" @saved="contactsManaged" />
      </div>
      <div v-if="fieldHistoryDialog" class="fixed inset-0 z-[280] flex items-center justify-center bg-slate-950/60 px-4 py-8" data-crm-overlay v-backdrop-dismiss="closeFieldHistory">
        <section
          ref="fieldHistoryDialogRef"
          role="dialog"
          aria-modal="true"
          aria-labelledby="worklog-field-history-title"
          tabindex="-1"
          data-testid="crm.work-log.field-history"
          class="flex max-h-full w-[620px] max-w-full flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-2xl"
          @click.stop
        >
          <header class="flex shrink-0 items-center gap-3 border-b border-slate-200 px-4 py-3">
            <div class="min-w-0 flex-1">
              <h3 id="worklog-field-history-title" class="text-sm font-semibold text-slate-950">{{ fieldHistoryDialog.label === '全部' ? '历史记录' : `历史记录 · ${fieldHistoryDialog.label}` }}</h3>
              <p class="mt-0.5 truncate text-xs text-slate-500">{{ fieldHistoryDialog.customerName || '未选择对象' }} · {{ fieldHistoryDialog.records.length }} 条</p>
            </div>
            <button ref="fieldHistoryCloseButtonRef" type="button" class="worklog-icon-button" aria-label="关闭历史记录" @click="closeFieldHistory">
              <X class="h-4 w-4" aria-hidden="true" />
            </button>
          </header>
          <div class="min-h-0 flex-1 overflow-y-auto bg-slate-50 p-4">
            <p v-if="!fieldHistoryDialog.records.length" class="rounded-md border border-dashed border-slate-300 bg-white px-4 py-10 text-center text-sm text-slate-400">
              {{ fieldHistoryDialog.customerName ? '暂无历史记录' : '选择对象后显示历史记录' }}
            </p>
            <ol v-else class="space-y-3">
              <li v-for="(record, recordIndex) in fieldHistoryDialog.records" :key="`${record.date}-${record.source}-${recordIndex}`" class="rounded-md border border-slate-200 bg-white p-3">
                <div class="flex items-center justify-between gap-3 border-b border-slate-100 pb-2">
                  <strong class="text-xs font-semibold text-slate-800">{{ record.date || '-' }}</strong>
                  <span class="text-[11px] text-slate-400">{{ record.source }}</span>
                </div>
                <dl class="mt-2 space-y-2">
                  <div v-for="(line, lineIndex) in record.lines" :key="lineIndex" class="grid gap-1 sm:grid-cols-[112px_minmax(0,1fr)]">
                    <dt class="text-xs font-medium text-slate-500">{{ line.label || fieldHistoryDialog.label }}</dt>
                    <dd class="whitespace-pre-wrap break-words text-xs leading-5 text-slate-700">{{ line.value || '-' }}</dd>
                  </div>
                </dl>
              </li>
            </ol>
          </div>
          <footer class="flex shrink-0 justify-end border-t border-slate-200 bg-white px-4 py-3">
            <button type="button" class="worklog-secondary-button" @click="closeFieldHistory">关闭</button>
          </footer>
        </section>
      </div>

      <div v-if="discardConfirmOpen" class="fixed inset-0 z-[300] flex items-center justify-center bg-slate-950/60 px-4" data-crm-overlay v-backdrop-dismiss="cancelDiscardConfirm">
        <section
          ref="discardDialogRef"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="worklog-discard-title"
          tabindex="-1"
          data-testid="crm.work-log.discard-confirm"
          class="w-[400px] max-w-full rounded-lg border border-slate-200 bg-white p-5 shadow-2xl"
          @click.stop
        >
          <h3 id="worklog-discard-title" class="text-sm font-semibold text-slate-950">是否放弃修改</h3>
          <p class="mt-2 text-xs leading-5 text-slate-500">当前工作日志存在未保存的修改，放弃后这些内容不会保留。</p>
          <div class="mt-5 flex justify-end gap-2">
            <button ref="discardContinueButtonRef" type="button" class="worklog-primary-button" data-ai-action="work-log.discard.cancel" @click="cancelDiscardConfirm">继续编辑</button>
            <button type="button" class="worklog-danger-button is-solid" data-ai-action="work-log.discard.confirm" @click="confirmDiscard">确认放弃</button>
          </div>
        </section>
      </div>

      <div v-if="deleteConfirmOpen" class="fixed inset-0 z-[300] flex items-center justify-center bg-slate-950/60 px-4" data-crm-overlay v-backdrop-dismiss="cancelDeleteConfirm">
        <section
          ref="deleteDialogRef"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="worklog-delete-title"
          tabindex="-1"
          data-testid="crm.work-log.delete-confirm"
          class="w-[400px] max-w-full rounded-lg border border-slate-200 bg-white p-5 shadow-2xl"
          @click.stop
        >
          <h3 id="worklog-delete-title" class="text-sm font-semibold text-slate-950">确认删除工作日志</h3>
          <p class="mt-2 text-xs leading-5 text-slate-500">删除后当天日志内容及上报记录将不可恢复。</p>
          <div class="mt-5 flex justify-end gap-2">
            <button ref="deleteCancelButtonRef" type="button" class="worklog-secondary-button" data-ai-action="work-log.delete.cancel" @click="cancelDeleteConfirm">取消</button>
            <button type="button" class="worklog-danger-button is-solid" :disabled="deleting" data-ai-action="work-log.delete.confirm" @click="confirmDelete">
              {{ deleting ? '删除中...' : '确认删除' }}
            </button>
          </div>
        </section>
      </div>
    </div>
    <PlatformConfirmDialog
      :open="open && desktopLayout && Boolean(attachmentDeleteId)"
      title="确认删除图片附件"
      :message="attachmentDeleteMessage"
      confirm-text="确认删除"
      :busy="attachmentDeleteBusy"
      :error="attachmentDeleteError"
      @cancel="cancelAttachmentDelete"
      @confirm="confirmDeleteAttachment"
    />
    <PlatformImagePreviewDialog :open="open && Boolean(attachmentPreviewSource)" :source="attachmentPreviewSource" @close="closeAttachmentPreview" />
  </Teleport>
</template>

<style scoped>
.worklog-prototype,.worklog-visit-mask,.worklog-gain-mask {
  --worklog-accent: var(--mj-primary, #2563eb); --worklog-ink: #1d4ed8; --worklog-soft: #f8fafc; --worklog-border: #e2e8f0;
}
.worklog-prototype {
  --worklog-content-inset: 16px;
  --worklog-module-gap: 16px;
  --worklog-customer-row-height: 44px;
  --worklog-customer-header-height: 34px;
  --worklog-control-height: var(--mj-control-height, 36px);
  --worklog-control-radius: var(--mj-control-radius, 8px);
  align-items: center; justify-content: center; padding: 32px;
}
.worklog-prototype > aside { width: min(92vw, 920px); height: min(88vh, 900px); max-width: calc(100vw - 64px); max-height: calc(100vh - 64px); min-width: 680px; min-height: 520px; border: 1px solid #e2e8f0; border-radius: 12px; resize: both; }
.worklog-prototype > aside > header { cursor: move; padding: var(--worklog-content-inset); }
.worklog-header-icon { display: grid; width: 40px; height: 40px; flex: 0 0 40px; place-items: center; border-radius: 50%; background: #eff6ff; color: var(--worklog-accent); }
.worklog-prototype.worklog-record-drawer { align-items: stretch; justify-content: flex-end; padding: 0; }
.worklog-prototype.worklog-record-drawer > aside { width: var(--worklog-main-width,66.666667vw); height: 100%; max-width: 100%; max-height: 100%; min-width: 0; min-height: 0; overflow:visible; border: 0; border-left: 1px solid var(--worklog-border); border-radius: 0; resize: none; animation-duration: 220ms; }
.worklog-record-drawer > aside > header { cursor: default; }
.worklog-drawer-resize { position:absolute; inset:0 auto 0 -4px; z-index:2; width:8px; cursor:col-resize; touch-action:none; }
.worklog-drawer-resize::after { position:absolute; inset:0 3px; content:''; background:transparent; transition:background-color 120ms ease; }
.worklog-drawer-resize:hover::after,.worklog-drawer-resize:focus-visible::after,.is-resizing .worklog-drawer-resize::after { background:var(--worklog-accent); }
.worklog-drawer-resize:focus-visible { outline:2px solid var(--worklog-accent); outline-offset:-2px; }
.worklog-record-drawer.is-resizing { cursor:col-resize; user-select:none; }
.worklog-comments-drawer { position:absolute; inset:0 100% 0 auto; width:var(--worklog-comments-width); min-width:0; overflow:hidden; background:var(--mj-surface,#fff); border-left:1px solid var(--worklog-border); border-right:1px solid var(--worklog-border); box-shadow:-12px 0 28px rgb(15 23 42 / .1); }
.worklog-comments-drawer:focus { outline:none; }
.worklog-prototype .worklog-comments-drawer :deep(.worklog-comments-module) { min-height:100%; border:0; border-radius:0; box-shadow:none; }
.worklog-comment-tab { position:absolute; top:50%; right:100%; z-index:3; display:flex; width:var(--worklog-comment-tab-width); min-height:104px; flex-direction:column; align-items:center; justify-content:center; gap:8px; transform:translateY(-50%); border:1px solid var(--worklog-border); border-right:0; border-radius:8px 0 0 8px; background:var(--mj-surface,#fff); color:var(--worklog-accent); box-shadow:-3px 0 10px rgb(15 23 42 / .08); }
.worklog-comment-tab.is-open { right:calc(100% + var(--worklog-comments-width)); background:var(--mj-primary-soft,#eff6ff); }
.worklog-comment-tab > * { flex-shrink:0; }
.worklog-comment-tab span { display:block; width:1em; white-space:normal; word-break:break-all; font-size:13px; font-weight:600; line-height:1.4; }
.worklog-comment-tab:hover:not(:disabled) { background:var(--mj-primary-soft,#eff6ff); }
.worklog-comment-tab:focus-visible { outline:2px solid var(--worklog-accent); outline-offset:2px; }
.worklog-comment-tab:disabled { opacity:.5; cursor:wait; }
.worklog-floating-feedback { position: absolute; top: 12px; left: 50%; z-index: 10; width: max-content; max-width: calc(100% - 32px); transform: translateX(-50%); border: 1px solid var(--worklog-border); border-radius: var(--worklog-control-radius); padding: 10px 14px; background: var(--mj-surface, #fff); box-shadow: 0 4px 16px rgb(15 23 42 / .12); overflow-wrap: anywhere; }
.worklog-floating-feedback p { margin: 0; }
.worklog-floating-feedback button:focus-visible { outline: 2px solid var(--worklog-accent); outline-offset: 2px; }
.worklog-footer-desktop { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); gap: 12px; padding: 16px var(--worklog-content-inset); }
.worklog-footer-desktop > div:first-child { overflow-wrap: anywhere; line-height: 18px; }
.worklog-footer-desktop > div:nth-child(2) { gap: 12px; }
.worklog-footer-desktop [data-ai-action="work-log.save"],
.worklog-footer-desktop [data-ai-action="work-log.submit"] { min-width: 96px; }
.worklog-prototype-eyebrow { color: #64748b; font-size: 12px; font-weight: 600; }
.worklog-prototype-owner { border: 1px solid var(--worklog-border); border-radius: 6px; padding: 5px 8px; background: var(--worklog-soft); color: #475569; font-size: 12px; }
.worklog-prototype #crm-work-log-form { display: flex; flex-direction: column; gap: var(--worklog-module-gap); max-width: none; min-height: 100%; padding: 12px var(--worklog-content-inset); background: #f1f5f9; }
/* Shared desktop module layout also reaches the online, attendance and consultation components. */
.worklog-prototype :deep(.worklog-module) { min-width: 0; flex-shrink: 0; margin: 0; border: 1px solid var(--worklog-border); border-radius: 8px; padding: var(--worklog-content-inset); background: white; box-shadow: 0 1px 2px rgb(15 23 42 / .03); }
.worklog-prototype :deep(.worklog-comments-module) { padding: 0; }
.worklog-prototype :deep(.worklog-section-heading),
.worklog-prototype :deep(.worklog-attendance-module > header) { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; min-height: var(--worklog-control-height); margin: 0 0 16px; border: 0; padding: 0; }
.worklog-prototype :deep(.worklog-section-heading h3),
.worklog-prototype :deep(.worklog-module > h3),
.worklog-prototype :deep(.worklog-attendance-module > header h3) { position: relative; margin: 0; padding-left: 12px; color: #0f172a; font-size: 14px; font-weight: 600; line-height: 22px; }
.worklog-prototype :deep(.worklog-section-heading h3)::before,
.worklog-prototype :deep(.worklog-module > h3)::before,
.worklog-prototype :deep(.worklog-attendance-module > header h3)::before { position: absolute; top: 3px; bottom: 3px; left: 0; width: 3px; border-radius: 2px; background: var(--worklog-accent); content: ''; }
.worklog-prototype :deep(.worklog-module > h3) { margin-bottom: 16px; }
.worklog-prototype :deep(.worklog-attendance-module > div) { padding: 0; }
.worklog-prototype :deep(.worklog-field),
.worklog-prototype :deep(.consultation-section > label) { min-width: 0; color: #64748b; font-size: 12px; font-weight: 500; }
.worklog-prototype :deep(.worklog-input),
.worklog-prototype :deep(.worklog-module textarea:not(.worklog-compact-text-input)) { border: 1px solid #e2e8f0; border-radius: var(--worklog-control-radius); background: white; padding: 8px 10px; color: #334155; font-size: 13px; line-height: 1.6; }
.worklog-prototype :deep(.worklog-input) { height: var(--worklog-control-height); padding-top: 0; padding-bottom: 0; }
.worklog-prototype :deep(.worklog-module textarea:not(.worklog-compact-text-input):disabled) { background: var(--worklog-soft); color: #64748b; }
.worklog-prototype :deep(.worklog-module textarea:not(.worklog-compact-text-input):focus),
.worklog-prototype :deep(.worklog-input:focus) { border-color: #60a5fa; outline: none; box-shadow: 0 0 0 2px #eff6ff; }
.worklog-prototype :deep(.worklog-primary-button),
.worklog-prototype :deep(.worklog-secondary-button),
.worklog-prototype :deep(.worklog-danger-button),
.worklog-prototype :deep(.consultation-section button) { display: inline-flex; min-height: var(--worklog-control-height); flex-shrink: 0; align-items: center; justify-content: center; gap: 6px; border: 1px solid var(--worklog-border); border-radius: var(--worklog-control-radius); padding: 0 12px; background: white; color: #475569; font-size: 13px; font-weight: 600; line-height: 20px; }
.worklog-prototype :deep(.worklog-primary-button),
.worklog-prototype :deep(.consultation-section .consultation-primary) { border-color: var(--worklog-accent); background: var(--worklog-accent); color: white; }
.worklog-prototype :deep(.worklog-primary-button:hover:not(:disabled)),
.worklog-prototype :deep(.consultation-primary:hover:not(:disabled)) { border-color: #1d4ed8; background: #1d4ed8; }
.worklog-prototype :deep(.worklog-secondary-button:hover:not(:disabled)) { background: var(--worklog-soft); color: #334155; }
.worklog-prototype :deep(.worklog-danger-button) { border-color: #fecdd3; color: #dc2626; }
.worklog-prototype :deep(.worklog-danger-button.is-solid) { border-color: #dc2626; background: #dc2626; color: white; }
.worklog-prototype :deep(.worklog-danger-button.is-solid:hover:not(:disabled)) { background: #b91c1c; }
.worklog-prototype :deep(.worklog-module button:disabled) { cursor: not-allowed; }
.worklog-prototype :deep(.worklog-module button:focus-visible),
.worklog-prototype > aside > footer button:focus-visible { outline: 2px solid var(--worklog-accent); outline-offset: 2px; }
.worklog-prototype :deep(.consultation-actions) { margin-top: 12px; }
.worklog-prototype .worklog-visit-module { padding-top: 12px; padding-bottom: 12px; }
.worklog-prototype .worklog-visit-module > .worklog-section-heading { min-height: 22px; margin-bottom: 10px; }
.worklog-activity-section + .worklog-activity-section { margin-top: 16px; }
.worklog-activity-heading { display:flex; align-items:center; gap:10px; margin:0 0 8px; color:var(--mj-text,#0f172a); font-size:13px; font-weight:600; }
.worklog-activity-heading > h4 { margin-right:auto; }
.worklog-entry-toolbar,.worklog-daily-heading { display:flex; align-items:center; gap:8px; min-width:0; }
.worklog-entry-toolbar { margin-bottom:8px; }
.worklog-entry-toolbar > strong,.worklog-daily-heading > label { margin-right:auto; color:var(--mj-text,#0f172a); font-size:13px; font-weight:600; }
.worklog-entry-save { flex:none; min-height:28px; padding:3px 7px; border:1px solid var(--mj-border,#dbe4ee); border-radius:4px; background:var(--mj-surface,#fff); color:var(--mj-primary,#2563eb); font-size:12px; white-space:nowrap; }
.worklog-entry-save:hover:not(:disabled) { background:var(--worklog-soft); }
.worklog-entry-save:disabled { opacity:.45; }
.worklog-entry-comment { display:inline-flex; flex:none; align-items:center; gap:5px; min-height:28px; padding:3px 7px; border:1px solid var(--mj-border,#dbe4ee); border-radius:4px; background:var(--mj-surface,#fff); color:var(--mj-primary,#2563eb); font-size:12px; white-space:nowrap; pointer-events:auto; }
.worklog-entry-comment:hover:not(:disabled) { background:var(--mj-primary-soft,#eff6ff); }
.worklog-entry-comment:disabled { opacity:.5; }
.worklog-entry-comment span { min-width:15px; font-variant-numeric:tabular-nums; }
.worklog-entry-comment-context { margin:0 0 10px; color:var(--mj-muted,#64748b); font-size:12px; }
.worklog-entry-comment-confirm { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-bottom:8px; padding:8px; background:#fff7ed; color:#9a3412; font-size:12px; }
.worklog-entry-comment-confirm button { padding:3px 6px; border:1px solid #fed7aa; border-radius:4px; background:white; }
.worklog-activity-notes { --worklog-notes-readonly-max-height:260px; margin-top:var(--worklog-module-gap); }
.worklog-activity-notes .worklog-required-mark { margin-left:4px; color:var(--mj-danger,#dc2626); }
.worklog-activity-notes.is-readonly :deep(.platform-rich-editor),
.worklog-activity-notes.is-readonly :deep(.platform-rich-editor-content) { background:transparent; }
.worklog-activity-notes.is-readonly :deep(.platform-rich-editor-content) { min-height:0; max-height:var(--worklog-notes-readonly-max-height); overflow-y:auto; cursor:text; }
.worklog-activity-empty { height:44px; color:var(--mj-muted,#64748b); }
.worklog-customer-table tfoot td { padding:0 !important; }
.worklog-activity-add { display:flex; align-items:center; justify-content:center; gap:5px; width:100%; min-height:34px; color:var(--worklog-accent); background:var(--worklog-soft); }
.worklog-activity-add:hover:not(:disabled) { background:var(--mj-primary-soft,#eff6ff); }
.worklog-activity-add:active:not(:disabled) { background:#dbeafe; }
.worklog-online-preview-note { margin:0; padding:8px var(--worklog-content-inset); color:var(--mj-warning,#b45309); background:#fffbeb; font-size:12px; }
.worklog-prototype .worklog-customer-table-scroll { min-width: 0; overflow-x: auto; scrollbar-width: thin; container-type:inline-size; }
.worklog-prototype .worklog-customer-table { --worklog-customer-summary-min-width:268px; --worklog-customer-card-gap:4px; --worklog-customer-card-radius:var(--mj-card-radius,8px); --worklog-customer-card-border:var(--color-slate-400,#94a3b8); width: 100%; table-layout: fixed; border-collapse: separate; border-spacing:0; color: #475569; font-size: 13px; line-height: 18px; }
.worklog-customer-table > tbody + tbody::before { display:table-row; height:var(--worklog-customer-card-gap); content:''; }
.worklog-customer-name-col { width: max(var(--worklog-customer-summary-min-width), 28cqw); }
.worklog-prototype .worklog-customer-table { min-width: 600px; }
.worklog-prototype .worklog-customer-table th,
.worklog-prototype .worklog-customer-table td { padding: 4px 6px; border-right: 1px solid var(--worklog-border); border-bottom: 1px solid var(--worklog-border); text-align: center; vertical-align: middle; }
.worklog-prototype .worklog-customer-table tr > :last-child { border-right: 0; }
.worklog-prototype .worklog-customer-table thead th { height: var(--worklog-customer-header-height); background: var(--worklog-soft); color: #64748b; font-size: 12px; font-weight: 600; white-space: nowrap; }
.worklog-prototype .worklog-customer-table tbody tr { height: var(--worklog-customer-row-height); }
.worklog-prototype .worklog-customer-table tbody tr { background: white; }
.worklog-prototype .worklog-customer-table > tbody > .worklog-customer-header-row > td { padding:0; border:1px solid var(--worklog-customer-card-border); border-bottom-color:var(--worklog-border); border-radius:var(--worklog-customer-card-radius) var(--worklog-customer-card-radius) 0 0; }
.worklog-prototype .worklog-customer-table > tbody > .worklog-customer-header-row.is-collapsed > td { border-bottom-color:var(--worklog-customer-card-border); border-radius:var(--worklog-customer-card-radius); }
.worklog-prototype .worklog-customer-table > tbody > .worklog-customer-main-row > td { border-bottom:1px solid var(--worklog-customer-card-border); }
.worklog-prototype .worklog-customer-table > tbody > .worklog-customer-main-row > td:first-child { border-left:1px solid var(--worklog-customer-card-border); border-bottom-left-radius:var(--worklog-customer-card-radius); }
.worklog-prototype .worklog-customer-table > tbody > .worklog-customer-main-row > td:last-child { border-right:1px solid var(--worklog-customer-card-border); border-bottom-right-radius:var(--worklog-customer-card-radius); }
.worklog-customer-name,.worklog-customer-register { min-height: var(--worklog-control-height); border: 0; background: transparent; color: var(--worklog-ink); font-size: inherit; }
.worklog-customer-name { display: block; width: 100%; text-align: center; font-weight: 600; overflow-wrap: anywhere; }
.worklog-prototype .worklog-customer-table .worklog-customer-summary-cell,
.worklog-prototype .worklog-customer-table .worklog-customer-activity-cell { vertical-align:top; }
.worklog-prototype .worklog-customer-table .worklog-customer-summary-cell { padding:0; }
.worklog-prototype .worklog-customer-table .worklog-customer-activity-cell { padding:8px; text-align:left; }
.worklog-customer-summary { display:flex; flex-direction:column; min-width:0; text-align:left; font-weight:400; container-type:inline-size; }
.worklog-customer-summary-details { --worklog-summary-inset:12px; display:flex; flex-direction:column; gap:12px; min-width:0; padding:var(--worklog-summary-inset); }
.worklog-customer-index-badge { display:inline-flex; align-items:center; justify-content:center; width:var(--worklog-customer-index-size); height:var(--worklog-customer-index-size); border-radius:50%; background:var(--worklog-accent); color:white; font-size:12px; line-height:1; font-weight:600; font-variant-numeric:tabular-nums; }
.worklog-customer-summary-line { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px 8px; min-width:0; font-size:12px; line-height:20px; }
.worklog-customer-summary-line > span:first-child { color:var(--mj-muted,#64748b); font-weight:400; }
.worklog-secondary-category { display:block; flex:0 1 auto; min-width:0; overflow:hidden; padding:2px 7px; border-radius:6px; background:var(--mj-primary-soft,#eff6ff); color:var(--worklog-accent); font-size:12px; font-weight:600; white-space:nowrap; text-overflow:ellipsis; }
.worklog-customer-summary-line .worklog-customer-history { margin:0; }
.worklog-customer-summary-line :deep(.customer-completeness-compact) { justify-content:flex-end; }
.worklog-related-opportunities { margin-inline:calc(-1 * var(--worklog-summary-inset)); padding:12px var(--worklog-summary-inset) 0; border-top:1px solid var(--worklog-border); }
.worklog-related-opportunities ol { margin:0; padding:0; list-style:none; }
.worklog-related-opportunities li { min-width:0; border:1px solid var(--color-slate-300,#cbd5e1); border-radius:var(--worklog-control-radius); }
.worklog-related-opportunities li + li { margin-top:-1px; }
.worklog-opportunity-item { display:block; width:100%; min-width:0; padding:8px; margin:0; border:0; border-radius:inherit; background:transparent; text-align:left; cursor:pointer; transition:background-color .15s; }
.worklog-opportunity-item:hover { background:var(--mj-primary-soft,#eff6ff); }
.worklog-opportunity-item:active { background:#dbeafe; }
.worklog-opportunity-item:focus-visible { outline:2px solid var(--worklog-accent); outline-offset:2px; }
.worklog-opportunity-item:disabled { cursor:wait; }
.worklog-opportunity-title { display:flex; align-items:center; gap:8px; min-width:0; }
.worklog-related-opportunities strong { display:block; flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--mj-text,#0f172a); font-size:13px; font-weight:700; line-height:22px; }
.worklog-opportunity-stage { flex:none; padding:1px 7px; border-radius:999px; background:var(--mj-primary-soft,#eff6ff); color:var(--worklog-accent); font-size:11px; line-height:20px; white-space:nowrap; }
.worklog-opportunity-meta { display:flex; justify-content:space-between; gap:8px; margin-top:4px; color:var(--mj-body,#475569); font-size:12px; line-height:18px; font-variant-numeric:tabular-nums; }
.worklog-opportunity-meta > span { flex:none; white-space:nowrap; }
.worklog-related-opportunities time { min-width:0; color:var(--mj-muted,#64748b); }
.worklog-opportunity-error { margin:4px 0 0; color:#b91c1c; font-size:12px; }
.worklog-opportunity-error button { color:var(--worklog-accent); }
.worklog-customer-summary-hint { margin:0; color:var(--mj-muted,#64748b); font-size:12px; line-height:20px; }
.worklog-customer-summary-hint button { color:var(--worklog-accent); }
.worklog-prototype .worklog-customer-checkins { --checkin-row-gap:8px; display:grid; grid-template-columns:minmax(0, 1fr); align-items:start; gap:var(--checkin-row-gap); }
.worklog-prototype .worklog-customer-registration { --worklog-section-padding:0; --worklog-section-gap:8px; --worklog-section-heading-gap:8px; border:0; border-radius:0; background:transparent; box-shadow:none; text-align:left; }
.worklog-title-owner { margin-right:12px; }
.worklog-customer-card-header { --worklog-customer-index-size:24px; position:relative; isolation:isolate; display:grid; grid-template-columns:var(--worklog-customer-index-size) minmax(0,1fr) minmax(74px,.4fr) repeat(3,max-content); align-items:center; gap:6px; min-height:44px; padding:8px; border-radius:inherit; white-space:nowrap; text-align:left; }
.worklog-customer-card-header > :not(.worklog-customer-toggle-row) { position:relative; pointer-events:none; min-width:0; }
.worklog-customer-card-header > .worklog-entry-comment { pointer-events:auto; }
.worklog-customer-toggle-row {
  padding: 2px 8px;
  border: 1px solid var(--worklog-border);
  border-radius: var(--worklog-control-radius);
  background: var(--mj-surface, white);
  color: var(--worklog-accent);
  font-size: 12px;
  line-height: 20px;
  cursor: pointer;
}
/* Extend the button's hit area across the header, behind its other actions. */
.worklog-customer-toggle-row::before { content:''; position:absolute; inset:0; z-index:-1; border-radius:var(--worklog-customer-card-radius); }
.worklog-customer-toggle-row:hover:not(:disabled)::before { background:var(--mj-primary-soft,#eff6ff); }
.worklog-customer-toggle-row:active:not(:disabled)::before { background:var(--worklog-soft); }
.worklog-customer-toggle-row:focus-visible { outline:2px solid var(--worklog-accent); outline-offset:-2px; }
.worklog-customer-header-name { overflow:hidden; }
.worklog-customer-header-name.is-selecting { overflow:visible; pointer-events:auto; }
.worklog-customer-header-name .worklog-customer-name { position:relative; pointer-events:auto; width:fit-content; max-width:100%; min-height:0; padding:0; color:var(--worklog-accent); line-height:20px; }
.worklog-customer-header-name > span,.worklog-customer-header-name .worklog-customer-name { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.worklog-customer-card-header .worklog-secondary-category { justify-self:start; max-width:100%; }
.worklog-customer-header-completeness { color:var(--mj-muted,#64748b); font-size:12px; }
.worklog-customer-header-completeness :deep(button) { pointer-events:auto; }
.worklog-customer-header-completeness :deep(.customer-completeness-error) { display:none; }
.worklog-customer-registration :deep(.worklog-quick-fields) { gap:12px; }
.worklog-registration-summary { margin:0; overflow:hidden; border:1px solid var(--worklog-border); border-radius:var(--worklog-control-radius); background:white; font-size:12px; line-height:20px; }
.worklog-registration-summary > div { display:grid; grid-template-columns:minmax(86px, 132px) minmax(0, 1fr); }
.worklog-registration-summary > div + div { border-top:1px solid var(--worklog-border); }
.worklog-registration-summary dt { padding:6px 8px; border-right:1px solid var(--worklog-border); color:var(--mj-muted,#64748b); font-weight:500; }
.worklog-registration-summary dd { min-width:0; margin:0; padding:6px 8px; color:var(--mj-text,#0f172a); white-space:pre-wrap; overflow-wrap:anywhere; }
.worklog-registration-empty { margin:0; padding:4px 0; color:var(--mj-muted,#64748b); font-size:12px; }
.worklog-registration-attachments { display:grid; gap:4px; margin:0; padding:0; list-style:none; }
.worklog-registration-attachments li { display:flex; min-width:0; align-items:center; gap:8px; }
.worklog-registration-attachments button { display:inline-flex; min-height:28px; align-items:center; padding:3px 6px; border-radius:4px; color:var(--worklog-accent); font-size:12px; text-align:left; }
.worklog-registration-attachments button:first-child { min-width:0; overflow-wrap:anywhere; }
.worklog-registration-attachments button:last-child { flex:none; margin-left:auto; }
.worklog-registration-attachments button:hover { background:var(--mj-primary-soft,#eff6ff); }
.worklog-registration-attachments button:focus-visible { outline:2px solid var(--worklog-accent); outline-offset:2px; }
.worklog-customer-checkin { --checkin-photo-size: 48px; display: grid; grid-template-columns: var(--checkin-photo-size) minmax(0, 1fr); width: 100%; min-width: 0; align-items: start; gap: 10px; }
.worklog-customer-checkin-photos { display: flex; flex-direction: column; align-items: flex-start; gap: 6px; width: var(--checkin-photo-size); }
.worklog-customer-checkin-photo { display: block; width: var(--checkin-photo-size); height: var(--checkin-photo-size); flex: 0 0 var(--checkin-photo-size); overflow: hidden; padding: 0; border: 1px solid var(--worklog-border); border-radius: var(--worklog-control-radius); background: var(--worklog-border); cursor: zoom-in; }
.worklog-customer-checkin-photo:hover { border-color: var(--worklog-accent); box-shadow: 0 0 0 2px rgb(37 99 235 / .12); }
.worklog-customer-checkin-photo:focus-visible { outline: 2px solid var(--worklog-accent); outline-offset: 2px; }
.worklog-customer-checkin-photo img { display: block; width: 100%; height: 100%; object-fit: cover; }
.worklog-customer-checkin-photo-retry { display: flex; width: 100%; height: 100%; align-items: center; justify-content: center; background: var(--worklog-soft); color: var(--worklog-accent); font-size: 12px; }
.worklog-customer-checkin-no-photo { display: inline-flex; width: var(--checkin-photo-size); height: var(--checkin-photo-size); align-items: center; justify-content: center; color: var(--mj-muted, #64748b); font-size: 12px; line-height: 16px; text-align: center; }
.worklog-customer-checkin-info { display: flex; min-width: 0; flex-direction: column; gap: 2px; text-align: left; }
.worklog-customer-checkin-heading { display: flex; align-items: baseline; gap: 6px; color: var(--mj-muted, #64748b); font-size: 12px; line-height: 20px; }
.worklog-customer-checkin-time { color: var(--mj-body, #475569); font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; }
.worklog-customer-checkin-place { display: -webkit-box; min-width: 0; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; color: var(--mj-muted, #64748b); font-size: 12px; line-height: 18px; overflow-wrap: anywhere; text-align: left; }
.worklog-checkin-error { display: flex; align-items: center; gap: 8px; margin: 0 0 8px; color: var(--mj-danger, #dc2626); font-size: 12px; }
.worklog-checkin-error button { border: 0; background: transparent; color: var(--worklog-accent); cursor: pointer; }
.worklog-customer-history { display: block; margin: 0 auto; border: 0; padding: 0; background: transparent; color: var(--worklog-ink); font-size: 12px; line-height: 18px; }
.worklog-customer-completeness { font-variant-numeric: tabular-nums; font-weight: 600; }
.worklog-customer-actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 0 8px; }
.worklog-registration-actions { display:flex; align-items:center; justify-content:center; gap:6px; white-space:nowrap; }
.worklog-customer-register { display:inline-flex; align-items:center; justify-content:center; min-height:28px; padding:3px 8px; border-radius:6px; background:var(--mj-primary, #2563eb); color:white; font-size:12px; font-weight:500; white-space:nowrap; }
.worklog-customer-register:hover:not(:disabled) { background:var(--mj-primary-hover, #1d4ed8); }
.worklog-customer-register:focus-visible { outline:2px solid var(--mj-primary, #2563eb); outline-offset:2px; }
.worklog-customer-register:disabled { opacity:.5; cursor:not-allowed; }
.worklog-customer-name:hover,.worklog-customer-history:hover { text-decoration: underline; }
.worklog-preview-open,.worklog-preview-remove { padding: 7px 9px; border: 1px solid #7dd3fc; border-radius: 6px; background: #e0f2fe; color: #0369a1; font-size: 12px; font-weight: 600; white-space: nowrap; }
.worklog-preview-remove { border-color: #fecaca; background: #fef2f2; color: #dc2626; }
.worklog-visit-mask,.worklog-gain-mask { position: fixed; inset: 0; display: flex; align-items: center; justify-content: center; padding: 32px; background: rgb(15 23 42 / .4); }
.worklog-visit-mask { z-index: 240; align-items: stretch; justify-content: flex-end; padding: 0; }
.worklog-gain-mask { z-index: 260; }
.worklog-visit-dialog { --worklog-content-inset: 24px; --worklog-module-gap: 20px; --worklog-header-inset: 20px; --worklog-field-gap: 16px; position: relative; display: flex; flex-direction: column; width: 50vw; height: 100%; max-width: 100%; min-width: 0; min-height: 0; border-left: 1px solid var(--mj-border, #e2e8f0); background: var(--mj-surface-soft, #f8fafc); box-shadow: -18px 0 42px rgb(15 23 42 / .16); resize: none; overflow: visible; animation-duration: 220ms; }
.worklog-visit-head { display: flex; align-items: flex-start; justify-content: space-between; flex-shrink: 0; gap: 16px; padding: var(--worklog-header-inset) var(--worklog-content-inset); border-bottom: 1px solid var(--mj-border, #e2e8f0); background: var(--mj-surface, #fff); box-shadow: 0 4px 20px -8px rgb(0 0 0 / .05); color: var(--mj-text, #0f172a); }
.worklog-visit-heading { display: flex; flex: 1; align-items: center; gap: 12px; min-width: 0; }
.worklog-visit-heading-icon { display: flex; flex: 0 0 40px; height: 40px; align-items: center; justify-content: center; border: 1px solid var(--mj-primary-soft, #eff6ff); border-radius: 50%; background: var(--mj-primary-soft, #eff6ff); color: var(--mj-primary, #2563eb); box-shadow: 0 1px 2px rgb(0 0 0 / .05); }
.worklog-visit-heading-icon svg,.worklog-visit-close svg { width: 20px; height: 20px; }
.worklog-visit-heading-copy { flex: 1; min-width: 0; }
.worklog-visit-heading-copy h3 { overflow: hidden; margin: 0; font-size: 16px; font-weight: 700; line-height: 20px; text-overflow: ellipsis; white-space: nowrap; }
.worklog-visit-meta { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; color: var(--mj-muted, #64748b); font-size: 11px; font-weight: 600; line-height: 16px; font-variant-numeric: tabular-nums; }
.worklog-visit-meta span { padding: 2px 8px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 6px; background: var(--mj-surface-soft, #f8fafc); }
.worklog-visit-history { display: inline-flex; flex: 0 0 auto; min-height: 32px; align-items: center; gap: 6px; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 6px; background: var(--mj-surface, #fff); padding: 0 9px; color: var(--mj-body, #475569); font-size: 12px; font-weight: 600; }
.worklog-visit-history svg { width: 14px; height: 14px; color: var(--mj-primary, #2563eb); }
.worklog-visit-history:hover:not(:disabled) { background: var(--mj-surface-soft, #f8fafc); }
.worklog-visit-history:disabled { opacity: .5; cursor: not-allowed; }
.worklog-visit-close { display: flex; flex: 0 0 36px; height: 36px; min-height: 36px; align-items: center; justify-content: center; border: 0; border-radius: 50%; background: transparent; color: var(--mj-muted, #64748b); }
.worklog-visit-close:hover:not(:disabled) { background: var(--mj-surface-soft, #f8fafc); color: var(--mj-text, #0f172a); }
.worklog-visit-close:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.worklog-visit-close:disabled { opacity: .5; cursor: not-allowed; }
.worklog-visit-body { display: flex; flex-direction: column; gap: var(--worklog-module-gap); min-height: 0; flex: 1; overflow-y: auto; padding: var(--worklog-content-inset); scrollbar-width: thin; }
.worklog-visit-body > * { flex-shrink: 0; }
.worklog-visit-details { display: grid; gap: var(--worklog-module-gap); min-width: 0; }
.worklog-profile-group-heading { display: flex; align-items: center; gap: 8px; margin: 0 0 10px; color: #0f172a; font-size: 13px; font-weight: 700; line-height: 20px; }
.worklog-profile-group-heading::before { width: 4px; height: 14px; flex: 0 0 4px; border-radius: 2px; background: var(--mj-primary, #2563eb); content: ''; }
.worklog-profile-group + .worklog-profile-group { margin-top: 16px; border-top: 1px solid #e2e8f0; padding-top: 16px; }
.worklog-visit-public { display: grid; grid-template-columns: minmax(0,1fr); gap: var(--worklog-field-gap); }
.worklog-source-wide { grid-column: 1 / -1; }
.worklog-visit-dialog .worklog-field > span,
.worklog-visit-dialog .worklog-field > legend,
.worklog-visit-dialog .worklog-field-label { color: #0f172a; }
.worklog-visit-public .worklog-field > span { display: flex; align-items: center; flex-wrap: wrap; gap: 0; color: var(--mj-text, #0f172a); font-weight: 500; }
.worklog-visit-public input[readonly] { background: var(--mj-surface-soft, #f8fafc); color: var(--mj-body, #475569); }
.worklog-visit-public small { color: var(--mj-muted, #64748b); font-weight: 400; }
.worklog-visit-body > .grid { grid-template-columns: minmax(160px,1.3fr) minmax(110px,.45fr) minmax(150px,1fr) minmax(150px,1fr); background: white; border: 0; padding: var(--worklog-content-inset, 20px); }
.worklog-visit-dialog .worklog-input { min-height: 36px; }
.worklog-visit-customer-completeness { flex: 0 0 auto; min-width: 0; border-bottom: 1px solid var(--mj-border, #e2e8f0); background: var(--mj-surface, #fff); }
.worklog-visit-foot { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: center; gap: 12px; flex-shrink: 0; padding: 16px var(--worklog-content-inset, 20px); border-top: 1px solid var(--mj-border, #e2e8f0); background: var(--mj-surface, #fff); }
.worklog-visit-foot > .worklog-primary-button { grid-column: 2; min-width: 120px; }
.worklog-visit-completeness-link { display: inline-flex; flex-wrap: wrap; align-items: center; justify-self: start; gap: 2px 4px; min-height: 36px; max-width: 100%; padding: 4px 0; border: 0; background: transparent; color: var(--mj-text, #0f172a); font-size: 12px; line-height: 18px; text-align: left; }
.worklog-visit-completeness-link > span { white-space: nowrap; }
.worklog-visit-completeness-link strong,.worklog-visit-completeness-action { color: var(--mj-primary, #2563eb); font-variant-numeric: tabular-nums; }
.worklog-visit-completeness-link:hover:not(:disabled) { background: var(--mj-primary-soft, #eff6ff); }
.worklog-visit-completeness-link:active:not(:disabled) { background: #dbeafe; }
.worklog-visit-completeness-link:focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 2px; }
.worklog-visit-completeness-link:disabled { opacity: .6; cursor: default; }
.worklog-visit-error { padding: 8px 18px; color: #dc2626; font-size: 12px; background: #fff1f2; }
@media (min-width: 768px) and (max-width: 1279px) {
  .worklog-visit-body > .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (prefers-reduced-motion: reduce) {
  .worklog-visit-dialog { animation: none; }
}
.worklog-submit-mask { position:fixed; inset:0; z-index:280; display:flex; align-items:center; justify-content:center; padding:16px; background:rgb(2 6 23 / 60%); }
.worklog-submit-dialog { width:480px; max-width:100%; max-height:100%; overflow:auto; border:1px solid var(--worklog-border,#e2e8f0); border-radius:var(--mj-radius-modal,12px); background:var(--mj-surface,#fff); box-shadow:0 20px 25px -5px rgb(0 0 0 / 10%); }
.worklog-report-options { display:flex; align-items:center; gap:20px; flex-wrap:wrap; }
.worklog-report-people { flex:1; min-width:220px; }
.worklog-report-summary { font-size:12px; color:#475569; }
.worklog-report-summary p { color:#64748b; margin-top:5px; }
.worklog-report-chips { display:flex; flex-wrap:wrap; gap:7px; margin:10px 0; }
.worklog-report-chips span { border-radius:5px; background:#e0f2fe; color:#0369a1; padding:5px 8px; }
.worklog-process-summary { cursor:pointer; font-size:12px; color:#475569; }
.worklog-unread-badge { font-size:11px; color:#dc2626; background:#fee2e2; border-radius:12px; padding:5px 7px; }
.worklog-section {
  border-bottom: 1px solid #e2e8f0;
  padding: 18px 20px 20px;
}

.worklog-section:last-child {
  border-bottom: 0;
}

.worklog-section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.worklog-section-heading h3,
.worklog-subheading {
  color: #0f172a;
  font-size: 14px;
  font-weight: 700;
  line-height: 20px;
}

.worklog-section-heading p {
  margin-top: 2px;
  color: #94a3b8;
  font-size: 12px;
  line-height: 18px;
}

.worklog-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 5px;
}

.worklog-field > span,
.worklog-field > legend {
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
}

.worklog-field-label {
  display: flex;
  min-height: 24px;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: #64748b;
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
}

.worklog-history-button {
  display: inline-flex;
  min-height: 28px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border: 1px solid #dbeafe;
  border-radius: 6px;
  background: #eff6ff;
  padding: 0 7px;
  color: #2563eb;
  font-size: 11px;
  font-weight: 600;
}

.worklog-history-button:hover {
  border-color: #bfdbfe;
  background: #dbeafe;
}

.worklog-customer-status,
.worklog-customer-related {
  display: inline-flex;
  min-height: 18px;
  align-items: center;
  border: 1px solid;
  border-radius: 5px;
  padding: 0 5px;
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
}

.worklog-customer-status.is-existing {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
}

.worklog-customer-status.is-new {
  border-color: #fed7aa;
  background: #fff7ed;
  color: #c2410c;
}

.worklog-customer-menu {
  position: absolute;
  z-index: 60;
  top: calc(100% + 5px);
  left: 0;
  width: min(420px, calc(100vw - 32px));
  max-height: 272px;
  overflow-y: auto;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: #fff;
  padding: 5px;
  box-shadow: 0 18px 40px rgba(15, 23, 42, 0.16);
}

.worklog-customer-option {
  display: flex;
  width: 100%;
  min-height: 40px;
  align-items: center;
  gap: 8px;
  border-radius: 6px;
  padding: 6px 8px;
  text-align: left;
}

.worklog-customer-option:hover,
.worklog-customer-option.is-highlighted {
  background: #eff6ff;
}

.worklog-customer-option.is-selected {
  color: #1d4ed8;
}

.worklog-customer-option.is-new-option {
  border-top: 1px solid #f1f5f9;
  color: #c2410c;
}

.worklog-customer-option strong,
.worklog-customer-option small {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.worklog-customer-option strong {
  color: inherit;
  font-size: 12px;
  font-weight: 600;
  line-height: 18px;
}

.worklog-customer-option small {
  margin-top: 1px;
  color: #94a3b8;
  font-size: 10px;
  line-height: 15px;
}

.worklog-customer-related {
  border-color: #bbf7d0;
  background: #f0fdf4;
  color: #047857;
}

.worklog-customer-menu-state {
  padding: 8px;
  color: #94a3b8;
  font-size: 11px;
  line-height: 16px;
  text-align: center;
}

.worklog-portrait-section {
  margin-top: 16px;
  border-top: 1px solid #e2e8f0;
  padding-top: 14px;
}

.worklog-portrait-heading {
  display: flex;
  min-height: 32px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.worklog-portrait-heading h5 {
  color: #334155;
  font-size: 13px;
  font-weight: 700;
  line-height: 20px;
}

.worklog-table-scroll {
  max-width: 100%;
  overflow-x: auto;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #fff;
  scrollbar-width: thin;
}

.worklog-structured-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  table-layout: fixed;
  color: #475569;
  font-size: 12px;
}

.worklog-structured-table th,
.worklog-structured-table td {
  height: 42px;
  border-right: 1px solid #e2e8f0;
  border-bottom: 1px solid #e2e8f0;
  padding: 4px 6px;
  vertical-align: middle;
}

.worklog-structured-table tr:last-child > * {
  border-bottom: 0;
}

.worklog-structured-table tr > *:last-child {
  border-right: 0;
}

.worklog-structured-table thead th {
  background: #f8fafc;
  color: #475569;
  font-weight: 700;
  text-align: center;
}

.worklog-structured-table tbody th {
  background: #fbfdff;
  color: #64748b;
  font-weight: 600;
  text-align: center;
}

.worklog-rating-name-col { width: 28%; }
.worklog-rating-score-col { width: 22%; }
.worklog-rating-table textarea.worklog-rating-reason {
  display: block;
  width: 100%;
  min-height: 32px;
  max-height: 116px;
  resize: vertical;
  field-sizing: content;
  overflow: auto;
}
.worklog-rating-custom-name { display: flex; min-width: 0; align-items: center; gap: 4px; }
.worklog-rating-custom-name input { min-width: 0; flex: 1; }
.worklog-rating-custom-name button { flex: 0 0 30px; }
.worklog-rating-legacy-row td:nth-child(2) { text-align: center; color: var(--mj-muted, #64748b); }
.worklog-rating-add-row { cursor: pointer; }
.worklog-rating-add-row td { padding: 0; background: var(--mj-surface-soft, #f8fafc); }
.worklog-rating-add-row button { display: flex; width: 100%; min-height: 34px; align-items: center; justify-content: center; gap: 5px; border: 0; background: transparent; color: var(--mj-primary, #2563eb); font-size: 12px; }
.worklog-rating-add-row:hover td { background: var(--mj-primary-soft, #eff6ff); }

.worklog-cooperation-table {
  min-width: 1068px;
}

.worklog-cooperation-table .worklog-cooperation-sticky {
  position: sticky;
  left: 0;
  z-index: 1;
  border-right: 2px solid #cbd5e1;
  background: #fff;
  text-align: left;
  box-shadow: 2px 0 0 rgb(203 213 225 / .45);
}

.worklog-cooperation-table thead .worklog-cooperation-sticky {
  z-index: 3;
  background: #f8fafc;
  text-align: center;
}

.worklog-empty-table-cell {
  color: #94a3b8;
  text-align: center;
}

.worklog-cooperation-status {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin: 0;
  border: 0;
  padding: 0;
}

.worklog-cooperation-attachment-cell {
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
}

.worklog-cooperation-attachment-list {
  display: grid;
  width: 100%;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.worklog-cooperation-attachment-list li {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 5px;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background: #f8fafc;
  padding: 3px 5px;
}

.worklog-cooperation-attachment-name {
  display: block;
  min-width: 0;
  flex: 1;
  overflow: hidden;
  border: 0;
  background: transparent;
  padding: 0;
  color: #475569;
  font-size: 11px;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.worklog-cooperation-attachment-name:hover { color: #1d4ed8; text-decoration: underline; }

.worklog-table-input {
  width: 100%;
  height: 32px;
  border: 1px solid transparent;
  border-radius: 5px;
  background: transparent;
  padding: 0 7px;
  color: #334155;
  font-size: 12px;
  outline: none;
  transition: border-color 120ms ease, background-color 120ms ease, box-shadow 120ms ease;
}

.worklog-table-input:hover:not(:disabled) {
  border-color: #cbd5e1;
  background: #fff;
}

.worklog-table-input:focus {
  border-color: #60a5fa;
  background: #fff;
  box-shadow: 0 0 0 2px #eff6ff;
}

.worklog-table-input:disabled {
  cursor: default;
  color: #64748b;
  opacity: 1;
}

.worklog-table-action {
  display: inline-flex;
  min-height: 28px;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: #eff6ff;
  padding: 0 7px;
  color: #2563eb;
  font-size: 11px;
  font-weight: 600;
}

.worklog-table-action:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #dbeafe;
}

.worklog-table-action:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.worklog-empty-row {
  border: 1px dashed #cbd5e1;
  border-radius: 6px;
  padding: 16px;
  color: #94a3b8;
  font-size: 12px;
  text-align: center;
}

.worklog-product-row {
  display: grid;
  grid-template-columns: 130px minmax(140px, 0.8fr) minmax(180px, 1.1fr) minmax(190px, 1fr);
  gap: 12px;
  align-items: start;
  padding: 12px;
}

.worklog-status-option {
  display: inline-flex;
  min-height: 28px;
  cursor: pointer;
  align-items: center;
  justify-content: center;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background: #f8fafc;
  padding: 0 8px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
  transition: border-color 120ms ease, background-color 120ms ease, color 120ms ease;
}

.worklog-status-option.is-selected {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.worklog-status-option.is-disabled {
  cursor: default;
}

.worklog-mini-icon-button {
  display: inline-flex;
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #64748b;
}

.worklog-mini-icon-button:hover {
  background: #e2e8f0;
  color: #1d4ed8;
}

.worklog-mini-icon-button.is-danger:hover {
  background: #ffe4e6;
  color: #dc2626;
}

.worklog-input,
.worklog-textarea {
  width: 100%;
  border: 1px solid #cbd5e1;
  border-radius: 7px;
  background: #fff;
  color: #334155;
  font-size: 13px;
  outline: none;
  transition: border-color 120ms ease, box-shadow 120ms ease;
}

.worklog-input {
  height: 36px;
  padding: 0 10px;
}

.worklog-textarea {
  min-height: 82px;
  resize: vertical;
  padding: 8px 10px;
  line-height: 1.55;
}

.worklog-input:focus,
.worklog-textarea:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px #eff6ff;
}

.worklog-input:disabled,
.worklog-textarea:disabled {
  cursor: default;
  border-color: #e2e8f0;
  background: #f8fafc;
  color: #64748b;
  opacity: 1;
}

.worklog-primary-button,
.worklog-secondary-button,
.worklog-danger-button,
.worklog-text-button,
.worklog-icon-button {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border-radius: 7px;
  font-size: 13px;
  font-weight: 600;
  transition: background-color 120ms ease, border-color 120ms ease, color 120ms ease;
}

.worklog-primary-button,
.worklog-secondary-button,
.worklog-danger-button {
  min-height: 34px;
  padding: 0 12px;
}

.worklog-primary-button {
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #fff;
}

.worklog-primary-button:hover:not(:disabled) {
  background: #1d4ed8;
}

.worklog-secondary-button {
  border: 1px solid #e2e8f0;
  background: #fff;
  color: #475569;
}

.worklog-secondary-button:hover:not(:disabled) {
  background: #f8fafc;
  color: #1e40af;
}

.worklog-danger-button {
  border: 1px solid #fecdd3;
  background: #fff1f2;
  color: #be123c;
}

.worklog-danger-button.is-solid {
  border-color: #dc2626;
  background: #dc2626;
  color: #fff;
}

.worklog-danger-button:hover:not(:disabled) {
  background: #ffe4e6;
}

.worklog-danger-button.is-solid:hover:not(:disabled) {
  background: #b91c1c;
}

.worklog-text-button {
  min-height: 30px;
  padding: 0 8px;
  color: #2563eb;
}

.worklog-text-button:hover {
  background: #eff6ff;
}

.worklog-icon-button {
  width: 34px;
  height: 34px;
  border: 1px solid #e2e8f0;
  background: #fff;
  color: #64748b;
}

.worklog-icon-button:hover {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #2563eb;
}

.worklog-icon-button.is-primary {
  border-color: #2563eb;
  background: #2563eb;
  color: #fff;
}

.worklog-icon-button.is-primary:hover:not(:disabled) {
  background: #1d4ed8;
  color: #fff;
}

.worklog-icon-button:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.worklog-icon-button.is-danger:hover {
  border-color: #fecdd3;
  background: #fff1f2;
  color: #dc2626;
}

.worklog-primary-button:disabled,
.worklog-secondary-button:disabled,
.worklog-danger-button:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

@media (max-width: 640px) {
  .worklog-section {
    padding: 16px 12px 18px;
  }

  .worklog-section-heading {
    align-items: flex-start;
  }

  .worklog-primary-button,
  .worklog-secondary-button,
  .worklog-danger-button {
    min-height: 40px;
  }

  .worklog-icon-button {
    width: 40px;
    height: 40px;
  }

  .worklog-product-row {
    grid-template-columns: minmax(0, 1fr);
  }

  .worklog-table-action,
  .worklog-status-option {
    min-height: 36px;
  }

  .worklog-history-button {
    min-height: 34px;
  }

  .worklog-customer-menu {
    position: fixed;
    top: auto;
    right: 12px;
    bottom: calc(env(safe-area-inset-bottom, 0px) + 12px);
    left: 12px;
    width: auto;
    max-height: min(50vh, 360px);
    z-index: 270;
  }

  .worklog-mobile-card-table {
    min-width: 100% !important;
    border-collapse: separate;
  }

  .worklog-mobile-card-table thead {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
  }

  .worklog-mobile-card-table tbody,
  .worklog-mobile-card-table tr,
  .worklog-mobile-card-table td {
    display: block;
    width: 100%;
  }

  .worklog-mobile-card-table tbody {
    padding: 8px;
  }

  .worklog-mobile-card-table tr {
    overflow: hidden;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background: #fff;
  }

  .worklog-mobile-card-table tr + tr {
    margin-top: 8px;
  }

  .worklog-mobile-card-table td,
  .worklog-mobile-card-table td.sticky {
    position: static;
    display: grid;
    min-height: 44px;
    height: auto;
    grid-template-columns: minmax(84px, 34%) minmax(0, 1fr);
    align-items: center;
    gap: 8px;
    border-right: 0;
    border-bottom: 1px solid #eef2f7;
    border-left: 0;
    padding: 5px 7px;
    text-align: left;
  }

  .worklog-mobile-card-table td:last-child {
    border-bottom: 0;
  }

  .worklog-mobile-card-table td::before {
    content: attr(data-label);
    color: #64748b;
    font-size: 11px;
    font-weight: 600;
    line-height: 16px;
  }

  .worklog-mobile-card-table td[data-label="操作"] {
    justify-items: end;
  }

  .worklog-mobile-card-table .worklog-table-input {
    min-height: 36px;
    height: 36px;
    border-color: #dbe3ee;
    background: #fff;
  }
}
</style>
