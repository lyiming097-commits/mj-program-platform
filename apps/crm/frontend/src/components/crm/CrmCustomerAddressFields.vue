<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { ChevronDown } from '@lucide/vue';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import CrmInlineFilterMenu from './CrmInlineFilterMenu_web.vue';
import { regionOptions } from './region-directory.js';
import { countryDirectory, loadCountryDirectory } from './country-directory.js';
import { GLOBAL_FILTER_DISMISS_EVENT, MOBILE_BACK_REQUEST_EVENT, markMobileBackHandled } from '@/router-lite';

const props = defineProps({
  form: { type: Object, required: true }, customer: { type: Object, required: true },
  editing: Boolean, disabled: Boolean, errors: { type: Set, default: () => new Set() },
  phone: Boolean,
});
const root = ref(null);
const menu = ref('');
const query = ref('');
const activeIndex = ref(0);
const menuId = useId();
const scope = computed(() => (props.editing ? props.form : props.customer).addressScope || 'domestic');
const scopeOptions = [{ value: 'domestic', label: '国内' }, { value: 'overseas', label: '国外' }];
const fields = computed(() => [
  { key: 'addressScope', label: '国内/国外', options: scopeOptions },
  ...(scope.value === 'overseas' ? [
    { key: 'countryCode', label: '国家', placeholder: '请选择国家', options: countryDirectory.items.map(row => ({ ...row, value: row.code, label: row.name })) },
  ] : [
    { key: 'province', label: '省份', placeholder: '请选择省份', options: regionOptions() },
    { key: 'city', label: '城市', placeholder: '请选择城市', disabled: !props.form.province, options: regionOptions('city', props.form.province) },
    { key: 'district', label: '区县', placeholder: '区县（可选）', disabled: !props.form.city, options: [{ value: '', label: '不选择区县' }, ...regionOptions('district', props.form.province, props.form.city)] },
  ]),
]);
const activeField = computed(() => fields.value.find(field => field.key === menu.value));
const options = computed(() => (activeField.value?.options || []).filter(row => !query.value || matchesDirectorySearchKeyword(query.value, {
  names: [row.label, row.englishName || ''], ids: [row.code || row.value, row.alpha3 || ''],
  pinyin: row.pinyin, pinyinInitials: row.pinyinInitials,
})));
const addressText = computed(() => scope.value === 'overseas'
  ? ['国外', props.customer.countryName].filter(Boolean).join(' / ')
  : ['国内', props.customer.province, props.customer.city, props.customer.district].filter(Boolean).join(' / '));
function fieldText(field) {
  if (!props.form[field.key] && field.key !== 'addressScope') return props.phone ? field.label : field.placeholder;
  return field.options.find(option => option.value === (props.form[field.key] || (field.key === 'addressScope' ? 'domestic' : '')))?.label
    || (field.key === 'countryCode' ? props.form.countryName : props.form[field.key])
    || (props.phone ? field.label : field.placeholder);
}

function close(restoreFocus = false) {
  const key = menu.value;
  menu.value = '';
  if (restoreFocus) root.value?.querySelector(`[data-address-trigger="${key}"]`)?.focus();
}
async function open(field) {
  if (props.disabled || field.disabled) return;
  if (menu.value === field.key) { close(true); return; }
  menu.value = field.key;
  query.value = '';
  activeIndex.value = 0;
  await nextTick();
  root.value?.querySelector('[role="searchbox"]')?.focus();
}
function choose(option) {
  const key = menu.value;
  if (props.disabled || !key) return;
  const previous = props.form[key];
  props.form[key] = option.value;
  if (key === 'addressScope' && previous !== option.value) {
    props.form.province = props.form.city = props.form.district = '';
    props.form.countryCode = props.form.countryName = '';
  }
  if (key === 'province' && previous !== option.value) props.form.city = props.form.district = '';
  if (key === 'city' && previous !== option.value) props.form.district = '';
  if (key === 'countryCode') props.form.countryName = option.name;
  close(true);
}
function keydown(event) {
  if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(true); return; }
  if (event.key === 'Tab') { close(); return; }
  if (!options.value.length) return;
  if (event.key === 'Enter') { event.preventDefault(); choose(options.value[Math.min(activeIndex.value, options.value.length - 1)]); return; }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  activeIndex.value = event.key === 'Home' ? 0 : event.key === 'End' ? options.value.length - 1
    : (activeIndex.value + (event.key === 'ArrowDown' ? 1 : -1) + options.value.length) % options.value.length;
  nextTick(() => root.value?.querySelector(`#${CSS.escape(menuId)}-option-${activeIndex.value}`)?.scrollIntoView({ block: 'nearest' }));
}
function outside(event) { if (!root.value?.contains(event.target)) close(); }
function mobileBack(event) {
  if (!props.phone || !menu.value) return;
  markMobileBackHandled(event);
  close(true);
}
function dismiss() { close(); }
watch(query, () => { activeIndex.value = 0; });
watch(() => props.editing, () => close());
watch(scope, value => { if (value === 'overseas') loadCountryDirectory().catch(() => {}); }, { immediate: true });
document.addEventListener('pointerdown', outside);
window.addEventListener(GLOBAL_FILTER_DISMISS_EVENT, dismiss);
window.addEventListener(MOBILE_BACK_REQUEST_EVENT, mobileBack, true);
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside);
  window.removeEventListener(GLOBAL_FILTER_DISMISS_EVENT, dismiss);
  window.removeEventListener(MOBILE_BACK_REQUEST_EVENT, mobileBack, true);
});
</script>

