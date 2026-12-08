<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from 'vue';
import {
  Calculator,
  Check,
  Download,
  Pencil,
  FileText,
  Loader2,
  Package,
  Paperclip,
  Plus,
  Search,
  Trash2,
  Upload,
  WalletCards,
  X,
} from '@lucide/vue';
import {
  downloadHistoricalContractAttachment,
  downloadOpportunityContractAttachment,
  downloadWorkbenchContractAttachment,
  loadCompanyEntities,
  loadCrmDealers,
  loadCrmEmployeeDirectory,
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
import CrmContractSectionEditor from './CrmContractSectionEditor_web.vue';
import CrmContractStageBar from './CrmContractStageBar_web.vue';
import CrmWorkbenchContractStageTitle from './CrmWorkbenchContractStageTitle_web.vue';
import { workbenchContractProblems } from './crm-contract-validation.js';

const props = defineProps({
  record: {
    type: Object,
    default: () => ({}),
  },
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
  snapshotBuyer: Boolean,
  workbenchContract: Boolean,
  showWorkbenchInternal: { type: Boolean, default: true },
  directContractParties: Boolean,
  historicalRequestId: { type: String, default: '' },
  attachmentsDisabled: Boolean,
  documentMode: {
    type: Boolean,
    default: false,
  },
  showContractStage: {
    type: Boolean,
    default: true,
  },
  hideWorkspaceTabs: {
    type: Boolean,
    default: false,
  },
  attachmentEditable: {
    type: Boolean,
    default: false,
  },
});

const emit = defineEmits(['update-field', 'select-customer', 'request-edit-contract', 'update-contract-attachments']);
const referenceFields = computed(() => Boolean(props.historicalRequestId || props.workbenchContract));
const showReferencePricing = computed(() => referenceFields.value && (!props.workbenchContract || props.showWorkbenchInternal));

const contractTypeOptions = ['标准合同', '非标合同'];
const supportedContractTypes = new Set([...contractTypeOptions, '标准微调合同', '标准合同（改）']);
const standardContractTypes = new Set(['标准合同', '标准微调合同', '标准合同（改）']);
const buyerTypeOptions = ['终端用户', '经销商', '其他'];
const warrantyStatusOptions = ['无', '有'];
const businessInfoFields = [
  { key: 'name', label: '名称', placeholder: '请输入名称' },
  { key: 'taxNumber', label: '税号', placeholder: '请输入税号' },
  { key: 'bankName', label: '开户行', placeholder: '请输入开户行' },
  { key: 'bankAccount', label: '账号', placeholder: '请输入账号' },
];
const businessInfoStorageKeys = [...businessInfoFields.map(({ key }) => key), 'address', 'phone'];
const signingCompanyOptions = ref([]);
const signingCompanyLoading = ref(false);
const signingCompanyLoadError = ref('');
const contractPersonnel = ref([]);
const contractPersonnelLoading = ref(false);
const contractPersonnelLoadError = ref('');
const payerOptions = ['客户承担', '我方承担'];
const workbenchPayerOptions = [...payerOptions, '费用暂不确定', '不涉及'];
const productTypeOptions = ['标准产品', '定制产品'];
const deliveryProfiles = {
  迈杰: { standardLeadDays: 25, leadTimeText: '预付款到账后25天左右。' },
  优学: { standardLeadDays: 25, leadTimeText: '预付款到账后25天左右。' },
  宝诺: { standardLeadDays: 20, leadTimeText: '预付款到账后20天左右。' },
};
const knownDeliveryTexts = new Set(Object.values(deliveryProfiles).map(item => item.leadTimeText));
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
const clauseDefinitions = [
  { key: 'quality', label: '质量与技术标准' },
  { key: 'invoice', label: '发票开具' },
  { key: 'custodySignoff', label: '保管权交接与签收' },
  { key: 'ownershipTransfer', label: '货物物权交接' },
  { key: 'breach', label: '违约责任' },
  { key: 'forceMajeure', label: '不可抗力声明' },
  { key: 'dispute', label: '纠纷解决方式' },
  { key: 'other', label: '其他约定' },
];
const historicalDeliveryFields = [
  { key: 'date', label: '交付日期', type: 'date' },
  { key: 'standardLeadDays', label: '标准货期（天）', type: 'number', min: 1, max: 3650 },
  { key: 'leadTimeText', label: '货期说明', maxlength: 1000 },
  { key: 'address', label: '交货地点', maxlength: 1000 },
  { key: 'packageRequirement', label: '包装要求', maxlength: 2000, multiline: true },
  { key: 'transportRequirement', label: '运输要求', maxlength: 2000, multiline: true },
  { key: 'consignee', label: '收货人', maxlength: 128 },
  { key: 'phone', label: '联系电话', type: 'tel', maxlength: 64 },
];
const standardClauses = {
  quality: '乙方提供的产品应符合本合同附件《产品清单》中约定的规格、型号、技术参数及配置要求。',
  invoice: '乙方发货后三个工作日内开具增值税专用发票，并交付给甲方。',
  custodySignoff: '乙方货物到达甲方交货地点。如果甲乙双方对货物交接有异议，甲方有权拒绝接收，乙方货物的保管义务由乙方承担。如甲方同意接收，则默认货物下车即视同交接给甲方，甲方应当履行对货物的妥善保管义务。若因甲方未尽妥善保管义务，导致货物出现雨淋、人为损坏、丢失等情况，乙方不承担任何责任。\n甲方在收货后需及时对货物进行清点，并在货物明细签收单上签字。\n甲方需在货物交接时，按照发货清单上的包装数量进行清点，并在货物包装清单上签字（建议甲方对货物包装进行拍照留存）。在三个工作日内及时清点货物明细清单，并向乙方出具货物明细签收单。一周内未出具货物明细签收单且未提出书面异议，视为默认签收无异议。',
  ownershipTransfer: '乙方确认收到甲方的全额货款后，双方认同货物的物权完成交接（即货物的所有权由乙方交接给甲方，甲方同时拥有货物的保管权和物权）。\n如果乙方只收到甲方的部分货款，在能有效区分的前提下，甲方拥有实际支付部分货款的物权。如果无法有效区分，在甲方支付全部货款前，乙方拥有全部货物的物权。双方沟通无效的情况下，乙方有权收回甲方的货物保管权，取回全部货物。\n若因甲方未及时付款等原因导致乙方物权不能按时交接，乙方视情况对物权进行处置，包括但不限于收回物权、限制产品试用等，由此造成的损失由甲方承担。',
  breach: '甲乙双方在合同签订后，不得无故解除，违约解除合同的，须向对方支付合同金额的违约金。\n乙方逾期交付产品的，每逾期一日，乙方应按逾期交付产品总金额千分之一向甲方支付违约金。\n甲方逾期支付货款的，每逾期一日，甲方应按逾期支付货款总金额千分之一向乙方支付违约金。逾期超过【30】个工作日，乙方有权解除合同，并要求甲方支付合同总价款【20%】的违约金，且乙方有权到项目现场取回未付款项所对应的货物，甲方应予以配合。',
  forceMajeure: '因不可抗力导致不能履行合同的，受影响方应及时通知对方并在合理期限内提供证明。',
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
const contractSectionValidationKeys = {
  section2: ['clauses.quality'],
  section3: ['clauses.invoice'],
  section4: ['clauses.custodySignoff', 'clauses.ownershipTransfer'],
  section5: ['clauses.breach'],
  section6: ['clauses.dispute'],
  section7: ['clauses.other'],
};
const contractSectionFields = [
  { key: 'projectName', label: '项目名称' },
  { key: 'buyerName', label: '甲方名称' },
  { key: 'sellerName', label: '乙方公司' },
  { key: 'contractAmount', label: '合同金额' },
  { key: 'contractAmountUppercase', label: '合同金额大写' },
  { key: 'contractNo', label: '合同编号' },
  { key: 'signingDate', label: '签订日期' },
  { key: 'deliveryDays', label: '交货时间' },
  { key: 'deliveryAddress', label: '交货地点' },
  { key: 'warrantyYears', label: '质保年限' },
  { key: 'advancePercent', label: '预付款比例' },
  { key: 'advanceAmount', label: '当前货款' },
  { key: 'balancePercent', label: '剩余货款比例' },
  { key: 'balanceAmount', label: '剩余货款' },
  { key: 'sellerBankName', label: '乙方开户行' },
  { key: 'sellerBankAccount', label: '乙方账号' },
  { key: 'feeTerms', label: '费用承担约定' },
];

const details = ref(normalizeDetails({}, ''));
const auxiliaryExpenses = ref(normalizeFees([]));
const contractWorkspaceTabs = ['basic', 'signing'];
const contractWorkspaceTab = ref('basic');
const contractWorkspaceId = useId();
const contractRequiredMarks = computed(() => false);
const attachmentCanEdit = computed(() => !props.attachmentsDisabled && (props.editing || props.attachmentEditable));

function setWorkspaceTab(tab) {
  if (contractWorkspaceTabs.includes(tab)) contractWorkspaceTab.value = tab;
}

function contractWorkspaceTabId(tab) {
  return `${contractWorkspaceId}-tab-${tab}`;
}

function contractWorkspacePanelId(tab) {
  return `${contractWorkspaceId}-panel-${tab}`;
}

function handleWorkspaceTabKeydown(event, currentTab) {
  const currentIndex = contractWorkspaceTabs.indexOf(currentTab);
  if (currentIndex < 0) return;
  let nextIndex = currentIndex;
  if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % contractWorkspaceTabs.length;
  else if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + contractWorkspaceTabs.length) % contractWorkspaceTabs.length;
  else if (event.key === 'Home') nextIndex = 0;
  else if (event.key === 'End') nextIndex = contractWorkspaceTabs.length - 1;
  else return;
  event.preventDefault();
  setWorkspaceTab(contractWorkspaceTabs[nextIndex]);
  const tabs = event.currentTarget.closest('[role="tablist"]')?.querySelectorAll('[role="tab"]');
  tabs?.[nextIndex]?.focus();
}
const buyerBusinessInfoEditing = ref(false);
const buyerBusinessInfoDraft = ref(normalizeBusinessInfo({}));
const buyerBusinessInfoSaving = ref(false);
const buyerBusinessInfoError = ref('');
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
const buyerSearch = ref('');
const buyerOptions = ref([]);
const buyerLoading = ref(false);
const buyerFocused = ref(false);
const buyerActiveIndex = ref(-1);
const buyerSearchInput = ref(null);
const buyerPickerTrigger = ref(null);
const selectedBuyerReference = ref(null);
const deliveryLocationInput = ref(null);
const productImportLoading = ref(false);
const productImportError = ref('');
const attachmentInput = ref(null);
const attachmentPickerButton = ref(null);
const attachmentUploading = ref(false);
const attachmentError = ref('');
const attachmentDragging = ref(false);
const attachmentDeleteTarget = ref(null);
const attachmentDeleteDialog = ref(null);
const attachmentDeleteCancelButton = ref(null);
const attachmentDeleteConfirmButton = ref(null);
const attachmentDeleteDialogId = useId();
const attachmentDeleteTitleId = `${attachmentDeleteDialogId}-title`;
const attachmentDeleteDescriptionId = `${attachmentDeleteDialogId}-description`;
const attachmentDeleteFilenameId = `${attachmentDeleteDialogId}-filename`;
let attachmentDeleteTrigger = null;
const pdfPreviewLoading = ref(false);
const pdfExportLoading = ref(false);
const pdfPreviewError = ref('');
const pdfPreviewOpen = ref(false);
const pdfPreviewUrl = ref('');
const pdfPreviewFilename = ref('销售合同预览.pdf');
const contractEditorOpen = ref(false);
const resetConfirmOpen = ref(false);
const pendingResetAction = ref(null);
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
let buyerSearchTimer = 0;
let lineSequence = 0;
let productSearchRequest = 0;
let productImportRequest = 0;
let buyerBusinessInfoRequest = 0;
let buyerSearchRequest = 0;
let buyerReferenceRequest = 0;
let loadedBuyerReferenceKey = '';
let productImportRecordKey = '';
let importedSolutionProductOpportunityId = '';
let importedSolutionProductAppliedId = '';
let importedSolutionProductLines = [];

const inputClass = 'h-9 w-full rounded-md border border-gray-200 bg-white px-2.5 text-sm text-gray-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100';
const textareaClass = 'w-full resize-y rounded-md border border-gray-200 bg-white px-2.5 py-2 text-sm leading-5 text-gray-800 outline-none transition-colors focus:border-blue-400 focus:ring-2 focus:ring-blue-100';
const productCatalogPageCount = computed(() => Math.max(1, Math.ceil(productCatalogTotal.value / productCatalogPageSize)));
const productSelectionCount = computed(() => Object.keys(productSelections).length);
const signingCompanyValues = computed(() => signingCompanyOptions.value.map(option => option.value));
const contractPersonnelOptions = computed(() => {
  const options = contractPersonnel.value.map(employee => ({
    value: String(employee?.userId || employee?.id || '').trim(),
    label: String(employee?.rawName || employee?.name || employee?.userId || employee?.id || '').trim(),
    searchText: [
      employee?.rawName,
      employee?.name,
      employee?.userId,
      ...(Array.isArray(employee?.departments) ? employee.departments.map(item => item?.name) : []),
    ].filter(Boolean).join(' '),
  })).filter(option => option.value && option.label);
  const seen = new Set(options.map(option => option.value));
  [
    { value: props.record?.ownerUserId, label: props.record?.owner },
    { value: props.record?.businessUserId, label: props.record?.businessUserName },
  ].forEach(item => {
    const value = String(item.value || '').trim();
    if (!value || seen.has(value)) return;
    options.push({ value, label: String(item.label || value).trim(), searchText: value });
    seen.add(value);
  });
  return options;
});
const defaultSigningCompany = computed(() => (
  signingCompanyValues.value[0] || ''
));
const signingCompanyDisplayName = computed(() => {
  const value = String(props.record?.sellerName || props.record?.signingCompany || '').trim();
  const option = signingCompanyOptions.value.find(item => item.value === value || item.legacyValue === value);
  return option?.label || value || '未选择';
});
const contractRadioName = useId();
const signingCompanySelection = computed(() => {
  const selected = String(props.record.sellerName || props.record.signingCompany || '').trim();
  return signingCompanyOptions.value.find(option => option.value === selected || option.legacyValue === selected)?.value || selected;
});
const workbenchSigningCompanies = computed(() => {
  const selected = signingCompanySelection.value;
  if (selected && !signingCompanyValues.value.includes(selected)) {
    return [...signingCompanyOptions.value, { value: selected, label: selected, unavailable: true }];
  }
  return signingCompanyOptions.value;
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
    name: details.value.buyerBusinessInfo?.name
      || reference?.name
      || details.value.buyerName,
  }, buyerType);
});

function signingCompanyProfile(value) {
  const normalized = String(value || '').trim();
  const option = signingCompanyOptions.value.find(item => item.value === normalized || item.legacyValue === normalized);
  const legacyKey = option?.legacyValue || normalized;
  if (deliveryProfiles[legacyKey]) return deliveryProfiles[legacyKey];
  const alias = Object.keys(deliveryProfiles).find(key => normalized.includes(key));
  return deliveryProfiles[alias] || deliveryProfiles.迈杰;
}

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
  return Object.fromEntries(businessInfoStorageKeys.map(key => [key, String(source[key] || '')]));
}

function businessInfoFromCustomer(customer = {}) {
  return normalizeBusinessInfo({
    name: customer.name || '',
    taxNumber: customer.taxNumber,
    bankName: customer.bankName,
    bankAccount: customer.bankAccount,
    address: customer.businessAddress,
    phone: customer.businessPhone,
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
  const name = String(source.name || source.customerName || businessInfo.name || '').trim();
  return {
    ...source,
    id,
    name,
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
      owner: customer.owner || record?.customerOwner || record?.owner,
    }, buyerType);
  }
  if (buyerType === '经销商') {
    return normalizeBuyerReference({
      id: sourceId || record?.dealerCustomerId,
      name: record?.dealerCustomerName,
      owner: record?.dealerCustomerOwner || record?.owner,
    }, buyerType);
  }
  return normalizeBuyerReference({
    id: sourceId,
    name: contractDetails?.buyerName,
  }, buyerType);
}

function buyerReferenceLabel(reference = {}) {
  const buyer = normalizeBuyerReference(reference, reference?.buyerType);
  return `客户名称：${buyer.name || '-'}；业务员：${buyer.owner || '-'}`;
}

