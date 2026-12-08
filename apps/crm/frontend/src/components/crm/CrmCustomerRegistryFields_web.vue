<script setup>
import { computed, onBeforeUnmount, ref, useId, watch } from 'vue';
import { apiPost } from '@/api';
import CrmSearchableSelect from './CrmSearchableSelect.vue';
import CrmBusinessRegistryLookup from './CrmBusinessRegistryLookup_web.vue';
import { customerCreditWarning, customerRegistryErrors } from './customer-registry-validation_web.js';

const props = defineProps({ name: { type: String, default: '' }, savedName: { type: String, default: '' }, modelValue: { type: Object, default: null }, editing: Boolean, mobile: Boolean, badgesInHeader: Boolean, identityLocked: Boolean, nameHintsVisible: Boolean, customerId: { type: String, default: '' }, savedProfile: { type: Object, default: null }, showErrors: Boolean });
const emit = defineEmits(['update:modelValue', 'update:name']);
const fieldId = useId();
const profile = computed(() => props.modelValue || { source: 'registry', creditNo: '', verificationStatus: 'unverified', revision: 0 });
const sourceOptions = [{ value: 'registry', label: '工商客户' }, { value: 'manual', label: '自拟客户' }];
const keyword = ref('');
const pages = ref([]);
const latest = ref(null);
const busy = ref(false);
const error = ref('');
const pending = ref(null);
let generation = 0;
const loadingMore = computed(() => busy.value && pages.value.length > 0);
const searching = computed(() => busy.value && !pages.value.length);
const result = computed(() => pages.value.length ? { ...pages.value[0], companies: pages.value.flatMap(page => page.companies || []) } : latest.value);
const selected = computed(() => props.name && (profile.value.selectionToken || props.modelValue?.verificationStatus === 'verified') ? { ...profile.value, name: props.name } : null);
const hasMore = computed(() => Boolean(pages.value.at(-1)?.hasMore) && !pending.value);
const verified = computed(() => profile.value.verificationStatus === 'verified');
const canEditIdentity = computed(() => props.editing && !props.identityLocked);
const nameInputFocused = ref(false);
const validationErrors = computed(() => canEditIdentity.value && props.showErrors ? customerRegistryErrors(props.modelValue, props.savedProfile, props.name, props.savedName) : {});
// Desktop-only field hint; phone layout and interactions remain unchanged.
const creditWarning = computed(() => props.mobile ? '' : customerCreditWarning(profile.value.creditNo));

function update(values) { emit('update:modelValue', { ...profile.value, ...values }); }
function resetQuery() { generation++; busy.value = false; pages.value = []; latest.value = null; error.value = ''; pending.value = null; }
function setSource(value) {
  if (busy.value || value === profile.value.source) return;
  resetQuery();
  // Keep the desktop name as the search seed, not as a verified selection.
  // The cleared proof below still requires choosing an actual registry result.
  if (value === 'registry') {
    if (props.mobile) emit('update:name', ''); // Preserve the existing phone flow.
    else keyword.value = props.name || '';
  }
  update({ source: value, verificationStatus: 'unverified', selectionToken: '', ...(value === 'registry' ? { creditNo: '' } : {}) });
}
function editName(value) {
  emit('update:name', value);
  update({ creditNo: profile.value.source === 'registry' ? '' : profile.value.creditNo, selectionToken: '', verificationStatus: 'unverified' });
}
function selectCompany(company) {
  if (!company) return;
  emit('update:name', company.name);
  update({ creditNo: company.creditNo, selectionToken: company.selectionToken, verificationStatus: company.verificationStatus });
}
function handleNameFocus(event) {
  if (event.target?.matches('input')) nameInputFocused.value = true;
}
function handleNameBlur(event) {
  if (event.target?.matches('input')) nameInputFocused.value = false;
}
function newId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}
async function query({ more = false, refresh = false } = {}) {
  if (busy.value || !canEditIdentity.value) return;
  const term = more ? pages.value[0]?.keyword : keyword.value.trim();
  if (!term && !refresh) return;
  const page = more ? pages.value.at(-1)?.nextPageNum : 1;
  if (more && (!page || page > 100)) return;
  const signature = `${term}|${page}`;
  let request = pending.value;
  if (!refresh && request?.signature !== signature) request = { keyword: term, pageNum: page, pageSize: 20, queryRequestId: newId(), signature };
  if (!request) return;
  pending.value = request;
  const version = ++generation;
  busy.value = true;
  error.value = '';
  if (!more && !refresh) { pages.value = []; latest.value = null; }
  try {
    const value = await apiPost(`/api/crm/customer-registry/${refresh ? 'queries/get' : 'search'}`, {
      keyword: request.keyword, pageNum: request.pageNum, queryRequestId: request.queryRequestId, customerId: props.customerId,
    }, { timeoutMs: 48000 });
    if (version !== generation || !canEditIdentity.value) return;
    latest.value = value;
    if (['succeeded', 'empty'].includes(value.status)) {
      if (!pages.value.some(item => item.queryRequestId === value.queryRequestId)) pages.value.push(value);
    }
    if (value.status !== 'running') pending.value = null;
    if (value.status === 'failed') error.value = value.message || '查询失败，请重试';
  } catch (reason) {
    if (version === generation) error.value = reason.message || '查询失败，请检查原查询结果';
  } finally {
    if (version === generation) busy.value = false;
  }
}
watch(() => [props.editing, props.customerId], () => { resetQuery(); keyword.value = props.name || ''; }, { immediate: true });
watch(() => props.name, value => { keyword.value = value || ''; });
watch(canEditIdentity, active => { if (!active) nameInputFocused.value = false; });
watch(() => profile.value.source, () => { nameInputFocused.value = false; });
onBeforeUnmount(resetQuery);
</script>

