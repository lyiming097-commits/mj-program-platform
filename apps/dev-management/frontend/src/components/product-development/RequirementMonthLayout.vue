<script setup>
import { computed, ref } from "vue";

const props = defineProps({
  groups: { type: Array, default: () => [] },
  fixedUnplanned: { type: Boolean, default: false },
  scrollLabel: { type: String, default: "执行月份分栏，可左右滚动" },
});
const horizontalScroll = ref(null);
const unplannedGroup = computed(() => props.groups.find((group) => group.unplanned));
const monthGroups = computed(() => props.groups.filter((group) => !group.unplanned));

defineExpose({ getHorizontalScrollElement: () => horizontalScroll.value });
</script>

<template>
  <div :class="fixedUnplanned ? 'requirement-month-layout' : 'dimension-board-track'">
    <template v-if="fixedUnplanned">
      <slot v-if="unplannedGroup" name="lane" :group="unplannedGroup" />
      <div
        ref="horizontalScroll"
        class="requirement-month-scroll"
        role="region"
        :aria-label="scrollLabel"
        tabindex="0"
      >
        <div class="requirement-month-track">
          <slot v-for="group in monthGroups" :key="group.key" name="lane" :group="group" />
        </div>
      </div>
    </template>
    <template v-else>
      <slot v-for="group in groups" :key="group.key" name="lane" :group="group" />
    </template>
  </div>
</template>

<style scoped>
.requirement-month-layout {
  display: grid;
  width: 100%;
  min-width: 0;
  min-height: 100%;
  grid-template-columns: var(--requirement-month-lane-width) minmax(0, 1fr);
  align-items: stretch;
  gap: var(--requirement-board-gap);
}
.requirement-month-scroll {
  min-width: 0;
  overflow-x: auto;
  overflow-y: hidden;
}
.requirement-month-scroll:focus-visible {
  outline: 2px solid #60a5fa;
  outline-offset: -2px;
}
.requirement-month-track {
  display: flex;
  width: max-content;
  min-height: 100%;
  align-items: stretch;
  gap: var(--requirement-board-gap);
}
.requirement-month-layout :slotted(.lane) {
  width: var(--requirement-month-lane-width);
  min-width: 0;
  flex: 0 0 var(--requirement-month-lane-width);
}
</style>
