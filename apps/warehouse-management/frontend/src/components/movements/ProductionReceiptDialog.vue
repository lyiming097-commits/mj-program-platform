<script setup>
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { computed, reactive, ref, watch } from "vue";
import { Factory, Search } from "@lucide/vue";

import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import MovementDialog from "./MovementDialog.vue";
import FinanceSnapshotDetails from './FinanceSnapshotDetails.vue';
import { useDraftTransition } from "@/composables/useDraftTransition.js";
import { useBatchSubmission } from "@/composables/useBatchSubmission.js";
import { productionLineProgress, productionReceiptStatus } from "@/data/movementSelectors.js";
import { currentOperatorName } from "@/data/currentOperator.js";
import { useCompanyWorkspace } from "@/composables/useCompanyWorkspace.js";
import { formatQuantity as formatNumber } from "@/utils/quantities.js";
import { receivingEligibility } from "@/data/receivingEligibility.js";
import { productionReceiptLines, receiptDestination, receivingWarehouses, receivingLocations, validateProductionReceipt } from "@/data/productionReceiving.js";
import {usePagedWarehouseList} from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseEntitySelect from '@/components/common/WarehouseEntitySelect.vue';
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import WarehouseSelectionHint from "@/components/common/WarehouseSelectionHint.vue";
import { loadDefaultLocations } from '@/data/formWorkspace.js';

const props = defineProps({ open: { type: Boolean, default: false }, embedded: Boolean, footerTarget: Object, suspended: Boolean, record: {type:Object,default:null} });
const emit = defineEmits(["close", "dirty-change", "busy-change", "saved", "open-record", "modal-change"]);
const companyWorkspace = useCompanyWorkspace({ ...props, action: "production-inbound" }, emit);
const { state, actions, queries } = companyWorkspace;
const query = reactive({ taskNo: "", workshop: "", material: "", startDate: "", endDate: "", status: "" });
const appliedQuery = ref({});
const selectedId = ref("");
const draft = reactive({ warehouse: "", location: "", date: "", owner: "", note: "", lines: [], submissionToken: "" });
const snapshot = ref("");
const submission = useBatchSubmission();
const { error, busy, committed, uncertain } = submission;
const discardOpen = ref(false);

const sourceList=usePagedWarehouseList('form:production-receipt','operations/movement-sources',()=>({direction:'inbound',sourceType:'production',
  filters:{id:appliedQuery.value.taskNo,party:appliedQuery.value.workshop,material:appliedQuery.value.material,dateStart:appliedQuery.value.startDate,dateEnd:appliedQuery.value.endDate,status:appliedQuery.value.status}}),
  {workspace:companyWorkspace,enabled:()=>state.meta.loaded && props.open && !props.record});
const tasks=computed(()=>props.record?state.productionTasks.filter(row=>row.id===props.record.id):sourceList.rows.value);
const selectedTask = computed(() => state.productionTasks.find((row) => row.id === selectedId.value));
const relatedList=usePagedWarehouseList(()=>`form:production-receipts:${selectedId.value}`,'operations/movement-records',()=>({direction:'inbound',sourceType:'production',sourceId:selectedId.value}),{workspace:companyWorkspace,enabled:()=>Boolean(selectedId.value)});
const relatedRecords = relatedList.rows;
const warehouses = computed(() => receivingWarehouses(state));
const locations = computed(() => receivingLocations(state, draft.warehouse));
const eligibility = computed(() => receivingEligibility(state, "production", selectedTask.value));
const validation = computed(() => validateProductionReceipt(state, selectedTask.value, draft.lines));
function lineSelectionReason(line, index) {
  if (!eligibility.value.canWork) return eligibility.value.disabledReason || "当前生产任务不可办理";
  if (Number(productionLineProgress(state, selectedTask.value, line).remaining) <= 0) return "剩余可登记数量为 0";
  if (!warehouses.value.length) return "没有有效入库仓库";
  const destination = draft.lines[index];
  if (!warehouses.value.some(row => row.id === destination?.warehouse)) return "请选择当前公司有效仓库";
  if (!receivingLocations(state, destination.warehouse).length) return "所选仓库没有有效库位";
  return "";
}
function lineReasonId(line) {
  return `wm-production-selection-${line.id}`.replace(/[^a-zA-Z0-9_-]/g, "-");
}
const dirty = computed(() => uncertain.value || (!committed.value && Boolean(selectedId.value) && JSON.stringify(draft) !== snapshot.value));
const transition = useDraftTransition({ dirty, busy, confirmOpen: discardOpen });
function movementSuggestions(field, params) {
  const filters = { id: query.taskNo, party: query.workshop, material: query.material, dateStart: query.startDate, dateEnd: query.endDate };
  return queries.suggestions('operations/movement-sources', {
    direction: 'inbound', sourceType: 'production', ...params,
    candidateField: field, filters: JSON.stringify(filters), freeText: 'true',
  });
}
provideSearchSelectScope(()=>[state.meta.companyId,query]);

