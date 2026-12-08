<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from 'vue';
import { X } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { loadCrmDealers, loadCustomer, loadCustomers, updateOpportunityDuplicateReview, updateOpportunityQuickCards } from './crm-api_web.js';
import { opportunityStageCreateOptions } from './opportunity-stage-create_web.js';

const props = defineProps({
  stage: { type: String, required: true },
  draft: { type: Object, default: null },
  existing: { type: Object, default: null },
  canSave: Boolean,
  creatorId: { type: String, default: '' },
  creatorName: { type: String, default: '' },
  owners: { type: Array, required: true },
  ownersLoading: Boolean,
  directoryError: Boolean,
});
const emit = defineEmits(['close', 'saved', 'open-details', 'draft-changed', 'open-draft', 'draft-deleted', 'retry-directory']);

const buyerFields = [
  ['name', '单位名称', 'name'],
  ['taxNumber', '统一社会信用代码', 'taxNumber'],
  ['address', '注册地址', 'businessAddress'],
  ['phone', '联系电话', 'businessPhone'],
  ['bankName', '开户银行', 'bankName'],
  ['bankAccount', '银行账号', 'bankAccount'],
];
const config = computed(() => opportunityStageCreateOptions[props.stage]);
const bid = computed(() => props.stage === '挂网投标');
const award = computed(() => props.stage === '中标待签');
const failed = computed(() => props.stage === '失败/放弃');
const nextStage = computed(() => config.value.next);
const projectMonth = new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 7);
const initial = props.draft?.fields || props.existing?.fields || {};
const initialContract = initial.contractDetails || {};
const fields = reactive({
  name: initial.name ?? '',
  ourAmount: props.existing?.quotedAmount ?? initial.ourAmount ?? '',
  totalAmount: initial.totalAmount ?? '',
  date: bid.value ? initial.bidTime ?? '' : award.value ? initialContract.delivery?.date ?? '' : initial.projectTime || (props.existing ? '' : projectMonth),
  bidDate: initial.bidTime ?? '',
  orderType: initial.orderType ?? '',
  projectSituation: initial.projectSituation ?? '',
  leadSource: initial.leadSource ?? '',
  winRecord: asText(initial.winRecord),
  failureReason: asText(initial.failureReason),
});
const buyer = ref({ ...initialContract.buyerBusinessInfo });
const ownerId = ref(initial.ownerUserId || '');
let ownerSelected = false;
const dirty = ref(false);
const busy = ref(false);
const confirmOpen = ref(false);
const detailsAfterConfirm = ref(false);
const deleteOpen = ref(false);
const duplicateConfirm = ref(null);
const buyerLoading = ref(false);
const buyerError = ref('');
const error = ref('');
const duplicate = ref(null);
const duplicateFieldsChanged = ref(false);
const checking = ref(false);
const checkError = ref('');
const draft = ref(props.draft);
const readOnly = computed(() => props.existing?.item?.canEdit === false);
const moneyLocked = computed(() => !config.value.lead && props.existing?.hasQuotation === true);
const customerLocked = computed(() => moneyLocked.value && ['标前准备', '挂网投标', '中标待签'].includes(props.stage));
const phaseMissing = computed(() => draft.value?.phaseMissing || props.existing?.phaseMissing || []);
const review = computed(() => duplicate.value ? duplicate.value.review : duplicateFieldsChanged.value ? null : draft.value?.duplicateReview);
const pendingReview = computed(() => review.value?.status === 'pending');
const duplicateLevel = computed(() => duplicate.value?.level || review.value?.level);
const needsReview = computed(() => duplicateLevel.value === 'cross' && review.value?.status !== 'approved');
const duplicateMatches = computed(() => duplicate.value?.matches || review.value?.matches || []);
const deadline = computed(() => review.value?.deadlineAt
  ? new Date(review.value.deadlineAt).toLocaleString('zh-CN', { hour12: false }) : '');
