<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { hasSelectedText, isRowControl } from "@/utils/recordRow.js";

const props = defineProps({ label: { type: String, required: true }, minWidth: { type: String, default: "960px" } });
const host = ref(null);
let pointerId = null;
let startX = 0;
let startY = 0;
let startScroll = 0;
let dragged = false;

function startsInSelectableText(event) {
  const target = event.target?.nodeType === 3 ? event.target.parentElement : event.target;
  if (!target) return false;
  const document = target.ownerDocument;
  const caret = document.caretPositionFromPoint?.(event.clientX, event.clientY);
  const range = caret ? null : document.caretRangeFromPoint?.(event.clientX, event.clientY);
  const container = caret?.offsetNode || range?.startContainer;
  const offset = caret?.offset ?? range?.startOffset;
  const textElement = container?.nodeType === 3 ? container.parentElement : null;
  if (
    container?.nodeType !== 3
    || !container.textContent?.trim()
    || !textElement
    || getComputedStyle(textElement).userSelect === "none"
  ) return false;

  // A caret can be placed anywhere inside a table cell, including its blank
  // padding. Only hand the gesture to native selection when it began on a
  // rendered character; otherwise blank cell space remains a drag surface.
  const characterOffset = Math.min(offset ?? 0, container.textContent.length - 1);
  const character = document.createRange();
  character.setStart(container, characterOffset);
  character.setEnd(container, characterOffset + 1);
  const rect = character.getBoundingClientRect();
  return Boolean(
    rect.width
    && event.clientX >= rect.left - 2
    && event.clientX <= rect.right + 2
    && event.clientY >= rect.top - 2
    && event.clientY <= rect.bottom + 2
  );
}

function pointerDown(event) {
  dragged = false;
  if (
    event.button !== 0
    || event.detail > 1
    || event.shiftKey
    || isRowControl(event.target, host.value)
    || startsInSelectableText(event)
  ) return;
  pointerId = event.pointerId;
  startX = event.clientX;
  startY = event.clientY;
  startScroll = host.value.scrollLeft;
}

function pointerMove(event) {
  if (pointerId !== event.pointerId) return;
  const delta = event.clientX - startX;
  if (!dragged) {
    // Native text selection and vertical scrolling take precedence over dragging.
    if (hasSelectedText(host.value) || Math.abs(event.clientY - startY) > Math.abs(delta)) {
      pointerId = null;
      return;
    }
    if (Math.abs(delta) <= 5 || host.value.scrollWidth <= host.value.clientWidth) return;
    dragged = true;
    host.value.setPointerCapture?.(pointerId);
  }
  if (dragged) {
    event.preventDefault();
    host.value.scrollLeft = startScroll - delta;
    host.value.classList.add("dragging");
  }
}

function pointerUp(event) {
  if (pointerId !== event.pointerId) return;
  if (host.value.hasPointerCapture?.(pointerId)) host.value.releasePointerCapture(pointerId);
  host.value.classList.remove("dragging");
  pointerId = null;
  if (event.type === "pointercancel") dragged = false;
}

function preventDraggedClick(event) {
  if (!dragged) return;
  event.preventDefault();
  event.stopPropagation();
  dragged = false;
}

function keydown(event) {
  if (event.defaultPrevented || isRowControl(event.target, host.value)) return;
  if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault();
  host.value.scrollBy({ left: event.key === "ArrowLeft" ? -160 : 160, behavior: "smooth" });
}

onMounted(() => {
  window.addEventListener("pointerup", pointerUp);
  window.addEventListener("pointercancel", pointerUp);
});
onBeforeUnmount(() => {
  window.removeEventListener("pointerup", pointerUp);
  window.removeEventListener("pointercancel", pointerUp);
  pointerId = null;
});
</script>

<template>
  <div
    ref="host"
    class="wm-table-scroll"
    role="region"
    tabindex="0"
    :aria-label="props.label"
    @pointerdown="pointerDown"
    @pointermove="pointerMove"
    @pointerup="pointerUp"
    @pointercancel="pointerUp"
    @click.capture="preventDraggedClick"
    @keydown="keydown"
  >
    <div :style="{ minWidth: props.minWidth }" :data-warehouse-drawer-width="props.minWidth"><slot /></div>
  </div>
</template>
