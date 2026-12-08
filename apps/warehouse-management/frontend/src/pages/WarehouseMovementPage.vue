<script setup>
import {zeroCostDescriptor,zeroCostLines,recordCostLines,confirmationSnapshot} from '@/data/inventoryCosts.js';
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { computed, nextTick, reactive, ref, watch } from "vue";
import { Download, Plus, ScanLine } from "@lucide/vue";
import WarehouseMovementFlows from "@/components/actions/WarehouseMovementFlows.vue";
import WarehouseRecordActions from "@/components/actions/WarehouseRecordActions.vue";
import MovementRecordTable from "@/components/movements/MovementRecordTable.vue";
import MovementSourceTable from "@/components/movements/MovementSourceTable.vue";
import { lazyView } from "@/components/common/lazyView.js";
import MovementFieldMenu from "@/components/movements/MovementFieldMenu.vue";
import MovementListToolbar from "@/components/movements/MovementListToolbar.vue";
import MovementSortMenu from "@/components/movements/MovementSortMenu.vue";
import InboundListSelection from "@/components/movements/batch/InboundListSelection.vue";
import { usePageInteractionState } from "@/composables/usePageInteractionState.js";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import {
  SOURCE_TABS,
  SOURCE_ACTIONS,
  movementSources,
  sourceExport,
  movementExport,
  actualMovementRecords,
} from "@/data/movementSources.js";
import { movementNextAction } from "@/data/movementSelectors.js";
import { inventoryScanPath } from "@/data/warehouseScan.js";
import { downloadCsv } from "@/utils/warehouseFiles.js";
import { loadWarehouseWorkspace, useWarehouseStore } from "@/data/warehouseStore.js";
import { movementSortFields } from "@/data/movementSorting.js";
import { movementFieldLabel } from "@/data/movementColumns.js";
import { describeQuantities } from "@/utils/quantities.js";
import { useInboundBatch } from '@/composables/useInboundBatch.js';
import { useOutboundListSelection } from '@/composables/useOutboundListSelection.js';
import OutboundListSelection from '@/components/movements/outbound-batch/OutboundListSelection.vue';
import OutboundListSelectionStatus from '@/components/movements/outbound-batch/OutboundListSelectionStatus.vue';
import { useWarehouseToast } from "@/composables/useWarehouseToast.js";
import { useWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";
const BatchReceiptDialog = lazyView(() => import("@/components/movements/BatchReceiptDialog.vue"));
const ReceiptQualityDialog = lazyView(() => import("@/components/movements/ReceiptQualityDialog.vue"));
const BatchRecordDialog = lazyView(() => import('@/components/movements/batch/BatchRecordDialog.vue'));
const BatchManualDialog = lazyView(() => import('@/components/movements/batch/BatchManualDialog.vue'));
const BatchReturnDialog = lazyView(() => import('@/components/movements/batch/BatchReturnDialog.vue'));
const OutboundBatchDialog = lazyView(() => import('@/components/movements/outbound-batch/OutboundBatchDialog.vue'));
const outboundBatchOpen = ref(false), outboundBatchDialog = ref(null);
const outboundBatchRequest = ref(null);
const props = defineProps({ kind: { type: String, default: "inbound" } });
const PurchaseReturnRecords = lazyView(
  () => import("@/components/movements/PurchaseReturnRecords.vue"),
);
const emit = defineEmits(["dirty-change", "busy-change", "navigate"]);
const interaction = usePageInteractionState(emit);
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const { state, actions, queries } = useWarehouseStore();
const flows = ref(null),
  recordActions = ref(null),
  returnRecords = ref(null),
  sourceTab = ref("detail"),
  recordReturnFocus = ref(null);
const tab = ref("all"),
  view = ref("sources"),
  sort = ref("date-desc"),
  filterMemory = reactive({}),
  summaryOpen = ref(false);
const expandedFields = ref(false);
const filterScope = computed(() =>
  [props.kind, tab.value, view.value].join(":"),
);
const filters = computed(() => {
  if (!filterMemory[filterScope.value]) filterMemory[filterScope.value] = {};
  // Read through the reactive object after assignment; returning the assignment
  // itself caches a raw object whose edits do not refresh the visible result.
  return filterMemory[filterScope.value];
});
function updateHeaderFilter(key, value) {
  filters.value[key] = value;
}
function clearHeaderFilters() {
  filterMemory[filterScope.value] = {};
}
const action = ref(""),
  actionRecord = ref(null),
  source = ref(null),
  selected = ref({ kind: "", id: "" });
function batchSaved(value) {
  feedback.fromResult(value);
  if (value.ok) clearBatchSelection();
}
function toggleSelection(list, id) {
  const index = list.indexOf(id);
  if (index < 0) list.push(id);
  else list.splice(index, 1);
}
const readOnly = computed(() => state.meta.companyId === "all");
const currentSource = computed(() =>
  source.value
    ? movementSources(state, props.kind).find(
        (row) => row.sourceKey === source.value.sourceKey,
      ) || source.value
    : null,
);
watch(tab, () => {
  if (tab.value === "other") view.value = "records";
  else if (view.value === "returns" || view.value === "records")
    view.value = "sources";
});
const title = computed(() =>
  props.kind === "inbound" ? "入库管理" : "出库管理",
);
const hiddenFields = ref([]);
const allFields = computed(() =>
  [...state.settings.movementListFields]
    .filter((f) => f.enabled)
    .sort((a, b) => a.order - b.order)
    .map((field) => ({ ...field, label: movementFieldLabel(field, props.kind) })),
);
const fields = computed(() =>
  allFields.value.filter((field) => !hiddenFields.value.includes(field.key)),
);
const list = usePagedWarehouseList(
  () => `movement:${props.kind}:${tab.value}:${view.value}`,
  () => `operations/movement-${view.value === 'sources' ? 'sources' : 'records'}`,
  () => ({direction:props.kind,sourceType:tab.value,sort:sort.value,filters:filters.value}),
  {enabled:()=>view.value!=='returns',direction:()=>props.kind},
);
const rows = computed(() => view.value === 'sources' ? list.rows.value : []);
const records = computed(() => view.value === 'records' ? list.rows.value : []);
const outboundSelection=useOutboundListSelection({state,queries,tab,view,rows:list.rows,loading:computed(()=>list.result.value.loading),scope:computed(()=>list.result.value.ticket),enabled:computed(()=>props.kind==='outbound')});
const outboundStatusVisible = computed(() => props.kind === 'outbound' && (
  outboundSelection.checking.value || outboundSelection.error.value ||
  (outboundSelection.selected.value.length && outboundSelection.selectedCandidates.value.length !== outboundSelection.selected.value.length)
));
function openOutboundBatch(create=false) {
  const request=outboundSelection.request(create);
  if(!request){feedback.warning(create?outboundSelection.scopeReason.value:outboundSelection.disabledReason.value);return;}
  editOutboundBatch(request);
}
const listSummary = computed(() => (list.result.value.summary.byUnit || []).map(row => `${row.quantity} ${row.unit || '单位缺失'}`).join(' / ') || '0');
const inboundSelection = useInboundBatch({kind:computed(()=>props.kind),tab,view,state,queries,list,rows,records,interaction,feedback});
const {selectedSources,selectedReceipts,batchMode,batchDialog,batchEntries,batchEnabled,batchType,
  sourceEligibility,receiptEligibility,selectAll,openBatch,clearBatchSelection} = inboundSelection;
watch([filterScope,filters], clearBatchSelection, {deep:true});
function openAction(value, record = null) {
  if (readOnly.value && value !== "scan") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再办理");
    return;
  }
  if (state.workingCount) {
    feedback.info("正在处理另一项操作，请稍后再试");
    return;
  }
  action.value = value;
  actionRecord.value = record;
}
function editOutboundBatch(request) {
  if (readOnly.value || state.workingCount || state.refreshRequired) return;
  outboundBatchRequest.value = request;
  outboundBatchOpen.value = true;
}
function outboundBatchSaved(value) {
  result(value);
  if (value.ok) outboundSelection.clear();
}
const sortMemory = new Map();
const sortScope = computed(() =>
  [state.meta.companyId, props.kind, tab.value, view.value].join(":"),
);
watch(sortScope, (key, previous) => {
  if (previous) sortMemory.set(previous, sort.value);
  sort.value = sortMemory.get(key) || "date-desc";
});
const sortFields = computed(() =>
  movementSortFields(props.kind).filter(
    (field) =>
      !field.recordsOnly ||
      (view.value === "records" && props.kind === "inbound"),
  ),
);
async function showSource(row, initial = "detail") {
  recordReturnFocus.value = document.activeElement;
  // A work entry must let the embedded form re-read the source after the
  // list snapshot has been selected. Otherwise this prefetch replaces the
  // stale row before the form can exercise its own version/eligibility check.
  if (initial !== "work") {
    try { await queries.ensureRecord(row.sourceType === 'other' ? props.kind : row.sourceType, row.id); }
    catch(error) { feedback.error(error.message || "来源详情加载失败");return; }
  }
  sourceTab.value = initial;
  source.value = row;
}
async function work(row) {
  if (props.kind === "outbound" || ["purchase", "outsourced", "production"].includes(row.sourceType)) {
    showSource(row, "work");
    return;
  }
  if (row.sourceType === "other") {
    selected.value = { kind: props.kind, id: row.id };
    return;
  }
  if (row.sourceType === "transfer") {
    selected.value = { kind: "transfer", id: row.id };
    return;
  }
  openAction(SOURCE_ACTIONS[props.kind][row.sourceType], row);
}
function openRecord({ kind, record }) {
  if (record) {
    recordReturnFocus.value = document.activeElement;
    selected.value = { kind, id: record.id };
  }
}
async function openBatchSource(taskId) {
  try {
    await queries.ensureRecord('production',taskId);
    const row=movementSources(state,'outbound').find(row=>row.sourceType==='production'&&row.id===String(taskId));
    if(row)await showSource(row,'detail');
    else feedback.warning('生产来源已变化，请重新加载后查看');
  } catch(error) {feedback.error(error.message||'领料来源加载失败');}
}
async function closeSelectedRecord() {
  const target = recordReturnFocus.value;
  selected.value = { kind: "", id: "" };
  source.value = null;
  await nextTick();
  await new Promise((resolve) => window.setTimeout(resolve, 0));
  if (target?.isConnected) target.focus({ preventScroll: true });
  recordReturnFocus.value = null;
}
function result(value) {
  feedback.fromResult(value);
  if (
    value.ok &&
    !value.refreshRequired &&
    value.record &&
    value.recordKind &&
    !source.value &&
    !selected.value.id
  )
    selected.value = { kind: value.recordKind, id: value.record.id };
}
async function advance(record) {
  if (readOnly.value) {
    feedback.warning("全部公司仅供查看，请先选择具体公司再办理");
    return;
  }
  const kind = record.kind || props.kind;
  selected.value = { kind, id: record.id };
  await nextTick();
  const step = movementNextAction(kind, record)?.action;
  if (["putaway", "quality", "prepare"].includes(step))
    recordActions.value?.openAction?.(step);
  else {
    let fresh;
    try{fresh=await queries.ensureRecord(kind,record.id);}
    catch(error){feedback.error(error.message||'单据加载失败，请重新加载后核对');return;}
    const costs=kind==="transfer" && (fresh.status==="待接收确认" || fresh.workflowVersion<2 && fresh.status==="运输中") || kind==="inbound" && step==="advance" && fresh.status!=="草稿" ? recordCostLines(fresh,kind):[];
    const confirmedSnapshot=confirmationSnapshot(state.meta.companyId,costs);
    if (!(await confirmation.request(zeroCostDescriptor({ title: "确认推进单据状态吗？", message: "确认后将推进当前单据的下一阶段，并按业务类型执行对应服务端处理。", tone: kind === "transfer" ? "danger" : "primary", confirmText: "确认推进", summary: [{ label: "单据", value: record.number || record.id }, { label: "当前状态", value: record.status || "未提供" }] },costs)))) return;
    const current=(kind==='transfer'?state.transfers:state[kind]).find(row=>row.id===fresh.id);
    if(confirmedSnapshot!==confirmationSnapshot(state.meta.companyId,costs.length?recordCostLines(current,kind):costs)){
      feedback.warning('公司、单据或成本明细已变化，请重新核对确认');confirmation.release();return;
    }
    try {
      result(
        kind === "transfer"
          ? await actions.advanceTransfer(record.id,{zeroCostConfirmed:zeroCostLines(costs).length>0})
          : await actions.advanceMovement(kind, record.id,{zeroCostConfirmed:zeroCostLines(costs).length>0}),
      );
    } finally {
      confirmation.release();
    }
  }
}
function scanResult(value) {
  if (["material", "batch", "location"].includes(value.kind))
    emit("navigate", { path: inventoryScanPath(value), label: "库存扫码查询" });
  else openRecord(value);
}
async function exportRows() {
  if (view.value === "returns") return returnRecords.value?.exportRows();
  const exportView = view.value, exportTitle = title.value;
  const exportDirection = props.kind, exportDate = state.meta.businessDate;
  const options={sourceType:tab.value,fields:allFields.value.map(field=>({...field})),expanded:true,configuration:state.settings.movementListFields.map(field=>({...field}))};
  try {
  const complete = await list.exportRows();
  const data = exportView === 'sources' ? sourceExport(complete, exportDirection,options) : movementExport(complete, exportDirection,options);
  downloadCsv(
    `仓储_${exportTitle}_${exportDate}.csv`,
    data.headers,
    data.rows,
  );
  feedback.success("当前出入库结果已导出");
  } catch(error) { feedback.error(error.message || "导出出入库结果失败"); }
}
function discardPendingChanges() {
  outboundBatchDialog.value?.discardPendingChanges?.();
  outboundBatchOpen.value = false;
  flows.value?.discardPendingChanges?.();
  recordActions.value?.discardPendingChanges?.();
  batchDialog.value?.discardPendingChanges?.();
  returnRecords.value?.discardPendingChanges?.();
  batchMode.value = "";
  action.value = "";
  source.value = null;
  selected.value = { kind: "", id: "" };
  interaction.reset();
}
defineExpose({ discardPendingChanges });
</script>
<template>
  <div class="wm-page wm-page-no-overflow wm-movement-page">
    <h1 class="sr-only">{{ title }}</h1>
    <section class="wm-panel wm-source-workspace">
      <MovementListToolbar :scope="sortScope" :status-visible="readOnly || Boolean(outboundStatusVisible)" :summary-visible="summaryOpen && view !== 'returns'">
        <template #sources>
        <nav
          class="wm-tabs wm-movement-source-tabs"
          :aria-label="`${title}业务来源`"
        >
          <button
            v-for="item in SOURCE_TABS[kind]"
            :key="item.id"
            type="button"
            :aria-pressed="tab === item.id"
            :class="{ active: tab === item.id }"
            @click="tab = item.id"
          >
            {{ item.label }}
          </button>
        </nav>
        </template>
        <template #actions>
          <button
            type="button"
            class="wm-secondary-button"
            @click="openAction('scan')"
          >
            <ScanLine class="h-4 w-4" />扫码作业</button
          ><WarehouseDisabledHint :disabled="list.exporting.value" :reason="'正在导出，请等待本次下载完成'"><button
            type="button"
            class="wm-secondary-button"
            :aria-busy="list.exporting.value" :disabled="list.exporting.value"
            @click="exportRows"
          >
            <WarehouseLoadingState v-if="list.exporting.value" variant="button" label="导出中…" /><template v-else><Download class="h-4 w-4" />导出当前结果</template></button
          ></WarehouseDisabledHint><WarehouseDisabledHint v-if="tab === 'all' || tab === 'other'" :disabled="readOnly" :reason="'全部公司仅供查看，请先选择具体公司'"><button

            type="button"
            class="wm-primary-button"
            :disabled="readOnly"
            :title="readOnly ? '请先选择具体公司' : ''"
            @click="
              openAction(
                kind === 'inbound' ? 'other-inbound' : 'other-outbound',
              )
            "
          >
            <Plus class="h-4 w-4" />{{
              kind === "inbound" ? "其他入库" : "其他出库"
            }}
          </button></WarehouseDisabledHint>
        </template>
        <template #views>
          <nav class="wm-tabs wm-movement-source-tabs" aria-label="列表类型">
            <button
              v-if="tab !== 'other'"
              type="button"
              :aria-pressed="view === 'sources'"
              :class="{ active: view === 'sources' }"
              @click="view = 'sources'"
            >
              来源单</button
            ><button
              type="button"
              :aria-pressed="view === 'records'"
              :class="{ active: view === 'records' }"
              @click="view = 'records'"
            >
              实际记录</button
            ><button
              v-if="kind === 'inbound' && tab === 'purchase'"
              type="button"
              :aria-pressed="view === 'returns'"
              :class="{ active: view === 'returns' }"
              @click="view = 'returns'"
            >
              退货记录
            </button>
          </nav>
          <button
            v-if="view!=='returns'"
            type="button"
            class="wm-link-button"
            @click="clearHeaderFilters"
          >
            清空筛选
          </button>
        </template>
        <template #batch>
          <InboundListSelection v-if="batchEnabled" :selection="inboundSelection" :view="view" :source-type="tab" :read-only="readOnly" :loading="list.result.value.loading" @work="openBatch" />
          <OutboundListSelection v-if="kind === 'outbound'" :selection="outboundSelection" :source-type="tab" @work="openOutboundBatch()" @create="openOutboundBatch(true)" />
        </template>
        <template v-if="view !== 'returns'" #tools>
          <MovementFieldMenu :fields="allFields" :selected="fields.map(field => field.key)" v-model:expanded="expandedFields" @change="toggleSelection(hiddenFields, $event)" />
          <MovementSortMenu v-model="sort" :fields="sortFields" />
          <button type="button" class="wm-link-button" :aria-expanded="summaryOpen" @click="summaryOpen = !summaryOpen">{{ summaryOpen ? '收起汇总' : '展开汇总' }}</button>
        </template>
        <template #status>
          <p v-if="readOnly" class="wm-scope-readonly" role="status">全部公司仅供查看、查询、扫码定位和导出；办理业务请先选择具体公司。</p>
          <OutboundListSelectionStatus v-if="kind === 'outbound'" :selection="outboundSelection" />
        </template>
        <template #summary>
      <p class="wm-scope-readonly">
        当前 {{ list.result.value.pagination.total }} 笔 ·
        {{ view === "sources" ? "需求" : "登记" }}
        {{
          listSummary
        }}
      </p>
        </template>
      </MovementListToolbar>
      <div class="wm-source-results">
        <MovementSourceTable
          :fields="fields"
          :expanded="expandedFields"
          :sort="sort"
          :filters="filters"
          @filter="updateHeaderFilter"
          @sort="sort = $event"
          :kind="kind"
          :source-type="tab"
          v-if="view === 'sources'"
          :rows="rows"
          :loading="list.result.value.loading"
          :request-key="list.result.value.ticket"
          :error="list.result.value.error"
          :read-only="readOnly"
          :selectable="batchEnabled || kind==='outbound'"
          :reserve-selection-column="true"
          centered
          :selection-eligibility="kind==='outbound'?outboundSelection.eligibility:sourceEligibility"
          :selection-key="kind==='outbound'?outboundSelection.key:undefined"
          :selection-header-reason="kind==='outbound'?outboundSelection.headerReason.value:''"
          @select-all="kind==='outbound'?outboundSelection.selectAll($event):selectAll($event)"
          :selected-keys="kind==='outbound'?outboundSelection.selected.value:selectedSources"
          @select="kind==='outbound'?outboundSelection.toggle($event):toggleSelection(selectedSources, $event)"
          @open="showSource($event)"
          @work="work"
        /><PurchaseReturnRecords
          v-else-if="view === 'returns'"
          ref="returnRecords"
          :filters="filters"
          :suspended="Boolean(source || selected.id)"
          @dirty-change="interaction.setDirty('returns', $event)"
          @saved="result"
          @busy-change="interaction.setBusy('returns', $event)"
          @open-record="openRecord"
        /><MovementRecordTable
          v-else
          :sort="sort"
          @sort="sort = $event"
          :kind="kind"
          :source-type="tab"
          :records="records"
          :loading="list.result.value.loading"
          :request-key="list.result.value.ticket"
          :error="list.result.value.error"
          :fields="fields"
          :expanded="expandedFields"
          :filters="filters"
          @filter="updateHeaderFilter"
          :read-only="readOnly"
          :selectable="batchEnabled || kind==='outbound'"
          :reserve-selection-column="true"
          centered
          :selection-eligibility="kind==='outbound'?outboundSelection.eligibility:receiptEligibility"
          :selection-key="kind==='outbound'?outboundSelection.key:undefined"
          :selection-header-reason="kind==='outbound'?outboundSelection.headerReason.value:''"
          @select-all="kind==='outbound'?outboundSelection.selectAll($event):selectAll($event)"
          :selected-keys="kind==='outbound'?outboundSelection.selected.value:selectedReceipts"
          @select="kind==='outbound'?outboundSelection.toggle($event):toggleSelection(selectedReceipts, $event)"
          @open="openRecord({ kind: $event.kind || kind, record: $event })"
          @advance="advance"
        />
      </div>
      <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-if="view!=='returns'" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :show-loading="false" :error="list.result.value.error" :disabled="Boolean(source || selected.id || batchMode || outboundBatchOpen)" :disabled-reason="'请先关闭来源详情或完成批量办理再翻页'" @retry="list.reload()" />
    </section>
  </div>
  <WarehouseMovementFlows
    ref="flows"
    :action="action"
    :record="actionRecord"
    :suspended="Boolean(selected.id)"
    @close="
      action = '';
      actionRecord = null;
    "
    @dirty-change="interaction.setDirty('flow', $event)"
    @busy-change="interaction.setBusy('flow', $event)"
    @saved="result"
    @open-record="openRecord"
    @scan-result="scanResult"
  />
  <WarehouseRecordActions
    ref="recordActions"
    :kind="selected.kind || kind"
    :id="selected.id"
    :source="currentSource"
    :initial-tab="sourceTab"
    :suspended="Boolean(action)"
    @close="closeSelectedRecord"
    @dirty-change="interaction.setDirty('record', $event)"
    @busy-change="interaction.setBusy('record', $event)"
    @saved="result"
    @open-record="openRecord"
    @scan-result="scanResult"
  />
  <BatchReceiptDialog
    v-if="batchMode === 'receipt'"
    ref="batchDialog"
    :sources="batchEntries"
    :source-type="batchType"
    :suspended="Boolean(selected.id)"
    @open-record="openRecord"
    @close="batchMode = ''"
    @saved="batchSaved"
    @dirty-change="interaction.setDirty('batch', $event)"
    @busy-change="interaction.setBusy('batch', $event)"
  />
  <ReceiptQualityDialog
    v-if="batchMode === 'quality'"
    ref="batchDialog"
    :records="batchEntries"
    :suspended="Boolean(selected.id)"
    @open-record="openRecord"
    @close="batchMode = ''"
    @saved="batchSaved"
    @dirty-change="interaction.setDirty('batch', $event)"
    @busy-change="interaction.setBusy('batch', $event)"
  />
  <BatchRecordDialog v-if="['verify-arrival','putaway','post'].includes(batchMode)" ref="batchDialog" :records="batchEntries" :stage="batchMode" :type="batchType" :suspended="Boolean(selected.id)" @open-record="openRecord" @close="batchMode=''" @saved="batchSaved" @dirty-change="interaction.setDirty('batch',$event)" @busy-change="interaction.setBusy('batch',$event)" />
  <BatchManualDialog v-if="batchMode==='other'" ref="batchDialog" :suspended="Boolean(selected.id)" @open-record="openRecord" @close="batchMode=''" @saved="batchSaved" @dirty-change="interaction.setDirty('batch',$event)" @busy-change="interaction.setBusy('batch',$event)" />
  <BatchReturnDialog v-if="batchMode==='return'" ref="batchDialog" :suspended="Boolean(selected.id)" @open-record="openRecord" @close="batchMode=''" @saved="batchSaved" @dirty-change="interaction.setDirty('batch',$event)" @busy-change="interaction.setBusy('batch',$event)" />
  <OutboundBatchDialog v-if="outboundBatchOpen" ref="outboundBatchDialog" :initial-type="outboundBatchRequest.type" :initial-stage="outboundBatchRequest.stage" :initial-candidates="outboundBatchRequest.candidates" start-editing :suspended="Boolean(selected.id||source)" @close="outboundBatchOpen=false" @saved="outboundBatchSaved" @open-record="openRecord" @open-source="openBatchSource" @dirty-change="interaction.setDirty('outbound-batch',$event)" @busy-change="interaction.setBusy('outbound-batch',$event)" />
</template>