const stageRequired = computed(() => !phaseMissing.value.length || failed.value);
const panel = ref(null);
const nameInput = ref(null);
const id = useId();
const ownerOptions = computed(() => {
  const options = props.owners.map(person => ({ value: person.userId, label: person.name }));
  if (initial.ownerUserId && !options.some(option => option.value === initial.ownerUserId)) {
    options.push({ value: initial.ownerUserId, label: initial.owner || '' });
  }
  return options;
});

watch(() => props.owners, owners => {
  if (ownerSelected || ownerId.value || props.existing) return;
  ownerId.value = owners.find(person => person.userId === props.creatorId)?.userId
    || (owners.length === 1 ? owners[0].userId : '');
}, { immediate: true });

function createPicker(id, name) {
  return { options: [], selected: id ? { id, name } : null, loading: false, error: '' };
}
const pickers = reactive({
  customer: createPicker(initial.customerId, initial.customerName),
  dealer: createPicker(initial.dealerCustomerId, initial.dealerCustomerName),
  signing: createPicker(initial.signingCustomerId, initial.signingCustomerName || initialContract.buyerName),
});
const timers = new Map();
const requests = new Map();

function pickerOptions(key) {
  const { options, selected } = pickers[key];
  return (selected && !options.some(item => item.id === selected.id) ? [selected, ...options] : options)
    .map(item => ({ value: item.id, label: item.name, description: [item.province, item.city].filter(Boolean).join(' / ') }));
}

function searchPicker(key, value) {
  const picker = pickers[key];
  const request = Symbol();
  requests.set(key, request);
  window.clearTimeout(timers.get(key));
  picker.loading = true;
  picker.error = '';
  timers.set(key, window.setTimeout(async () => {
    try {
      const q = value.trim();
      const rows = key === 'dealer'
        ? await loadCrmDealers({ q, limit: 60, lite: 1 })
        : (await loadCustomers({ reference: 1, referenceScope: 'opportunity', q, limit: 40, includeMeta: 0 })).customers;
      if (requests.get(key) !== request) return;
      picker.options = rows
        .filter(item => item.id && item.name && !item.deleted)
        .map(item => ({ ...item, id: String(item.id) }));
    } catch (cause) {
      if (requests.get(key) !== request) return;
      picker.options = [];
      picker.error = cause?.message || '搜索失败，请重试';
    } finally {
      if (requests.get(key) === request) picker.loading = false;
    }
  }, 180));
}

let buyerRequest = 0;
async function loadBuyer() {
  const selected = pickers.signing.selected;
  const request = ++buyerRequest;
  buyerError.value = '';
  buyerLoading.value = Boolean(selected);
  buyer.value = {};
  if (!selected) return;
  try {
    const customer = await loadCustomer(selected.id);
    if (request !== buyerRequest) return;
    buyer.value = Object.fromEntries(buyerFields.map(([key, , source]) => [
      key, customer?.[source] || (key === 'name' ? selected.name : ''),
    ]));
  } catch (cause) {
    if (request === buyerRequest) buyerError.value = cause?.message || '合同对象工商资料读取失败';
  } finally {
    if (request === buyerRequest) buyerLoading.value = false;
  }
}

function selectPicker(key, value) {
  const picker = pickers[key];
  if (picker.selected?.id === value) return;
  picker.selected = picker.options.find(item => item.id === value) || null;
  dirty.value = true;
  if (key === 'signing') loadBuyer();
}

function close() {
  if (busy.value) return;
  detailsAfterConfirm.value = false;
  if (dirty.value) confirmOpen.value = true;
  else emit('close');
}

function openDetails() {
  if (busy.value) return;
  if (!dirty.value) emit('open-details', props.existing.item);
  else {
    detailsAfterConfirm.value = true;
    confirmOpen.value = true;
  }
}

function discard() {
  if (detailsAfterConfirm.value) emit('open-details', props.existing.item);
  else emit('close');
}

