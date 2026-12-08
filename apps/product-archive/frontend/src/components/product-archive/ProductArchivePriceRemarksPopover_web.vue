<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { X } from "@lucide/vue";

const props = defineProps({ item: { type: Object, required: true }, anchor: { type: Object, required: true }, controlled: Boolean, suspended: Boolean, autofocusClose: { type: Boolean, default: true } });
const emit = defineEmits(["close", "request-close"]);
const panel = ref(null);
const layout = { width: 420, viewportPadding: 12, gap: 8, maxHeightRatio: 0.7 };
const stages = [{ id: "modification", label: "价格修改" }, { id: "validation", label: "价格校验" }];
const notes = computed(() => stages.map(stage => ({ ...stage, ...props.item.remarks?.[stage.id] })));
const time = value => value ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "";
let observer;
let outsidePointer = null;
let outsideTimer;

function close(restoreFocus = true) {
  if (props.suspended) return;
  if (props.controlled) emit("request-close", restoreFocus);
  else panel.value?.hidePopover();
}
function onPointerDown(event) {
  outsidePointer = event.button === 0 && !panel.value?.contains(event.target) ? event.pointerId : null;
}
function onPointerUp(event) {
  // Let the clicked control run its navigation/save guard before dismissing.
  if (props.controlled && outsidePointer === event.pointerId && !panel.value?.contains(event.target)) outsideTimer = setTimeout(() => close(false), 0);
  outsidePointer = null;
}
function onKeyDown(event) {
  if (props.controlled && !props.suspended && event.key === "Escape" && !event.isComposing) {
    event.preventDefault(); event.stopPropagation(); close();
  }
}
function position() {
  const popup = panel.value;
  if (!popup || !props.anchor?.isConnected) { close(); return; }
  const anchor = props.anchor.getBoundingClientRect();
  const padding = layout.viewportPadding;
  const width = Math.min(layout.width, window.innerWidth - padding * 2);
  const below = window.innerHeight - anchor.bottom - layout.gap - padding;
  const above = anchor.top - layout.gap - padding;
  const maxHeight = Math.min(window.innerHeight * layout.maxHeightRatio, Math.max(above, below));
  Object.assign(popup.style, {
    width: `${width}px`, maxHeight: `${Math.max(0, maxHeight)}px`,
    left: `${Math.max(padding, Math.min(anchor.right - width, window.innerWidth - width - padding))}px`,
  });
  const height = popup.getBoundingClientRect().height;
  popup.style.top = `${Math.max(padding, below >= height ? anchor.bottom + layout.gap : anchor.top - layout.gap - height)}px`;
}
function onScroll(event) {
  if (!panel.value?.contains(event.target)) position();
}
function onToggle(event) { if (event.newState === "closed") emit("close"); }
watch(() => props.suspended, async suspended => {
  if (!props.controlled || !panel.value) return;
  if (suspended) panel.value.hidePopover();
  else { await nextTick(); panel.value?.showPopover(); position(); }
});
onMounted(() => {
  // Native popovers provide the top layer, complete outside clicks, Escape and focus restoration.
  panel.value.showPopover();
  position();
  observer = new ResizeObserver(position);
  observer.observe(panel.value);
  observer.observe(props.anchor);
  window.addEventListener("resize", position);
  window.addEventListener("scroll", onScroll, true);
  document.addEventListener("pointerdown", onPointerDown, true);
  document.addEventListener("pointerup", onPointerUp, true);
  document.addEventListener("keydown", onKeyDown, true);
});
onBeforeUnmount(() => {
  clearTimeout(outsideTimer);
  observer?.disconnect();
  window.removeEventListener("resize", position);
  window.removeEventListener("scroll", onScroll, true);
  document.removeEventListener("pointerdown", onPointerDown, true);
  document.removeEventListener("pointerup", onPointerUp, true);
  document.removeEventListener("keydown", onKeyDown, true);
});
</script>

<template>
  <Teleport to="body">
    <div ref="panel" :popover="controlled ? 'manual' : 'auto'" role="dialog" aria-label="产品交接备注" @toggle="onToggle"
      class="price-remarks-popover fixed m-0 overflow-auto rounded-lg border border-slate-200 bg-white p-0 text-slate-800 shadow-lg">
      <header class="sticky top-0 flex items-start justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3">
        <div class="min-w-0">
          <h2 class="text-sm font-semibold text-slate-900">产品交接备注</h2>
          <p class="mt-1 break-words text-xs text-slate-500">{{ item.shortName || item.name || item.model || '产品' }}<span v-if="item.kingdeeCode" class="ml-2">{{ item.kingdeeCode }}</span></p>
        </div>
        <button type="button" :autofocus="autofocusClose" aria-label="关闭备注" :disabled="suspended" @click="close()" class="shrink-0 rounded-md p-1 text-slate-500 hover:bg-slate-100 focus-visible:outline-blue-600"><X class="h-4 w-4" /></button>
      </header>
      <slot><div class="divide-y divide-slate-200 px-4">
        <section v-for="note in notes" :key="note.id" :aria-label="`${note.label}备注`" class="py-3">
          <h3 class="text-xs font-semibold text-slate-700">{{ note.label }}</h3>
          <p class="mt-2 whitespace-pre-wrap break-words text-sm leading-6" :class="note.text ? 'text-slate-800' : 'text-slate-400'">{{ note.text || '暂无备注' }}</p>
          <p v-if="note.text" class="mt-2 break-words text-xs text-slate-500">{{ note.authorName || '提交人' }}<span v-if="note.updatedAt"> · {{ time(note.updatedAt) }}</span></p>
        </section>
      </div></slot>
    </div>
  </Teleport>
</template>

<style scoped>
.price-remarks-popover { inset: auto; overflow-wrap: anywhere; }
</style>
