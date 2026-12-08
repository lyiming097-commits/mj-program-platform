<script setup>
import OrderBusinessInfoCard from '../orders/OrderBusinessInfoCard.vue';
import { paymentTermText, hasSectionText } from '../orders/order-fulfillment-info.js';
import { deliveryTimeText } from '../orders/order-delivery-info.js';
import { useOrderSolutionNavigation } from '../orders/useOrderSolutionNavigation.js';
import { loginSessionIdentityKey, PlatformSearchSelect } from '@platform-ui';
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from '@/session';
import { businessInfoFields, customerBusinessInfoFields } from '../orders/order-business-info.js';
import OrderProjectParties from '../orders/OrderProjectParties.vue';
import OrderCustomerSelect from '../orders/OrderCustomerSelect.vue';
import ModalDialog from '@/components/ui/ModalDialog.vue';
import UnsavedChangesDialog from '@/components/UnsavedChangesDialog.vue';
import { trackPageWrite, useUnsavedChangesGuard } from '@/composables/useUnsavedChangesGuard';
import OrderProjectFields from '../orders/OrderProjectFields.vue';
import { normalizeProjectInfo } from '../orders/order-project-info.js';
import { contractAmountError, effectiveContractAmount, hasManualContractAmount } from './crm-contract-amount.js';
import { validateContractSaveDraft } from './crm-contract-validation.js';
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from 'vue';
import {
  BriefcaseBusiness,
  CircleDollarSign,
  UserRound,
  Calculator,
  Check,
  Download,
  ExternalLink,
  Pencil,
  FileText,
  Loader2,
  Package,
  Paperclip,
  Plus,
  Search,
  Save,
  Trash2,
  Upload,
  WalletCards,
  X,
} from '@lucide/vue';
import {
  downloadOpportunityContractAttachment,
  loadCompanyEntities,
  loadCrmDealers,
  loadOrderRoleDirectory,
  loadCustomers,
  loadCrmProducts,
  loadOpportunitySolutionProducts,
  previewCrmContractPdf,
  previewOpportunityContractPdf,
  saveCustomer,
  uploadOpportunityContractAttachments,
  loadCustomer,
} from './crm-api_web.js';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import CrmContractStageBar from './CrmContractStageBar_web.vue';
import CrmBuyerCreator from '@/components/orders/CrmBuyerCreator.vue';
import { useBusinessSettings } from '@/composables/useBusinessSettings';