function buyerOptionId(index) {
  return `contract-buyer-option-${index}`;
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

function normalizeProductLine(row = {}, index = 0) {
  const sourceFactoryPrice = row.factoryPrice ?? row.unitPrice;
  const factoryPrice = referenceFields.value ? optionalNumber(sourceFactoryPrice) : Math.max(0, asNumber(sourceFactoryPrice));
  const hasSalePrice = row.salePrice !== '' && row.salePrice !== null && row.salePrice !== undefined;
  const custom = row.custom && typeof row.custom === 'object' ? row.custom : {};
  return {
    id: String(row.id || `contract-line-${Date.now()}-${index}-${++lineSequence}`),
    productId: row.productId ?? '',
    kingdeeCode: String(row.kingdeeCode || ''),
    productName: String(row.productName || row.label || ''),
    productCode: String(row.productCode || row.kingdee || ''),
    specModel: String(row.specModel || row.model || ''),
    brandModel: String(row.brandModel || row.brand || ''),
    description: String(row.description || ''),
    unit: String(row.unit || row.quantityUnit || '套'),
    factoryPrice,
    salePrice: hasSalePrice ? Math.max(0, asNumber(row.salePrice)) : asNumber(factoryPrice),
    quantity: Math.max(1, Math.round(asNumber(row.quantity, 1))),
    taxRate: Math.min(100, Math.max(0, asNumber(row.taxRate, 13))),
    productType: productTypeOptions.includes(row.productType) ? row.productType : '标准产品',
    remark: String(row.remark || ''),
    volume: optionalNumber(row.volume),
    weight: optionalNumber(row.weight),
    transportKmPrice: optionalNumber(row.transportKmPrice),
    unloadUnitPrice: optionalNumber(row.unloadUnitPrice),
    stairsUnitPrice: optionalNumber(row.stairsUnitPrice),
    installUnitPrice: optionalNumber(row.installUnitPrice),
    debugUnitPrice: optionalNumber(row.debugUnitPrice),
    standardLeadDays: optionalNumber(row.standardLeadDays),
    custom: {
      size: String(custom.size || ''),
      color: String(custom.color || ''),
      function: String(custom.function || ''),
      packaging: String(custom.packaging || ''),
      logo: String(custom.logo || ''),
      other: String(custom.other || ''),
      notes: String(custom.notes || ''),
      confirmed: custom.confirmed === true,
      confirmedAt: String(custom.confirmedAt || ''),
      files: normalizeContractAttachments(custom.files),
    },
  };
}

function normalizeClauses(value, contractType) {
  const source = value && typeof value === 'object' ? value : {};
  const standardDefaultsRequired = standardContractTypes.has(contractType)
    && clauseDefinitions.every(({ key }) => !String(source[key] || '').trim());
  return Object.fromEntries(clauseDefinitions.map(({ key }) => {
    const hasValue = Object.prototype.hasOwnProperty.call(source, key);
    return [key, standardDefaultsRequired || !hasValue && standardContractTypes.has(contractType)
      ? standardClauses[key]
      : String(source[key] ?? '')];
  }));
}

function normalizeFinanceRecords(value, kind) {
  const rows = Array.isArray(value) ? value : [];
  const defaultStatus = kind === 'payment' ? '待财务登记' : '待财务开票';
  const statuses = kind === 'payment'
    ? ['待财务登记', '待商务确认', '已完成']
    : ['待财务开票', '待商务交接', '已完成'];
  return rows.map((row, index) => {
    const source = row && typeof row === 'object' ? row : {};
    const status = statuses.includes(String(source.status || '')) ? String(source.status) : defaultStatus;
    return {
      id: String(source.id || `${kind}-${index + 1}`),
      amount: optionalNumber(source.amount),
      date: String(source.date || ''),
      number: String(source.number || ''),
      method: String(source.method || ''),
      type: String(source.type || ''),
      taxRate: optionalNumber(source.taxRate) === '' ? 13 : optionalNumber(source.taxRate),
      status,
      note: String(source.note || ''),
      createdAt: String(source.createdAt || ''),
      updatedAt: String(source.updatedAt || ''),
    };
  });
}

function normalizeDetails(value, contractType, signingCompany = '', customerName = '', customerBusinessInfo = {}) {
  const source = value && typeof value === 'object' ? value : {};
  const payment = source.payment && typeof source.payment === 'object' ? source.payment : {};
  const delivery = source.delivery && typeof source.delivery === 'object' ? source.delivery : {};
  const internal = source.internal && typeof source.internal === 'object' ? source.internal : {};
  const finance = source.finance && typeof source.finance === 'object' ? source.finance : {};
  const productLines = Array.isArray(source.productLines) ? source.productLines.map(normalizeProductLine) : [];
  const advancePercent = Math.min(100, Math.max(0, asNumber(payment.advancePercent, 30)));
  const total = productLines.reduce((sum, line) => sum + line.salePrice * line.quantity, 0);
  const deliveryProfile = signingCompanyProfile(signingCompany);
  const productLeadDays = productLines
    .map(line => optionalNumber(line.standardLeadDays))
    .filter(value => value !== '' && value > 0);
  const configuredLeadDays = optionalNumber(delivery.standardLeadDays);
  const standardLeadDays = configuredLeadDays !== '' && configuredLeadDays > 0
    ? Math.max(1, Math.round(configuredLeadDays))
    : props.creating
      ? ''
      : productLeadDays.length
      ? Math.max(...productLeadDays.map(value => Math.round(value)))
      : deliveryProfile.standardLeadDays;
  const sourceAmountUppercase = String(source.amountUppercase || '').trim();
  const warrantyYears = optionalNumber(source.warrantyYears) === ''
    ? ''
    : Math.min(100, Math.round(optionalNumber(source.warrantyYears)));
  const warrantyStatus = warrantyStatusOptions.includes(source.warrantyStatus)
    ? source.warrantyStatus
    : warrantyYears === '' ? '' : '有';
  const buyerName = Object.prototype.hasOwnProperty.call(source, 'buyerName')
    ? String(source.buyerName || '')
    : String(customerName || '');
  const buyerType = buyerTypeOptions.includes(source.buyerType) ? source.buyerType : '终端用户';
  return {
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
    warrantyYears: warrantyStatus === '无' ? '' : warrantyYears,
    productLines,
    amountUppercase: sourceAmountUppercase || formatChineseAmount(total),
    amountUppercaseReviewed: source.amountUppercaseReviewed === true,
    templateMode: source.sectionOverrides && typeof source.sectionOverrides === 'object' && Object.keys(source.sectionOverrides).length
      ? 'modified'
      : 'template',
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
      date: String(delivery.date || ''),
      standardLeadDays,
      leadTimeText: referenceFields.value
        ? String(delivery.leadTimeText || '')
        : standardLeadDays === '' ? '' : `预付款到账后${standardLeadDays}天左右。`,
      packageRequirement: String(referenceFields.value ? delivery.packageRequirement ?? '' : delivery.packageRequirement || '按我方标准包装，适合物流运输。'),
      transportRequirement: String(referenceFields.value ? delivery.transportRequirement ?? '' : delivery.transportRequirement || '按双方确认的物流方式发运。'),
      consignee: String(delivery.consignee || ''),
      phone: String(delivery.phone || ''),
      address: String(delivery.address || ''),
    },
    clauses: normalizeClauses(source.clauses, contractType),
    internal: {
      reviewNote: String(internal.reviewNote || ''),
      ...(Object.hasOwn(internal, 'grossProfit') ? { grossProfit: internal.grossProfit ?? '' } : {}),
    },
    finance: {
      payments: normalizeFinanceRecords(finance.payments, 'payment'),
      invoices: normalizeFinanceRecords(finance.invoices, 'invoice'),
    },
  };
}

function detailsPayload(value) {
  const source = value && typeof value === 'object' ? value : normalizeDetails({}, props.record?.contractType, props.record?.sellerName || props.record?.signingCompany);
  return {
    contractNo: String(source.contractNo || ''),
    buyerType: buyerTypeOptions.includes(source.buyerType) ? source.buyerType : '终端用户',
    buyerSourceId: String(source.buyerSourceId || ''),
    buyerName: String(source.buyerName || ''),
    buyerBusinessInfo: normalizeBusinessInfo(source.buyerBusinessInfo),
    sellerBusinessInfo: normalizeBusinessInfo(source.sellerBusinessInfo),
    warrantyStatus: warrantyStatusOptions.includes(source.warrantyStatus) ? source.warrantyStatus : '',
    warrantyYears: source.warrantyYears,
    amountUppercase: String(source.amountUppercase || ''),
    amountUppercaseReviewed: source.amountUppercaseReviewed === true,
    templateMode: source.templateMode === 'modified' ? 'modified' : 'template',
    sectionOverrides: clone(source.sectionOverrides || {}),
    attachments: normalizeContractAttachments(source.attachments),
    productLines: source.productLines.map(line => ({
      id: line.id,
      productId: line.productId,
      kingdeeCode: line.kingdeeCode,
      productName: line.productName,
      productCode: line.productCode,
      specModel: line.specModel,
      brandModel: line.brandModel,
      description: line.description,
      unit: line.unit,
      factoryPrice: line.factoryPrice,
      salePrice: line.salePrice,
      quantity: line.quantity,
      taxRate: line.taxRate,
      productType: line.productType,
      remark: line.remark,
      volume: line.volume,
      weight: line.weight,
      transportKmPrice: line.transportKmPrice,
      unloadUnitPrice: line.unloadUnitPrice,
      stairsUnitPrice: line.stairsUnitPrice,
      installUnitPrice: line.installUnitPrice,
      debugUnitPrice: line.debugUnitPrice,
      standardLeadDays: line.standardLeadDays,
      custom: {
        ...clone(line.custom),
        files: normalizeContractAttachments(line.custom?.files),
      },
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
      consignee: source.delivery.consignee,
      phone: source.delivery.phone,
      address: source.delivery.address,
    },
    clauses: clone(source.clauses),
    internal: { ...source.internal },
    finance: {
      payments: normalizeFinanceRecords(source.finance?.payments, 'payment'),
      invoices: normalizeFinanceRecords(source.finance?.invoices, 'invoice'),
    },
  };
}

function emitContractDetails(value, initializing = false) {
  if (!props.editing) return false;
  const payload = detailsPayload(value);
  // Parent updates are observed by the deep record watcher. Do not emit the
  // same normalized payload again, or initialization can become a render loop.
  if (
    props.record?.contractDetails
    && JSON.stringify(payload) === JSON.stringify(props.record.contractDetails)
  ) return false;
  emit('update-field', 'contractDetails', payload, initializing);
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
    const payer = workbenchPayerOptions.includes(rawPayer)
      ? rawPayer
      : Object.prototype.hasOwnProperty.call(source, 'payer') || props.workbenchContract ? '' : '客户承担';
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
      contractWorkspaceTab.value = 'basic';
      contractEditorOpen.value = false;
      buyerBusinessInfoEditing.value = false;
      buyerBusinessInfoSaving.value = false;
      buyerBusinessInfoError.value = '';
      buyerBusinessInfoDraft.value = normalizeBusinessInfo({});
      selectedBuyerReference.value = null;
      loadedBuyerReferenceKey = '';
      buyerReferenceRequest += 1;
    }
    const customerName = String(record?.customerName || '').trim();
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
      emitContractDetails(nextDetails);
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
    contractEditorOpen.value = false;
    if (!recordHasContractProductLines(props.record)) importedSolutionProductAppliedId = '';
  },
);

const productLines = computed(() => details.value.productLines);
const hasProductLines = computed(() => productLines.value.length > 0);
const contractAttachments = computed(() => normalizeContractAttachments(
  props.record?.contractAttachment?.length ? props.record.contractAttachment : details.value.attachments,
));
const contractDetailAttachments = computed(() => normalizeContractAttachments(details.value.attachments));
const productTotal = computed(() => roundMoney(productLines.value.reduce((sum, line) => sum + line.salePrice * line.quantity, 0)));
const contractAmount = computed(() => (
  props.record?.ourAmount !== '' && props.record?.ourAmount !== null && props.record?.ourAmount !== undefined
    ? roundMoney(props.record.ourAmount)
    : productTotal.value
));
const productCost = computed(() => roundMoney(productLines.value.reduce((sum, line) => sum + line.factoryPrice * line.quantity, 0)));
const grossProfit = computed(() => roundMoney(contractAmount.value - productCost.value));
const ourFees = computed(() => roundMoney(auxiliaryExpenses.value.reduce((sum, row) => (
  row.payer === '我方承担' ? sum + asNumber(row.budget) : sum
), 0)));
const contractGrossProfit = computed(() => roundMoney(grossProfit.value - ourFees.value));
const contractGrossMargin = computed(() => (contractAmount.value > 0 ? contractGrossProfit.value / contractAmount.value * 100 : 0));
const displayedAdvanceAmount = computed(() => roundMoney(contractAmount.value * details.value.payment.advancePercent / 100));
const displayedBeforeShipmentAmount = computed(() => roundMoney(contractAmount.value - displayedAdvanceAmount.value));
const feeCalculation = computed(() => calculateFee(feeCalculator.value));
const contractSectionFieldValues = computed(() => {
  const advancePercent = Number(details.value.payment.advancePercent || 0);
  const balancePercent = Math.max(0, 100 - advancePercent);
  const feeTerms = auxiliaryExpenses.value
    .filter(row => row.payer)
    .map(row => `${row.name}由${row.payer === '我方承担' ? '乙方' : '甲方'}承担`)
    .join('；') || '按双方约定执行';
  return {
    projectName: String(props.record?.name || '待填写'),
    buyerName: String(details.value.buyerName || props.record?.customerName || '待填写'),
    sellerName: String(props.record?.sellerName || props.record?.signingCompany || '待填写'),
    contractAmount: formatMoney(contractAmount.value),
    contractAmountUppercase: String(details.value.amountUppercase || formatChineseAmount(contractAmount.value)),
    contractNo: String(details.value.contractNo || '待填写'),
    signingDate: String(props.record?.contractSigningDate || '待填写'),
    deliveryDays: `预付款到账后${details.value.delivery.standardLeadDays || '待定'}天左右`,
    deliveryAddress: String(details.value.delivery.address || '待定'),
    warrantyYears: details.value.warrantyYears === '' ? '待填写' : `${details.value.warrantyYears}年`,
    advancePercent: `${advancePercent}%`,
    advanceAmount: formatMoney(displayedAdvanceAmount.value),
    balancePercent: `${balancePercent}%`,
    balanceAmount: formatMoney(displayedBeforeShipmentAmount.value),
    sellerBankName: String(details.value.sellerBusinessInfo.bankName || '待填写'),
    sellerBankAccount: String(details.value.sellerBusinessInfo.bankAccount || '待填写'),
    feeTerms,
  };
});
const contractSectionDefaultTexts = computed(() => {
  const detailsValue = details.value;
  const payment = detailsValue.payment;
  const paymentText = payment.mode === 'manual'
    ? (payment.manualTerm || '付款期限和方式由双方另行书面约定。')
    : '3.1 付款方式：根据双方约定，合同签订后3个工作日内，甲方支付合同总额的〔advancePercent〕货款，即〔advanceAmount〕，剩余〔balancePercent〕的货款〔balanceAmount〕在发货前一次性付清。\n乙方收款账户信息如下：\n账户名：〔sellerName〕\n开户行：〔sellerBankName〕\n账  号：〔sellerBankAccount〕';
  const custody = detailsValue.clauses.custodySignoff || standardClauses.custodySignoff;
  const ownership = detailsValue.clauses.ownershipTransfer || standardClauses.ownershipTransfer;
  const warrantyText = detailsValue.warrantyStatus === '有' ? ' 质保〔warrantyYears〕。' : '';
  return {
    section2: `${detailsValue.clauses.quality || standardClauses.quality}${warrantyText}`,
    section3: `${paymentText}\n3.2 ${detailsValue.clauses.invoice || standardClauses.invoice}`,
    section4: `4.1 交货时间：〔deliveryDays〕。\n4.2 交货地点：〔deliveryAddress〕\n（具体地址，避免有分校或因地址不明确发错货的情况）。若甲方因其他特殊情况变更交货地点，必须在乙方发货前及时告知乙方，甲方承担实际运费差价。\n4.3 费用承担：〔feeTerms〕。\n4.4 货物保管权交接及货物的签收：\n${custody}\n4.5 货物物权交接约定：\n${ownership}`,
    section5: detailsValue.clauses.breach || standardClauses.breach,
    section6: detailsValue.clauses.dispute || standardClauses.dispute,
    section7: detailsValue.clauses.other || standardClauses.other,
  };
});
const contractHasTemplateChanges = computed(() => contractSectionDefinitions.some(section => sectionHasOverride(section.key)));
const displayedContractType = computed(() => (
  props.record?.contractType === '非标合同' ? '非标合同' : '标准合同'
));
const pdfActionAvailable = computed(() => Boolean(
  String(props.record?.contractId || props.record?.id || props.record?.opportunityId || '').trim()
));
const contractSettingLabel = computed(() => (
  contractHasTemplateChanges.value ? '模板微调合同' : '模板合同'
));

const riskItems = computed(() => {
  const risks = [];
  productLines.value.forEach((line, index) => {
    const name = line.productName || `第 ${index + 1} 项产品`;
    if (line.salePrice < line.factoryPrice) risks.push({ key: `low-${line.id}`, text: `${name}销售价低于出厂价` });
  });
  auxiliaryExpenses.value.forEach((row) => {
    if (row.payer === '我方承担') risks.push({ key: `our-fee-${row.key}`, text: `${row.name}由我方承担` });
  });
  if (details.value.payment.mode === 'manual') risks.push({ key: 'manual-payment', text: '使用手工付款条款' });
  if (hasProductLines.value && contractGrossProfit.value < 0) risks.push({ key: 'negative-margin', text: '扣除我方承担费用后合同毛利为负数' });
  if (props.record?.contractType === '非标合同') risks.push({ key: 'nonstandard', text: '合同种类为非标合同' });
  clauseDefinitions.forEach(({ key, label }) => {
    if (details.value.clauses[key] !== standardClauses[key]) risks.push({ key: `clause-${key}`, text: `${label}与标准条款不同` });
  });
  return risks;
});

const workbenchProblems = computed(() => {
  const issues = workbenchContractProblems({
    ...props.record,
    contractType: displayedContractType.value,
    contractDetails: details.value,
    auxiliaryExpenses: auxiliaryExpenses.value,
  }, props.directContractParties || Boolean(props.historicalRequestId));
  if (props.historicalRequestId) {
    if (!details.value.contractNo.trim()) issues.basic.push('有效合同编号');
    if (!details.value.attachments.length) issues.review.push('已签合同原件附件');
  }
  return issues;
});
const workbenchRequiredIssues = computed(() => Object.values(workbenchProblems.value).flat());

