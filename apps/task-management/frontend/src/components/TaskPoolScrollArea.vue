<script setup>
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

const props = defineProps({
  resetKey: String,
  viewportClass: { type: String, default: "" },
  viewportRole: { type: String, default: "region" },
  viewportLabel: { type: String, default: "任务池内容" },
  scrollbarLabel: { type: String, default: "滚动任务池" },
  mapGestures: Boolean,
});
const viewport = ref(null), content = ref(null), track = ref(null);
const viewportId = `task-pool-scroll-${useId()}`;
const height = ref(0), total = ref(0), offset = ref(0), dragging = ref(false);
const maximum = computed(() => Math.max(0, total.value - height.value));
const thumbHeight = computed(() => Math.min(height.value, Math.max(28, height.value * height.value / (total.value || 1))));
const travel = computed(() => height.value - thumbHeight.value);
const thumbTop = computed(() => maximum.value ? offset.value / maximum.value * travel.value : 0);
let observer, pointer = null;

function measure() {
  if (!viewport.value) return;
  height.value = viewport.value.clientHeight;
  total.value = viewport.value.scrollHeight;
  offset.value = viewport.value.scrollTop;
}
function scrollTo(value) {
  if (!viewport.value) return;
  viewport.value.scrollTop = Math.max(0, Math.min(maximum.value, value));
  measure();
}
function stop() {
  const id = pointer?.id;
  pointer = null;
  dragging.value = false;
  if (id !== undefined && track.value?.hasPointerCapture(id)) track.value.releasePointerCapture(id);
}
function start(event) {
  // Embedded lists keep right-button map panning. Pool drawers retain their
  // existing isolated pointer behavior.
  if (props.mapGestures && event.button !== 0) return;
  event.stopPropagation();
  event.preventDefault();
  if (event.button !== 0 || !maximum.value || pointer) return;
  track.value.focus({ preventScroll: true });
  const box = track.value.getBoundingClientRect();
  const y = (event.clientY - box.top) / (box.height / track.value.clientHeight || 1);
  const withinThumb = y >= thumbTop.value && y <= thumbTop.value + thumbHeight.value;
  pointer = { id: event.pointerId, grab: withinThumb ? y - thumbTop.value : thumbHeight.value / 2 };
  dragging.value = true;
  track.value.setPointerCapture(event.pointerId);
  move(event);
}
function move(event) {
  if (!props.mapGestures || pointer) {
    event.stopPropagation();
    event.preventDefault();
  }
  if (!pointer || pointer.id !== event.pointerId) return;
  if (event.pointerType === "mouse" && !(event.buttons & 1)) { stop(); return; }
  const box = track.value.getBoundingClientRect();
  const y = (event.clientY - box.top) / (box.height / track.value.clientHeight || 1) - pointer.grab;
  scrollTo(travel.value ? y / travel.value * maximum.value : 0);
}
function wheel(event) {
  measure();
  const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? height.value : 1;
  scrollTo(offset.value + event.deltaY * unit);
}
function handleWheel(event) {
  if (props.mapGestures && event.ctrlKey) return;
  event.stopPropagation();
  event.preventDefault();
  wheel(event);
}
function finish(event) {
  if (!props.mapGestures || pointer) event.stopPropagation();
  stop();
}
defineExpose({ scrollByWheel: wheel });
function key(event) {
  const values = { ArrowDown: offset.value + 40, ArrowUp: offset.value - 40,
    PageDown: offset.value + height.value, PageUp: offset.value - height.value,
    Home: 0, End: maximum.value };
  if (!(event.key in values)) return;
  event.preventDefault();
  event.stopPropagation();
  scrollTo(values[event.key]);
}
watch(() => props.resetKey, () => { stop(); scrollTo(0); }, { flush: "post" });
watch(maximum, (value) => { if (!value) stop(); });
onMounted(() => {
  observer = new ResizeObserver(measure);
  observer.observe(viewport.value);
  observer.observe(content.value);
  window.addEventListener("blur", stop);
  measure();
});
onBeforeUnmount(() => { stop(); observer?.disconnect(); window.removeEventListener("blur", stop); });
</script>

<template>
  <div class="task-pool-scroll-area">
    <div :id="viewportId" ref="viewport" class="task-pool-scroll-viewport" :class="viewportClass"
      :role="viewportRole" :aria-label="viewportLabel" tabindex="0" @scroll.passive="measure" @keydown.self="key">
      <div ref="content" class="task-pool-groups"><slot /></div>
    </div>
    <div v-if="maximum > 0" ref="track" class="task-pool-scrollbar" :class="{ 'is-dragging': dragging }"
      role="scrollbar" :aria-label="scrollbarLabel" aria-orientation="vertical" :aria-controls="viewportId"
      :aria-valuemin="0" :aria-valuemax="Math.round(maximum)" :aria-valuenow="Math.round(offset)" tabindex="0"
      @pointerdown="start" @pointermove="move" @pointerup="finish"
      @pointercancel="stop" @lostpointercapture="stop" @wheel="handleWheel" @keydown="key">
      <div class="task-pool-scroll-thumb" :style="{ height: `${thumbHeight}px`, transform: `translateY(${thumbTop}px)` }" />
    </div>
  </div>
</template>

<style scoped>
.task-pool-scroll-area { --pool-scroll-track-width: 12px; --pool-scroll-thumb-width: 6px; position: relative; isolation: isolate; flex: 1; min-width: 0; min-height: 0; }
.task-pool-scroll-viewport { height: 100%; overflow: hidden auto; overscroll-behavior: contain; scrollbar-width: none; }
.task-pool-scroll-viewport::-webkit-scrollbar { display: none; width: 0; height: 0; }
.task-pool-scroll-viewport:focus-visible { outline: 1px solid var(--pool-accent, var(--task-primary)); outline-offset: -1px; }
.task-pool-groups { display: flex; flex-direction: column; gap: var(--pool-scroll-content-gap, var(--pool-group-gap, 0px)); padding: var(--pool-scroll-content-padding, 2px 2px var(--pool-group-gap, 0px)); }
.task-pool-scrollbar { position: absolute; inset: 0 0 0 auto; width: var(--pool-scroll-track-width); z-index: 10; touch-action: none; user-select: none; cursor: default; }
.task-pool-scroll-thumb { width: var(--pool-scroll-thumb-width); margin-inline: auto; border-radius: var(--pool-scroll-thumb-width); background: var(--mvp-muted); opacity: .4; }
.task-pool-scrollbar:hover .task-pool-scroll-thumb, .task-pool-scrollbar:focus-visible .task-pool-scroll-thumb, .task-pool-scrollbar.is-dragging .task-pool-scroll-thumb { opacity: .75; }
.task-pool-scrollbar:focus-visible { outline: 1px solid var(--pool-accent, var(--task-primary)); outline-offset: -1px; border-radius: var(--pool-scroll-thumb-width); }
</style>
