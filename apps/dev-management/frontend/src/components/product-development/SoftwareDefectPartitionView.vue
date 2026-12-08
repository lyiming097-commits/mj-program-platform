<script setup>
import SoftwareDefectPartitionNode from "./SoftwareDefectPartitionNode.vue";
import SoftwareDefectPartitionRow from "./SoftwareDefectPartitionRow.vue";
import { Folder } from "@lucide/vue";
import { SOFTWARE_DEFECT_PARTITION_METRICS as metrics, SOFTWARE_DEFECT_PARTITION_COLORS } from "./software-defect-partition.js";
const layoutStyle = {
  '--partition-accent': SOFTWARE_DEFECT_PARTITION_COLORS[0],
  '--partition-row-gap': `${metrics.rowGap}px`,
  '--partition-padding': `${metrics.partitionPadding}px`,
  '--partition-border-width': `${metrics.partitionBorderWidth}px`,
};
defineProps({ projection: Object, openKey: String, disabled: Boolean, loading: Boolean, errorMessage: String });
const emit = defineEmits(["open-list", "retry"]);
</script>

<template>
  <div class="software-defect-partition-view" :style="layoutStyle" role="tabpanel" aria-label="软件需求分区视图" tabindex="0">
    <div v-if="errorMessage" class="partition-state" role="alert"><span>{{ errorMessage }}</span><button type="button" @click="emit('retry')">重新加载目录</button></div>
    <div v-else-if="loading" class="partition-state" role="status">正在加载软件产品目录…</div>
    <div v-else-if="!projection?.rows.length" class="partition-state">{{ projection ? '没有匹配的产品或软件需求，请调整筛选条件。' : '暂无可访问的软件产品目录树。' }}</div>
    <div v-else class="partition-content">
      <header class="partition-catalog-header">
        <Folder :size="16" data-partition-icon="folder" aria-hidden="true" />
        <h2>{{ projection.rootTitle }}</h2>
      </header>
      <div class="partition-board">
        <SoftwareDefectPartitionRow v-for="row in projection.rows" :key="row.sortOrder" :row="row" :single-row="row.items.some(node => node.isDomain)">
          <SoftwareDefectPartitionNode v-for="node in row.items" :key="node.key" :node="node" :open-key="openKey" :disabled="disabled" @open-list="(entry, event) => emit('open-list', entry, event)" />
        </SoftwareDefectPartitionRow>
      </div>
    </div>
  </div>
</template>

<style scoped>
.software-defect-partition-view {
  --partition-border: #e2e8f0;
  --partition-weak: #f8fafc;
  --partition-text: #0f172a;
  --partition-muted: #64748b;
  --partition-primary: #2563eb;
  --partition-surface: #fff;
  --partition-container-tint: 7%;
  --partition-container-border-tint: 24%;
  --partition-icon-tint: 9%;
  --partition-icon-border-tint: 20%;
  --partition-hover-tint: 5%;
  --partition-domain-stripe: 3px;
  --partition-radius: 8px;
  flex: 1 1 auto; min-width: 0; min-height: 0; overflow-x: hidden; overflow-y: auto; overscroll-behavior: contain; padding: 20px; background: var(--partition-surface); scrollbar-color: #cbd5e1 transparent; scrollbar-width: thin;
}
.software-defect-partition-view:focus-visible { outline: 2px solid var(--partition-primary); outline-offset: -2px; }
.partition-content { min-width: 0; }
.partition-catalog-header { display: flex; align-items: center; gap: 8px; padding: 0 0 18px; color: var(--partition-primary); }
.partition-catalog-header h2 { margin: 0; min-width: 0; color: var(--partition-text); font-size: 14px; font-weight: 600; line-height: 20px; overflow-wrap: anywhere; }
.partition-board { display: flex; min-width: 0; flex-direction: column; gap: 16px; }
.partition-state { display: grid; justify-items: center; gap: 12px; padding: 48px 20px; color: var(--partition-muted); font-size: 13px; }
.partition-state[role="alert"] { color: #b91c1c; }
.partition-state button { min-height: 34px; border: 1px solid var(--partition-border); border-radius: 8px; padding: 0 12px; color: var(--partition-primary); background: #fff; cursor: pointer; }
</style>
