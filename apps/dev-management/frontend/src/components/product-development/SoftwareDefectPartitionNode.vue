<script setup>
import { LayoutGrid } from "@lucide/vue";
import SoftwareDefectPartitionEntry from "./SoftwareDefectPartitionEntry.vue";
import SoftwareDefectPartitionRow from "./SoftwareDefectPartitionRow.vue";
defineProps({ node: { type: Object, required: true }, openKey: String, disabled: Boolean });
const emit = defineEmits(["open-list"]);
</script>

<template>
  <section v-if="node.kind === 'partition'" class="partition" :data-depth="node.depth" :data-product-domain="node.isDomain ? node.nodeId : undefined" :style="{ '--partition-accent': node.accentColor }" :data-partition-root="node.nodeId == null ? 'true' : undefined" :aria-label="`${node.name}分区`">
    <header class="partition-header">
      <LayoutGrid :size="16" :stroke-width="1.7" data-partition-icon="layout-grid" aria-hidden="true" />
      <h3>{{ node.name }}</h3>
    </header>
    <div class="partition-body">
      <SoftwareDefectPartitionEntry v-if="node.entry" :node="node.entry" :open-key="openKey" :disabled="disabled" @open-list="(entry, event) => emit('open-list', entry, event)" />
      <SoftwareDefectPartitionRow v-for="row in node.rows" :key="row.sortOrder" :row="row">
        <SoftwareDefectPartitionNode v-for="child in row.items" :key="child.key" :node="child" :open-key="openKey" :disabled="disabled" @open-list="(entry, event) => emit('open-list', entry, event)" />
      </SoftwareDefectPartitionRow>
      <span v-if="!node.rows.length && !node.entry" class="partition-empty">暂无产品</span>
    </div>
  </section>
  <SoftwareDefectPartitionEntry v-else :node="node" :open-key="openKey" :disabled="disabled" @open-list="(entry, event) => emit('open-list', entry, event)" />
</template>

<style scoped>
.partition { min-width: 0; border: var(--partition-border-width) solid color-mix(in srgb, var(--partition-accent) var(--partition-container-border-tint), var(--partition-surface)); border-radius: var(--partition-radius); overflow: hidden; background-color: color-mix(in srgb, var(--partition-accent) var(--partition-container-tint), var(--partition-surface)); display: flex; flex-direction: column; }
/* Paint the prototype's top stripe inside the existing 1px border. */
.partition[data-product-domain] { background-image: linear-gradient(var(--partition-accent), var(--partition-accent)); background-repeat: no-repeat; background-size: 100% var(--partition-domain-stripe); }
.partition-header { display: flex; align-items: center; gap: 8px; padding: 13px 14px 0; color: var(--partition-accent); }
.partition-header > svg { flex-shrink: 0; }
.partition-header h3 { margin: 0; min-width: 0; color: var(--partition-text); font-size: 13px; font-weight: 600; line-height: 20px; overflow-wrap: anywhere; }
.partition-body { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: var(--partition-row-gap); padding: var(--partition-padding); }
.partition-empty { font-size: 12px; line-height: 18px; color: var(--partition-muted); overflow-wrap: anywhere; }
@media (forced-colors: active) {
  .partition { background: Canvas; border-color: CanvasText; }
  .partition-header { color: CanvasText; }
}
</style>
