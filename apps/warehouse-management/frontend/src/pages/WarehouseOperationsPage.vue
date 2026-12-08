<script setup>
import {zeroCostDescriptor,zeroCostLines,recordCostLines,confirmationSnapshot} from '@/data/inventoryCosts.js';
import { disabledRegion as vDisabledRegion } from "@/utils/disabledRegion.js";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import { provideSearchSelectScope } from '@/composables/useSearchSelectScope.js';
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import WarehouseTableFilter from "@/components/common/WarehouseTableFilter.vue";
import { computed, reactive, ref, watch } from "vue";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseDatePicker from "@/components/common/WarehouseDatePicker.vue";
import {
  ArrowLeftRight,
  ClipboardCheck,
  Download,
  Plus,
  ScanLine,
  Search,
  Truck,
} from "@lucide/vue";

import { lazyView } from "@/components/common/lazyView.js";
import WarehouseRecordActions from "@/components/actions/WarehouseRecordActions.vue";
import { usePageInteractionState } from "@/composables/usePageInteractionState.js";
import { useWarehouseToast } from "@/composables/useWarehouseToast.js";
import { useWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import WarehouseTabs from "@/components/common/WarehouseTabs.vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { selectOperations } from "@/data/warehouseSelectors.js";
import { inventoryScanPath } from "@/data/warehouseScan.js";
import { downloadCsv } from "@/utils/warehouseFiles.js";
import { formatNumber } from "@/utils/formatters.js";

import { transferNextAction } from "@/data/operationFlow.js";
import {sourceExport} from '@/data/movementSources.js';
import {overviewTaskSummary} from '@/data/overviewTaskSummary.js';

function transferMaterials(row) {
  const source = overviewTaskSummary(row, 'outbound').materialLabel;
  return row.crossCompany ? `${source} → ${overviewTaskSummary(row, 'inbound').materialLabel}` : source;
}

const WarehouseActionDialog = lazyView(() => import("@/components/actions/WarehouseActionDialog.vue"));
const OutboundBatchDialog = lazyView(() => import('@/components/movements/outbound-batch/OutboundBatchDialog.vue'));
const outboundBatchOpen = ref(false), outboundBatchDialog = ref(null);
const emit = defineEmits(["dirty-change", "busy-change", "navigate"]);
const interaction = usePageInteractionState(emit);
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const actionDialog = ref(null);
const recordActions = ref(null);
const { state, actions, queries } = useWarehouseStore();
function candidate(field, params) {
  const resource = `operations/${activeTab.value}`;
  return queries.suggestions(resource, {
    ...params,
    candidateField: field,
    filters: JSON.stringify(filters.value),
    freeText: ['warehouse','toWarehouse'].includes(field) ? 'false' : 'true',
  });
}
const tabs = [
  { id: "counts", label: "盘点任务" },
  { id: "transfers", label: "调拨任务" },
];
const activeTab = ref("counts");
const filterMemory = reactive({
  counts: {
    number: "",
    scope: "",
    owner: "",
    warehouse: "",
    status: "",
    dateStart: "",
    dateEnd: "",
  },
  transfers: {
    number: "",
    item: "",
    owner: "",
    warehouse: "",
    fromWarehouse: "",
    toWarehouse: "",
    status: "",
    dateStart: "",
    dateEnd: "",
  },
});
const filters = computed(() => filterMemory[activeTab.value]);
provideSearchSelectScope(()=>[state.meta.companyId,activeTab.value,filters.value]);
function clearFilters() {
  Object.keys(filters.value).forEach((key) => {
    filters.value[key] = "";
  });
}

function disabledReason(row = null) {
  if (state.meta.companyId === "all") return "请先选择具体公司";
  if (state.workingCount > 0) return "正在处理另一项操作";
  if (row?.status === "已完成") return "当前单据已完成";
  if(row && !transferNextAction(row) && row.toCompanyId)return row.disabledReason||'请切换到本阶段的办理公司';
  return "";
}
const action = ref("");
const selected = ref({ kind: "", id: "" });
const list = usePagedWarehouseList(()=>'operations:'+activeTab.value, ()=> 'operations/'+activeTab.value,
  ()=>({filters:JSON.stringify(filters.value),sort:'date-desc'}));
const rows = list.rows;
const statusOptions = computed(
  () =>
    state.settings.statuses[
      activeTab.value === "counts" ? "count" : "transfer"
    ],
);
const summaries = computed(() => [
  {
    label: "待开始盘点",
    value: operationSummary.value.counts?.statuses?.['待开始'] || 0,
    icon: ClipboardCheck,
    tone: "blue",
  },
  {
    label: "盘点中",
    value: operationSummary.value.counts?.statuses?.['盘点中'] || 0,
    icon: ScanLine,
    tone: "green",
  },
  {
    label: "差异待确认",
    value: operationSummary.value.counts?.differences || 0,
    icon: ArrowLeftRight,
    tone: "amber",
  },
  {
    label: "调拨在途",
    value: operationSummary.value.transfers?.statuses?.['运输中'] || 0,
    icon: Truck,
    tone: "violet",
  },
]);
const operationSummary=ref({});
let summaryRequest=0;
watch([()=>state.meta.companyId,()=>list.result.value.items],async()=>{
  const request=++summaryRequest;
  operationSummary.value={};
  try {
    const results=await Promise.all(['counts','transfers'].map(kind=>queries.options('operations/'+kind,{summaryOnly:true})));
    if(request===summaryRequest)operationSummary.value={counts:results[0].summary,transfers:results[1].summary};
  }catch(error){if(request===summaryRequest)feedback.error(error.message || "库存作业概况加载失败");}
}, { immediate: true });

async function notify(result) {
  result = await result;
  feedback.fromResult(result, { successFallback: "库存作业已更新", errorFallback: "库存作业更新失败" });
}

async function advance(payload) {
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再推进作业");
    return;
  }
  if (state.workingCount) {
    feedback.info("正在处理另一项操作，请稍后再试");
    return;
  }
  if (payload.kind === "count" && payload.status === "盘点中") {
    selected.value = { kind: "count", id: payload.id };
    return;
  }
  const isTransfer = payload.kind === "transfer";
  let fresh=payload;
  try{if(isTransfer)fresh=await queries.ensureRecord("transfer",payload.id);}
  catch(error){feedback.error(error.message||"调拨单加载失败，请重新加载后核对");return;}
  const costs=isTransfer && (fresh.status==="待接收确认" || fresh.workflowVersion<2 && fresh.status==="运输中")?recordCostLines(fresh,"transfer"):[];
  const confirmedSnapshot=confirmationSnapshot(state.meta.companyId,costs);
  if (!(await confirmation.request(zeroCostDescriptor({
    title: isTransfer ? "确认推进调拨状态吗？" : "确认推进盘点状态吗？",
    message: isTransfer ? "确认后将推进当前调拨单；发出和接收阶段会分别影响库存。" : "确认后将推进当前盘点任务的状态。",
    tone: isTransfer ? "danger" : "primary",
    confirmText: "确认推进",
    summary: [{ label: "单据", value: payload.number || payload.id }, { label: "当前状态", value: payload.status || "未提供" }],
  },costs)))) return;
  if(confirmedSnapshot!==confirmationSnapshot(state.meta.companyId,costs.length?recordCostLines(state.transfers.find(row=>row.id===fresh.id),"transfer"):costs)){
    feedback.warning("公司、单据或成本明细已变化，请重新核对确认");confirmation.release();return;
  }
  interaction.setBusy("list", true);
  try {
    await notify(
      payload.kind === "transfer"
        ? await actions.advanceTransfer(payload.id,{zeroCostConfirmed:zeroCostLines(costs).length>0})
        : await actions.advanceCount(payload.id),
    );
  } finally {
    interaction.setBusy("list", false);
    confirmation.release();
  }
}

