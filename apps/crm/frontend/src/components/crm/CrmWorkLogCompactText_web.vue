<script setup>
import { ref } from 'vue';

defineOptions({ inheritAttrs: false });
defineProps({ modelValue: { type: String, default: '' } });
const emit = defineEmits(['update:modelValue']);
const focused = ref(false);
</script>

<template>
  <div class="worklog-compact-text" :class="{ 'is-focused': focused }">
    <textarea v-bind="$attrs" class="worklog-compact-text-input" :value="modelValue" :title="focused ? undefined : modelValue" rows="1" wrap="soft"
      @input="emit('update:modelValue', $event.target.value)" @focus="focused = true"
      @blur="focused = false; $event.target.scrollTop = 0" />
    <div class="worklog-compact-text-preview" aria-hidden="true">{{ modelValue + '\u200b' }}</div>
  </div>
</template>

<style scoped>
.worklog-compact-text {
  --compact-text-line-height:20px;
  --compact-text-inset-y:3px;
  --compact-text-border:1px;
  --compact-text-max-height:calc(3 * var(--compact-text-line-height) + 2 * (var(--compact-text-inset-y) + var(--compact-text-border)));
  display:grid; grid-template-columns:minmax(0,1fr); min-width:0;
}
.worklog-compact-text > * {
  grid-area:1 / 1; box-sizing:border-box; width:100%; min-width:0; margin:0;
  border:var(--compact-text-border) solid transparent; border-radius:4px;
  padding:var(--compact-text-inset-y) 4px; font-family:inherit; font-size:13px;
  line-height:var(--compact-text-line-height); white-space:pre-wrap; overflow-wrap:anywhere;
}
.worklog-compact-text textarea {
  height:100%; min-height:28px; max-height:var(--compact-text-max-height); resize:none;
  border-color:var(--worklog-border,#e2e8f0); background:var(--mj-surface,#fff);
  color:transparent; overflow:hidden;
}
.worklog-compact-text textarea:disabled { border-color:transparent; background:transparent; }
.worklog-compact-text.is-focused textarea { color:var(--mj-text,#0f172a); overflow:auto; }
.worklog-compact-text textarea:focus { border-color:var(--mj-primary,#2563eb); outline:2px solid var(--mj-primary-soft,#eff6ff); }
.worklog-compact-text textarea[aria-invalid="true"] { border-color:var(--mj-danger,#dc2626); }
.worklog-compact-text-preview {
  display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:3;
  max-height:var(--compact-text-max-height); overflow:hidden; pointer-events:none;
  color:var(--mj-text,#0f172a);
}
.worklog-compact-text.is-focused .worklog-compact-text-preview { visibility:hidden; }
</style>