function onKeydown(event) {
  if (event.defaultPrevented || confirmOpen.value || !panel.value) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    close();
    return;
  }
  if (event.key !== 'Tab') return;
  const controls = [...panel.value.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled)')]
    .filter(element => element.tabIndex >= 0 && element.getClientRects().length);
  const active = document.activeElement;
  if (!controls.length) {
    event.preventDefault();
    return;
  }
  const start = controls[0];
  const end = controls.at(-1);
  if (!panel.value.contains(active) || (event.shiftKey ? active === start : active === end)) {
    event.preventDefault();
    (event.shiftKey ? end : start).focus();
  }
}

function asPlainTextHtml(value) {
  const element = document.createElement('span');
  element.textContent = value.trim();
  return element.innerHTML;
}

function asText(value) {
  if (!value) return '';
  return new DOMParser().parseFromString(value, 'text/html').body.textContent || '';
}

function draftFields() {
  const customer = pickers.customer.selected;
  const owner = props.owners.find(person => person.userId === ownerId.value);
  const ourAmount = fields.ourAmount === '' ? '' : Number(fields.ourAmount);
  const totalAmount = config.value.total && fields.totalAmount !== '' ? Number(fields.totalAmount) : config.value.total ? '' : ourAmount;
  const result = {
    name: fields.name.trim(),
    customerId: customer?.id || '',
    customerName: customer?.name || '',
    ownerUserId: ownerId.value,
    owner: owner?.name || (initial.ownerUserId === ownerId.value ? initial.owner || '' : ''),
    amount: totalAmount,
    ourAmount,
    totalAmount,
  };
  if (!bid.value && !award.value) {
    const projectTime = fields.date.slice(0, 7);
    result.projectTime = projectTime;
    if (!props.existing) result.expectedCloseDate = projectTime ? `${projectTime}-01` : '';
  }
  if (failed.value) result.failureReason = asPlainTextHtml(fields.failureReason);
  else if (config.value.lead) result.leadSource = fields.leadSource.trim();
  else {
    result.orderType = fields.orderType;
    result.projectSituation = fields.projectSituation;
    result.dealerCustomerId = pickers.dealer.selected?.id || '';
    result.dealerCustomerName = pickers.dealer.selected?.name || '';
  }
  if (bid.value) {
    result.bidTime = fields.date;
    result.winRecord = asPlainTextHtml(fields.winRecord);
  }
  if (award.value) {
    if (phaseMissing.value.includes('投标日期')) result.bidTime = fields.bidDate;
    if (phaseMissing.value.includes('中标情况')) result.winRecord = asPlainTextHtml(fields.winRecord);
    result.signingCustomerId = pickers.signing.selected?.id || '';
    result.signingCustomerName = pickers.signing.selected?.name || '';
    const buyerBusinessInfo = Object.fromEntries(
      buyerFields.map(([key]) => [key, String(buyer.value[key] || '').trim()]),
    );
    result.contractDetails = {
      delivery: { date: fields.date },
      buyerName: buyerBusinessInfo.name || result.signingCustomerName,
      buyerBusinessInfo,
    };
  }
  return result;
}

const originalFields = draftFields();
function fieldsToSave() {
  const fields = draftFields();
  if (!props.existing || draft.value) return fields;
  return Object.fromEntries(Object.entries(fields).filter(([key, value]) => {
    if (moneyLocked.value && key === 'ourAmount') return false;
    return JSON.stringify(value) !== JSON.stringify(originalFields[key]);
  }));
}