async function exportRows() {
  if (list.exporting.value) {
    feedback.info("正在导出盘点与调拨列表，请稍后再试");
    return;
  }
  const exportTab = activeTab.value;
  try {
  const exported=await list.exportRows();
  if(exportTab==='transfers') {
    const data=sourceExport(exported.map(row=>({...row,sourceType:'transfer'})),'outbound');
    downloadCsv(`迈杰仓储_调拨_${state.meta.businessDate}.csv`,data.headers,data.rows);
    feedback.success('调拨明细已导出');return;
  }
  downloadCsv(
    `迈杰仓储_盘点调拨_${state.meta.businessDate}.csv`,
    [
      "公司编码",
      "公司名称",
      "业务类型",
      "单据号",
      "仓库/调出仓",
      "调入仓",
      "物料/范围",
      "数量/差异",
      "状态",
      "负责人",
      "日期",
    ],
    [
      ...exported.filter(()=>exportTab==='counts').map((row) => [
        row.companyCode,
        row.companyName,
        "盘点",
        row.number || row.id,
        row.warehouse,
        "",
        row.scope,
        row.difference,
        row.status,
        row.owner,
        row.planDate,
      ]),
      ...exported.filter(()=>exportTab==='transfers').map((row) => [
        row.companyCode,
        row.companyName,
        "调拨",
        row.number || row.id,
        row.from,
        row.to,
        row.item,
        row.quantity,
        row.status,
        row.owner,
        row.date,
      ]),
    ],
  );
  feedback.success("盘点与调拨列表已导出");
  } catch(error) {feedback.error(error.message || "盘点与调拨列表导出失败");}
}

