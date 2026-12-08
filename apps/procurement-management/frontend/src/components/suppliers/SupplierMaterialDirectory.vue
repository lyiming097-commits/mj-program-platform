<script setup>
import { computed, onScopeDispose, ref, watch } from 'vue';
import { useFilterCandidateIdentity } from '../../composables/useFilterCandidateIdentity.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';

import { supplierSupplyGateway } from '../../data/supplier-supply-gateway.js';
import { materialColumns, materialFilterKeys, materialTable, referencePriceText } from '../../domain/material-suppliers.js';
import { supplierFilterChanges, supplierFilterValues } from '../../domain/supplier-table-filters.js';
import DataTable from '../procurement/DataTable.vue';
import SupplierSupplyPagination from './SupplierSupplyPagination.vue';
import { downloadBlob } from '../../domain/supplier-relations.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';
import { Plus, Trash2 } from '@lucide/vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { canUseBusiness } from '../../domain/access.js';

const props = defineProps({ search: String, maintenanceBlocked: Boolean, embedded: Boolean });
const emit = defineEmits(['navigate', 'supplier', 'manage']);
const business = useProcurementBusiness();
const feedback = useProcurementToast();
const exporting = ref(false);

const desktopColumnWeights = {
  itemCode:140, itemName:180, model:150, unit:80, supplierCount:110, association:100,
  supplierName:340, referencePrice:140, referencePriceDate:120, kind:100, enabled:80,
};
const columns = computed(() => (materialColumns.map(column => ({
  ...column, width:desktopColumnWeights[column.key],
}))));
const maintenanceSupported = computed(() => business.state.value.server?.access?.features?.materialSupplierMaintenance === true);
const maintenanceReason = computed(() => !maintenanceSupported.value ? '物料供应商管理需配套后端更新。'
  : business.writable?.value === false || !canUseBusiness(business.state.value) ? '当前身份没有采购办理权限。'
  : props.maintenanceBlocked ? '请先完成当前操作。' : '');
const supported = computed(() => business.state.value.server?.access?.features?.materialSupplierDirectory === true);
const headerFiltersSupported = computed(() => business.state.value.server?.access?.features?.supplierRelationHeaderFilters === true);
const filterUpdateMessage = '新增表头筛选需配套后端更新后使用。';
const candidatesSupported=computed(()=>business.state.value.server?.access?.features?.columnFilterCandidates===true);
const identity = useFilterCandidateIdentity(business.state);
const params = computed(() => new URLSearchParams(props.search || ''));
const page = computed(() => Math.max(1, Number(params.value.get('materialPage')) || 1));
const filters = computed(() => Object.fromEntries(materialFilterKeys.map(key => [key, params.value.get(`material_${key}`) || ''])));
const noSupplierOption = { value: '__no_supply_supplier__', label: '暂无供货供应商' };
// Reuse the server's zero-count query so list, pagination and export agree.
const noSupplierSelected = computed(() => !filters.value.supplier && filters.value.supplierCountMax === '0'
  && ['', '0'].includes(filters.value.supplierCountMin));
const needsUpdate = computed(() => !headerFiltersSupported.value && (materialFilterKeys.some(key =>
  !['q', 'supplier', 'association', 'kind', 'enabled'].includes(key) && filters.value[key] !== '') ||
  ['active', 'inactive'].includes(filters.value.association)));
const exportAllowed = computed(() => supported.value && !needsUpdate.value && business.ready?.value !== false
  && business.state.value.server?.access?.features?.supplierDirectoryActions === true);
