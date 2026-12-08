<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue';
import { loginSessionIdentityKey } from '@platform-ui/session-keepalive.js';
import { loadLoginSession, LOGIN_SESSION_CHANGE_EVENT } from '../../session.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { supplierSupplyGateway } from '../../data/supplier-supply-gateway.js';
import DataTable from '../procurement/DataTable.vue';
import SupplierSupplyPagination from './SupplierSupplyPagination.vue';

const props = defineProps({ search: String });
const emit = defineEmits(['navigate', 'supplier']);
const business = useProcurementBusiness();
const params = computed(() => new URLSearchParams(props.search || ''));
const keyword = computed(() => params.value.get('supplier_q') || '');
const scoped = computed(() => business.state.value.server?.access?.features?.supplierCompanyDirectory === true);
const company = computed(() => scoped.value ? params.value.get('supplierCompany') || '' : '');
const page = computed(() => {
  const value = Number(params.value.get('supplierPage'));
  return Number.isSafeInteger(value) && value > 0 ? value : 1;
});
const session = ref(loginSessionIdentityKey(loadLoginSession()));
const updateSession = () => { session.value = loginSessionIdentityKey(loadLoginSession()); };
window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, updateSession);
const identity = computed(() => JSON.stringify([session.value, business.state.value.context?.userId]));
const requestKey = computed(() => JSON.stringify([identity.value, keyword.value, company.value, page.value]));
const rows = ref([]), total = ref(0), totalPages = ref(1), loading = ref(false), error = ref('');
const companies = ref([]);
const columns = computed(() => [
  { key: 'code', label: '供应商编码', width: 160 },
  { key: 'name', label: '供应商名称', width: 320 },
  ...(scoped.value ? [{ key: 'companyName', label: '所属公司', width: 235 }] : []),
  { key: 'contactName', label: '联系人', width: 160 },
  { key: 'contactPhone', label: '联系电话', width: 200 },
]);
const filterDefinitions = computed(() => ({
  code: { type: 'none' },
  name: { type: 'text', searchable: true, ariaLabel: '搜索供应商目录', placeholder: '供应商名称或编码' },
  contactName: { type: 'none' },
  contactPhone: { type: 'none' },
  companyName: { type: 'select', options: [
    ...companies.value.map(row => ({ value: row.id, label: row.name })),
    { value: 'pending', label: '待确认归属' },
  ], ariaLabel: '筛选所属公司' },
}));
function navigate(changes) {
  const query = new URLSearchParams(props.search || '');
  for (const [key, value] of Object.entries(changes)) value ? query.set(key, value) : query.delete(key);
  emit('navigate', `/procurement-management/supplier-relations/?${query}`);
}
function filter({ key, value }) {
  navigate({ [key === 'companyName' ? 'supplierCompany' : 'supplier_q']: String(value || '').trim(), supplierPage: '' });
}
let flight = null, timer, loadedKey = '';
function cancel() { clearTimeout(timer); flight?.controller.abort(); flight = null; loading.value = false; }
async function reload(force = true) {
  const key = requestKey.value;
  if (business.ready?.value === false || (!force && (loadedKey === key || flight?.key === key))) return;
  cancel(); error.value = ''; loading.value = true;
  const current = { key, controller: new AbortController() }; flight = current;
  try {
    const result = await supplierSupplyGateway.suppliers({ q: keyword.value, companySubjectId: company.value,
      page: page.value, pageSize: 20 }, { signal: current.controller.signal });
    if (flight !== current || current.controller.signal.aborted) return;
    rows.value = result.items; total.value = result.total; totalPages.value = result.totalPages; loadedKey = key;
    companies.value = result.companies || [];
    if (page.value > totalPages.value) navigate({ supplierPage: totalPages.value > 1 ? String(totalPages.value) : '' });
  } catch (cause) {
    if (flight === current && cause?.name !== 'AbortError') error.value = cause.message || '供应商列表加载失败';
  } finally { if (flight === current) { flight = null; loading.value = false; } }
}
watch(identity, () => { cancel(); rows.value = []; companies.value = []; total.value = 0; totalPages.value = 1; loadedKey = ''; }, { flush: 'sync' });
watch([requestKey, () => business.ready?.value], () => {
  cancel();
  if (loadedKey !== requestKey.value) { rows.value = []; total.value = 0; totalPages.value = 1; loadedKey = ''; }
  if (business.ready?.value !== false && loadedKey !== requestKey.value) {
    loading.value = true;
    timer = setTimeout(() => void reload(false), 150);
  }
}, { immediate: true });
onScopeDispose(() => { cancel(); window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, updateSession); });
defineExpose({ reload, loading });
</script>

<template>
  <section class="pm-supplier-directory" aria-label="供应商目录">
    <p v-if="error" class="pm-error" role="alert">{{error}} <button type="button" class="pm-link-button" @click="reload()">重试供应商列表</button></p>
    <DataTable :loading="loading" loading-variant="skeleton" :columns="columns" :rows="error?[]:rows" label="供应商目录" :empty-text="error?'列表加载失败，请重试':'暂无匹配供应商'" fit-width filterable :filters="{name:keyword, companyName:company}" :filter-definitions="filterDefinitions" action-label="查看详情" @filter="filter" @open="emit('supplier',$event)">
      <template #filter-action>
        <button v-if="keyword || company" type="button" class="pm-link-button" @click="navigate({supplier_q:'',supplierCompany:'',supplierPage:''})">清空筛选</button>
      </template>
      <template #cell="{row,column,value}">
        <button v-if="column.key==='name'" type="button" class="pm-link-button pm-supplier-directory-name" :title="row.name" :aria-label="`查看供应商 ${row.name}`" @click="emit('supplier',row)">{{row.name}}</button>
        <span v-else-if="column.key==='companyName'">{{row.companyName || '待确认归属'}}</span>
        <span v-else-if="column.key==='code'">{{value}}<small v-if="row.directoryDisabled"> · 停用</small></span>
        <span v-else :title="String(value || '—')">{{value || '—'}}</span>
      </template>
    </DataTable>
    <SupplierSupplyPagination :page="page" :total-pages="totalPages" :loading="loading" @change="navigate({supplierPage:String($event)})"><span>共 {{loading || error ? '—' : total}} 家供应商</span></SupplierSupplyPagination>
  </section>
</template>
