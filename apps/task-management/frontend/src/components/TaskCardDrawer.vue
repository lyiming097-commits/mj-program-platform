<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { taskCardDrawerActions, taskCardViewerKey } from "@/taskNodePresentation";
import { raiseTaskTooltips } from "@/taskTooltipLayer";
import TaskCardActionButton from "./TaskCardActionButton.vue";

const props = defineProps({
  node: { type: Object, required: true },
  anchor: { default: null },
  floating: Boolean,
  selected: Boolean,
  dragging: Boolean,
  suppressed: Boolean,
  busy: Boolean,
});
const emit = defineEmits(["action"]);
const HOVER_CLOSE_DELAY_MS = 200;
const panel = ref(null), drawer = ref(null), hovered = ref(false), focused = ref(false), visible = ref(false), expanded = ref(false);
const dateFocused = ref(false);
const overlayBlocked = ref(false);
const position = ref({});
const cardViewer = inject(taskCardViewerKey, null);
const actions = computed(() => taskCardDrawerActions(props.node, cardViewer?.value));
const wantsOpen = computed(() => !props.dragging && !props.suppressed
  && (hovered.value || focused.value || dateFocused.value));
const open = computed(() => wantsOpen.value && !overlayBlocked.value);
function requestAction({ action, trigger: button }) {
  // Both shell variants yield to dialogs. Restore focus to the stable card
  // instead of an action that will be hidden when the dialog closes.
  const trigger = props.anchor || button;
  trigger?.focus?.({ preventScroll: true });
  emit("action", { action, trigger });
}
let closeTimer = null, hideTimer = null, frame = null, observer = null, cleanupAnchor = null;
let positionTracker = null, anchorBounds = null;
let overlayObserver = null, overlayVisibilityObserver = null, geometryObserver = null;
const overlaySelector = '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"], dialog, [role="menu"], .task-inline-assignee-menu';
function hidePopover() {
  document.removeEventListener('pointerover', yieldToOtherCard, true);
  if (panel.value?.hasAttribute('popover') && panel.value.matches(':popover-open')) panel.value.hidePopover();
  expanded.value = false;
}
function yieldToOtherCard(event) {
  if (!matchMedia('(hover: hover) and (pointer: fine)').matches || !(event.target instanceof Element)) return;
  const card = event.target.closest('.mind-node-task-composite, .task-board-card');
  if (!card || card === props.anchor || props.anchor?.contains(card)) return;
  // The transparent upper part of a native popover cannot lift the actual
  // card above an older drawer. Yield immediately on another task's body,
  // including tasks without actions, instead of stacking two floating rows.
  clearTimeout(closeTimer); clearTimeout(hideTimer);
  hovered.value = false; focused.value = false; dateFocused.value = false;
  visible.value = false;
  hidePopover();
}
// Native popovers escape scroll clipping, but must yield to application
// dialogs, context menus and field editors. Hints stay above the open drawer.
// Observe only while a drawer is requested, never once per idle card.
function checkOverlay() {
  overlayBlocked.value = [...document.querySelectorAll(overlaySelector)]
    .some(overlay => overlay.getClientRects().length && getComputedStyle(overlay).visibility === 'visible'
      && !overlay.contains(props.anchor));
}
function observeOverlayVisibility() {
  overlayVisibilityObserver?.disconnect();
  overlayVisibilityObserver = new MutationObserver(checkOverlay);
  // Observe only overlays and their visibility ancestors, not every style
  // change made by every card/pan/zoom in the document.
  const targets = new Set();
  for (const overlay of document.querySelectorAll(overlaySelector)) {
    for (let element = overlay; element; element = element.parentElement) targets.add(element);
  }
  for (const element of targets) overlayVisibilityObserver.observe(element, {
    attributes: true, attributeFilter: ['hidden', 'open', 'class', 'style', 'role', 'aria-modal'],
  });
  checkOverlay();
}
watch(() => [wantsOpen.value, props.anchor], ([value]) => {
  overlayObserver?.disconnect(); overlayObserver = null;
  overlayVisibilityObserver?.disconnect(); overlayVisibilityObserver = null;
  if (!value) { overlayBlocked.value = false; return; }
  observeOverlayVisibility();
  overlayObserver = new MutationObserver(observeOverlayVisibility);
  overlayObserver.observe(document.body, { childList: true, subtree: true });
}, { immediate: true });

