<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, nextTick, ref, watch } from "vue";
import { ArrowDownToLine, ArrowLeftRight, ArrowUpFromLine, Coins, PackagePlus, TriangleAlert } from "@lucide/vue";

import WarehouseMovementFlows from "@/components/actions/WarehouseMovementFlows.vue";
import WarehouseRecordActions from "@/components/actions/WarehouseRecordActions.vue";
import OverviewDocumentsDialog from "@/components/overview/OverviewDocumentsDialog.vue";
import OverviewSupportingPanel from "@/components/overview/OverviewSupportingPanel.vue";
import OverviewInventoryAnalysis from "@/components/overview/OverviewInventoryAnalysis.vue";
import OverviewWorkspace from "@/components/overview/OverviewWorkspace.vue";
import { usePageInteractionState } from "@/composables/usePageInteractionState.js";
import { useWarehouseToast } from "@/composables/useWarehouseToast.js";
import { useWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";
import { loadWarehouseWorkspace, useWarehouseStore } from "@/data/warehouseStore.js";
import { selectOverview } from "@/data/warehouseSelectors.js";
import { inventoryScanPath } from "@/data/warehouseScan.js";

import { selectDashboardWidgets } from "@/data/dashboardWidgets.js";

const icons = { coins: Coins, "arrow-down-to-line": ArrowDownToLine, "arrow-up-from-line": ArrowUpFromLine, "triangle-alert": TriangleAlert };
defineProps({ supportingState: { type: Object, default: null } });
const emit = defineEmits(["dirty-change", "busy-change", "navigate", "supporting-state-change"]);
const { state, actions, queries } = useWarehouseStore();
const interaction = usePageInteractionState(emit);
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const flows = ref(null);
const recordActions = ref(null);
const inventoryAnalysis = ref(null);
const documentsKind = ref("");
const actionPreset = ref(null);
const action = ref("");
const actionRecord = ref(null);
const selected = ref({ kind: "", id: "" });
const overviewDetailsLoading = ref(false);
const overviewDetailsError = ref("");
let overviewDetailsRequest = 0;
const support = ref({});
const detailsRevision = ref(0);
watch([() => state.meta.companyId, () => state.serverOverview], () => {
  overviewDetailsRequest++;
  support.value={};overviewDetailsError.value='';overviewDetailsLoading.value=false;
  detailsRevision.value++;
});
const overview = computed(() => ({...selectOverview(state),...support.value}));
const metrics = computed(() => selectDashboardWidgets(state, overview.value));
const metricHints = {
  stockValue: "点击查看全部库存分析",
  todayInbound: "点击查看今日入库单据",
  todayOutbound: "点击查看今日出库单据",
  agingRisk: "点击查看异常库存分析",
};
const quickActions = [
  { id: "other-inbound", label: "其他入库", note: "登记其他入库物料", icon: PackagePlus },
  { id: "other-outbound", label: "其他出库", note: "登记其他出库物料", icon: ArrowUpFromLine },
  { id: "transfer", label: "发起调拨", note: "仓间移动或库位整理", icon: ArrowLeftRight },
];

const overviewDetailCollections = {
  inbound: ["inbound"],
  outbound: ["outbound"],
  transfer: ["transfers"],
  count: ["counts"],
};

async function ensureOverviewDetails(section = "activities") {
  const request = ++overviewDetailsRequest;
  overviewDetailsError.value = "";
  overviewDetailsLoading.value = false;
  if(section==='trend' || support.value[section])return true;
  overviewDetailsLoading.value = true;
  try {
    const response=await queries.options('overview',{section});
    if(request===overviewDetailsRequest)support.value={...support.value,[section]:response.items};
    return true;
  } catch (error) {
    if (request === overviewDetailsRequest) overviewDetailsError.value = error.message || "总览明细加载失败";
    return false;
  } finally {
    if (request === overviewDetailsRequest) overviewDetailsLoading.value = false;
  }
}

function openRow(row, forcedKind = "") {
  if (!row) return;
  const kind = forcedKind || row.kind || "inbound";
  selected.value = { kind, id: String(row.id || row.code) };
}

async function saved(result) {
  feedback.fromResult(await result, { successFallback: "总览操作已完成", errorFallback: "总览操作失败" });
}

async function openMetric(id) {
  if (!id) return;
  if (id === "stockValue" || id === "agingRisk") {
    inventoryAnalysis.value?.showAging(id === "stockValue" ? "all" : "risk");
    await nextTick();
    inventoryAnalysis.value?.$el?.scrollIntoView({ block: "nearest" });
    return;
  }
  const kind = id === "todayInbound" ? "inbound" : "outbound";
  documentsKind.value = kind;
}

async function openOverviewRecord(payload) {
  const kind = payload?.kind || payload?.row?.kind || "inbound";
  if (payload?.row) {
    openRow(payload.row, kind);
    return;
  }
  openRow(payload, kind);
}

function openLinkedRecord({ kind, record }) {
  selected.value = { kind, id: record.id };
}

function scanResult(result) {
  if (["material", "batch", "location"].includes(result.kind)) {
    emit("navigate", { path: inventoryScanPath(result), label: "库存扫码查询" });
  } else {
    openLinkedRecord(result);
  }
}

function closeAction() {
  action.value = "";
  actionRecord.value = null;
  actionPreset.value = null;
}

function openQuickAction(item) {
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再办理业务");
    return;
  }
  if (state.workingCount) {
    feedback.info("正在处理另一项操作，请稍后再试");
    return;
  }
  action.value = item.id;
}

