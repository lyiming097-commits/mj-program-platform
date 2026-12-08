<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { ChevronDown, Settings2 } from "@lucide/vue";
import { DEFAULT_REQUIREMENT_FILTER_STAGES, DEFAULT_SOFTWARE_REQUIREMENT_FILTER_STAGES } from "./requirement-dimension-filters.js";

const props = defineProps({ settings: { type: Object, required: true }, state: { type: Object, required: true }, kind: { type: String, required: true }, active: { type: Boolean, default: true } });
const emit = defineEmits(["change", "retry"]);
const trigger = ref(null);
const panel = ref(null);
const open = ref(false);
const position = ref({});
const id = useId();
const options = computed(() => [
  { key: "pruneAfterFilter", label: "筛选后剪枝" },
  { key: "expandAfterFilter", label: "筛选后展开所有层级" },
  { key: "selectDefaultStages", label: "默认勾选常用阶段", description: (props.kind === "requirement" ? DEFAULT_REQUIREMENT_FILTER_STAGES : DEFAULT_SOFTWARE_REQUIREMENT_FILTER_STAGES).join("、") },
]);

function reposition() {
  if (!open.value || !trigger.value || !panel.value) return;
  const rect = trigger.value.getBoundingClientRect();
  const bounds = panel.value.getBoundingClientRect();
  position.value = {
    left: `${Math.max(8, Math.min(rect.right - bounds.width, innerWidth - bounds.width - 8))}px`,
    top: `${Math.max(8, Math.min(rect.bottom + 6, innerHeight - bounds.height - 8))}px`,
  };
}
function close(restoreFocus = true) {
  if (!open.value) return;
  open.value = false;
  if (restoreFocus && trigger.value?.isConnected) trigger.value.focus({ preventScroll: true });
}
async function toggle() {
  if (open.value) { close(); return; }
  open.value = true;
  await nextTick();
  reposition();
  panel.value?.querySelector("input")?.focus({ preventScroll: true });
}
function outside(event) {
  if (!panel.value?.contains(event.target) && !trigger.value?.contains(event.target)) close(false);
}
function keydown(event) {
  if (open.value && event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
  }
}
function navigation() { close(false); }
watch(open, (visible) => {
  const method = visible ? "addEventListener" : "removeEventListener";
  document[method]("pointerdown", outside, true);
  document[method]("focusin", outside, true);
  window[method]("keydown", keydown, true);
  window[method]("scroll", reposition, true);
  window[method]("resize", reposition);
  window[method]("popstate", navigation);
}, { flush: "sync" });
watch(() => props.active, (active) => { if (!active) close(false); });
onBeforeUnmount(() => close(false));
</script>

<template>
  <div class="requirement-tree-settings">
    <button ref="trigger" type="button" class="tree-settings-trigger" aria-label="更多设置" aria-haspopup="dialog" :aria-expanded="open" :aria-controls="id"
      :data-ai-action="`${kind}.tree-settings.open`" @click="toggle">
      <Settings2 :size="15" aria-hidden="true" />更多设置<span v-if="state.error" class="tree-settings-error-dot" aria-label="用户设置未同步">!</span><ChevronDown :size="14" aria-hidden="true" />
    </button>
    <Teleport to="body">
      <div v-if="open" :id="id" ref="panel" class="requirement-tree-settings-panel" role="dialog" aria-label="需求目录更多设置" :style="position">
        <label v-for="option in options" :key="option.key" class="tree-settings-option" :title="option.description">
          <input type="checkbox" :checked="settings[option.key]" :disabled="!state.loaded" :data-ai-action="`${kind}.tree-settings.${option.key}`"
            @change="emit('change', { ...settings, [option.key]: $event.target.checked })" />
          <span>{{ option.label }}</span>
        </label>
        <span v-if="state.loading" class="tree-settings-status" role="status">正在加载用户设置…</span>
        <span v-else-if="state.saving" class="tree-settings-status" role="status">正在保存…</span>
        <div v-if="state.error" class="tree-settings-error" role="alert">{{ state.error }}<button type="button" :data-ai-action="`${kind}.tree-settings.retry`" @click="emit('retry')">重试</button></div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.requirement-tree-settings { justify-self: end; }
.tree-settings-trigger { display: inline-flex; min-height: 34px; align-items: center; justify-content: center; gap: 6px; border: 1px solid #d8e0ea; border-radius: 6px; background: #fff; padding: 0 10px; color: #475569; font: inherit; font-size: 12px; cursor: pointer; }
.tree-settings-trigger:hover, .tree-settings-trigger[aria-expanded="true"] { border-color: #93c5fd; background: #eff6ff; color: #2563eb; }
.tree-settings-trigger:focus-visible, .tree-settings-option input:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.requirement-tree-settings-panel { position: fixed; z-index: var(--dev-management-layer-page-popover, 80); display: grid; max-width: calc(100vw - 16px); gap: 2px; border: 1px solid #d8e0ea; border-radius: 8px; background: #fff; padding: 6px; color: #334155; box-shadow: 0 8px 24px rgb(15 23 42 / 14%); font-family: var(--pd-title-font-family, inherit); font-size: 12px; }
.tree-settings-option { display: flex; min-height: 34px; align-items: center; gap: 8px; border-radius: 4px; padding: 4px 10px; cursor: pointer; }
.tree-settings-option:hover { background: #eff6ff; }
.tree-settings-option input { width: 15px; height: 15px; margin: 0; accent-color: #2563eb; }
.tree-settings-status, .tree-settings-error { max-width: 240px; padding: 4px 10px; font-size: 12px; line-height: 18px; }
.tree-settings-status { color: #64748b; }
.tree-settings-error, .tree-settings-error-dot { color: #b91c1c; }
.tree-settings-error button { margin-left: 8px; border: 1px solid #d8e0ea; border-radius: 4px; background: #fff; padding: 2px 6px; color: #2563eb; cursor: pointer; }
</style>
