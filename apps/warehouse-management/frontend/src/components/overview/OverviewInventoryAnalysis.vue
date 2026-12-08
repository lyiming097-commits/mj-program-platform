<script setup>
import { computed, ref } from "vue";

import InventoryAgingPanel from "@/components/inventory/InventoryAgingPanel.vue";

const props = defineProps({ busy: Boolean, readOnly: Boolean });
const emit = defineEmits(["transfer", "lock", "open-detail"]);
const agingPanel = ref(null);
const description = computed(() => props.readOnly
  ? "查看库存金额与库龄分布及异常库存明细。"
  : "查看库存金额与库龄分布，按库存条件选择可用处理操作。");

function showAging(mode) {
  agingPanel.value?.setMode(mode);
}

defineExpose({ showAging });
</script>

<template>
  <section class="wm-panel wm-overview-analysis" aria-label="库存金额与库龄分析" aria-describedby="wm-overview-analysis-description">
    <div class="wm-panel-header wm-overview-analysis-header">
      <h2>库存分析</h2>
      <p id="wm-overview-analysis-description">{{ description }}</p>
    </div>
    <InventoryAgingPanel
      ref="agingPanel"
      initial-mode="all"
      :show-summary="false"
      :busy="busy"
      @transfer="emit('transfer', $event)"
      @lock="emit('lock', $event)"
      @open-detail="emit('open-detail', $event)"
    />
  </section>
</template>

<style scoped src="../../styles/overview-analysis.css"></style>