const requestKey = computed(() => JSON.stringify([identity.value, page.value, filters.value]));
const groups = ref([]), total = ref(0), totalPages = ref(1), loading = ref(false), error = ref('');
const table = computed(() => materialTable(groups.value));
const tableFilters = computed(() => ({
  ...supplierFilterValues(filters.value),
  unit:filters.value.unitExact||filters.value.unit,
  itemCode: filters.value.itemCode || filters.value.q,
  supplierName: (noSupplierSelected.value) ? noSupplierOption.value : filters.value.supplier,
  association: filters.value.association,
  kind: filters.value.kind,
  enabled: filters.value.enabled,
}));
async function supplierFilterOptions({ q, page, pageSize }) {
  const result = await supplierSupplyGateway.suppliers({ q, page, pageSize });
  // The existing material filter accepts a supplier name or code, not a UUID.
  return { ...result, items: result.items.map(row => ({ value: row.name, label: row.name, description: row.code })) };
}
async function unitFilterOptions({q='',page=1,pageSize=50}={}) {
 const scope=requestKey.value;
 const result=await supplierSupplyGateway.filterOptions({...filters.value,field:'unitExact',optionQuery:q,optionPage:page,pageSize},true);
 if(scope!==requestKey.value)throw new Error('身份或筛选范围已变化，请重新打开。');
 return result;
}
const filterDefinitions = computed(() => {
  const added = definition => ({ ...definition, disabled: !headerFiltersSupported.value, disabledReason: filterUpdateMessage });
  return {
  itemCode: { type: 'text', searchable: true, ariaLabel: '搜索物料', placeholder: (headerFiltersSupported.value) ? '筛选物料编码' : '编码、名称或规格型号' },
  itemName: added({ type: 'text', searchable: true, ariaLabel: '筛选物料名称' }),
  model: added({ type: 'text', searchable: true, ariaLabel: '筛选规格型号' }),
  unit: added(candidatesSupported.value?{type:'select',searchable:true,ariaLabel:'筛选单位',fetchOptions:unitFilterOptions,fetchKey:requestKey.value}:{type:'text',ariaLabel:'筛选单位'}),
  supplierCount: added({ type: 'number-range', ariaLabel: '筛选供应商家数', placeholder: '供应商家数范围' }),
  association: {
    type: 'select', ariaLabel: '物料关联状态', placeholder: '全部物料',
    options: (headerFiltersSupported.value) ? [{ value: 'active', label: '正式物料' }, { value: 'inactive', label: '物料停用' },
      { value: 'pending', label: '待关联' }, { value: 'linked', label: '全部已关联' }] :
      [{ value: 'linked', label: '全部已关联' }, { value: 'pending', label: '待关联' }],
  },
  supplierName: { type: 'text', searchable: true, ariaLabel: '搜索供货供应商', placeholder: '供应商名称或编码',
    options: ([{ ...noSupplierOption, disabled: !headerFiltersSupported.value,
      description: headerFiltersSupported.value ? '筛选供应商家数为 0 的物料' : '后端待发布' }]),
    fetchOptions: (supplierFilterOptions), fetchKey: JSON.stringify([identity.value, true]) },
  referencePrice: added({ type: 'number-range', ariaLabel: '筛选含税参考价', placeholder: '含税参考价范围' }),
  referencePriceDate: added({ type: 'date-range', ariaLabel: '筛选价格日期', placeholder: '价格日期范围' }),
  kind: {
    type: 'select', ariaLabel: '供货类型', placeholder: '全部供货类型',
    options: [{ value: 'purchase', label: '普通供货' }, { value: 'outsource', label: '委外加工' }],
  },
  enabled: {
    type: 'select', ariaLabel: '供货启停状态', placeholder: '全部供货状态',
    options: [{ value: 'true', label: '启用' }, { value: 'false', label: '停用' }],
  },
  };
});
let flight = null, loadedKey = '', timer, exportController = null;
function cancelExport() { exportController?.abort(); exportController = null; exporting.value = false; }
async function exportRows() {
  if (!exportAllowed.value || exporting.value) return;
  const controller = new AbortController(); exportController = controller; exporting.value = true;
  try {
    const blob = await supplierSupplyGateway.exportMaterials(filters.value, {signal:controller.signal});
    if (!controller.signal.aborted) downloadBlob(blob, '供应商往来-物料供应商.csv');
  } catch (cause) { if (!controller.signal.aborted) feedback.error(cause.message || '供应商往来导出失败，请重试。'); }
  finally { if (exportController === controller) { exportController = null; exporting.value = false; } }
}
watch(requestKey, cancelExport);
function navigate(changes) {
  const query = new URLSearchParams(props.search || '');
  for (const [key, value] of Object.entries(changes)) value !== '' && value != null ? query.set(key, value) : query.delete(key);
  emit('navigate', `/procurement-management/supplier-relations/?${query}`);
}
function filter(key, value) {
  if(key==='unit'&&candidatesSupported.value){navigate({material_unit:'',material_unitExact:value,materialPage:''});return;}
  if ((key === 'supplierName') && value === noSupplierOption.value) {
    if (!headerFiltersSupported.value) return;
    navigate({ material_supplier: '', material_supplierCountMin: '0', material_supplierCountMax: '0', materialPage: '' });
    return;
  }
  const backendKey = { itemCode: (headerFiltersSupported.value) ? 'itemCode' : 'q', supplierName: 'supplier' }[key] || key;
  const changes = Object.fromEntries(Object.entries(supplierFilterChanges(backendKey, value)).map(([field, entry]) => [`material_${field}`, entry]));
  if ((key === 'supplierName') && noSupplierSelected.value) {
    changes.material_supplierCountMin = '';
    changes.material_supplierCountMax = '';
  }
  if (key === 'itemCode') changes[backendKey === 'itemCode' ? 'material_q' : 'material_itemCode'] = '';
  navigate({ ...changes, materialPage: '' });
}
function resetIncompatibleView() {
  navigate(Object.fromEntries([...materialFilterKeys.map(key => [`material_${key}`, '']), ['materialPage', '']]));
}
function cancel() { clearTimeout(timer); flight?.controller.abort(); flight = null; loading.value = false; }
async function reload(force = true) {
  const key = requestKey.value;
  if (!supported.value || needsUpdate.value || business.ready?.value === false) return;
  if (!force && (loadedKey === key || flight?.key === key)) return;
  cancel(); error.value = ''; loading.value = true;
  const current = { key, controller: new AbortController() }; flight = current;
  try {
    const result = await supplierSupplyGateway.materials({ page: page.value, pageSize: 20, ...filters.value }, { signal: current.controller.signal });
    if (flight !== current || current.controller.signal.aborted) return;
    groups.value = result.items; total.value = result.total; totalPages.value = result.totalPages; loadedKey = key;
  } catch (cause) {
    if (flight === current && cause?.name !== 'AbortError') error.value = cause.message || '物料供应商列表加载失败';
  } finally { if (flight === current) { flight = null; loading.value = false; } }
}
watch(identity, () => { cancel(); groups.value = []; total.value = 0; totalPages.value = 1; loadedKey = ''; }, { flush: 'sync' });
watch([requestKey, supported, headerFiltersSupported, () => business.ready?.value], () => {
  cancel();
  if (loadedKey !== requestKey.value) { groups.value = []; total.value = 0; totalPages.value = 1; loadedKey = ''; }
  if (supported.value && !needsUpdate.value && business.ready?.value !== false && loadedKey !== requestKey.value) {
    loading.value = true;
    timer = setTimeout(() => void reload(false), 150);
  }
}, { immediate: true });
onScopeDispose(() => { cancel(); cancelExport(); });
defineExpose({ reload, exportRows, loading, exporting, exportAllowed });
</script>

