<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId } from 'vue';
import { X } from '@lucide/vue';
import { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';
import PlatformUnsavedChangesDialog from '@platform-ui/PlatformUnsavedChangesDialog.vue';
import CrmContractReviewForm from './CrmContractReviewForm_web.vue';
import CrmHistoricalContractOutput from './CrmHistoricalContractOutput_web.vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import { loadCrmDealers, loadCustomers, saveHistoricalContract, saveHistoricalContractDraft, updateOpportunityDuplicateReview } from './crm-api_web.js';

const props = defineProps({
  canSave: Boolean,
  workbench: Boolean,
  existingDraft: { type: Object, default: null },
  ownerUserId: { type: String, default: '' },
  owner: { type: String, default: '' },
});
const emit = defineEmits(['close', 'saved', 'draft-changed']);
const id = useId();
const requestId = props.existingDraft?.requestId || crypto.randomUUID();
const savedDraft = ref(props.existingDraft);
const duplicateConfirmation = ref('');
const panel = ref(null);
const projectInput = ref(null);
const form = ref(null);
const busy = ref(false);
const editing = ref(!props.workbench || !props.existingDraft);
const confirmClose = ref(false);
const confirmCancel = ref(false);
const confirmComplete = ref(false);
const output = ref(null);
let outputTrigger = null;
const error = ref('');
const message = ref('');
const fieldErrors = ref(new Set());
const draft = reactive({
  name: '', customerId: '', customerName: '', dealerCustomerId: '', dealerCustomerName: '', orderType: '',
  contractType: '标准合同', signingCompany: '', sellerName: '', contractSigningDate: '',
  ownerUserId: props.ownerUserId, owner: props.owner, ourAmount: '', totalAmount: '',
  contractAttachment: [], auxiliaryExpenses: [], contractDetails: { buyerType: '其他' },
  ...(props.existingDraft?.fields || {}),
});
const initialSnapshot = ref('');
const snapshot = () => JSON.stringify(draft);
const hasPendingChanges = () => Boolean(initialSnapshot.value && initialSnapshot.value !== snapshot());
const savingDisabled = computed(() => !props.canSave || busy.value);
const waitingForReview = computed(() => savedDraft.value?.duplicateReview?.status === 'pending');
const needsReview = computed(() => savedDraft.value?.duplicateReview?.canSubmit === true);
const writable = computed(() => editing.value && !busy.value && !waitingForReview.value);
const isBusy = () => busy.value || Boolean(props.workbench && form.value?.isUploading());
const selection = (id, name) => ({ items: [], selected: id ? { id, name } : null, loading: false, error: '' });
const choices = reactive({
  customer: selection(draft.customerId, draft.customerName),
  dealerCustomer: selection(draft.dealerCustomerId, draft.dealerCustomerName),
});
const searches = new Map();
const timers = new Map();

function options(key) {
  const { items, selected } = choices[key];
  return (selected && !items.some(item => item.id === selected.id) ? [selected, ...items] : items)
    .map(item => ({ value: item.id, label: item.name, description: [item.province, item.city].filter(Boolean).join(' / ') }));
}

function search(key, keyword) {
  const state = choices[key];
  const request = Symbol();
  searches.set(key, request);
  clearTimeout(timers.get(key));
  state.loading = true;
  state.error = '';
  timers.set(key, window.setTimeout(async () => {
    try {
      const q = keyword.trim();
      const rows = key === 'dealerCustomer'
        ? await loadCrmDealers({ q, limit: 40, lite: 1 })
        : (await loadCustomers({ q, reference: 1, referenceScope: 'opportunity', limit: 40, includeMeta: 0 })).customers;
      if (searches.get(key) === request) state.items = rows.filter(row => row.id && row.name && !row.deleted).map(row => ({ ...row, id: String(row.id) }));
    } catch (cause) {
      if (searches.get(key) === request) state.error = cause?.message || '客户搜索失败';
    } finally {
      if (searches.get(key) === request) state.loading = false;
    }
  }, 180));
}

function select(key, value) {
  const state = choices[key];
  const item = state.items.find(row => row.id === value);
  state.selected = item || null;
  draft[`${key}Id`] = item?.id || '';
  draft[`${key}Name`] = item?.name || '';
  draft[`${key}Province`] = item?.province || '';
  draft[`${key}City`] = item?.city || '';
}

function updateField(key, value) {
  draft[key] = value;
  if (key === 'ourAmount') draft.totalAmount = value;
}

function payload() {
  const details = draft.contractDetails;
  return {
    ...draft, requestId, revision: savedDraft.value?.revision,
    contractNo: details.contractNo,
    contractAttachment: details.attachments?.length ? details.attachments : draft.contractAttachment,
  };
}

function keepDraft(next) {
  savedDraft.value = next;
  initialSnapshot.value = snapshot();
  emit('draft-changed', next);
}

async function saveDraft(submitApproval = false) {
  if (savingDisabled.value || waitingForReview.value || isBusy() || !submitApproval && !writable.value) return;
  busy.value = true;
  error.value = '';
  message.value = '';
  try {
    const result = await saveHistoricalContractDraft(payload());
    if (!result.draft?.id) throw new Error('合同草稿保存失败');
    keepDraft(result.draft);
    if (props.workbench) editing.value = false;
    if (submitApproval) {
      const data = await updateOpportunityDuplicateReview({ action: 'submit', draftId: result.draft.id, revision: result.draft.revision });
      if (data.draft) keepDraft({ ...result.draft, ...data.draft, requestId });
    }
    if (!props.workbench) message.value = submitApproval ? '已提交领导确认' : '合同草稿已保存';
  } catch (cause) {
    error.value = cause?.message || '合同草稿保存失败';
  } finally {
    busy.value = false;
  }
}

function missingFields() {
  const details = draft.contractDetails;
  const products = details.productLines || [];
  const checks = [
    ['name', '项目名称', draft.name.trim()],
    ['customerId', '终端用户', draft.customerId],
    ['dealerCustomerId', '经销商', draft.dealerCustomerId],
    ['buyerName', '签约客户', details.buyerSourceId],
    ['sellerName', '签约单位', draft.signingCompany || draft.sellerName],
    ['orderType', '业务属性', draft.orderType],
    ['contractNo', '合同编号', details.contractNo?.trim()],
    ['contractSigningDate', '原签订日期', draft.contractSigningDate],
    ['delivery.date', '交付日期', details.delivery?.date],
    ['productLines', '产品明细及正数单价', products.length && products.every(row => row.productName && row.unit && Number(row.salePrice) > 0 && Number(row.quantity) > 0)],
    ['attachments', '已签合同原件附件', details.attachments?.length || draft.contractAttachment.length],
  ];
  return checks.filter(([, , value]) => !value);
}

function validate(complete = false) {
  const missing = missingFields();
  fieldErrors.value = new Set(missing.map(([key]) => key));
  error.value = '';
  message.value = missing.length ? `待完善 ${missing.map(([, label]) => label).join('、')}` : '必填资料已齐全';
  if (complete && !missing.length) confirmComplete.value = true;
  if (complete && missing.length && props.workbench) {
    const field = panel.value?.querySelector(`[data-field="${missing[0][0]}"]`);
    const section = field?.closest('details');
    if (section) section.open = true;
    field?.scrollIntoView({ block: 'center' });
  } else if (complete && missing[0]?.[0] === 'attachments') form.value?.setWorkspaceTab('signing');
}

async function submit(signature = '') {
  if (savingDisabled.value || waitingForReview.value || isBusy()) return;
  busy.value = true;
  error.value = '';
  try {
    const result = await saveHistoricalContract({
      ...payload(),
      ...(signature ? { duplicateConfirmation: signature } : {}),
    });
    if (!result.opportunity?.id) throw new Error('补录保存失败');
    emit('saved', result.opportunity);
  } catch (cause) {
    if (cause.data?.draft) keepDraft(cause.data.draft);
    duplicateConfirmation.value = cause.data?.level === 'self' ? cause.data.signature || '' : '';
    error.value = cause?.message || '补录保存失败';
  } finally {
    busy.value = false;
    confirmComplete.value = false;
  }
}

function close() {
  if (isBusy() || output.value) return;
  if (confirmComplete.value) confirmComplete.value = false;
  else if (hasPendingChanges()) confirmClose.value = true;
  else emit('close');
}

function finishEditing() {
  const saved = JSON.parse(initialSnapshot.value);
  for (const key of Object.keys(draft)) if (!Object.hasOwn(saved, key)) delete draft[key];
  Object.assign(draft, saved);
  for (const key of Object.keys(choices)) choices[key].selected = selection(draft[`${key}Id`], draft[`${key}Name`]).selected;
  error.value = message.value = duplicateConfirmation.value = '';
  fieldErrors.value = new Set();
  confirmCancel.value = false;
  editing.value = false;
}

function cancelEditing() {
  if (isBusy()) return;
  if (hasPendingChanges()) confirmCancel.value = true;
  else finishEditing();
}

function openOutput(mode, event) {
  if (!props.canSave || busy.value || output.value) return;
  outputTrigger = event.currentTarget;
  output.value = { mode, payload: payload() };
}

function closeOutput() {
  output.value = null;
  nextTick(() => outputTrigger?.focus());
}

function keydown(event) {
  if (event.defaultPrevented || confirmClose.value || confirmCancel.value || output.value || !panel.value) return;
  if (props.workbench && !panel.value.contains(event.target)) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    event.stopPropagation();
    close();
  }
  if (props.workbench || event.key !== 'Tab' || document.activeElement?.closest('[data-crm-overlay-root]')) return;
  const controls = [...panel.value.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]')]
    .filter(node => node.tabIndex >= 0 && node.getClientRects().length);
  if (!controls.length) return;
  const first = controls[0];
  const last = controls.at(-1);
  if (!panel.value.contains(document.activeElement) || (event.shiftKey ? document.activeElement === first : document.activeElement === last)) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  }
}

