<script setup>
import { computed } from "vue";
import { softwareDefectPartitionRowMinWidth } from "./software-defect-partition.js";

const props = defineProps({
  row: { type: Object, required: true },
  singleRow: { type: Boolean, default: false },
});
const layoutStyle = computed(() => ({
  "--partition-row-min-width": `${softwareDefectPartitionRowMinWidth(props.row.items)}px`,
  "--partition-row-columns": Math.max(1, props.row.items.length),
}));
</script>

<template>
  <div class="partition-sort-row" :class="{ 'is-single-row': singleRow }" :data-sort="row.sortOrder" :style="layoutStyle">
    <slot />
  </div>
</template>

<style scoped>
.partition-sort-row {
  display: grid;
  min-width: 0;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, var(--partition-row-min-width)), 1fr));
  grid-auto-flow: row;
  align-items: stretch;
  align-content: start;
  gap: var(--partition-row-gap);
}
.partition-sort-row.is-single-row {
  grid-template-columns: repeat(var(--partition-row-columns), minmax(0, 1fr));
}
</style>
