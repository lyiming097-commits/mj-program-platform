<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { computed, ref, watch } from "vue";

import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";
import WarehouseTabs from "@/components/common/WarehouseTabs.vue";
import OverviewSection from "./OverviewSection.vue";
import { navigateOverviewTabs } from "@/composables/overviewTabNavigation.js";

const props = defineProps({
  overview: { type: Object, required: true },
  companyId: { type: String, default: "all" },
  detailsRevision: { type: Number, default: 0 },
  initialState: { type: Object, default: null },
  detailsLoading: Boolean,
  detailsError: { type: String, default: "" },
});
const emit = defineEmits(["open-record", "need-details", "state-change"]);
const expanded = ref(props.initialState?.expanded ?? true);
const activeTab = ref(props.initialState?.activeTab ?? "occupancy");
const tabs = [
  { id: "occupancy", label: "仓库占用", description: "查看当前公司范围内的仓库占用及库位数量。" },
  { id: "trend", label: "出入库趋势", description: "近7日出入库趋势，按单据数量统计。" },
  { id: "activities", label: "最近动态", description: "查看最近业务动态，点击记录打开对应详情。" },
];
const description = computed(() => expanded.value ? tabs.find(tab => tab.id === activeTab.value).description : "仓库占用、近7日出入库趋势、最近动态");
const maxTrend = computed(() => Math.max(1, ...props.overview.trend.flatMap(row => [row.inbound, row.outbound])));

watch([expanded, activeTab], ([open, tab]) => {
  emit("state-change", { expanded: open, activeTab: tab });
});
watch([expanded, activeTab, () => props.companyId, () => props.detailsRevision], ([open, tab]) => {
  if (open) emit("need-details", tab);
}, { immediate: true });
</script>

<template>
  <OverviewSection v-model:open="expanded" title="辅助信息" :description="description" body-id="wm-overview-support-content" class="wm-overview-support">
    <div class="wm-overview-support-body">
      <WarehouseTabs v-model="activeTab" :items="tabs" label="总览辅助信息" class="wm-overview-support-tabs" @keydown="navigateOverviewTabs" />
      <div v-show="activeTab === 'occupancy'" role="tabpanel" aria-labelledby="总览辅助信息-occupancy-tab" class="wm-overview-support-panel" tabindex="0">
        <WarehouseLoadingState :active="detailsLoading && activeTab === 'occupancy'" variant="inline" label="正在加载仓库占用…" :request-key="activeTab" />
        <div v-if="detailsError" class="wm-overview-support-empty" role="alert">{{ detailsError }} <button type="button" class="wm-link-button" @click="emit('need-details',activeTab)">重试</button></div>
        <div class="wm-warehouse-occupancy" :aria-busy="detailsLoading">
          <div class="wm-occupancy-list">
            <div v-for="warehouse in overview.occupancy.slice(0, 4)" :key="warehouse.id">
              <span><strong>{{ warehouse.name }}</strong><small>{{ warehouse.companyName }} · {{ warehouse.locations }} 个库位</small></span>
              <div class="wm-progress"><span :style="{ width: `${warehouse.capacity}%` }" /></div><b>{{ Number(warehouse.capacity) }}%</b>
            </div>
          </div>
          <p v-if="!detailsLoading && !detailsError && !overview.occupancy.length" class="wm-overview-support-empty">当前公司没有仓库</p>
        </div>
      </div>
      <div v-show="activeTab === 'trend'" role="tabpanel" aria-labelledby="总览辅助信息-trend-tab" class="wm-overview-support-panel" tabindex="0">
        <div class="wm-overview-chart" aria-label="近 7 日出入库趋势，按单据数量统计">
          <div v-for="day in overview.trend" :key="day.date" class="wm-overview-chart-day">
            <div class="wm-overview-chart-bars"><span :style="{ height: `${day.inbound / maxTrend * 100}%` }" :title="`入库 ${day.inbound} 单`" /><span class="out" :style="{ height: `${day.outbound / maxTrend * 100}%` }" :title="`出库 ${day.outbound} 单`" /></div>
            <small>{{ day.label }}</small>
          </div>
        </div>
        <div class="wm-overview-chart-legend"><span><i />入库</span><span><i class="out" />出库（近 7 日，按单据数）</span></div>
      </div>
      <div v-show="activeTab === 'activities'" role="tabpanel" aria-labelledby="总览辅助信息-activities-tab" class="wm-overview-support-panel" tabindex="0">
        <WarehouseLoadingState :active="detailsLoading && activeTab === 'activities'" variant="inline" label="正在加载最近动态…" :request-key="activeTab" />
        <div v-if="detailsError" class="wm-overview-support-empty" role="alert">
          <span>{{ detailsError }}</span>
          <button type="button" class="wm-link-button" @click="emit('need-details',activeTab)">重试</button>
        </div>
        <div class="wm-activity-list" :aria-busy="detailsLoading">
          <WarehouseDisabledHint v-for="row in overview.activities" :key="`${row.kind}-${row.id}`" :disabled="detailsLoading" :reason="'正在加载详情，请稍候'"><button   type="button" :disabled="detailsLoading" @click="emit('open-record', row)"><span class="wm-overview-activity-dot" /><span><strong>{{ row.number || row.id }}</strong><small>{{ row.summary }}</small></span><WarehouseTime :value="row.date" /></button></WarehouseDisabledHint>
          <p v-if="!detailsLoading && !detailsError && !overview.activities.length" class="wm-overview-support-empty">暂无业务动态</p>
        </div>
      </div>
    </div>
  </OverviewSection>
</template>

<style scoped src="../../styles/overview-support.css"></style>