function agingTransfer(preset) {
  actionPreset.value = preset;
  action.value = "transfer";
}

async function lockStock(row) {
  if (state.meta.companyId === "all") {
    feedback.warning("全部公司仅供查看，请先选择具体公司再锁定库存");
    return;
  }
  if (state.workingCount) {
    feedback.info("正在处理另一项操作，请稍后再试");
    return;
  }
  const unlocking = row.status === "已锁定";
  if (!(await confirmation.request({ title: unlocking ? "确认解除库存锁定吗？" : "确认锁定库存吗？", message: unlocking ? "确认后将解除当前库存锁定，恢复可用库存。" : "确认后将锁定当前库存余额，影响后续可用库存。", tone: "danger", confirmText: unlocking ? "确认解锁" : "确认锁定", summary: [{ label: "库存", value: row.code || row.id }, { label: "仓库", value: row.warehouse || "未提供" }] }))) return;
  interaction.setBusy("aging", true);
  try {
    await saved(actions.lockStock(row.id));
  } finally {
    interaction.setBusy("aging", false);
    confirmation.release();
  }
}

function discardPendingChanges() {
  flows.value?.discardPendingChanges?.();
  recordActions.value?.discardPendingChanges?.();
  closeAction();
  selected.value = { kind: "", id: "" };
  documentsKind.value = "";
  interaction.reset();
}

defineExpose({ discardPendingChanges });
</script>

<template>
  <div class="wm-page">
    <h1 class="sr-only">仓储总览</h1>
    <section class="wm-metric-grid" aria-label="仓储指标">
      <component
        :is="metric.action ? 'button' : 'article'"
        v-for="metric in metrics"
        :key="metric.id"
        :type="metric.action ? 'button' : undefined"
        class="wm-overview-metric"
        :aria-label="metric.label"
        :aria-describedby="metricHints[metric.action] ? `wm-overview-metric-hint-${metric.id}` : undefined"
        @click="openMetric(metric.action)"
      >
        <div class="wm-overview-metric-copy">
          <span>{{ metric.label }}</span><strong>{{ metric.value }}</strong><small>{{ metric.note }}</small>
          <small v-if="metricHints[metric.action]" :id="`wm-overview-metric-hint-${metric.id}`">{{ metricHints[metric.action] }}</small>
        </div>
        <span class="wm-metric-icon" :data-tone="metric.tone"><component :is="icons[metric.icon] || Coins" class="h-5 w-5" /></span>
      </component>
    </section>

    <section class="wm-panel wm-overview-actions" aria-labelledby="wm-overview-actions-title" aria-describedby="wm-overview-actions-description">
      <div class="wm-panel-header wm-overview-actions-header">
        <h2 id="wm-overview-actions-title">快捷操作</h2>
        <p id="wm-overview-actions-description">{{ state.meta.companyId === 'all' ? '当前为全部公司，只能查看；请选择具体公司后办理业务' : '登记其他出入库，或发起仓库间调拨。' }}</p>
      </div>
      <div class="wm-overview-action-bar">
        <WarehouseDisabledHint v-for="item in quickActions" :key="item.id" :disabled="state.meta.companyId === 'all'" :reason="'全部公司仅供查看，请先选择具体公司'" :label="item.label"><button


          type="button"
          class="wm-overview-quick-action"
          :aria-label="item.label"
          :disabled="state.meta.companyId === 'all'"
          :title="state.meta.companyId === 'all' ? '请先选择具体公司' : ''"
          @click="openQuickAction(item)"
        >
          <component :is="item.icon" class="h-5 w-5" /><span><strong>{{ item.label }}</strong><small>{{ item.note }}</small></span>
        </button></WarehouseDisabledHint>
      </div>
    </section>

    <OverviewWorkspace
      :read-only="state.meta.companyId === 'all'"
      @open-record="openOverviewRecord"
    />
    <OverviewInventoryAnalysis
      ref="inventoryAnalysis"
      :busy="state.workingCount > 0"
      :read-only="state.meta.companyId === 'all'"
      @transfer="agingTransfer"
      @lock="lockStock"
      @open-detail="openRow($event, 'stock')"
    />
    <OverviewSupportingPanel
      :overview="overview"
      :company-id="state.meta.companyId"
      :details-revision="detailsRevision"
      :initial-state="supportingState"
      :details-loading="overviewDetailsLoading"
      :details-error="overviewDetailsError"
      @state-change="emit('supporting-state-change', $event)"
      @need-details="ensureOverviewDetails"
      @open-record="openOverviewRecord"
    />
  </div>
  <WarehouseMovementFlows ref="flows" :action="action" :record="actionRecord" :preset="actionPreset" :suspended="Boolean(selected.id)" @close="closeAction" @dirty-change="interaction.setDirty('flow', $event)" @busy-change="interaction.setBusy('flow', $event)" @saved="saved" @open-record="openLinkedRecord" />
  <WarehouseRecordActions ref="recordActions" :kind="selected.kind" :id="selected.id" @close="selected = { kind: '', id: '' }" @dirty-change="interaction.setDirty('record', $event)" @busy-change="interaction.setBusy('record', $event)" @saved="saved" @open-record="openLinkedRecord" @scan-result="scanResult" />
  <OverviewDocumentsDialog :kind="documentsKind" :suspended="Boolean(selected.id)" @close="documentsKind = ''" @open-record="openLinkedRecord" />
</template>

<style scoped src="../styles/overview.css"></style>