let checkTimer;
let checkSequence = 0;
async function checkDuplicate(targetStage = '') {
  const sequence = ++checkSequence;
  window.clearTimeout(checkTimer);
  checkError.value = '';
  const fields = draftFields();
  const date = fields.projectTime || fields.bidTime || fields.contractDetails?.delivery?.date || initial.projectTime || initial.bidTime;
  if (!props.canSave || readOnly.value || (!draft.value && !props.existing) || failed.value || !fields.customerId || !date) {
    duplicate.value = null;
    checking.value = false;
    return { level: 'none' };
  }
  checking.value = true;
  try {
    const result = await updateOpportunityDuplicateReview({
      action: 'check', stage: props.stage, fields: fieldsToSave(),
      ...(targetStage ? { targetStage } : {}),
      ...(draft.value ? { draftId: draft.value.id } : { opportunityId: props.existing.item.id }),
    });
    if (sequence !== checkSequence) return null;
    duplicate.value = result;
    return result;
  } catch (cause) {
    if (sequence === checkSequence) checkError.value = cause?.message || '重复商机检查失败，请重试';
    return null;
  } finally {
    if (sequence === checkSequence) checking.value = false;
  }
}

watch([() => pickers.customer.selected?.id, () => fields.date, () => fields.name, ownerId], (_, previous) => {
  window.clearTimeout(checkTimer);
  checkSequence += 1;
  duplicate.value = null;
  if (previous.length) duplicateFieldsChanged.value = true;
  duplicateConfirm.value = null;
  checkTimer = window.setTimeout(checkDuplicate, 240);
}, { immediate: true });

function acceptDraft(next) {
  draft.value = next;
  duplicateFieldsChanged.value = false;
  dirty.value = false;
  emit('draft-changed', next);
}

async function save(action = 'save', confirmation = '') {
  if (!props.canSave || readOnly.value || (!draft.value && !props.existing) || busy.value || pendingReview.value || buyerLoading.value || buyerError.value) return;
  error.value = '';
  const fields = draftFields();
  if (action === 'save' && (!fields.name || !fields.customerId || !fields.ownerUserId || (award.value && stageRequired.value && !fields.signingCustomerId) || (failed.value && !fields.failureReason))) {
    error.value = '请填写必填项，并选择终端用户及负责业务员';
    return;
  }
  busy.value = true;
  await nextTick();
  panel.value?.focus({ preventScroll: true });
  try {
    const checked = await checkDuplicate(action === 'advanceDraft' ? nextStage.value : '');
    if (!checked) return;
    if (checked.level === 'self' && (!confirmation || confirmation !== checked.signature)) {
      duplicateConfirm.value = { action, signature: checked.signature };
      await nextTick();
      panel.value?.querySelector('[data-duplicate-confirm]')?.focus();
      return;
    }
    duplicateConfirm.value = null;
    if (action === 'submit' && checked.level !== 'cross') {
      error.value = '重复商机已变化，请重新核对后保存';
      return;
    }
    const id = draft.value?.id;
    const revision = draft.value?.revision ?? props.existing?.revision;
    const response = await updateOpportunityQuickCards({
      action: !draft.value && action === 'advanceDraft' ? 'advance' : action === 'submit' ? (draft.value ? 'saveDraft' : 'save') : action,
      ...(draft.value ? (action === 'save' ? { draftId: id } : { id }) : { opportunityId: props.existing.item.id }),
      revision,
      fields: fieldsToSave(),
      ...(confirmation ? { duplicateConfirmation: confirmation } : {}),
    });
    if (response.draft && response.duplicatePending && action !== 'submit'
      && (response.draft.stage !== props.stage || !draft.value)) {
      emit('draft-changed', response.draft);
      emit('open-draft', response.draft);
      return;
    }
    if (response.draft) acceptDraft(response.draft);
    if (action === 'submit' && response.draft) {
      const submitted = await updateOpportunityDuplicateReview({ action: 'submit', draftId: response.draft.id, revision: response.draft.revision });
      if (submitted.draft) acceptDraft(submitted.draft);
      await checkDuplicate();
      return;
    }
    if (response.item?.id) {
      if (id) emit('draft-deleted', id);
      emit('saved', { ...response.item, creatorName: response.item.creatorName || props.creatorName });
      return;
    }
    if (response.duplicatePending) {
      duplicate.value = { ...checked, review: response.draft?.duplicateReview };
    } else if (response.draft) emit('close');
    else throw new Error('商机保存失败');
  } catch (cause) {
    error.value = cause?.message || '商机保存失败，请重试';
  } finally {
    busy.value = false;
  }
}

