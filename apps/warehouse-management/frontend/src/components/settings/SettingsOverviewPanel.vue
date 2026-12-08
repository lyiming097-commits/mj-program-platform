<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { Database, MapPinned, ScanBarcode, SlidersHorizontal } from "@lucide/vue";
import WarehouseLoadingState from "@/components/common/WarehouseLoadingState.vue";

defineProps({
  metrics: { type: Object, required: true },
  summary: { type: String, required: true },
  loading: Boolean,
  error: { type: String, default: "" },
});

defineEmits(["retry"]);
</script>

<template>
  <section id="warehouse-settings-overview" class="wm-settings-overview" aria-label="参数概况">
    <WarehouseLoadingState :active="loading" variant="inline" label="正在读取参数概况…" />
    <p v-if="error" class="wm-settings-overview-error" role="alert">{{ error }} <WarehouseDisabledHint  :disabled="loading" :reason="'正在加载数据，请稍候'"><button type="button" class="wm-link-button" :disabled="loading" @click="$emit('retry')">重试统计</button></WarehouseDisabledHint></p>
    <template v-else-if="!loading">
      <p class="wm-settings-overview-summary">{{ summary }}</p>
      <div class="wm-settings-overview-grid">
        <article>
          <span class="wm-settings-metric-icon"><Database class="h-5 w-5" /></span>
          <div><small>通用主数据</small><strong>{{ metrics.masterData }} 项</strong><p>物料 / 仓库 / 库位</p></div>
        </article>
        <article>
          <span class="wm-settings-metric-icon"><MapPinned class="h-5 w-5" /></span>
          <div><small>库位</small><strong>{{ metrics.locations }} 个</strong><p>{{ metrics.activeLocations }} 个可用库位</p></div>
        </article>
        <article>
          <span class="wm-settings-metric-icon"><ScanBarcode class="h-5 w-5" /></span>
          <div><small>条码标签</small><strong>{{ metrics.barcodeLabels }} 个</strong><p>智能覆盖 {{ metrics.smartRate }}%</p></div>
        </article>
        <article>
          <span class="wm-settings-metric-icon"><SlidersHorizontal class="h-5 w-5" /></span>
          <div><small>模块参数</small><strong>{{ metrics.moduleGroups }} 类</strong><p>平均占用 {{ metrics.averageOccupancy }}%</p></div>
        </article>
      </div>
    </template>
  </section>
</template>
