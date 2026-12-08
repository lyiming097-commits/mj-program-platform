<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { ChevronDown, Printer } from "lucide-vue-next";
import { EXPENSE_PRINT_OPTIONS } from "@/utils/expensePrint";

const props = defineProps({ disabled: Boolean, busy: Boolean });
const emit = defineEmits(["print"]);
const id = useId();
const trigger = ref(null), menu = ref(null), open = ref(false);
const metrics = { edge: 12, gap: 6 };
let openingIndex = 0;

function position() {
  if (!menu.value?.matches(":popover-open") || !trigger.value) return;
  const anchor = trigger.value.getBoundingClientRect();
  const { edge, gap } = metrics, width = menu.value.offsetWidth, height = menu.value.offsetHeight;
  const top = anchor.bottom + gap + height <= window.innerHeight - edge
    ? anchor.bottom + gap : anchor.top - gap - height;
  menu.value.style.left = `${Math.max(edge, Math.min(anchor.right - width, window.innerWidth - width - edge))}px`;
  menu.value.style.top = `${Math.max(edge, Math.min(top, window.innerHeight - height - edge))}px`;
}

function cleanup() {
  window.removeEventListener("scroll", position, true);
  window.removeEventListener("resize", position);
}

function focusItem(index) {
  const items = menu.value?.querySelectorAll('[role="menuitem"]');
  items?.[(index + items.length) % items.length]?.focus({ preventScroll: true });
}

async function beforeToggle(event) {
  open.value = event.newState === "open";
  cleanup();
  if (open.value) {
    window.addEventListener("scroll", position, true);
    window.addEventListener("resize", position);
    await nextTick();
    position();
    focusItem(openingIndex);
    openingIndex = 0;
  }
}

function close(restoreFocus = false) {
  menu.value?.hidePopover();
  if (restoreFocus) trigger.value?.focus({ preventScroll: true });
}

function triggerKeydown(event) {
  if (["ArrowDown", "ArrowUp"].includes(event.key)) {
    event.preventDefault(); event.stopPropagation();
    openingIndex = event.key === "ArrowUp" ? EXPENSE_PRINT_OPTIONS.length - 1 : 0;
    menu.value?.showPopover();
  } else if (event.key === "Escape" && open.value) {
    event.preventDefault(); event.stopPropagation(); close(true);
  }
}

function menuKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault(); event.stopPropagation(); close(true);
  } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
    event.preventDefault(); event.stopPropagation();
    const items = [...menu.value.querySelectorAll('[role="menuitem"]')];
    const index = items.indexOf(document.activeElement);
    focusItem(event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : index + (event.key === "ArrowUp" ? -1 : 1));
  }
}

function focusOut(event) {
  if (event.relatedTarget && !menu.value?.contains(event.relatedTarget) && event.relatedTarget !== trigger.value) close();
}

function select(scope) {
  if (props.disabled || props.busy) return;
  close(true);
  emit("print", scope);
}

watch(() => props.disabled || props.busy, disabled => { if (disabled) close(); });
onBeforeUnmount(() => { close(); cleanup(); });
</script>

<template>
  <span class="inline-flex shrink-0" @click.stop>
    <button ref="trigger" type="button" class="expense-button-secondary expense-detail-header-action" aria-label="打印 / PDF" title="打印 / PDF"
      :disabled="disabled || busy" :aria-busy="busy" aria-haspopup="menu" :aria-expanded="open" :aria-controls="id" :popovertarget="id" @keydown="triggerKeydown">
      <Printer class="h-4 w-4" aria-hidden="true" /><span class="inline-flex items-center gap-1">{{ busy ? "准备打印…" : "打印 / PDF" }}<ChevronDown class="h-3.5 w-3.5" aria-hidden="true" /></span>
    </button>
    <div :id="id" ref="menu" popover="auto" role="menu" aria-label="选择打印范围"
      class="expense-print-menu fixed m-0 rounded-lg border border-slate-200 bg-white p-1 shadow-lg"
      @beforetoggle="beforeToggle" @toggle="position" @keydown="menuKeydown" @focusout="focusOut">
      <button v-for="option in EXPENSE_PRINT_OPTIONS" :key="option.value" type="button" role="menuitem" tabindex="-1" :disabled="disabled || busy"
        class="block w-full rounded-md px-3 py-2 text-left text-xs text-slate-700 hover:bg-blue-50 hover:text-blue-700 focus-visible:bg-blue-50 focus-visible:outline-2 focus-visible:outline-blue-600"
        :aria-label="option.label" @click="select(option.value)">
        <strong class="block font-semibold">{{ option.label }}</strong><small class="mt-1 block text-slate-500">{{ option.description }}</small>
      </button>
    </div>
  </span>
</template>

<style scoped>
.expense-print-menu { width: max-content; max-width: calc(100vw - 24px); max-height: calc(100vh - 24px); overflow: auto; }
</style>
