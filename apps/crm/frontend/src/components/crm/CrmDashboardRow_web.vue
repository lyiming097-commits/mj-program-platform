<script setup>
import { computed, onBeforeUnmount } from 'vue';

const props = defineProps({ panels: Array, weights: Object, scale: Number, adaptive: Boolean, label: String });
const emit = defineEmits(['resize']);
const gutter = 12;
const minimum = panel => Math.round(panel.min * props.scale);
const weight = panel => props.weights[panel.id] || panel.weight;
const pairShare = (left, right) => weight(left) / (weight(left) + weight(right));
const rowStyle = computed(() => {
  const gutterWidth = Math.max(0, props.panels.length - 1) * gutter;
  const minWidth = props.panels.reduce((total, panel) => total + minimum(panel), gutterWidth);
  const nominalWidth = props.panels.reduce((total, panel) => total + Math.round(panel.width * props.scale), gutterWidth);
  const totalWeight = props.panels.reduce((total, panel) => total + weight(panel), 0);
  return {
    width: props.adaptive ? '100%' : `${nominalWidth}px`,
    minWidth: `${minWidth + Math.max(0, props.panels.length - 1) * 44}px`,
    gridTemplateColumns: props.panels.map(panel => {
      const share = weight(panel) / totalWeight;
      return `calc(${share * 100}% + (${minimum(panel) - minWidth * share}px))`;
    }).join(` ${gutter}px `),
  };
});

let drag;

function resize(left, right, share) {
  const total = weight(left) + weight(right);
  const bounded = Math.min(0.99, Math.max(0.01, share));
  emit('resize', { [left.id]: total * bounded, [right.id]: total * (1 - bounded) });
}

function stop() {
  if (!drag) return;
  const { handle, pointerId } = drag;
  drag = null;
  if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
  window.removeEventListener('blur', stop);
}

function start(event, left, right) {
  if (event.button !== 0 || !event.isPrimary) return;
  const handle = event.currentTarget;
  const leftExtra = handle.previousElementSibling.offsetWidth - minimum(left);
  const available = leftExtra + handle.nextElementSibling.offsetWidth - minimum(right);
  if (available < 1) return;
  stop();
  drag = { handle, left, right, leftExtra, available, x: event.clientX, pointerId: event.pointerId };
  handle.setPointerCapture(event.pointerId);
  window.addEventListener('blur', stop);
  event.preventDefault();
}

function move(event) {
  if (drag?.pointerId !== event.pointerId) return;
  resize(drag.left, drag.right, (drag.leftExtra + event.clientX - drag.x) / drag.available);
}

function keyboard(event, left, right) {
  const share = pairShare(left, right);
  const step = event.shiftKey ? 0.15 : 0.05;
  const changes = { ArrowLeft: share - step, ArrowRight: share + step, Home: 0.01, End: 0.99 };
  if (!Object.hasOwn(changes, event.key)) return;
  event.preventDefault();
  resize(left, right, changes[event.key]);
}

onBeforeUnmount(stop);
</script>

<template>
  <div v-if="panels.length" class="dashboard-row-overflow" role="region" :aria-label="label" tabindex="0">
    <div class="prototype-dashboard-row" :style="rowStyle">
      <template v-for="(panel, index) in panels" :key="panel.id">
        <div :id="'crm-dashboard-' + panel.id" class="prototype-dashboard-slot">
          <slot :name="panel.id" />
        </div>
        <div v-if="panels[index + 1]" class="dashboard-split-handle" role="separator" tabindex="0"
          aria-orientation="vertical" aria-valuemin="1" aria-valuemax="99"
          :aria-controls="'crm-dashboard-' + panel.id + ' crm-dashboard-' + panels[index + 1].id"
          :aria-label="panel.name + '与' + panels[index + 1].name + '分栏宽度'"
          :aria-valuenow="Math.round(pairShare(panel, panels[index + 1]) * 100)"
          @pointerdown="start($event, panel, panels[index + 1])" @pointermove="move"
          @pointerup="stop" @pointercancel="stop" @lostpointercapture="stop"
          @keydown="keyboard($event, panel, panels[index + 1])"
          @dblclick="resize(panel, panels[index + 1], panel.weight / (panel.weight + panels[index + 1].weight))" />
      </template>
    </div>
  </div>
</template>

<style scoped>
.dashboard-row-overflow { min-width: 0; overflow-x: auto; }
.prototype-dashboard-row { display: grid; height: 100%; grid-template-rows: minmax(0, 1fr); align-items: stretch; }
.prototype-dashboard-slot { min-width: 0; min-height: 0; }
.dashboard-split-handle { display: grid; place-items: center; cursor: col-resize; touch-action: none; }
.dashboard-split-handle::before { width: 3px; height: 52px; border-radius: 3px; background: #b5c6d9; content: ''; }
.dashboard-split-handle:hover::before, .dashboard-split-handle:focus-visible::before { background: #0f766e; }
</style>