function selectTask(task) {
  if (task.id === selectedId.value) return;
  transition.request(async()=>{busy.value=true;try{applySelection(await queries.prepareSource('production',task.id));}catch(reason){error.value=reason.message;}finally{busy.value=false;}});
}

function applySelection(task) {
  submission.reset();
  draft.sourceRevision = task.revision;
  draft.lines = productionReceiptLines(state, task);
  draft.warehouse = draft.lines[0]?.warehouse || "";
  draft.location = draft.lines[0]?.location || "";
  draft.date = state.meta.businessDate;
  draft.owner = currentOperatorName();
  draft.note = "";
  draft.submissionToken = globalThis.crypto.randomUUID();
  selectedId.value = task.id;
  snapshot.value = JSON.stringify(draft);
  error.value = "";
}

function syncLocation() {
  Object.assign(draft, receiptDestination(state, draft.warehouse, draft.location));
  draft.lines.forEach(line => Object.assign(line, receiptDestination(state, draft.warehouse, draft.location)));
}

async function syncLineWarehouse(line) {
  const warehouse = line.warehouse;
  line.location = "";
  busy.value = true;
  error.value = "";
  try {
    await loadDefaultLocations(companyWorkspace, [warehouse]);
    if (line.warehouse === warehouse) {
      Object.assign(line, receiptDestination(state, warehouse));
      if (line === draft) syncLocation();
    }
  } catch (reason) {
    error.value = reason.message || "库位加载失败，请重新选择仓库";
  } finally {
    busy.value = false;
  }
}
function taskEligibility(task) { return receivingEligibility(state, "production", task); }

function resetSearch() {
  Object.keys(query).forEach((key) => { query[key] = ""; });
  appliedQuery.value = {};
}

function requestClose() {
  if (props.embedded) emit("close");
  else transition.request(closeNow);
}

function closeNow() {
  transition.cancel();
  selectedId.value = "";
  snapshot.value = "";
  emit("dirty-change", false);
  emit("close");
}

async function submit(confirmation = {}) {
  const result = await submission.submit(() => {
    if (!eligibility.value.canWork || validation.value.message) throw new Error(eligibility.value.disabledReason || validation.value.message);
    if (draft.sourceRevision !== selectedTask.value?.revision) throw new Error('来源版本已变化，原草稿保留，请重新核对');
    return { ...confirmation, sourceId: selectedTask.value.id, revision: draft.sourceRevision, date: draft.date, owner: draft.owner, note: draft.note, submissionToken: globalThis.crypto.randomUUID(), items: validation.value.items };
  }, payload => actions.createProductionReceipt(payload));
  if (!result?.ok) return;
  snapshot.value = JSON.stringify(draft);
  emit("dirty-change", false);
  emit("saved", result);
  if (result.refreshRequired) { error.value=result.message; return; }
  if (!props.embedded) emit("close");
}