function hasError(key) {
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

function contractSectionHasError(sectionKey) {
  return (contractSectionValidationKeys[sectionKey] || []).some(hasError);
}

function contractSectionErrorAnchor(sectionKey) {
  return (contractSectionValidationKeys[sectionKey] || []).find(hasError)
    || contractSectionValidationKeys[sectionKey]?.[0]
    || '';
}

function emitBaseField(key, value) {
  if (!props.editing) return;
  emit('update-field', key, value);
}

async function loadContractPersonnel() {
  if (contractPersonnelLoading.value || contractPersonnel.value.length) return;
  contractPersonnelLoading.value = true;
  contractPersonnelLoadError.value = '';
  try {
    const data = await loadCrmEmployeeDirectory();
    contractPersonnel.value = Array.isArray(data?.items) ? data.items : [];
  } catch (error) {
    contractPersonnel.value = [];
    contractPersonnelLoadError.value = error?.message || '人员目录加载失败';
  } finally {
    contractPersonnelLoading.value = false;
  }
}

function chooseContractPerson(kind, userId) {
  if (!props.editing) return;
  const normalizedUserId = String(userId || '').trim();
  const option = contractPersonnelOptions.value.find(item => item.value === normalizedUserId);
  if (kind === 'owner') {
    emitBaseField('ownerUserId', normalizedUserId);
    emitBaseField('owner', option?.label || '');
    return;
  }
  emitBaseField('businessUserId', normalizedUserId);
  emitBaseField('businessUserName', option?.label || '');
}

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

function closeBuyerPicker({ restoreFocus = false } = {}) {
  buyerFocused.value = false;
  buyerSearch.value = '';
  buyerOptions.value = [];
  buyerLoading.value = false;
  buyerActiveIndex.value = -1;
  window.clearTimeout(buyerSearchTimer);
  if (restoreFocus) nextTick(() => buyerPickerTrigger.value?.focus());
}

function opportunityBuyerOptions() {
  const record = props.record || {};
  const options = [];
  const terminalId = String(record.customerId || '').trim();
  const terminalName = String(record.customerName || '').trim();
  if (terminalId && terminalName) {
    options.push(normalizeBuyerReference({
      id: terminalId,
      name: record.customerName || terminalName,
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

async function searchContractBuyers() {
  if (!buyerFocused.value) return;
  const requestId = ++buyerSearchRequest;
  const query = buyerSearch.value.trim().toLowerCase();
  const matchesQuery = (item) => {
    if (!query) return true;
    const buyer = normalizeBuyerReference(item, item?.buyerType);
    return `${buyer.name} ${buyer.owner}`.toLowerCase().includes(query);
  };
  buyerLoading.value = true;
  try {
    const [customerData, dealerRows] = await Promise.all([
      loadCustomers({ reference: 1, q: buyerSearch.value.trim(), limit: 40, includeMeta: 0 }),
      loadCrmDealers({ q: buyerSearch.value.trim(), limit: 40, lite: 1 }),
    ]);
    if (requestId !== buyerSearchRequest || !buyerFocused.value) return;
    const terminalUsers = (Array.isArray(customerData?.customers) ? customerData.customers : [])
      .filter(customer => !customer.deleted && String(customer.categoryLevel1 || '').trim() !== '经销商')
      .map(customer => normalizeBuyerReference({ ...customer, isOpportunityBuyer: false }, '终端用户'));
    const dealers = (Array.isArray(dealerRows) ? dealerRows : [])
      .filter(dealer => !dealer.deleted)
      .map(dealer => normalizeBuyerReference({ ...dealer, isOpportunityBuyer: false }, '经销商'));
    const linked = opportunityBuyerOptions().filter(matchesQuery);
    const linkedKeys = new Set(linked.map(item => `${item.buyerType}:${item.id}`));
    const seen = new Set(linkedKeys);
    const rest = [...terminalUsers, ...dealers].filter((item) => {
      if (!matchesQuery(item)) return false;
      const key = `${item.buyerType}:${item.id}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    buyerOptions.value = [...linked, ...rest];
    buyerActiveIndex.value = buyerOptions.value.length ? 0 : -1;
  } catch {
    if (requestId === buyerSearchRequest) {
      buyerOptions.value = opportunityBuyerOptions().filter(matchesQuery);
      buyerActiveIndex.value = buyerOptions.value.length ? 0 : -1;
    }
  } finally {
    if (requestId === buyerSearchRequest) buyerLoading.value = false;
  }
}

function scheduleContractBuyerSearch(delay = 180) {
  window.clearTimeout(buyerSearchTimer);
  buyerSearchTimer = window.setTimeout(searchContractBuyers, delay);
}

function openBuyerPicker() {
  if (!props.editing) return;
  buyerSearch.value = '';
  buyerFocused.value = true;
  buyerActiveIndex.value = -1;
  searchContractBuyers();
  nextTick(() => buyerSearchInput.value?.focus());
}

function handleBuyerPickerBlur() {
  // Allow the option button click to finish before closing when focus moves elsewhere.
  window.setTimeout(() => {
    if (!buyerFocused.value) return;
    const activeElement = document.activeElement;
    if (activeElement?.closest('[data-contract-buyer-picker]')) return;
    closeBuyerPicker();
  }, 0);
}

function updateBuyerSearch(value) {
  if (!props.editing) return;
  buyerSearch.value = String(value ?? '');
  buyerActiveIndex.value = -1;
  scheduleContractBuyerSearch();
}

function handleBuyerSearchKeydown(event) {
  if (!buyerFocused.value) return;
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    if (!buyerOptions.value.length) return;
    const direction = event.key === 'ArrowDown' ? 1 : -1;
    const start = buyerActiveIndex.value < 0
      ? (direction > 0 ? -1 : 0)
      : buyerActiveIndex.value;
    buyerActiveIndex.value = (start + direction + buyerOptions.value.length) % buyerOptions.value.length;
    nextTick(() => document.getElementById(buyerOptionId(buyerActiveIndex.value))?.scrollIntoView({ block: 'nearest' }));
    return;
  }
  if (event.key === 'Enter') {
    event.preventDefault();
    const option = buyerOptions.value[buyerActiveIndex.value] || buyerOptions.value[0];
    if (option) selectBuyerOption(option);
    return;
  }
  if (event.key === 'Escape') {
    event.preventDefault();
    closeBuyerPicker({ restoreFocus: true });
  }
}

function selectBuyerOption(option) {
  if (!props.editing || !option?.id || !['终端用户', '经销商'].includes(option.buyerType)) return;
  const buyer = normalizeBuyerReference(option, option.buyerType);
  if (buyer.buyerType === '终端用户') {
    if (!props.snapshotBuyer) {
      emit('select-customer', buyer);
      setBuyerType('终端用户');
    }
  } else {
    if (!props.snapshotBuyer) {
      emitBaseField('dealerCustomerId', buyer.id);
      emitBaseField('dealerCustomerName', buyer.name || '');
      emitBaseField('dealerCustomerProvince', buyer.province || '');
      emitBaseField('dealerCustomerCity', buyer.city || '');
      setBuyerType('经销商');
    }
  }
  if (props.snapshotBuyer) {
    emitDetails({
      ...details.value, buyerType: buyer.buyerType, buyerSourceId: buyer.id, buyerName: buyer.name,
      buyerBusinessInfo: normalizeBusinessInfo({ name: buyer.name }),
    });
  }
  selectedBuyerReference.value = buyer;
  loadedBuyerReferenceKey = buyerReferenceKey(buyer);
  loadBuyerBusinessInfo(buyer, buyer.buyerType);
  closeBuyerPicker({ restoreFocus: true });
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

async function loadBuyerBusinessInfo(customer, expectedBuyerType = '') {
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
  next.buyerName = reference.name;
  next.buyerBusinessInfo = businessInfoFromCustomer(source);
  emitDetails(next);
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
    const sourceName = String(props.record?.customerName || '').trim();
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
  if (!buyerBusinessInfoCanSave.value) return;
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
  if (!buyerBusinessInfoEditing.value || !businessInfoFields.some(field => field.key === key)) return;
  buyerBusinessInfoDraft.value = {
    ...normalizeBusinessInfo(buyerBusinessInfoDraft.value),
    [key]: String(value ?? ''),
  };
}

async function saveBuyerBusinessInfo() {
  if (!buyerBusinessInfoCanSave.value || buyerBusinessInfoSaving.value) return;
  const customerId = String(details.value.buyerSourceId || '').trim();
  buyerBusinessInfoSaving.value = true;
  buyerBusinessInfoError.value = '';
  try {
    const current = await loadCustomer(customerId);
    if (!current?.id) throw new Error('甲方客户不存在或已被删除');
    const info = normalizeBusinessInfo(buyerBusinessInfoDraft.value);
    const saved = await saveCustomer({
      ...current,
      id: customerId,
      isNew: false,
      businessInfoOnly: true,
      name: info.name,
      taxNumber: info.taxNumber,
      bankName: info.bankName,
      bankAccount: info.bankAccount,
      businessAddress: info.address,
      businessPhone: info.phone,
    });
    if (!saved?.id) throw new Error('甲方工商信息保存失败');
    const next = clone(details.value);
    next.buyerBusinessInfo = businessInfoFromCustomer(saved);
    if (next.buyerType !== '其他' && saved.name) next.buyerName = String(saved.name).trim();
    const currentReference = displayedBuyerReference.value;
    selectedBuyerReference.value = normalizeBuyerReference({
      ...currentReference,
      ...saved,
      owner: saved.owner || currentReference.owner,
    }, next.buyerType);
    loadedBuyerReferenceKey = buyerReferenceKey(selectedBuyerReference.value);
    emitDetails(next);
    buyerBusinessInfoEditing.value = false;
    buyerBusinessInfoDraft.value = normalizeBusinessInfo({});
  } catch (error) {
    buyerBusinessInfoError.value = error instanceof Error ? error.message : '甲方工商信息保存失败';
  } finally {
    buyerBusinessInfoSaving.value = false;
  }
}

function updateBuyerNameValue(value) {
  if (!props.editing) return;
  const next = clone(details.value);
  next.buyerName = String(value ?? '');
  if (next.buyerType === '其他') next.buyerSourceId = '';
  emitDetails(next);
}

function updatePartyBusinessInfo(party, key, value) {
  if (!props.editing || !businessInfoFields.some(field => field.key === key)) return;
  const next = clone(details.value);
  const target = party === 'seller' ? 'sellerBusinessInfo' : 'buyerBusinessInfo';
  next[target] = { ...normalizeBusinessInfo(next[target]), [key]: String(value ?? '') };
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

function updateContractAmount(value) {
  emitBaseField('ourAmount', decimalInput(value));
}

function initializeContractDefaults(record) {
  if (!props.editing) return;
  const initializeField = (key, value) => emit('update-field', key, value, true);
  const legacyModifiedStandard = ['标准合同（改）', '标准微调合同'].includes(record?.contractType);
  if (legacyModifiedStandard || !supportedContractTypes.has(record?.contractType)) {
    initializeField('contractType', '标准合同');
  }
  if (!String(record?.sellerName || record?.signingCompany || '').trim() && defaultSigningCompany.value) {
    initializeField('sellerName', defaultSigningCompany.value);
    initializeField('signingCompany', defaultSigningCompany.value);
  }
  const sourceFees = Array.isArray(record?.auxiliaryExpenses) ? record.auxiliaryExpenses : [];
  if (sourceFees.length !== auxiliaryExpenses.value.length || auxiliaryExpenses.value.some((row, index) => row.payer !== sourceFees[index]?.payer)) {
    initializeField('auxiliaryExpenses', clone(auxiliaryExpenses.value));
  }
  const sourceDetails = record?.contractDetails;
  const customerName = String(record?.customerName || '').trim();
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
    const selectedCompany = signingCompanyOptions.value.find(item => item.value === (record?.sellerName || record?.signingCompany));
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
    || !sourceDetails.clauses
    || !Object.prototype.hasOwnProperty.call(sourceDetails, 'templateMode')
    || legacyModifiedStandard
    || !String(sourceDetails.delivery?.leadTimeText || '').trim()
    || !sourceDetails.delivery?.standardLeadDays
    || (
      standardContractTypes.has(record?.contractType || '标准合同')
      && clauseDefinitions.every(({ key }) => !String(sourceDetails.clauses?.[key] || '').trim())
    )
  ) {
    emitContractDetails(details.value, true);
  }
  if (shouldEmitPartyDefaults) emitContractDetails(nextDetails, true);
  if (
    nextDetails.buyerType === '终端用户'
    && !Object.values(nextDetails.buyerBusinessInfo || {}).some(Boolean)
    && record?.customerId
  ) {
    loadBuyerBusinessInfo({
      id: record.customerId,
      name: record.customerName || '',
    }, '终端用户');
  }
}

function emitDetails(nextDetails, { syncAmount = false } = {}) {
  const previousTotal = roundMoney(details.value.productLines.reduce((sum, line) => sum + asNumber(line.salePrice) * asNumber(line.quantity), 0));
  details.value = normalizeDetails(
    nextDetails,
    props.record?.contractType || '标准合同',
    props.record?.sellerName || props.record?.signingCompany || '迈杰',
    props.record?.customerName || '',
    props.record?.customerBusinessInfo || {},
  );
  const nextTotal = productTotal.value;
  if (previousTotal !== nextTotal) {
    details.value.amountUppercase = formatChineseAmount(nextTotal);
    details.value.amountUppercaseReviewed = false;
  }
  emitContractDetails(details.value);
  if (syncAmount) emit('update-field', 'ourAmount', productTotal.value);
}

function sectionHasOverride(key, source = details.value) {
  if (!Object.prototype.hasOwnProperty.call(source?.sectionOverrides || {}, key)) return false;
  return String(source.sectionOverrides[key] ?? '') !== String(contractSectionDefaultTexts.value[key] || '');
}

function syncContractTemplateState(next) {
  contractSectionDefinitions.forEach(({ key }) => {
    if (
      Object.prototype.hasOwnProperty.call(next.sectionOverrides || {}, key)
      && String(next.sectionOverrides[key] ?? '') === String(contractSectionDefaultTexts.value[key] || '')
    ) delete next.sectionOverrides[key];
  });
  const modified = contractSectionDefinitions.some(({ key }) => sectionHasOverride(key, next));
  next.templateMode = modified ? 'modified' : 'template';
}

function sectionText(section) {
  const text = sectionHasOverride(section.key)
    ? String(details.value.sectionOverrides[section.key] ?? '')
    : String(contractSectionDefaultTexts.value[section.key] || '');
  return Object.entries(contractSectionFieldValues.value).reduce((result, [key, value]) => (
    result
      .replaceAll(`〔${key}〕`, String(value ?? ''))
      .replaceAll(`{{${key}}}`, String(value ?? ''))
  ), text);
}

function updateSectionText(key, value) {
  if (!props.editing) return;
  const next = clone(details.value);
  next.sectionOverrides = { ...(next.sectionOverrides || {}), [key]: String(value ?? '') };
  syncContractTemplateState(next);
  emitDetails(next);
}

function applySectionReset(key) {
  const next = clone(details.value);
  delete next.sectionOverrides[key];
  syncContractTemplateState(next);
  emitDetails(next);
}

function applyAllSectionReset() {
  if (!props.editing || !Object.keys(details.value.sectionOverrides || {}).length) return;
  const next = clone(details.value);
  next.sectionOverrides = {};
  syncContractTemplateState(next);
  emitDetails(next);
}

function resetSectionText(key) {
  if (!props.editing || !sectionHasOverride(key)) return;
  pendingResetAction.value = { type: 'section', key };
  resetConfirmOpen.value = true;
}

function resetAllSectionText() {
  if (!props.editing || !Object.keys(details.value.sectionOverrides || {}).length) return;
  pendingResetAction.value = { type: 'all' };
  resetConfirmOpen.value = true;
}

function cancelResetConfirm() {
  resetConfirmOpen.value = false;
  pendingResetAction.value = null;
}

function confirmResetAction() {
  const action = pendingResetAction.value;
  cancelResetConfirm();
  if (!action) return;
  if (action.type === 'all') {
    applyAllSectionReset();
  } else if (action.type === 'section') {
    applySectionReset(action.key);
  }
}

function restoreContractTemplate() {
  if (!props.editing || !contractHasTemplateChanges.value) return;
  resetAllSectionText();
}

function updateAmountUppercase(value) {
  if (!props.editing) return;
  const next = clone(details.value);
  next.amountUppercase = String(value ?? '');
  next.amountUppercaseReviewed = false;
  emitDetails(next);
}

function reviewAmountUppercase() {
  if (!props.editing) return;
  const next = clone(details.value);
  next.amountUppercaseReviewed = true;
  emitDetails(next);
}

function updateDetailSection(section, key, value, options = {}) {
  if (!props.editing) return;
  const next = clone(details.value);
  next[section][key] = value;
  if (section === 'payment') syncPayment(next);
  emitDetails(next, options);
}

function updateDeliveryLeadDays(value) {
  if (!props.editing) return;
  const next = clone(details.value);
  const parsedValue = optionalNumber(value);
  if (parsedValue === '') {
    next.delivery.standardLeadDays = '';
    next.delivery.leadTimeText = '';
    emitDetails(next);
    return;
  }
  const days = Math.max(1, Math.round(parsedValue));
  next.delivery.standardLeadDays = days;
  next.delivery.leadTimeText = `预付款到账后${days}天左右。`;
  emitDetails(next);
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
  if (!props.editing) return;
  const next = clone(details.value);
  next.contractNo = String(value ?? '');
  emitDetails(next);
}

function updateWarrantyYears(value) {
  if (!props.editing) return;
  const next = clone(details.value);
  const years = optionalNumber(value);
  next.warrantyYears = years === '' ? '' : Math.min(100, Math.round(years));
  emitDetails(next);
}

function updateWarrantyStatus(value) {
  if (!props.editing || !warrantyStatusOptions.includes(value)) return;
  const next = clone(details.value);
  next.warrantyStatus = value;
  if (value === '无') next.warrantyYears = '';
  emitDetails(next);
}

function contractPdfPayload() {
  return {
    name: props.record?.name || '',
    customerName: props.record?.customerName || '',
    dealerCustomerName: props.record?.dealerCustomerName || '',
    ourAmount: props.record?.ourAmount ?? '',
    totalAmount: props.record?.totalAmount ?? '',
    contractSigningDate: props.record?.contractSigningDate || '',
    contractType: props.record?.contractType || '',
    signingCompany: props.record?.sellerName || props.record?.signingCompany || '',
    sellerName: props.record?.sellerName || props.record?.signingCompany || '',
    auxiliaryExpenses: clone(auxiliaryExpenses.value),
    contractDetails: detailsPayload(details.value),
  };
}

async function generateContractPdf() {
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
  if (!pdfActionAvailable.value || pdfPreviewLoading.value || pdfExportLoading.value) return;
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

async function exportContractPdf() {
  if (!pdfActionAvailable.value || pdfPreviewLoading.value || pdfExportLoading.value) return;
  pdfExportLoading.value = true;
  pdfPreviewError.value = '';
  try {
    const result = await generateContractPdf();
    if (!result.previewUrl) throw new Error('合同PDF导出地址为空');
    downloadPdfUrl(result.previewUrl, result.filename);
  } catch (error) {
    pdfPreviewError.value = error?.message || '合同PDF导出失败';
  } finally {
    pdfExportLoading.value = false;
  }
}

function closePdfPreview() {
  pdfPreviewOpen.value = false;
  pdfPreviewUrl.value = '';
}

function downloadPdfPreview() {
  downloadPdfUrl(pdfPreviewUrl.value, pdfPreviewFilename.value);
}

defineExpose({ openContractEditor, openPdfPreview, setWorkspaceTab, isUploading: () => attachmentUploading.value });

function syncPayment(target) {
  const total = target.productLines.reduce((sum, line) => sum + asNumber(line.salePrice) * asNumber(line.quantity), 0);
  const percent = Math.min(100, Math.max(0, asNumber(target.payment.advancePercent, 30)));
  target.payment.advancePercent = percent;
  target.payment.advanceAmount = roundMoney(total * percent / 100);
  target.payment.beforeShipmentAmount = roundMoney(total * (100 - percent) / 100);
}

function openContractEditor() {
  if (displayedContractType.value !== '标准合同') return;
  if (!props.editing) {
    emit('request-edit-contract');
    return;
  }
  contractEditorOpen.value = true;
}

function closeContractEditor() {
  contractEditorOpen.value = false;
  cancelResetConfirm();
}

function chooseContractType(value) {
  if (!props.editing || !contractTypeOptions.includes(value) || value === displayedContractType.value) return;
  emit('update-field', 'contractType', value);
  if (props.workbenchContract) {
    const next = clone(details.value);
    for (const { key } of clauseDefinitions) {
      if (value === '非标合同' && next.clauses[key] === standardClauses[key]) next.clauses[key] = '';
      if (value === '标准合同' && !next.clauses[key].trim()) next.clauses[key] = standardClauses[key];
    }
    emitContractDetails(next);
  }
  if (value !== '标准合同') closeContractEditor();
}

function chooseSigningCompany(value) {
  if (!props.editing || !signingCompanyValues.value.includes(value)) return;
  const next = clone(details.value);
  const profile = signingCompanyProfile(value);
  if (profile && !props.creating) {
    const currentText = String(next.delivery.leadTimeText || '').trim();
    next.delivery.standardLeadDays = profile.standardLeadDays;
    if (!currentText || knownDeliveryTexts.has(currentText)) next.delivery.leadTimeText = profile.leadTimeText;
  }
  const selectedCompany = signingCompanyOptions.value.find(item => item.value === value || item.legacyValue === value);
  next.sellerBusinessInfo = normalizeBusinessInfo(selectedCompany || {});
  emit('update-field', 'sellerName', value);
  emit('update-field', 'signingCompany', value);
  details.value = normalizeDetails(
    next,
    props.record?.contractType || '标准合同',
    value,
    props.record?.customerName || '',
    props.record?.customerBusinessInfo || {},
  );
  emitContractDetails(details.value);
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
      options.push({
        value: companyName,
        label: companyName,
        legacyValue: category,
        name: companyName,
        taxNumber: item.taxNumber || '',
        bankName: item.bankName || '',
        bankAccount: item.bankAccount || '',
        address: item.address || '',
        phone: item.phone || '',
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
    const validPayers = props.workbenchContract ? workbenchPayerOptions : payerOptions;
    const normalized = field === 'payer'
      ? (row.payer !== value && validPayers.includes(value) ? value : '')
      : field === 'budget' ? decimalInput(value) : field === 'estimate' ? clone(value) : String(value ?? '');
    return { ...row, [field]: normalized };
  });
  auxiliaryExpenses.value = next;
  emit('update-field', 'auxiliaryExpenses', clone(next));
}

function updateProductLine(index, field, value) {
  if (!props.editing) return;
  const next = clone(details.value);
  const line = next.productLines[index];
  if (!line) return;
  if (referenceFields.value && field === 'factoryPrice' && value === '') {
    line.factoryPrice = '';
  } else if (['factoryPrice', 'salePrice', 'quantity', 'taxRate'].includes(field)) {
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
  if (!props.editing || (!referenceFields.value && details.value.productLines.length <= 1)) return;
  const next = clone(details.value);
  next.productLines.splice(index, 1);
  syncPayment(next);
  emitDetails(next, { syncAmount: true });
}

function addHistoricalProductLine() {
  if (!props.editing || !referenceFields.value || details.value.productLines.length >= 100) return;
  const next = clone(details.value);
  next.productLines.push(normalizeProductLine({ quantity: 1 }, next.productLines.length));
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
  return Array.isArray(record?.contractDetails?.productLines) && record.contractDetails.productLines.length > 0;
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
  const productCode = row?.kingdeeCode ?? row?.productKey;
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
    productCode,
    specModel,
    brandModel,
    description: row?.remark || row?.description,
    unit: unit || '套',
    factoryPrice,
    salePrice: salespersonPrice === '' ? Math.max(0, asNumber(factoryPrice)) : salespersonPrice,
    quantity,
    taxRate: row?.taxRate ?? row?.tax_rate ?? 13,
    productType: '标准产品',
    volume: row?.volume,
    weight: row?.weight,
    transportKmPrice: row?.transportKmPrice,
    unloadUnitPrice: row?.unloadUnitPrice,
    stairsUnitPrice: row?.stairsUnitPrice,
    installUnitPrice: row?.installUnitPrice,
    debugUnitPrice: row?.debugUnitPrice,
    standardLeadDays: row?.standardLeadDays,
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
  emitDetails(clone(details.value), { syncAmount: true });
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
    next.amountUppercaseReviewed = false;
    syncPayment(next);
    details.value = normalizeDetails(
      next,
      props.record?.contractType || '标准合同',
      props.record?.sellerName || props.record?.signingCompany || '迈杰',
      props.record?.customerName || '',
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
      productCode: item.kingdeeCode,
      specModel: item.model,
      brandModel: item.brand,
      description: item.description,
      unit: item.quantityUnit || '套',
      factoryPrice,
      salePrice: salespersonPrice === '' ? factoryPrice : salespersonPrice,
      quantity,
      taxRate: 13,
      productType: '标准产品',
      volume: item.volume,
      weight: item.weight,
      transportKmPrice: item.transportKmPrice,
      unloadUnitPrice: item.unloadUnitPrice,
      stairsUnitPrice: item.stairsUnitPrice,
      installUnitPrice: item.installUnitPrice,
      debugUnitPrice: item.debugUnitPrice,
      standardLeadDays: item.standardLeadDays,
    }, next.productLines.length));
  });
  syncPayment(next);
  emitDetails(next, { syncAmount: true });
  closeProductSearch();
}

function openFeeCalculator(row) {
  if (!props.editing) return;
  const estimate = row.estimate && typeof row.estimate === 'object' ? row.estimate : {};
  const unitField = feeUnitField(row.key);
  const catalogUnitPrice = productLines.value.find(line => optionalNumber(line[unitField]) !== '')?.[unitField] ?? '';
  const estimateUnitPrice = estimate.unitPrice ?? estimate.kmPrice;
  const sharedUnitPrice = estimateUnitPrice !== '' && estimateUnitPrice !== null && estimateUnitPrice !== undefined
    ? estimateUnitPrice
    : catalogUnitPrice !== ''
      ? catalogUnitPrice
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
      productCode: line.productCode,
      unit: line.unit,
      quantity: line.quantity,
      volume: previousLines[line.id]?.volume ?? line.volume,
      weight: previousLines[line.id]?.weight ?? line.weight,
      serviceUnitPrice: previousLines[line.id]?.serviceUnitPrice !== ''
        && previousLines[line.id]?.serviceUnitPrice !== null
        && previousLines[line.id]?.serviceUnitPrice !== undefined
        ? previousLines[line.id].serviceUnitPrice
        : optionalNumber(row.key === 'installation' ? line.installUnitPrice : line.debugUnitPrice) !== ''
          ? (row.key === 'installation' ? line.installUnitPrice : line.debugUnitPrice)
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
  const nextDetails = clone(details.value);
  const unitField = feeUnitField(draft.key);
  const estimateLines = {};
  draft.lines.forEach((draftLine) => {
    const line = nextDetails.productLines.find(item => item.id === draftLine.id);
    if (!line) return;
    if (draft.key === 'transport') {
      line.volume = optionalNumber(draftLine.volume);
      line.weight = optionalNumber(draftLine.weight);
    } else if (draft.key === 'unloading' || draft.key === 'upstairs') {
      line.volume = optionalNumber(draftLine.volume);
    } else if (draft.key === 'installation') {
      line.installUnitPrice = optionalNumber(draftLine.serviceUnitPrice);
    } else if (draft.key === 'onsiteDebug') {
      line.debugUnitPrice = optionalNumber(draftLine.serviceUnitPrice);
    }
    if (unitField && !['installUnitPrice', 'debugUnitPrice'].includes(unitField)) {
      line[unitField] = optionalNumber(draft.unitPrice);
    }
    estimateLines[draftLine.id] = {
      volume: optionalNumber(draftLine.volume),
      weight: optionalNumber(draftLine.weight),
      serviceUnitPrice: optionalNumber(draftLine.serviceUnitPrice),
      quantity: asNumber(draftLine.quantity),
    };
  });
  emitDetails(nextDetails);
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

function feeUnitField(key) {
  return {
    transport: 'transportKmPrice',
    unloading: 'unloadUnitPrice',
    upstairs: 'stairsUnitPrice',
    installation: 'installUnitPrice',
    onsiteDebug: 'debugUnitPrice',
  }[key] || '';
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

const localUploadFiles = new Map();

function rememberUploadedFiles(uploaded, files) {
  if (referenceFields.value) {
    uploaded.forEach((attachment, index) => localUploadFiles.set(attachment.id, files[index]));
  }
}

function uploadOpportunityId() {
  const id = props.workbenchContract ? sourceOpportunityId(props.record) : String(props.record?.id || '');
  return id.startsWith('new-') ? '' : id;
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
    ...(item.historicalUploadReceipt ? { historicalUploadReceipt: String(item.historicalUploadReceipt) } : {}),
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
  if (!attachmentCanEdit.value || attachmentUploading.value) return;
  attachmentInput.value?.click();
}

async function uploadContractAttachments(event) {
  const input = event?.target;
  const files = Array.from(input?.files || []);
  if (input) input.value = '';
  if (!attachmentCanEdit.value || !files.length) return;
  const oversized = files.find(file => file.size > 10 * 1024 * 1024);
  if (oversized) {
    attachmentError.value = `${oversized.name} 超过 10 MB，未上传`;
    return;
  }
  attachmentUploading.value = true;
  attachmentError.value = '';
  try {
    const uploaded = await uploadOpportunityContractAttachments(files, { opportunityId: uploadOpportunityId(), historicalRequestId: props.historicalRequestId });
    rememberUploadedFiles(uploaded, files);
    const merged = normalizeContractAttachments([...contractAttachments.value, ...uploaded]);
    if (props.historicalRequestId) updateContractDetailAttachments(merged);
    else emit('update-field', 'contractAttachment', merged);
  } catch (error) {
    attachmentError.value = error?.message || '签章合同上传失败';
  } finally {
    attachmentUploading.value = false;
  }
}

function removeContractAttachment(attachment) {
  if (!props.editing) return;
  const remaining = contractAttachments.value.filter(item => item.id !== attachment.id);
  if (props.historicalRequestId) updateContractDetailAttachments(remaining);
  else emit('update-field', 'contractAttachment', remaining);
}

function updateContractDetailAttachments(items) {
  if (!attachmentCanEdit.value) return;
  const next = clone(details.value);
  next.attachments = normalizeContractAttachments(items);
  if (referenceFields.value) {
    const retainedIds = new Set(next.attachments.map(attachment => attachment.id));
    localUploadFiles.forEach((file, attachmentId) => {
      if (!retainedIds.has(attachmentId)) localUploadFiles.delete(attachmentId);
    });
    emit('update-field', 'contractAttachment', clone(next.attachments));
  }
  if (props.editing) emitDetails(next);
  else emit('update-contract-attachments', clone(next.attachments));
}

function removeContractDetailAttachment(attachment) {
  updateContractDetailAttachments(contractDetailAttachments.value.filter(item => item.id !== attachment.id));
}

function requestRemoveContractDetailAttachment(attachment, event) {
  if (!attachmentCanEdit.value || !attachment?.id || attachmentDeleteTarget.value) return;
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
  removeContractDetailAttachment(attachment);
  nextTick(() => attachmentPickerButton.value?.focus({ preventScroll: true }));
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
  if (!attachmentCanEdit.value || !files.length || attachmentUploading.value) return;
  const oversized = files.find(file => file.size > 10 * 1024 * 1024);
  if (oversized) {
    attachmentError.value = `${oversized.name} 超过 10 MB，未上传`;
    return;
  }
  attachmentUploading.value = true;
  attachmentError.value = '';
  try {
    const uploaded = await uploadOpportunityContractAttachments(files, { opportunityId: uploadOpportunityId(), historicalRequestId: props.historicalRequestId });
    rememberUploadedFiles(uploaded, files);
    updateContractDetailAttachments([...contractDetailAttachments.value, ...uploaded]);
  } catch (error) {
    attachmentError.value = error?.message || '合同附件上传失败';
  } finally {
    attachmentUploading.value = false;
  }
}

function handleAttachmentDragOver(event) {
  if (!attachmentCanEdit.value || attachmentUploading.value) return;
  event.preventDefault();
  attachmentDragging.value = true;
}

function handleAttachmentDragLeave(event) {
  if (event.currentTarget && event.relatedTarget && event.currentTarget.contains(event.relatedTarget)) return;
  attachmentDragging.value = false;
}

function handleAttachmentDrop(event) {
  if (!attachmentCanEdit.value || attachmentUploading.value) return;
  event.preventDefault();
  attachmentDragging.value = false;
  uploadContractDetailAttachments(event.dataTransfer?.files || []);
}

async function downloadContractAttachment(attachment) {
  const opportunityId = uploadOpportunityId();
  const { historicalRequestId } = props;
  const contractId = props.workbenchContract ? props.record?.contractId : '';
  const localFile = localUploadFiles.get(attachment?.id);
  if (!attachment?.id || (!historicalRequestId && !contractId && !localFile && !opportunityId)) {
    attachmentError.value = '请先保存记录后再下载附件';
    return;
  }
  attachmentError.value = '';
  try {
    let data;
    if (localFile) data = { blob: localFile, filename: attachment.name };
    else if (historicalRequestId) data = await downloadHistoricalContractAttachment(historicalRequestId, attachment.id);
    else if (contractId) {
      try {
        data = await downloadWorkbenchContractAttachment(contractId, attachment.id);
      } catch (cause) {
        if (cause?.status !== 404 || !opportunityId) throw cause;
        data = await downloadOpportunityContractAttachment(opportunityId, attachment.id);
      }
    }
    else data = await downloadOpportunityContractAttachment(opportunityId, attachment.id);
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
  window.clearTimeout(searchTimer);
  window.clearTimeout(customerSearchTimer);
  window.clearTimeout(dealerSearchTimer);
  window.clearTimeout(buyerSearchTimer);
  productSearchRequest += 1;
  productImportRequest += 1;
  buyerBusinessInfoRequest += 1;
  buyerSearchRequest += 1;
  buyerReferenceRequest += 1;
});

onMounted(loadSigningCompanyOptions);

watch(
  () => props.editing,
  (editing) => {
    if (editing) loadContractPersonnel();
  },
  { immediate: true },
);

watch(
  () => details.value.delivery.address,
  () => nextTick(resizeDeliveryLocationInput),
  { immediate: true },
);
</script>

<template>
  <div v-if="documentMode" class="contract-document-shell -mx-1 bg-slate-100 p-2 sm:-mx-2 sm:p-4">
    <article class="contract-document-page mx-auto max-w-[1000px] border border-slate-200 bg-white px-4 py-6 shadow-sm sm:px-8 sm:py-8 lg:px-12">
      <header class="border-b border-slate-200 pb-5 text-center">
        <p class="text-xl font-semibold tracking-wide text-slate-900 sm:text-2xl">{{ signingCompanyDisplayName }}</p>
        <h2 class="mt-2 text-2xl font-semibold tracking-[0.18em] text-slate-900 sm:text-3xl">销售合同</h2>
      </header>

      <section class="contract-document-block border-b border-slate-200 py-5">
        <div class="grid grid-cols-1 gap-x-8 gap-y-3 sm:grid-cols-2">
          <label class="contract-document-field sm:col-span-2"><span>项目名称</span><input :value="record.name" class="contract-document-input font-semibold" placeholder="请输入项目名称" @input="emitBaseField('name', $event.target.value)" /></label>
          <label class="contract-document-field"><span>甲方（买方）</span><div class="contract-document-value">{{ details.buyerName || record.customerName || '-' }}</div></label>
          <label class="contract-document-field"><span>签订日期</span><input :value="record.contractSigningDate" type="date" class="contract-document-input" @input="emitBaseField('contractSigningDate', $event.target.value)" /></label>
          <label class="contract-document-field"><span>乙方（卖方）</span><div class="contract-document-value">{{ signingCompanyDisplayName || '-' }}</div></label>
          <label class="contract-document-field"><span>合同编号</span><input :value="details.contractNo" class="contract-document-input font-mono" @input="updateContractNo($event.target.value)" /></label>
          <label class="contract-document-field"><span>终端用户</span><input :value="record.customerName" class="contract-document-input" placeholder="请输入终端用户" @input="emitBaseField('customerName', $event.target.value)" /></label>
          <label class="contract-document-field"><span>经销商用户</span><input :value="record.dealerCustomerName" class="contract-document-input" placeholder="请输入经销商用户" @input="emitBaseField('dealerCustomerName', $event.target.value)" /></label>
        </div>
      </section>

      <p class="py-5 text-sm leading-7 text-slate-800">供需双方本着平等互利、诚实信用的原则，经友好协商，就下述产品买卖事宜达成一致，订立本合同。</p>

      <section class="contract-document-block">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-base font-semibold text-slate-900">第一条 产品内容及金额：</h3>
          <button v-if="editing" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:bg-blue-100" :disabled="productImportLoading" @click="openProductSearch"><Plus class="h-3.5 w-3.5" />新增产品</button>
        </div>
        <p v-if="productImportError" class="mb-2 text-xs font-medium text-red-500">{{ productImportError }}</p>
        <div class="overflow-x-auto border border-slate-700">
          <table class="w-full min-w-[960px] border-collapse text-xs text-slate-800">
            <thead class="bg-slate-50 text-center font-semibold">
              <tr>
                <th class="border border-slate-700 px-2 py-3">产品名称</th>
                <th class="border border-slate-700 px-2 py-3">规格型号</th>
                <th class="w-16 border border-slate-700 px-2 py-3">单位</th>
                <th class="w-16 border border-slate-700 px-2 py-3">数量</th>
                <th class="w-28 border border-slate-700 px-2 py-3">含税单价<br />（元）</th>
                <th class="w-20 border border-slate-700 px-2 py-3">税率<br />（%）</th>
                <th class="w-28 border border-slate-700 px-2 py-3">金额<br />（元）</th>
                <th class="border border-slate-700 px-2 py-3">品牌型号</th>
                <th class="border border-slate-700 px-2 py-3">备注<br />（定制要求等）</th>
                <th v-if="editing" class="w-12 border border-slate-700 px-1 py-3">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(line, index) in productLines" :key="line.id">
                <td class="border border-slate-700 p-1"><input :value="line.productName" class="contract-document-cell-input" @input="updateProductLine(index, 'productName', $event.target.value)" /></td>
                <td class="border border-slate-700 p-1"><input :value="line.specModel" class="contract-document-cell-input" @input="updateProductLine(index, 'specModel', $event.target.value)" /></td>
                <td class="border border-slate-700 p-1"><input :value="line.unit" class="contract-document-cell-input text-center" @input="updateProductLine(index, 'unit', $event.target.value)" /></td>
                <td class="border border-slate-700 p-1"><input :value="line.quantity" type="number" min="1" step="1" class="contract-document-cell-input text-right font-mono" @input="updateProductLine(index, 'quantity', $event.target.value)" /></td>
                <td class="border border-slate-700 p-1"><input :value="line.salePrice" type="number" min="0" step="0.01" class="contract-document-cell-input text-right font-mono" @input="updateProductLine(index, 'salePrice', $event.target.value)" /></td>
                <td class="border border-slate-700 p-1"><input :value="line.taxRate" type="number" min="0" max="100" step="1" class="contract-document-cell-input text-right font-mono" @input="updateProductLine(index, 'taxRate', $event.target.value)" /></td>
                <td class="border border-slate-700 px-2 py-2 text-right font-mono font-semibold">{{ formatMoney(lineAmount(line)) }}</td>
                <td class="border border-slate-700 p-1"><input :value="line.brandModel" class="contract-document-cell-input" @input="updateProductLine(index, 'brandModel', $event.target.value)" /></td>
                <td class="border border-slate-700 p-1"><input :value="line.remark" class="contract-document-cell-input" placeholder="填写备注" @input="updateProductLine(index, 'remark', $event.target.value)" /></td>
                <td v-if="editing" class="border border-slate-700 p-1 text-center"><button type="button" class="inline-flex h-7 w-7 items-center justify-center rounded text-slate-400 hover:bg-red-50 hover:text-red-600 disabled:text-slate-200" title="删除产品" :disabled="productLines.length <= 1" @click="removeProductLine(index)"><Trash2 class="h-3.5 w-3.5" /></button></td>
              </tr>
              <tr v-if="!productLines.length"><td :colspan="editing ? 10 : 9" class="border border-slate-700 px-3 py-8 text-center text-slate-400">暂无产品明细，请点击右上角新增产品</td></tr>
            </tbody>
          </table>
        </div>
        <div class="grid grid-cols-1 border-x border-b border-slate-700 text-sm sm:grid-cols-2">
          <div class="flex items-center gap-2 border-b border-slate-700 px-3 py-3 sm:border-b-0 sm:border-r"><span class="shrink-0 font-semibold">总金额（大写）：</span><input :value="details.amountUppercase" class="contract-document-input min-w-0 flex-1 text-right" @input="updateAmountUppercase($event.target.value)" /><button v-if="editing" type="button" class="shrink-0 rounded border px-2 py-1 text-xs font-semibold" :class="details.amountUppercaseReviewed ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-blue-200 bg-blue-50 text-blue-700'" :disabled="details.amountUppercaseReviewed" @click="reviewAmountUppercase">{{ details.amountUppercaseReviewed ? '已审核' : '审核' }}</button></div>
          <div class="flex items-center justify-between gap-2 px-3 py-3"><span class="shrink-0 font-semibold">总金额（￥）：</span><span class="font-mono font-bold text-blue-700">{{ formatMoney(productTotal) }}</span></div>
        </div>
      </section>

      <section class="contract-document-block border-b border-slate-200 py-6">
        <h3 class="mb-4 text-base font-semibold text-slate-900">合同信息</h3>
        <div class="grid grid-cols-1 gap-x-8 gap-y-4 sm:grid-cols-2">
          <div class="contract-document-field">
            <span>合同种类</span>
            <div class="flex min-h-[30px] flex-wrap items-center gap-2 border-b border-slate-200 px-1 py-1">
              <template v-if="editing">
                <button v-for="option in contractTypeOptions" :key="option" type="button" class="rounded-full border px-3 py-1 text-xs font-semibold transition-colors" :class="displayedContractType === option ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-slate-50 text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'" @click="chooseContractType(option)">{{ option }}</button>
              </template>
              <strong v-else class="text-sm text-slate-800">{{ displayedContractType }}</strong>
            </div>
          </div>
          <div v-if="displayedContractType === '标准合同'" class="contract-document-field">
            <span>合同设置</span>
            <div class="flex min-h-[30px] flex-wrap items-center gap-2 border-b border-slate-200 px-1 py-1">
              <strong class="text-sm" :class="contractHasTemplateChanges ? 'text-amber-700' : 'text-blue-700'">{{ contractSettingLabel }}</strong>
              <div class="ml-auto flex items-center gap-2">
                <button v-if="editing && contractHasTemplateChanges" type="button" class="rounded border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" title="恢复第二条至第七条的默认合同内容" @click="restoreContractTemplate">恢复模板</button>
                <button v-if="editing" type="button" class="rounded border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700 hover:bg-blue-100" @click="openContractEditor">修改合同</button>
              </div>
            </div>
          </div>
          <div class="contract-document-field"><span>乙方（卖方）</span><CrmSearchableSelect v-if="editing" :model-value="record.sellerName || record.signingCompany || ''" :options="signingCompanyOptions" :disabled="signingCompanyLoading" :clearable="false" placeholder="请选择我司主体" search-placeholder="搜索我司主体" empty-text="无匹配我司主体" aria-label="乙方（卖方）" @change="chooseSigningCompany" /><div v-else class="contract-document-value">{{ signingCompanyLoading ? '加载中...' : signingCompanyDisplayName || '-' }}</div></div>
          <div class="contract-document-field"><span>质保情况</span><div v-if="editing" class="flex flex-wrap gap-2"><button v-for="option in warrantyStatusOptions" :key="`document-warranty-${option}`" type="button" class="rounded-full border px-3 py-1.5 text-xs font-semibold" :class="details.warrantyStatus === option ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-slate-50 text-slate-600'" @click="updateWarrantyStatus(option)">{{ option }}</button></div><div v-else class="contract-document-value">{{ details.warrantyStatus || '-' }}</div></div>
          <label class="contract-document-field"><span>质保年限</span><div v-if="details.warrantyStatus === '有'" class="flex items-center gap-2"><input :value="details.warrantyYears" type="number" min="0" max="100" step="1" class="contract-document-input text-right font-mono" @input="updateWarrantyYears($event.target.value)" /><span class="shrink-0 text-sm text-slate-500">年</span></div><div v-else class="contract-document-value text-slate-400">无需填写</div></label>
          <div class="contract-document-field"><span>付款方式</span><div v-if="editing" class="flex flex-wrap gap-2"><button type="button" class="rounded-full border px-3 py-1.5 text-xs font-semibold" :class="details.payment.mode === 'standard' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-slate-50 text-slate-600'" @click="updateDetailSection('payment', 'mode', 'standard')">标准付款</button><button type="button" class="rounded-full border px-3 py-1.5 text-xs font-semibold" :class="details.payment.mode === 'manual' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-200 bg-slate-50 text-slate-600'" @click="updateDetailSection('payment', 'mode', 'manual')">手工条款</button></div><div v-else class="contract-document-value">{{ details.payment.mode === 'manual' ? '手工条款' : '标准付款' }}</div></div>
          <label v-if="details.payment.mode === 'standard'" class="contract-document-field"><span>预付款比例</span><div class="flex items-center gap-2"><input :value="details.payment.advancePercent" type="number" min="0" max="100" step="1" class="contract-document-input text-right font-mono" @input="updateDetailSection('payment', 'advancePercent', $event.target.value)" /><span class="text-sm text-slate-500">%</span><span class="text-xs text-slate-500">{{ formatMoney(displayedAdvanceAmount) }}</span></div></label>
          <label v-else class="contract-document-field sm:col-span-2"><span>付款条款</span><textarea :value="details.payment.manualTerm" rows="2" class="contract-document-textarea" @input="updateDetailSection('payment', 'manualTerm', $event.target.value)" /></label>
          <label class="contract-document-field"><span>交货时间（预付款到账后开始计算）</span><div class="flex items-center gap-2"><input :value="details.delivery.standardLeadDays" type="number" min="1" step="1" class="contract-document-input text-right font-mono" @input="updateDeliveryLeadDays($event.target.value)" /><span class="shrink-0 text-sm text-slate-500">天左右</span></div></label>
          <label class="contract-document-field"><span>交货地点</span><textarea :value="details.delivery.address" rows="1" class="contract-document-textarea" placeholder="请输入实际收货地点" @input="updateDeliveryLocation($event.target.value)" /></label>
        </div>
      </section>

      <section class="contract-document-block border-b border-slate-200 py-6">
        <h3 class="mb-4 text-base font-semibold text-slate-900">辅助费用信息</h3>
        <div class="overflow-x-auto border border-slate-300">
          <table class="w-full min-w-[700px] border-collapse text-xs">
            <thead class="bg-slate-50 text-center font-semibold"><tr><th class="border border-slate-300 px-2 py-2">费用项目</th><th class="border border-slate-300 px-2 py-2">承担方</th><th class="border border-slate-300 px-2 py-2">费用预算</th><th class="border border-slate-300 px-2 py-2">说明</th></tr></thead>
            <tbody>
              <tr v-for="row in auxiliaryExpenses" :key="row.key"><td class="border border-slate-300 px-2 py-2 text-center font-semibold">{{ row.name }}</td><td class="border border-slate-300 px-2 py-2"><div class="flex flex-wrap justify-center gap-1"><button v-for="option in payerOptions" :key="option" type="button" class="rounded border px-2 py-1 text-[11px]" :class="row.payer === option ? 'border-blue-500 bg-blue-50 text-blue-700' : 'border-slate-200 text-slate-500'" @click="updateFee(row.key, 'payer', option)">{{ option }}</button></div></td><td class="border border-slate-300 p-1"><input :value="row.budget" class="contract-document-cell-input text-right font-mono" @input="updateFee(row.key, 'budget', $event.target.value)" /></td><td class="border border-slate-300 p-1"><textarea :value="row.note" rows="1" class="contract-document-textarea" @input="updateFee(row.key, 'note', $event.target.value)" /></td></tr>
            </tbody>
          </table>
        </div>
      </section>

    </article>
  </div>

  <div v-show="!documentMode" :class="workbenchContract ? 'space-y-2' : 'space-y-5'">
    <CrmContractStageBar v-if="showContractStage" :stage="record.contractWorkflowStage || '合同'" />
    <div
      v-if="!hideWorkspaceTabs && !workbenchContract"
      class="sales-order-detail-secondary-tabs border-b border-gray-200 bg-white"
      data-ai-component="sales-order-detail-secondary-tabs"
    >
      <div class="flex items-end gap-6" role="tablist" aria-label="合同信息页签" aria-orientation="horizontal">
        <button
          :id="contractWorkspaceTabId('basic')"
          type="button"
          role="tab"
          :aria-controls="contractWorkspacePanelId('basic')"
          :aria-selected="contractWorkspaceTab === 'basic'"
          :tabindex="contractWorkspaceTab === 'basic' ? 0 : -1"
          data-ai-contract-workspace-tab="basic"
          class="relative h-10 px-1 text-sm font-semibold transition-colors after:absolute after:inset-x-0 after:bottom-[-1px] after:h-0.5 after:rounded-full after:transition-colors"
          :class="contractWorkspaceTab === 'basic' ? 'text-blue-600 after:bg-blue-600' : 'text-gray-500 after:bg-transparent hover:text-gray-800'"
          @click="setWorkspaceTab('basic')"
          @keydown="handleWorkspaceTabKeydown($event, 'basic')"
        >基础信息</button>
        <button
          :id="contractWorkspaceTabId('signing')"
          type="button"
          role="tab"
          :aria-controls="contractWorkspacePanelId('signing')"
          :aria-selected="contractWorkspaceTab === 'signing'"
          :tabindex="contractWorkspaceTab === 'signing' ? 0 : -1"
          data-ai-contract-workspace-tab="attachments"
          class="relative h-10 px-1 text-sm font-semibold transition-colors after:absolute after:inset-x-0 after:bottom-[-1px] after:h-0.5 after:rounded-full after:transition-colors"
          :class="contractWorkspaceTab === 'signing' ? 'text-blue-600 after:bg-blue-600' : 'text-gray-500 after:bg-transparent hover:text-gray-800'"
          @click="setWorkspaceTab('signing')"
          @keydown="handleWorkspaceTabKeydown($event, 'signing')"
        >合同附件</button>
      </div>
    </div>

    <div
      :id="contractWorkspacePanelId('basic')"
      v-show="workbenchContract || contractWorkspaceTab === 'basic'"
      :class="workbenchContract ? 'space-y-2' : 'space-y-5'"
      :role="workbenchContract ? undefined : 'tabpanel'"
      :aria-labelledby="workbenchContract ? undefined : contractWorkspaceTabId('basic')"
      data-ai-contract-workspace-panel="basic"
      :tabindex="workbenchContract ? undefined : 0"
    >
    <details v-if="referenceFields" open class="rounded-lg border border-gray-200 bg-white px-4 py-3" :data-contract-stage="workbenchContract ? 'type' : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="1" title="合同类型和签约单位信息" description="选择标准合同或非标合同，确认签约单位。" :issues="workbenchProblems.type" />
      <summary v-else class="cursor-pointer text-sm font-semibold text-slate-800">合同类型和签约单位信息</summary>
      <div v-if="workbenchContract" class="workbench-contract-type">
        <div class="workbench-contract-radios" role="radiogroup" aria-label="合同类型">
          <label v-for="option in contractTypeOptions" :key="option">
            <input type="radio" :name="`${contractRadioName}-type`" :checked="displayedContractType === option"
              :disabled="!editing" @change="chooseContractType(option)" />
            {{ option }}
          </label>
        </div>
        <div v-if="displayedContractType === '标准合同'" class="workbench-contract-radios" role="radiogroup" aria-label="签约单位">
          <label v-for="option in workbenchSigningCompanies" :key="option.value">
            <input type="radio" :name="`${contractRadioName}-company`" :value="option.value" :checked="signingCompanySelection === option.value"
              :disabled="!editing || option.unavailable" @change="chooseSigningCompany(option.value)" />
            {{ option.label }}
          </label>
          <p v-if="signingCompanyLoading" role="status">正在读取签约单位…</p>
          <p v-else-if="signingCompanyLoadError" class="text-red-600" role="alert">{{ signingCompanyLoadError }}</p>
          <p v-else-if="!workbenchSigningCompanies.length" class="text-slate-600">暂无签约单位</p>
        </div>
        <p v-else class="text-xs text-slate-600">使用外部合同，请填写协议条款并附上合同文件。</p>
      </div>
      <div v-else class="mt-3 grid gap-4 md:grid-cols-2">
        <div>
          <p class="mb-1.5 text-xs text-slate-600">合同类型</p>
          <div v-if="editing" class="flex flex-wrap gap-2" role="group" aria-label="合同类型">
            <button v-for="option in contractTypeOptions" :key="option" type="button" :aria-pressed="displayedContractType === option" class="rounded border px-3 py-1.5 text-xs font-semibold" :class="displayedContractType === option ? 'border-blue-600 bg-blue-50 text-blue-700' : 'border-slate-300 text-slate-700'" @click="chooseContractType(option)">{{ option }}</button>
          </div>
          <strong v-else class="text-sm text-gray-800">{{ displayedContractType }}</strong>
        </div>
        <div v-if="!workbenchContract || displayedContractType === '标准合同'">
          <p class="mb-1.5 text-xs text-slate-600">签约单位</p>
          <CrmSearchableSelect v-if="editing" :model-value="record.sellerName || record.signingCompany || ''" :options="signingCompanyOptions" :disabled="signingCompanyLoading" :clearable="false" placeholder="请选择我司主体" search-placeholder="搜索我司主体" empty-text="无匹配我司主体" aria-label="签约单位" @change="chooseSigningCompany" />
          <p v-if="editing && signingCompanyLoadError" class="mt-1 text-xs text-red-500">{{ signingCompanyLoadError }}</p>
          <strong v-if="!editing" class="text-sm text-slate-800">{{ signingCompanyDisplayName || '-' }}</strong>
        </div>
        <p v-else class="text-xs text-slate-600">使用外部合同，请填写协议条款并附上合同文件。</p>
      </div>
    </details>
    <div v-if="!workbenchContract" class="flex flex-wrap items-center justify-end gap-3">
      <p v-if="pdfPreviewError" class="mr-auto text-xs font-medium text-red-500">{{ pdfPreviewError }}</p>
      <button
        v-if="!standaloneContract"
        type="button"
        class="inline-flex h-9 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-sm font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50"
        :disabled="pdfPreviewLoading || !record.id"
        @click="openPdfPreview"
      >
        <Loader2 v-if="pdfPreviewLoading" class="h-4 w-4 animate-spin" />
        <FileText v-else class="h-4 w-4" />
        {{ pdfPreviewLoading ? '正在生成...' : 'PDF预览' }}
      </button>
    </div>

    <section v-if="!standaloneContract" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
      <div class="mb-5 flex items-center gap-2">
        <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
        <h4 class="text-[13px] font-semibold text-gray-900">基础信息</h4>
      </div>
          <div class="grid grid-cols-1 items-stretch gap-x-8 gap-y-3 md:grid-cols-2">
        <div v-if="!standaloneContract" data-field="name" class="border-b py-2 md:col-span-2" :class="hasError('name') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-0.5 text-xs" :class="hasError('name') ? 'text-red-500' : 'text-gray-400'">项目名称 <span class="text-red-500">*</span></p>
          <input v-if="editing" :value="record.name" :class="inputClass" @input="emitBaseField('name', $event.target.value)" />
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.name || '-'">{{ record.name || '-' }}</div>
        </div>
        <div v-if="!standaloneContract" data-field="customerName" class="border-b py-2" :class="hasError('customerName') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-0.5 text-xs" :class="hasError('customerName') ? 'text-red-500' : 'text-gray-400'">终端用户 <span class="text-red-500">*</span></p>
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
                <span class="block truncate text-xs text-gray-400">{{ customerDisplayAddress(customer) }} · {{ customer.owner || '-' }}</span>
              </button>
              <div v-if="customerLoading" class="px-3 py-3 text-center text-xs text-gray-400">搜索中...</div>
              <div v-else-if="!customerOptions.length" class="px-3 py-3 text-center text-xs text-gray-400">无匹配终端用户</div>
            </div>
          </div>
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.customerName || '-'">{{ record.customerName || '-' }}</div>
        </div>
        <div v-if="!standaloneContract" data-field="dealerCustomerName" class="border-b border-gray-50 py-2">
          <p class="mb-0.5 text-xs text-gray-400">经销商用户</p>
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
                <span class="block truncate text-xs text-gray-400">{{ customerDisplayAddress(dealer) || '-' }}</span>
              </button>
              <div v-if="dealerLoading" class="px-3 py-3 text-center text-xs text-gray-400">搜索中...</div>
              <div v-else-if="!dealerOptions.length" class="px-3 py-3 text-center text-xs text-gray-400">无匹配经销商用户</div>
            </div>
          </div>
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.dealerCustomerName || '-'">{{ record.dealerCustomerName || '-' }}</div>
        </div>
        <div data-field="ourAmount" class="border-b py-2" :class="hasError('ourAmount') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-0.5 text-xs" :class="hasError('ourAmount') ? 'text-red-500' : 'text-gray-400'">合同金额</p>
          <div v-if="editing" class="flex h-9 items-center rounded-md border border-gray-200 bg-white px-2.5 focus-within:border-blue-400 focus-within:ring-2 focus-within:ring-blue-100">
            <span class="mr-1.5 font-mono text-sm font-semibold text-gray-400">¥</span>
            <input :value="record.ourAmount" inputmode="decimal" class="min-w-0 flex-1 bg-transparent font-mono text-[15px] font-semibold text-gray-800 outline-none" @input="updateContractAmount($event.target.value)" />
          </div>
          <div v-else class="font-mono text-[15px] font-semibold text-gray-800">{{ formatMoney(contractAmount) }}</div>
        </div>
        <div class="border-b border-gray-50 py-2">
          <p class="mb-1.5 text-xs text-gray-400">乙方（卖方）</p>
          <CrmSearchableSelect
            v-if="editing"
            :model-value="record.sellerName || record.signingCompany || ''"
            :options="signingCompanyOptions"
            :disabled="signingCompanyLoading"
            :clearable="false"
            :placeholder="signingCompanyLoading ? '加载中...' : '请选择我司主体'"
            search-placeholder="搜索我司主体"
            empty-text="无匹配我司主体"
            aria-label="乙方（卖方）"
            @change="chooseSigningCompany"
          />
          <p v-if="editing && signingCompanyLoadError" class="mt-1 text-xs text-red-500">{{ signingCompanyLoadError }}</p>
          <div v-if="!editing" class="truncate text-[15px] font-semibold text-gray-800" :title="signingCompanyDisplayName">{{ signingCompanyDisplayName }}</div>
        </div>
      </div>
    </section>

    <component :is="workbenchContract ? 'details' : 'section'" class="rounded-lg border border-gray-200 bg-white shadow-sm" :data-contract-stage="workbenchContract ? 'basic' : undefined"
      :class="workbenchContract ? 'px-4 py-3' : 'p-5'" :open="workbenchContract && !record.opportunityId ? true : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="2" title="基础信息" description="签订日期、客户名称、项目名称及经销商。" :issues="workbenchProblems.basic" />
      <div v-else class="mb-5 flex items-center gap-2">
        <div class="h-3.5 w-1 rounded-sm bg-blue-600" />
        <h4 class="text-[13px] font-semibold text-gray-900">{{ historicalRequestId ? '基础信息' : '合同信息' }}</h4>
      </div>
      <div class="grid grid-cols-1 items-stretch gap-x-8 gap-y-4 md:grid-cols-2" :class="{ 'mt-3': workbenchContract }">
        <slot name="opportunity-binding" />
        <label v-if="referenceFields" data-field="contractNo" class="border-b border-gray-100 py-2">
          <span class="mb-1.5 block text-xs text-gray-500">{{ historicalRequestId ? '原合同编号' : '合同编号' }}</span>
          <input v-if="editing" :value="details.contractNo" maxlength="128" :class="fieldInputClass('contractNo', 'font-mono font-semibold')" @input="updateContractNo($event.target.value)" />
          <strong v-else class="font-mono text-sm text-slate-800">{{ details.contractNo || '-' }}</strong>
        </label>
        <div v-if="!workbenchContract || historicalRequestId" data-field="ourAmount" class="border-b py-2" :class="hasError('ourAmount') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-0.5 text-xs" :class="hasError('ourAmount') ? 'text-red-500' : 'text-gray-400'">合同金额 <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
          <div v-if="editing && !referenceFields" class="flex h-9 items-center rounded-md border bg-white px-2.5 focus-within:ring-2" :class="hasError('ourAmount') ? 'border-red-400 ring-2 ring-red-100 focus-within:border-red-400 focus-within:ring-red-100' : 'border-gray-200 focus-within:border-blue-400 focus-within:ring-blue-100'">
            <span class="mr-1.5 font-mono text-sm font-semibold text-gray-400">¥</span>
            <input :value="record.ourAmount" inputmode="decimal" class="min-w-0 flex-1 bg-transparent font-mono text-[15px] font-semibold text-gray-800 outline-none" @input="updateContractAmount($event.target.value)" />
          </div>
          <div v-else class="font-mono text-[15px] font-semibold text-gray-800">{{ formatMoney(referenceFields ? productTotal : contractAmount) }}</div>
        </div>
        <div data-field="contractSigningDate" class="border-b py-2" :class="hasError('contractSigningDate') ? 'border-red-300' : 'border-gray-50'">
          <p class="mb-1.5 text-xs" :class="hasError('contractSigningDate') ? 'text-red-500' : 'text-gray-400'">{{ historicalRequestId ? '原签订日期' : '签订日期' }} <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
          <input v-if="editing" :value="record.contractSigningDate" type="date" :aria-label="historicalRequestId ? '原签订日期' : '签订日期'" :class="fieldInputClass('contractSigningDate')" @input="emitBaseField('contractSigningDate', $event.target.value)" />
          <div v-else class="text-[15px] font-semibold text-gray-800">{{ record.contractSigningDate || '-' }}</div>
        </div>

        <template v-if="workbenchContract && !historicalRequestId && !directContractParties">
          <label data-field="buyerName" class="min-w-0 border-b border-slate-100 py-2">
            <span class="mb-1.5 block text-xs text-slate-500">客户名称</span>
            <input v-if="editing" :value="details.buyerName" :class="fieldInputClass('buyerName')" maxlength="255" @input="updateBuyerNameValue($event.target.value)" />
            <span v-else class="text-sm text-slate-800">{{ details.buyerName }}</span>
          </label>
          <label data-field="name" class="min-w-0 border-b border-slate-100 py-2">
            <span class="mb-1.5 block text-xs text-slate-500">项目名称</span>
            <input v-if="editing" :value="record.name" :class="fieldInputClass('name')" maxlength="255" @input="emitBaseField('name', $event.target.value)" />
            <span v-else class="text-sm text-slate-800">{{ record.name }}</span>
          </label>
          <div v-for="[title, value] in [['经销商（商机关联）', record.dealerCustomerName], ['终端用户（商机关联）', record.customerName]]" :key="title" class="min-w-0 border-b border-slate-100 py-2">
            <span class="mb-1.5 block text-xs text-slate-500">{{ title }}</span>
            <span class="text-sm text-slate-800">{{ value }}</span>
          </div>
        </template>

        <div v-if="!snapshotBuyer && !workbenchContract" data-field="ownerUserId" class="min-w-0 border-b border-gray-50 py-2">
          <p class="mb-1.5 text-xs text-gray-400">业务员</p>
          <CrmSearchableSelect
            v-if="editing"
            :model-value="record.ownerUserId || ''"
            :options="contractPersonnelOptions"
            :disabled="contractPersonnelLoading"
            :placeholder="contractPersonnelLoading ? '加载中...' : '请选择业务员'"
            search-placeholder="搜索业务员"
            empty-text="无匹配业务员"
            aria-label="业务员"
            @change="chooseContractPerson('owner', $event)"
          />
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.owner || '-'">{{ record.owner || '-' }}</div>
          <p v-if="editing && contractPersonnelLoadError" class="mt-1 text-xs text-red-500">{{ contractPersonnelLoadError }}</p>
        </div>
        <div v-if="!snapshotBuyer && !workbenchContract" data-field="businessUserId" class="min-w-0 border-b border-gray-50 py-2">
          <p class="mb-1.5 text-xs text-gray-400">商务</p>
          <CrmSearchableSelect
            v-if="editing"
            :model-value="record.businessUserId || ''"
            :options="contractPersonnelOptions"
            :disabled="contractPersonnelLoading"
            :placeholder="contractPersonnelLoading ? '加载中...' : '请选择商务'"
            search-placeholder="搜索商务"
            empty-text="无匹配商务"
            aria-label="商务"
            @change="chooseContractPerson('business', $event)"
          />
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="record.businessUserName || '-'">{{ record.businessUserName || '-' }}</div>
        </div>

        <div v-if="!workbenchContract || historicalRequestId" data-field="buyerName" class="min-w-0 border-b py-2 md:flex md:h-full md:flex-col" :class="hasError('buyerName') ? 'border-red-300' : 'border-gray-100'">
          <div class="mb-2 flex flex-wrap items-center gap-2">
            <p class="text-xs" :class="hasError('buyerName') ? 'text-red-500' : 'text-gray-400'">甲方（买方） <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
          </div>
          <div v-if="standaloneContract && editing" class="relative" data-contract-buyer-picker>
            <input
              v-if="buyerFocused"
              ref="buyerSearchInput"
              :value="buyerSearch"
              type="search"
              :class="fieldInputClass('buyerName')"
              placeholder="搜索客户名称或业务员"
              role="combobox"
              aria-label="甲方（买方）"
              aria-autocomplete="list"
              aria-expanded="true"
              aria-controls="contract-buyer-options"
              :aria-activedescendant="buyerActiveIndex >= 0 ? buyerOptionId(buyerActiveIndex) : undefined"
              @blur="handleBuyerPickerBlur"
              @input="updateBuyerSearch($event.target.value)"
              @keydown="handleBuyerSearchKeydown"
            />
            <button
              v-else
              ref="buyerPickerTrigger"
              type="button"
              class="min-h-[58px] w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-left outline-none transition-colors hover:border-blue-300 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
              role="combobox"
              aria-label="甲方（买方）"
              aria-haspopup="listbox"
              aria-expanded="false"
              aria-controls="contract-buyer-options"
              :title="buyerReferenceLabel(displayedBuyerReference)"
              @click="openBuyerPicker"
            >
              <template v-if="displayedBuyerReference.id || displayedBuyerReference.name">
                <span class="block truncate text-[15px] font-semibold text-gray-800">{{ displayedBuyerReference.name || '-' }}</span>
                <span class="mt-1 flex min-w-0 items-center justify-between gap-4">
                  <span class="shrink-0 truncate text-xs text-slate-500">{{ displayedBuyerReference.owner || '-' }}</span>
                </span>
              </template>
              <span v-else class="block text-sm text-gray-400">请选择终端用户或经销商</span>
            </button>
            <div v-if="buyerFocused" id="contract-buyer-options" class="absolute left-0 right-0 top-full z-[150] mt-1 max-h-72 overflow-y-auto rounded-md border border-gray-200 bg-white py-1 shadow-lg" role="listbox" aria-label="甲方（买方）">
              <button
                v-for="(buyer, buyerIndex) in buyerOptions"
                :id="buyerOptionId(buyerIndex)"
                :key="`${buyer.buyerType}-${buyer.id}`"
                type="button"
                role="option"
                :aria-label="buyerReferenceLabel(buyer)"
                :aria-selected="buyerReferenceKey(displayedBuyerReference) === buyerReferenceKey(buyer)"
                class="block w-full border-b border-gray-100 px-3 py-2.5 text-left last:border-b-0 hover:bg-blue-50"
                :class="buyerIndex === buyerActiveIndex ? 'bg-blue-50' : 'bg-white'"
                @mouseenter="buyerActiveIndex = buyerIndex"
                @mousedown.prevent
                @click="selectBuyerOption(buyer)"
              >
                <span class="flex min-w-0 items-center gap-2">
                  <span class="min-w-0 flex-1 truncate text-[15px] font-semibold text-gray-800">{{ buyer.name || '-' }}</span>
                  <span v-if="buyer.isOpportunityBuyer" class="shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold" :class="buyer.buyerType === '经销商' ? 'bg-amber-100 text-amber-700' : 'bg-blue-100 text-blue-700'">{{ buyer.buyerType }}</span>
                </span>
                <span class="mt-1 flex min-w-0 items-center justify-between gap-4">
                  <span class="shrink-0 truncate text-xs text-slate-500">{{ buyer.owner || '-' }}</span>
                </span>
              </button>
              <div v-if="buyerLoading" class="px-3 py-3 text-center text-xs text-gray-400" role="status">搜索中...</div>
              <div v-else-if="!buyerOptions.length" class="px-3 py-3 text-center text-xs text-gray-400">没有匹配的甲方客户</div>
            </div>
          </div>
          <div v-else class="truncate text-[15px] font-semibold text-gray-800" :title="details.buyerName || record.customerName || '-'">{{ details.buyerName || record.customerName || '-' }}</div>
          <div class="mt-3 flex-1 rounded-md border bg-slate-50/70 p-3" :class="hasErrorPrefix('buyerBusinessInfo') ? 'border-red-300 ring-2 ring-red-100' : 'border-slate-100'">
            <div class="mb-2 flex items-center justify-between gap-2">
              <p class="text-[11px] font-semibold text-slate-500">甲方工商信息</p>
              <div v-if="standaloneContract && editing && !snapshotBuyer" class="flex items-center gap-1.5">
                <button v-if="editing && !buyerBusinessInfoEditing" type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-200 bg-white px-2 text-[11px] font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="!buyerBusinessInfoCanSave" :title="buyerBusinessInfoCanSave ? '编辑甲方工商信息' : '请先选择终端用户或经销商'" @click="beginBuyerBusinessInfoEdit"><Pencil class="h-3 w-3" />编辑</button>
                <template v-else>
                  <button type="button" class="h-7 rounded-md border border-slate-200 bg-white px-2 text-[11px] font-semibold text-slate-600 hover:bg-slate-50" :disabled="buyerBusinessInfoSaving" @click="cancelBuyerBusinessInfoEdit">取消</button>
                  <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2 text-[11px] font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="buyerBusinessInfoSaving" @click="saveBuyerBusinessInfo"><Loader2 v-if="buyerBusinessInfoSaving" class="h-3 w-3 animate-spin" /><Check v-else class="h-3 w-3" />{{ buyerBusinessInfoSaving ? '保存中' : '保存' }}</button>
                </template>
              </div>
            </div>
            <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <label v-for="field in businessInfoFields" :key="`buyer-${field.key}`" :data-field="`buyerBusinessInfo.${field.key}`" class="min-w-0"><span class="mb-1 block text-[11px]" :class="hasError(`buyerBusinessInfo.${field.key}`) ? 'text-red-500' : 'text-slate-400'">{{ field.label }} <span v-if="contractRequiredMarks" class="text-red-500">*</span></span><input v-if="editing && (!standaloneContract || buyerBusinessInfoEditing)" :value="standaloneContract ? buyerBusinessInfoDraft[field.key] : details.buyerBusinessInfo[field.key]" :class="fieldInputClass(`buyerBusinessInfo.${field.key}`)" :placeholder="field.placeholder" @input="standaloneContract ? updateBuyerBusinessInfoDraft(field.key, $event.target.value) : updatePartyBusinessInfo('buyer', field.key, $event.target.value)" /><span v-else class="block truncate text-xs font-medium" :class="hasError(`buyerBusinessInfo.${field.key}`) ? 'text-red-500' : 'text-slate-700'" :title="details.buyerBusinessInfo[field.key] || '-'">{{ details.buyerBusinessInfo[field.key] || '-' }}</span></label>
            </div>
            <p v-if="buyerBusinessInfoError" class="mt-2 text-[11px] font-medium text-red-600">{{ buyerBusinessInfoError }}</p>
          </div>
        </div>

        <div v-if="!workbenchContract || historicalRequestId" data-field="sellerName" class="min-w-0 border-b py-2 md:flex md:h-full md:flex-col" :class="hasError('sellerName') ? 'border-red-300' : 'border-gray-100'">
          <p class="mb-2 text-xs" :class="hasError('sellerName') ? 'text-red-500' : 'text-gray-400'">乙方（卖方） <span v-if="contractRequiredMarks" class="text-red-500">*</span></p>
          <CrmSearchableSelect v-if="editing && !referenceFields" :model-value="record.sellerName || record.signingCompany || ''" :options="signingCompanyOptions" :disabled="signingCompanyLoading" :clearable="false" :placeholder="signingCompanyLoading ? '加载中...' : '请选择我司主体'" search-placeholder="搜索我司主体" empty-text="无匹配我司主体" aria-label="乙方（卖方）" @change="chooseSigningCompany" />
          <p v-if="editing && !referenceFields && signingCompanyLoadError" class="mt-1 text-xs text-red-500">{{ signingCompanyLoadError }}</p>
          <div v-if="!editing || referenceFields" class="truncate text-[15px] font-semibold text-gray-800" :title="signingCompanyDisplayName">{{ signingCompanyDisplayName || '-' }}</div>
          <div class="mt-3 flex-1 rounded-md border bg-slate-50/70 p-3" :class="hasErrorPrefix('sellerBusinessInfo') ? 'border-red-300 ring-2 ring-red-100' : 'border-slate-100'">
            <p class="mb-2 text-[11px] font-semibold text-slate-500">乙方工商信息</p>
            <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <label v-for="field in businessInfoFields" :key="`seller-${field.key}`" :data-field="`sellerBusinessInfo.${field.key}`" class="min-w-0"><span class="mb-1 block text-[11px]" :class="hasError(`sellerBusinessInfo.${field.key}`) ? 'text-red-500' : 'text-slate-400'">{{ field.label }} <span v-if="contractRequiredMarks" class="text-red-500">*</span></span><span class="block min-h-9 truncate rounded-md border px-2.5 py-2 text-xs font-medium" :class="hasError(`sellerBusinessInfo.${field.key}`) ? 'border-red-300 bg-red-50 text-red-600' : 'border-slate-200 bg-slate-100/70 text-slate-700'" :title="details.sellerBusinessInfo[field.key] || '-'">{{ details.sellerBusinessInfo[field.key] || '-' }}</span></label>
            </div>
          </div>
        </div>

        <div v-if="!referenceFields" class="border-t border-gray-100 pt-3 md:col-span-2">
          <h5 class="mb-3 text-xs font-semibold text-gray-500">交货信息</h5>
          <div class="grid grid-cols-1 gap-4 md:grid-cols-10 md:items-start">
            <label data-field="delivery.standardLeadDays" class="md:col-span-4"><span class="mb-1.5 block text-xs" :class="hasError('delivery.standardLeadDays') ? 'text-red-500' : 'text-gray-400'">交货时间（预付款到账后开始计算） <span v-if="contractRequiredMarks" class="text-red-500">*</span></span><div v-if="editing" class="flex h-9 items-center rounded-md border bg-white px-2.5 focus-within:ring-2" :class="hasError('delivery.standardLeadDays') ? 'border-red-400 ring-2 ring-red-100 focus-within:border-red-400 focus-within:ring-red-100' : 'border-gray-200 focus-within:border-blue-400 focus-within:ring-blue-100'"><input :value="details.delivery.standardLeadDays" type="number" min="1" step="1" class="min-w-0 flex-1 bg-transparent text-right font-mono text-sm font-semibold text-gray-800 outline-none" aria-label="交货天数" @change="updateDeliveryLeadDays($event.target.value)" /><span class="shrink-0 text-sm text-gray-500">天左右</span></div><strong v-else class="text-sm text-gray-800">{{ details.delivery.standardLeadDays === '' ? '-' : `${details.delivery.standardLeadDays}天左右` }}</strong></label>
            <label data-field="delivery.address" class="md:col-span-6"><span class="mb-1.5 block text-xs" :class="hasError('delivery.address') ? 'text-red-500' : 'text-gray-400'">交货地点 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span><textarea v-if="editing" ref="deliveryLocationInput" :value="details.delivery.address" rows="1" :class="`${fieldInputClass('delivery.address')} min-h-9 max-h-[76px] resize-none overflow-y-auto py-2 leading-5`" placeholder="请输入交货地点" @input="updateDeliveryLocation($event.target.value)" /><div v-else class="line-clamp-3 whitespace-pre-wrap break-words text-sm leading-5 text-gray-800" :title="details.delivery.address || '-'">{{ details.delivery.address || '-' }}</div></label>
          </div>
        </div>
      </div>
    </component>

    <component :is="workbenchContract ? 'details' : 'section'" data-field="productLines" class="rounded-lg border bg-white shadow-sm" :data-contract-stage="workbenchContract ? 'products' : undefined"
      :class="[workbenchContract ? 'px-4 py-3' : 'p-5', hasErrorPrefix('productLines') ? 'border-red-300 ring-2 ring-red-100' : 'border-gray-200']">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="3" title="产品明细信息" description="产品、含税单价、数量、税率和定制要求。" :issues="workbenchProblems.products" />
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3" :class="{ 'mt-3': workbenchContract }">
        <div class="flex items-center gap-2">
          <div v-if="!workbenchContract" class="h-3.5 w-1 rounded-sm bg-blue-600" />
          <h4 v-if="!workbenchContract" class="text-[13px] font-semibold text-gray-900">合同产品</h4>
          <span v-if="productImportLoading" class="inline-flex items-center gap-1 text-xs text-gray-400"><Loader2 class="h-3.5 w-3.5 animate-spin" />加载方案产品</span>
          <button v-else-if="productImportError" type="button" class="text-xs font-medium text-red-500 hover:text-red-700" :title="productImportError" @click="retrySolutionProductImport">方案产品加载失败，点击重试</button>
        </div>
        <div v-if="editing" class="flex flex-wrap gap-2">
          <button v-if="referenceFields" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-gray-200 px-3 text-xs font-semibold text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-50" :disabled="productLines.length >= 100" @click="addHistoricalProductLine">{{ workbenchContract ? '增加产品' : '手工新增' }}</button>
          <button v-if="!workbenchContract" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="productImportLoading" @click="openProductSearch">
            <Plus class="h-3.5 w-3.5" /> 新增产品
          </button>
        </div>
      </div>

      <div class="product-detail-scroll overflow-x-auto rounded-md border border-gray-200" :tabindex="workbenchContract ? 0 : undefined" :aria-label="workbenchContract ? '产品明细表' : undefined">
        <table class="contract-product-grid w-full border-collapse text-left" :class="referenceFields ? 'min-w-[1640px]' : 'min-w-[1200px]'">
          <thead class="bg-gray-50 text-center">
            <tr class="border-b border-gray-200">
              <th class="sticky left-0 z-20 w-52 bg-gray-50 px-2 py-2.5 text-xs font-semibold text-gray-500">产品名称</th>
              <th v-if="referenceFields" class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">产品代码</th>
              <th class="w-40 px-2 py-2.5 text-xs font-semibold text-gray-500">规格型号</th>
              <th class="w-20 px-2 py-2.5 text-xs font-semibold text-gray-500">单位</th>
              <th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">数量</th>
              <th v-if="showReferencePricing" class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">出厂价 / A1参考</th>
              <th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">含税单价（元）</th>
              <th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">税率（%）</th>
              <th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">金额（元）</th>
              <th class="w-36 px-2 py-2.5 text-xs font-semibold text-gray-500">品牌型号</th>
              <th v-if="referenceFields" class="w-28 px-2 py-2.5 text-xs font-semibold text-gray-500">定制判断</th>
              <th class="w-56 px-2 py-2.5 text-xs font-semibold text-gray-500">备注（定制要求等）</th>
              <th v-if="showReferencePricing" class="w-20 px-2 py-2.5 text-xs font-semibold text-gray-500">毛利率</th>
              <th v-if="editing" class="sticky right-0 z-20 w-14 border-l-2 border-gray-300 bg-gray-50 px-2 py-2.5 text-center text-xs font-semibold text-gray-500 shadow-[-4px_0_8px_-6px_rgba(15,23,42,0.45)]">操作</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-for="(line, index) in productLines" :key="line.id" :data-field="`productLines.${index}`" class="align-middle hover:bg-blue-50/30">
              <td :data-field="`productLines.${index}.productName`" class="sticky left-0 z-10 bg-white px-2 py-2.5"><input v-if="editing" :value="line.productName" :class="fieldInputClass(`productLines.${index}.productName`)" @input="updateProductLine(index, 'productName', $event.target.value)" /><span v-else class="text-sm font-semibold text-gray-800">{{ line.productName || '-' }}</span></td>
              <td v-if="referenceFields" class="px-2 py-2.5"><input v-if="editing" :value="line.productCode" maxlength="128" :aria-label="`第 ${index + 1} 行产品代码`" :class="inputClass" @input="updateProductLine(index, 'productCode', $event.target.value)" /><span v-else class="text-sm text-gray-700">{{ line.productCode || '-' }}</span></td>
              <td :data-field="`productLines.${index}.specModel`" class="px-2 py-2.5"><input v-if="editing" :value="line.specModel" :class="fieldInputClass(`productLines.${index}.specModel`)" @input="updateProductLine(index, 'specModel', $event.target.value)" /><span v-else class="text-sm text-gray-700">{{ line.specModel || '-' }}</span></td>
              <td :data-field="`productLines.${index}.unit`" class="px-2 py-2.5"><input v-if="editing" :value="line.unit" :class="fieldInputClass(`productLines.${index}.unit`, 'text-center')" @input="updateProductLine(index, 'unit', $event.target.value)" /><span v-else class="block text-center text-sm text-gray-700">{{ line.unit || '-' }}</span></td>
              <td :data-field="`productLines.${index}.quantity`" class="px-2 py-2.5"><input v-if="editing" :value="line.quantity" type="number" min="1" step="1" :class="fieldInputClass(`productLines.${index}.quantity`, 'text-right font-mono')" @input="updateProductLine(index, 'quantity', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ line.quantity }}</span></td>
              <td v-if="showReferencePricing" class="px-2 py-2.5"><input v-if="editing" :value="line.factoryPrice" type="number" min="0" step="0.01" :aria-label="`第 ${index + 1} 行出厂价`" :class="`${inputClass} text-right font-mono`" @input="updateProductLine(index, 'factoryPrice', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ line.factoryPrice === '' ? '-' : formatMoney(line.factoryPrice) }}</span></td>
              <td :data-field="`productLines.${index}.salePrice`" class="px-2 py-2.5"><input v-if="editing" :value="line.salePrice" type="number" min="0" step="0.01" :class="fieldInputClass(`productLines.${index}.salePrice`, 'text-right font-mono')" @input="updateProductLine(index, 'salePrice', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ formatMoney(line.salePrice) }}</span></td>
              <td :data-field="`productLines.${index}.taxRate`" class="px-2 py-2.5"><input v-if="editing" :value="line.taxRate" type="number" min="0" max="100" step="1" :class="fieldInputClass(`productLines.${index}.taxRate`, 'text-right font-mono')" @input="updateProductLine(index, 'taxRate', $event.target.value)" /><span v-else class="block text-right font-mono text-sm text-gray-700">{{ line.taxRate }}%</span></td>
              <td class="px-2 py-2.5 text-right font-mono text-sm font-semibold text-gray-800">{{ formatMoney(lineAmount(line)) }}</td>
              <td :data-field="`productLines.${index}.brandModel`" class="px-2 py-2.5"><input v-if="editing" :value="line.brandModel" :class="fieldInputClass(`productLines.${index}.brandModel`)" @input="updateProductLine(index, 'brandModel', $event.target.value)" /><span v-else class="text-sm text-gray-700">{{ line.brandModel || '-' }}</span></td>
              <td v-if="referenceFields" class="px-2 py-2.5"><select v-if="editing" :value="line.productType" :aria-label="`第 ${index + 1} 行定制判断`" :class="inputClass" @change="updateProductLine(index, 'productType', $event.target.value)"><option v-for="type in productTypeOptions" :key="type">{{ type }}</option></select><span v-else class="text-sm text-gray-700">{{ line.productType }}</span></td>
              <td :data-field="`productLines.${index}.remark`" class="px-2 py-2.5"><input v-if="editing" :value="line.remark" :class="fieldInputClass(`productLines.${index}.remark`)" placeholder="填写备注或定制要求" @input="updateProductLine(index, 'remark', $event.target.value)" /><span v-else class="line-clamp-3 whitespace-pre-wrap text-sm text-gray-700">{{ line.remark || '-' }}</span></td>
              <td v-if="showReferencePricing" class="px-2 py-2.5 text-right font-mono text-sm text-gray-700">{{ line.factoryPrice !== '' && line.salePrice > 0 ? `${((1 - line.factoryPrice / line.salePrice) * 100).toFixed(1)}%` : '-' }}</td>
              <td v-if="editing" class="sticky right-0 z-10 border-l-2 border-gray-300 bg-white px-2 py-2.5 text-center shadow-[-4px_0_8px_-6px_rgba(15,23,42,0.45)]"><button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-gray-400 hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:text-gray-200 disabled:hover:bg-transparent" title="删除产品" :disabled="!referenceFields && productLines.length <= 1" @click="removeProductLine(index)"><Trash2 class="h-4 w-4" /></button></td>
            </tr>
            <tr v-if="!productLines.length">
              <td :colspan="9 + Number(editing) + 2 * (Number(referenceFields) + Number(showReferencePricing))" class="px-3 py-10 text-center text-sm text-gray-400"><Package v-if="!workbenchContract" class="mx-auto mb-2 h-6 w-6 text-gray-300" />{{ workbenchContract ? '暂无产品明细' : '暂无合同产品' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Keep the amount review bar independent from the table's horizontal scroll area. -->
      <div
        data-field="contractAmountUppercaseReview"
        class="mt-3 w-full overflow-hidden rounded-md border border-gray-200 bg-gray-50 text-sm font-semibold text-gray-800"
        :class="hasError('contractAmountUppercaseReview') ? 'border-red-300 bg-red-50' : ''"
      >
        <div class="grid w-full grid-cols-2 divide-x divide-gray-200">
          <div class="flex min-w-0 items-center gap-3 px-3 py-3">
            <span class="shrink-0 whitespace-nowrap text-[11px] font-semibold text-gray-500">总金额（大写）：</span>
            <div v-if="editing" class="flex min-w-0 flex-1 items-center justify-end gap-2">
              <input :value="details.amountUppercase" :class="fieldInputClass('contractAmountUppercaseReview', 'min-w-0 flex-1 text-right font-semibold')" @input="updateAmountUppercase($event.target.value)" />
              <button type="button" class="shrink-0 rounded-md border px-3 py-1.5 text-xs font-semibold transition-colors" :class="details.amountUppercaseReviewed ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100'" :disabled="details.amountUppercaseReviewed" @click="reviewAmountUppercase">{{ details.amountUppercaseReviewed ? '已审核' : '审核' }}</button>
            </div>
            <span v-else class="min-w-0 flex-1 text-right">{{ details.amountUppercase || formatChineseAmount(productTotal) }}</span>
          </div>
          <div class="flex min-w-0 items-center gap-3 px-3 py-3">
            <span class="shrink-0 whitespace-nowrap text-[11px] font-semibold text-gray-500">总金额（￥）：</span>
            <span class="min-w-0 flex-1 text-right font-mono text-sm font-bold text-blue-700">{{ formatMoney(productTotal) }}</span>
          </div>
        </div>
      </div>
    </component>

    <component :is="workbenchContract ? 'details' : 'section'" class="rounded-lg border border-gray-200 bg-white shadow-sm" :class="workbenchContract ? 'px-4 py-3' : 'p-5'" :data-contract-stage="workbenchContract ? 'fees' : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="4" title="订单辅助费用信息" description="运输、卸货、搬楼、安装和上门调试。" :issues="workbenchProblems.fees" />
      <div v-else class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">辅助费用信息</h4></div>
      <div class="overflow-x-auto rounded-md border border-gray-200" :class="{ 'mt-3': workbenchContract }">
        <table class="w-full min-w-[760px] table-fixed border-collapse text-left">
          <colgroup><col class="w-[150px]" /><col class="w-[130px]" /><col class="w-[190px]" /><col /></colgroup>
          <thead class="bg-gray-50 text-center"><tr class="border-b border-gray-200"><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">费用项目</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">承担方</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">费用预算</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">说明 / 计算公式</th></tr></thead>
          <tbody class="divide-y divide-gray-100">
            <tr v-for="row in auxiliaryExpenses" :key="row.key">
              <td class="px-3 py-3 text-center text-sm font-semibold text-gray-800">{{ row.name }}</td>
              <td class="px-3 py-3 text-center">
                <select v-if="editing && workbenchContract" :value="row.payer" :class="inputClass" :aria-label="`${row.name}承担方`" @change="updateFee(row.key, 'payer', $event.target.value)">
                  <option value="">请选择</option>
                  <option v-for="option in workbenchPayerOptions" :key="option">{{ option }}</option>
                </select>
                <div v-else-if="editing" class="grid grid-cols-2 gap-1">
                  <button
                    v-for="option in payerOptions"
                    :key="option"
                    type="button"
                    class="h-7 rounded border px-1 text-[10px] font-semibold leading-3 transition-colors"
                    :class="row.payer === option ? 'border-blue-500 bg-blue-50 text-blue-700' : 'border-gray-200 bg-white text-gray-500 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-600'"
                    @click="updateFee(row.key, 'payer', option)"
                  >{{ option }}</button>
                </div>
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
    </component>

    <component :is="workbenchContract ? 'details' : 'section'" class="rounded-lg border border-gray-200 bg-white shadow-sm" :class="workbenchContract ? 'px-4 py-3' : 'p-5'" :data-contract-stage="workbenchContract ? 'payment' : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="5" title="付款方式信息" description="标准预付款或手工约定。" :issues="workbenchProblems.payment" />
      <div v-else class="mb-5 flex items-center gap-2"><WalletCards class="h-4 w-4 text-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">履约信息</h4></div>
      <div class="grid max-w-[38rem] grid-cols-1 gap-4 sm:grid-cols-2 sm:items-end" :class="{ 'mt-3': workbenchContract }">
        <div data-field="warrantyStatus">
          <span class="mb-1.5 block text-xs" :class="hasError('warrantyStatus') ? 'text-red-500' : 'text-gray-400'">质保情况 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span>
          <div v-if="editing" class="flex h-9 items-center gap-2">
            <button v-for="option in warrantyStatusOptions" :key="`warranty-${option}`" type="button" class="h-9 rounded-md border px-4 text-xs font-semibold transition-colors" :class="details.warrantyStatus === option ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-200 bg-gray-100 text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'" @click="updateWarrantyStatus(option)">{{ option }}</button>
          </div>
          <strong v-else class="text-sm text-gray-800">{{ details.warrantyStatus || '-' }}</strong>
        </div>
        <label data-field="warrantyYears" class="block">
          <span class="mb-1.5 block text-xs" :class="hasError('warrantyYears') ? 'text-red-500' : 'text-gray-400'">质保年限 <span v-if="contractRequiredMarks && details.warrantyStatus === '有'" class="text-red-500">*</span></span>
          <div v-if="editing && details.warrantyStatus === '有'" class="flex h-9 items-center rounded-md border bg-white px-2.5 focus-within:ring-2" :class="hasError('warrantyYears') ? 'border-red-400 ring-2 ring-red-100 focus-within:border-red-400 focus-within:ring-red-100' : 'border-gray-200 focus-within:border-blue-400 focus-within:ring-blue-100'">
            <input :value="details.warrantyYears" type="number" min="0" max="100" step="1" class="min-w-0 flex-1 bg-transparent text-right font-mono text-sm font-semibold text-gray-800 outline-none" aria-label="质保年限" placeholder="请输入" @change="updateWarrantyYears($event.target.value)" />
            <span class="shrink-0 text-sm text-gray-500">年</span>
          </div>
          <strong v-else-if="details.warrantyStatus === '有'" class="font-mono text-sm text-gray-800">{{ details.warrantyYears === '' ? '-' : `${details.warrantyYears}年` }}</strong>
          <span v-else class="text-sm text-gray-400">无需填写</span>
        </label>
      </div>

      <div class="mt-5 border-t border-gray-100 pt-5">
        <div class="grid grid-cols-1 gap-4 md:grid-cols-10 md:items-end">
          <div class="md:col-span-3">
            <span class="mb-1.5 block text-xs text-gray-400">付款方式</span>
            <div v-if="workbenchContract" class="workbench-contract-radios" role="radiogroup" aria-label="付款方式">
              <label v-for="[mode, label] in [['standard', '预付款 + 发货前付清'], ['manual', '其他付款方式']]" :key="mode">
                <input type="radio" :name="`${contractRadioName}-payment`" :value="mode" :checked="details.payment.mode === mode" :disabled="!editing" @change="updateDetailSection('payment', 'mode', mode)" />
                {{ label }}
              </label>
            </div>
            <div v-else-if="editing" class="flex gap-2">
              <button type="button" class="h-9 rounded-md border px-3 text-xs font-semibold" :class="details.payment.mode === 'standard' ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-200 bg-gray-100 text-gray-600'" @click="updateDetailSection('payment', 'mode', 'standard')">标准付款</button>
              <button type="button" class="h-9 rounded-md border px-3 text-xs font-semibold" :class="details.payment.mode === 'manual' ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-200 bg-gray-100 text-gray-600'" @click="updateDetailSection('payment', 'mode', 'manual')">手工条款</button>
            </div>
            <strong v-else class="text-sm text-gray-800">{{ details.payment.mode === 'manual' ? '手工条款' : '标准付款' }}</strong>
          </div>
          <template v-if="details.payment.mode === 'standard'">
            <label data-field="payment.advancePercent" class="md:col-span-3"><span class="mb-1.5 block text-xs" :class="hasError('payment.advancePercent') ? 'text-red-500' : 'text-gray-400'">预付款比例 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span><div v-if="editing" class="relative"><input :value="details.payment.advancePercent" type="number" min="0" max="100" :step="workbenchContract ? '0.01' : '1'" :class="fieldInputClass('payment.advancePercent', 'pr-8 text-right font-mono')" @input="updateDetailSection('payment', 'advancePercent', $event.target.value)" /><span class="absolute right-2.5 top-1/2 -translate-y-1/2 text-xs text-gray-400">%</span></div><strong v-else class="font-mono text-sm text-gray-800">{{ details.payment.advancePercent }}%</strong></label>
            <div class="md:col-span-2"><span class="mb-1.5 block text-xs text-gray-400">预付款金额</span><strong class="font-mono text-sm text-gray-800">{{ formatMoney(displayedAdvanceAmount) }}</strong></div>
            <div class="md:col-span-2"><span class="mb-1.5 block text-xs text-gray-400">发货前余额</span><strong class="font-mono text-sm text-gray-800">{{ formatMoney(displayedBeforeShipmentAmount) }}</strong></div>
          </template>
          <label v-else data-field="payment.manualTerm" class="md:col-span-7"><span class="mb-1.5 block text-xs" :class="hasError('payment.manualTerm') ? 'text-red-500' : 'text-gray-400'">付款条款 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span><textarea v-if="editing" :value="details.payment.manualTerm" rows="1" :class="`${fieldInputClass('payment.manualTerm')} min-h-9 py-2 leading-5`" placeholder="填写合同约定的付款节点、比例和时间" @input="updateDetailSection('payment', 'manualTerm', $event.target.value)" /><div v-else class="whitespace-pre-wrap text-sm text-gray-800">{{ details.payment.manualTerm || '-' }}</div></label>
        </div>
      </div>

    </component>

    <details v-if="referenceFields" class="rounded-lg border border-gray-200 bg-white px-4 py-3" :open="hasError('delivery.date') || undefined" :data-contract-stage="workbenchContract ? 'delivery' : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="6" title="发货信息" description="交货日期、包装、运输和收货信息。" :issues="workbenchProblems.delivery" />
      <summary v-else class="cursor-pointer text-sm font-semibold text-slate-800">发货信息</summary>
      <div class="mt-3 grid gap-4 md:grid-cols-2">
        <label v-for="field in historicalDeliveryFields" :key="field.key" :data-field="`delivery.${field.key}`" class="block">
          <span class="mb-1.5 block text-xs" :class="hasError(`delivery.${field.key}`) ? 'text-red-600' : 'text-gray-600'">{{ field.label }}<span v-if="field.key === 'date'" aria-hidden="true" class="ml-1 text-red-500">*</span></span>
          <textarea v-if="editing && field.multiline" :value="details.delivery[field.key]" :maxlength="field.maxlength" rows="2" :class="textareaClass" @input="updateDetailSection('delivery', field.key, $event.target.value)" />
          <input v-else-if="editing" :value="details.delivery[field.key]" :type="field.type || 'text'" :min="field.min" :max="field.max" :maxlength="field.maxlength" :aria-label="field.label" :aria-required="field.key === 'date' || undefined" :class="fieldInputClass(`delivery.${field.key}`)" @input="updateDetailSection('delivery', field.key, $event.target.value)" />
          <span v-else class="text-sm text-gray-800">{{ details.delivery[field.key] || '-' }}</span>
        </label>
      </div>
    </details>

    <details v-if="referenceFields" class="rounded-lg border border-gray-200 bg-white px-4 py-3" :data-contract-stage="workbenchContract ? 'clauses' : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="7" title="其他格式条款信息" description="质量、发票、物权交接、违约责任和争议解决。" :issues="workbenchProblems.clauses" />
      <summary v-else class="cursor-pointer text-sm font-semibold text-slate-800">其他格式条款信息</summary>
      <div class="mt-3 grid gap-4 md:grid-cols-2">
        <label v-for="clause in clauseDefinitions" :key="clause.key" class="block">
          <span class="mb-1.5 block text-xs text-gray-600">{{ clause.label }}</span>
          <textarea v-if="editing" :value="details.clauses[clause.key]" rows="3" maxlength="5000" :class="textareaClass" @input="updateDetailSection('clauses', clause.key, $event.target.value)" />
          <span v-else class="whitespace-pre-wrap text-sm text-gray-800">{{ details.clauses[clause.key] || '-' }}</span>
        </label>
      </div>
    </details>

    </div>

    <div
      :id="contractWorkspacePanelId('signing')"
      v-show="workbenchContract || contractWorkspaceTab === 'signing'"
      :class="workbenchContract ? 'space-y-2' : 'space-y-5'"
      :role="workbenchContract ? undefined : 'tabpanel'"
      :aria-labelledby="workbenchContract ? undefined : contractWorkspaceTabId('signing')"
      data-ai-contract-workspace-panel="attachments"
      :tabindex="workbenchContract ? undefined : 0"
    >
    <section v-if="!referenceFields" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" data-ai-contract-section="writing">
      <div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">合同编写</h4></div>
      <div class="space-y-3">
        <div data-field="contractType" class="flex min-h-9 flex-wrap items-center gap-x-5 gap-y-2 rounded-md" :class="hasError('contractType') ? 'border border-red-300 bg-red-50 p-3 ring-2 ring-red-100' : ''">
          <span class="w-20 shrink-0 text-[13px] font-semibold" :class="hasError('contractType') ? 'text-red-600' : 'text-gray-900'">合同种类 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span>
          <div v-if="editing" class="flex flex-wrap items-center gap-2">
            <button v-for="option in contractTypeOptions" :key="option" type="button" class="inline-flex h-8 items-center rounded-full border px-3.5 text-xs font-semibold transition-colors" :class="displayedContractType === option ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-200 bg-gray-100 text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700'" @click="chooseContractType(option)">{{ option }}</button>
          </div>
          <strong v-else class="text-sm text-gray-800">{{ displayedContractType }}</strong>
        </div>
        <div v-if="displayedContractType === '标准合同'" class="flex min-h-9 flex-wrap items-center gap-x-5 gap-y-2 border-t border-gray-100 pt-3">
          <span class="w-20 shrink-0 text-[13px] font-semibold text-gray-900">合同设置</span>
          <span class="inline-flex h-8 items-center rounded-full border px-3.5 text-xs font-semibold" :class="contractHasTemplateChanges ? 'border-amber-200 bg-amber-50 text-amber-700' : 'border-blue-200 bg-blue-50 text-blue-700'">{{ contractSettingLabel }}</span>
          <div class="ml-auto flex items-center gap-2">
            <button v-if="editing && contractHasTemplateChanges" type="button" class="inline-flex h-8 items-center rounded-md border border-gray-200 bg-white px-3 text-xs font-semibold text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" title="恢复第二条至第七条的默认合同内容" @click="restoreContractTemplate">恢复模板</button>
            <button v-if="editing" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:border-blue-300 hover:bg-blue-100" @click="openContractEditor"><Pencil class="h-3.5 w-3.5" />修改合同</button>
          </div>
        </div>
        <div v-if="displayedContractType === '标准合同' && !workbenchContract" class="flex min-h-9 flex-wrap items-center gap-x-5 gap-y-2 border-t border-gray-100 pt-3">
          <span class="w-20 shrink-0 text-[13px] font-semibold text-gray-900">合同文件</span>
          <div class="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-ai-action="contract.pdf.preview"
              class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:border-blue-300 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="!pdfActionAvailable || pdfPreviewLoading || pdfExportLoading"
              @click="openPdfPreview"
            >
              <Loader2 v-if="pdfPreviewLoading" class="h-3.5 w-3.5 animate-spin" />
              <FileText v-else class="h-3.5 w-3.5" />
              {{ pdfPreviewLoading ? '生成中...' : '合同预览' }}
            </button>
            <button
              type="button"
              data-ai-action="contract.pdf.export"
              class="inline-flex h-8 items-center gap-1.5 rounded-md border border-gray-200 bg-white px-3 text-xs font-semibold text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
              :disabled="!pdfActionAvailable || pdfPreviewLoading || pdfExportLoading"
              @click="exportContractPdf"
            >
              <Loader2 v-if="pdfExportLoading" class="h-3.5 w-3.5 animate-spin" />
              <Download v-else class="h-3.5 w-3.5" />
              {{ pdfExportLoading ? '导出中...' : '导出合同' }}
            </button>
          </div>
          <p v-if="pdfPreviewError" class="basis-full pl-0 text-xs font-medium text-red-500 sm:pl-[100px]">{{ pdfPreviewError }}</p>
        </div>
      </div>
    </section>

    <component :is="workbenchContract ? 'details' : 'section'" data-field="attachments" data-ai-contract-section="attachments" class="rounded-lg border bg-white shadow-sm" :class="[workbenchContract ? 'px-4 py-3' : 'p-5', hasError('attachments') ? 'border-red-300 ring-2 ring-red-100' : 'border-gray-200']" :data-contract-stage="workbenchContract ? 'review' : undefined">
      <CrmWorkbenchContractStageTitle v-if="workbenchContract" :number="8" title="合同审核资料" description="核对必填信息、内部说明和签订合同附件。" :issues="workbenchProblems.review" />
      <div v-else class="mb-5 flex items-center gap-2"><Paperclip class="h-4 w-4 text-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">{{ referenceFields ? '合同审核资料' : '合同附件' }}</h4></div>
      <template v-if="workbenchContract">
        <ul v-if="workbenchRequiredIssues.length" class="workbench-contract-issues">
          <li v-for="issue in workbenchRequiredIssues" :key="issue">{{ issue }}</li>
        </ul>
        <p v-else class="workbench-contract-filled">合同草稿资料已填齐</p>
      </template>
      <div v-if="referenceFields && (!workbenchContract || showWorkbenchInternal)" class="mb-5 grid gap-4 md:grid-cols-[minmax(10rem,1fr)_minmax(0,3fr)]" :class="{ 'mt-3': workbenchContract }">
        <label class="block">
          <span class="mb-1.5 block text-xs text-gray-600">合同毛利</span>
          <input v-if="editing" :value="details.internal.grossProfit" type="number" min="-999999999999.99" max="999999999999.99" step="0.01" :class="inputClass" @input="updateDetailSection('internal', 'grossProfit', $event.target.value)" />
          <span v-else class="text-sm text-gray-800">{{ details.internal.grossProfit ?? '-' }}</span>
        </label>
        <label class="block">
          <span class="mb-1.5 block text-xs text-gray-600">合同审核内部说明</span>
          <textarea v-if="editing" :value="details.internal.reviewNote" rows="3" maxlength="5000" :class="textareaClass" @input="updateDetailSection('internal', 'reviewNote', $event.target.value)" />
          <span v-else class="whitespace-pre-wrap text-sm text-gray-800">{{ details.internal.reviewNote || '-' }}</span>
        </label>
      </div>
      <div v-else-if="!referenceFields" data-field="contractNo" class="mb-5 grid min-h-9 grid-cols-[80px_minmax(0,1fr)] items-center gap-5 border-b border-gray-100 pb-5" :class="hasError('contractNo') ? 'rounded-md border border-red-300 bg-red-50 p-3 ring-2 ring-red-100' : ''">
        <span class="text-[13px] font-semibold" :class="hasError('contractNo') ? 'text-red-600' : 'text-gray-900'">合同编号 <span v-if="contractRequiredMarks" class="text-red-500">*</span></span>
        <input v-if="editing" :value="details.contractNo" :class="fieldInputClass('contractNo', 'font-mono font-semibold')" aria-label="合同编号" @input="updateContractNo($event.target.value)" />
        <strong v-else class="font-mono text-sm text-gray-800">{{ details.contractNo || '-' }}</strong>
      </div>
      <div>
        <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h5 class="text-xs font-semibold" :class="hasError('attachments') ? 'text-red-600' : 'text-gray-700'">双方盖章版合同附件 <span v-if="contractRequiredMarks" class="text-red-500">*</span></h5>
          <span v-if="!workbenchContract || attachmentCanEdit" class="text-[11px] text-gray-400">支持拖动上传，单个文件不超过 10 MB</span>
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
          <div v-if="!workbenchContract || attachmentCanEdit" class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex min-w-0 items-center gap-2 text-xs text-gray-500"><Upload class="h-4 w-4 shrink-0 text-blue-500" /><span>{{ attachmentDragging ? '松开鼠标上传文件' : '将合同文件拖到这里，或点击右侧按钮选择' }}</span></div>
            <button v-if="attachmentCanEdit" ref="attachmentPickerButton" type="button" class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-60" data-ai-action="contract.attachment.select" :disabled="attachmentUploading" @click="openAttachmentPicker"><Loader2 v-if="attachmentUploading" class="h-3.5 w-3.5 animate-spin" /><Upload v-else class="h-3.5 w-3.5" />{{ attachmentUploading ? '上传中' : '选择附件' }}</button>
          </div>
          <p v-if="attachmentError" class="mt-2 text-xs font-medium text-red-500">{{ attachmentError }}</p>
          <div v-if="contractDetailAttachments.length" class="mt-3 divide-y divide-gray-100 rounded-md border border-gray-200 bg-white">
            <div v-for="attachment in contractDetailAttachments" :key="attachment.id" class="flex items-center gap-3 px-3 py-2.5">
              <FileText class="h-4 w-4 shrink-0 text-gray-400" />
              <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium text-gray-700" :title="attachment.name">{{ attachment.name }}</p><p v-if="attachment.size || attachment.uploadedAt" class="mt-0.5 text-[11px] text-gray-400">{{ [formatAttachmentSize(attachment.size), attachment.uploadedAt].filter(Boolean).join(' · ') }}</p></div>
              <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-blue-50 hover:text-blue-600" title="下载附件" @click="downloadContractAttachment(attachment)"><Download class="h-4 w-4" /></button>
              <button v-if="attachmentCanEdit" type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-red-50 hover:text-red-600" :aria-label="`删除附件：${attachment.name}`" :title="`删除附件：${attachment.name}`" aria-haspopup="dialog" data-ai-action="contract.attachment.delete.open" @click="requestRemoveContractDetailAttachment(attachment, $event)"><Trash2 class="h-4 w-4" /></button>
            </div>
          </div>
          <div v-else class="mt-3 rounded-md border border-gray-100 bg-white px-3 py-4 text-center text-xs text-gray-400">暂无合同附件</div>
        </div>
      </div>
    </component>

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
      <div
        v-if="contractEditorOpen"
        data-crm-overlay-root
        class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/45 p-3 sm:p-5"
        v-backdrop-dismiss="closeContractEditor"
      >
        <section data-crm-overlay-content role="dialog" aria-modal="true" aria-labelledby="contract-body-editor-title" class="flex max-h-[90vh] w-[min(1000px,94vw)] flex-col overflow-hidden rounded-md border border-gray-200 bg-white shadow-2xl" @click.stop>
          <header class="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-gray-100 px-5">
            <div class="min-w-0">
              <h3 id="contract-body-editor-title" class="truncate text-sm font-bold text-gray-900">修改合同</h3>
              <p class="mt-0.5 text-xs text-gray-400">合同正文（第二条至第七条）</p>
            </div>
            <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="关闭" @click="closeContractEditor"><X class="h-4 w-4" /></button>
          </header>
          <div class="min-h-0 flex-1 overflow-y-auto px-5 py-5">
            <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div class="flex items-center gap-2"><FileText class="h-4 w-4 text-blue-600" /><span class="text-xs text-gray-500">可直接修改条款，通过字段下拉插入合同信息</span></div>
              <button v-if="editing" type="button" class="h-8 rounded-md border border-gray-200 bg-white px-3 text-xs font-semibold text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" @click="resetAllSectionText">全部重置</button>
            </div>
            <div class="space-y-4">
              <div v-for="section in contractSectionDefinitions" :key="section.key" :data-field="contractSectionErrorAnchor(section.key)" class="rounded-md border border-gray-100 bg-gray-50/40 p-3" :class="contractSectionHasError(section.key) ? 'border-red-300 bg-red-50/50 ring-2 ring-red-100' : ''">
                <div class="mb-2 flex items-center justify-between gap-3">
                  <h5 class="text-xs font-semibold text-gray-700">{{ section.label }}</h5>
                  <span v-if="sectionHasOverride(section.key)" class="text-[11px] font-medium text-amber-600">已修改</span>
                </div>
                <CrmContractSectionEditor
                  v-if="editing"
                  :model-value="sectionHasOverride(section.key) ? details.sectionOverrides[section.key] : undefined"
                  :default-value="contractSectionDefaultTexts[section.key]"
                  :fields="contractSectionFields"
                  :placeholder="`请输入${section.label}内容`"
                  @update:model-value="updateSectionText(section.key, $event)"
                  @reset="resetSectionText(section.key)"
                />
                <div v-else class="whitespace-pre-wrap rounded-md border border-gray-100 bg-white px-3 py-3 text-sm leading-6 text-gray-700">{{ sectionText(section) || '-' }}</div>
              </div>
            </div>
          </div>
          <footer class="flex shrink-0 justify-end border-t border-gray-100 px-5 py-3">
            <button type="button" class="h-8 rounded-md bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700" @click="closeContractEditor">完成</button>
          </footer>
        </section>
      </div>
    </Teleport>

    <Teleport to="body">
      <div
        v-if="resetConfirmOpen"
        data-crm-overlay-root
        class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/55 p-4"
        role="dialog"
        aria-modal="true"
        aria-labelledby="contract-reset-confirm-title"
        v-backdrop-dismiss="cancelResetConfirm"
      >
        <section data-crm-overlay-content class="w-[min(430px,calc(100vw-32px))] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl" @click.stop>
          <div class="flex items-start gap-3">
            <div class="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-600"><FileText class="h-5 w-5" /></div>
            <div class="min-w-0">
              <h3 id="contract-reset-confirm-title" class="text-sm font-bold text-slate-900">{{ pendingResetAction?.type === 'all' ? '恢复合同模板' : '恢复默认内容' }}</h3>
              <p class="mt-1.5 text-xs leading-5 text-slate-500">{{ pendingResetAction?.type === 'all' ? '确认后将清除第二条至第七条的全部修改，恢复默认合同模板。' : '确认后将清除当前条款的修改，恢复该条款默认内容。' }}</p>
            </div>
          </div>
          <div class="mt-5 flex justify-end gap-2">
            <button type="button" class="h-9 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50" @click="cancelResetConfirm">取消</button>
            <button type="button" class="h-9 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700" @click="confirmResetAction">确认恢复</button>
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
              <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded border border-blue-100 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:bg-blue-100" @click="downloadPdfPreview"><Download class="h-4 w-4" />下载</button>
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
                    <td class="px-3 py-2.5"><strong class="block text-sm text-gray-800">{{ line.productName || '-' }}</strong><span class="mt-0.5 block text-[11px] text-gray-400">{{ line.productCode || '无编码' }} · {{ line.unit || '件' }}</span></td>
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
details[data-contract-stage] {
  min-width: 0;
  padding: 0 8px;
  border-left: 4px solid var(--contract-stage-color, #087f78);
  border-radius: 6px;
  box-shadow: none;
}
details[data-contract-stage][open] { padding-bottom: 8px; }
details[data-contract-stage] > summary { margin-inline: -8px; }
details[data-contract-stage][open] > summary { border-bottom: 1px solid #edf1f5; }
details[data-contract-stage="basic"], details[data-contract-stage="delivery"] { --contract-stage-color: #2563c9; }
details[data-contract-stage="products"], details[data-contract-stage="clauses"] { --contract-stage-color: #7154b5; }
details[data-contract-stage="fees"], details[data-contract-stage="review"] { --contract-stage-color: #ad6508; }
.workbench-contract-type {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 8px;
  overflow-x: auto;
  font-size: 12px;
}
.workbench-contract-radios { display: flex; gap: 5px; flex: 0 0 auto; white-space: nowrap; }
.workbench-contract-radios + .workbench-contract-radios { padding-left: 12px; border-left: 1px solid #dbe4ef; }
.workbench-contract-radios label {
  display: inline-flex;
  min-height: 29px;
  gap: 5px;
  align-items: center;
  padding: 4px 7px;
  border: 1px solid #dbe4ef;
  border-radius: 5px;
  cursor: pointer;
}
.workbench-contract-radios label:has(:checked) { border-color: #76bcb2; background: #e2f4ef; color: #065d59; font-weight: 650; }
.workbench-contract-radios label:has(:disabled) { cursor: default; }
.workbench-contract-radios input { accent-color: #087f78; }
details[data-contract-stage="products"] .contract-product-grid { min-width: 1000px; font-size: 11px; }
details[data-contract-stage="products"] :is(th, td) { padding: 4px; }
details[data-contract-stage="products"] th { color: #40586e; background: #eff4f9; white-space: nowrap; }
details[data-contract-stage="products"] :is(input, select) { min-height: 28px; height: 28px; padding: 4px 5px; }
details[data-contract-stage="products"] td[data-field$=".productName"],
details[data-contract-stage="products"] td[data-field$=".remark"] { min-width: 125px; }
.workbench-contract-issues { margin: 8px 0; padding-left: 16px; color: #923728; font-size: 12px; list-style: disc; }
.workbench-contract-filled { margin: 8px 0; padding: 2px 4px; border-radius: 4px; background: #dcf5e9; color: #116345; font-size: 11px; }

.contract-document-shell {
  min-height: 100%;
}

.contract-document-page {
  color: #1e293b;
}

.contract-document-field {
  display: block;
  min-width: 0;
}

.contract-document-field > span {
  display: block;
  margin-bottom: 4px;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
}

.contract-document-input {
  min-width: 0;
  width: 100%;
  border: 0;
  border-bottom: 1px solid #cbd5e1;
  background: transparent;
  padding: 5px 4px;
  color: #1e293b;
  font-size: 14px;
  outline: none;
}

.contract-document-input:focus,
.contract-document-textarea:focus,
.contract-document-cell-input:focus {
  border-color: #60a5fa;
  box-shadow: 0 1px 0 #60a5fa;
}

.contract-document-value {
  min-height: 30px;
  border-bottom: 1px solid #e2e8f0;
  padding: 5px 4px;
  color: #334155;
  font-size: 14px;
}

.contract-document-textarea {
  min-height: 32px;
  width: 100%;
  resize: vertical;
  border: 0;
  border-bottom: 1px solid #cbd5e1;
  background: transparent;
  padding: 5px 4px;
  color: #1e293b;
  font-size: 14px;
  line-height: 1.55;
  outline: none;
}

.contract-document-cell-input {
  min-width: 0;
  width: 100%;
  border: 0;
  background: transparent;
  padding: 6px 4px;
  color: #1e293b;
  outline: none;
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

input[type='number']::-webkit-inner-spin-button,
input[type='number']::-webkit-outer-spin-button {
  margin: 0;
  appearance: none;
}

input[type='number'] {
  appearance: textfield;
}
</style>
