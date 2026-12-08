<script setup>
import { ref } from "vue";
import { X } from "@lucide/vue";
import { normalizeTaskLabels } from "@/taskLabels";

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  pending: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  readonly: { type: Boolean, default: false },
});
const emit = defineEmits(["update:modelValue", "update:pending"]);
const input = ref(null);
let composing = false;
function add() {
  if (props.disabled || props.readonly || composing || !props.pending.trim()) return;
  emit("update:modelValue", normalizeTaskLabels([...props.modelValue, props.pending]));
  emit("update:pending", "");
}
function enter(event) {
  if (event.isComposing || composing || event.keyCode === 229) return;
  event.preventDefault();
  add();
}
function remove(label) {
  if (props.disabled || props.readonly) return;
  emit("update:modelValue", props.modelValue.filter((value) => value !== label));
  input.value?.focus();
}
function focusInput(event) {
  if (props.disabled || props.readonly || event.target.closest("button, input")) return;
  input.value?.focus();
}
</script>

<template>
  <div class="task-labels-control" :class="{ 'is-readonly': readonly, 'is-disabled': disabled }" data-ai-field="task.labels" @click="focusInput">
    <div v-if="modelValue.length" class="task-labels-values" role="list" aria-label="任务标签">
      <span v-for="label in modelValue" :key="label" class="task-labels-chip" role="listitem">
        <span>{{ label }}</span>
        <button v-if="!readonly" type="button" :disabled="disabled" :aria-label="`移除标签：${label}`" @click="remove(label)"><X :size="12" /></button>
      </span>
    </div>
    <span v-else-if="readonly" class="task-labels-empty">未设置</span>
    <div v-if="!readonly" class="task-labels-entry">
      <input ref="input" type="text" aria-label="添加任务标签" :value="pending" :disabled="disabled"
        autocomplete="off" placeholder="输入标签，回车添加"
        @input="emit('update:pending', $event.target.value)"
        @compositionstart="composing = true" @compositionend="composing = false"
        @keydown.enter.stop="enter" @blur="add" />
      <button type="button" class="mvp-quiet-button" :disabled="disabled || !pending.trim()" @click="add">添加</button>
    </div>
  </div>
</template>

<style scoped>
.task-labels-control { --label-gap: 6px; --label-radius: 6px; --label-font: 12px; display: flex; flex-direction: column; gap: var(--label-gap); width: 100%; min-width: 0; }
.task-labels-values { display: flex; flex-wrap: wrap; gap: var(--label-gap); }
.task-labels-chip { display: inline-flex; align-items: center; gap: var(--label-gap); max-width: 100%; border: 1px solid var(--task-border); border-radius: var(--label-radius); padding: 3px var(--label-gap); background: var(--task-primary-soft); color: var(--task-primary); font-size: var(--label-font); }
.task-labels-chip > span { min-width: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.task-labels-chip button { display: inline-flex; flex: none; padding: 2px; border: 0; background: transparent; color: inherit; cursor: pointer; }
.task-labels-chip button:disabled { cursor: default; opacity: .5; }
.task-labels-entry { display: flex; align-items: center; gap: var(--label-gap); min-width: 0; }
.task-labels-entry input { flex: 1; min-width: 0; width: 100%; border: 1px solid var(--task-input-border); border-radius: var(--label-radius); padding: 6px 8px; font-size: var(--label-font); background: var(--task-surface); color: var(--task-text); }
.task-labels-entry input:focus { outline: 2px solid var(--task-primary-soft); border-color: var(--task-primary); }
.task-labels-entry input:disabled { background: var(--task-surface-soft); }
.task-labels-empty { color: var(--task-muted); font-size: var(--label-font); }

@media (min-width: 768px) {
  .task-labels-control:not(.is-readonly) {
    --label-control-radius: 8px;
    --label-control-min-height: 34px;
    --label-input-min-width: 128px;
    --label-input-height: 24px;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    min-height: var(--label-control-min-height);
    border: 1px solid var(--task-input-border);
    border-radius: var(--label-control-radius);
    padding: 4px 8px;
    background: var(--task-surface);
    cursor: text;
  }
  .task-labels-control:not(.is-readonly) .task-labels-values,
  .task-labels-control:not(.is-readonly) .task-labels-entry { display: contents; }
  .task-labels-control:not(.is-readonly) .task-labels-entry input {
    flex: 1 1 var(--label-input-min-width);
    width: auto;
    min-width: min(100%, var(--label-input-min-width));
    height: var(--label-input-height);
    border: 0;
    border-radius: 0;
    padding: 0 2px;
    background: transparent;
  }
  .task-labels-control:not(.is-readonly) .task-labels-entry input:focus { outline: none; }
  .task-labels-control:not(.is-readonly) .task-labels-entry > button { display: none; }
  .task-labels-control:not(.is-readonly):not(.is-disabled):hover { border-color: var(--task-primary); }
  .task-labels-control:not(.is-readonly):focus-within {
    border-color: var(--task-primary);
    outline: 2px solid var(--task-primary-soft);
  }
  .task-labels-control:not(.is-readonly).is-disabled { background: var(--task-surface-soft); cursor: not-allowed; }
}
</style>
