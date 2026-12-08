<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { Boxes } from "@lucide/vue";

import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseTabs from "@/components/common/WarehouseTabs.vue";
import WarehousePagination from "@/components/common/WarehousePagination.vue";
import { navigateOverviewTabs } from "@/composables/overviewTabNavigation.js";
import { overviewTaskSummary } from "@/data/overviewTaskSummary.js";
import { createOverviewPending } from "@/data/overviewPending.js";
import { useWarehouseStore } from "@/data/warehouseStore.js";

const props = defineProps({ readOnly: Boolean });
const emit = defineEmits(["open-record"]);
const activeTab = ref("inbound");
const workspace = useWarehouseStore();
const pending = createOverviewPending(workspace);
const panels = new Map();
let unobserve = () => {};
watch([activeTab, () => workspace.state.meta.companyId, () => workspace.state.meta.loaded], ([kind, , ready], previous) => {
  unobserve();
  unobserve = () => {};
  if (!ready || previous?.[1] !== workspace.state.meta.companyId) {
    panels.forEach(panel => { panel.scrollTop = 0; });
  }
  if (!ready) return;
  unobserve = workspace.queries.observePage(pending.name(kind));
  void pending.load(kind);
}, { immediate: true });
onBeforeUnmount(() => unobserve());
const tabs = [
  { id: "inbound", label: "待入库", description: "点击入库单据查看详情，按当前状态继续办理。", readOnlyDescription: "点击入库单据查看详情及当前处理状态。", emptyText: "暂无待入库单据" },
  { id: "outbound", label: "待出库", description: "点击出库单据查看详情，按当前状态继续办理。", readOnlyDescription: "点击出库单据查看详情及当前处理状态。", emptyText: "暂无待出库单据" },
];
const activeView = computed(() => tabs.find(tab => tab.id === activeTab.value));
const description = computed(() => props.readOnly && activeView.value.readOnlyDescription || activeView.value.description);
const taskViews = computed(() => tabs.map(tab => ({ ...tab, kind: tab.id,
  rows: pending.rows(tab.id), query: pending.result(tab.id) })));
const current = computed(() => pending.result(activeTab.value));
watch(() => [workspace.state.meta.companyId, ...tabs.flatMap(tab => {
  const pagination = pending.result(tab.id).pagination;
  return [pagination.page, pagination.pageSize];
})], (value, previous) => {
  tabs.forEach((tab, index) => {
    if (!previous || value[0] !== previous[0] || value[index * 2 + 1] !== previous[index * 2 + 1]
      || value[index * 2 + 2] !== previous[index * 2 + 2]) {
      const panel = panels.get(tab.id);
      if (panel) panel.scrollTop = 0;
    }
  });
}, { flush: 'post' });
const taskSummary = (row, kind) => overviewTaskSummary(row, kind);
</script>

<template>
  <section class="wm-panel wm-overview-workspace" aria-label="待处理工作" aria-describedby="wm-overview-work-description">
    <div class="wm-panel-header wm-overview-work-header">
      <h2>待处理工作</h2>
      <p id="wm-overview-work-description">{{ description }}</p>
    </div>
    <div class="wm-overview-work-toolbar">
      <WarehouseTabs v-model="activeTab" :items="tabs" label="待处理工作" class="wm-overview-work-tabs" @keydown="navigateOverviewTabs" />
      <WarehousePagination :request-key="current.ticket" :loaded="current.hasResult"
        :page="current.pagination.page" :page-size="current.pagination.pageSize" :total="current.pagination.total"
        :loading="current.loading" :disabled="workspace.state.workingCount > 0" :disabled-reason="'正在处理业务，请稍候再翻页'"
        @update:page="pending.load(activeTab, { page: $event })"
        @update:page-size="pending.load(activeTab, { pageSize: $event })"
      />
    </div>
    <div
      v-for="view in taskViews"
      v-show="activeTab === view.id"
      :key="view.id"
      :ref="element => element ? panels.set(view.id, element) : panels.delete(view.id)"
      role="tabpanel"
      :aria-labelledby="`待处理工作-${view.id}-tab`"
      class="wm-overview-task-panel"
      :aria-busy="view.query.loading"
      tabindex="0"
    >
      <div v-if="view.query.error" class="wm-overview-task-error" role="alert">
        {{ view.query.error }}
        <WarehouseDisabledHint  :disabled="view.query.loading" :reason="'正在加载待办，请稍候'"><button type="button" class="wm-link-button" :disabled="view.query.loading" @click="pending.load(view.id, { retry: true })">重试</button></WarehouseDisabledHint>
      </div>
      <div v-if="view.rows.length" class="wm-overview-task-list">
        <WarehouseDisabledHint v-for="row in view.rows" :key="row.recordKey||`${row.kind||view.kind}-${row.id || row.code}`" :disabled="view.query.loading" :reason="'正在加载待办，请稍候'"><button


          type="button"
          class="wm-overview-task-row"
          :disabled="view.query.loading"
          :class="{ 'wm-overview-task-row-pending': view.kind !== 'stock' }"
          @click="emit('open-record', { kind: row.kind||view.kind, row })"
        >
          <span v-if="view.kind !== 'stock'" class="wm-overview-task-copy">
            <strong class="wm-overview-task-material" :title="taskSummary(row, view.kind).materialLabel">{{ taskSummary(row, view.kind).materialLabel }}</strong>
            <span class="wm-overview-task-meta">
              <small class="wm-overview-task-context" :title="taskSummary(row, view.kind).contextLabel">{{ taskSummary(row, view.kind).contextLabel }}</small>
              <small class="wm-overview-task-document" :title="`单据号：${taskSummary(row, view.kind).documentNumber}`">单据号：{{ taskSummary(row, view.kind).documentNumber }}</small>
            </span>
          </span>
          <span v-if="view.kind !== 'stock'" class="wm-overview-task-side">
            <span v-if="taskSummary(row, view.kind).quantityLabel" class="wm-overview-task-quantity">
              <small>{{ view.kind === "inbound" ? "登记数量" : "单据数量" }}</small>
              <b :title="taskSummary(row, view.kind).quantityLabel">{{ taskSummary(row, view.kind).quantityLabel }}</b>
            </span>
            <WarehouseStatusBadge :status="row.status" />
          </span>
          <template v-else>
            <span><strong>{{ row.number || row.code }}</strong><small>{{ row.type || row.name }} · {{ row.party || row.target || row.warehouse }}</small></span>
            <WarehouseStatusBadge :status="row.status" />
          </template>
        </button></WarehouseDisabledHint>
      </div>

      <div v-else-if="!view.query.error && view.query.loaded" class="wm-overview-empty"><Boxes class="h-6 w-6" /><span>{{ view.emptyText }}</span></div>
    </div>
  </section>
</template>

<style scoped src="../../styles/overview-workspace.css"></style>
