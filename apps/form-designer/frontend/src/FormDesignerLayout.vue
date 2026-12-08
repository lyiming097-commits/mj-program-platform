<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps<{ resizable: boolean }>()
const preferredWidths = defineModel<{ left: number; right: number } | null>({ default: null })
const layout = ref<HTMLElement | null>(null)
const available = ref(0)
const viewport = ref(window.innerWidth)
const resizing = ref(false)
const minimum = { left: 220, center: 400, right: 240 }
const sides = [
  { id: 'left', label: '调整组件栏宽度' },
  { id: 'right', label: '调整属性栏宽度' },
] as const
type Side = typeof sides[number]['id']
const enabled = computed(() => props.resizable && viewport.value > 960 && available.value >= minimum.left + minimum.center + minimum.right)
const defaults = computed(() => viewport.value <= 1180 ? { left: 252, right: 250 } : { left: 282, right: 276 })
const widths = computed(() => {
  const desired = preferredWidths.value || defaults.value
  const left = Math.max(minimum.left, desired.left)
  const right = Math.max(minimum.right, desired.right)
  const budget = Math.max(minimum.left + minimum.right, available.value - minimum.center)
  if (left + right <= budget) return { left, right }
  // Keep both sidebars usable when the window shrinks, preserving the preferred proportions.
  const extra = budget - minimum.left - minimum.right
  const leftWidth = minimum.left + Math.floor(extra * (left - minimum.left) / (left + right - minimum.left - minimum.right))
  return { left: leftWidth, right: budget - leftWidth }
})
const layoutStyle = computed(() => enabled.value ? {
  '--form-component-width': `${widths.value.left}px`,
  '--form-inspector-width': `${widths.value.right}px`,
  '--form-canvas-min-width': `${minimum.center}px`,
} : undefined)
let observer: ResizeObserver | undefined
let drag: { pointer: number; x: number; width: number; side: Side; target: HTMLElement } | null = null

function maximum(side: Side) {
  return Math.max(minimum[side], available.value - minimum.center - widths.value[side === 'left' ? 'right' : 'left'])
}
function resizeTo(side: Side, value: number) {
  preferredWidths.value = { ...widths.value, [side]: Math.round(Math.max(minimum[side], Math.min(maximum(side), value))) }
}
function start(event: PointerEvent, side: Side) {
  if (!enabled.value || event.button !== 0 || drag) return
  const target = event.currentTarget as HTMLElement
  target.focus()
  target.setPointerCapture(event.pointerId)
  drag = { pointer: event.pointerId, x: event.clientX, width: widths.value[side], side, target }
  resizing.value = true
}
function move(event: PointerEvent) {
  if (!drag || event.pointerId !== drag.pointer) return
  resizeTo(drag.side, drag.width + (event.clientX - drag.x) * (drag.side === 'left' ? 1 : -1))
}
function stop(event?: PointerEvent) {
  if (!drag || (event && event.pointerId !== drag.pointer)) return
  const previous = drag
  drag = null
  resizing.value = false
  if (previous.target.hasPointerCapture(previous.pointer)) previous.target.releasePointerCapture(previous.pointer)
}
function resizeByKey(event: KeyboardEvent, side: Side) {
  const step = (event.shiftKey ? 40 : 16) * (side === 'left' ? 1 : -1)
  const values: Record<string, number> = { ArrowLeft: widths.value[side] - step, ArrowRight: widths.value[side] + step, Home: minimum[side], End: maximum(side) }
  if (!Object.hasOwn(values, event.key)) return
  event.preventDefault()
  event.stopPropagation()
  resizeTo(side, values[event.key]!)
}
function reset() { stop(); preferredWidths.value = null }
function measure() {
  viewport.value = window.innerWidth
  available.value = layout.value?.clientWidth || 0
}
function blur() { stop() }
watch(enabled, value => { if (!value) stop() })
onMounted(() => {
  measure()
  observer = new ResizeObserver(measure)
  if (layout.value) observer.observe(layout.value)
  window.addEventListener('resize', measure)
  window.addEventListener('blur', blur)
})
onBeforeUnmount(() => {
  stop()
  observer?.disconnect()
  window.removeEventListener('resize', measure)
  window.removeEventListener('blur', blur)
})
</script>

<template>
  <div ref="layout" :class="{ 'form-panels-resizable': enabled, 'form-panels-resizing': resizing }" :style="layoutStyle">
    <slot />
    <template v-if="enabled">
      <div v-for="side in sides" :key="side.id" class="form-panel-resizer" :class="side.id"
        role="separator" tabindex="0" :aria-label="side.label" aria-orientation="vertical"
        :aria-valuemin="minimum[side.id]" :aria-valuemax="maximum(side.id)" :aria-valuenow="widths[side.id]"
        title="左右拖动调整宽度，双击恢复默认"
        @pointerdown.stop.prevent="start($event, side.id)" @pointermove="move" @pointerup="stop"
        @pointercancel="stop" @lostpointercapture="stop" @keydown="resizeByKey($event, side.id)" @dblclick.stop.prevent="reset" />
    </template>
  </div>
</template>

<style scoped>
.form-panels-resizable {
  --form-resizer-width: 10px;
  position: relative;
  grid-template-columns: var(--form-component-width) minmax(var(--form-canvas-min-width), 1fr) var(--form-inspector-width);
}
.form-panel-resizer {
  position: absolute;
  z-index: 4;
  top: 0;
  bottom: 0;
  width: var(--form-resizer-width);
  cursor: col-resize;
  touch-action: none;
}
.form-panel-resizer.left { left: calc(var(--form-component-width) - var(--form-resizer-width) / 2); }
.form-panel-resizer.right { right: calc(var(--form-inspector-width) - var(--form-resizer-width) / 2); }
.form-panel-resizer::after {
  content: '';
  position: absolute;
  inset: calc(50% - 18px) 4px;
  border-radius: 2px;
  background: #94a3b8;
}
.form-panel-resizer:hover,
.form-panel-resizer:focus-visible { background: #dbeafe; }
.form-panel-resizer:hover::after,
.form-panel-resizer:focus-visible::after { background: var(--blue); }
.form-panels-resizing,
.form-panels-resizing :deep(*) { cursor: col-resize !important; user-select: none; }
</style>
