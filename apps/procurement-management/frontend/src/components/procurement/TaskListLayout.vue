<script setup>
import { onBeforeUnmount, ref, watch } from "vue";

const props = defineProps({
  detailOpen: Boolean, detailWidth: { type: Number, default: 68 },
});
const emit = defineEmits(["detail-width-change"]);
const shell = ref(null);
const resizing = ref(false);
let drag = null;

function setWidth(value) {
  emit("detail-width-change", Math.min(80, Math.max(32, value)));
}
function startResize(event) {
  if (event.pointerType === "mouse" && event.button !== 0) return;
  const width = shell.value?.getBoundingClientRect().width;
  if (!width) return;
  event.preventDefault();
  drag = { x: event.clientX, width, detailWidth: props.detailWidth };
  resizing.value = true;
  event.currentTarget.setPointerCapture?.(event.pointerId);
  window.addEventListener("pointermove", moveResize);
  window.addEventListener("pointerup", stopResize);
  window.addEventListener("pointercancel", stopResize);
  window.addEventListener("resize", stopResize);
}
function moveResize(event) {
  if (drag) setWidth(drag.detailWidth - (event.clientX - drag.x) / drag.width * 100);
}
function stopResize() {
  drag = null;
  resizing.value = false;
  window.removeEventListener("pointermove", moveResize);
  window.removeEventListener("pointerup", stopResize);
  window.removeEventListener("pointercancel", stopResize);
  window.removeEventListener("resize", stopResize);
}
watch(() => props.detailOpen, stopResize);
onBeforeUnmount(stopResize);
</script>

<template>
  <section
    ref="shell"
    class="pm-pane pm-task-split-shell pm-task-list-layout"
    :class="{ 'is-open': detailOpen, 'is-resizing': resizing, 'has-table-heading': Boolean($slots['table-header']) }"
    :style="{ '--pm-detail-width': `${detailWidth}%` }"
  >
    <!-- Keep the list and its pagination in one scroll boundary. -->
    <div class="pm-task-list-container">
      <div class="pm-pane pm-task-view-content">
        <div class="pm-task-list-heading"><slot name="header" /></div>
        <div class="pm-task-table-frame" :class="{ 'pm-table-panel': false }">
          <div v-if="$slots['table-header']" class="pm-task-table-heading"><slot name="table-header" /></div>
          <div class="pm-task-list-pane" :class="{ 'pm-table-panel': true }"><slot /></div>
          <slot name="pagination" />
        </div>
      </div>
    </div>
    <button
      v-if="detailOpen"
      type="button"
      class="pm-task-splitter"
      role="separator"
      aria-label="调整任务详情宽度"
      aria-orientation="vertical"
      :aria-valuemin="32"
      :aria-valuemax="80"
      :aria-valuenow="Math.round(detailWidth)"
      @pointerdown="startResize"
      @keydown.left.prevent="setWidth(detailWidth + 2)"
      @keydown.right.prevent="setWidth(detailWidth - 2)"
    />
    <slot name="detail" />
  </section>
</template>
