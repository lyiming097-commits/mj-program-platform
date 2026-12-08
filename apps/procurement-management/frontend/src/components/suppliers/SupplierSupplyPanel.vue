<script setup>
import { formatMoney } from '../../domain/money.js';
import {useFilterCandidateIdentity} from '../../composables/useFilterCandidateIdentity.js';
import { computed, onScopeDispose, ref, watch } from 'vue';
import { RefreshCw, Plus } from '@lucide/vue';
import DataTable from '../procurement/DataTable.vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import SupplierSupplyPagination from './SupplierSupplyPagination.vue';
import SupplierSupplyEditor from './SupplierSupplyEditor.vue';
import { supplierSupplyGateway as gateway } from '../../data/supplier-supply-gateway.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';

import { supplierFilterChanges, supplierFilterValues, supplyValueFilterKeys } from '../../domain/supplier-table-filters.js';
import '../../styles/supplier-supplies.css';

const props = defineProps({ supplier: Object, search: String, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['navigate', 'dirty-change', 'busy-change', 'overlay-change', 'saved']);
const business = useProcurementBusiness();

const headerFiltersSupported = computed(() => business.state.value.server?.access?.features?.supplierRelationHeaderFilters === true);
const filterUpdateMessage = '参考价、价格日期和备注筛选需配套后端更新后使用。';
const writable = computed(() => business.state.value?.context?.roles?.some(role => ['admin','supervisor','purchaser'].includes(role)));
const supplierId = computed(() => props.supplier?.supplierId || props.supplier?.id || '');
const advanced = ref(false);
const rows = ref([]), total = ref(0), totalPages = ref(1), loading = ref(false), error = ref('');
const editorOpen = ref(false), editing = ref(null), editor = ref(null), busy = ref(false);
let generation = 0;
const params = computed(() => new URLSearchParams(props.search || ''));
const page = computed(() => Math.max(1, Number(params.value.get('supplyPage')) || 1));
const filterKeys = ['itemCode', 'itemName', 'model', 'unit', 'unitExact', 'kind', 'enabled', 'isPreferred', 'source', 'association', ...supplyValueFilterKeys, 'note'];
const filters = computed(() => Object.fromEntries(filterKeys.map(key => [key, params.value.get(`supply_${key}`) || ''])));
const needsUpdate = computed(() => !headerFiltersSupported.value && [...supplyValueFilterKeys, 'note'].some(key => filters.value[key] !== ''));
const tableFilters = computed(() => ({...supplierFilterValues(filters.value),unit:filters.value.unitExact||filters.value.unit}));
const candidatesSupported=computed(()=>business.state.value.server?.access?.features?.columnFilterCandidates===true);
const candidateIdentity=useFilterCandidateIdentity(business.state);
const candidateScope=computed(()=>JSON.stringify([candidateIdentity.value,supplierId.value,filters.value]));
async function unitFilterOptions({q='',page=1,pageSize=50}={}) {
 const scope=candidateScope.value;
 const result=await gateway.filterOptions({...filters.value,supplierId:supplierId.value,field:'unitExact',optionQuery:q,optionPage:page,pageSize});
 if(scope!==candidateScope.value)throw new Error('身份或供应商已切换，请重新打开。');
 return result;
}
const definitions = computed(() => ({ unit:candidatesSupported.value?{type:'select',searchable:true,ariaLabel:'筛选供货单位',fetchOptions:unitFilterOptions,fetchKey:candidateScope.value}: {type:'text',ariaLabel:'筛选供货单位'}, kind: { type: 'select', options: [{value:'purchase',label:'普通供货'},{value:'outsource',label:'委外加工'}] }, enabled: {type:'select',options:[{value:'true',label:'启用'},{value:'false',label:'停用'}]}, isPreferred:{type:'select',options:[{value:'true',label:'是'},{value:'false',label:'否'}]},source:{type:'select',options:[{value:'manual',label:'人工维护'},{value:'history',label:'历史初始化'},{value:'order',label:'下单自动补充'},{value:'import',label:'供应商物料导入'}]},association:{type:'select',options:[{value:'linked',label:'已关联'},{value:'pending',label:'待关联'}]},
  ...((Object.fromEntries([
    ['referencePrice', {type:'number-range',ariaLabel:'筛选供货参考价',placeholder:'共享参考价范围'}],
    ['referencePriceDate', {type:'date-range',ariaLabel:'筛选供货价格日期',placeholder:'供货价格日期范围'}],
    ['note', {type:'text',searchable:true,ariaLabel:'筛选供货备注'}],
  ].map(([key, definition]) => [key, {...definition, disabled:!headerFiltersSupported.value, disabledReason:filterUpdateMessage}])))),
}));
const allColumns = [{key:'itemCode',label:'物料编码',width:140},{key:'itemName',label:'物料名称',width:180},{key:'model',label:'型号',width:140},{key:'unit',label:'单位',width:80},{key:'association',label:'物料关联',width:100},{key:'referencePrice',label:'共享含税参考价',width:140,filter:{type:'none'}},{key:'referencePriceDate',label:'价格日期',width:120,filter:{type:'none'}},{key:'kind',label:'关系类型',width:110},{key:'enabled',label:'状态',width:90},{key:'isPreferred',label:'首选',width:80},{key:'source',label:'来源',width:120},{key:'note',label:'备注',width:180,filter:{type:'none'}}];
const columns=computed(()=>([allColumns.find(column=>column.key==='itemName'),...allColumns.filter(column=>column.key!=='itemName')]));

function navigate(changes) {
  const action = () => {
    const next = new URLSearchParams(props.search || ''); next.set('tab', 'supplies');
    Object.entries(changes).forEach(([key, value]) => value !== '' && value != null ? next.set(key, value) : next.delete(key));
    emit('navigate', `/procurement-management/supplier-relations/?${next}`);
  };
  if (props.requestLeave) props.requestLeave(action); else action();
}
function filter({ key, value }) {
  if(key==='unit'&&candidatesSupported.value){navigate({supply_unit:'',supply_unitExact:value,supplyPage:''});return;}
  navigate({ ...Object.fromEntries(Object.entries(supplierFilterChanges(key, value)).map(([field, entry]) => [`supply_${field}`, entry])), supplyPage:'' });
}
function clear() { navigate(Object.fromEntries([...filterKeys.map(key => [`supply_${key}`, '']), ['supplyPage', '']])); }
async function reload() {
  const ticket = ++generation, id = supplierId.value;
  rows.value = []; total.value = 0; totalPages.value = 1; error.value = ''; advanced.value = false;
  if (!id || needsUpdate.value) { loading.value = false; return; }
  loading.value = true;
  try {
    const result = await gateway.list({supplierId:id,page:page.value,pageSize:20,...filters.value});
    if (ticket !== generation) return;
    advanced.value = result.capabilities?.sharedSupplyReferencePrices === 1;
    rows.value = result.items; total.value = result.total; totalPages.value = result.totalPages;
  } catch (cause) { if (ticket === generation) { rows.value=[]; error.value = cause.message; } }
  finally { if (ticket === generation) loading.value = false; }
}
function open(row = null) { editing.value = row; editorOpen.value = true; }
function discard() { editor.value?.discard(); editorOpen.value = false; emit('dirty-change', false); }
watch([supplierId, () => props.search, headerFiltersSupported], reload, { immediate:true });
watch(editorOpen, value => emit('overlay-change', value));
onScopeDispose(() => { generation++; });
defineExpose({discard, reload});
</script>

<template>
  <section class="pm-card">
    <div class="pm-card-heading"><div><h3>供货关系</h3><span>全部账套共用</span></div><div class="pm-toolbar" :class="{'pm-supplier-list-actions':true}"><ProcurementDisabledHint :disabled="loading" reason="正在加载供货关系，请稍候再刷新。"><button class="pm-button pm-button-secondary" type="button" :disabled="loading" @click="reload"><RefreshCw :size="15"/>刷新</button></ProcurementDisabledHint><slot  name="list-actions"/><ProcurementDisabledHint v-if="writable" :disabled="!supplier || busy" :reason="busy ? '正在保存，请稍候。' : '请先选择供应商。'"><button class="pm-button" type="button" :disabled="!supplier || busy" @click="open()"><Plus :size="15"/>新增供货关系</button></ProcurementDisabledHint></div></div>
    <p v-if="error" class="pm-error" role="alert">{{ error }} <button type="button" class="pm-link-button" @click="reload">重试</button></p>
    <p v-if="(!headerFiltersSupported)" class="pm-inline-info" role="status">{{ filterUpdateMessage }}<template v-if="needsUpdate">请清空筛选后查看现有列表。</template></p>
    <button v-if="(Object.values(filters).some(Boolean))" type="button" class="pm-link-button" @click="clear">清空供货筛选</button>
    <p v-if="loading" role="status">正在加载供货关系…</p>
      <p v-if="!loading && !advanced && !error" class="pm-muted">共享参考价和待关联物料将在配套版本发布后开放，现有供货关系仍可维护。</p>
      <DataTable v-if="!needsUpdate" :loading="loading" :freeze="(1)" :freeze-action="true" :rows="rows" :columns="columns" label="供应商供货关系" :empty-text="error?'列表加载失败，请重试':'暂无供货关系，可添加物料或在确认下单后自动补充'" filterable :filters="tableFilters" :filter-definitions="definitions" action-label="操作" @filter="filter">
        <template #cell="{row,column,value}">
          <span v-if="column.key === 'referencePrice'">{{ value != null ? '¥ ' + formatMoney(value) : row.referencePriceStatus === 'conflict' ? '待确认' : '—' }}</span>
          <span v-else-if="column.key === 'association'">{{ value === 'pending' ? '待关联' : '已关联' }}</span>
          <span v-else>{{ column.key === 'kind' ? (value === 'purchase' ? '普通供货' : '委外加工') : column.key === 'enabled' ? (value ? (row.association === 'pending' ? '启用 · 待关联' : row.itemEnabled ? '启用' : '物料停用') : '停用') : column.key === 'isPreferred' ? (value ? '是' : '否') : column.key === 'source' ? ({manual:'人工维护',history:'历史初始化',order:'下单自动补充',import:'供应商物料导入'}[value]) : (value || '—') }}</span>
        </template>
        <template #action="{row}"><button type="button" class="pm-link-button" @click="open(row)">{{writable ? '编辑' : '查看'}}</button></template>
      </DataTable>
    <SupplierSupplyPagination :page="page" :total-pages="totalPages" :loading="loading" @change="navigate({supplyPage:String($event)})"><span>共 {{total}} 条</span></SupplierSupplyPagination>
    <SupplierSupplyEditor ref="editor" :open="editorOpen" :editing="editing" :supplier="supplier" :advanced="advanced" :readonly="!writable" :suspended="suspended" :request-leave="requestLeave" @close="editorOpen=false" @saved="reload(); emit('saved')" @dirty-change="emit('dirty-change',$event)" @busy-change="busy=$event; emit('busy-change',$event)"/>
  </section>
</template>