async function deleteDraft() {
  if (!props.canSave || !draft.value || busy.value || pendingReview.value) return;
  busy.value = true;
  error.value = '';
  try {
    const { id, revision } = draft.value;
    await updateOpportunityQuickCards({ action: 'deleteDraft', id, revision });
    emit('draft-deleted', id);
    emit('close');
  } catch (cause) {
    error.value = cause?.message || '删除草稿失败';
  } finally {
    deleteOpen.value = false;
    busy.value = false;
  }
}

function markEdit(event) {
  if (event.target.getAttribute('role') !== 'combobox') dirty.value = true;
}

onMounted(() => {
  document.addEventListener('keydown', onKeydown);
  nameInput.value?.focus();
});
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown);
  for (const timer of timers.values()) window.clearTimeout(timer);
  requests.clear();
  buyerRequest += 1;
  window.clearTimeout(checkTimer);
  checkSequence += 1;
});
defineExpose({ hasPendingChanges: () => dirty.value, isBusy: () => busy.value });
</script>

<template>
  <Teleport to="body">
    <div class="stage-create-overlay" v-backdrop-dismiss="close">
      <section ref="panel" class="stage-create-dialog" role="dialog" aria-modal="true" :aria-labelledby="`${id}-title`" :inert="confirmOpen" tabindex="-1">
        <header>
          <div class="flex items-center gap-2.5">
            <h2 :id="`${id}-title`">{{ existing && !draft ? '商机卡片' : '填写商机' }}</h2>
            <span class="stage-create-badge">{{ stage }}</span>
          </div>
          <button type="button" class="stage-create-close" aria-label="关闭" :disabled="busy" @click="close">
            <X class="h-4 w-4" aria-hidden="true" />
          </button>
        </header>
        <form :id="id" class="stage-create-form" @input="markEdit" @submit.prevent="save()">
          <fieldset class="stage-create-grid" :disabled="busy || pendingReview || readOnly">
            <p v-if="phaseMissing.length && !failed" class="stage-create-notice is-wide">
              异常 · 待补充：{{ phaseMissing.join('、') }}<template v-if="draft && phaseMissing.includes('方案报价')">。保存为商机后可填写报价。</template>
            </p>
            <label class="stage-create-field is-wide">
              <span>商机名称</span>
              <input ref="nameInput" v-model="fields.name" type="text" maxlength="200" required />
            </label>
            <label class="stage-create-field" :class="{ 'is-wide': config.lead }">
              <span>{{ config.amount }}（元）</span>
              <input v-model="fields.ourAmount" type="number" min="0.01" max="999999999999" step="0.01" :disabled="moneyLocked" required />
            </label>
            <div v-if="!config.lead" class="stage-create-field stage-create-computed">
              <span>销售提成</span>
              <strong class="stage-create-commission">{{ moneyLocked || existing?.quotationUnavailable ? '' : '待方案报价' }}</strong>
            </div>
            <label v-if="config.total" class="stage-create-field is-wide">
              <span>项目总金额（元）</span>
              <input v-model="fields.totalAmount" type="number" min="0.01" max="999999999999" step="0.01" :required="stageRequired" />
            </label>
            <label class="stage-create-field" :class="{ 'is-wide': config.lead }">
              <span>{{ config.date || '预计项目时间' }}</span>
              <input v-model="fields.date" :type="config.date ? 'date' : 'month'" :min="config.date ? '1900-01-01' : '1900-01'" :max="config.date ? '9999-12-31' : '9999-12'" :required="stageRequired" />
            </label>
            <label v-if="!config.lead" class="stage-create-field">
              <span>业务属性</span>
              <select v-model="fields.orderType" aria-label="业务属性" :disabled="moneyLocked && !!fields.orderType" :required="stageRequired">
                <option value="">请选择</option>
                <option>产品销售</option>
                <option>项目销售</option>
              </select>
            </label>
            <template v-for="(label, key) in { customer: '终端用户', dealer: '经销商', signing: '合同对象' }" :key="key">
              <div v-if="key === 'customer' || (key === 'dealer' ? !config.lead : award)" class="stage-create-field is-wide">
                <span>{{ label }}</span>
                <CrmSearchableSelect
                  :model-value="pickers[key].selected?.id || ''"
                  :options="pickerOptions(key)"
                  :aria-label="label"
                  :placeholder="`请选择${label}`"
                  :search-placeholder="`搜索${label}`"
                  :loading="pickers[key].loading"
                  :disabled="busy || pendingReview || readOnly || (key === 'customer' && customerLocked)"
                  remote
                  @search="searchPicker(key, $event)"
                  @update:model-value="selectPicker(key, $event)"
                />
                <span v-if="pickers[key].error" class="stage-create-field-error" role="alert">{{ pickers[key].error }}</span>
              </div>
            </template>
            <label v-if="failed" class="stage-create-field is-wide">
              <span>失败/放弃原因</span>
              <input v-model="fields.failureReason" type="text" maxlength="200" required />
            </label>
            <label v-else-if="config.lead" class="stage-create-field is-wide">
              <span>线索来源</span>
              <input v-model="fields.leadSource" type="text" maxlength="128" />
            </label>
            <label v-if="award && phaseMissing.includes('投标日期')" class="stage-create-field is-wide">
              <span>投标日期</span>
              <input v-model="fields.bidDate" type="date" min="1900-01-01" max="9999-12-31" />
            </label>
            <label v-if="bid || (award && phaseMissing.includes('中标情况'))" class="stage-create-field is-wide">
              <span>中标情况</span>
              <input v-model="fields.winRecord" type="text" maxlength="200" placeholder="登记中标结果或未中标原因" />
            </label>
            <div v-if="award" class="stage-create-buyer is-wide">
              <label v-for="[key, label] in buyerFields" :key="key" class="stage-create-field">
                <span>{{ label }}</span>
                <input v-model="buyer[key]" type="text" maxlength="256" :disabled="buyerLoading || !pickers.signing.selected" :required="key === 'name' && stageRequired" />
              </label>
              <span v-if="buyerLoading" class="is-wide" role="status">正在读取合同对象工商资料…</span>
              <div v-if="buyerError" class="stage-create-field-error is-wide" role="alert">
                {{ buyerError }} <button type="button" @click="loadBuyer">重试</button>
              </div>
            </div>
            <div class="stage-create-field stage-create-computed">
              <span>商机填写人</span>
              <strong>{{ creatorName }}</strong>
            </div>
            <div class="stage-create-field">
              <span>负责业务员</span>
              <CrmSearchableSelect
                v-model="ownerId"
                :options="ownerOptions"
                :employee-directory="owners"
                :disabled="busy || ownersLoading || pendingReview || readOnly"
                aria-label="负责业务员"
                :placeholder="ownersLoading ? '正在读取人员…' : '请选择负责业务员'"
                search-placeholder="搜索业务员"
                empty-text="暂无可选业务员"
                @update:model-value="ownerSelected = true; dirty = true"
              />
              <div v-if="directoryError" class="stage-create-field-error" role="alert">
                业务员加载失败 <button type="button" @click="emit('retry-directory')">重试</button>
              </div>
            </div>
            <label v-if="!config.lead" class="stage-create-field is-wide">
              <span>项目情况</span>
              <select v-model="fields.projectSituation" aria-label="项目情况">
                <option value="">请选择</option>
                <option value="主动项目">主动</option>
                <option value="被动项目">被动</option>
              </select>
            </label>
            <div v-if="duplicateLevel === 'cross' || duplicateLevel === 'self'" class="stage-create-notice is-wide" aria-label="重复商机提醒" aria-live="polite">
              <strong v-if="pendingReview">已提交，等待领导确认</strong>
              <strong v-else-if="review?.status === 'approved'">领导已确认</strong>
              <strong v-else-if="needsReview">发现其他业务员的同年度商机，需领导确认</strong>
              <strong v-else>你已有相同终端用户的同年度商机</strong>
              <span v-if="duplicate?.periodLabel"> · {{ duplicate.periodLabel }}</span>
              <ul v-if="duplicateMatches.length">
                <li v-for="match in duplicateMatches" :key="match.id">
                  {{ [match.name, match.stage, match.ownerName, match.period].filter(Boolean).join(' · ') }}
                </li>
              </ul>
              <p v-if="duplicateLevel === 'cross' && review?.status !== 'approved'">
                {{ [review?.status === 'rejected' ? '领导已驳回' : '', deadline ? `截止 ${deadline}` : '', '7天内未获确认自动过期'].filter(Boolean).join(' · ') }}
              </p>
            </div>
            <div v-if="checkError" class="stage-create-field-error is-wide" role="alert">
              {{ checkError }} <button type="button" @click="checkDuplicate()">重新检查</button>
            </div>
            <p v-else-if="checking" class="stage-create-notice is-wide" role="status">正在检查同年度商机…</p>
          </fieldset>
        </form>
        <div v-if="error" class="stage-create-message" role="alert">{{ error }}</div>
        <div v-else-if="!canSave" class="stage-create-message" role="status">当前服务仅支持预览表单，更新后可保存。</div>
        <div v-if="deleteOpen" class="stage-create-confirm">
          <span>删除这张待填写卡片？</span>
          <button type="button" :disabled="busy" @click="deleteOpen = false">保留</button>
          <button type="button" :disabled="busy" @click="deleteDraft">确认删除</button>
        </div>
        <div v-if="duplicateConfirm" class="stage-create-confirm">
          <span>同一业务员在该年度已有相同终端用户的商机，是否继续保存？</span>
          <button type="button" :disabled="busy" @click="duplicateConfirm = null">继续修改</button>
          <button type="button" data-duplicate-confirm :disabled="busy" @click="save(duplicateConfirm.action, duplicateConfirm.signature)">确认继续保存</button>
        </div>
        <footer>
          <button v-if="existing && !draft" type="button" class="mr-auto" :disabled="busy" @click="openDetails">完整资料</button>
          <button v-if="draft" type="button" class="mr-auto" :disabled="busy || pendingReview" @click="deleteOpen = true">删除草稿</button>
          <button v-if="draft && !pendingReview" type="button" :disabled="busy" @click="save('saveDraft')">暂存</button>
          <button v-else type="button" :disabled="busy" @click="close">{{ draft || existing ? '关闭' : '取消' }}</button>
          <button v-if="nextStage && draft?.canAdvance !== false && !pendingReview && !needsReview && !readOnly" type="button" :title="`推进到${nextStage}`" :disabled="!canSave || busy || buyerLoading" @click="save('advanceDraft')">保存并推进</button>
          <button v-if="needsReview && !pendingReview && !readOnly" type="button" class="stage-create-submit" :disabled="busy || checking || buyerLoading" @click="save('submit')">提交领导确认</button>
          <button v-if="!pendingReview && !readOnly" type="submit" :form="id" class="stage-create-submit" :disabled="!canSave || busy || ownersLoading || buyerLoading || !!buyerError">
            {{ busy ? '保存中…' : '保存' }}
          </button>
        </footer>
      </section>
    </div>
  </Teleport>
  <PlatformUnsavedChangesDialog :open="confirmOpen" @cancel="confirmOpen = false" @confirm="discard" />
