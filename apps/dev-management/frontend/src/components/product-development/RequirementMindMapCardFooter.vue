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
  <span
    class="requirement-map-requirement-details"
    :data-fit="fit"
    :data-wrapped="wrapped"
  >
    <span
      v-for="field in fields"
      :key="field.key"
      class="requirement-map-requirement-detail"
      :data-requirement-card-field="field.key"
      :title="`${field.label}：${field.value}`"
    >
      <b v-if="field.showLabel !== false">{{ field.label }}</b>
      <i>{{ field.value }}</i>
    </span>
  </span>
</template>

<style scoped>
.requirement-map-requirement-details {
  display: grid;
  width: 100%;
  min-width: 0;
  grid-template-columns: max-content max-content max-content;
  justify-content: space-between;
  gap: 6px;
  margin-top: auto;
  padding-top: 4px;
  color: #5f6c7e;
  font-size: 9px;
  line-height: 13px;
  letter-spacing: 0;
}
.requirement-map-requirement-details[data-fit="compact"] { font-size: 8.5px; line-height: 12px; }
.requirement-map-requirement-details[data-fit="dense"] { font-size: 8px; line-height: 11px; }
.requirement-map-requirement-detail { display: flex; min-width: 0; align-items: baseline; gap: 4px; }
.requirement-map-requirement-detail:nth-child(2) { justify-content: center; }
.requirement-map-requirement-detail:nth-child(3) { justify-content: flex-end; }
.requirement-map-requirement-detail b { flex: 0 0 auto; color: #7c8797; font-weight: 650; }
.requirement-map-requirement-detail i { color: #425064; font-style: normal; font-weight: 700; white-space: nowrap; }
.requirement-map-requirement-details[data-wrapped="true"] {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: start;
}
.requirement-map-requirement-details[data-wrapped="true"] .requirement-map-requirement-detail { align-items: flex-start; }
.requirement-map-requirement-details[data-wrapped="true"] .requirement-map-requirement-detail i {
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.requirement-map-requirement-details { grid-template-columns: max-content max-content; }
.requirement-map-requirement-details[data-wrapped="true"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.requirement-map-requirement-detail[data-requirement-card-field="owner"] { display: none; }
.requirement-map-requirement-detail:nth-child(2) { justify-content: flex-end; }
</style>