function updatePosition() {
  frame = null;
  if (!open.value) return;
  const anchor = props.anchor, element = panel.value;
  if (!anchor?.isConnected || !element) { hidePopover(); return; }
  const box = anchor.getBoundingClientRect(), style = getComputedStyle(anchor);
  anchorBounds = box;
  if (!box.width || !box.height || style.visibility !== 'visible') { hidePopover(); return; }
  if (props.floating && !element.matches(':popover-open')) {
    element.showPopover?.();
    raiseTaskTooltips();
  }
  // Keep fractional CSS dimensions: offsetWidth/Height round before canvas
  // scaling and would introduce a visible seam at non-integer zoom levels.
  const width = parseFloat(style.width) || anchor.offsetWidth;
  const height = parseFloat(style.height) || anchor.offsetHeight;
  const sx = box.width / width || 1, sy = box.height / height || 1;
  const content = anchor.querySelector(':scope > .mind-node-content') || anchor;
  position.value = {
    ...(props.floating ? { left: `${box.left}px`, top: `${box.bottom}px`, width: `${width}px`,
      transform: `scale(${sx}, ${sy})` } : {}),
    '--card-body-height': `${height}px`,
    '--card-body-bottom-inset': `${(parseFloat(getComputedStyle(content).paddingBottom) || 0)
      + (parseFloat(style.borderBottomWidth) || 0)}px`,
    '--card-drawer-height': `${parseFloat(getComputedStyle(drawer.value).height) || 0}px`,
    '--card-shell-radius': style.borderTopLeftRadius,
    '--mind-task-surface': style.backgroundColor,
    '--drawer-border': style.getPropertyValue('--task-card-outline-color').trim() || style.borderLeftColor,
  };
  let inView = box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;
  for (let parent = anchor.parentElement; inView && parent; parent = parent.parentElement) {
    const parentStyle = getComputedStyle(parent);
    if (!/(auto|scroll|hidden|clip)/.test(`${parentStyle.overflowX} ${parentStyle.overflowY}`)) continue;
    const bounds = parent.getBoundingClientRect();
    if (/(auto|scroll|hidden|clip)/.test(parentStyle.overflowY))
      inView = box.bottom > bounds.top && box.bottom < bounds.bottom + 1;
    if (/(auto|scroll|hidden|clip)/.test(parentStyle.overflowX))
      inView &&= box.left >= bounds.left - 1 && box.right <= bounds.right + 1;
  }
  if (!inView) { hidePopover(); return; }
  if (!expanded.value) document.addEventListener('pointerover', yieldToOtherCard, true);
  expanded.value = true;
}
function schedulePosition() {
  if (!open.value) return;
  if (frame === null) frame = requestAnimationFrame(updatePosition);
}
function stopPositionTracking() {
  if (positionTracker !== null) cancelAnimationFrame(positionTracker);
  positionTracker = null;
  anchorBounds = null;
}
function trackPosition() {
  positionTracker = null;
  if (!open.value || !props.floating) return;
  // A preceding card can grow or disappear without resizing this anchor or
  // any fixed-height scroll container. Track only the active floating card's
  // rectangle; perform full measurements/DOM updates only when it moves.
  const bounds = props.anchor?.getBoundingClientRect();
  if (bounds && (!anchorBounds || ['x', 'y', 'width', 'height'].some(key => bounds[key] !== anchorBounds[key]))) {
    schedulePosition();
  }
  positionTracker = requestAnimationFrame(trackPosition);
}
function enter() { clearTimeout(closeTimer); hovered.value = true; }
function leave(event) {
  clearTimeout(closeTimer);
  // The drawer is part of the same hover region. Returning to its ancestor
  // card does not emit another pointerenter on that card.
  const target = event.relatedTarget;
  if (target instanceof Node && (props.anchor?.contains(target) || panel.value?.contains(target))) return;
  const delay = matchMedia('(hover: hover) and (pointer: fine)').matches
    ? HOVER_CLOSE_DELAY_MS : (props.floating ? 80 : 0);
  if (delay) closeTimer = setTimeout(() => { hovered.value = false; }, delay);
  else hovered.value = false;
}
function focusChanged() {
  nextTick(() => {
    const active = document.activeElement;
    focused.value = Boolean(panel.value?.contains(active) && active?.matches(':focus-visible'));
    // Moving into a browser-native calendar leaves the card's hover region.
    // Hold an already open drawer until date focus ends, without making ordinary
    // card selection or keyboard focus another way to open it.
    dateFocused.value = Boolean(props.anchor?.contains(active)
      && active?.matches('input.mind-node-native-date-input[type="date"]')
      && (dateFocused.value || hovered.value || expanded.value));
  });
}
function detach() {
  stopPositionTracking();
  cleanupAnchor?.(); cleanupAnchor = null;
  observer?.disconnect(); observer = null;
  clearTimeout(closeTimer);
  hovered.value = false; focused.value = false; dateFocused.value = false;
  hidePopover();
}
watch(() => [props.anchor, props.floating], ([anchor]) => {
  detach();
  if (!anchor) return;
  const listeners = { pointerenter: enter, pointerleave: leave, focusin: focusChanged, focusout: focusChanged };
  for (const [name, callback] of Object.entries(listeners)) anchor.addEventListener(name, callback);
  cleanupAnchor = () => { for (const [name, callback] of Object.entries(listeners)) anchor.removeEventListener(name, callback); };
  if (open.value) schedulePosition();
}, { flush: "post", immediate: true });
watch(() => [open.value, props.anchor, props.floating], async ([value], _old, onCleanup) => {
  let current = true;
  onCleanup(() => { current = false; });
  clearTimeout(hideTimer);
  stopPositionTracking();
  observer?.disconnect(); observer = null;
  geometryObserver?.disconnect(); geometryObserver = null;
  window.removeEventListener('scroll', schedulePosition, true);
  window.removeEventListener('resize', schedulePosition);
  window.removeEventListener('wheel', schedulePosition, true);
  if (value) {
    await nextTick();
    if (!current || !open.value) return;
    updatePosition();
    // Render the measured, closed shell before extending it. Both the frame
    // and its buttons then animate from the same committed geometry.
    await nextTick();
    if (!current || !open.value) return;
    panel.value?.getBoundingClientRect();
    visible.value = true;
    if (props.floating) positionTracker = requestAnimationFrame(trackPosition);
    window.addEventListener('scroll', schedulePosition, true);
    window.addEventListener('resize', schedulePosition);
    window.addEventListener('wheel', schedulePosition, { capture: true, passive: true });
    observer = new ResizeObserver(schedulePosition);
    if (props.anchor) observer.observe(props.anchor);
    if (drawer.value) observer.observe(drawer.value);
    // Also follow toolbar zoom, panning and layout changes that do not emit a
    // wheel/scroll event. Only active drawers observe their own ancestor chain.
    geometryObserver = new MutationObserver(schedulePosition);
    for (let element = props.anchor; element; element = element.parentElement) {
      geometryObserver.observe(element, { attributes: true, attributeFilter: ['style', 'class'] });
    }
  } else {
    visible.value = false;
    if (overlayBlocked.value || props.dragging || props.suppressed || matchMedia('(prefers-reduced-motion: reduce)').matches) hidePopover();
    else hideTimer = setTimeout(hidePopover, 220);
  }
}, { immediate: true });
watch(() => props.selected, () => { if (open.value) schedulePosition(); });
onBeforeUnmount(() => {
  detach(); clearTimeout(closeTimer); clearTimeout(hideTimer);
  overlayObserver?.disconnect();
  overlayVisibilityObserver?.disconnect();
  geometryObserver?.disconnect();
  if (frame !== null) cancelAnimationFrame(frame);
  window.removeEventListener('scroll', schedulePosition, true);
  window.removeEventListener('resize', schedulePosition);
  window.removeEventListener('wheel', schedulePosition, true);
});
</script>

