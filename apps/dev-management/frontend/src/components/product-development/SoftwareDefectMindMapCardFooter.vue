<script setup>
import { computed } from "vue";

const props = defineProps({
  targetMonth: { type: String, default: "" },
  creator: { type: String, required: true },
  owner: { type: String, required: true },
  fit: { type: String, default: "normal" },
  wrapped: { type: Boolean, default: false },
});

const fields = computed(() => [
  { key: "month", label: "执行月份", value: props.targetMonth || "待规划", showLabel: false },
  { key: "creator", label: "创建人", value: props.creator },
  { key: "owner", label: "负责人", value: props.owner },
]);
</script>

<template>
  <span class="software-defect-map-details" :data-fit="fit" :data-wrapped="wrapped">
    <span
      v-for="field in fields"
      :key="field.key"
      class="software-defect-map-detail"
      :data-software-defect-card-field="field.key"
      :title="`${field.label}：${field.value}`"
    >
      <b v-if="field.showLabel !== false">{{ field.label }}</b>
      <i>{{ field.value }}</i>
    </span>
  </span>
</template>

<style scoped>
.software-defect-map-details { display: grid; width: 100%; min-width: 0; grid-template-columns: max-content max-content max-content; justify-content: space-between; gap: 6px; margin-top: auto; padding-top: 4px; color: #5f6c7e; font-size: 9px; line-height: 13px; letter-spacing: 0; }
.software-defect-map-details[data-fit="compact"] { font-size: 8.5px; line-height: 12px; }
.software-defect-map-details[data-fit="dense"] { font-size: 8px; line-height: 11px; }
.software-defect-map-detail { display: flex; min-width: 0; align-items: baseline; gap: 4px; }
.software-defect-map-detail:nth-child(2) { justify-content: center; }
.software-defect-map-detail:nth-child(3) { justify-content: flex-end; }
.software-defect-map-detail b { flex: 0 0 auto; color: #7c8797; font-weight: 650; }
.software-defect-map-detail i { color: #425064; font-style: normal; font-weight: 700; white-space: nowrap; }
.software-defect-map-details[data-wrapped="true"] { grid-template-columns: repeat(3, minmax(0, 1fr)); align-items: start; }
.software-defect-map-details[data-wrapped="true"] .software-defect-map-detail { align-items: flex-start; }
.software-defect-map-details[data-wrapped="true"] .software-defect-map-detail i { min-width: 0; white-space: normal; overflow-wrap: anywhere; word-break: break-word; }
.software-defect-map-details { grid-template-columns: max-content max-content; }
.software-defect-map-details[data-wrapped="true"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.software-defect-map-detail[data-software-defect-card-field="owner"] { display: none; }
.software-defect-map-detail:nth-child(2) { justify-content: flex-end; }
</style>
