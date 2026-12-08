<script setup>
import { taskHoverHint as vTaskHoverHint } from "@/taskHoverHint";
defineProps({ fields: { type: Array, required: true }, editable: Boolean, disabled: Boolean });
const emit = defineEmits(["open", "commit", "blur"]);
function openPicker(event) {
  try { event.currentTarget.showPicker?.(); } catch { /* Native keyboard entry remains available. */ }
}
</script>

<template>
  <span class="mind-node-detail mind-node-plan-dates" data-node-meta="estimated-completion-date">
    <template v-for="(field, index) in fields" :key="field.key">
      <span v-if="index" class="mind-node-date-separator" aria-hidden="true">~</span>
      <span class="mind-node-date-part" v-task-hover-hint="`${field.name}：${field.value || '未设置'}`" :class="{
        'mind-node-meta-trigger mind-node-date-trigger': editable && field.editable !== false,
        'is-disabled': editable && field.editable !== false && disabled,
        'is-empty': !field.value,
      }">
        <span class="mind-node-date-label" :aria-hidden="(editable && field.editable !== false) || undefined">{{ field.label }}</span>
        <input v-if="editable && field.editable !== false" class="mind-node-native-date-input" type="date"
          :data-ai-field="`task.tree.task.${field.inputKey}`" :data-date-field="field.key"
          :value="field.value" :disabled="disabled"
          :aria-label="`修改${field.name}，当前${field.value || '未设置'}`"
          @pointerdown.stop="emit('open', $event)" @focus="emit('open', $event)"
          @click.stop="openPicker" @dblclick.stop
          @change.stop="emit('commit', $event)" @blur="emit('blur', $event)" @keydown.stop />
      </span>
    </template>
  </span>
</template>

<style scoped>
.mind-node-detail.mind-node-plan-dates { --mind-date-placeholder-opacity: .22; flex: 0 0 auto; max-width: none; margin-left: 0; gap: 0; font-variant-numeric: tabular-nums; }
.mind-node-date-part { display: inline-flex; flex: 0 0 auto; }
.mind-node-date-separator { flex: 0 0 auto; }
.mind-node-date-part.is-empty { color: var(--mvp-muted, var(--task-muted)); }
.mind-node-date-part.is-empty .mind-node-date-label { opacity: var(--mind-date-placeholder-opacity); }
.mind-node-date-part.is-empty.mind-node-date-trigger:not(.is-disabled):is(:hover, :focus-within) .mind-node-date-label {
  opacity: 1;
}
</style>