<template>
  <div ref="panel" class="mind-task-acceptance-popover" :class="{ 'is-floating': floating, 'is-open': visible, 'is-expanded': expanded, 'is-suppressed': suppressed }"
    :popover="floating ? 'manual' : undefined" :style="position" data-no-drag
    @pointerenter="enter" @pointerleave="leave"
    @focusin="focusChanged" @focusout="focusChanged"
    @pointerdown.stop @click.stop @dblclick.stop @keydown.stop @keyup.stop @contextmenu.stop.prevent>
    <div class="mind-task-card-surface" aria-hidden="true" />
    <div class="mind-task-card-action-viewport">
    <div ref="drawer" class="mind-task-acceptance-drawer">
      <div v-if="actions.length" class="mind-task-card-actions" role="group" aria-label="任务操作">
        <TaskCardActionButton v-for="item in actions" :key="item.action" :item="item" :node="node"
          :disabled="busy || dragging || suppressed" @action="requestAction" />
      </div>
    </div>
    </div>
  </div>
</template>

<style scoped>
.mind-task-acceptance-popover {
  --drawer-duration: 220ms;
  --drawer-easing: cubic-bezier(0.16, 1, 0.3, 1);
  --drawer-row-gap: 4px;
  --card-drawer-overlap: 0px;
  position: absolute; box-sizing: border-box; z-index: auto;
  top: calc(100% + 1px); left: -1px; width: calc(100% + 2px);
  margin: 0; padding: 0; border: 0; border-color: inherit; background: transparent; color: inherit;
  visibility: hidden; pointer-events: none;
}
.mind-task-card-surface {
  position: absolute; z-index: -1; top: calc(-1 * var(--card-body-height)); left: 0; width: 100%;
  height: var(--card-body-height); box-sizing: border-box;
  border: 1px solid var(--drawer-border); border-radius: var(--card-shell-radius, 7px);
  background: var(--mind-task-surface);
  box-shadow: inset 0 0 0 var(--task-card-border-inset, 0px) var(--drawer-border), var(--task-card-outline-shadow, 0 0 transparent);
  outline: var(--task-card-focus-outline, none); outline-offset: var(--task-card-focus-offset, 0px);
  pointer-events: none;
  transition: height var(--drawer-duration) var(--drawer-easing);
}
.is-open > .mind-task-card-surface { height: calc(var(--card-body-height) + var(--card-drawer-height) - var(--card-drawer-overlap)); }
/* Reuse the body's empty bottom inset so two separate paddings do not stack.
   Only the surface sits behind the content; buttons can receive clicks across
   the old body boundary while the measured card itself remains unchanged. */