<template>
  <section class="pm-material-directory" :class="{'pm-card':!embedded,'pm-directory-embedded':embedded}" aria-label="物料供应商目录">
    <p v-if="!supported" class="pm-inline-info" role="status">物料供应商列表需配套后端更新后使用。</p>
    <template v-else>
      <p v-if="!headerFiltersSupported" class="pm-inline-info" role="status">
        {{ filterUpdateMessage }}
        <template v-if="needsUpdate">清除当前筛选条件后可查看现有列表。<button type="button" class="pm-link-button" @click="resetIncompatibleView">恢复物料列表</button></template>
      </p>
      <p v-if="error" class="pm-error" role="alert">{{error}} <button type="button" class="pm-link-button" @click="reload()">重试物料列表</button></p>
      <DataTable v-if="!needsUpdate" v-bind="table" :rows="error?[]:table.rows" :loading="loading" loading-variant="skeleton" :columns="columns" :fit-width="true" label="物料供应商" :empty-text="error?'列表加载失败，请重试':'暂无匹配物料'" filterable :filters="tableFilters" :filter-definitions="filterDefinitions" @filter="({key,value}) => filter(key,value)">
        <template #cell="{row,column,value}">
          <template v-if="column.key==='supplierName'">
            <div class="pm-material-supplier-cell">
              <button v-if="row.supply" type="button" class="pm-link-button pm-material-supplier-name" :title="row.supply.supplierName" :aria-label="`查看供应商 ${row.supply.supplierName}`" @click="emit('supplier',row.supply)">{{row.supply.supplierName}}</button><span v-else class="pm-muted pm-material-supplier-name">暂无供货供应商</span>
              <span v-if="(row.itemId)" class="pm-material-supplier-actions">
                <ProcurementDisabledHint v-if="row.firstSupply" as="span" :disabled="Boolean(maintenanceReason)||!row.itemEnabled" :reason="maintenanceReason||'物料已停用，不能添加供货关系。'"><button type="button" class="pm-icon-button" :aria-label="`为物料 ${row.itemCode} 添加供应商`" title="添加物料供应商" :disabled="Boolean(maintenanceReason)||!row.itemEnabled" @click="emit('manage',{mode:'add',row})"><Plus :size="16"/></button></ProcurementDisabledHint>
                <ProcurementDisabledHint v-if="row.supply" as="span" class="pm-material-supplier-remove" :disabled="Boolean(maintenanceReason)" :reason="maintenanceReason"><button type="button" class="pm-icon-button pm-danger" :aria-label="`删除 ${row.supply.supplierName} 对 ${row.itemCode} 的${row.supply.kind==='outsource'?'委外加工':'普通供货'}关系`" title="删除此供货关系" :disabled="Boolean(maintenanceReason)" @click="emit('manage',{mode:'remove',row})"><Trash2 :size="16"/></button></ProcurementDisabledHint>
              </span>
            </div>
          </template>
          <span v-else-if="column.key==='supplierCount'" class="pm-material-count"><span>{{row.supplierCount}} 家供应商</span><small>启用 {{row.enabledSupplierCount}} 家</small></span>
          <span v-else-if="column.key==='association'" class="pm-material-cell-wrap">{{row.association==='pending'?'待关联':row.itemEnabled?'正式物料':'物料停用'}}</span>
          <span v-else-if="column.key==='referencePrice'" class="pm-supplier-money" :title="referencePriceText(row.supply)">{{referencePriceText(row.supply)}}</span>
          <span v-else-if="column.key==='model'" :title="[row.model,row.specification].filter(Boolean).join(' · ')">{{[row.model,row.specification].filter(Boolean).join(' · ') || '—'}}</span>
          <span v-else-if="column.key==='enabled'" class="pm-material-cell-wrap">{{!row.supply?'—':row.supply.enabled?'启用':'停用'}}</span>
          <span v-else-if="column.key==='kind'" class="pm-material-cell-wrap">{{!row.supply?'—':row.supply.kind==='purchase'?'普通供货':'委外加工'}}</span>
          <span v-else :title="String(value || '—')" :class="{'pm-material-cell-wrap':column.key==='referencePriceDate'}">{{value || '—'}}</span>
        </template>
      </DataTable>
      <SupplierSupplyPagination :page="page" :total-pages="totalPages" :loading="loading" @change="navigate({materialPage:String($event)})"><span>共 {{loading || error ? '—' : total}} 组物料</span></SupplierSupplyPagination>
    </template>
  </section>
</template>