const props = defineProps({
  record: {
    type: Object,
    default: () => ({}),
  },
  workspaceSection: { type: String, default: 'all' },
  optionalFields: { type: Boolean, default: false },
  externalActions: { type: Boolean, default: false },
  editing: {
    type: Boolean,
    default: false,
  },
  creating: {
    type: Boolean,
    default: false,
  },
  fieldErrors: {
    type: [Object, Array],
    default: () => new Set(),
  },
  standaloneContract: {
    type: Boolean,
    default: false,
  },
  showContractStage: {
    type: Boolean,
    default: true,
  },
  attachmentEditable: {
    type: Boolean,
    default: false,
  },
  contractNumberEditable: {
    type: Boolean,
    default: false,
  },
  contractNumberSaving: {
    type: Boolean,
    default: false,
  },
  attachmentSaving: {
    type: Boolean,
    default: false,
  },
  operationBusy: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits([
  'update-field',
  'select-customer',
  'update-contract-attachments',
  'update-contract-number',
  'buyer-create-open-change',
  'party-info-open-change',
]);

const contractTypeOptions = ['标准合同', '非标合同'];
const supportedContractTypes = new Set([...contractTypeOptions, '标准微调合同', '标准合同（改）']);
const buyerTypeOptions = ['终端用户', '经销商', '其他'];
const warrantyStatusOptions = ['无', '有'];
const businessInfoStorageKeys = businessInfoFields.map(({ key }) => key);
const signingCompanyOptions = ref([]);
const signingCompanyLoading = ref(false);
const signingCompanyLoadError = ref('');
const contractPersonnel = ref({ sales: [], handlers: [] });
const contractPersonnelReady = ref(false);
const contractPersonnelLoading = ref(false);
const contractPersonnelLoadError = ref('');
let contractPersonnelRequest = 0;
let contractPersonnelIdentity = loginSessionIdentityKey(loadLoginSession());
let contractPersonnelDisposed = false;
const payerOptions = ['客户承担', '我方承担'];
const feeDefinitions = [
  { key: 'transport', name: '运输费用' },
  { key: 'unloading', name: '卸货费用' },
  { key: 'upstairs', name: '搬楼费用' },
  { key: 'installation', name: '安装费用' },
  { key: 'onsiteDebug', name: '上门调试费用' },
];
const feeBudgetDefaults = {
  transport: 4.5,
  unloading: 120,
  upstairs: 180,
  installation: 30,
  onsiteDebug: 20,
  debugTravelFee: 0,
};
const standardClauses = {
  quality: '乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。',
  invoice: '乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。',
  custodySignoff: '乙方货物到达甲方交货地点。如果甲乙双方对货物交接有异议，甲方有权拒绝接收，乙方货物的保管义务由乙方承担。如甲方同意接收，则默认货物下车即视同交接给甲方，甲方应当履行对货物的妥善保管义务。若因甲方未尽妥善保管义务，导致货物出现雨淋、人为损坏、丢失等情况，乙方不承担任何责任。\n甲方在收货后需及时对货物进行清点，并在货物明细签收单上签字。\n甲方需在货物交接时，按照发货清单上的包装数量进行清点，并在货物包装清单上签字（建议甲方对货物包装进行拍照留存）。在三个工作日内及时清点货物明细清单，并向乙方出具货物明细签收单。一周内未出具货物明细签收单且未提出书面异议，视为默认签收无异议。',
  ownershipTransfer: '乙方确认收到甲方的全额货款后，双方认同货物的物权完成交接（即货物的所有权由乙方交接给甲方，甲方同时拥有货物的保管权和物权）。\n如果乙方只收到甲方的部分货款，在能有效区分的前提下，甲方拥有实际支付部分货款的物权。如果无法有效区分，在甲方支付全部货款前，乙方拥有全部货物的物权。双方沟通无效的情况下，乙方有权收回甲方的货物保管权，取回全部货物。\n若因甲方未及时付款等原因导致乙方物权不能按时交接，乙方视情况对物权进行处置，包括但不限于收回物权、限制产品试用等，由此造成的损失由甲方承担。',
  breach: '甲乙双方在合同签订后，不得无故解除，违约解除合同的，须向对方支付合同金额的违约金。\n乙方逾期交付产品的，每逾期一日，乙方应按逾期交付产品总金额千分之一向甲方支付违约金。\n甲方逾期支付货款的，每逾期一日，甲方应按逾期支付货款总金额千分之一向乙方支付违约金。逾期超过【30】个工作日，乙方有权解除合同，并要求甲方支付合同总价款【20%】的违约金，且乙方有权到项目现场取回未付款项所对应的货物，甲方应予以配合。',
  dispute: '因本合同引起的或与本合同有关的任何争议，双方应友好协商解决；协商不成的，任何一方均有权向供方所在地有管辖权的人民法院提起诉讼。',
  other: '本合同自双方盖章之日起生效。\n本合同壹式贰份，供需双方各执壹份，自双方签字盖章后回传日生效，传真、复印件具有同等效力。\n本合同履行过程中，如需变更，须经双方协商一致并签订书面补充协议。\n后附参数。',
};
const contractSectionDefinitions = [
  { key: 'section2', label: '第二条 质量与技术标准' },
  { key: 'section3', label: '第三条 付款及结算期限、方式' },
  { key: 'section4', label: '第四条 交货时间、地点、验收及物权交付' },
  { key: 'section5', label: '第五条 违约责任' },
  { key: 'section6', label: '第六条 争议解决' },
  { key: 'section7', label: '第七条 其他约定' },
];
const details = ref(normalizeDetails({}, ''));
const auxiliaryExpenses = ref(normalizeFees([]));
const { object: businessSettingObject, loadBusinessSettings } = useBusinessSettings();
const contractTemplateSetting = businessSettingObject('contract_template', {});
const contractWorkspaceId = useId();
const contractRequiredMarks = computed(() => !props.optionalFields);
const attachmentCanEdit = computed(() => props.editing || props.attachmentEditable);
const contractNumberCanEdit = computed(() => props.editing || props.contractNumberEditable);
const contractNumberInput = ref(null);
const contractNumberError = ref('');
const persistedContractNumber = computed(() => String(
  props.record?.contractNo
  || props.record?.contractDetails?.contractNo
  || props.record?.details?.contractNo
  || '',
).trim());
const contractNumberChanged = computed(() => (
  String(details.value.contractNo || '').trim() !== persistedContractNumber.value
));

const buyerBusinessInfoEditing = ref(false);
const buyerBusinessInfoDraft = ref(normalizeBusinessInfo({}));
const buyerBusinessInfoSaving = ref(false);
const buyerBusinessInfoError = ref('');
const partyInfo = ref('');
const partyInfoContent = ref(null);
const partyInfoDiscard = ref('');
const partyInfoCustomerId = ref('');
const partyInfoInitial = ref({});
const partyInfoRevision = ref('');
const customerBusinessUpdates = ref({});
const partyInfoLabel = computed(() => ({ buyer: '签订单位', terminal: '终端用户', dealer: '经销商用户' })[partyInfo.value] || '签订单位');
const partyInfoFieldPrefix = computed(() => partyInfo.value === 'buyer' ? 'buyerBusinessInfo' : `${partyInfo.value}BusinessInfo`);
function selectedPartyCustomerId(target) {
  return String(target === 'buyer' ? details.value.buyerSourceId || ''
    : details.value.projectInfo?.[target === 'dealer' ? 'dealerCustomerId' : 'customerId'] || '').trim();
}
function openProjectBusinessInfoEditor({ target, customer }) {
  if (!props.editing || props.operationBusy || partyInfo.value || !['terminal', 'dealer'].includes(target)
    || !customer?.id || customer.deleted || customer.canEdit === false || String(customer.id) !== selectedPartyCustomerId(target)) return;
  partyInfoCustomerId.value = String(customer.id);
  partyInfoInitial.value = businessInfoFromCustomer(customer);
  partyInfoRevision.value = customer.updatedAt || '';
  buyerBusinessInfoDraft.value = clone(partyInfoInitial.value);
  buyerBusinessInfoError.value = '';
  buyerBusinessInfoEditing.value = true;
  partyInfo.value = target;
}
function partyInfoFieldError(key) {
  return (partyInfo.value === 'buyer' && hasError(`buyerBusinessInfo.${key}`))
    || (key === 'fullName' && Boolean(buyerBusinessInfoError.value) && !buyerBusinessInfoDraft.value.fullName.trim());
}
const buyerBusinessInfoDirty = computed(() => buyerBusinessInfoEditing.value
  && JSON.stringify(normalizeBusinessInfo(buyerBusinessInfoDraft.value)) !== JSON.stringify(normalizeBusinessInfo(partyInfoInitial.value)));
useUnsavedChangesGuard(() => buyerBusinessInfoDirty.value || buyerBusinessInfoSaving.value);
watch(partyInfo, value => emit('party-info-open-change', Boolean(value)));

function openBuyerBusinessInfoEditor() {
  if (props.operationBusy || buyerBusinessInfoSaving.value || !buyerBusinessInfoCanSave.value) return;
  partyInfoCustomerId.value = selectedPartyCustomerId('buyer');
  partyInfoInitial.value = normalizeBusinessInfo(details.value.buyerBusinessInfo);
  partyInfoRevision.value = '';
  beginBuyerBusinessInfoEdit();
  partyInfo.value = 'buyer';
}

function closePartyInfo() {
  partyInfo.value = '';
  partyInfoDiscard.value = '';
  partyInfoCustomerId.value = '';
  partyInfoInitial.value = {};
  partyInfoRevision.value = '';
  cancelBuyerBusinessInfoEdit();
}
function requestClosePartyInfo() {
  if (props.operationBusy || buyerBusinessInfoSaving.value || partyInfoDiscard.value) return;
  if (buyerBusinessInfoDirty.value) { partyInfoDiscard.value = 'close'; return; }
  closePartyInfo();
}
function discardPartyInfoChanges() {
  if (buyerBusinessInfoSaving.value) return;
  closePartyInfo();
}
async function revealField(key) {
  if (!key.startsWith('buyerBusinessInfo.') || !buyerBusinessInfoCanSave.value) return false;
  openBuyerBusinessInfoEditor();
  await nextTick();
  await nextTick();
  const field = partyInfoContent.value?.querySelector(`[data-field="${key}"]`);
  (field?.querySelector('input') || field)?.focus({ preventScroll: true });
  return true;
}

const productSearch = ref('');
const productResults = ref([]);
const productLoading = ref(false);
const productSearchOpen = ref(false);
const productError = ref('');
const productCatalogTotal = ref(0);
const productCatalogPage = ref(1);
const productCatalogPageSize = 12;
const defaultProductDomain = '自制设备';
const productDomainOptions = ref([defaultProductDomain]);
const productDomain = ref(defaultProductDomain);
const productCategoryA = ref('');
const productCategoryB = ref('');
const productCategoriesA = ref([]);
const productCategoriesB = ref([]);
const productHeaderFilters = reactive({ name: '', model: '', kingdeeCode: '', lifecycle: '' });
const productSelections = reactive({});
const productLifecycleFilterOptions = ['成熟产品'];
const customerSearch = ref('');
const customerOptions = ref([]);
const customerLoading = ref(false);
const customerFocused = ref(false);
const dealerSearch = ref('');
const dealerOptions = ref([]);
const dealerLoading = ref(false);
const dealerFocused = ref(false);
const buyerOptionCache = new Map();
const selectedBuyerReference = ref(null);
const buyerCreateOpen = ref(false);
const customerCreateTarget = ref('buyer');
const customerCreateRestoreFocus = ref(null);
const customerCreateError = ref('');
const customerCreateLabel = computed(() => ({ buyer: '签订单位', terminal: '终端用户', dealer: '经销商用户' })[customerCreateTarget.value]);
watch(buyerCreateOpen, value => emit('buyer-create-open-change', value));

function openCustomerCreator({ target, restoreFocus = null }) {
  if (!props.editing || props.operationBusy || buyerBusinessInfoSaving.value) return;
  if (!['buyer', 'terminal', 'dealer'].includes(target)) return;
  customerCreateTarget.value = target;
  customerCreateRestoreFocus.value = restoreFocus;
  customerCreateError.value = '';
  buyerCreateOpen.value = true;
}

function acceptCreatedBuyer(customer) {
  buyerCreateOpen.value = false;
  const target = customerCreateTarget.value;
  const isDealer = customer.categoryLevel1 === '经销商';
  if (target === 'buyer') {
    selectBuyerOption({ ...customer, buyerType: isDealer ? '经销商' : '终端用户' });
  } else if ((target === 'dealer') !== isDealer) {
    customerCreateError.value = `客户“${customer.fullName || customer.name}”已保存到 CRM，但一级分类${isDealer ? '为经销商，不能选为终端用户' : '不是经销商，不能选为经销商用户'}。请在 CRM 客户详情中核对分类后重新选择。`;
  } else {
    emitDetails({ ...details.value, projectInfo: { ...details.value.projectInfo,
      [target === 'dealer' ? 'dealerCustomerId' : 'customerId']: String(customer.id),
      [target === 'dealer' ? 'dealerCustomerName' : 'customerName']: customer.fullName || customer.name || '',
    } });
  }
}
const deliveryLocationInput = ref(null);
const productImportLoading = ref(false);
const productImportError = ref('');
const solutionOpportunityId = computed(() => {
  return props.record?.bindOpportunity !== false
    ? String(props.record?.opportunityId || '').trim() : '';
});
const { opening: solutionOpening, error: solutionOpenError, openSolution } = useOrderSolutionNavigation({
  recordId: () => String(props.record?.contractId || props.record?.id || ''),
  opportunityId: () => solutionOpportunityId.value,
  disabled: () => props.operationBusy || !solutionOpportunityId.value,
});
const attachmentInput = ref(null);
const attachmentPickerButton = ref(null);
const attachmentUploading = ref(false);
const attachmentError = ref('');
const attachmentDragging = ref(false);
const lockedContractNumberPending = computed(() => Boolean(
  props.contractNumberEditable && !props.editing && contractNumberChanged.value,
));
const contractNumberInteractionDisabled = computed(() => Boolean(
  props.operationBusy
  || props.contractNumberSaving
  || props.attachmentSaving
  || attachmentUploading.value,
));
const attachmentInteractionDisabled = computed(() => Boolean(
  props.operationBusy
  || props.contractNumberSaving
  || props.attachmentSaving
  || attachmentUploading.value
  || lockedContractNumberPending.value,
));
const attachmentDeleteTarget = ref(null);
const attachmentDeleteDialog = ref(null);
const attachmentDeleteCancelButton = ref(null);
const attachmentDeleteConfirmButton = ref(null);
const attachmentDeleteDialogId = useId();
const attachmentDeleteTitleId = `${attachmentDeleteDialogId}-title`;
const attachmentDeleteDescriptionId = `${attachmentDeleteDialogId}-description`;
const attachmentDeleteFilenameId = `${attachmentDeleteDialogId}-filename`;
let attachmentDeleteTrigger = null;
let attachmentFocusAfterSave = false;
const pdfPreviewLoading = ref(false);
const pdfPreviewError = ref('');
const pdfPreviewOpen = ref(false);
const pdfPreviewUrl = ref('');
const pdfPreviewFilename = ref('销售合同预览.pdf');
const feeCalculator = ref({
  open: false,
  key: '',
  name: '',
  distance: '',
  unitPrice: '',
  travelFee: '',
  lines: [],
});
let searchTimer = 0;
let customerSearchTimer = 0;
let dealerSearchTimer = 0;
let lineSequence = 0;
let productSearchRequest = 0;
let productImportRequest = 0;
let buyerBusinessInfoRequest = 0;
let buyerReferenceRequest = 0;
let loadedBuyerReferenceKey = '';
let productImportRecordKey = '';
let importedSolutionProductOpportunityId = '';
let importedSolutionProductAppliedId = '';
let importedSolutionProductLines = [];
let productLinesIntentionallyCleared = false;

const inputClass = 'h-9 w-full rounded-md border border-gray-200 bg-white px-2.5 text-sm text-gray-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100';
const textareaClass = 'w-full resize-y rounded-md border border-gray-200 bg-white px-2.5 py-2 text-sm leading-5 text-gray-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100';
const productCatalogPageCount = computed(() => Math.max(1, Math.ceil(productCatalogTotal.value / productCatalogPageSize)));
const productSelectionCount = computed(() => Object.keys(productSelections).length);
const signingCompanyValues = computed(() => signingCompanyOptions.value.map(option => option.value));
const sellerBankOptions = computed(() => {
  const companyId = String(props.record?.companyEntityId || '');
  const name = props.record?.sellerName || props.record?.signingCompany;
  const company = companyId
    ? signingCompanyOptions.value.find(item => item.id === companyId)
    : signingCompanyOptions.value.find(item => item.value === name || item.legacyValue === name);
  return (company?.bankAccounts || []).map(row => ({
    value: row.bankAccount, label: row.bankName, description: row.bankAccount,
  }));
});
function contractPersonnelOptions(rows) {
  return rows.map(employee => ({
    value: String(employee?.userId || employee?.id || '').trim(),
    label: String(employee?.name || employee?.userId || employee?.id || '').trim(),
    pinyin: employee?.pinyin || '',
    pinyinInitials: employee?.pinyinInitials || '',
    description: Array.isArray(employee?.departments) ? employee.departments.join('、') : '',
  })).filter(option => option.value && option.label);
}
const contractSalesOptions = computed(() => contractPersonnelOptions(contractPersonnel.value.sales));
const contractHandlerOptions = computed(() => contractPersonnelOptions(contractPersonnel.value.handlers));
const contractPersonnelDisabled = computed(() => Boolean(
  props.operationBusy || !contractPersonnelReady.value || contractPersonnelLoading.value || contractPersonnelLoadError.value,
));
const defaultSigningCompany = computed(() => (
  signingCompanyValues.value[0] || ''
));
const signingCompanyDisplayName = computed(() => {
  const value = String(props.record?.sellerName || props.record?.signingCompany || '').trim();
  const option = signingCompanyOptions.value.find(item => item.value === value || item.legacyValue === value);
  return option?.label || value || '未选择';
});
const buyerBusinessInfoCanSave = computed(() => Boolean(
  props.editing
  && ['终端用户', '经销商'].includes(details.value.buyerType)
  && String(details.value.buyerSourceId || '').trim(),
));
const displayedBuyerReference = computed(() => {
  const fallback = buyerReferenceFromRecord(props.record, details.value);
  const selected = selectedBuyerReference.value;
  const sourceId = String(details.value.buyerSourceId || '').trim();
  const buyerType = String(details.value.buyerType || '').trim();
  const selectedMatches = selected
    && String(selected.id || '').trim() === sourceId
    && String(selected.buyerType || '').trim() === buyerType;
  const reference = selectedMatches ? selected : fallback;
  return normalizeBuyerReference({
    ...reference,
    fullName: details.value.buyerBusinessInfo?.fullName
      || reference?.fullName
      || details.value.buyerName,
  }, buyerType);
});

function clone(value) {
  if (!value || typeof value !== 'object') return value;
  try {
    return structuredClone(value);
  } catch {
    return JSON.parse(JSON.stringify(value));
  }
}

function asNumber(value, fallback = 0) {
  const normalized = String(value ?? '').replace(/,/g, '').trim();
  if (!normalized) return fallback;
  const number = Number(normalized);
  return Number.isFinite(number) ? number : fallback;
}

function roundMoney(value) {
  return Number(asNumber(value).toFixed(2));
}

function optionalNumber(value) {
  if (value === '' || value === null || value === undefined) return '';
  const number = Number(String(value).replace(/,/g, '').trim());
  return Number.isFinite(number) ? Math.max(0, number) : '';
}

function normalizeBusinessInfo(value = {}) {
  const source = value && typeof value === 'object' ? value : {};
  return Object.fromEntries(businessInfoStorageKeys.map(key => [key, String(source[key] || (key === 'fullName' ? source.name : '') || '')]));
}

function normalizeTemplateSnapshot(value = {}) {
  const source = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const storedSections = source.sectionTemplates && typeof source.sectionTemplates === 'object' && !Array.isArray(source.sectionTemplates)
    ? source.sectionTemplates
    : {};
  const sectionTemplates = Object.fromEntries(
    contractSectionDefinitions
      .filter(({ key }) => typeof storedSections[key] === 'string' && storedSections[key].trim())
      .map(({ key }) => [key, storedSections[key]]),
  );
  if (!Object.keys(sectionTemplates).length) return {};
  return {
    templateName: String(source.templateName || ''),
    version: String(source.version || ''),
    sectionTemplates,
  };
}

function businessInfoFromCustomer(customer = {}) {
  return normalizeBusinessInfo({
    fullName: customer.fullName || customer.name || '',
    taxNumber: customer.taxNumber,
    bankName: customer.bankName,
    bankAccount: customer.bankAccount,
  });
}

function normalizeBuyerReference(customer = {}, buyerType = '') {
  const source = customer && typeof customer === 'object' ? customer : {};
  const businessInfo = source.businessInfo && typeof source.businessInfo === 'object'
    ? source.businessInfo
    : source.customerBusinessInfo && typeof source.customerBusinessInfo === 'object'
      ? source.customerBusinessInfo
      : {};
  const id = String(source.id || source.customerId || source.buyerSourceId || '').trim();
  const name = String(source.name || source.customerName || '').trim();
  const fullName = String(
    source.fullName
    || source.customerFullName
    || businessInfo.fullName
    || name,
  ).trim();
  const shortName = String(source.shortName || source.customerShortName || name || fullName).trim();
  return {
    ...source,
    id,
    name: name || shortName || fullName,
    fullName,
    shortName,
    owner: String(source.owner || source.sales || source.salesperson || '').trim(),
    buyerType: String(buyerType || source.buyerType || '').trim(),
  };
}

function buyerReferenceFromRecord(record = {}, contractDetails = {}) {
  const buyerType = String(contractDetails?.buyerType || '终端用户').trim();
  const sourceId = String(contractDetails?.buyerSourceId || '').trim();
  if (buyerType === '终端用户') {
    const customer = record?.customerBusinessInfo && typeof record.customerBusinessInfo === 'object'
      ? record.customerBusinessInfo
      : {};
    return normalizeBuyerReference({
      ...customer,
      id: sourceId || record?.customerId,
      name: customer.name || record?.customerName,
      shortName: customer.shortName || record?.customerName,
      fullName: contractDetails?.buyerBusinessInfo?.fullName
        || customer.fullName
        || record?.customerFullName
        || contractDetails?.buyerName,
      owner: customer.owner || record?.customerOwner || record?.owner,
    }, buyerType);
  }
  if (buyerType === '经销商') {
    return normalizeBuyerReference({
      id: sourceId || record?.dealerCustomerId,
      name: record?.dealerCustomerName,
      shortName: record?.dealerCustomerShortName || record?.dealerCustomerName,
      fullName: contractDetails?.buyerBusinessInfo?.fullName
        || record?.dealerCustomerFullName
        || contractDetails?.buyerName
        || record?.dealerCustomerName,
      owner: record?.dealerCustomerOwner || record?.owner,
    }, buyerType);
  }
  return normalizeBuyerReference({
    id: sourceId,
    name: contractDetails?.buyerName,
    fullName: contractDetails?.buyerBusinessInfo?.fullName || contractDetails?.buyerName,
    shortName: contractDetails?.buyerName,
  }, buyerType);
}

function buyerReferenceKey(reference = {}) {
  return `${String(reference.buyerType || '').trim()}:${String(reference.id || '').trim()}`;
}

function decimalInput(value, decimalPlaces = 2) {
  let normalized = String(value ?? '').replace(/[^\d.]/g, '');
  const firstDot = normalized.indexOf('.');
  if (firstDot >= 0) {
    normalized = `${normalized.slice(0, firstDot + 1)}${normalized.slice(firstDot + 1).replace(/\./g, '')}`;
    const [integer, decimals = ''] = normalized.split('.');
    normalized = `${integer || '0'}.${decimals.slice(0, decimalPlaces)}`;
  }
  return normalized.replace(/^0+(?=\d)/, '');
}

function formatMoney(value) {
  const number = asNumber(value);
  return `¥${number.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatChineseAmount(value) {
  const digits = ['零', '壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖'];
  const smallUnits = ['', '拾', '佰', '仟'];
  const bigUnits = ['', '万', '亿', '兆'];
  const cents = Math.max(0, Math.round(asNumber(value) * 100));
  const integer = Math.floor(cents / 100);
  const decimal = cents % 100;

  const sectionToChinese = (section) => {
    let text = '';
    let position = 0;
    let pendingZero = false;
    let remaining = section;
    while (remaining > 0) {
      const digit = remaining % 10;
      if (digit === 0) {
        if (text) pendingZero = true;
      } else {
        text = `${digits[digit]}${smallUnits[position]}${pendingZero ? '零' : ''}${text}`;
        pendingZero = false;
      }
      remaining = Math.floor(remaining / 10);
      position += 1;
    }
    return text;
  };

  let integerText = '';
  if (integer === 0) {
    integerText = digits[0];
  } else {
    const sections = [];
    let remaining = integer;
    while (remaining > 0) {
      sections.unshift(remaining % 10000);
      remaining = Math.floor(remaining / 10000);
    }
    sections.forEach((section, index) => {
      if (section === 0) {
        if (integerText && !integerText.endsWith('零')) integerText += '零';
        return;
      }
      if (integerText && section < 1000 && !integerText.endsWith('零')) integerText += '零';
      integerText += `${sectionToChinese(section)}${bigUnits[sections.length - index - 1] || ''}`;
    });
    integerText = integerText.replace(/零+$/g, '');
  }

  const jiao = Math.floor(decimal / 10);
  const fen = decimal % 10;
  if (!jiao && !fen) return `${integerText}元整`;
  let decimalText = '';
  if (jiao) decimalText += `${digits[jiao]}角`;
  if (fen) decimalText += `${!jiao ? '零' : ''}${digits[fen]}分`;
  return `${integerText}元${decimalText}`;
}

function explicitlyEmpty(source, key) {
  return Object.hasOwn(source, key) && !String(source[key] ?? '').trim();
}

function normalizeProductLine(row = {}, index = 0) {
  const hasSalePrice = row.salePrice !== '' && row.salePrice !== null && row.salePrice !== undefined;
  const fallbackSalePrice = Math.max(0, asNumber(row.salespersonPrice ?? row.unitPrice ?? row.factoryPrice));
  return {
    id: String(row.id || `contract-line-${Date.now()}-${index}-${++lineSequence}`),
    productId: row.productId ?? '',
    kingdeeCode: String(row.kingdeeCode || ''),
    productName: String(row.productName || row.label || ''),
    specModel: String(row.specModel || row.model || ''),
    brandModel: String(row.brandModel || row.brand || ''),
    customizationType: row.customizationType === 'custom' ? 'custom' : 'standard',
    unit: explicitlyEmpty(row, 'unit') ? '' : String(row.unit || row.quantityUnit || '套'),
    salePrice: explicitlyEmpty(row, 'salePrice') ? '' : hasSalePrice ? Math.max(0, asNumber(row.salePrice)) : fallbackSalePrice,
    quantity: explicitlyEmpty(row, 'quantity') ? '' : Math.max(1, Math.round(asNumber(row.quantity, 1))),
    taxRate: explicitlyEmpty(row, 'taxRate') ? '' : Math.min(100, Math.max(0, asNumber(row.taxRate, 13))),
    remark: String(row.remark || ''),
  };
}

function combinedDeliveryRecipient(delivery = {}) {
  const address = String(delivery.address || '').trim();
  const legacyContact = [
    String(delivery.consignee || '').trim(),
    String(delivery.phone || '').trim(),
  ].filter(Boolean).join(' ');
  if (!legacyContact || address.includes(legacyContact)) return address;
  return [address, legacyContact].filter(Boolean).join('\n');
}

function normalizeDetails(value, contractType, signingCompany = '', customerName = '', customerBusinessInfo = {}) {
  const source = value && typeof value === 'object' ? value : {};
  const payment = source.payment && typeof source.payment === 'object' ? source.payment : {};
  const delivery = source.delivery && typeof source.delivery === 'object' ? source.delivery : {};
  const internal = source.internal && typeof source.internal === 'object' ? source.internal : {};
  const sourceProductLines = Array.isArray(source.productLines) ? source.productLines : [];
  const productLines = sourceProductLines.map(normalizeProductLine);
  const advancePercent = Math.min(100, Math.max(0, asNumber(payment.advancePercent, 30)));
  const total = effectiveContractAmount({ ...source, productLines });
  const warrantyYears = optionalNumber(source.warrantyYears) === ''
    ? ''
    : Math.min(100, Math.max(1, Math.round(optionalNumber(source.warrantyYears))));
  const sourceWarrantyStatus = String(source.warrantyStatus || '').trim();
  const warrantyStatus = sourceWarrantyStatus === '无' || warrantyYears === '' ? '无' : '有';
  const buyerName = Object.prototype.hasOwnProperty.call(source, 'buyerName')
    ? String(source.buyerName || '')
    : String(customerName || '');
  const buyerType = buyerTypeOptions.includes(source.buyerType) ? source.buyerType : '终端用户';
  return {
    ...(source.projectInfo ? { projectInfo: normalizeProjectInfo(source.projectInfo) } : {}),
    contractNo: String(source.contractNo || ''),
    buyerType,
    buyerSourceId: String(source.buyerSourceId || ''),
    buyerName,
    buyerBusinessInfo: normalizeBusinessInfo(
      Object.prototype.hasOwnProperty.call(source, 'buyerBusinessInfo')
        ? source.buyerBusinessInfo
        : customerBusinessInfo,
    ),
    sellerBusinessInfo: normalizeBusinessInfo(source.sellerBusinessInfo),
    warrantyStatus,
    warrantyYears: warrantyStatus === '有' ? warrantyYears : '',
    productLines,
    ...(hasManualContractAmount(source) ? { contractAmountOverride: String(source.contractAmountOverride ?? '') } : {}),
    amountUppercase: contractAmountError(source) ? '' : formatChineseAmount(total),
    templateSnapshot: normalizeTemplateSnapshot(source.templateSnapshot),
    sectionOverrides: source.sectionOverrides && typeof source.sectionOverrides === 'object'
      ? Object.fromEntries(
        ['section2', 'section3', 'section4', 'section5', 'section6', 'section7']
          .filter(key => Object.prototype.hasOwnProperty.call(source.sectionOverrides, key))
          .map(key => [key, String(source.sectionOverrides[key] ?? '')]),
      )
      : {},
    attachments: normalizeContractAttachments(source.attachments),
    payment: {
      mode: payment.mode === 'manual' ? 'manual' : 'standard',
      advancePercent,
      advanceAmount: roundMoney(total * advancePercent / 100),
      beforeShipmentAmount: roundMoney(total * (100 - advancePercent) / 100),
      manualTerm: String(payment.manualTerm || ''),
    },
    delivery: {
      date: '',
      standardLeadDays: '',
      leadTimeText: deliveryTimeText(delivery),
      packageRequirement: Object.hasOwn(delivery, 'packageRequirement')
        ? String(delivery.packageRequirement ?? '') : '按我方标准包装，适合物流运输。',
      transportRequirement: Object.hasOwn(delivery, 'transportRequirement')
        ? String(delivery.transportRequirement ?? '') : '按双方确认的物流方式发运。',
      address: combinedDeliveryRecipient(delivery),
    },
    internal: {
      reviewNote: String(internal.reviewNote || ''),
      otherNote: String(internal.otherNote || ''),
    },
  };
}

function detailsPayload(value) {
  const source = value && typeof value === 'object' ? value : normalizeDetails({}, props.record?.contractType, props.record?.sellerName || props.record?.signingCompany);
  const payload = {
    ...(source.projectInfo ? { projectInfo: normalizeProjectInfo(source.projectInfo) } : {}),
    contractNo: String(source.contractNo || ''),
    buyerType: buyerTypeOptions.includes(source.buyerType) ? source.buyerType : '终端用户',
    buyerSourceId: String(source.buyerSourceId || ''),
    buyerName: String(source.buyerName || ''),
    buyerBusinessInfo: normalizeBusinessInfo(source.buyerBusinessInfo),
    sellerBusinessInfo: normalizeBusinessInfo(source.sellerBusinessInfo),
    warrantyStatus: warrantyStatusOptions.includes(source.warrantyStatus) ? source.warrantyStatus : '无',
    warrantyYears: source.warrantyStatus === '有' ? source.warrantyYears : '',
    ...(hasManualContractAmount(source) ? { contractAmountOverride: String(source.contractAmountOverride ?? '') } : {}),
    amountUppercase: String(source.amountUppercase || ''),
    sectionOverrides: clone(source.sectionOverrides || {}),
    attachments: normalizeContractAttachments(source.attachments),
    productLines: source.productLines.map(line => ({
      id: line.id,
      productId: line.productId,
      kingdeeCode: line.kingdeeCode,
      productName: line.productName,
      specModel: line.specModel,
      brandModel: line.brandModel,
      customizationType: line.customizationType,
      unit: line.unit,
      salePrice: line.salePrice,
      quantity: line.quantity,
      taxRate: line.taxRate,
      remark: line.remark,
    })),
    payment: {
      mode: source.payment.mode,
      advancePercent: source.payment.advancePercent,
      manualTerm: source.payment.manualTerm,
    },
    delivery: {
      date: source.delivery.date,
      standardLeadDays: source.delivery.standardLeadDays,
      leadTimeText: source.delivery.leadTimeText,
      packageRequirement: source.delivery.packageRequirement,
      transportRequirement: source.delivery.transportRequirement,
      address: source.delivery.address,
    },
    internal: {
      reviewNote: source.internal.reviewNote,
      otherNote: source.internal.otherNote,
    },
  };
  const templateSnapshot = normalizeTemplateSnapshot(source.templateSnapshot);
  if (Object.keys(templateSnapshot).length) payload.templateSnapshot = templateSnapshot;
  return payload;
}

function emitContractDetails(value, { initialization = false } = {}) {
  if (!props.editing) return false;
  const payload = detailsPayload(value);
  // Parent updates are observed by the deep record watcher. Do not emit the
  // same normalized payload again, or initialization can become a render loop.
  if (
    props.record?.contractDetails
    && JSON.stringify(payload) === JSON.stringify(props.record.contractDetails)
  ) return false;
  emit('update-field', 'contractDetails', payload, { initialization });
  return true;
}

function normalizeFees(value) {
  const rows = Array.isArray(value) ? value : [];
  return feeDefinitions.map((definition, index) => {
    const source = rows.find(row => String(row?.key || '') === definition.key)
      || rows.find(row => String(row?.name || '') === definition.name)
      || rows[index]
      || {};
    const rawPayer = String(source.payer || '').trim();
    const payer = payerOptions.includes(rawPayer)
      ? rawPayer
      : Object.prototype.hasOwnProperty.call(source, 'payer') ? '' : '客户承担';
    return {
      key: definition.key,
      name: definition.name,
      payer,
      budget: source.budget === null || source.budget === undefined ? '' : decimalInput(source.budget),
      note: String(source.note || ''),
      estimate: source.estimate && typeof source.estimate === 'object' ? clone(source.estimate) : {},
    };
  });
}

let lastRecordId = null;

watch(
  () => props.record,
  (record) => {
    const recordId = String(record?.id || '').trim();
    if (recordId !== lastRecordId) {
      productLinesIntentionallyCleared = false;
      closePartyInfo();
      customerBusinessUpdates.value = {};
      buyerBusinessInfoRequest += 1;
      buyerBusinessInfoEditing.value = false;
      buyerBusinessInfoSaving.value = false;
      buyerBusinessInfoError.value = '';
      buyerBusinessInfoDraft.value = normalizeBusinessInfo({});
      selectedBuyerReference.value = null;
      loadedBuyerReferenceKey = '';
      buyerReferenceRequest += 1;
    }
    const customerName = String(record?.customerFullName || record?.customerName || '').trim();
    const nextDetails = normalizeDetails(
      record?.contractDetails,
      record?.contractType || '标准合同',
      record?.sellerName || record?.signingCompany || '迈杰',
      customerName,
      record?.customerBusinessInfo || {},
    );
    if (!nextDetails.attachments.length) {
      nextDetails.attachments = normalizeContractAttachments(record?.contractAttachment);
    }
    if (
      !recordHasContractProductLines(record)
      && importedSolutionProductOpportunityId === sourceOpportunityId(record)
      && importedSolutionProductLines.length
    ) {
      nextDetails.productLines = clone(importedSolutionProductLines);
      syncPayment(nextDetails);
    }
    details.value = nextDetails;
    syncSelectedBuyerReference(record, nextDetails);
    auxiliaryExpenses.value = normalizeFees(record?.auxiliaryExpenses);
    loadInitialSolutionProducts(record);
    initializeContractDefaults(record);
    lastRecordId = recordId;
    // An empty buyer is intentional for the standalone "其他" buyer type. Only
    // backfill the linked customer while the buyer is a terminal user (or the
    // legacy payload has no buyer type yet); otherwise the parent update would
    // immediately trigger this deep watcher again and lock the form in a loop.
    const sourceBuyerType = String(record?.contractDetails?.buyerType || '').trim();
    const canBackfillCustomer = !sourceBuyerType || sourceBuyerType === '终端用户';
    if (props.editing && customerName && canBackfillCustomer && (
      !String(record?.contractDetails?.buyerName || '').trim()
      || !Object.values(record?.contractDetails?.buyerBusinessInfo || {}).some(Boolean)
    )) {
      emitContractDetails(nextDetails, { initialization: true });
    }
  },
  { immediate: true, deep: true },
);

watch(
  () => props.editing,
  (editing) => {
    if (editing) {
      initializeContractDefaults(props.record);
      applyImportedSolutionProducts();
      return;
    }
    closeFeeCalculator();
    closeProductSearch();
    if (!recordHasContractProductLines(props.record)) importedSolutionProductAppliedId = '';
  },
);

const productLines = computed(() => details.value.productLines);
const contractAttachments = computed(() => normalizeContractAttachments(
  props.record?.contractAttachment?.length ? props.record.contractAttachment : details.value.attachments,
));
const contractDetailAttachments = computed(() => normalizeContractAttachments(details.value.attachments));
const productTotal = computed(() => roundMoney(productLines.value.reduce((sum, line) => sum + line.salePrice * line.quantity, 0)));
const contractAmount = computed(() => effectiveContractAmount(details.value));
const manualAmountError = computed(() => {
  if (props.optionalFields && !String(details.value.contractAmountOverride ?? '').trim()) return '';
  return contractAmountError(details.value);
});
const contractAmountInput = computed(() => hasManualContractAmount(details.value)
  ? details.value.contractAmountOverride : contractAmount.value.toFixed(2));
const displayedAdvanceAmount = computed(() => roundMoney(contractAmount.value * details.value.payment.advancePercent / 100));
const displayedBeforeShipmentAmount = computed(() => roundMoney(contractAmount.value - displayedAdvanceAmount.value));
const feeCalculation = computed(() => calculateFee(feeCalculator.value));
const contractSectionFieldValues = computed(() => {
  const advancePercent = Number(details.value.payment.advancePercent || 0);
  const balancePercent = Math.max(0, 100 - advancePercent);
  const advanceAmount = formatMoney(displayedAdvanceAmount.value);
  const balanceAmount = formatMoney(displayedBeforeShipmentAmount.value);
  const feeTerms = auxiliaryExpenses.value
    .filter(row => row.payer)
    .map(row => `${row.name}由${row.payer === '我方承担' ? '乙方' : '甲方'}承担`)
    .join('；') || '按双方约定执行';
  const paymentTerm = paymentTermText(details.value.payment, contractAmount.value);
  return {
    projectName: String(props.record?.name || ''),
    customerName: String(props.record?.customerName || ''),
    buyerName: String(details.value.buyerName || props.record?.customerFullName || props.record?.customerName || ''),
    sellerName: String(props.record?.sellerName || props.record?.signingCompany || ''),
    contractAmount: formatMoney(contractAmount.value),
    contractAmountUppercase: String(details.value.amountUppercase || formatChineseAmount(contractAmount.value)),
    contractNo: String(details.value.contractNo || ''),
    signingDate: String(props.record?.contractSigningDate || ''),
    deliveryDays: String(details.value.delivery.leadTimeText || ''),
    deliveryAddress: String(details.value.delivery.address || '待定'),
    warrantyYears: details.value.warrantyStatus === '有'
      ? (details.value.warrantyYears === '' ? '' : `${details.value.warrantyYears}年`)
      : '无质保',
    warrantyClause: details.value.warrantyStatus === '有' && details.value.warrantyYears !== ''
      ? `质保${details.value.warrantyYears}年。`
      : '',
    advancePercent: `${advancePercent}%`,
    advanceAmount,
    balancePercent: `${balancePercent}%`,
    balanceAmount,
    sellerBankName: String(details.value.sellerBusinessInfo.bankName || ''),
    sellerBankAccount: String(details.value.sellerBusinessInfo.bankAccount || ''),
    paymentTerm,
    deliveryDate: String(details.value.delivery.date || ''),
    deliveryTimeText: String(details.value.delivery.leadTimeText || ''),
    feeTerms,
    packageRequirement: String(details.value.delivery.packageRequirement || '按双方约定执行'),
    transportRequirement: String(details.value.delivery.transportRequirement || '按双方约定执行'),
    deliverySummary: String(details.value.delivery.leadTimeText || '').replace(/。$/, '') || '待定',
  };
});
const contractSectionDefaultTexts = computed(() => {
  const detailsValue = details.value;
  const paymentText = '3.1 付款方式：〔paymentTerm〕\n乙方收款账户信息如下：\n账户名：〔sellerName〕\n开户行：〔sellerBankName〕\n账  号：〔sellerBankAccount〕';
  const dynamicDefaults = {
    section2: `${standardClauses.quality}\n〔warrantyClause〕`,
    section3: `${paymentText}\n3.2 ${standardClauses.invoice}`,
    section4: `4.1 交货时间：〔deliveryDays〕。\n4.2 交货地点：〔deliveryAddress〕\n（具体地址，避免有分校或因地址不明确发错货的情况）。若甲方因其他特殊情况变更交货地点，必须在乙方发货前及时告知乙方，甲方承担实际运费差价。\n4.3 包装、运输及费用承担：包装要求：〔packageRequirement〕；运输要求：〔transportRequirement〕；费用承担：〔feeTerms〕。\n4.4 货物保管权交接及货物的签收：\n${standardClauses.custodySignoff}\n4.5 货物物权交接约定：\n${standardClauses.ownershipTransfer}`,
    section5: standardClauses.breach,
    section6: standardClauses.dispute,
    section7: standardClauses.other,
  };
  const snapshotTemplates = detailsValue.templateSnapshot?.sectionTemplates;
  const configuredTemplates = snapshotTemplates && Object.keys(snapshotTemplates).length
    ? snapshotTemplates
    : contractTemplateSetting.value?.sectionTemplates;
  if (!configuredTemplates || typeof configuredTemplates !== 'object' || Array.isArray(configuredTemplates)) {
    return dynamicDefaults;
  }
  return Object.fromEntries(contractSectionDefinitions.map(({ key }) => {
    const configuredText = configuredTemplates[key];
    return [key, typeof configuredText === 'string' && configuredText.trim()
      ? configuredText
      : dynamicDefaults[key]];
  }));
});
const qualityTerms = computed(() => sectionText({ key: 'section2' }));
const paymentIsFullSection = computed(() => hasSectionText(details.value, 'section3'));
const deliveryIsFullSection = computed(() => hasSectionText(details.value, 'section4'));
const paymentTerms = computed(() => paymentIsFullSection.value
  ? sectionText({ key: 'section3' }) : paymentTermText(details.value.payment, contractAmount.value));
const historicalOtherSections = computed(() => contractSectionDefinitions.filter(section =>
  ['section5', 'section6', 'section7'].includes(section.key) && hasSectionText(details.value, section.key)));

const displayedContractType = computed(() => (
  props.record?.contractType === '非标合同' ? '非标合同' : '标准合同'
));
const contractPreviewReady = computed(() => validateContractSaveDraft({
  ...props.record,
  contractDetails: detailsForSave(),
}).missing.length === 0);
const pdfActionAvailable = computed(() => (
  contractPreviewReady.value
  && displayedContractType.value === '标准合同'
  && !props.operationBusy
  && !props.contractNumberSaving
  && Boolean(String(props.record?.contractId || props.record?.id || props.record?.opportunityId || '').trim())
));

function hasError(key) {
  if (key === 'contractNo' && contractNumberError.value) return true;
  const errors = props.fieldErrors;
  if (typeof errors?.has === 'function') return errors.has(key);
  if (Array.isArray(errors)) return errors.includes(key);
  return Boolean(errors?.[key]);
}

function hasErrorPrefix(prefix) {
  const errors = props.fieldErrors;
  const keys = typeof errors?.values === 'function'
    ? [...errors.values()]
    : Array.isArray(errors)
      ? errors
      : Object.keys(errors || {}).filter(key => errors[key]);
  return keys.some(key => key === prefix || String(key).startsWith(`${prefix}.`));
}

function fieldInputClass(key, extra = '') {
  const errorClass = hasError(key)
    ? 'border-red-400 ring-2 ring-red-100 focus:border-red-400 focus:ring-red-100'
    : '';
  return `${inputClass} ${errorClass} ${extra}`.trim();
}

function fieldTextareaClass(key, extra = '') {
  const errorClass = hasError(key)
    ? 'border-red-400 ring-2 ring-red-100 focus:border-red-400 focus:ring-red-100'
    : '';
  return `${textareaClass} ${errorClass} ${extra}`.trim();
}

function emitBaseField(key, value) {
  if (!props.editing) return;
  emit('update-field', key, value);
}

async function loadContractPersonnel() {
  if (contractPersonnelDisposed || !props.editing || contractPersonnelLoading.value) return;
  const requestId = ++contractPersonnelRequest;
  const identity = loginSessionIdentityKey(loadLoginSession());
  contractPersonnelIdentity = identity;
  contractPersonnel.value = { sales: [], handlers: [] };
  contractPersonnelReady.value = false;
  contractPersonnelLoading.value = true;
  contractPersonnelLoadError.value = '';
  const isCurrent = () => !contractPersonnelDisposed && requestId === contractPersonnelRequest
    && identity === loginSessionIdentityKey(loadLoginSession());
  try {
    const data = await loadOrderRoleDirectory();
    if (!isCurrent()) return;
    if (data?.capabilities?.orderRoleCandidates !== true || !Array.isArray(data.sales) || !Array.isArray(data.handlers)) {
      throw new Error('订单岗位人员目录暂不可用，请重试');
    }
    contractPersonnel.value = { sales: data.sales, handlers: data.handlers };
    contractPersonnelReady.value = true;
  } catch (error) {
    if (!isCurrent()) return;
    contractPersonnel.value = { sales: [], handlers: [] };
    contractPersonnelLoadError.value = Number(error?.status) === 404
      ? '订单岗位人员目录尚未上线，请稍后重试'
      : error?.message || '订单岗位人员加载失败，请重试';
  } finally {
    if (isCurrent()) contractPersonnelLoading.value = false;
  }
}

function handleContractPersonnelSessionChange() {
  const identity = loginSessionIdentityKey(loadLoginSession());
  if (identity === contractPersonnelIdentity) return;
  ++contractPersonnelRequest;
  contractPersonnelIdentity = identity;
  contractPersonnel.value = { sales: [], handlers: [] };
  contractPersonnelReady.value = false;
  contractPersonnelLoading.value = false;
  contractPersonnelLoadError.value = '';
  if (props.editing) loadContractPersonnel();
}

onMounted(() => window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handleContractPersonnelSessionChange));
onBeforeUnmount(() => {
  contractPersonnelDisposed = true;
  ++contractPersonnelRequest;
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handleContractPersonnelSessionChange);
});

function chooseContractPerson(kind, userId) {
  if (!props.editing || contractPersonnelDisabled.value || !['owner', 'business'].includes(kind)
    || contractPersonnelIdentity !== loginSessionIdentityKey(loadLoginSession())) return;
  const normalizedUserId = String(userId || '').trim();
  const options = kind === 'owner' ? contractSalesOptions.value : contractHandlerOptions.value;
  const option = options.find(item => item.value === normalizedUserId);
  if (normalizedUserId && !option) return;
  if (kind === 'owner') {
    emitBaseField('ownerUserId', normalizedUserId);
    emitBaseField('owner', option?.label || '');
    return;
  }
  emitBaseField('businessUserId', normalizedUserId);
  emitBaseField('businessUserName', option?.label || '');
}

function clearOutOfScopeInitialPeople() {
  if (!props.creating || !props.editing || contractPersonnelDisabled.value) return;
  for (const [idKey, nameKey, options] of [
    ['ownerUserId', 'owner', contractSalesOptions.value],
    ['businessUserId', 'businessUserName', contractHandlerOptions.value],
  ]) {
    const userId = String(props.record?.[idKey] || '').trim();
    if (!userId || options.some(option => option.value === userId)) continue;
    emit('update-field', idKey, '', { initialization: true });
    emit('update-field', nameKey, '', { initialization: true });
  }
}

watch(
  () => [props.creating, props.editing, props.operationBusy, contractPersonnelReady.value,
    props.record?.ownerUserId, props.record?.businessUserId],
  clearOutOfScopeInitialPeople,
);

function updateBuyerName(value) {
  // 甲方来自关联客户资料，合同表单不再允许单独修改。
  return value;
}

function customerDisplayAddress(customer = {}) {
  return [customer?.province, customer?.city].filter(Boolean).join('-') || '-';
}

function closeCustomerPicker() {
  customerFocused.value = false;
  customerSearch.value = '';
  customerLoading.value = false;
  window.clearTimeout(customerSearchTimer);
}

function closeDealerPicker() {
  dealerFocused.value = false;
  dealerSearch.value = '';
  dealerOptions.value = [];
  dealerLoading.value = false;
  window.clearTimeout(dealerSearchTimer);
}

function opportunityBuyerOptions() {
  const record = props.record || {};
  const options = [];
  const terminalId = String(record.customerId || '').trim();
  const terminalName = String(record.customerFullName || record.customerName || '').trim();
  if (terminalId && terminalName) {
    options.push(normalizeBuyerReference({
      id: terminalId,
      name: record.customerName || terminalName,
      shortName: record.customerName || terminalName,
      fullName: record.customerFullName || terminalName,
      province: record.customerProvince || '',
      city: record.customerCity || '',
      owner: record.customerBusinessInfo?.owner || record.customerOwner || record.owner || '',
      buyerType: '终端用户',
      isOpportunityBuyer: true,
    }, '终端用户'));
  }
  const dealerId = String(record.dealerCustomerId || '').trim();
  const dealerName = String(record.dealerCustomerName || '').trim();
  if (dealerId && dealerName) {
    options.push(normalizeBuyerReference({
      id: dealerId,
      name: dealerName,
      shortName: record.dealerCustomerShortName || dealerName,
      fullName: record.dealerCustomerFullName || dealerName,
      province: record.dealerCustomerProvince || '',
      city: record.dealerCustomerCity || '',
      owner: record.dealerCustomerOwner || record.owner || '',
      buyerType: '经销商',
      isOpportunityBuyer: true,
    }, '经销商'));
  }
  return options;
}

async function syncSelectedBuyerReference(record = {}, contractDetails = {}, { force = false } = {}) {
  const fallback = buyerReferenceFromRecord(record, contractDetails);
  const key = buyerReferenceKey(fallback);
  if (!fallback.id || !['终端用户', '经销商'].includes(fallback.buyerType)) {
    loadedBuyerReferenceKey = '';
    selectedBuyerReference.value = fallback;
    return;
  }
  if (buyerReferenceKey(selectedBuyerReference.value || {}) !== key) {
    selectedBuyerReference.value = fallback;
  }
  if (!force && loadedBuyerReferenceKey === key) return;
  loadedBuyerReferenceKey = key;
  const requestId = ++buyerReferenceRequest;
  try {
    const customer = await loadCustomer(fallback.id);
    if (
      requestId !== buyerReferenceRequest
      || buyerReferenceKey({ buyerType: details.value.buyerType, id: details.value.buyerSourceId }) !== key
    ) return;
    selectedBuyerReference.value = normalizeBuyerReference({ ...fallback, ...(customer || {}) }, fallback.buyerType);
  } catch {
    // The record snapshot remains usable when CRM is temporarily unavailable.
  }
}

async function searchContractBuyers({ q = '' } = {}) {
  const query = q.trim().toLowerCase();
  const matchesQuery = item => !query || `${item.fullName} ${item.shortName} ${item.name} ${item.owner}`.toLowerCase().includes(query);
  const [customerData, dealerRows] = await Promise.all([
    loadCustomers({ reference: 1, q: q.trim(), limit: 40, includeMeta: 0 }),
    loadCrmDealers({ q: q.trim(), limit: 40, lite: 1 }),
  ]);
  const terminalUsers = (customerData?.customers || [])
    .filter(customer => !customer.deleted && String(customer.categoryLevel1 || '').trim() !== '经销商')
    .map(customer => normalizeBuyerReference(customer, '终端用户'));
  const dealers = (dealerRows || []).filter(customer => !customer.deleted)
    .map(customer => normalizeBuyerReference(customer, '经销商'));
  const current = new Map([...terminalUsers, ...dealers].map(buyer => [buyerReferenceKey(buyer), buyer]));
  const seen = new Set();
  const candidates = [...opportunityBuyerOptions().map(buyer => current.get(buyerReferenceKey(buyer)) || buyer), ...current.values()];
  const options = [];
  for (const buyer of candidates) {
    const value = buyerReferenceKey(buyer);
    if (!buyer.id || seen.has(value) || !matchesQuery(buyer)) continue;
    seen.add(value);
    buyerOptionCache.set(value, buyer);
    options.push({ value, label: buyer.fullName || buyer.name, description: buyer.owner });
  }
  return { items: options, hasMore: false };
}

function chooseBuyer(value) {
  if (!props.editing || props.operationBusy || buyerBusinessInfoSaving.value) return;
  if (!value) { setBuyerType('其他'); return; }
  selectBuyerOption(buyerOptionCache.get(value));
}

function selectBuyerOption(option) {
  if (!props.editing || props.operationBusy || !option?.id || !['终端用户', '经销商'].includes(option.buyerType)) return;
  const buyer = normalizeBuyerReference(option, option.buyerType);
  if (buyer.buyerType === '终端用户') {
    emit('select-customer', buyer);
    setBuyerType('终端用户');
  } else {
    emitBaseField('dealerCustomerId', buyer.id);
    emitBaseField('dealerCustomerName', buyer.shortName || buyer.name || '');
    emitBaseField('dealerCustomerProvince', buyer.province || '');
    emitBaseField('dealerCustomerCity', buyer.city || '');
    setBuyerType('经销商');
  }
  selectedBuyerReference.value = buyer;
  loadedBuyerReferenceKey = buyerReferenceKey(buyer);
  loadBuyerBusinessInfo(buyer, buyer.buyerType);
}

async function searchContractDealers() {
  if (!dealerFocused.value) return;
  dealerLoading.value = true;
  try {
    const rows = await loadCrmDealers({ q: dealerSearch.value.trim(), limit: 40, lite: 0 });
    dealerOptions.value = Array.isArray(rows) ? rows.filter(row => !row.deleted) : [];
  } catch {
    dealerOptions.value = [];
  } finally {
    dealerLoading.value = false;
  }
}

function scheduleContractDealerSearch(delay = 180) {
  window.clearTimeout(dealerSearchTimer);
  dealerSearchTimer = window.setTimeout(searchContractDealers, delay);
}

function openDealerPicker() {
  if (!props.editing) return;
  dealerSearch.value = '';
  dealerFocused.value = true;
  searchContractDealers();
}

function selectContractDealer(dealer) {
  if (!props.editing || !dealer?.id) return;
  emitBaseField('dealerCustomerId', dealer.id);
  emitBaseField('dealerCustomerName', dealer.name || '');
  emitBaseField('dealerCustomerProvince', dealer.province || '');
  emitBaseField('dealerCustomerCity', dealer.city || '');
  setBuyerType('经销商');
  loadBuyerBusinessInfo(dealer, '经销商');
  closeDealerPicker();
}

async function searchContractCustomers() {
  if (!customerFocused.value) return;
  customerLoading.value = true;
  try {
    const data = await loadCustomers({
      reference: 1,
      q: customerSearch.value.trim(),
      limit: 40,
      includeMeta: 0,
    });
    customerOptions.value = Array.isArray(data.customers)
      ? data.customers.filter(customer => !customer.deleted)
      : [];
  } catch {
    customerOptions.value = [];
  } finally {
    customerLoading.value = false;
  }
}

function scheduleContractCustomerSearch(delay = 180) {
  window.clearTimeout(customerSearchTimer);
  customerSearchTimer = window.setTimeout(searchContractCustomers, delay);
}

function openCustomerPicker() {
  if (!props.editing) return;
  customerSearch.value = '';
  customerFocused.value = true;
  searchContractCustomers();
}

function selectContractCustomer(customer) {
  if (!props.editing || !customer?.id) return;
  emit('select-customer', customer);
  setBuyerType('终端用户');
  loadBuyerBusinessInfo(customer, '终端用户');
  closeCustomerPicker();
}

async function loadBuyerBusinessInfo(customer, expectedBuyerType = '', { initialization = false } = {}) {
  if (!props.editing || !customer) return;
  const requestId = ++buyerBusinessInfoRequest;
  let source = customer;
  try {
    if (customer.id) {
      const response = await loadCustomer(customer.id);
      source = response?.item || response || customer;
    }
  } catch {
    source = customer;
  }
  if (
    requestId !== buyerBusinessInfoRequest
    || !props.editing
    || (expectedBuyerType && details.value.buyerType !== expectedBuyerType)
  ) return;
  const buyerType = expectedBuyerType || details.value.buyerType;
  const reference = normalizeBuyerReference({ ...customer, ...source }, buyerType);
  selectedBuyerReference.value = reference;
  loadedBuyerReferenceKey = buyerReferenceKey(reference);
  const next = clone(details.value);
  next.buyerSourceId = reference.id;
  next.buyerName = reference.fullName || reference.name;
  next.buyerBusinessInfo = businessInfoFromCustomer(source);
  emitDetails(next, { initialization });
}

function setBuyerType(value) {
  if (!props.editing || !buyerTypeOptions.includes(value)) return;
  buyerBusinessInfoRequest += 1;
  buyerReferenceRequest += 1;
  loadedBuyerReferenceKey = '';
  selectedBuyerReference.value = null;
  buyerBusinessInfoEditing.value = false;
  buyerBusinessInfoError.value = '';
  buyerBusinessInfoDraft.value = normalizeBusinessInfo({});
  const next = clone(details.value);
  next.buyerType = value;
  next.buyerSourceId = '';
  next.buyerName = '';
  next.buyerBusinessInfo = normalizeBusinessInfo({});
  if (value === '终端用户') {
    const sourceId = String(props.record?.customerId || '').trim();
    const sourceName = String(props.record?.customerFullName || props.record?.customerName || '').trim();
    if (sourceId) {
      next.buyerSourceId = sourceId;
      next.buyerName = sourceName;
      next.buyerBusinessInfo = businessInfoFromCustomer(props.record?.customerBusinessInfo || {});
    }
  } else if (value === '经销商') {
    const sourceId = String(props.record?.dealerCustomerId || '').trim();
    const sourceName = String(props.record?.dealerCustomerName || '').trim();
    if (sourceId) {
      next.buyerSourceId = sourceId;
      next.buyerName = sourceName;
    }
  }
  emitDetails(next);
  if (next.buyerSourceId && value !== '其他') {
    loadBuyerBusinessInfo({ id: next.buyerSourceId, name: next.buyerName }, value);
  }
}

function beginBuyerBusinessInfoEdit() {
  if (!buyerBusinessInfoCanSave.value || props.operationBusy) return;
  buyerBusinessInfoError.value = '';
  buyerBusinessInfoDraft.value = normalizeBusinessInfo(details.value.buyerBusinessInfo);
  buyerBusinessInfoEditing.value = true;
}

function cancelBuyerBusinessInfoEdit() {
  buyerBusinessInfoEditing.value = false;
  buyerBusinessInfoError.value = '';
  buyerBusinessInfoDraft.value = normalizeBusinessInfo({});
}

function updateBuyerBusinessInfoDraft(key, value) {
  if (!buyerBusinessInfoEditing.value || !customerBusinessInfoFields.some(field => field.key === key)) return;
  buyerBusinessInfoDraft.value = {
    ...normalizeBusinessInfo(buyerBusinessInfoDraft.value),
    [key]: String(value ?? ''),
  };
}

async function saveBuyerBusinessInfo() {
  if (!props.editing || !partyInfo.value || buyerBusinessInfoSaving.value || props.operationBusy) return;
  const target = partyInfo.value;
  const customerId = partyInfoCustomerId.value;
  const label = partyInfoLabel.value;
  if (!customerId || customerId !== selectedPartyCustomerId(target)) return;
  if (!String(buyerBusinessInfoDraft.value.fullName || '').trim()) {
    buyerBusinessInfoError.value = `请填写${label}工商信息全称`;
    partyInfoContent.value?.querySelector('input')?.focus();
    return;
  }
  buyerBusinessInfoSaving.value = true;
  buyerBusinessInfoError.value = '';
  await trackPageWrite(async () => {
    try {
      const current = await loadCustomer(customerId);
      if (!current?.id || current.deleted) throw new Error(`${label}客户不存在或已被删除`);
      if (current.canEdit === false) throw new Error('当前账号无权编辑该客户');
      if (customerId !== selectedPartyCustomerId(target) || partyInfo.value !== target) return;
      const info = normalizeBusinessInfo(buyerBusinessInfoDraft.value);
      const saved = await saveCustomer({
        id: customerId,
        isNew: false,
        businessInfoOnly: true,
        updatedAt: partyInfoRevision.value || current.updatedAt || '',
        fullName: info.fullName.trim(),
        taxNumber: info.taxNumber,
      });
      if (String(saved?.id || '') !== customerId) throw new Error(`${label}工商信息保存失败`);
      if (customerId !== selectedPartyCustomerId(target) || partyInfo.value !== target) return;
      customerBusinessUpdates.value = { ...customerBusinessUpdates.value, [customerId]: saved };
      const next = clone(details.value);
      for (const [idKey, nameKey] of [['customerId', 'customerName'], ['dealerCustomerId', 'dealerCustomerName']]) {
        if (String(next.projectInfo?.[idKey] || '') === customerId) {
          next.projectInfo[nameKey] = saved.fullName || saved.name || info.fullName;
        }
      }
      if (String(next.buyerSourceId || '') === customerId) {
        buyerBusinessInfoRequest += 1;
        next.buyerBusinessInfo = businessInfoFromCustomer(saved);
        next.buyerName = saved.fullName || saved.name || info.fullName;
        if (next.buyerType === '终端用户') {
          emit('update-field', 'customerFullName', next.buyerName);
          emit('update-field', 'customerBusinessInfo', next.buyerBusinessInfo);
        }
        const currentReference = displayedBuyerReference.value;
        selectedBuyerReference.value = normalizeBuyerReference({
          ...currentReference, ...saved,
          shortName: saved.shortName || currentReference.shortName,
          owner: saved.owner || currentReference.owner,
        }, next.buyerType);
        loadedBuyerReferenceKey = buyerReferenceKey(selectedBuyerReference.value);
      }
      emitDetails(next);
      closePartyInfo();
    } catch (error) {
      buyerBusinessInfoError.value = error instanceof Error ? error.message : `${label}工商信息保存失败`;
    } finally {
      buyerBusinessInfoSaving.value = false;
    }
  });
}

function updateBuyerNameValue(value) {
  if (!props.editing) return;
  const next = clone(details.value);
  next.buyerName = String(value ?? '');
  if (next.buyerType === '其他') next.buyerSourceId = '';
  emitDetails(next);
}

function updateContractCustomerSearch(value) {
  if (!props.editing) return;
  const nextValue = String(value ?? '');
  customerSearch.value = nextValue;
  // Typing replaces the previously selected customer.  Keep the name editable
  // while clearing the stale ID so the backend does not validate the old row.
  emitBaseField('customerId', '');
  emitBaseField('customerName', nextValue);
  if (details.value.buyerType === '终端用户') {
    const next = clone(details.value);
    next.buyerName = nextValue;
    next.buyerSourceId = '';
    next.buyerBusinessInfo = normalizeBusinessInfo({});
    emitDetails(next);
  }
  scheduleContractCustomerSearch();
}

function updateContractDealerSearch(value) {
  if (!props.editing) return;
  const nextValue = String(value ?? '');
  dealerSearch.value = nextValue;
  emitBaseField('dealerCustomerId', '');
  emitBaseField('dealerCustomerName', nextValue);
  if (details.value.buyerType === '经销商') {
    const next = clone(details.value);
    next.buyerName = nextValue;
    next.buyerSourceId = '';
    next.buyerBusinessInfo = normalizeBusinessInfo({});
    emitDetails(next);
  }
  scheduleContractDealerSearch();
}

function initializeContractDefaults(record) {
  if (!props.editing) return;
  const initializeField = (key, value) => emit('update-field', key, value, { initialization: true });
  const legacyModifiedStandard = ['标准合同（改）', '标准微调合同'].includes(record?.contractType);
  if (legacyModifiedStandard) {
    initializeField('contractType', '标准合同');
  } else if (!supportedContractTypes.has(record?.contractType)) {
    initializeField('contractType', '标准合同');
  }
  const currentSeller = String(record?.sellerName || record?.signingCompany || '').trim();
  const sourceCompany = signingCompanyOptions.value.find(item => item.value === currentSeller || item.legacyValue === currentSeller);
  if (sourceCompany && (sourceCompany.value !== currentSeller || !record?.companyEntityId)) {
    initializeField('sellerName', sourceCompany.value);
    initializeField('signingCompany', sourceCompany.value);
    initializeField('companyEntityId', sourceCompany.id);
    if (!Object.values(record?.companyBusinessInfo || {}).some(Boolean)) {
      initializeField('companyBusinessInfo', normalizeBusinessInfo(sourceCompany));
    }
  }
  if (!currentSeller && defaultSigningCompany.value) {
    const selectedCompany = signingCompanyOptions.value.find(item => item.value === defaultSigningCompany.value);
    initializeField('sellerName', defaultSigningCompany.value);
    initializeField('signingCompany', defaultSigningCompany.value);
    initializeField('companyEntityId', selectedCompany?.id || '');
    initializeField('companyBusinessInfo', normalizeBusinessInfo(selectedCompany || {}));
  }
  const sourceFees = Array.isArray(record?.auxiliaryExpenses) ? record.auxiliaryExpenses : [];
  if (sourceFees.length !== auxiliaryExpenses.value.length || auxiliaryExpenses.value.some((row, index) => row.payer !== sourceFees[index]?.payer)) {
    initializeField('auxiliaryExpenses', clone(auxiliaryExpenses.value));
  }
  const sourceDetails = record?.contractDetails;
  const customerName = String(record?.customerFullName || record?.customerName || '').trim();
  const nextDetails = normalizeDetails(
    sourceDetails,
    record?.contractType || '标准合同',
    record?.sellerName || record?.signingCompany || defaultSigningCompany.value || '迈杰',
    customerName,
    record?.customerBusinessInfo || {},
  );
  let shouldEmitPartyDefaults = false;
  if (!sourceDetails || !Object.prototype.hasOwnProperty.call(sourceDetails, 'buyerType')) {
    nextDetails.buyerType = '终端用户';
    nextDetails.buyerSourceId = String(record?.customerId || '');
    nextDetails.buyerName = customerName;
    nextDetails.buyerBusinessInfo = businessInfoFromCustomer(record?.customerBusinessInfo || {});
    shouldEmitPartyDefaults = true;
  }
  if (!sourceDetails || !Object.values(nextDetails.sellerBusinessInfo || {}).some(Boolean)) {
    const selectedCompany = signingCompanyOptions.value.find(item => (
      item.value === (record?.sellerName || record?.signingCompany || defaultSigningCompany.value)
      || item.legacyValue === (record?.sellerName || record?.signingCompany)
    ));
    if (selectedCompany) {
      nextDetails.sellerBusinessInfo = normalizeBusinessInfo(selectedCompany);
      shouldEmitPartyDefaults = true;
    }
  }
  if (
    !sourceDetails
    || typeof sourceDetails !== 'object'
    || (!Object.prototype.hasOwnProperty.call(sourceDetails, 'buyerName') && customerName)
    || !sourceDetails.payment
    || !sourceDetails.delivery
    || legacyModifiedStandard
  ) {
    emitContractDetails(details.value, { initialization: true });
  }
  if (shouldEmitPartyDefaults) emitContractDetails(nextDetails, { initialization: true });
  if (
    nextDetails.buyerType === '终端用户'
    && !Object.values(nextDetails.buyerBusinessInfo || {}).some(Boolean)
    && record?.customerId
  ) {
    loadBuyerBusinessInfo({
      id: record.customerId,
      name: record.customerFullName || record.customerName || '',
    }, '终端用户', { initialization: true });
  }
}

function emitDetails(nextDetails, { syncAmount = false, initialization = false } = {}) {
  details.value = normalizeDetails(
    nextDetails,
    props.record?.contractType || '标准合同',
    props.record?.sellerName || props.record?.signingCompany || '迈杰',
    props.record?.customerFullName || props.record?.customerName || '',
    props.record?.customerBusinessInfo || {},
  );
  emitContractDetails(details.value, { initialization });
  if (syncAmount) emit('update-field', 'ourAmount', contractAmount.value, { initialization });
}

function updateContractAmount(value) {
  if (!props.editing || props.operationBusy) return;
  emitDetails({ ...clone(details.value), contractAmountOverride: value }, { syncAmount: true });
}

function sectionText(section) {
  const text = hasSectionText(details.value, section.key)
    ? String(details.value.sectionOverrides[section.key] ?? '')
    : String(contractSectionDefaultTexts.value[section.key] || '');
  return Object.entries(contractSectionFieldValues.value).reduce((result, [key, value]) => (
    result.replaceAll(`〔${key}〕`, String(value ?? '')).replaceAll(`{{${key}}}`, String(value ?? ''))
  ), text);
}

function updateSectionText(key, value) {
  if (!props.editing || props.operationBusy) return;
  const next = clone(details.value);
  next.sectionOverrides = { ...(next.sectionOverrides || {}), [key]: String(value ?? '') };
  emitDetails(next);
}

function updatePaymentTerms(value) {
  if (!props.editing || props.operationBusy) return;
  if (paymentIsFullSection.value) return updateSectionText('section3', value);
  const next = clone(details.value);
  next.payment = { ...next.payment, mode: 'manual', manualTerm: String(value ?? '') };
  emitDetails(next);
}

function updateDetailSection(section, key, value, options = {}) {
  if (!props.editing || props.operationBusy) return;
  const next = clone(details.value);
  next[section][key] = value;
  if (section === 'payment') syncPayment(next);
  emitDetails(next, options);
}

function resizeDeliveryLocationInput() {
  const element = deliveryLocationInput.value;
  if (!(element instanceof HTMLTextAreaElement)) return;
  element.style.height = '36px';
  element.style.height = `${Math.min(element.scrollHeight, 76)}px`;
}

function updateDeliveryLocation(value) {
  updateDetailSection('delivery', 'address', value);
  nextTick(resizeDeliveryLocationInput);
}

function updateContractNo(value) {
  if (!contractNumberCanEdit.value || contractNumberInteractionDisabled.value) return;
  contractNumberError.value = '';
  const next = clone(details.value);
  next.contractNo = String(value ?? '');
  if (props.editing) emitDetails(next);
  else details.value = next;
}

function saveContractNumber() {
  if (
    props.editing
    || !props.contractNumberEditable
    || contractNumberInteractionDisabled.value
    || !contractNumberChanged.value
  ) return;
  if (!String(details.value.contractNo || '').trim()) {
    contractNumberError.value = '请填写合同编号';
    contractNumberInput.value?.focus();
    return;
  }
  emit('update-contract-number', String(details.value.contractNo || '').trim());
}

function resetContractNumber() {
  if (props.editing || !props.contractNumberEditable || props.contractNumberSaving) return;
  contractNumberError.value = '';
  const next = clone(details.value);
  next.contractNo = persistedContractNumber.value;
  details.value = next;
}

function handleContractNumberEscape(event) {
  if (!contractNumberChanged.value) return;
  event.preventDefault();
  resetContractNumber();
}

function hasPendingContractNumberChange() {
  return Boolean(props.contractNumberEditable && !props.editing && contractNumberChanged.value);
}

function contractPdfPayload() {
  return {
    name: props.record?.name || '',
    customerName: props.record?.customerName || '',
    dealerCustomerName: props.record?.dealerCustomerName || '',
    ourAmount: props.record?.ourAmount ?? '',
    contractSigningDate: props.record?.contractSigningDate || '',
    contractType: props.record?.contractType || '',
    signingCompany: props.record?.sellerName || props.record?.signingCompany || '',
    sellerName: props.record?.sellerName || props.record?.signingCompany || '',
    auxiliaryExpenses: clone(auxiliaryExpenses.value),
    contractDetails: detailsForSave(),
  };
}

async function generateContractPdf() {
  if (manualAmountError.value) throw new Error(manualAmountError.value);
  const requiredText = [
    ['sectionOverrides.section2', '质量与质保约定', qualityTerms.value],
    [paymentIsFullSection.value ? 'sectionOverrides.section3' : 'payment.manualTerm', '付款约定', paymentTerms.value],
  ];
  const missing = requiredText.find(([, , text]) => !String(text).trim());
  if (missing) {
    await revealField(missing[0]);
    throw new Error(`请先填写${missing[1]}，再预览或导出合同`);
  }
  if (hasManualContractAmount(details.value) && !props.record?.contractId) {
    throw new Error('请先保存订单，再预览或导出修改金额后的合同');
  }
  const contractId = String(props.record?.contractId || '').trim();
  const opportunityId = String(props.record?.id || props.record?.opportunityId || '').trim();
  if (contractId) return previewCrmContractPdf(contractId, contractPdfPayload());
  if (opportunityId) return previewOpportunityContractPdf(opportunityId, contractPdfPayload());
  throw new Error('请先保存合同后再生成合同文件');
}

function downloadPdfUrl(url, filename) {
  if (!url) return;
  const separator = url.includes('?') ? '&' : '?';
  const link = document.createElement('a');
  link.href = `${url}${separator}download=1`;
  link.download = filename || '销售合同预览.pdf';
  document.body.appendChild(link);
  link.click();
  link.remove();
}

async function openPdfPreview() {
  if (!pdfActionAvailable.value || pdfPreviewLoading.value) return;
  pdfPreviewLoading.value = true;
  pdfPreviewError.value = '';
  try {
    const result = await generateContractPdf();
    if (!result.previewUrl) throw new Error('合同PDF预览地址为空');
    pdfPreviewUrl.value = result.previewUrl;
    pdfPreviewFilename.value = result.filename || '销售合同预览.pdf';
    pdfPreviewOpen.value = true;
  } catch (error) {
    pdfPreviewError.value = error?.message || '合同PDF生成失败';
  } finally {
    pdfPreviewLoading.value = false;
  }
}

function closePdfPreview() {
  pdfPreviewOpen.value = false;
  pdfPreviewUrl.value = '';
}

function downloadPdfPreview() {
  downloadPdfUrl(pdfPreviewUrl.value, pdfPreviewFilename.value);
}

defineExpose({
  hasPendingContractNumberChange,
  hasPendingAttachmentUpload: () => attachmentUploading.value,
  revealField,
  openPdfPreview,
  detailsForSave,
});

function detailsForSave() {
  const result = detailsPayload(details.value);
  // Freeze the text the user saw, using fields already supported by the API.
  // Historical whole-section overrides stay authoritative and visible.
  result.sectionOverrides.section2 = qualityTerms.value;
  result.payment.mode = 'manual';
  result.payment.manualTerm = paymentTermText(details.value.payment, contractAmount.value);
  return result;
}

function syncPayment(target) {
  const total = effectiveContractAmount(target);
  const percent = Math.min(100, Math.max(0, asNumber(target.payment.advancePercent, 30)));
  target.payment.advancePercent = percent;
  target.payment.advanceAmount = roundMoney(total * percent / 100);
  target.payment.beforeShipmentAmount = roundMoney(total * (100 - percent) / 100);
}

function chooseContractType(value) {
  if (!props.editing || props.operationBusy || !contractTypeOptions.includes(value) || value === displayedContractType.value) return;
  emit('update-field', 'contractType', value);
}

function chooseSigningCompany(value) {
  if (!props.editing || !signingCompanyValues.value.includes(value)) return;
  const next = clone(details.value);
  const selectedCompany = signingCompanyOptions.value.find(item => item.value === value || item.legacyValue === value);
  next.sellerBusinessInfo = normalizeBusinessInfo(selectedCompany || {});
  emit('update-field', 'sellerName', value);
  emit('update-field', 'signingCompany', value);
  emit('update-field', 'companyEntityId', selectedCompany?.id || '');
  emit('update-field', 'companyBusinessInfo', normalizeBusinessInfo(selectedCompany || {}));
  details.value = normalizeDetails(
    next,
    props.record?.contractType || '标准合同',
    value,
    props.record?.customerFullName || props.record?.customerName || '',
    props.record?.customerBusinessInfo || {},
  );
  emitContractDetails(details.value);
}

function chooseSellerBank(account) {
  if (!props.editing || props.operationBusy) return;
  const option = sellerBankOptions.value.find(row => row.value === account);
  if (!option) return;
  const next = clone(details.value);
  const bank = { bankName: option.label, bankAccount: option.value };
  next.sellerBusinessInfo = { ...next.sellerBusinessInfo, ...bank };
  emit('update-field', 'companyBusinessInfo', { ...props.record.companyBusinessInfo, ...next.sellerBusinessInfo });
  emitDetails(next);
}

async function loadSigningCompanyOptions() {
  signingCompanyLoading.value = true;
  signingCompanyLoadError.value = '';
  try {
    const entities = await loadCompanyEntities();
    const seenCompanyNames = new Set();
    signingCompanyOptions.value = entities.reduce((options, item) => {
      const category = String(item?.category || '').trim();
      const companyName = String(item?.companyName || '').trim();
      if (!companyName || seenCompanyNames.has(companyName)) return options;
      seenCompanyNames.add(companyName);
      const bankAccounts = (Array.isArray(item.bankAccounts) ? item.bankAccounts : [item])
        .filter(row => row?.bankName && row?.bankAccount);
      options.push({
        id: String(item?.id || '').trim(),
        value: companyName,
        label: companyName,
        legacyValue: category,
        fullName: companyName,
        taxNumber: item.taxNumber || '',
        bankAccounts,
        bankName: bankAccounts[0]?.bankName || '',
        bankAccount: bankAccounts[0]?.bankAccount || '',
      });
      return options;
    }, []);
    initializeContractDefaults(props.record);
  } catch (error) {
    signingCompanyOptions.value = [];
    signingCompanyLoadError.value = error?.message || '签订公司加载失败';
  } finally {
    signingCompanyLoading.value = false;
  }
}

function updateFee(key, field, value) {
  if (!props.editing) return;
  const next = auxiliaryExpenses.value.map(row => {
    if (row.key !== key) return row;
    const normalized = field === 'payer'
      ? (payerOptions.includes(value) ? value : '')
      : field === 'budget' ? decimalInput(value) : field === 'estimate' ? clone(value) : String(value ?? '');
    return { ...row, [field]: normalized };
  });
  auxiliaryExpenses.value = next;
  emit('update-field', 'auxiliaryExpenses', clone(next));
}

function updateProductLine(index, field, value) {
  if (!props.editing || props.operationBusy) return;
  const next = clone(details.value);
  const line = next.productLines[index];
  if (!line) return;
  if (['salePrice', 'quantity', 'taxRate'].includes(field) && !String(value ?? '').trim()) {
    line[field] = '';
  } else if (['salePrice', 'quantity', 'taxRate'].includes(field)) {
    const maximum = field === 'taxRate' ? 100 : Number.POSITIVE_INFINITY;
    const numericValue = field === 'quantity' ? Math.round(asNumber(value, 1)) : asNumber(value);
    line[field] = Math.min(maximum, Math.max(field === 'quantity' ? 1 : 0, numericValue));
  } else {
    line[field] = String(value ?? '');
  }
  syncPayment(next);
  emitDetails(next, { syncAmount: ['salePrice', 'quantity'].includes(field) });
}

function removeProductLine(index) {
  if (!props.editing || (!props.optionalFields && details.value.productLines.length <= 1)) return;
  const next = clone(details.value);
  next.productLines.splice(index, 1);
  if (!next.productLines.length) productLinesIntentionallyCleared = true;
  syncPayment(next);
  emitDetails(next, { syncAmount: true });
}

function openProductSearch() {
  if (!props.editing) return;
  productSearchOpen.value = true;
  productDomain.value = productDomainOptions.value[0] || defaultProductDomain;
  resetProductCatalogFilters();
  clearProductSelections();
  loadProductCatalog(1);
}

function closeProductSearch() {
  productSearchRequest += 1;
  productSearchOpen.value = false;
  productResults.value = [];
  productError.value = '';
  clearProductSelections();
}

function recordHasContractProductLines(record) {
  const lines = record?.contractDetails?.productLines;
  // An application may intentionally have no products. Preserve that choice
  // when reviewing it instead of importing the CRM solution again.
  return Array.isArray(lines) && (lines.length > 0 || productLinesIntentionallyCleared || Boolean(record?.application));
}

function sourceOpportunityId(record) {
  const linkedId = String(record?.opportunityId || '').trim();
  if (linkedId) return linkedId;
  return props.standaloneContract ? '' : String(record?.id || '').trim();
}

function solutionProductToContractLine(row, index) {
  const productId = row?.productId ?? row?.mallProductId ?? row?.productKey;
  const kingdeeCode = row?.kingdeeCode;
  const productName = row?.productName ?? row?.label;
  const specModel = row?.productModel ?? row?.model;
  const brandModel = row?.brand;
  const unit = row?.unit ?? row?.quantityUnit;
  const factoryPrice = row?.unitPrice;
  const salespersonPrice = optionalNumber(row?.salespersonPrice);
  const quantity = row?.quantity;
  return normalizeProductLine({
    productId,
    kingdeeCode,
    productName,
    specModel,
    brandModel,
    unit: unit || '套',
    salePrice: salespersonPrice === '' ? Math.max(0, asNumber(factoryPrice)) : salespersonPrice,
    quantity,
    taxRate: row?.taxRate ?? row?.tax_rate ?? 13,
  }, index);
}

function distributeReviewedAmount(lines, amount) {
  if (!lines.length || amount === '' || amount === null || amount === undefined) return lines;
  const targetCents = Math.round(Math.max(0, asNumber(amount)) * 100);
  const weights = lines.map(line => Math.max(0, asNumber(line.salePrice) * asNumber(line.quantity)));
  const weightTotal = weights.reduce((sum, value) => sum + value, 0);
  const fallbackTotal = lines.reduce((sum, line) => sum + Math.max(1, asNumber(line.quantity)), 0);
  lines.forEach((line, index) => {
    const quantity = Math.max(1, asNumber(line.quantity, 1));
    const share = weightTotal > 0 ? weights[index] / weightTotal : quantity / fallbackTotal;
    line.salePrice = roundMoney(targetCents / 100 * share / quantity);
  });
  let differenceCents = targetCents - lines.reduce((sum, line) => (
    sum + Math.round(asNumber(line.salePrice) * 100) * Math.max(1, asNumber(line.quantity, 1))
  ), 0);
  for (let index = lines.length - 1; index >= 0 && differenceCents; index -= 1) {
    const quantity = Math.max(1, asNumber(lines[index].quantity, 1));
    if (differenceCents % quantity !== 0) continue;
    const nextUnitCents = Math.round(asNumber(lines[index].salePrice) * 100) + differenceCents / quantity;
    if (nextUnitCents < 0) continue;
    lines[index].salePrice = nextUnitCents / 100;
    differenceCents = 0;
  }
  return lines;
}

function applyImportedSolutionProducts() {
  const opportunityId = sourceOpportunityId(props.record);
  if (
    !props.editing
    || !opportunityId
    || importedSolutionProductOpportunityId !== opportunityId
    || importedSolutionProductAppliedId === opportunityId
    || recordHasContractProductLines(props.record)
    || !details.value.productLines.length
  ) return;
  importedSolutionProductAppliedId = opportunityId;
  emitDetails(clone(details.value), { syncAmount: true, initialization: true });
}

function retrySolutionProductImport() {
  productImportRequest += 1;
  productImportRecordKey = '';
  productImportError.value = '';
  loadInitialSolutionProducts(props.record);
}

async function loadInitialSolutionProducts(record) {
  const opportunityId = sourceOpportunityId(record);
  const isPersisted = opportunityId && !opportunityId.startsWith('new-');
  if (!isPersisted || recordHasContractProductLines(record)) {
    if (recordHasContractProductLines(record)) productImportRecordKey = opportunityId;
    productImportLoading.value = false;
    productImportError.value = '';
    return;
  }
  const recordKey = `${opportunityId}:${String(record?.updatedAt || '')}`;
  if (recordKey === productImportRecordKey) return;
  productImportRecordKey = recordKey;
  const requestId = ++productImportRequest;
  productImportLoading.value = true;
  productImportError.value = '';
  try {
    const payload = await loadOpportunitySolutionProducts(opportunityId);
    const rows = Array.isArray(payload?.products) ? payload.products : [];
    if (requestId !== productImportRequest || sourceOpportunityId(props.record) !== opportunityId) return;
    if (!rows.length || details.value.productLines.length || recordHasContractProductLines(props.record)) return;
    const next = clone(details.value);
    next.productLines = rows.map(solutionProductToContractLine);
    distributeReviewedAmount(next.productLines, record?.totalAmount);
    const importedTotal = roundMoney(next.productLines.reduce((sum, line) => (
      sum + asNumber(line.salePrice) * asNumber(line.quantity)
    ), 0));
    next.amountUppercase = formatChineseAmount(importedTotal);
    syncPayment(next);
    details.value = normalizeDetails(
      next,
      props.record?.contractType || '标准合同',
      props.record?.sellerName || props.record?.signingCompany || '迈杰',
      props.record?.customerFullName || props.record?.customerName || '',
    );
    importedSolutionProductOpportunityId = opportunityId;
    importedSolutionProductAppliedId = '';
    importedSolutionProductLines = clone(details.value.productLines);
    applyImportedSolutionProducts();
  } catch (error) {
    if (requestId !== productImportRequest) return;
    productImportRecordKey = '';
    productImportError.value = error?.message || '方案产品加载失败';
  } finally {
    if (requestId === productImportRequest) productImportLoading.value = false;
  }
}

function scheduleProductSearch() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => loadProductCatalog(1), 250);
}

function resetProductCatalogFilters() {
  productSearch.value = '';
  productCategoryA.value = '';
  productCategoryB.value = '';
  productHeaderFilters.name = '';
  productHeaderFilters.model = '';
  productHeaderFilters.kingdeeCode = '';
  productHeaderFilters.lifecycle = '';
}

function selectProductDomain(domain) {
  const value = String(domain || '').trim();
  if (!value || !productDomainOptions.value.includes(value)) return;
  productDomain.value = value;
  productCategoryA.value = '';
  productCategoryB.value = '';
  loadProductCatalog(1);
}

function applyProductCatalogFilter() {
  window.clearTimeout(searchTimer);
  loadProductCatalog(1);
}

function scheduleProductCatalogFilter() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => loadProductCatalog(1), 250);
}

function productSelectionKey(item) {
  return String(item?.productId || '').trim();
}

function clearProductSelections() {
  Object.keys(productSelections).forEach(key => delete productSelections[key]);
}

function isProductSelected(item) {
  const key = productSelectionKey(item);
  return Boolean(key && productSelections[key]);
}

function selectProductCatalogItem(item) {
  const key = productSelectionKey(item);
  if (!key) return;
  productError.value = '';
  if (productSelections[key]) {
    delete productSelections[key];
    return;
  }
  productSelections[key] = {
    item: { ...item },
    quantity: 1,
  };
}

function updateProductDraftQuantity(item, value) {
  if (!props.editing) return;
  const key = productSelectionKey(item);
  if (!key || !productSelections[key]) return;
  const quantity = Math.max(1, Math.floor(Number(value || 1)));
  productSelections[key].quantity = Number.isFinite(quantity) ? quantity : 1;
}

function productCatalogLifecycle(row) {
  return String(row?.lifecycle || (row?.isEliminated ? '淘汰产品' : '成熟产品')).trim() || '-';
}

function productCatalogLifecycleClass(row) {
  return row?.isEliminated
    ? 'border-red-200 bg-red-50/70 text-red-600'
    : 'border-emerald-100 bg-emerald-50 text-emerald-600';
}

async function loadProductCatalog(page = 1) {
  if (!productSearchOpen.value) return;
  const requestId = ++productSearchRequest;
  productLoading.value = true;
  productError.value = '';
  try {
    const result = await loadCrmProducts({
      q: productSearch.value.trim(),
      productDomain: productDomain.value,
      name: productHeaderFilters.name,
      model: productHeaderFilters.model,
      kingdeeCode: productHeaderFilters.kingdeeCode,
      lifecycle: productHeaderFilters.lifecycle,
      categoryA: productCategoryA.value,
      categoryB: productCategoryB.value,
      excludeEliminated: 1,
      page,
      pageSize: productCatalogPageSize,
    });
    if (requestId !== productSearchRequest || !productSearchOpen.value) return;
    productResults.value = result.items;
    productCatalogTotal.value = result.total;
    productCatalogPage.value = result.page;
    productCategoriesA.value = result.categoriesA;
    productCategoriesB.value = result.categoriesB;
    if (result.productDomains.length) productDomainOptions.value = result.productDomains;
  } catch (error) {
    if (requestId !== productSearchRequest) return;
    productResults.value = [];
    productError.value = error?.message || '产品库加载失败';
  } finally {
    if (requestId === productSearchRequest) productLoading.value = false;
  }
}

function addCatalogProduct() {
  if (!props.editing) return;
  const selections = Object.values(productSelections);
  if (!selections.length) {
    productError.value = '请至少选择一个产品';
    return;
  }
  const next = clone(details.value);
  selections.forEach(({ item, quantity }) => {
    const factoryPrice = Math.max(0, asNumber(item.unitPrice));
    const salespersonPrice = optionalNumber(item.salespersonPrice);
    next.productLines.push(normalizeProductLine({
      productId: item.productId,
      kingdeeCode: item.kingdeeCode,
      productName: item.label,
      specModel: item.model,
      brandModel: item.brand,
      unit: item.quantityUnit || '套',
      salePrice: salespersonPrice === '' ? factoryPrice : salespersonPrice,
      quantity,
      taxRate: 13,
    }, next.productLines.length));
  });
  syncPayment(next);
  emitDetails(next, { syncAmount: true });
  closeProductSearch();
}

function openFeeCalculator(row) {
  if (!props.editing) return;
  const estimate = row.estimate && typeof row.estimate === 'object' ? row.estimate : {};
  const estimateUnitPrice = estimate.unitPrice ?? estimate.kmPrice;
  const sharedUnitPrice = estimateUnitPrice !== '' && estimateUnitPrice !== null && estimateUnitPrice !== undefined
    ? estimateUnitPrice
    : feeBudgetDefaults[row.key];
  const previousLines = estimate.lines && typeof estimate.lines === 'object' ? estimate.lines : {};
  feeCalculator.value = {
    open: true,
    key: row.key,
    name: row.name,
    distance: estimate.distance ?? '',
    unitPrice: sharedUnitPrice ?? '',
    travelFee: estimate.travelFee !== '' && estimate.travelFee !== null && estimate.travelFee !== undefined
      ? estimate.travelFee
      : feeBudgetDefaults.debugTravelFee,
    lines: productLines.value.map(line => ({
      id: line.id,
      productName: line.productName,
      kingdeeCode: line.kingdeeCode,
      unit: line.unit,
      quantity: line.quantity,
      volume: previousLines[line.id]?.volume ?? '',
      weight: previousLines[line.id]?.weight ?? '',
      serviceUnitPrice: previousLines[line.id]?.serviceUnitPrice !== ''
        && previousLines[line.id]?.serviceUnitPrice !== null
        && previousLines[line.id]?.serviceUnitPrice !== undefined
        ? previousLines[line.id].serviceUnitPrice
        : feeBudgetDefaults[row.key] ?? '',
    })),
  };
}

function closeFeeCalculator() {
  feeCalculator.value = { open: false, key: '', name: '', distance: '', unitPrice: '', travelFee: '', lines: [] };
}

function applyFeeCalculation() {
  if (!feeCalculator.value.open) return;
  const draft = feeCalculator.value;
  const calculation = feeCalculation.value;
  const estimateLines = {};
  draft.lines.forEach((draftLine) => {
    estimateLines[draftLine.id] = {
      volume: optionalNumber(draftLine.volume),
      weight: optionalNumber(draftLine.weight),
      serviceUnitPrice: optionalNumber(draftLine.serviceUnitPrice),
      quantity: asNumber(draftLine.quantity),
    };
  });
  const estimate = {
    mode: draft.key,
    amount: calculation.amount,
    formula: calculation.formula,
    distance: optionalNumber(draft.distance),
    unitPrice: optionalNumber(draft.unitPrice),
    travelFee: optionalNumber(draft.travelFee),
    totalVolume: calculation.totalVolume,
    totalWeight: calculation.totalWeight,
    serviceSubtotal: calculation.serviceSubtotal,
    lines: estimateLines,
  };
  const nextFees = auxiliaryExpenses.value.map(row => row.key === draft.key
    ? { ...row, budget: calculation.amount.toFixed(2), note: calculation.formula, estimate }
    : row);
  auxiliaryExpenses.value = nextFees;
  emit('update-field', 'auxiliaryExpenses', clone(nextFees));
  closeFeeCalculator();
}

function formatFormulaNumber(value, digits = 2) {
  const number = asNumber(value);
  return Number(number.toFixed(digits)).toLocaleString('zh-CN', { maximumFractionDigits: digits });
}

function calculateFee(draft) {
  let totalVolume = 0;
  let totalWeight = 0;
  let serviceSubtotal = 0;
  const serviceParts = [];
  (draft.lines || []).forEach(line => {
    const quantity = Math.max(0, asNumber(line.quantity));
    totalVolume += Math.max(0, asNumber(line.volume)) * quantity;
    totalWeight += Math.max(0, asNumber(line.weight)) * quantity;
    const serviceUnitPrice = Math.max(0, asNumber(line.serviceUnitPrice));
    serviceSubtotal += serviceUnitPrice * quantity;
    if (draft.key === 'installation' || draft.key === 'onsiteDebug') {
      serviceParts.push(`${line.productName || '产品'}：${formatMoney(serviceUnitPrice)}/${line.unit || '件'} × ${formatFormulaNumber(quantity)}${line.unit || '件'} = ${formatMoney(serviceUnitPrice * quantity)}`);
    }
  });
  const distance = Math.max(0, asNumber(draft.distance));
  const unitPrice = Math.max(0, asNumber(draft.unitPrice));
  const travelFee = draft.key === 'onsiteDebug' ? Math.max(0, asNumber(draft.travelFee)) : 0;
  let amount = 0;
  let formula = '';
  if (draft.key === 'transport') {
    amount = distance * unitPrice;
    formula = `${formatFormulaNumber(distance)}公里 × ${formatMoney(unitPrice)}/公里 = ${formatMoney(amount)}；体积合计 ${formatFormulaNumber(totalVolume, 3)}m³，重量合计 ${formatFormulaNumber(totalWeight)}kg`;
  } else if (draft.key === 'unloading' || draft.key === 'upstairs') {
    amount = totalVolume * unitPrice;
    formula = `${formatFormulaNumber(totalVolume, 3)}m³ × ${formatMoney(unitPrice)}/m³ = ${formatMoney(amount)}`;
  } else {
    amount = serviceSubtotal + travelFee;
    formula = serviceParts.join('；') || `${draft.name}单价 × 数量 = ${formatMoney(amount)}`;
    if (travelFee) formula += `；差旅费 ${formatMoney(travelFee)}`;
    formula += `；合计 ${formatMoney(amount)}`;
  }
  return {
    amount: roundMoney(amount),
    formula,
    totalVolume: Number(totalVolume.toFixed(3)),
    totalWeight: roundMoney(totalWeight),
    serviceSubtotal: roundMoney(serviceSubtotal),
  };
}

function lineAmount(line) {
  return roundMoney(asNumber(line.salePrice) * asNumber(line.quantity));
}

function attachmentIdFromText(value) {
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
    const path = item.trim();
    if (!path) return null;
    return { id: attachmentIdFromText(path), name: filenameFromPath(path) || path, path, size: 0, uploadedAt: '', uploadedBy: '' };
  }
  if (typeof item !== 'object') return null;
  const path = String(item.path || item.filePath || item.localPath || '').trim();
  const name = String(item.name || item.fileName || filenameFromPath(path) || '').trim();
  if (!path && !item.id) return null;
  return {
    id: String(item.id || attachmentIdFromText(path || name)),
    name: name || '签章合同',
    path,
    size: Number(item.size || 0) || 0,
    uploadedAt: String(item.uploadedAt || ''),
    uploadedBy: String(item.uploadedBy || ''),
  };
}

function normalizeContractAttachments(value) {
  let rows = [];
  if (Array.isArray(value)) rows = value;
  else if (value && typeof value === 'object') rows = [value];
  else if (typeof value === 'string' && value.trim()) {
    try {
      return normalizeContractAttachments(JSON.parse(value));
    } catch {
      rows = [value];
    }
  }
  const seen = new Set();
  return rows.map(normalizeContractAttachmentItem).filter(Boolean).filter(item => {
    const key = item.id || item.path;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function formatAttachmentSize(value) {
  const bytes = Number(value || 0);
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function openAttachmentPicker() {
  if (!attachmentCanEdit.value || attachmentUploading.value || attachmentInteractionDisabled.value) return;
  attachmentInput.value?.click();
}

async function uploadContractAttachments(event) {
  const input = event?.target;
  const files = Array.from(input?.files || []);
  if (input) input.value = '';
  if (!props.editing || !files.length) return;
  const oversized = files.find(file => file.size > 10 * 1024 * 1024);
  if (oversized) {
    attachmentError.value = `${oversized.name} 超过 10 MB，未上传`;
    return;
  }
  attachmentUploading.value = true;
  attachmentError.value = '';
  try {
    const opportunityId = String(props.record?.id || '').startsWith('new-') ? '' : String(props.record?.id || '');
    const uploaded = await uploadOpportunityContractAttachments(files, { opportunityId });
    const merged = normalizeContractAttachments([...contractAttachments.value, ...uploaded]);
    emit('update-field', 'contractAttachment', merged);
  } catch (error) {
    attachmentError.value = error?.message || '签章合同上传失败';
  } finally {
    attachmentUploading.value = false;
  }
}

function removeContractAttachment(attachment) {
  if (!props.editing) return;
  emit('update-field', 'contractAttachment', contractAttachments.value.filter(item => item.id !== attachment.id));
}

function updateContractDetailAttachments(items) {
  if (!attachmentCanEdit.value) return;
  const next = clone(details.value);
  next.attachments = normalizeContractAttachments(items);
  if (props.editing) emitDetails(next);
  else emit('update-contract-attachments', clone(next.attachments));
}

function removeContractDetailAttachment(attachment) {
  updateContractDetailAttachments(contractDetailAttachments.value.filter(item => item.id !== attachment.id));
}

function requestRemoveContractDetailAttachment(attachment, event) {
  if (
    !attachmentCanEdit.value
    || attachmentInteractionDisabled.value
    || !attachment?.id
    || attachmentDeleteTarget.value
  ) return;
  attachmentDeleteTrigger = event?.currentTarget || document.activeElement;
  attachmentDeleteTarget.value = clone(attachment);
  nextTick(() => attachmentDeleteCancelButton.value?.focus({ preventScroll: true }));
}

function cancelAttachmentDelete() {
  const focusTarget = attachmentDeleteTrigger;
  attachmentDeleteTarget.value = null;
  attachmentDeleteTrigger = null;
  nextTick(() => {
    if (focusTarget?.isConnected) focusTarget.focus({ preventScroll: true });
    else attachmentPickerButton.value?.focus({ preventScroll: true });
  });
}

function confirmAttachmentDelete() {
  const attachment = attachmentDeleteTarget.value;
  if (!attachment) return;
  attachmentDeleteTarget.value = null;
  attachmentDeleteTrigger = null;
  attachmentFocusAfterSave = true;
  removeContractDetailAttachment(attachment);
}

function handleAttachmentDeleteKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopImmediatePropagation();
    cancelAttachmentDelete();
    return;
  }
  if (event.key !== 'Tab') return;
  const first = attachmentDeleteCancelButton.value;
  const last = attachmentDeleteConfirmButton.value;
  const focusInside = attachmentDeleteDialog.value?.contains(document.activeElement);
  if (event.shiftKey && (document.activeElement === first || !focusInside)) {
    event.preventDefault();
    last?.focus({ preventScroll: true });
  } else if (!event.shiftKey && (document.activeElement === last || !focusInside)) {
    event.preventDefault();
    first?.focus({ preventScroll: true });
  }
}

async function uploadContractDetailAttachments(eventOrFiles) {
  const input = eventOrFiles?.target;
  const files = Array.from(input?.files || eventOrFiles || []);
  if (input) input.value = '';
  if (
    !attachmentCanEdit.value
    || attachmentInteractionDisabled.value
    || !files.length
    || attachmentUploading.value
  ) return;
  const oversized = files.find(file => file.size > 10 * 1024 * 1024);
  if (oversized) {
    attachmentError.value = `${oversized.name} 超过 10 MB，未上传`;
    return;
  }
  attachmentUploading.value = true;
  attachmentError.value = '';
  try {
    const opportunityId = String(props.record?.id || '').startsWith('new-') ? '' : String(props.record?.id || '');
    const uploaded = await uploadOpportunityContractAttachments(files, { opportunityId });
    updateContractDetailAttachments([...contractDetailAttachments.value, ...uploaded]);
  } catch (error) {
    attachmentError.value = error?.message || '合同附件上传失败';
  } finally {
    attachmentUploading.value = false;
  }
}

function handleAttachmentDragOver(event) {
  event.preventDefault();
  if (!attachmentCanEdit.value || attachmentUploading.value || attachmentInteractionDisabled.value) return;
  attachmentDragging.value = true;
}

function handleAttachmentDragLeave(event) {
  if (event.currentTarget && event.relatedTarget && event.currentTarget.contains(event.relatedTarget)) return;
  attachmentDragging.value = false;
}

function handleAttachmentDrop(event) {
  event.preventDefault();
  if (!attachmentCanEdit.value || attachmentUploading.value || attachmentInteractionDisabled.value) return;
  attachmentDragging.value = false;
  uploadContractDetailAttachments(event.dataTransfer?.files || []);
}

async function downloadContractAttachment(attachment) {
  const opportunityId = String(props.record?.id || '').trim();
  if (!opportunityId || opportunityId.startsWith('new-') || !attachment?.id) {
    attachmentError.value = '请先保存商机后再下载附件';
    return;
  }
  attachmentError.value = '';
  try {
    const data = await downloadOpportunityContractAttachment(opportunityId, attachment.id);
    const url = URL.createObjectURL(data.blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = data.filename || attachment.name || '签章合同';
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  } catch (error) {
    attachmentError.value = error?.message || '签章合同下载失败';
  }
}

onBeforeUnmount(() => {
  emit('buyer-create-open-change', false);
  emit('party-info-open-change', false);
  window.clearTimeout(searchTimer);
  window.clearTimeout(customerSearchTimer);
  window.clearTimeout(dealerSearchTimer);
  productSearchRequest += 1;
  productImportRequest += 1;
  buyerBusinessInfoRequest += 1;
  buyerReferenceRequest += 1;
});

onMounted(() => {
  loadSigningCompanyOptions();
  loadBusinessSettings().catch(() => {
    // Contract editing remains available with the dynamic defaults above.
  });
});

watch(
  () => props.editing,
  (editing) => {
    if (editing) loadContractPersonnel();
  },
  { immediate: true },
);

watch(
  () => props.attachmentSaving,
  (saving, wasSaving) => {
    if (saving || !wasSaving || !attachmentFocusAfterSave) return;
    attachmentFocusAfterSave = false;
    nextTick(() => attachmentPickerButton.value?.focus({ preventScroll: true }));
  },
);

watch(
  () => details.value.delivery.address,
  () => nextTick(resizeDeliveryLocationInput),
  { immediate: true },
);
</script>

<template>
  <CrmBuyerCreator v-if="buyerCreateOpen" :suspended="operationBusy" :party-label="customerCreateLabel" :restore-focus="customerCreateRestoreFocus" @close="buyerCreateOpen = false" @created="acceptCreatedBuyer" />
  <ModalDialog v-if="partyInfo" :title="`编辑${partyInfoLabel}工商信息`" :busy="buyerBusinessInfoSaving" :suspended="Boolean(partyInfoDiscard) || operationBusy" @close="requestClosePartyInfo">
    <div ref="partyInfoContent" class="grid grid-cols-2 gap-4">
      <div v-for="field in customerBusinessInfoFields" :key="field.key" :data-field="`${partyInfoFieldPrefix}.${field.key}`" :class="{ 'col-span-2': field.key === 'fullName' }">
        <label class="mb-1.5 block text-xs" :class="partyInfoFieldError(field.key) ? 'text-red-600' : 'text-slate-500'" :for="`${contractWorkspaceId}-party-${field.key}`">{{ field.label }} <span v-if="field.key === 'fullName'" class="text-red-500">*</span></label>
        <input :id="`${contractWorkspaceId}-party-${field.key}`" :value="buyerBusinessInfoDraft[field.key]" :class="fieldInputClass(`${partyInfoFieldPrefix}.${field.key}`)" :placeholder="field.placeholder" :disabled="buyerBusinessInfoSaving || operationBusy" :aria-invalid="partyInfoFieldError(field.key) || undefined" :aria-label="`${partyInfoLabel}工商信息${field.label}`" @input="updateBuyerBusinessInfoDraft(field.key, $event.target.value)" />
      </div>
      <p v-if="buyerBusinessInfoError" role="alert" class="col-span-2 text-sm text-red-600">{{ buyerBusinessInfoError }}</p>
    </div>
    <template #footer>
      <button type="button" class="secondary-button" :disabled="buyerBusinessInfoSaving || operationBusy" @click="requestClosePartyInfo">取消</button>
      <button type="button" class="primary-button" :disabled="buyerBusinessInfoSaving || operationBusy" @click="saveBuyerBusinessInfo">{{ buyerBusinessInfoSaving ? '保存中' : '保存工商信息' }}</button>
    </template>
  </ModalDialog>
  <UnsavedChangesDialog :open="Boolean(partyInfoDiscard)" :message="`${partyInfoLabel}工商信息的修改尚未保存，放弃后本次修改不会保留。`" :confirm-disabled="buyerBusinessInfoSaving || operationBusy" @cancel="partyInfoDiscard = ''" @confirm="discardPartyInfoChanges" />

  <div class="space-y-5">
    <CrmContractStageBar v-if="showContractStage" :stage="record.contractWorkflowStage || '合同'" />
    <div v-if="workspaceSection !== 'contract'" class="space-y-5" data-ai-contract-workspace-panel="basic">
    <section v-if="!standaloneContract" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-5 flex items-center gap-2">
        <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
        <h4 class="text-[13px] font-semibold text-gray-900">基础信息</h4>
      </div>
          <div class="grid grid-cols-1 items-stretch gap-x-8 gap-y-3 md:grid-cols-2">
        <div v-if="!standaloneContract" data-field="name" class="border-b py-2 md:col-span-2" :class="hasError('name') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-0.5 text-xs" :class="hasError('name') ? 'text-red-500' : 'text-slate-500'">项目名称 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
          <input v-if="editing" :value="record.name" :class="inputClass" @input="emitBaseField('name', $event.target.value)" />
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.name || '-'">{{ record.name || '-' }}</div>
        </div>
        <div v-if="!standaloneContract" data-field="customerName" class="border-b py-2" :class="hasError('customerName') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-0.5 text-xs" :class="hasError('customerName') ? 'text-red-500' : 'text-slate-500'">终端用户 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
          <div v-if="editing" class="relative">
            <input
              :value="customerFocused ? customerSearch : record.customerName"
              :class="inputClass"
              placeholder="搜索选择终端用户"
              @focus="openCustomerPicker"
              @input="updateContractCustomerSearch($event.target.value)"
              @keydown.enter.prevent="selectContractCustomer(customerOptions[0])"
              @keydown.esc.prevent="closeCustomerPicker"
            />
            <div v-if="customerFocused" class="absolute left-0 right-0 top-full z-[140] mt-1 max-h-64 overflow-y-auto rounded-lg border border-gray-200 bg-white shadow-lg">
              <button
                v-for="customer in customerOptions"
                :key="customer.id"
                type="button"
                class="block w-full border-b border-gray-100 px-3 py-2 text-left last:border-b-0 hover:bg-blue-50"
                @mousedown.prevent
                @click="selectContractCustomer(customer)"
              >
                <span class="block truncate text-sm font-semibold text-gray-800">{{ customer.name }}</span>
                <span class="block truncate text-xs text-slate-500">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</span>
              </button>
              <div v-if="customerLoading" class="px-3 py-3 text-center text-xs text-slate-500">搜索中...</div>
              <div v-else-if="!customerOptions.length" class="px-3 py-3 text-center text-xs text-slate-500">无匹配终端用户</div>
            </div>
          </div>
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.customerName || '-'">{{ record.customerName || '-' }}</div>
        </div>
        <div v-if="!standaloneContract" data-field="dealerCustomerName" class="border-b border-gray-50 py-2">
          <p class="mb-0.5 text-xs text-slate-500">经销商用户</p>
          <div v-if="editing" class="relative">
            <input
              :value="dealerFocused ? dealerSearch : record.dealerCustomerName"
              :class="inputClass"
              placeholder="搜索选择经销商用户"
              @focus="openDealerPicker"
              @input="updateContractDealerSearch($event.target.value)"
              @keydown.enter.prevent="selectContractDealer(dealerOptions[0])"
              @keydown.esc.prevent="closeDealerPicker"
            />
            <div v-if="dealerFocused" class="absolute left-0 right-0 top-full z-[140] mt-1 max-h-64 overflow-y-auto rounded-lg border border-gray-200 bg-white shadow-lg">
              <button
                v-for="dealer in dealerOptions"
                :key="dealer.id"
                type="button"
                class="block w-full border-b border-gray-100 px-3 py-2 text-left last:border-b-0 hover:bg-blue-50"
                @mousedown.prevent
                @click="selectContractDealer(dealer)"
              >
                <span class="block truncate text-sm font-semibold text-gray-800">{{ dealer.name }}</span>
                <span class="block truncate text-xs text-slate-500">{{ customerDisplayAddress(dealer) || '-' }}</span>
              </button>
              <div v-if="dealerLoading" class="px-3 py-3 text-center text-xs text-slate-500">搜索中...</div>
              <div v-else-if="!dealerOptions.length" class="px-3 py-3 text-center text-xs text-slate-500">无匹配经销商用户</div>
            </div>
          </div>
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.dealerCustomerName || '-'">{{ record.dealerCustomerName || '-' }}</div>
        </div>
        <div class="border-b border-gray-50 py-2">
          <p class="mb-1.5 text-xs text-slate-500">我方公司</p>
          <CrmSearchableSelect
            v-if="editing"
            :model-value="record.sellerName || record.signingCompany || ''"
            :options="signingCompanyOptions"
            :disabled="signingCompanyLoading"
            :clearable="false"
            :placeholder="signingCompanyLoading ? '加载中...' : '请选择我司主体'"
            search-placeholder="搜索我司主体"
            empty-text="无匹配我司主体"
            aria-label="我方公司"
            @change="chooseSigningCompany"
          />
          <p v-if="editing && signingCompanyLoadError" class="mt-1 text-xs text-red-500">{{ signingCompanyLoadError }}</p>
          <div v-if="!editing" class="truncate text-[15px] font-semibold text-gray-800" :title="signingCompanyDisplayName">{{ signingCompanyDisplayName }}</div>
        </div>
      </div>
    </section>

    <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-5 flex items-center gap-2">
        <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
        <h4 class="text-[13px] font-semibold text-gray-900">{{ workspaceSection === 'order' ? '订单信息' : '合同信息' }}</h4>
      </div>
      <div class="grid grid-cols-1 items-stretch gap-x-8 gap-y-4 md:grid-cols-2">
        <slot name="opportunity-binding" />
        <OrderProjectFields class="md:col-span-2" :show-project-info="standaloneContract"
          :model-value="details.projectInfo" :editing="editing" :disabled="operationBusy" :optional-fields="optionalFields" :field-errors="fieldErrors"
          @update:model-value="emitDetails({ ...details, projectInfo: $event })">
          <template #people>
            <div data-field="ownerUserId" class="min-w-0" :class="hasError('ownerUserId') ? 'border-red-300' : 'border-gray-50'">
              <p class="mb-1 flex items-center gap-1 text-xs" :class="hasError('ownerUserId') ? 'text-red-500' : 'text-slate-500'"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />业务员 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
              <PlatformSearchSelect
                v-if="editing"
                size="field"
                :model-value="record.ownerUserId || ''"
                :selected-label="record.owner || ''"
                :options="contractSalesOptions"
                :disabled="contractPersonnelDisabled"
                :loading="contractPersonnelLoading"
                :invalid="hasError('ownerUserId')"
                :placeholder="contractPersonnelLoading ? '加载中...' : '请选择业务员'"
                search-placeholder="搜索业务员姓名、拼音或账号"
                empty-text="无匹配销售人员"
                aria-label="业务员"
                @change="chooseContractPerson('owner', $event)"
              />
              <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.owner || '-'">{{ record.owner || '-' }}</div>
              <div v-if="editing && contractPersonnelLoadError" role="alert" class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-red-600">
                <span>{{ contractPersonnelLoadError }}</span>
                <button type="button" class="font-medium underline underline-offset-2 disabled:opacity-50" :disabled="operationBusy || contractPersonnelLoading" data-ai-action="order.personnel.retry" @click="loadContractPersonnel">重新加载人员</button>
              </div>
            </div>
            <div data-field="businessUserId" class="min-w-0" :class="hasError('businessUserId') ? 'border-red-300' : 'border-gray-50'">
              <p class="mb-1 flex items-center gap-1 text-xs" :class="hasError('businessUserId') ? 'text-red-500' : 'text-slate-500'"><BriefcaseBusiness class="h-3.5 w-3.5" aria-hidden="true" />商务 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
              <PlatformSearchSelect
                v-if="editing"
                size="field"
                :model-value="record.businessUserId || ''"
                :selected-label="record.businessUserName || ''"
                :options="contractHandlerOptions"
                :disabled="contractPersonnelDisabled"
                :loading="contractPersonnelLoading"
                :invalid="hasError('businessUserId')"
                :placeholder="contractPersonnelLoading ? '加载中...' : '请选择商务'"
                search-placeholder="搜索商务姓名、拼音或账号"
                empty-text="无匹配商务"
                aria-label="商务"
                @change="chooseContractPerson('business', $event)"
              />
              <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.businessUserName || '-'">{{ record.businessUserName || '-' }}</div>
            </div>
          </template>
        </OrderProjectFields>

        <fieldset class="min-w-0 rounded-lg border border-slate-200 bg-white px-4 pb-4 pt-2 md:col-span-2" aria-label="相关单位">
          <legend class="px-2 text-[13px] font-semibold text-gray-900">相关单位</legend>
          <p v-if="customerCreateError" role="alert" class="mb-2 text-xs text-red-600">{{ customerCreateError }}</p>
          <div class="grid grid-cols-2 items-stretch gap-x-8 gap-y-4">
            <OrderProjectParties v-if="standaloneContract" :model-value="details.projectInfo" :editing="editing" :disabled="operationBusy" :optional-fields="optionalFields"
              :field-errors="fieldErrors" :customer-updates="customerBusinessUpdates" @update:model-value="emitDetails({ ...details, projectInfo: $event })" @create-customer="openCustomerCreator" @edit-business-info="openProjectBusinessInfoEditor" />
            <div data-field="buyerName" class="min-w-0 border-b py-2 md:flex md:h-full md:flex-col" :class="hasError('buyerName') ? 'border-red-300' : 'border-gray-100'">
              <div class="mb-2 flex min-h-7 flex-wrap items-center gap-2">
                <p class="text-xs" :class="hasError('buyerName') ? 'text-red-500' : 'text-slate-500'">签订单位 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
              </div>
              <OrderCustomerSelect v-if="standaloneContract && editing"
                :model-value="details.buyerSourceId ? buyerReferenceKey(displayedBuyerReference) : ''"
                :selected-label="details.buyerName || (details.buyerSourceId ? displayedBuyerReference.fullName : '')"
                :fetch-options="searchContractBuyers" :fetch-key="String(record.id || '')"
                :disabled="operationBusy || buyerBusinessInfoSaving" :invalid="hasError('buyerName')" :required="contractRequiredMarks"
                aria-label="签订单位" placeholder="选择 CRM 签订单位" search-placeholder="搜索全称、简称或业务员"
                @update:model-value="chooseBuyer" @create="openCustomerCreator({ ...$event, target: 'buyer' })" />
              <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="details.buyerName || record.customerFullName || record.customerName || '-'">{{ details.buyerName || record.customerFullName || record.customerName || '-' }}</div>
              <OrderBusinessInfoCard title="签订单位工商信息" :info="details.buyerBusinessInfo" field-prefix="buyerBusinessInfo" :field-errors="fieldErrors" :required="contractRequiredMarks">
                <template v-if="editing" #actions><button type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-200 bg-white px-2 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:opacity-50" :disabled="!buyerBusinessInfoCanSave || operationBusy" aria-label="编辑签订单位工商信息" aria-haspopup="dialog" @click="openBuyerBusinessInfoEditor"><Pencil class="h-3 w-3" />编辑</button></template>
              </OrderBusinessInfoCard>

            </div>

            <div data-field="sellerName" class="min-w-0 border-b py-2 md:flex md:h-full md:flex-col" :class="hasError('sellerName') ? 'border-red-300' : 'border-gray-100'">
              <div class="mb-2 flex min-h-7 items-center justify-between gap-2">
                <p class="text-xs" :class="hasError('sellerName') ? 'text-red-500' : 'text-slate-500'">我方公司 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
              </div>
              <CrmSearchableSelect v-if="editing" :model-value="record.sellerName || record.signingCompany || ''" :options="signingCompanyOptions" :disabled="signingCompanyLoading" :invalid="hasError('sellerName')" :clearable="false" :placeholder="signingCompanyLoading ? '加载中...' : '请选择我司主体'" search-placeholder="搜索我司主体" empty-text="无匹配我司主体" aria-label="我方公司" @change="chooseSigningCompany" />
              <p v-if="editing && signingCompanyLoadError" role="alert" class="mt-1 text-xs text-red-500">{{ signingCompanyLoadError }} <button type="button" class="underline" @click="loadSigningCompanyOptions">重试</button></p>
              <div v-if="!editing" class="truncate text-[15px] font-semibold text-gray-800" :title="signingCompanyDisplayName">{{ signingCompanyDisplayName }}</div>
              <OrderBusinessInfoCard show-bank-info title="我方公司工商信息" :info="details.sellerBusinessInfo" field-prefix="sellerBusinessInfo" :field-errors="fieldErrors" :required="contractRequiredMarks">
                <template v-if="editing" #bankName>
                  <PlatformSearchSelect :key="record.companyEntityId || record.sellerName" size="field" aria-label="开户行"
                    :model-value="details.sellerBusinessInfo.bankAccount" :selected-label="details.sellerBusinessInfo.bankName"
                    :options="sellerBankOptions" :searchable="false" :clearable="false" :invalid="hasError('sellerBusinessInfo.bankName')"
                    :disabled="operationBusy || signingCompanyLoading || !sellerBankOptions.length"
                    :placeholder="signingCompanyLoading ? '加载中…' : sellerBankOptions.length ? '选择开户行' : '暂无可选银行账户'"
                    @change="chooseSellerBank" />
                </template>
              </OrderBusinessInfoCard>

            </div>
          </div>
        </fieldset>


      </div>
    </section>

    <section data-field="productLines" class="rounded-lg border bg-white p-5 shadow-sm" :class="hasErrorPrefix('productLines') ? 'border-red-300 ring-2 ring-red-100' : 'border-gray-200'" role="group" aria-label="合同产品" :aria-invalid="hasErrorPrefix('productLines') || undefined">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2">
          <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <h4 class="text-[13px] font-semibold text-gray-900">合同产品</h4>
          <span class="text-xs font-normal text-slate-500">关联商城方案</span>
          <span v-if="productImportLoading" class="inline-flex items-center gap-1 text-xs text-slate-500"><Loader2 class="h-3.5 w-3.5 animate-spin" />加载方案产品</span>
          <button v-else-if="productImportError" type="button" class="text-xs font-medium text-red-500 hover:text-red-700" :title="productImportError" @click="retrySolutionProductImport">方案产品加载失败，点击重试</button>
        </div>
        <div class="flex items-center gap-2">
          <button v-if="solutionOpportunityId" type="button" data-ai-action="contract-products.solution.open" title="在平台窗口打开方案系统" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-gray-200 bg-white px-3 text-xs font-semibold text-gray-700 hover:border-blue-300 hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-50" :disabled="solutionOpening || operationBusy" :aria-busy="solutionOpening || undefined" @click="openSolution">
            <Loader2 v-if="solutionOpening" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            <ExternalLink v-else class="h-3.5 w-3.5" aria-hidden="true" /> 打开方案系统
          </button>
          <button v-if="editing" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="productImportLoading" @click="openProductSearch">
            <Plus class="h-3.5 w-3.5" /> 新增产品
          </button>
        </div>
      </div>
      <p v-if="solutionOpenError" role="alert" class="mb-3 text-xs text-red-600">{{ solutionOpenError }}</p>

      <div class="product-detail-scroll overflow-x-auto rounded-md border border-gray-200">
        <table class="contract-product-grid w-full min-w-[1440px] border-collapse text-left">
          <thead class="bg-gray-50 text-center">
            <tr class="border-b border-gray-200">
              <th class="sticky left-0 z-20 w-52 bg-gray-50 px-2 py-2.5 text-xs font-semibold text-gray-500">产品名称 <span v-if="contractRequiredMarks" class="text-red-500">*</span></th>
              <th class="w-28 px-2 py-2.5 text-xs font-semibold text-gray-500">金蝶代码</th>
              <th class="w-40 px-2 py-2.5 text-xs font-semibold text-gray-500">规格型号 <span v-if="contractRequiredMarks" class="text-red-500">*</span></th>
              <th class="w-20 px-2 py-2.5 text-xs font-semibold text-gray-500">单位 <span v-if="contractRequiredMarks" class="text-red-500">*</span></th>
              <th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">数量 <span v-if="contractRequiredMarks" class="text-red-500">*</span></th>
              <th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">含税单价（元） <span v-if="contractRequiredMarks" class="text-red-500">*</span></th>
              <th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">税率（%） <span v-if="contractRequiredMarks" class="text-red-500">*</span></th>
              <th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">金额（元）</th>
              <th class="w-36 px-2 py-2.5 text-xs font-semibold text-gray-500">品牌型号</th>
              <th class="w-28 px-2 py-2.5 text-xs font-semibold text-gray-500">定制</th>
              <th class="w-56 px-2 py-2.5 text-xs font-semibold text-gray-500">备注（定制要求等）</th>
              <th v-if="editing" class="sticky right-0 z-20 w-14 border-l-2 border-gray-300 bg-gray-50 px-2 py-2.5 text-center text-xs font-semibold text-gray-500 shadow-[-4px_0_8px_-6px_rgba(15,23,42,0.45)]">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-for="(line, index) in productLines" :key="line.id" :data-field="`productLines.${index}`" class="align-middle hover:bg-blue-50/30">
              <td :data-field="`productLines.${index}.productName`" class="sticky left-0 z-10 bg-white px-2 py-2.5"><input v-if="editing" :value="line.productName" :class="fieldInputClass(`productLines.${index}.productName`)" :aria-invalid="hasError(`productLines.${index}.productName`) || undefined" :aria-label="`第 ${index + 1} 行产品名称`" @input="updateProductLine(index, 'productName', $event.target.value)" /><span v-else class="text-sm font-semibold text-gray-800">{{ line.productName || '-' }}</span></td>
              <td :data-field="`productLines.${index}.kingdeeCode`" class="px-2 py-2.5"><input v-if="editing" :value="line.kingdeeCode" readonly :aria-label="`第 ${index + 1} 行金蝶代码`" class="h-9 w-full cursor-not-allowed rounded-md border border-gray-200 bg-gray-50 px-2.5 font-mono text-xs text-gray-500 outline-none" /><span v-else class="block break-all font-mono text-xs text-gray-600">{{ line.kingdeeCode || '-' }}</span></td>
              <td :data-field="`productLines.${index}.specModel`" class="px-2 py-2.5"><input v-if="editing" :value="line.specModel" :class="fieldInputClass(`productLines.${index}.specModel`)" :aria-invalid="hasError(`productLines.${index}.specModel`) || undefined" :aria-label="`第 ${index + 1} 行规格型号`" @input="updateProductLine(index, 'specModel', $event.target.value)" /><span v-else class="text-sm text-gray-700">{{ line.specModel || '-' }}</span></td>
              <td :data-field="`productLines.${index}.unit`" class="px-2 py-2.5"><input v-if="editing" :value="line.unit" :class="fieldInputClass(`productLines.${index}.unit`, 'text-center')" :aria-invalid="hasError(`productLines.${index}.unit`) || undefined" :aria-label="`第 ${index + 1} 行单位`" @input="updateProductLine(index, 'unit', $event.target.value)" /><span v-else class="block text-center text-sm text-gray-700">{{ line.unit || '-' }}</span></td>
              <td :data-field="`productLines.${index}.quantity`" class="px-2 py-2.5"><input v-if="editing" :value="line.quantity" type="number" min="1" step="1" :class="fieldInputClass(`productLines.${index}.quantity`, 'text-right font-mono')" :aria-invalid="hasError(`productLines.${index}.quantity`) || undefined" :aria-label="`第 ${index + 1} 行数量`" @input="updateProductLine(index, 'quantity', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ line.quantity === '' ? '-' : line.quantity }}</span></td>
              <td :data-field="`productLines.${index}.salePrice`" class="px-2 py-2.5"><input v-if="editing" :value="line.salePrice" type="number" min="0" step="0.01" :class="fieldInputClass(`productLines.${index}.salePrice`, 'text-right font-mono')" :aria-invalid="hasError(`productLines.${index}.salePrice`) || undefined" :aria-label="`第 ${index + 1} 行含税单价`" @input="updateProductLine(index, 'salePrice', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ line.salePrice === '' ? '-' : formatMoney(line.salePrice) }}</span></td>
              <td :data-field="`productLines.${index}.taxRate`" class="px-2 py-2.5"><input v-if="editing" :value="line.taxRate" type="number" min="0" max="100" step="1" :class="fieldInputClass(`productLines.${index}.taxRate`, 'text-right font-mono')" :aria-invalid="hasError(`productLines.${index}.taxRate`) || undefined" :aria-label="`第 ${index + 1} 行税率`" @input="updateProductLine(index, 'taxRate', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ line.taxRate === '' ? '-' : `${line.taxRate}%` }}</span></td>
              <td class="px-2 py-2.5 text-right font-mono text-sm font-semibold text-gray-800">{{ formatMoney(lineAmount(line)) }}</td>
              <td :data-field="`productLines.${index}.brandModel`" class="px-2 py-2.5"><input v-if="editing" :value="line.brandModel" :class="fieldInputClass(`productLines.${index}.brandModel`)" :aria-label="`第 ${index + 1} 行品牌型号`" @input="updateProductLine(index, 'brandModel', $event.target.value)" /><span v-else class="text-sm text-gray-700">{{ line.brandModel || '-' }}</span></td>
              <td :data-field="`productLines.${index}.customizationType`" class="relative p-0">
                <button
                  type="button"
                  role="checkbox"
                  :aria-checked="line.customizationType === 'custom'"
                  :aria-readonly="!editing || undefined"
                  :disabled="!editing || operationBusy"
                  :aria-label="`第 ${index + 1} 行定制`"
                  :title="line.customizationType === 'custom' ? '定制' : '标准'"
                  class="absolute inset-0 flex h-full w-full items-center justify-center outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-blue-500 disabled:cursor-not-allowed"
                  :class="editing && !operationBusy ? 'cursor-pointer hover:bg-blue-50' : ''"
                  @click="updateProductLine(index, 'customizationType', line.customizationType === 'custom' ? 'standard' : 'custom')"
                >
                  <span class="example-filter-checkbox" :class="{ 'is-checked': line.customizationType === 'custom' }" aria-hidden="true"><Check class="h-3 w-3" /></span>
                </button>
              </td>
              <td :data-field="`productLines.${index}.remark`" class="px-2 py-2.5"><input v-if="editing" :value="line.remark" :class="fieldInputClass(`productLines.${index}.remark`)" :aria-label="`第 ${index + 1} 行备注`" placeholder="填写备注或定制要求" @input="updateProductLine(index, 'remark', $event.target.value)" /><span v-else class="line-clamp-3 whitespace-pre-wrap text-sm text-gray-700">{{ line.remark || '-' }}</span></td>
              <td v-if="editing" class="sticky right-0 z-10 border-l-2 border-gray-300 bg-white px-2 py-2.5 text-center shadow-[-4px_0_8px_-6px_rgba(15,23,42,0.45)]"><button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-500 hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:text-gray-200 disabled:hover:bg-transparent" title="删除产品" :disabled="!optionalFields && productLines.length <= 1" @click="removeProductLine(index)"><Trash2 class="h-4 w-4" /></button></td>
            </tr>
            <tr v-if="!productLines.length">
              <td :colspan="editing ? 12 : 11" class="px-3 py-10 text-center text-sm text-slate-500"><Package class="mx-auto mb-2 h-6 w-6 text-gray-300" />暂无合同产品</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Keep the existing two-column totals outside the product table's horizontal scroll area. -->
      <div role="group" aria-label="金额汇总" class="mt-3 w-full overflow-hidden rounded-md border border-gray-200 bg-gray-50 text-sm font-semibold text-gray-800">
        <div class="grid w-full grid-cols-2 divide-x divide-gray-200">
          <div class="flex min-w-0 items-start gap-3 px-3 py-3">
            <span class="shrink-0 whitespace-nowrap text-xs font-semibold text-gray-500">产品合计（大写）：</span>
            <span class="min-w-0 flex-1 text-right">{{ formatChineseAmount(productTotal) }}</span>
          </div>
          <div class="min-w-0 px-3 py-3">
            <div class="flex min-w-0 items-center gap-3">
              <span class="shrink-0 whitespace-nowrap text-xs font-semibold text-gray-500">产品合计（￥）：</span>
              <span class="min-w-0 flex-1 text-right font-mono text-sm font-bold text-blue-700">{{ formatMoney(productTotal) }}</span>
            </div>
            <div data-field="contractAmount" class="mt-2 text-right">
              <div class="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-3">
                <label :for="`${contractWorkspaceId}-amount`" class="flex items-center gap-1 whitespace-nowrap text-xs text-slate-500"><CircleDollarSign class="h-3.5 w-3.5" aria-hidden="true" />合同金额（元） <span v-if="editing && contractRequiredMarks" class="text-red-500" aria-hidden="true">*</span></label>
                <input
                  v-if="editing"
                  :id="`${contractWorkspaceId}-amount`"
                  :value="contractAmountInput"
                  type="text"
                  inputmode="decimal"
                  :required="contractRequiredMarks"
                  aria-label="合同金额"
                  :aria-invalid="hasError('contractAmount') || Boolean(manualAmountError) || undefined"
                  :aria-describedby="manualAmountError ? 'contract-amount-error' : undefined"
                  :disabled="operationBusy"
                  :class="fieldInputClass('contractAmount', 'max-w-[14rem] justify-self-end text-right font-mono disabled:cursor-not-allowed disabled:bg-gray-50')"
                  @input="updateContractAmount($event.target.value)"
                />
                <div v-else class="font-mono text-[15px] font-semibold text-gray-800">{{ formatMoney(contractAmount) }}</div>
              </div>
              <p v-if="editing && manualAmountError" id="contract-amount-error" role="alert" class="mt-1 text-xs text-red-500">{{ manualAmountError }}</p>
              <p v-else-if="hasManualContractAmount(details)" class="mt-1 text-xs text-slate-500">{{ details.amountUppercase }}</p>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">辅助费用信息</h4></div>
      <div class="overflow-x-auto rounded-md border border-gray-200">
        <table class="w-full min-w-[760px] table-fixed border-collapse text-left" aria-label="订单辅助费用">
          <colgroup><col class="w-[112px]" /><col class="w-[148px]" /><col class="w-[188px]" /><col /></colgroup>
          <thead class="bg-gray-50 text-center"><tr class="border-b border-gray-200"><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">费用项目</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">承担方</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">费用预算</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">说明 / 计算公式</th></tr></thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-for="(row, index) in auxiliaryExpenses" :key="row.key">
              <td class="px-3 py-3 text-center text-sm font-semibold text-gray-800">{{ row.name }}</td>
              <td class="px-3 py-3">
                <CrmSearchableSelect
                  v-if="editing"
                  :model-value="row.payer"
                  :options="payerOptions"
                  :clearable="false"
                  size="large"
                  placeholder="请选择承担方"
                  search-placeholder="搜索承担方"
                  :aria-label="`第 ${index + 1} 行费用承担方`"
                  @change="updateFee(row.key, 'payer', $event)"
                />
                <span v-else class="text-sm font-medium text-gray-700">{{ row.payer || '-' }}</span>
              </td>
              <td class="px-3 py-3 text-right">
                <div v-if="editing" class="flex items-center gap-1.5">
                  <input :value="row.budget" inputmode="decimal" :class="`${inputClass} text-right font-mono`" placeholder="请输入金额" @input="updateFee(row.key, 'budget', $event.target.value)" />
                  <button type="button" class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-gray-200 bg-white text-gray-500 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-600" :title="`计算${row.name}`" @click="openFeeCalculator(row)"><Calculator class="h-4 w-4" /></button>
                </div>
                <span v-else class="font-mono text-sm font-semibold text-gray-800">{{ row.budget === '' ? '-' : formatMoney(row.budget) }}</span>
              </td>
              <td class="px-3 py-3"><textarea v-if="editing" :value="row.note" rows="1" :class="`${textareaClass} min-h-[38px] max-h-[78px]`" @input="updateFee(row.key, 'note', $event.target.value)" /><span v-else class="line-clamp-3 whitespace-pre-wrap text-sm leading-5 text-gray-700">{{ row.note || '-' }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="fulfillment-section rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-3 flex items-center gap-2"><WalletCards class="h-4 w-4 text-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">履约信息</h4></div>
      <div class="fulfillment-table-wrap">
        <table class="fulfillment-table" aria-label="履约信息">
          <colgroup><col class="fulfillment-label-col" /><col /></colgroup>
          <tbody>
            <tr v-if="deliveryIsFullSection" data-field="sectionOverrides.section4">
              <th scope="row"><label :for="`${contractWorkspaceId}-delivery-section`">交货与验收约定 <span v-if="contractRequiredMarks" class="text-red-500">*</span></label></th>
              <td>
                <textarea v-if="editing" :id="`${contractWorkspaceId}-delivery-section`" :value="sectionText({ key: 'section4' })" rows="1" :class="fieldTextareaClass('sectionOverrides.section4')" :disabled="operationBusy" :aria-invalid="hasError('sectionOverrides.section4') || undefined" :aria-describedby="`${contractWorkspaceId}-delivery-section-hint`" aria-label="交货与验收约定" :required="contractRequiredMarks" @input="updateSectionText('section4', $event.target.value)" />
                <div v-else class="fulfillment-value">{{ sectionText({ key: 'section4' }) || '-' }}</div>
                <p :id="`${contractWorkspaceId}-delivery-section-hint`" class="fulfillment-hint">此处保留原合同第四条全文，修改后按此处文字生成。</p>
              </td>
            </tr>
            <template v-else>
              <tr data-field="delivery.leadTimeText">
                <th scope="row"><label :for="`${contractWorkspaceId}-delivery-date`">发货日期 <span v-if="contractRequiredMarks" class="text-red-500">*</span></label></th>
                <td>
                  <textarea v-if="editing" :id="`${contractWorkspaceId}-delivery-date`" :value="details.delivery.leadTimeText" rows="1" :class="fieldTextareaClass('delivery.leadTimeText')" :disabled="operationBusy" :aria-invalid="hasError('delivery.leadTimeText') || undefined" aria-label="发货日期" :aria-required="contractRequiredMarks || undefined" @input="updateDetailSection('delivery', 'leadTimeText', $event.target.value)" />
                  <div v-else class="fulfillment-value">{{ details.delivery.leadTimeText || '-' }}</div>
                </td>
              </tr>
              <tr data-field="delivery.address">
                <th scope="row"><label :for="`${contractWorkspaceId}-delivery-address`" :class="{ 'text-red-500': hasError('delivery.address') }">收货地址和收货人信息 <span v-if="contractRequiredMarks" class="text-red-500">*</span></label></th>
                <td>
                  <textarea v-if="editing" :id="`${contractWorkspaceId}-delivery-address`" ref="deliveryLocationInput" :value="details.delivery.address" rows="1" :class="fieldTextareaClass('delivery.address')" :aria-invalid="hasError('delivery.address') || undefined" aria-label="收货地址和收货人信息" placeholder="请输入收货地址和收货人信息" @input="updateDeliveryLocation($event.target.value)" :disabled="operationBusy" />
                  <div v-else class="fulfillment-value">{{ details.delivery.address || '-' }}</div>
                </td>
              </tr>
              <tr data-field="delivery.packageRequirement">
                <th scope="row"><label :for="`${contractWorkspaceId}-package`">包装要求</label></th>
                <td>
                  <textarea v-if="editing" :id="`${contractWorkspaceId}-package`" :value="details.delivery.packageRequirement" rows="1" :class="textareaClass" aria-label="包装要求" placeholder="请输入包装要求" @input="updateDetailSection('delivery', 'packageRequirement', $event.target.value)" :disabled="operationBusy" />
                  <div v-else class="fulfillment-value">{{ details.delivery.packageRequirement || '-' }}</div>
                </td>
              </tr>
              <tr data-field="delivery.transportRequirement">
                <th scope="row"><label :for="`${contractWorkspaceId}-transport`">运输要求</label></th>
                <td>
                  <textarea v-if="editing" :id="`${contractWorkspaceId}-transport`" :value="details.delivery.transportRequirement" rows="1" :class="textareaClass" aria-label="运输要求" placeholder="请输入运输要求" @input="updateDetailSection('delivery', 'transportRequirement', $event.target.value)" :disabled="operationBusy" />
                  <div v-else class="fulfillment-value">{{ details.delivery.transportRequirement || '-' }}</div>
                </td>
              </tr>
            </template>
            <tr data-field="sectionOverrides.section2">
              <th scope="row"><label :for="`${contractWorkspaceId}-quality`" :class="{ 'text-red-500': hasError('sectionOverrides.section2') }">质量与质保约定 <span v-if="contractRequiredMarks" class="text-red-500">*</span></label></th>
              <td>
                <textarea v-if="editing" :id="`${contractWorkspaceId}-quality`" :value="qualityTerms" rows="1" :class="fieldTextareaClass('sectionOverrides.section2')" :disabled="operationBusy" :aria-invalid="hasError('sectionOverrides.section2') || undefined" aria-label="质量与质保约定" :required="contractRequiredMarks" placeholder="填写质量标准、质保期限、起算时间及服务范围" @input="updateSectionText('section2', $event.target.value)" />
                <div v-else class="fulfillment-value">{{ qualityTerms || '-' }}</div>
              </td>
            </tr>
            <tr :data-field="paymentIsFullSection ? 'sectionOverrides.section3' : 'payment.manualTerm'">
              <th scope="row"><label :for="`${contractWorkspaceId}-payment`" :class="{ 'text-red-500': hasError(paymentIsFullSection ? 'sectionOverrides.section3' : 'payment.manualTerm') }">付款约定 <span v-if="contractRequiredMarks" class="text-red-500">*</span></label></th>
              <td>
                <textarea v-if="editing" :id="`${contractWorkspaceId}-payment`" :value="paymentTerms" rows="1" :class="fieldTextareaClass(paymentIsFullSection ? 'sectionOverrides.section3' : 'payment.manualTerm')" :disabled="operationBusy" :aria-invalid="hasError(paymentIsFullSection ? 'sectionOverrides.section3' : 'payment.manualTerm') || undefined" aria-label="付款约定" :required="contractRequiredMarks" placeholder="填写付款节点、比例、金额和时间" @input="updatePaymentTerms($event.target.value)" />
                <div v-else class="fulfillment-value">{{ paymentTerms || '-' }}</div>
              </td>
            </tr>
            <tr v-for="section in historicalOtherSections" :key="section.key" :data-field="`sectionOverrides.${section.key}`">
              <th scope="row"><label :for="`${contractWorkspaceId}-${section.key}`">{{ section.label }}（原单独约定）</label></th>
              <td>
                <textarea v-if="editing" :id="`${contractWorkspaceId}-${section.key}`" :value="sectionText(section)" rows="1" :class="textareaClass" :disabled="operationBusy" :aria-label="section.label" @input="updateSectionText(section.key, $event.target.value)" />
                <div v-else class="fulfillment-value">{{ sectionText(section) || '-' }}</div>
              </td>
            </tr>
            <tr data-field="internal.reviewNote">
              <th scope="row"><label :for="`${contractWorkspaceId}-review-note`">内部补充说明</label></th>
              <td>
                <textarea v-if="editing" :id="`${contractWorkspaceId}-review-note`" :value="details.internal.reviewNote" rows="1" :class="textareaClass" aria-label="内部补充说明" placeholder="请输入内部补充说明" @input="updateDetailSection('internal', 'reviewNote', $event.target.value)" :disabled="operationBusy" />
                <div v-else class="fulfillment-value">{{ details.internal.reviewNote || '-' }}</div>
              </td>
            </tr>
            <tr data-field="internal.otherNote">
              <th scope="row"><label :for="`${contractWorkspaceId}-other-note`">其他说明</label></th>
              <td>
                <textarea v-if="editing" :id="`${contractWorkspaceId}-other-note`" :value="details.internal.otherNote" rows="1" :class="textareaClass" aria-label="其他说明" placeholder="请输入其他说明" @input="updateDetailSection('internal', 'otherNote', $event.target.value)" :disabled="operationBusy" />
                <div v-else class="fulfillment-value">{{ details.internal.otherNote || '-' }}</div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    </div>

    <div v-if="workspaceSection !== 'order'" class="space-y-5" data-ai-contract-workspace-panel="attachments">
    <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" data-ai-contract-section="writing" :aria-labelledby="`${contractWorkspaceId}-contract-title`">
      <div class="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 :id="`${contractWorkspaceId}-contract-title`" class="text-[13px] font-semibold text-gray-900">合同信息</h4></div>
        <button
          v-if="!externalActions && !editing && contractNumberEditable"
          type="button"
          data-ai-action="contract.number.save"
          class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50"
          :disabled="contractNumberInteractionDisabled || !contractNumberChanged"
          @click="saveContractNumber"
        >
          <Loader2 v-if="contractNumberSaving" class="h-3.5 w-3.5 animate-spin" />
          <Save v-else class="h-3.5 w-3.5" />
          {{ contractNumberSaving ? '保存中...' : '保存合同编号' }}
        </button>
      </div>
      <p v-if="pdfPreviewError" class="mb-3 text-xs font-medium text-red-500">{{ pdfPreviewError }}</p>
      <div class="space-y-3">
      <div data-field="contractNo" class="grid min-h-9 grid-cols-[80px_minmax(0,1fr)] items-center gap-x-5 gap-y-2" :class="hasError('contractNo') ? 'rounded-md border border-red-300 bg-red-50 p-3 ring-2 ring-red-100' : ''">
        <label :for="`${contractWorkspaceId}-contract-number`" class="text-[13px] font-semibold" :class="hasError('contractNo') ? 'text-red-600' : 'text-gray-900'">合同编号 <span v-if="contractRequiredMarks" class="text-red-500">*</span></label>
        <div class="flex min-w-0 items-center gap-2">
          <input v-if="editing" :id="`${contractWorkspaceId}-contract-number`" ref="contractNumberInput" :value="details.contractNo" maxlength="128" :required="contractRequiredMarks" :aria-required="contractRequiredMarks || undefined" :aria-invalid="hasError('contractNo') || undefined" :disabled="contractNumberInteractionDisabled" :class="fieldInputClass('contractNo', 'min-w-0 flex-1 font-mono font-semibold')" aria-label="合同编号" @input="updateContractNo($event.target.value)" />
          <input
            v-else-if="contractNumberEditable"
            :id="`${contractWorkspaceId}-contract-number`"
            ref="contractNumberInput"
            :required="contractRequiredMarks"
            :aria-required="contractRequiredMarks || undefined"
            :aria-invalid="hasError('contractNo') || undefined"
            :aria-describedby="contractNumberError ? `${contractWorkspaceId}-contract-number-error` : undefined"
            :value="details.contractNo"
            maxlength="128"
            :class="fieldInputClass('contractNo', 'min-w-0 flex-1 font-mono font-semibold')"
            aria-label="合同编号"
            :disabled="contractNumberInteractionDisabled"
            @input="updateContractNo($event.target.value)"
            @keydown.enter.prevent="saveContractNumber"
            @keydown.esc="handleContractNumberEscape"
          />
          <strong v-else class="min-w-0 flex-1 font-mono text-sm text-gray-800">{{ details.contractNo || '-' }}</strong>
          <button v-if="displayedContractType === '标准合同' && contractPreviewReady" type="button" data-ai-action="contract.pdf.preview" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:border-blue-300 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="!pdfActionAvailable || pdfPreviewLoading" @click="openPdfPreview"><Loader2 v-if="pdfPreviewLoading" class="h-3.5 w-3.5 animate-spin" /><FileText v-else class="h-3.5 w-3.5" />{{ pdfPreviewLoading ? '生成中...' : '合同预览' }}</button>
        </div>
        <p v-if="contractNumberError" :id="`${contractWorkspaceId}-contract-number-error`" role="alert" class="col-start-2 text-xs text-red-600">{{ contractNumberError }}</p>
      </div>
        <div data-field="contractType" class="flex min-h-9 flex-wrap items-center gap-x-5 gap-y-2 rounded-md" :class="hasError('contractType') ? 'border border-red-300 bg-red-50 p-3 ring-2 ring-red-100' : ''" role="group" aria-label="合同种类" :aria-invalid="hasError('contractType') || undefined">
          <span class="w-20 shrink-0 text-[13px] font-semibold" :class="hasError('contractType') ? 'text-red-600' : 'text-gray-900'">合同种类 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span>
          <div v-if="editing" class="flex flex-wrap items-center gap-2">
            <button v-for="option in contractTypeOptions" :key="option" type="button" class="inline-flex h-8 items-center rounded-full border px-3.5 text-xs font-semibold transition-colors" :class="displayedContractType === option ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-200 bg-gray-100 text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'" :aria-pressed="displayedContractType === option" :disabled="operationBusy" @click="chooseContractType(option)">{{ option }}</button>
          </div>
          <strong v-else class="text-sm text-gray-800">{{ displayedContractType }}</strong>
        </div>
      </div>
      <div data-field="attachments" data-ai-contract-section="attachments" class="mt-4 border-t border-gray-100 pt-4" :class="hasError('attachments') ? 'rounded-md border border-red-300 p-3 ring-2 ring-red-100' : ''">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h5 class="flex items-center gap-2 text-xs font-semibold" :class="hasError('attachments') ? 'text-red-600' : 'text-gray-700'"><Paperclip class="h-4 w-4 text-blue-600" aria-hidden="true" />双方盖章版合同附件</h5>
          <span class="text-[11px] text-gray-400">支持拖动上传，单个文件不超过 10 MB</span>
        </div>
        <input ref="attachmentInput" type="file" class="hidden" multiple @change="uploadContractDetailAttachments" />
        <div
          data-ai-contract-attachment-dropzone
          class="rounded-md border border-dashed px-4 py-4 transition-colors"
          :class="attachmentDragging ? 'border-blue-400 bg-blue-50' : 'border-gray-200 bg-gray-50/60'"
          @dragover="handleAttachmentDragOver"
          @dragleave="handleAttachmentDragLeave"
          @drop="handleAttachmentDrop"
        >
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-2 text-xs text-gray-500"><Upload class="h-4 w-4 shrink-0 text-blue-500" /><span>{{ attachmentDragging ? '松开鼠标上传文件' : '将合同文件拖到这里，或点击右侧按钮选择' }}</span></div>
            <button v-if="attachmentCanEdit" ref="attachmentPickerButton" type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-60" data-ai-action="contract.attachment.select" :disabled="attachmentInteractionDisabled" :title="lockedContractNumberPending ? '请先保存合同编号' : '选择合同附件'" @click="openAttachmentPicker"><Loader2 v-if="attachmentUploading || attachmentSaving" class="h-3.5 w-3.5 animate-spin" /><Upload v-else class="h-3.5 w-3.5" />{{ attachmentUploading ? '上传中' : attachmentSaving ? '保存中' : '选择附件' }}</button>
          </div>
          <p v-if="attachmentError" class="mt-2 text-xs font-medium text-red-500">{{ attachmentError }}</p>
          <div v-if="contractDetailAttachments.length" class="mt-3 divide-y divide-gray-100 rounded-md border border-gray-200 bg-white">
            <div v-for="attachment in contractDetailAttachments" :key="attachment.id" class="flex items-center gap-3 px-3 py-2.5">
              <FileText class="h-4 w-4 shrink-0 text-gray-400" />
              <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium text-gray-700" :title="attachment.name">{{ attachment.name }}</p><p v-if="attachment.size || attachment.uploadedAt" class="mt-0.5 text-[11px] text-gray-400">{{ [formatAttachmentSize(attachment.size), attachment.uploadedAt].filter(Boolean).join(' · ') }}</p></div>
              <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-blue-50 hover:text-blue-600" title="下载附件" @click="downloadContractAttachment(attachment)"><Download class="h-4 w-4" /></button>
              <button v-if="attachmentCanEdit" type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-40" :aria-label="`删除附件：${attachment.name}`" :title="lockedContractNumberPending ? '请先保存合同编号' : `删除附件：${attachment.name}`" :disabled="attachmentInteractionDisabled" aria-haspopup="dialog" data-ai-action="contract.attachment.delete.open" @click="requestRemoveContractDetailAttachment(attachment, $event)"><Trash2 class="h-4 w-4" /></button>
            </div>
          </div>
          <div v-else class="mt-3 rounded-md border border-gray-100 bg-white px-3 py-4 text-center text-xs text-gray-400">暂无合同附件</div>
        </div>
      </div>
    </section>

    </div>

    <Teleport to="body">
      <div
        v-if="attachmentDeleteTarget"
        data-crm-overlay-root
        class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/40 px-4"
        v-backdrop-dismiss="cancelAttachmentDelete"
      >
        <section
          ref="attachmentDeleteDialog"
          data-crm-overlay-content
          class="w-full max-w-[360px] rounded-lg border border-gray-200 bg-white p-5 shadow-xl"
          role="alertdialog"
          aria-modal="true"
          :aria-labelledby="attachmentDeleteTitleId"
          :aria-describedby="`${attachmentDeleteDescriptionId} ${attachmentDeleteFilenameId}`"
          tabindex="-1"
          @keydown="handleAttachmentDeleteKeydown"
          @click.stop
        >
          <h3 :id="attachmentDeleteTitleId" class="text-sm font-semibold text-gray-900">确认删除附件？</h3>
          <p :id="attachmentDeleteDescriptionId" class="mt-2 text-xs leading-5 text-gray-500">确认后，该附件将从当前合同中移除，需要时可重新上传。</p>
          <p :id="attachmentDeleteFilenameId" class="mt-3 truncate rounded-md border border-gray-100 bg-gray-50 px-3 py-2 text-xs text-gray-600" :title="attachmentDeleteTarget.name">{{ attachmentDeleteTarget.name }}</p>
          <div class="mt-5 flex justify-end gap-2">
            <button ref="attachmentDeleteCancelButton" type="button" class="h-8 rounded-md border border-gray-200 bg-white px-4 text-sm text-gray-600 hover:bg-gray-50" @click="cancelAttachmentDelete">取消</button>
            <button ref="attachmentDeleteConfirmButton" type="button" class="h-8 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" data-ai-action="contract.attachment.delete.confirm" @click="confirmAttachmentDelete">确认删除</button>
          </div>
        </section>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="pdfPreviewOpen && pdfPreviewUrl" data-crm-overlay-root class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/45 p-3 sm:p-5" v-backdrop-dismiss="closePdfPreview">
        <section data-crm-overlay-content role="dialog" aria-modal="true" aria-labelledby="contract-pdf-preview-title" class="flex h-[88vh] w-[min(1180px,94vw)] flex-col overflow-hidden rounded-md border border-slate-200 bg-white shadow-2xl" @click.stop>
          <header class="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-4">
            <div class="min-w-0">
              <h3 id="contract-pdf-preview-title" class="truncate text-sm font-bold text-slate-900" :title="pdfPreviewFilename">{{ pdfPreviewFilename }}</h3>
              <p class="mt-0.5 text-xs font-medium text-slate-400">PDF预览</p>
            </div>
            <div class="flex shrink-0 items-center gap-2">
              <button type="button" data-ai-action="contract.pdf.export" class="inline-flex h-8 items-center gap-1.5 rounded border border-blue-100 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:bg-blue-100" @click="downloadPdfPreview"><Download class="h-4 w-4" />导出合同</button>
              <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded text-slate-400 hover:bg-slate-100 hover:text-slate-700" title="关闭预览" @click="closePdfPreview"><X class="h-5 w-5" /></button>
            </div>
          </header>
          <div class="min-h-0 flex-1 bg-slate-100 p-3">
            <iframe :src="`${pdfPreviewUrl}#toolbar=0&navpanes=0&scrollbar=1&view=FitH&zoom=page-width`" title="销售合同 PDF 预览" class="h-full w-full rounded bg-white" />
          </div>
        </section>
      </div>
    </Teleport>

    <Teleport to="body">
      <div
        v-if="productSearchOpen"
        data-crm-overlay
        class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-black/35 p-6"
        role="presentation"
        v-backdrop-dismiss="closeProductSearch"
      >
        <div class="flex max-h-[82vh] w-full max-w-[1240px] flex-col rounded-lg border border-gray-200 bg-white shadow-2xl" role="dialog" aria-modal="true" aria-labelledby="contract-product-picker-title" @click.stop>
          <div class="flex shrink-0 items-center justify-between border-b border-gray-100 px-5 py-4">
            <div>
              <div id="contract-product-picker-title" class="text-base font-bold text-gray-900">选择产品</div>
              <div class="mt-0.5 text-xs font-medium text-gray-400">从产品库选择后加入当前合同</div>
            </div>
            <button type="button" class="rounded-md p-2 text-gray-400 hover:bg-gray-100 hover:text-gray-700" @click="closeProductSearch"><X class="h-5 w-5" /></button>
          </div>
          <div class="flex shrink-0 gap-2 overflow-x-auto border-b border-gray-100 bg-white px-5 py-2.5">
            <button
              v-for="domain in productDomainOptions"
              :key="domain"
              type="button"
              class="h-8 shrink-0 rounded-md border px-3 text-sm font-medium transition-colors"
              :class="productDomain === domain ? 'border-blue-500 bg-blue-600 text-white shadow-sm' : 'border-gray-200 bg-white text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'"
              @click="selectProductDomain(domain)"
            >{{ domain }}</button>
          </div>
          <div class="flex shrink-0 flex-wrap items-center gap-2 border-b border-gray-100 px-5 py-3">
            <div class="relative w-72">
              <Search class="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-300" />
              <input v-model.trim="productSearch" class="h-8 w-full rounded-md border border-gray-200 bg-white pl-8 pr-3 text-sm outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索产品名称/简称/型号/金蝶代码" @keydown.enter="applyProductCatalogFilter" />
            </div>
            <button type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-600 hover:bg-gray-50" @click="applyProductCatalogFilter">查询</button>
            <div class="ml-auto text-xs font-medium text-gray-400">共 {{ productCatalogTotal }} 条</div>
          </div>
          <div class="min-h-0 flex-1 overflow-auto">
            <table class="w-full min-w-[1360px] border-separate border-spacing-0 text-sm">
              <thead class="sticky top-0 z-10 bg-gray-50 text-xs font-semibold text-gray-500">
                <tr>
                  <th class="w-12 border-b border-gray-200 px-3 py-2 text-center">选择</th>
                  <th class="w-20 border-b border-gray-200 px-3 py-2 text-center">图片</th>
                  <th class="w-[250px] border-b border-gray-200 px-3 py-2 text-left">产品名称</th>
                  <th class="w-[160px] border-b border-gray-200 px-3 py-2 text-center">产品型号</th>
                  <th class="w-[150px] border-b border-gray-200 px-3 py-2 text-center">二级分类</th>
                  <th class="w-[150px] border-b border-gray-200 px-3 py-2 text-center">三级分类</th>
                  <th class="w-[130px] border-b border-gray-200 px-3 py-2 text-center">金蝶代码</th>
                  <th class="w-[120px] border-b border-gray-200 px-3 py-2 text-right">业务员价格</th>
                  <th class="w-[116px] border-b border-gray-200 px-3 py-2 text-center">生命周期</th>
                  <th class="w-24 border-b border-gray-200 px-3 py-2 text-center">数量</th>
                </tr>
                <tr class="bg-white">
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                  <th class="border-b border-gray-200 px-2 py-1"><input v-model.trim="productHeaderFilters.name" class="h-7 w-full rounded border border-gray-200 bg-white px-2 text-xs font-normal outline-none placeholder:text-gray-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索产品名称" @input="scheduleProductCatalogFilter" @keydown.enter="applyProductCatalogFilter" /></th>
                  <th class="border-b border-gray-200 px-2 py-1"><input v-model.trim="productHeaderFilters.model" class="h-7 w-full rounded border border-gray-200 bg-white px-2 text-xs font-normal outline-none placeholder:text-gray-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索型号" @input="scheduleProductCatalogFilter" @keydown.enter="applyProductCatalogFilter" /></th>
                  <th class="border-b border-gray-200 px-2 py-1"><select v-model="productCategoryA" class="h-7 w-full rounded border border-gray-200 bg-white px-1.5 text-xs font-normal text-gray-600 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @change="productCategoryB = ''; applyProductCatalogFilter()"><option value="">二级</option><option v-for="option in productCategoriesA" :key="option" :value="option">{{ option }}</option></select></th>
                  <th class="border-b border-gray-200 px-2 py-1"><select v-model="productCategoryB" class="h-7 w-full rounded border border-gray-200 bg-white px-1.5 text-xs font-normal text-gray-600 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @change="applyProductCatalogFilter"><option value="">三级</option><option v-for="option in productCategoriesB" :key="option" :value="option">{{ option }}</option></select></th>
                  <th class="border-b border-gray-200 px-2 py-1"><input v-model.trim="productHeaderFilters.kingdeeCode" class="h-7 w-full rounded border border-gray-200 bg-white px-2 text-xs font-normal outline-none placeholder:text-gray-300 focus:border-blue-300 focus:ring-2 focus:ring-blue-100" placeholder="搜索代码" @input="scheduleProductCatalogFilter" @keydown.enter="applyProductCatalogFilter" /></th>
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                  <th class="border-b border-gray-200 px-2 py-1"><select v-model="productHeaderFilters.lifecycle" class="h-7 w-full rounded border border-gray-200 bg-white px-1.5 text-xs font-normal text-gray-600 outline-none focus:border-blue-300 focus:ring-2 focus:ring-blue-100" @change="applyProductCatalogFilter"><option value="">生命周期</option><option v-for="option in productLifecycleFilterOptions" :key="option" :value="option">{{ option }}</option></select></th>
                  <th class="border-b border-gray-200 px-2 py-1"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="productLoading"><td colspan="10" class="px-3 py-10 text-center text-sm text-gray-400"><Loader2 class="mx-auto mb-2 h-5 w-5 animate-spin" />加载中...</td></tr>
                <tr v-for="item in productResults" v-else :key="item.productId" class="group cursor-pointer" :class="isProductSelected(item) ? 'bg-blue-50' : 'hover:bg-blue-50/60'" @click="selectProductCatalogItem(item)">
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><span class="inline-flex h-4 w-4 items-center justify-center rounded border" :class="isProductSelected(item) ? 'border-blue-500 bg-blue-500 text-white' : 'border-gray-300 bg-white text-transparent'"><Check class="h-3 w-3" /></span></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><img v-if="item.productThumb" :src="item.productThumb" alt="" class="mx-auto h-10 w-10 rounded border border-gray-100 object-cover" /><div v-else class="mx-auto flex h-10 w-10 items-center justify-center rounded border border-gray-100 bg-gray-50 text-[10px] font-semibold text-gray-300">无图</div></td>
                  <td class="border-b border-gray-100 px-3 py-2"><div class="line-clamp-2 font-semibold leading-5 text-blue-700">{{ item.label || '-' }}</div><div class="mt-0.5 truncate text-[11px] font-medium text-gray-400">{{ item.abbr || '-' }}</div></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center text-gray-600">{{ item.model || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center text-gray-600">{{ item.categoryA || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center text-gray-600">{{ item.categoryB || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center font-mono text-xs text-gray-700">{{ item.kingdeeCode || '-' }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-right font-mono text-sm tabular-nums text-gray-700">{{ optionalNumber(item.salespersonPrice) === '' ? '-' : `￥${formatMoney(item.salespersonPrice)}` }}</td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><span class="inline-flex h-6 items-center rounded-full border px-2.5 text-xs font-semibold" :class="productCatalogLifecycleClass(item)">{{ productCatalogLifecycle(item) }}</span></td>
                  <td class="border-b border-gray-100 px-3 py-2 text-center"><input v-if="isProductSelected(item)" :value="productSelections[productSelectionKey(item)].quantity" type="number" min="1" step="1" inputmode="numeric" class="h-8 w-20 rounded-md border border-blue-200 bg-white px-2 text-center font-mono text-sm outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" @click.stop @input="updateProductDraftQuantity(item, $event.target.value)" /><span v-else class="font-mono text-sm text-gray-300">-</span></td>
                </tr>
                <tr v-if="!productLoading && !productError && !productResults.length"><td colspan="10" class="px-3 py-10 text-center text-sm text-gray-400">暂无产品</td></tr>
              </tbody>
            </table>
          </div>
          <div class="flex shrink-0 items-center justify-between border-t border-gray-100 px-5 py-3">
            <div class="text-xs font-medium" :class="productError ? 'text-red-500' : 'text-gray-500'">{{ productError || `已选 ${productSelectionCount} 项，可跨页继续选择` }}</div>
            <div class="flex items-center gap-2">
              <button type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="productCatalogPage <= 1" @click="loadProductCatalog(productCatalogPage - 1)">上一页</button>
              <span class="min-w-[4rem] text-center text-xs font-medium text-gray-400">{{ productCatalogPage }} / {{ productCatalogPageCount }}</span>
              <button type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-sm font-semibold text-gray-600 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="productCatalogPage >= productCatalogPageCount" @click="loadProductCatalog(productCatalogPage + 1)">下一页</button>
              <button type="button" class="h-8 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-gray-300" :disabled="!productSelectionCount" @click="addCatalogProduct">加入（{{ productSelectionCount }}）</button>
            </div>
          </div>
        </div>
      </div>
    </Teleport>

    <Teleport to="body">
      <div
        v-if="feeCalculator.open"
        data-crm-overlay
        class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-black/35 p-4"
        role="presentation"
        v-backdrop-dismiss="closeFeeCalculator"
      >
        <div data-crm-overlay-content role="dialog" aria-modal="true" aria-labelledby="fee-calculator-title" class="flex max-h-[90vh] w-full max-w-5xl flex-col rounded-lg border border-gray-200 bg-white shadow-2xl" @click.stop>
          <div class="flex items-center justify-between border-b border-gray-100 px-5 py-4">
            <h3 id="fee-calculator-title" class="text-base font-semibold text-gray-900">{{ feeCalculator.name }}计算</h3>
            <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="关闭" @click="closeFeeCalculator"><X class="h-4 w-4" /></button>
          </div>
          <div class="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5">
            <div v-if="feeCalculator.key === 'transport' || feeCalculator.key === 'unloading' || feeCalculator.key === 'upstairs'" class="grid grid-cols-1 gap-3 md:grid-cols-2">
              <label v-if="feeCalculator.key === 'transport'" class="block"><span class="mb-1.5 block text-xs text-gray-500">运输距离（公里）</span><input v-model="feeCalculator.distance" type="number" min="0" step="0.01" :class="`${inputClass} text-right font-mono`" /></label>
              <label class="block">
                <span class="mb-1.5 block text-xs text-gray-500">{{ feeCalculator.key === 'transport' ? '每公里单价' : '每立方单价' }}</span>
                <input v-model="feeCalculator.unitPrice" type="number" min="0" step="0.01" :class="`${inputClass} text-right font-mono`" placeholder="产品资料缺失时临时填写" />
              </label>
            </div>
            <div class="overflow-x-auto rounded-md border border-gray-200">
              <table class="w-full border-collapse text-left" :class="feeCalculator.key === 'transport' ? 'min-w-[860px]' : 'min-w-[620px]'">
                <thead class="bg-gray-50 text-center">
                  <tr class="border-b border-gray-200">
                    <th class="px-3 py-2.5 text-xs font-semibold text-gray-500">产品</th>
                    <th class="w-20 px-3 py-2.5 text-xs font-semibold text-gray-500">数量</th>
                    <template v-if="feeCalculator.key === 'transport'">
                      <th class="w-36 px-3 py-2.5 text-xs font-semibold text-gray-500">单件体积（m³）</th>
                      <th class="w-36 px-3 py-2.5 text-xs font-semibold text-gray-500">单件重量（kg）</th>
                      <th class="w-28 px-3 py-2.5 text-xs font-semibold text-gray-500">体积小计</th>
                      <th class="w-28 px-3 py-2.5 text-xs font-semibold text-gray-500">重量小计</th>
                    </template>
                    <template v-else-if="feeCalculator.key === 'unloading' || feeCalculator.key === 'upstairs'">
                      <th class="w-40 px-3 py-2.5 text-xs font-semibold text-gray-500">单件体积（m³）</th>
                      <th class="w-32 px-3 py-2.5 text-xs font-semibold text-gray-500">体积小计</th>
                    </template>
                    <template v-else>
                      <th class="w-44 px-3 py-2.5 text-xs font-semibold text-gray-500">{{ feeCalculator.key === 'installation' ? '安装单价' : '调试单价' }}</th>
                      <th class="w-32 px-3 py-2.5 text-xs font-semibold text-gray-500">金额小计</th>
                    </template>
                  </tr>
                </thead>
                <tbody class="divide-y divide-gray-100">
                  <tr v-for="line in feeCalculator.lines" :key="line.id">
                    <td class="px-3 py-2.5"><strong class="block text-sm text-gray-800">{{ line.productName || '-' }}</strong><span class="mt-0.5 block text-[11px] text-gray-400">{{ line.kingdeeCode || '无编码' }} · {{ line.unit || '件' }}</span></td>
                    <td class="px-3 py-2.5 text-center font-mono text-sm text-gray-700">{{ line.quantity }}</td>
                    <template v-if="feeCalculator.key === 'transport'">
                      <td class="px-3 py-2.5"><input v-model="line.volume" type="number" min="0" step="0.001" :class="`${inputClass} text-right font-mono`" placeholder="临时填写" /></td>
                      <td class="px-3 py-2.5"><input v-model="line.weight" type="number" min="0" step="0.01" :class="`${inputClass} text-right font-mono`" placeholder="临时填写" /></td>
                      <td class="px-3 py-2.5 text-right font-mono text-sm text-gray-700">{{ formatFormulaNumber(asNumber(line.volume) * asNumber(line.quantity), 3) }} m³</td>
                      <td class="px-3 py-2.5 text-right font-mono text-sm text-gray-700">{{ formatFormulaNumber(asNumber(line.weight) * asNumber(line.quantity)) }} kg</td>
                    </template>
                    <template v-else-if="feeCalculator.key === 'unloading' || feeCalculator.key === 'upstairs'">
                      <td class="px-3 py-2.5"><input v-model="line.volume" type="number" min="0" step="0.001" :class="`${inputClass} text-right font-mono`" placeholder="产品资料缺失时临时填写" /></td>
                      <td class="px-3 py-2.5 text-right font-mono text-sm text-gray-700">{{ formatFormulaNumber(asNumber(line.volume) * asNumber(line.quantity), 3) }} m³</td>
                    </template>
                    <template v-else>
                      <td class="px-3 py-2.5"><input v-model="line.serviceUnitPrice" type="number" min="0" step="0.01" :class="`${inputClass} text-right font-mono`" placeholder="产品资料缺失时临时填写" /></td>
                      <td class="px-3 py-2.5 text-right font-mono text-sm font-semibold text-gray-800">{{ formatMoney(asNumber(line.serviceUnitPrice) * asNumber(line.quantity)) }}</td>
                    </template>
                  </tr>
                  <tr v-if="!feeCalculator.lines.length"><td colspan="6" class="px-3 py-8 text-center text-sm text-gray-400">暂无产品，费用为 0</td></tr>
                </tbody>
              </table>
            </div>
            <label v-if="feeCalculator.key === 'onsiteDebug'" class="block md:max-w-[50%]"><span class="mb-1.5 block text-xs text-gray-500">差旅费</span><input v-model="feeCalculator.travelFee" type="number" min="0" step="0.01" :class="`${inputClass} text-right font-mono`" /></label>
            <div class="rounded-md border border-blue-100 bg-blue-50 px-4 py-3">
              <div class="grid grid-cols-2 gap-3 md:grid-cols-4">
                <div><span class="block text-[11px] text-blue-500">体积合计</span><strong class="font-mono text-sm text-blue-700">{{ feeCalculation.totalVolume }} m³</strong></div>
                <div><span class="block text-[11px] text-blue-500">重量合计</span><strong class="font-mono text-sm text-blue-700">{{ feeCalculation.totalWeight }} kg</strong></div>
                <div class="col-span-2 text-right"><span class="block text-[11px] text-blue-500">费用合计</span><strong class="font-mono text-lg text-blue-700">{{ formatMoney(feeCalculation.amount) }}</strong></div>
              </div>
              <p class="mt-1 break-words text-xs leading-5 text-blue-600">{{ feeCalculation.formula }}</p>
            </div>
          </div>
          <div class="flex justify-end gap-2 border-t border-gray-100 px-5 py-4">
            <button type="button" class="h-9 rounded-md border border-gray-200 bg-white px-4 text-sm font-medium text-gray-600 hover:bg-gray-50" @click="closeFeeCalculator">取消</button>
            <button type="button" class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700" @click="applyFeeCalculation">应用结果</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
/* Two-column field table follows CRM sales-log compact rows. */
.fulfillment-section {
  --fulfillment-label-width: 160px;
  --fulfillment-cell-inset: 6px 8px;
  --fulfillment-line-height: 20px;
  --fulfillment-input-max-height: 160px;
  --fulfillment-label-size: 12px;
  --fulfillment-text-size: 13px;
}
.fulfillment-table-wrap {
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--mj-border, #e2e8f0);
  border-radius: var(--mj-control-radius, 8px);
  background: var(--mj-surface, #fff);
}
.fulfillment-table {
  width: 100%;
  min-width: 0;
  table-layout: fixed;
  border-collapse: collapse;
}
.fulfillment-label-col { width: var(--fulfillment-label-width); }
.fulfillment-table > tbody > tr > :is(th, td) {
  padding: var(--fulfillment-cell-inset);
  border: 0;
  border-bottom: 1px solid var(--mj-border, #e2e8f0);
  text-align: left;
  vertical-align: top;
  line-height: var(--fulfillment-line-height);
}
.fulfillment-table > tbody > tr:last-child > :is(th, td) { border-bottom: 0; }
.fulfillment-table > tbody > tr > th {
  padding-top: 14px;
  border-right: 1px solid var(--mj-border, #e2e8f0);
  background: var(--mj-surface-soft, #f8fafc);
  color: var(--mj-muted, #64748b);
  font-size: var(--fulfillment-label-size);
  font-weight: 500;
  overflow-wrap: anywhere;
}
.fulfillment-table textarea {
  display: block;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: var(--mj-control-height, 36px);
  max-height: var(--fulfillment-input-max-height);
  field-sizing: content;
  resize: vertical;
  overflow-y: auto;
  font-size: var(--fulfillment-text-size);
  line-height: var(--fulfillment-line-height);
}
.fulfillment-value {
  padding: 8px 10px;
  color: var(--mj-text, #0f172a);
  font-size: var(--fulfillment-text-size);
  line-height: var(--fulfillment-line-height);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.fulfillment-hint {
  margin: 4px 0 0;
  color: var(--mj-muted, #64748b);
  font-size: var(--fulfillment-label-size);
  line-height: var(--fulfillment-line-height);
}

.product-detail-scroll {
  scrollbar-width: auto;
  scrollbar-color: #94a3b8 #f1f5f9;
}

.contract-product-grid th:not(:last-child) {
  border-right: 1px solid #cbd5e1;
}

.contract-product-grid td:not(:last-child) {
  border-right: 1px solid #dbe3ee;
}

.product-detail-scroll::-webkit-scrollbar {
  display: block;
  height: 10px;
}

.product-detail-scroll::-webkit-scrollbar-track {
  background: #f1f5f9;
  border-top: 1px solid #e2e8f0;
}

.product-detail-scroll::-webkit-scrollbar-thumb {
  background: #94a3b8;
  border-radius: 9999px;
}

.product-detail-scroll::-webkit-scrollbar-thumb:hover {
  background: #64748b;
}



input[aria-invalid="true"],
textarea[aria-invalid="true"] {
  border-color: #f87171;
  box-shadow: 0 0 0 2px rgb(254 202 202 / 70%);
  outline: none;
}

input[type='number']::-webkit-inner-spin-button,
input[type='number']::-webkit-outer-spin-button {
  margin: 0;
  appearance: none;
}

input[type='number'] {
  appearance: textfield;
}
</style>