.mind-task-card-action-viewport {
  position: relative; z-index: 1; top: calc(-1 * var(--card-drawer-overlap));
  margin-bottom: calc(-1 * var(--card-drawer-overlap)); clip-path: inset(0);
}
.is-floating .mind-task-card-surface {
  /* The native top layer paints the ONE outer frame. Its upper interior stays
     transparent so the real card content remains visible and interactive.
     The fill overlaps the body's empty bottom padding, never two clipped edges. */
  background: linear-gradient(to bottom, transparent calc(var(--card-body-height) - max(2px, var(--card-drawer-overlap))),
    var(--mind-task-surface) calc(var(--card-body-height) - max(2px, var(--card-drawer-overlap))));
}
.mind-task-acceptance-drawer {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 4px 8px;
  padding: var(--drawer-row-gap) 9px 5px;
  transform: translateY(-100%); transition: transform var(--drawer-duration) var(--drawer-easing);
}
.mind-task-card-actions { display: flex; flex: 0 1 auto; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 4px; margin-left: auto; max-width: 100%; }
.mind-task-acceptance-popover.is-expanded { visibility: visible; }
.is-open > .mind-task-card-action-viewport { pointer-events: auto; }
/* Pool and board ancestors also use is-open. Only this drawer's own state
   may reveal its buttons, or the transform starts open and cannot animate. */
.mind-task-acceptance-popover.is-open > .mind-task-card-action-viewport > .mind-task-acceptance-drawer { transform: translateY(0); }
:global(.mind-node-position.is-drag-source .mind-node-task-composite > .mind-task-acceptance-popover) { visibility: hidden; pointer-events: none; transition: none; }
.mind-task-acceptance-popover.is-suppressed { visibility: hidden !important; pointer-events: none !important; transition: none !important; }
.mind-task-acceptance-popover.is-floating { position: fixed; z-index: auto; top: auto; left: auto; transform-origin: top left; overflow: visible; border-color: var(--drawer-border); }
@media (hover: hover) and (pointer: fine) {
  /* Short floating cards need a gentler start; the full-size drawer curve
     covers over 80% of their travel in its first quarter and looks like a flash. */
  .mind-task-acceptance-popover.is-floating { --drawer-easing: cubic-bezier(0.2, 0, 0.2, 1); }
}
.is-floating::backdrop { display: none; }
@media (hover: hover) and (pointer: fine) {
  .mind-task-acceptance-popover { --card-drawer-overlap: var(--card-body-bottom-inset, 0px); }
}
@media (prefers-reduced-motion: reduce) { .mind-task-card-surface, .mind-task-acceptance-drawer { transition: none; } }
</style>

<style>
/* The shell spans the whole card plus its action area. Only its height
   changes; the original card continues to determine the tree layout.
   Processing hides this shell, so the original card must paint its own frame. */
:is(.mind-node-task-composite, .task-board-card):has(> .mind-task-acceptance-popover:not(.is-floating)) {
  isolation: isolate;
}
:is(.mind-node-task-composite, .task-board-card):is(
  :has(> .mind-task-acceptance-popover.is-expanded:not(.is-floating):not(.is-suppressed)),
  :has(> .mind-task-acceptance-popover.is-expanded:popover-open:not(.is-suppressed))
):not(.is-drag-source):not([data-task-process-active]) {
  border-color: transparent !important;
  border-bottom-left-radius: 0 !important;
  border-bottom-right-radius: 0 !important;
  box-shadow: none !important;
  outline: none !important;
  transition: none;
}
</style>