watch(() => props.open, (open) => { if (open) { resetSearch(); selectedId.value = ""; snapshot.value = ""; error.value = ""; } });
watch(dirty, (value) => emit("dirty-change", value));
watch(busy, (value) => emit("busy-change", value),{flush:"sync"});
watch(discardOpen, value => emit('modal-change', value), { flush: 'sync' });
companyWorkspace.bindGuard({dirty,busy,reset:()=>{submission.reset(); snapshot.value=JSON.stringify(draft); emit("dirty-change",false);}});
watch(() => state.meta.loaded, loaded => { if (loaded && props.open && !busy.value && !dirty.value && !committed.value) { selectedId.value=""; resetSearch(); const row=state.productionTasks.find(r=>r.id===props.record?.id); if(row)applySelection(row); else snapshot.value=JSON.stringify(draft); } });

defineExpose({ discardPendingChanges: () => {
  transition.cancel();
  submission.reset();
  if (snapshot.value) Object.assign(draft, JSON.parse(snapshot.value));
  emit('dirty-change', false);
} });
</script>

<template>
  <MovementDialog :requirements-readonly="committed || !eligibility.canWork" :open="open" :embedded="embedded" :footer-target="footerTarget" :suspended="suspended||discardOpen" title="生产入库" subtitle="按生产任务单登记完工物料，完成上架才增加库存" :busy="busy" :confirm-disabled="committed || (!uncertain && (!eligibility.canWork || Boolean(validation.message)))" :confirm-disabled-reason="committed ? '本次操作已成功，请勿重复提交' : (!eligibility.canWork ? eligibility.disabledReason : validation.message)" confirm-text="登记完工" :confirmation="{ title: '确认登记生产完工吗？', message: '确认后将生成生产待上架入库记录，完成上架后才增加库存。', confirmText: '确认登记完工' }" @close="requestClose" @confirm="submit">
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定；再次提交将使用同一令牌核对结果。</p>
    <WarehouseDisabledHint  :disabled="busy || uncertain || committed" :reason="(busy || uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset class="wm-batch-fields" :disabled="busy || uncertain || committed">
    <div v-if="error" class="wm-form-error" role="alert">{{ error }}</div>
    <div class="wm-movement-flow-layout">
      <section v-if="!record" class="wm-movement-form-card"><header><h3>查找生产任务单</h3></header><form class="wm-movement-flow-search" @submit.prevent="appliedQuery = { ...query }">
        <label><span>生产任务单号</span><WarehouseSearchSelect v-model="query.taskNo" free-value placeholder="如 MO-260912-001" aria-label="生产任务单号" :fetch-options="params => movementSuggestions('id', params)" /></label><label><span>生产车间</span><WarehouseSearchSelect v-model="query.workshop" free-value placeholder="输入车间名称" aria-label="生产车间" :fetch-options="params => movementSuggestions('party', params)" /></label><label><span>物料</span><WarehouseSearchSelect v-model="query.material" free-value placeholder="编码、名称或规格" aria-label="物料" :fetch-options="params => movementSuggestions('material', params)" /></label><label><span>任务日期 · 从</span><WarehouseDatePicker v-model="query.startDate" control-height="28px" placeholder="开始日期" aria-label="任务日期起" /></label><label><span>任务日期 · 至</span><WarehouseDatePicker v-model="query.endDate" control-height="28px" placeholder="结束日期" aria-label="任务日期止" /></label><label><span>入库进度</span><WarehouseSearchSelect v-model="query.status" :options="[{value:'',label:'全部进度'},{value:'待入库',label:'待入库'},{value:'部分入库',label:'部分入库'},{value:'待完成入库',label:'待完成入库'},{value:'已完成',label:'已完成'}]" aria-label="入库进度" placeholder="全部进度" /></label>
        <div class="wm-movement-flow-search-actions"><button type="button" class="wm-secondary-button" @click="resetSearch">重置</button><button type="submit" class="wm-primary-button"><Search class="h-4 w-4" />查询任务</button></div>
      </form></section>
      <section v-if="!record" class="wm-movement-form-card"><header><h3>生产任务单 · {{ sourceList.result.value.pagination.total }} 单</h3></header><div class="wm-movement-flow-table"><table v-disabled-region="{ disabled: sourceList.result.value.loading, reason: '正在加载来源单据，请稍候' }"><thead><tr><th>任务单号</th><th>生产车间</th><th>任务日期</th><th>计划完成</th><th>物料种类</th><th>入库进度</th><th>操作</th></tr></thead><tbody :inert="sourceList.result.value.loading ? true : undefined" :aria-busy="sourceList.result.value.loading">
        <tr v-for="task in tasks" :key="task.id" v-record-row="{ open: () => selectTask(task), disabled: busy , reason: '正在处理当前操作，请稍候' }" :class="{ 'is-selected': task.id === selectedId }"><td><strong>{{ task.number || task.id }}</strong></td><td>{{ task.workshop }}</td><td><WarehouseTime :value="task.date" precision="date" /></td><td><WarehouseTime :value="task.dueDate" precision="date" /></td><td>{{ task.lines.length }} 种</td><td><WarehouseStatusBadge :status="productionReceiptStatus(state, task)" /><small v-if="!taskEligibility(task).canWork">{{ taskEligibility(task).disabledReason }}</small></td><td><button type="button" class="wm-link-button" @click="selectTask(task)">{{ taskEligibility(task).canWork ? "查看物料 / 办理入库" : "查看物料" }}</button></td></tr>
        <tr v-if="!sourceList.result.value.loading && !sourceList.result.value.error && !tasks.length"><td colspan="7" class="wm-table-empty">没有匹配的生产任务单</td></tr>
      </tbody></table></div><WarehousePagination :request-key="sourceList.result.value.ticket" :loaded="sourceList.result.value.hasResult" v-if="!record" v-model:page="sourceList.page.value" v-model:page-size="sourceList.pageSize.value" :total="sourceList.result.value.pagination.total" :loading="sourceList.result.value.loading" :error="sourceList.result.value.error" :disabled="dirty || busy" :disabled-reason="(dirty ? ('当前有未保存草稿，请先保存或放弃修改再翻页') : ('正在处理当前操作，请稍候'))" @retry="sourceList.reload()" /></section>
      <div v-if="selectedTask" class="wm-movement-form-stack">
        <section class="wm-movement-form-card"><header><div><h3>生产任务 · {{ selectedTask.number || selectedTask.id }}</h3><p>{{ selectedTask.workshop }}</p></div><WarehouseStatusBadge :status="productionReceiptStatus(state, selectedTask)" /></header>
        <details><summary>查看生产来源字段</summary><FinanceSnapshotDetails :record="{...selectedTask,sourceType:'production'}" :actual="false" :displayed-line-keys="['receivedQuantity','pendingQuantity','remainingQuantity']" /></details>
        <p v-if="!eligibility.canWork" class="wm-scope-readonly" role="status">{{ eligibility.disabledReason }}</p>
        <div class="wm-movement-flow-summary"><div><span>生产车间</span><strong>{{ selectedTask.workshop }}</strong></div><div><span>任务日期</span><strong><WarehouseTime :value="selectedTask.date" precision="date" /></strong></div><div><span>计划完成</span><strong><WarehouseTime :value="selectedTask.dueDate" precision="date" /></strong></div><div><span>负责人</span><strong>{{ selectedTask.owner }}</strong></div></div>
        </section>
        <section class="wm-movement-form-card"><header><h3>本次上架信息</h3></header>
          <div class="wm-movement-flow-fields"><label><span>批量赋值仓库</span><WarehouseSearchSelect v-model="draft.warehouse" :options="warehouses.map(warehouse => ({ value: warehouse.id, label: warehouse.name }))" :disabled="!eligibility.canWork || busy" :disabled-reason="(!eligibility.canWork ? (eligibility.disabledReason) : ('正在处理当前操作，请稍候'))" placeholder="请选择仓库" aria-label="入库仓库" @change="syncLineWarehouse(draft)" /></label><label><span>批量赋值库位</span><WarehouseEntitySelect v-model="draft.location" resource="master-data/locations" :filters="{warehouseId:draft.warehouse}" label="上架库位" :disabled="!eligibility.canWork||!draft.warehouse||busy" :disabled-reason="(!eligibility.canWork||!draft.warehouse ? ((!eligibility.canWork ? (eligibility.disabledReason) : ('请先选择仓库'))) : ('正在处理当前操作，请稍候'))" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" @change="syncLocation" /></label><label><WarehouseFieldLabel required>入库日期</WarehouseFieldLabel><WarehouseDatePicker v-model="draft.date" :disabled="!eligibility.canWork" :disabled-reason="eligibility.disabledReason" aria-required="true" aria-label="入库日期" /></label><label><WarehouseFieldLabel required>入库经办人</WarehouseFieldLabel><WarehouseDisabledHint :disabled="!eligibility.canWork" :reason="eligibility.disabledReason"><input aria-required="true" v-model="draft.owner" :disabled="!eligibility.canWork" /></WarehouseDisabledHint></label></div>
        </section>
        <section class="wm-movement-form-card"><header><h3>完工物料明细</h3></header>
          <div class="wm-movement-flow-table"><table><thead><tr><th>选择</th><th>物料编码 / 名称</th><th>规格型号</th><th>单位</th><th>任务数量</th><th>累计已入库</th><th>待上架数量</th><th>剩余可登记</th><th><WarehouseFieldLabel required>库存单位成本</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>本次登记数量</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>仓库</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>库位</WarehouseFieldLabel></th></tr></thead><tbody>
          <tr v-for="(line, index) in selectedTask.lines" :key="line.id">
            <td><WarehouseSelectionHint :id="lineReasonId(line)" :reason="lineSelectionReason(line, index)" :label="`${line.code} 选择提示`"><input v-model="draft.lines[index].selected" type="checkbox" :disabled="Boolean(lineSelectionReason(line, index))" :aria-describedby="lineSelectionReason(line, index) ? lineReasonId(line) : undefined" :aria-label="`选择 ${line.code}`" /></WarehouseSelectionHint></td>
            <td><strong>{{ line.code }}</strong><small>{{ line.name }}</small><small v-if="validation.lineErrors[line.id]?.material" class="wm-form-error">{{ validation.lineErrors[line.id].material }}</small></td>
            <td>{{ line.spec }}</td><td>{{ line.unit }}</td><td>{{ formatNumber(line.quantity) }}</td>
            <td>{{ formatNumber(productionLineProgress(state, selectedTask, line).received) }}</td>
            <td>{{ formatNumber(productionLineProgress(state, selectedTask, line).pending) }}</td>
            <td>{{ formatNumber(productionLineProgress(state, selectedTask, line).remaining) }}</td>
            <td><WarehouseUnitCost v-model="draft.lines[index].unitCost" :line="{...line,...draft.lines[index],documentNo:selectedTask.number}" :disabled="!draft.lines[index].selected" /></td><td>
              <WarehouseDisabledHint  :disabled="!eligibility.canWork || !draft.lines[index].selected" :reason="(!eligibility.canWork ? (eligibility.disabledReason) : ('请先勾选本行明细'))" :label="`${line.code} 完工数量`"><input :aria-required="draft.lines[index].selected" :value="draft.lines[index].quantity" type="number" min="0.000001" :max="productionLineProgress(state, selectedTask, line).remaining" step="0.000001"
                :disabled="!eligibility.canWork || !draft.lines[index].selected" :aria-invalid="Boolean(validation.lineErrors[line.id]?.quantity)"
                :aria-describedby="validation.lineErrors[line.id]?.quantity ? `production-quantity-${line.id}` : undefined" :aria-label="`${line.code} 完工数量`"
                @input="draft.lines[index].quantity=$event.target.value" /></WarehouseDisabledHint>
              <small v-if="validation.lineErrors[line.id]?.quantity" :id="`production-quantity-${line.id}`" class="wm-form-error">{{ validation.lineErrors[line.id].quantity }}</small>
            </td>
            <td>
              <WarehouseSearchSelect :required="draft.lines[index].selected" v-model="draft.lines[index].warehouse" :options="warehouses.map(warehouse => ({ value: warehouse.id, label: warehouse.name }))" :disabled="!eligibility.canWork || !draft.lines[index].selected || busy" :disabled-reason="(!eligibility.canWork || !draft.lines[index].selected ? ((!eligibility.canWork ? (eligibility.disabledReason) : ('请先勾选本行明细'))) : ('正在处理当前操作，请稍候'))" :aria-invalid="Boolean(validation.lineErrors[line.id]?.warehouse)" :aria-describedby="validation.lineErrors[line.id]?.warehouse ? `production-warehouse-${line.id}` : undefined" :aria-label="`${line.code} 入库仓库`" placeholder="请选择仓库" @change="syncLineWarehouse(draft.lines[index])" />
              <small v-if="validation.lineErrors[line.id]?.warehouse" :id="`production-warehouse-${line.id}`" class="wm-form-error">{{ validation.lineErrors[line.id].warehouse }}</small>
            </td>
            <td>
              <WarehouseEntitySelect :required="draft.lines[index].selected" v-model="draft.lines[index].location" resource="master-data/locations" :filters="{warehouseId:draft.lines[index].warehouse}" :disabled="!eligibility.canWork||!draft.lines[index].selected||!draft.lines[index].warehouse||busy" :disabled-reason="(!eligibility.canWork||!draft.lines[index].selected||!draft.lines[index].warehouse ? ((!eligibility.canWork||!draft.lines[index].selected ? ((!eligibility.canWork ? (eligibility.disabledReason) : ('请先勾选本行明细'))) : ('请先选择本行仓库'))) : ('正在处理当前操作，请稍候'))" :label="`${line.code} 上架库位`" :unavailable="row=>!['在用','预警'].includes(row.status)" :display="row=>row.code" />
              <small v-if="validation.lineErrors[line.id]?.location" :id="`production-location-${line.id}`" class="wm-form-error">{{ validation.lineErrors[line.id].location }}</small>
            </td>
          </tr>
          </tbody></table></div>
        </section>
        <section class="wm-movement-form-card"><header><h3>入库备注</h3></header><div class="wm-movement-flow-fields"><label style="grid-column: 1 / -1"><span>入库备注</span><input v-model="draft.note" /></label></div></section>
        <section class="wm-movement-form-card"><header><h3>关联入库单</h3></header>
          <div v-if="relatedRecords.length" class="wm-movement-related"><WarehouseDisabledHint v-for="record in relatedRecords" :key="record.id" :disabled="relatedList.result.value.loading" :reason="'正在加载关联单据，请稍候'"><button :disabled="relatedList.result.value.loading" type="button" class="wm-link-button" @click="emit('open-record', record)">{{ record.number || record.id }} · {{ record.status }}</button></WarehouseDisabledHint></div>
          <WarehousePagination :request-key="relatedList.result.value.ticket" :loaded="relatedList.result.value.hasResult" v-model:page="relatedList.page.value" v-model:page-size="relatedList.pageSize.value" :total="relatedList.result.value.pagination.total" :loading="relatedList.result.value.loading" :error="relatedList.result.value.error" @retry="relatedList.reload()" />
        </section>
      </div>
      <div v-else class="wm-movement-empty"><Factory class="h-5 w-5" />请选择生产任务单</div>
    </div>
    </fieldset></WarehouseDisabledHint>
  </MovementDialog>
  <UnsavedChangesDialog :open="discardOpen" fallback-focus-selector=".wm-dialog-movement-flow" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