<template>
  <div class="min-w-0" :class="{ 'customer-registry-mobile': mobile }" data-testid="customer-registry-fields" data-customer-field="registryProfile">
    <div class="grid min-w-0 grid-cols-2 gap-x-8 gap-y-3">
      <div v-if="editing || mobile || !badgesInHeader" class="col-span-2 flex min-w-0 items-end justify-between gap-3">
        <div class="min-w-0" :class="mobile ? 'flex-1' : 'w-32'">
          <p class="mb-1 text-xs text-gray-400">客户类型 <span class="text-red-500" aria-hidden="true">*</span></p>
          <select v-if="canEditIdentity && mobile" :value="profile.source" :disabled="busy" required :aria-invalid="Boolean(validationErrors.source)" aria-label="客户类型" class="w-full rounded-md border border-gray-200 bg-white px-2 text-gray-800 outline-none focus:border-blue-400" @change="setSource($event.target.value)">
            <option v-for="option in sourceOptions" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
          <CrmSearchableSelect v-else-if="canEditIdentity" :model-value="profile.source" :options="sourceOptions" :clearable="false" :disabled="busy" :invalid="Boolean(validationErrors.source)" size="large" aria-label="客户类型" @update:model-value="setSource" />
          <div v-else class="py-1">
            <span data-testid="customer-type-badge" class="inline-flex items-center rounded-full border px-2.5 py-1 text-xs font-medium" :class="profile.source === 'manual' ? 'border-orange-200 bg-orange-50 text-orange-700' : 'border-blue-200 bg-blue-50 text-blue-700'">{{ profile.source === 'manual' ? '自拟客户' : '工商客户' }}</span>
          </div>
          <p v-if="validationErrors.source" role="alert" class="mt-1 text-xs text-red-600">{{ validationErrors.source }}</p>
        </div>
        <div v-if="mobile || $slots['identity-action']" class="mb-1 flex shrink-0 items-center gap-2">
          <span v-if="mobile" role="status" class="rounded-md border px-2 py-1 text-xs" :class="verified ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-amber-200 bg-amber-50 text-amber-700'">{{ verified ? '已核验客户' : '未核验客户' }}</span>
          <slot v-if="!mobile" name="identity-action" />
        </div>
      </div>
      <div class="min-w-0" :class="mobile ? 'col-span-2' : 'relative'" data-customer-name-field>
        <CrmBusinessRegistryLookup v-if="canEditIdentity && profile.source === 'registry'" :key="customerId" :mobile="mobile" :model-value="keyword" :selected-company="selected" :result="result" :busy="searching" :loading-more="loadingMore" :error="validationErrors.name || (pages.length ? '' : error)" :more-error="pages.length ? error : ''" :has-more="hasMore" :more-pending="Boolean(pending && pages.length)" :configured="true" :autofocus="false" label="客户名称"
          @focusin="handleNameFocus" @focusout="handleNameBlur" @update:model-value="keyword = $event" @edit="editName" @select="selectCompany" @search="query()" @refresh="query({ refresh: true })" @load-more="query({ more: true })" @refresh-more="query({ refresh: true })" />
        <template v-else>
          <label :for="`${fieldId}-name`" class="mb-1 block text-xs text-gray-400">客户名称 <span class="text-red-500" aria-hidden="true">*</span></label>
          <input v-if="canEditIdentity" :id="`${fieldId}-name`" :value="name" required :aria-invalid="Boolean(validationErrors.name)" :aria-describedby="validationErrors.name ? `${fieldId}-name-error` : undefined" maxlength="255" class="h-9 w-full rounded-md border border-gray-200 bg-white px-2 text-sm outline-none focus:border-blue-400" :class="{ 'border-red-400 ring-2 ring-red-100': validationErrors.name }" placeholder="请输入客户名称" @focus="nameInputFocused = true" @blur="nameInputFocused = false" @input="editName($event.target.value)" />
          <p v-else class="break-words py-2 text-sm text-gray-800">{{ name || '-' }}</p>
          <p v-if="validationErrors.name" :id="`${fieldId}-name-error`" role="alert" class="mt-1 text-xs text-red-600">{{ validationErrors.name }}</p>
        </template>
        <div v-if="!mobile && canEditIdentity && nameInputFocused && nameHintsVisible" class="customer-name-hints-popover" data-customer-name-hints>
          <slot name="name-hints" />
        </div>
      </div>
      <slot v-if="canEditIdentity && mobile" name="name-hints" />
      <div class="min-w-0" :class="mobile ? 'col-span-2' : ''">
        <label :for="`${fieldId}-credit`" class="mb-1 block text-xs text-gray-400">统一社会信用代码</label>
        <input v-if="canEditIdentity" :id="`${fieldId}-credit`" :value="profile.creditNo" :readonly="profile.source === 'registry'" :aria-describedby="creditWarning ? `${fieldId}-credit-warning` : undefined" maxlength="18" class="h-9 w-full rounded-md border border-gray-200 px-2 font-mono text-sm outline-none focus:border-blue-400" :class="profile.source === 'registry' ? 'bg-gray-50 text-gray-600' : 'bg-white text-gray-800'" :placeholder="profile.source === 'registry' ? '选择工商客户后自动带入' : '暂时没有可留空'" @input="update({ creditNo: $event.target.value.toUpperCase(), verificationStatus: 'unverified', selectionToken: '' })" />
        <p v-else class="break-all py-1 font-mono text-sm text-gray-800">{{ profile.creditNo || '-' }}</p>
        <p v-if="creditWarning" :id="`${fieldId}-credit-warning`" role="status" class="mt-1 text-xs leading-5 text-amber-700">{{ creditWarning }}</p>
      </div>
    </div>
    <button v-if="canEditIdentity && pending && !busy && !pages.length && latest?.status !== 'running'" type="button" class="mt-2 rounded-md border border-gray-200 px-3 py-1 text-xs text-blue-600" @click="query({ refresh: true })">查看查询结果</button>
  </div>
</template>

<style scoped>
.customer-name-hints-popover { position: absolute; top: calc(100% + 4px); left: 0; z-index: 40; width: 100%; min-width: 0; box-shadow: 0 12px 24px rgb(15 23 42 / 12%); }
.customer-registry-mobile {
  --registry-touch-height: 44px;
  --registry-mobile-input-size: 16px;
}
.customer-registry-mobile input,
.customer-registry-mobile select {
  min-height: var(--registry-touch-height);
  font-size: var(--registry-mobile-input-size);
}
.customer-registry-mobile > button {
  min-height: var(--registry-touch-height);
}
</style>