onMounted(async () => {
  document.addEventListener('keydown', keydown);
  await nextTick();
  initialSnapshot.value = snapshot();
  if (writable.value) projectInput.value?.focus({ preventScroll: props.workbench });
  else panel.value?.querySelector('header button')?.focus({ preventScroll: props.workbench });
});
onBeforeUnmount(() => {
  document.removeEventListener('keydown', keydown);
  searches.clear();
  for (const timer of timers.values()) clearTimeout(timer);
});
defineExpose({ hasPendingChanges, isBusy });
</script>

<template>
  <Teleport to="body" :disabled="workbench">
    <div class="historical-contract-overlay" :class="{ 'is-workbench': workbench }" v-backdrop-dismiss="() => { if (!workbench) close(); }">
      <section ref="panel" class="historical-contract-dialog" :role="workbench ? 'region' : 'dialog'" :aria-modal="workbench ? undefined : 'true'" :aria-labelledby="`${id}-title`" :inert="confirmClose || confirmCancel">
        <header>
          <h2 :id="`${id}-title`">补录已签合同</h2>
          <span>{{ draft.name }}</span>
          <button type="button" aria-label="关闭补录已签合同" :disabled="isBusy()" @click="close"><X class="h-4 w-4" aria-hidden="true" /></button>
        </header>
        <div class="historical-contract-content">
          <CrmContractReviewForm
            ref="form"
            :record="draft"
            :editing="writable"
            :workbench-contract="workbench"
            :historical-request-id="requestId"
            :attachments-disabled="!canSave || waitingForReview"
            :field-errors="fieldErrors"
            :show-contract-stage="false"
            creating
            standalone-contract
            snapshot-buyer
            @update-field="updateField"
          >
            <template #opportunity-binding>
              <label class="historical-contract-field" data-field="name">
                <span>项目名称</span>
                <input ref="projectInput" v-model="draft.name" maxlength="200" :disabled="!writable" />
              </label>
              <label class="historical-contract-field" data-field="orderType">
                <span>业务属性</span>
                <select v-model="draft.orderType" aria-label="业务属性" :disabled="!writable">
                  <option value="">请选择</option>
                  <option>产品销售</option>
                  <option>项目销售</option>
                </select>
              </label>
              <div v-for="(label, key) in { customer: '终端用户', dealerCustomer: '经销商' }" :key="key" :data-field="`${key}Id`" class="historical-contract-field">
                <span>{{ label }}</span>
                <CrmSearchableSelect
                  :model-value="draft[`${key}Id`]"
                  :options="options(key)"
                  :aria-label="label"
                  :placeholder="`请选择${label}`"
                  :loading="choices[key].loading"
                  :disabled="!writable"
                  remote
                  @search="search(key, $event)"
                  @update:model-value="select(key, $event)"
                />
                <p v-if="choices[key].error" class="text-xs text-red-700" role="alert">{{ choices[key].error }}</p>
              </div>
            </template>
          </CrmContractReviewForm>
        </div>
        <p v-if="error" class="historical-contract-alert" role="alert">{{ error }}</p>
        <p v-else-if="!canSave" class="historical-contract-alert" role="status">当前服务仅支持预览，更新后可补录。</p>
        <p v-else-if="waitingForReview || message" class="historical-contract-alert" role="status">{{ waitingForReview ? '已提交，等待领导确认' : message }}</p>
        <div v-if="duplicateConfirmation" class="historical-contract-alert flex flex-wrap items-center gap-2" role="status">
          同一业务员已有同年度的相同终端用户商机。
          <button type="button" :disabled="busy" @click="duplicateConfirmation = ''">继续修改</button>
          <button type="button" :disabled="busy" class="historical-contract-primary" @click="submit(duplicateConfirmation)">确认继续补录</button>
        </div>
        <div v-if="confirmComplete" class="historical-contract-alert flex flex-wrap items-center gap-2" role="status">
          确认已核对双方签订的合同编号、原签订日期和原件附件。完成后计入已签合同。
          <button type="button" :disabled="busy" @click="confirmComplete = false">继续修改</button>
          <button type="button" :disabled="busy" class="historical-contract-primary" @click="submit()">确认补录</button>
        </div>
        <footer>
          <button type="button" :disabled="busy" @click="validate()">风险项校验</button>
          <button v-if="!workbench || editing" type="button" :disabled="savingDisabled || waitingForReview || isBusy()" @click="saveDraft()">保存合同草稿</button>
          <button v-else-if="canSave && !waitingForReview" type="button" :disabled="isBusy()" @click="editing = true">编辑合同</button>
          <button type="button" :disabled="savingDisabled" @click="openOutput('preview', $event)">合同预览</button>
          <button type="button" :disabled="savingDisabled" @click="openOutput('export', $event)">合同导出</button>
          <button v-if="!workbench || editing" type="button" :disabled="isBusy()" class="ml-auto" @click="workbench ? cancelEditing() : close()">取消</button>
          <button v-if="needsReview" type="button" :disabled="savingDisabled || waitingForReview || isBusy() || workbench && hasPendingChanges()" class="historical-contract-primary" @click="saveDraft(true)">提交领导确认</button>
          <button v-else type="button" :disabled="savingDisabled || confirmComplete || waitingForReview || isBusy() || workbench && hasPendingChanges()" class="historical-contract-primary" @click="validate(true)">{{ busy ? '补录中…' : '补录完成' }}</button>
        </footer>
      </section>
    </div>
  </Teleport>
  <CrmHistoricalContractOutput v-if="output" :mode="output.mode" :payload="output.payload" @close="closeOutput" />
  <PlatformUnsavedChangesDialog :open="confirmClose" @cancel="confirmClose = false" @confirm="emit('close')" />
  <PlatformUnsavedChangesDialog v-if="workbench" :open="confirmCancel" @cancel="confirmCancel = false" @confirm="finishEditing" />
