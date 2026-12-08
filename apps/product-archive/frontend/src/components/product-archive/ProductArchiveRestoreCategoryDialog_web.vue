<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { Loader2, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { vFloatingLayer } from "./floatingLayerDirective";

const props = defineProps({
  state: { type: Object, required: true },
  levels: { type: Array, required: true },
  layerBinding: { type: Object, required: true },
  busy: Boolean,
  canSubmit: Boolean,
  suspended: Boolean,
});
const emit = defineEmits(["close", "change", "reload", "submit"]);
const panel = ref(null);
const closeButton = ref(null);
let previousFocus = null;

function close() {
  if (!props.busy && !props.suspended) emit("close");
}

function ownsTopDialog() {
  const layer = element => {
    let value = 0;
    for (let node = element; node; node = node.parentElement) value = Math.max(value, Number.parseInt(getComputedStyle(node).zIndex, 10) || 0);
    return value;
  };
  const top = [...document.querySelectorAll('[aria-modal="true"]')]
    .filter(element => element.getClientRects().length && !element.closest('[aria-hidden="true"]'))
    .sort((left, right) => layer(left) - layer(right)).at(-1);
  return !top || top === panel.value || top.contains(panel.value);
}

function handleKeydown(event) {
  if (props.suspended || !panel.value || !ownsTopDialog()) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const controls = [...panel.value.querySelectorAll("button:not(:disabled), select:not(:disabled), input:not(:disabled)")];
  const first = controls[0], last = controls.at(-1), active = document.activeElement;
  if (!first) { event.preventDefault(); panel.value.focus(); }
  else if (!panel.value.contains(active) || (event.shiftKey ? active === first : active === last)) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  }
}

onMounted(async () => {
  previousFocus = document.activeElement;
  window.addEventListener("keydown", handleKeydown, true);
  await nextTick();
  (closeButton.value?.disabled ? panel.value : closeButton.value)?.focus();
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown, true);
  const target = previousFocus;
  nextTick(() => {
    if (target?.isConnected && !target.closest("[inert]")) target.focus();
  });
});
</script>

<template>
  <Teleport to="body">
    <div
      v-floating-layer="layerBinding"
      v-backdrop-dismiss="close"
      class="fixed inset-0 flex items-center justify-center bg-slate-950/35 p-4"
      :inert="suspended ? true : undefined"
      :aria-hidden="suspended ? 'true' : undefined"
    >
      <section
        ref="panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="restore-product-category-title"
        aria-describedby="restore-product-category-description"
        :aria-busy="busy"
        tabindex="-1"
        class="flex max-h-[90vh] w-full max-w-[560px] flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-xl outline-none"
      >
        <header class="flex items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <h2 id="restore-product-category-title" class="text-base font-bold text-slate-900">选择恢复分类</h2>
          <button ref="closeButton" type="button" aria-label="关闭恢复分类" class="rounded-md p-1.5 text-slate-400 hover:bg-slate-100 disabled:opacity-40" :disabled="busy" @click="close"><X class="h-4 w-4" /></button>
        </header>
        <form id="restore-product-category-form" class="min-h-0 space-y-4 overflow-auto px-5 py-4" @submit.prevent="emit('submit')">
          <p id="restore-product-category-description" class="text-sm leading-6 text-slate-500">「{{ state.item?.shortName || state.item?.name || '当前产品' }}」的原分类已调整，请选择恢复后的分类。产品域保持不变，下级分类可留空。</p>
          <label class="block space-y-1.5 text-xs font-semibold text-slate-600">
            <span>产品域</span>
            <input :value="state.path.productDomain" aria-label="产品域" readonly class="h-9 w-full rounded-md border border-slate-200 bg-slate-50 px-3 text-sm text-slate-500 outline-none" />
          </label>
          <div v-if="state.loading" role="status" class="flex items-center gap-2 py-4 text-sm text-slate-500"><Loader2 class="h-4 w-4 animate-spin" />正在加载可选分类</div>
          <div v-else class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label v-for="level in levels" :key="level.key" class="block space-y-1.5 text-xs font-semibold text-slate-600">
              <span>{{ level.label }}</span>
              <select
                :value="state.path[level.key]"
                :aria-label="level.label"
                :disabled="busy || level.disabled"
                class="h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50 disabled:text-slate-400"
                @change="emit('change', level.key, $event.target.value)"
              >
                <option value="">不选择</option>
                <option v-for="row in level.options" :key="row.id" :value="row.name">{{ row.name }}</option>
              </select>
            </label>
          </div>
          <p v-if="state.error" role="alert" class="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-6 text-red-700">{{ state.error }}</p>
        </form>
        <footer class="flex items-center justify-between gap-3 border-t border-slate-200 px-5 py-3">
          <button type="button" class="text-xs font-semibold text-blue-600 hover:text-blue-700 disabled:opacity-40" :disabled="busy" @click="emit('reload')">重新加载分类</button>
          <div class="flex gap-2">
            <button type="button" class="h-8 rounded-md border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-40" :disabled="busy" @click="close">取消</button>
            <button type="submit" form="restore-product-category-form" class="h-8 rounded-md bg-blue-600 px-4 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="busy || !canSubmit">{{ state.saving ? '恢复中...' : '确认恢复' }}</button>
          </div>
        </footer>
      </section>
    </div>
  </Teleport>
</template>
