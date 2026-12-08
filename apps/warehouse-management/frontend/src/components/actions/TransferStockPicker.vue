<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { transferSourceRestriction } from "@/data/warehouseTransferRules.js";
import { transferChoices, selectTransferStock, availableUnits } from "@/data/batchEditing.js";
import { quantityText, formatQuantity } from "@/utils/quantities.js";
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseCategorySelect from '@/components/common/WarehouseCategorySelect.vue';
import {categoryParameters} from '@/data/materialCategories.js';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import FinanceDescriptionFields from '../movements/FinanceDescriptionFields.vue';
const props = defineProps({ state: { type: Object, required: true }, draft: { type: Object, required: true } });
const { queries } = useWarehouseStore();
const query = ref("");
const category = ref('');
const list=usePagedWarehouseList('form:transfer-stock','inventory/balances',()=>({warehouseId:props.draft.from,usableOnly:true,keyword:query.value,...categoryParameters(category.value)}));
const rows = computed(() => transferChoices({...props.state,stock:list.rows.value}, props.draft.from));
const displayed=computed(()=>[...rows.value,...props.state.stock.filter(row=>props.draft.items.some(line=>line.stockId===row.id) && !rows.value.some(item=>item.id===row.id))]);
const destinationLocations = ref([]);
const crossCompany = computed(()=>props.draft.toCompanyId!==props.state.meta.companyId);
const destinationWarehouse = computed(()=>props.draft.toWarehouseRecord || props.state.warehouses.find(row=>row.id===props.draft.to));
const locations = computed(() => destinationLocations.value);
const destinationLoading = ref(false), destinationError = ref('');
let destinationRequest = 0;
async function prepareDestination() {
  const target = props.draft.to, request = ++destinationRequest;
  destinationLoading.value = true; destinationError.value = '';
  try {
    destinationLocations.value=[];
    if(!target){destinationError.value='请先选择调入仓库';return;}
    const response=await queries.transferCandidates('master-data/locations',props.draft.toCompanyId||props.state.meta.companyId,{warehouseId:target,pageSize:200});
    if (request !== destinationRequest) return;
    destinationLocations.value=response.items.filter(row=>['在用','预警'].includes(row.status) || row.status==='锁定' && ['封存库','隔离库'].includes(destinationWarehouse.value?.type));
    for (const line of props.draft.items) {
      if (!locations.value.some(row => row.id === line.toLocation)) line.toLocation = locations.value[0]?.id || '';
      line.toLocationRecord=locations.value.find(row=>row.id===line.toLocation)||null;
    }
    if (!locations.value.length) destinationError.value = '目标仓库没有有效接收库位，请选择其他仓库。';
  } catch (reason) {
    if (request === destinationRequest) destinationError.value = reason.message || '接收库位加载失败';
  } finally { if (request === destinationRequest) destinationLoading.value = false; }
}
watch(() => [props.draft.to,props.draft.toCompanyId], prepareDestination, {immediate:true});
onBeforeUnmount(() => { destinationRequest++; });
const selectionDisabled = computed(() => list.result.value.loading || destinationLoading.value || Boolean(destinationError.value));
const selectionDisabledReason = computed(() => list.result.value.loading ? '正在加载可调拨库存，请稍候'
  : destinationLoading.value ? '正在加载目标仓库的接收库位，请稍候' : destinationError.value);