</template>

<style scoped>
.stage-create-overlay {
  position: fixed;
  inset: 0;
  z-index: 190;
  display: grid;
  place-items: center;
  padding: 16px;
  background: rgb(15 23 42 / 22%);
}
.stage-create-dialog {
  display: flex;
  flex-direction: column;
  width: min(520px, 100%);
  max-height: calc(100dvh - 32px);
  overflow: hidden;
  border: 1px solid var(--mj-border, #cbd5e1);
  border-radius: 8px;
  background: var(--mj-surface, #fff);
  color: var(--mj-text, #1f2937);
  box-shadow: 0 18px 54px rgb(15 23 42 / 20%);
}
.stage-create-dialog header,
.stage-create-dialog footer {
  display: flex;
  flex: none;
  align-items: center;
  padding: 12px 16px;
  border-color: var(--mj-border, #e5e7eb);
}
.stage-create-dialog header { justify-content: space-between; border-bottom-width: 1px; }
.stage-create-dialog h2 { font-size: 16px; font-weight: 700; }
.stage-create-badge { border-radius: 4px; padding: 2px 7px; background: #eff6ff; color: #1d4ed8; font-size: 11px; }
.stage-create-dialog footer { justify-content: flex-end; gap: 8px; border-top-width: 1px; }
.stage-create-form { min-height: 0; overflow-y: auto; overscroll-behavior: contain; padding: 14px 16px; }
.stage-create-grid,
.stage-create-buyer { display: grid; min-width: 0; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.stage-create-buyer { gap: 9px 12px; border-radius: 4px; padding: 10px; background: #f8fafc; font-size: 12px; }
.is-wide { grid-column: 1 / -1; }
.stage-create-field { display: flex; min-width: 0; flex-direction: column; gap: 5px; }
.stage-create-field > span { color: var(--mj-muted, #64748b); font-size: 12px; line-height: 16px; }
.stage-create-field > :is(input, select) {
  width: 100%;
  height: 34px;
  min-width: 0;
  border: 1px solid var(--mj-border, #d1d5db);
  border-radius: 4px;
  padding: 4px 8px;
  background: var(--mj-surface, #fff);
  font-size: 13px;
}
.stage-create-field > :is(input, select):disabled { background: #f8fafc; }
.stage-create-computed strong { display: flex; align-items: center; min-height: 34px; font-size: 13px; font-weight: 500; }
.stage-create-commission { color: var(--mj-muted, #64748b); }
.stage-create-dialog :is(header, footer, .stage-create-confirm) button,
.stage-create-buyer button,
.stage-create-field-error button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 30px;
  border: 1px solid var(--mj-border, #d1d5db);
  border-radius: 4px;
  padding: 4px 12px;
  font-size: 12px;
  white-space: nowrap;
}
.stage-create-dialog header .stage-create-close { width: 30px; border-color: transparent; padding: 4px; color: var(--mj-muted, #64748b); }
.stage-create-dialog button:hover:not(:disabled) { background: #f1f5f9; }
.stage-create-dialog footer .stage-create-submit { border-color: var(--mj-primary, #2563eb); background: var(--mj-primary, #2563eb); color: #fff; }
.stage-create-dialog footer .stage-create-submit:hover:not(:disabled) { background: #1d4ed8; }
.stage-create-dialog button:disabled { cursor: not-allowed; opacity: .5; }
.stage-create-dialog :is(button, input, select):focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 1px; }
.stage-create-field .stage-create-field-error,
.stage-create-field-error,
.stage-create-message { color: #b91c1c; font-size: 12px; }
.stage-create-message { padding: 8px 16px; background: #fff1f2; }
.stage-create-message[role='status'] { background: #fffbeb; color: #92400e; }
.stage-create-notice,
.stage-create-confirm { padding: 8px 12px; background: #fffbeb; color: #92400e; font-size: 12px; }
.stage-create-notice ul { margin-top: 4px; }
.stage-create-confirm { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.stage-create-confirm button { background: white; }
</style>
