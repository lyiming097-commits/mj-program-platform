<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { X } from "@lucide/vue";

const props = defineProps({ maps: { type: Array, default: () => [] }, currentId: { type: String, default: "" }, otherId: { type: String, default: "" }, splitActive: Boolean, disabled: Boolean, renameState: Object });
const emit = defineEmits(["activate", "delete", "reorder", "copy", "deleted", "alongside", "left", "right", "rename", "rename-input", "rename-save", "rename-cancel"]);
const strip = ref(null), dragging = ref(""), target = ref(""), after = ref(false);
const menu = ref(null), menuRef = ref(null);
const renameInput = ref(null);
const HOLD_MS = 300, MOVE_THRESHOLD = 6, SCROLL_EDGE = 24, SCROLL_STEP = 12, MENU_MARGIN = 8;
let pointer, holdTimer, scrollFrame, suppressClickUntil = 0;

function closeMenu(restore = false) {
  const trigger = menu.value?.trigger;
  menu.value = null;
  if (restore && trigger?.isConnected) trigger.focus();
}
function stopDrag() {
  clearTimeout(holdTimer); cancelAnimationFrame(scrollFrame);
  const previous = pointer;
  pointer = null; dragging.value = ""; target.value = ""; after.value = false;
  if (previous?.button.hasPointerCapture?.(previous.pointerId)) previous.button.releasePointerCapture(previous.pointerId);
}
function locateTarget() {
  const bounds = strip.value?.getBoundingClientRect();
  target.value = "";
  if (!bounds || !pointer || pointer.y < bounds.top || pointer.y > bounds.bottom
    || pointer.x < bounds.left - SCROLL_EDGE || pointer.x > bounds.right + SCROLL_EDGE) return;
  const tabs = [...strip.value.querySelectorAll("[data-text-map-tab-id]")]
    .filter((element) => element.dataset.textMapTabId !== dragging.value);
  const hit = tabs.find((element) => {
    const rect = element.getBoundingClientRect(); return pointer.x < rect.left + rect.width / 2;
  });
  target.value = (hit || tabs.at(-1))?.dataset.textMapTabId || "";
  after.value = !hit;
}
function autoScroll() {
  if (!pointer || !dragging.value || !strip.value) return;
  const bounds = strip.value.getBoundingClientRect();
  if (pointer.y >= bounds.top && pointer.y <= bounds.bottom) {
    if (pointer.x < bounds.left + SCROLL_EDGE) strip.value.scrollLeft -= SCROLL_STEP;
    else if (pointer.x > bounds.right - SCROLL_EDGE) strip.value.scrollLeft += SCROLL_STEP;
    locateTarget();
  }
  scrollFrame = requestAnimationFrame(autoScroll);
}
function startPress(event, id) {
  if (props.disabled || event.button !== 0 || !event.isPrimary) return;
  closeMenu(); stopDrag();
  pointer = { id, pointerId: event.pointerId, button: event.currentTarget, startX: event.clientX, startY: event.clientY, x: event.clientX, y: event.clientY };
  holdTimer = setTimeout(() => {
    if (!pointer || props.disabled) return stopDrag();
    dragging.value = id;
    pointer.button.setPointerCapture?.(pointer.pointerId);
    autoScroll();
  }, HOLD_MS);
}
function pointerMove(event) {
  if (!pointer || event.pointerId !== pointer.pointerId) return;
  pointer.x = event.clientX; pointer.y = event.clientY;
  if (!dragging.value) {
    if (Math.hypot(pointer.x - pointer.startX, pointer.y - pointer.startY) > MOVE_THRESHOLD) {
      suppressClickUntil = Date.now() + 500; stopDrag();
    }
    return;
  }
  event.preventDefault(); locateTarget();
}
function pointerEnd(event) {
  if (!pointer || event.pointerId !== pointer.pointerId) return;
  const id = dragging.value;
  if (id) {
    suppressClickUntil = Date.now() + 500;
    if (event.type === "pointerup" && !props.disabled) {
      pointer.x = event.clientX; pointer.y = event.clientY; locateTarget();
      if (target.value) emit("reorder", { id, targetId: target.value, after: after.value });
    }
  }
  stopDrag();
}
function activate(event, id) {
  if (props.disabled || Date.now() < suppressClickUntil) { event.preventDefault(); return; }
  closeMenu(); emit("activate", id);
}
async function openMenu(event, row = null) {
  event.preventDefault();
  if (props.disabled || dragging.value) return;
  stopDrag();
  const rect = event.currentTarget.getBoundingClientRect();
  menu.value = { row, trigger: event.currentTarget, left: event.clientX || rect.left, top: event.clientY || rect.top };
  await nextTick();
  const bounds = menuRef.value?.getBoundingClientRect();
  if (!bounds || !menu.value) return;
  menu.value.left = Math.max(MENU_MARGIN, Math.min(menu.value.left, window.innerWidth - bounds.width - MENU_MARGIN));
  menu.value.top = Math.max(MENU_MARGIN, Math.min(menu.value.top, window.innerHeight - bounds.height - MENU_MARGIN));
  menuRef.value.querySelector("button")?.focus();
}
function menuAction(action) {
  const id = menu.value?.row?.id;
  closeMenu(true); emit(action, id);
}
function renameKey(event) {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "Enter" || event.key === "Escape") {
    event.preventDefault(); event.stopPropagation();
    emit(event.key === "Enter" ? "rename-save" : "rename-cancel", true);
  }
}
watch(() => [props.renameState?.id, props.renameState?.error], async ([id]) => {
  if (!id) return;
  await nextTick(); renameInput.value?.focus(); renameInput.value?.select();
});
function tabKey(event, row) {
  if (props.disabled) return;
  if (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10")) { void openMenu(event, row); return; }
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault(); event.stopPropagation();
  const index = props.maps.findIndex((item) => item.id === row.id);
  if (event.altKey && event.shiftKey && event.key.startsWith("Arrow")) {
    const direction = event.key === "ArrowRight" ? 1 : -1, other = props.maps[index + direction];
    if (other) emit("reorder", { id: row.id, targetId: other.id, after: direction > 0 });
    return;
  }
  const next = event.key === "Home" ? 0 : event.key === "End" ? props.maps.length - 1
    : (index + (event.key === "ArrowRight" ? 1 : -1) + props.maps.length) % props.maps.length;
  emit("activate", props.maps[next].id);
}
function menuKey(event) {
  if (["Escape", "Tab"].includes(event.key)) { event.preventDefault(); closeMenu(true); return; }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  const buttons = [...menuRef.value.querySelectorAll("button:not(:disabled)")], index = buttons.indexOf(document.activeElement);
  event.preventDefault();
  const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
    : (index + (event.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length;
  buttons[next]?.focus();
}
function escapeDrag(event) {
  if (event.key !== "Escape" || !pointer) return;
  event.preventDefault(); event.stopPropagation(); suppressClickUntil = Date.now() + 500; stopDrag();
}
function clickAway(event) { if (menu.value && !menuRef.value?.contains(event.target)) closeMenu(); }
function blur() { stopDrag(); closeMenu(); }
watch(() => props.disabled, (value) => { if (value) blur(); });
watch(() => props.currentId, async (id) => {
  await nextTick();
  const tab = document.getElementById(`text-map-tab-${id}`);
  tab?.scrollIntoView({ block: "nearest", inline: "nearest" });
});
onMounted(() => {
  window.addEventListener("pointermove", pointerMove, { passive: false });
  window.addEventListener("pointerup", pointerEnd); window.addEventListener("pointercancel", pointerEnd);
  window.addEventListener("pointerdown", clickAway); window.addEventListener("keydown", escapeDrag, true);
  window.addEventListener("blur", blur); window.addEventListener("resize", blur);
});
onBeforeUnmount(() => {
  stopDrag();
  window.removeEventListener("pointermove", pointerMove); window.removeEventListener("pointerup", pointerEnd);
  window.removeEventListener("pointercancel", pointerEnd); window.removeEventListener("pointerdown", clickAway);
  window.removeEventListener("keydown", escapeDrag, true); window.removeEventListener("blur", blur); window.removeEventListener("resize", blur);
});
</script>

<template>
  <div ref="strip" class="text-map-tabs" role="tablist" aria-label="我的文本脑图" @contextmenu.self="openMenu($event)" @scroll="closeMenu()">
    <div v-for="row in maps" :key="row.id" class="text-map-tab" role="presentation" :data-text-map-tab-id="row.id"
      :class="{ 'is-active': currentId === row.id, 'is-other-pane': otherId === row.id, 'is-dragging': dragging === row.id, 'drop-before': target === row.id && !after, 'drop-after': target === row.id && after }">
      <template v-if="renameState?.id === row.id">
        <input :ref="element => { renameInput = element; }" class="text-map-tab-rename" aria-label="修改脑图名称"
          :value="renameState.value" maxlength="200" :disabled="renameState.saving" :aria-invalid="!!renameState.error"
          :aria-describedby="renameState.error ? 'text-map-tab-rename-error' : undefined"
          @input="emit('rename-input', $event.target.value)" @keydown="renameKey" @blur="emit('rename-save', false)"
          @pointerdown.stop @contextmenu.stop />
        <span v-if="renameState.error" id="text-map-tab-rename-error" class="text-map-tab-rename-error" role="alert">{{ renameState.error }}</span>
      </template>
      <button v-else :id="`text-map-tab-${row.id}`" type="button" role="tab" :aria-selected="currentId === row.id"
        :tabindex="currentId === row.id ? 0 : -1" :title="row.title" :disabled="disabled"
        aria-haspopup="menu" :aria-expanded="menu?.row?.id === row.id"
        @pointerdown="startPress($event, row.id)" @click="activate($event, row.id)" @keydown="tabKey($event, row)"
        @contextmenu="openMenu($event, row)" @dragstart.prevent><span>{{ row.title }}</span></button>
      <button v-if="renameState?.id !== row.id" type="button" class="text-map-tab-close" :aria-label="`删除脑图 ${row.title}`" :title="`删除脑图 ${row.title}`"
        :disabled="disabled" @pointerdown.stop @click.stop="emit('delete', row.id)"><X :size="14" aria-hidden="true" /></button>
    </div>
  </div>
  <Teleport to="body">
    <div v-if="menu" ref="menuRef" class="text-map-tab-menu" role="menu" aria-label="脑图页签操作"
      :style="{ left: `${menu.left}px`, top: `${menu.top}px` }" @keydown="menuKey" @contextmenu.prevent>
      <template v-if="menu.row">
        <button v-if="!splitActive" type="button" role="menuitem" @click="menuAction('alongside')">并列打开</button>
        <template v-else>
          <button type="button" role="menuitem" @click="menuAction('left')">左侧打开</button>
          <button type="button" role="menuitem" @click="menuAction('right')">右侧打开</button>
        </template>
      </template>
      <button v-if="menu.row" type="button" role="menuitem" @click="menuAction('copy')">复制整张脑图</button>
      <button v-if="menu.row" type="button" role="menuitem" @click="menuAction('rename')">重命名</button>
      <button type="button" role="menuitem" @click="menuAction('deleted')">已删除脑图</button>
    </div>
  </Teleport>
</template>

<style scoped>
.text-map-tabs { --tab-height: 28px; --tab-max-width: 190px; --tab-close-size: 22px; --tab-radius: 4px; --tab-mark-width: 3px; display: flex; min-width: 0; align-items: center; padding: 2px; overflow-x: auto; scrollbar-width: thin; user-select: none; }
.text-map-tab-rename { width: var(--tab-max-width); min-width: 100px; height: 100%; padding: 3px 8px; border: 1px solid var(--task-primary); border-radius: var(--tab-radius); background: var(--task-surface); color: var(--task-text); font: inherit; font-size: 12px; }
.text-map-tab-rename-error { position: fixed; bottom: 40px; padding: 6px 10px; background: var(--task-surface); border: 1px solid var(--task-border); border-radius: var(--tab-radius); color: var(--task-danger, #dc2626); font-size: 12px; }
.text-map-tab { position: relative; display: inline-flex; flex: 0 0 auto; align-items: center; height: var(--tab-height); max-width: var(--tab-max-width); border: 1px solid var(--task-border); background: var(--task-surface); color: var(--task-body); }
.text-map-tab + .text-map-tab { margin-left: -1px; }
.text-map-tab:first-child { border-radius: var(--tab-radius) 0 0 var(--tab-radius); }
.text-map-tab:last-child { border-radius: 0 var(--tab-radius) var(--tab-radius) 0; }
.text-map-tab:only-child { border-radius: var(--tab-radius); }
.text-map-tab.is-active { z-index: 1; border-color: var(--task-primary); background: var(--task-primary-soft); color: var(--task-primary); }
.text-map-tab.is-other-pane:not(.is-active) { background: var(--task-primary-soft); }
.text-map-tab.is-dragging { opacity: .55; }
.text-map-tab.drop-before { box-shadow: calc(-1 * var(--tab-mark-width)) 0 var(--task-primary); }
.text-map-tab.drop-after { box-shadow: var(--tab-mark-width) 0 var(--task-primary); }
.text-map-tab > button[role="tab"] { display: flex; align-items: center; flex: 1 1 auto; min-width: 0; height: 100%; min-height: 0; border: 0; border-radius: inherit; padding: 0 8px; background: transparent; color: inherit; font: inherit; font-size: 12px; line-height: 20px; cursor: grab; touch-action: pan-y; }
.text-map-tab > button[role="tab"] span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.text-map-tab.is-dragging > button[role="tab"] { cursor: grabbing; }
.text-map-tab > button.text-map-tab-close { display: inline-flex; flex: 0 0 var(--tab-close-size); width: var(--tab-close-size); height: var(--tab-close-size); min-height: 0; align-items: center; justify-content: center; margin-right: 3px; border: 0; border-radius: var(--tab-radius); padding: 0; background: transparent; color: var(--task-muted); opacity: 1; cursor: pointer; }
.text-map-tab > button.text-map-tab-close:hover:not(:disabled) { color: var(--task-danger); background: var(--task-danger-soft); }
.text-map-tab > button:disabled { opacity: .45; cursor: default; }
.text-map-tab > button:focus-visible { outline: 2px solid var(--task-primary); outline-offset: -2px; }
.text-map-tab-menu { position: fixed; z-index: 90; min-width: 160px; padding: 5px; border: 1px solid var(--task-border); border-radius: 8px; background: var(--task-surface); box-shadow: 0 5px 20px rgb(15 23 42 / 12%); }
.text-map-tab-menu button { display: block; width: 100%; min-height: 30px; border: 0; border-radius: 4px; padding: 5px 8px; background: transparent; color: var(--task-body); font-size: 12px; text-align: left; cursor: pointer; }
.text-map-tab-menu button:hover, .text-map-tab-menu button:focus-visible { color: var(--task-primary); background: var(--task-primary-soft); }
</style>