</template>

<style scoped>
.historical-contract-overlay { position: fixed; inset: 0; z-index: 190; display: grid; place-items: center; padding: 16px; background: rgb(15 23 42 / 33%); }
.historical-contract-overlay.is-workbench { position: static; display: block; padding: 0; background: transparent; }
.historical-contract-dialog { display: flex; flex-direction: column; width: min(1180px, 100%); height: calc(100dvh - 40px); overflow: hidden; border: 1px solid #cbd5e1; border-radius: 8px; background: white; color: #334155; }
.is-workbench .historical-contract-dialog { width: 100%; height: auto; border: 0; border-radius: 0; }
.historical-contract-dialog header, .historical-contract-dialog footer { display: flex; flex: none; align-items: center; gap: 12px; padding: 10px 14px; border-color: #e2e8f0; }
.historical-contract-dialog header { border-bottom-width: 1px; }
.historical-contract-dialog h2 { font-size: 16px; font-weight: 700; white-space: nowrap; }
.historical-contract-dialog header span { flex: 1; overflow: hidden; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.historical-contract-dialog header button { background: #f1f5f9; }
.historical-contract-content { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; padding: 14px; background: #f8fafc; }
.historical-contract-dialog footer { border-top-width: 1px; }
.is-workbench .historical-contract-content { overflow: visible; padding: 0; }
.is-workbench .historical-contract-dialog :is(header, footer) { gap: 6px 9px; padding: 7px 9px; }
.is-workbench .historical-contract-dialog footer { flex-wrap: wrap; }
.is-workbench .historical-contract-dialog h2 { font-size: 14px; }
.historical-contract-dialog :is(header, footer, .historical-contract-alert) button { display: inline-flex; align-items: center; justify-content: center; min-height: 30px; border: 1px solid #cbd5e1; border-radius: 4px; padding: 4px 10px; font-size: 12px; }
.historical-contract-dialog button.historical-contract-primary { border-color: #2563eb; background: #2563eb; color: white; }
.historical-contract-dialog button:disabled { cursor: not-allowed; opacity: .5; }
.historical-contract-field { display: flex; min-width: 0; flex-direction: column; gap: 5px; padding: 8px 0; border-bottom: 1px solid #e2e8f0; }
.historical-contract-field > span { font-size: 12px; color: #64748b; }
.historical-contract-field > :is(input, select) { width: 100%; min-width: 0; height: 33px; border: 1px solid #cbd5e1; border-radius: 5px; padding: 4px 8px; font-size: 13px; }
.historical-contract-alert { padding: 8px 14px; background: #fffbeb; color: #92400e; font-size: 12px; }
</style>