<template>
  <div ref="root" data-customer-field="province" class="crm-customer-address border-b py-2" :class="[{ 'is-phone': phone, 'is-readonly': !editing }, ['province','city','countryCode'].some(key => errors.has(key)) ? 'border-red-200' : 'border-gray-50']">
    <p class="mb-1 text-xs text-slate-500">客户地址 <span class="text-red-500">*</span></p>
    <div v-if="editing" class="crm-customer-address-row" :class="{ 'is-overseas': scope === 'overseas' }">
      <div v-for="field in fields" :key="field.key" :data-customer-field="field.key" :data-customer-required="field.key" class="crm-customer-address-field min-w-0">
        <button type="button" :data-address-trigger="field.key" :aria-label="field.label" aria-haspopup="listbox"
          :aria-expanded="menu === field.key" :aria-invalid="errors.has(field.key) || undefined" :title="fieldText(field)"
          :disabled="disabled || field.disabled" class="crm-filter-trigger h-8 w-full px-3 text-sm"
          :class="{ 'is-active': form[field.key], 'border-red-400 ring-2 ring-red-100': errors.has(field.key) }" @click="open(field)">
          <span class="crm-filter-value">{{ fieldText(field) }}</span>
          <ChevronDown class="h-3.5 w-3.5 shrink-0 text-gray-400" />
        </button>
        <CrmInlineFilterMenu v-if="menu === field.key" :menu-id="menuId" :label="field.label" :search-label="`搜索${field.label}`"
          :placeholder="`搜索${field.label}`" v-model:query="query" :options="options" :active-index="activeIndex"
          :selected-value="form[field.key] || (field.key === 'addressScope' ? 'domestic' : '')" align-left highlight-on-hover
          :empty-text="countryDirectory.loading && field.key === 'countryCode' ? '正在加载国家…' : '无匹配选项'"
          @keydown="keydown" @select="choose" @highlight="activeIndex = $event" />
      </div>
    </div>
    <p v-else class="text-sm text-gray-800">{{ addressText }}</p>
    <p v-if="editing && scope === 'overseas' && countryDirectory.preview" role="status" class="mt-1 text-xs text-amber-700">国家选择效果预览，国外地址保存将在接口发布后启用。</p>
    <div v-if="editing && scope === 'overseas' && countryDirectory.error" role="alert" class="mt-1 text-xs text-red-600">
      {{ countryDirectory.error }} <button type="button" class="text-blue-600 underline" @click="loadCountryDirectory().catch(() => {})">重试</button>
    </div>
  </div>
</template>

<style scoped>
.crm-customer-address-row { position: relative; display: grid; grid-template-columns: minmax(76px, .65fr) repeat(3, minmax(0, 1fr)); gap: 8px; }
.crm-customer-address-row.is-overseas { grid-template-columns: minmax(76px, .65fr) minmax(0, 3fr); }
.crm-customer-address-field { position: relative; }
.is-phone { padding: 0; border: 0; }
.is-phone .crm-customer-address-row { grid-template-columns: 60px repeat(3, minmax(0, 1fr)); gap: 4px; }
.is-phone .crm-customer-address-row.is-overseas { grid-template-columns: 60px minmax(0, 1fr); }
.is-phone .crm-customer-address-field { position: static; }
.is-phone .crm-filter-trigger { height: 40px; min-height: 40px; padding: 0 4px; gap: 2px; font-size: 13px; }
.is-phone .crm-filter-trigger > svg { width: 12px; height: 12px; }
.is-phone :deep(.crm-inline-filter-menu) { min-width: 0; max-height: 280px; }
.is-phone :deep(.crm-filter-search) { height: 40px; }
.is-phone :deep(.crm-filter-option) { min-height: 40px; }
.is-phone.is-readonly { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.is-phone.is-readonly > p:first-child { flex-shrink: 0; margin: 0; }
.is-phone.is-readonly > p:last-child { text-align: right; overflow-wrap: anywhere; }
</style>