const selected = row => props.draft.items.find(line => line.stockId === row.id);
function selectionReason(row) {
  if (list.result.value.loading) return "列表加载中，暂不能选择";
  if (destinationLoading.value) return "正在加载目标仓库库位，暂不能选择";
  if (destinationError.value) return destinationError.value;
  if (selected(row)) return "";
  return transferSourceRestriction(props.state, row);
}
function reasonId(row) { return `wm-transfer-selection-${row.id}`.replace(/[^a-zA-Z0-9_-]/g, "-"); }
function select(rows) {
  if (selectionDisabled.value)return;
  props.draft.items = selectTransferStock(props.draft.items, rows, locations.value[0]?.id || "");
  for(const line of props.draft.items)if(!line.toLocationRecord)line.toLocationRecord=locations.value.find(row=>row.id===line.toLocation)||null;
}
function toggle(row, checked) { if (checked) select([row]); else props.draft.items = props.draft.items.filter(line => line.stockId !== row.id); }
</script>
<template>
  <div class="wm-line-heading"><strong>调拨物料</strong><span>按库存位置、批次选择，保存后待审核，发出时才扣库存</span></div>
  <WarehouseCategorySelect v-model="category" pending label="调拨物料分类" />
  <div class="wm-batch-add"><WarehouseSearchSelect class="wm-transfer-stock-search" v-model="query" free-value aria-label="筛选可调拨库存" placeholder="物料代码 / 名称 / 批次 / 库位" :fetch-key="`${state.meta.companyId}:${draft.from}:${category}`" :fetch-options="params=>queries.suggestions('inventory/balances',{...params,candidateField:'keyword',warehouseId:draft.from,...categoryParameters(category)})" /><strong>已选 {{ draft.items.length }} 项</strong><WarehouseDisabledHint  :disabled="selectionDisabled || list.result.value.loading || !rows.length" :reason="(selectionDisabled || list.result.value.loading ? ((selectionDisabled ? (selectionDisabledReason) : ('正在加载列表，请稍候'))) : ('当前没有可选择的库存记录'))"><button type="button" class="wm-secondary-button" :disabled="selectionDisabled || list.result.value.loading || !rows.length" @click="select(rows)">全选当前页可用库存</button></WarehouseDisabledHint><WarehouseDisabledHint  :disabled="!draft.items.length" :reason="'请先选择库存明细'"><button type="button" class="wm-link-button" :disabled="!draft.items.length" @click="draft.items = []">清空已选</button></WarehouseDisabledHint></div>
  <p v-if="destinationLoading" role="status">正在加载接收库位…</p>
  <p v-if="destinationError" role="alert">{{ destinationError }} <button type="button" class="wm-link-button" @click="prepareDestination">重试</button></p>
  <p v-if="crossCompany" class="wm-detail-note">跨公司调拨沿用同一全局物料，接收时生成调入公司的批次，库存仍归各自仓库。</p>
  <div class="wm-movement-flow-table"><table v-disabled-region="{ disabled: list.result.value.loading, reason: '正在加载列表，请稍候' }"><thead><tr><th>选择</th><th>物料代码 / 名称</th><th>规格 / 单位</th><th>来源库位 / 批次</th><th>可用数量</th><th><WarehouseFieldLabel required>调拨数量</WarehouseFieldLabel></th><th v-if="crossCompany">调入物料</th><th><WarehouseFieldLabel required>接收库位</WarehouseFieldLabel></th></tr></thead><tbody :inert="list.result.value.loading ? true : undefined" :aria-busy="list.result.value.loading">
    <tr v-for="row in displayed" :key="row.id"><td><WarehouseSelectionHint :id="reasonId(row)" :reason="selectionReason(row)" :label="`${row.code} 调拨选择提示`"><input type="checkbox" :disabled="selectionDisabled || Boolean(selectionReason(row))" :checked="Boolean(selected(row))" :aria-describedby="selectionReason(row) ? reasonId(row) : undefined" :aria-label="`选择 ${row.code} ${row.location} ${row.batch}`" @change="toggle(row, $event.target.checked)" /></WarehouseSelectionHint></td><td>{{ row.code }} · {{ row.name }}<small v-if="!rows.some(item=>item.id===row.id)">（其他页已选）</small></td><td>{{ row.spec || '—' }} / {{ row.unit || '未标注单位' }}</td><td>{{ row.location }} / {{ row.batch }}</td><td>{{ formatQuantity(quantityText(availableUnits(row))) }}</td>
      <td><input v-if="selected(row)" v-model="selected(row).quantity" type="number" min="0.000001" :max="quantityText(availableUnits(row))" step="0.000001" :aria-label="`${row.code} 调拨数量`" required /><span v-else>—</span></td>
      <td v-if="crossCompany">{{ row.code }} · {{ row.name }}（同一物料）</td>
      <td><WarehouseEntitySelect v-if="selected(row)" v-model="selected(row).toLocation" :company-id="draft.toCompanyId" :label="`${row.code} 接收库位`" resource="master-data/locations" :filters="{warehouseId:draft.to}" :display="row=>row.code" :unavailable="row=>!(['在用','预警'].includes(row.status) || (row.status==='锁定' && ['封存库','隔离库'].includes(destinationWarehouse?.type)))" required @selected="selected(row).toLocationRecord=$event" /><span v-else>—</span></td>
    </tr><tr v-if="!list.result.value.loading && !list.result.value.error && !rows.length"><td :colspan="crossCompany?8:7">没有符合条件的可调拨库存</td></tr>
  </tbody></table></div>
  <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" @retry="list.reload()" />
  <FinanceDescriptionFields v-for="line in draft.items" :key="line.stockId" :draft="line" profile="transfer" line :label="`${line.code || displayed.find(row=>row.id===line.stockId)?.code || '已选物料'} · 调拨明细业务字段`" />
</template>