function scanResult(result) {
  if (["material", "batch", "location"].includes(result.kind))
    emit("navigate", {
      path: inventoryScanPath(result),
      label: "库存扫码查询",
    });
  else selected.value = { kind: result.kind, id: result.record.id };
}

function discardPendingChanges() {
  outboundBatchDialog.value?.discardPendingChanges?.();
  outboundBatchOpen.value = false;
  actionDialog.value?.discardPendingChanges?.();
  recordActions.value?.discardPendingChanges?.();
  action.value = "";
  selected.value = { kind: "", id: "" };
  interaction.reset();
}

defineExpose({ discardPendingChanges });
</script>

<template>
  <div class="wm-page">
    <h1 class="sr-only">盘点与调拨</h1>
    <section class="wm-panel wm-operation-summary">
      <div class="wm-panel-header">
        <div>
          <h2>库存作业概况</h2>
          <p>{{ activeTab === 'counts' ? '盘点任务' : '调拨单' }}共 {{ list.result.value.pagination.total }} 笔</p>
        </div>
      </div>
      <div
        id="operation-summary"
        class="wm-metric-grid"
        aria-label="库存作业指标"
      >
        <article
          v-for="summary in summaries"
          :key="summary.label"
          class="wm-metric-item"
        >
          <span class="wm-metric-icon" :data-tone="summary.tone"
            ><component :is="summary.icon" class="h-5 w-5"
          /></span>
          <div>
            <span>{{ summary.label }}</span
            ><strong>{{ summary.value }}</strong
            ><small>当前任务</small>
          </div>
        </article>
      </div>
    </section>
    <section class="wm-panel">
      <div class="wm-source-toolbar wm-operations-toolbar">
        <div class="wm-operations-toolbar-tabs">
          <WarehouseTabs
            v-model="activeTab"
            :items="tabs"
            label="库存作业"
          />
        </div>
        <div class="wm-operations-toolbar-actions">
          <WarehouseDisabledHint v-if="activeTab === 'transfers'" :disabled="state.meta.companyId === 'all' || state.workingCount > 0" :reason="state.meta.companyId === 'all' ? '全部公司仅供查看，请先选择具体公司' : '正在处理另一项操作，请稍候'"><button type="button" class="wm-secondary-button" :disabled="state.meta.companyId === 'all' || state.workingCount > 0" @click="outboundBatchOpen = true">批量办理调拨</button></WarehouseDisabledHint>
          <WarehouseDisabledHint :disabled="list.exporting.value" :reason="'正在导出，请等待本次下载完成'"><button
            type="button"
            class="wm-secondary-button"
            :aria-busy="list.exporting.value" :disabled="list.exporting.value"
            @click="exportRows"
          >
            <WarehouseLoadingState v-if="list.exporting.value" variant="button" label="正在导出…" /><template v-else><Download class="h-4 w-4" />导出</template></button
          ></WarehouseDisabledHint><WarehouseDisabledHint v-if="activeTab === 'counts'" :disabled="state.meta.companyId === 'all'" :reason="'全部公司仅供查看，请先选择具体公司'"><button
            type="button"
            class="wm-secondary-button"
            :disabled="state.meta.companyId === 'all'"
            title="新建盘点"
            :aria-describedby="state.meta.companyId === 'all' ? 'wm-operations-scope-note' : undefined"
            @click="action = 'count'"
          >
            <Plus class="h-4 w-4" />新建盘点</button
          ></WarehouseDisabledHint><WarehouseDisabledHint v-if="activeTab === 'transfers'" :disabled="state.meta.companyId === 'all'" :reason="'全部公司仅供查看，请先选择具体公司'"><button
            type="button"
            class="wm-primary-button"
            :disabled="state.meta.companyId === 'all'"
            title="发起调拨"
            :aria-describedby="state.meta.companyId === 'all' ? 'wm-operations-scope-note' : undefined"
            @click="action = 'transfer'"
          >
            <Plus class="h-4 w-4" />发起调拨
          </button></WarehouseDisabledHint>
          <span v-if="state.meta.companyId === 'all'" id="wm-operations-scope-note" class="wm-settings-scope-note">全部公司仅供查看，新建盘点和发起调拨需选择具体公司。</span>
          <button type="button" class="wm-link-button" @click="clearFilters">
            清空筛选
          </button>
        </div>
      </div>
      <WarehouseTableScroll
        v-if="activeTab === 'counts'"
        label="盘点任务列表"
        min-width="900px"
        ><table v-disabled-region="{ disabled: list.result.value.loading, reason: '正在加载列表，请稍候' }" class="wm-data-table wm-product-style-table">
          <thead>
            <tr>
              <th>盘点任务号</th>
              <th>仓库</th>
              <th>盘点范围</th>
              <th>计划日期</th>
              <th>状态</th>
              <th>负责人</th>
              <th>差异数量</th>
              <th>操作</th>
            </tr>
            <tr class="wm-table-filter-row">
              <th><WarehouseTableFilter
                  v-model="filters.number"
                  free-value
                  aria-label="筛选盘点任务号"
                  placeholder="关键词"
                  :fetch-options="params => candidate('number', params)"
                /></th>
              <th><WarehouseTableFilter
                  v-model="filters.warehouse"
                  aria-label="筛选仓库"
                  :options="
                    state.warehouses.map((w) => ({
                      value: w.id,
                      label: w.name,
                    }))
                  "
                /></th>
              <th><WarehouseTableFilter
                  v-model="filters.scope"
                  free-value
                  aria-label="筛选盘点范围"
                  placeholder="关键词"
                  :fetch-options="params => candidate('scope', params)"
                /></th>
              <th><div class="wm-table-date-range"><WarehouseDatePicker
                v-model="filters.dateStart"
                control-height="28px"
                placeholder="开始日期"
                aria-label="计划日期起"
              /><WarehouseDatePicker
                v-model="filters.dateEnd"
                control-height="28px"
                placeholder="结束日期"
                aria-label="计划日期止"
              /></div></th>
              <th><WarehouseTableFilter
                  v-model="filters.status"
                  aria-label="筛选状态"
                  :options="statusOptions"
                /></th>
              <th><WarehouseTableFilter
                  v-model="filters.owner"
                  free-value
                  aria-label="筛选负责人"
                  placeholder="关键词"
                  :fetch-options="params => candidate('owner', params)"
                /></th>
              <th></th>
              <th></th>
            </tr>
          </thead>
          <tbody :inert="list.result.value.loading ? true : undefined" :aria-busy="list.result.value.loading">
            <tr
              v-for="row in rows"
              :key="row.id"
              v-record-row="{ open: () => selected = { kind: 'count', id: row.id }, disabled: state.workingCount > 0 , reason: '正在提交或刷新业务数据，请稍候' }"
            >
              <td>
                <strong>{{ row.number || row.id }}</strong
                ><small v-if="state.meta.companyId === 'all'">{{
                  row.companyName
                }}</small>
              </td>
              <td>{{ row.warehouse }}</td>
              <td>{{ row.scope }}</td>
              <td><WarehouseTime :value="row.planDate" precision="date" /></td>
              <td><WarehouseStatusBadge :status="row.status" /></td>
              <td>{{ row.owner }}</td>
              <td>{{ formatNumber(row.difference) }}</td>
              <td>
                <button
                  type="button"
                  class="wm-link-button"
                  @click.stop="selected = { kind: 'count', id: row.id }"
                >
                  查看</button
                ><WarehouseDisabledHint v-if="row.status !== '已完成'" :disabled="
                    state.workingCount > 0 || state.meta.companyId === 'all'
                  " :reason="(state.workingCount > 0 ? ('正在提交或刷新业务数据，请稍候') : ('全部公司仅供查看，请先选择具体公司'))"><button

                  type="button"
                  class="wm-link-button"
                  :disabled="
                    state.workingCount > 0 || state.meta.companyId === 'all'
                  "
                  :title="disabledReason(row) || '推进盘点'"
                  :aria-describedby="disabledReason(row) ? 'wm-operations-scope-note' : undefined"
                  @click.stop="advance({ kind: 'count', ...row })"
                >
                  {{ row.status === "待开始" ? "开始盘点" : "录入实盘" }}
                </button></WarehouseDisabledHint>
              </td>
            </tr>
            <tr v-if="!list.result.value.loading && !list.result.value.error && !rows.length">
              <td colspan="8" class="wm-table-empty">
                当前筛选条件下暂无盘点任务
              </td>
            </tr>
          </tbody>
        </table></WarehouseTableScroll
      >
      <WarehouseTableScroll v-else label="调拨单列表" min-width="1060px"
        ><table v-disabled-region="{ disabled: list.result.value.loading, reason: '正在加载列表，请稍候' }" class="wm-data-table wm-product-style-table">
          <thead>
            <tr>
              <th>调拨单号</th>
              <th>调出仓库</th>
              <th>调入仓库</th>
              <th>物料</th>
              <th>数量</th>
              <th>状态</th>
              <th>日期</th>
              <th>负责人</th>
              <th>操作</th>
            </tr>
            <tr class="wm-table-filter-row">
              <th><WarehouseTableFilter
                  v-model="filters.number"
                  free-value
                  aria-label="筛选调拨单号"
                  placeholder="关键词"
                  :fetch-options="params => candidate('number', params)"
                /></th>
              <th><WarehouseTableFilter
                  v-model="filters.warehouse"
                  aria-label="筛选调出仓"
                  :fetch-options="params => candidate('warehouse', params)"
                /></th>
              <th><WarehouseTableFilter
                  v-model="filters.toWarehouse"
                  aria-label="筛选调入仓"
                  :fetch-options="params => candidate('toWarehouse', params)"
                /></th>
              <th><WarehouseTableFilter
                  v-model="filters.item"
                  free-value
                  aria-label="筛选物料"
                  placeholder="关键词"
                  :fetch-options="params => candidate('item', params)"
                /></th>
              <th></th>
              <th><WarehouseTableFilter
                  v-model="filters.status"
                  aria-label="筛选状态"
                  :options="statusOptions"
                /></th>
              <th><div class="wm-table-date-range"><WarehouseDatePicker
                v-model="filters.dateStart"
                control-height="28px"
                placeholder="开始日期"
                aria-label="日期起"
              /><WarehouseDatePicker
                v-model="filters.dateEnd"
                control-height="28px"
                placeholder="结束日期"
                aria-label="日期止"
              /></div></th>
              <th><WarehouseTableFilter
                  v-model="filters.owner"
                  free-value
                  aria-label="筛选负责人"
                  placeholder="关键词"
                  :fetch-options="params => candidate('owner', params)"
                /></th>
              <th></th>
            </tr>
          </thead>
          <tbody :inert="list.result.value.loading ? true : undefined" :aria-busy="list.result.value.loading">
            <tr
              v-for="row in rows"
              :key="row.id"
              v-record-row="{ open: () => selected = { kind: 'transfer', id: row.id }, disabled: state.workingCount > 0 , reason: '正在提交或刷新业务数据，请稍候' }"
            >
              <td>
                <strong>{{ row.number || row.id }}</strong
                ><small
                  >{{ row.type
                  }}{{
                    state.meta.companyId === "all"
                      ? ` · ${row.companyName}`
                      : ""
                  }}</small
                >
              </td>
              <td><div>{{ row.from }}</div><small>{{ row.fromCompanyName || row.companyName }}</small></td>
              <td><div>{{ row.to }}</div><small>{{ row.toCompanyName || row.companyName }}</small></td>
              <td>{{ transferMaterials(row) }}</td>
              <td>{{ formatNumber(row.quantity) }}</td>
              <td><WarehouseStatusBadge :status="row.status" /></td>
              <td><WarehouseTime :value="row.date" precision="date" /></td>
              <td>{{ row.owner }}</td>
              <td>
                <button
                  type="button"
                  class="wm-link-button"
                  @click.stop="selected = { kind: 'transfer', id: row.id }"
                >
                  查看</button
                ><WarehouseDisabledHint v-if="transferNextAction(row,{ignoreScope:true})" :disabled="Boolean(disabledReason(row))" :reason="disabledReason(row)"><button

                  type="button"
                  class="wm-link-button"
                  :disabled="Boolean(disabledReason(row))"
                  :title="disabledReason(row) || '推进调拨'"
                  :aria-describedby="disabledReason(row) ? 'wm-operations-scope-note' : undefined"
                  @click.stop="advance({ kind: 'transfer', ...row })"
                >
                  {{ transferNextAction(row,{ignoreScope:true})?.label }}
                </button></WarehouseDisabledHint>
              </td>
            </tr>
            <tr v-if="!list.result.value.loading && !list.result.value.error && !rows.length">
              <td colspan="9" class="wm-table-empty">
                当前筛选条件下暂无调拨单
              </td>
            </tr>
          </tbody>
        </table></WarehouseTableScroll
      >
      <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" :disabled="Boolean(action || selected.id)" :disabled-reason="'请先完成办理或关闭详情再翻页'" @retry="list.reload()" />
    </section>
  </div>
  <WarehouseActionDialog
    v-if="action"
    :key="action"
    ref="actionDialog"
    :open="true"
    :action="action"
    @close="action = ''"
    @dirty-change="interaction.setDirty('flow', $event)"
    @busy-change="interaction.setBusy('flow', $event)"
    @saved="notify"
  />
  <WarehouseRecordActions
    ref="recordActions"
    :kind="selected.kind"
    :id="selected.id"
    :suspended="Boolean(action)"
    @close="selected = { kind: '', id: '' }"
    @dirty-change="interaction.setDirty('record', $event)"
    @busy-change="interaction.setBusy('record', $event)"
    @saved="notify"
    @open-record="selected = { kind: $event.kind, id: $event.record.id }"
    @scan-result="scanResult"
  />
  <OutboundBatchDialog v-if="outboundBatchOpen" ref="outboundBatchDialog" initial-type="transfer" fixed-type :suspended="Boolean(selected.id)" @close="outboundBatchOpen=false" @saved="notify" @open-record="selected={kind:$event.kind,id:$event.record.id}" @dirty-change="interaction.setDirty('outbound-batch',$event)" @busy-change="interaction.setBusy('outbound-batch',$event)" />
</template>

<style scoped>
.wm-operations-toolbar {
  justify-content: space-between;
}

.wm-operations-toolbar-tabs {
  flex: 0 0 auto;
  min-width: 0;
  max-width: 100%;
}

.wm-operations-toolbar-actions {
  display: flex;
  min-width: 0;
  flex: 1 1 460px;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 7px;
}

.wm-operations-toolbar-actions > .wm-settings-scope-note {
  flex: 0 1 290px;
  max-width: 320px;
  font-size: 12px;
  overflow-wrap: anywhere;
}

.wm-operation-summary > .wm-panel-header {
  border-bottom-color: var(--mj-table-border);
}

.wm-operation-summary > .wm-metric-grid {
  padding: var(--mj-card-gap, 7px);
}
</style>
