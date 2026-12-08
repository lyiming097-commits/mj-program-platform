<script setup lang="ts">
import { ref, watch } from 'vue';
import { X } from '@lucide/vue';
const props = defineProps<{ modelValue: string; label: string; placeholder: string }>();
const emit = defineEmits<{ 'update:modelValue': [value: string] }>();
const draft = ref(props.modelValue);
const input = ref<HTMLInputElement | null>(null);
watch(() => props.modelValue, value => { draft.value = value; });
function apply() {
  const value = draft.value.trim();
  draft.value = value;
  if (value !== props.modelValue) emit('update:modelValue', value);
}
function clear() { draft.value = ''; emit('update:modelValue', ''); input.value?.focus(); }
</script>
<template>
  <div class="column-text-filter">
    <input ref="input" v-model="draft" type="search" :aria-label="label" :placeholder="placeholder"
      @keydown.enter.prevent="apply" @blur="apply" @search="apply"/>
    <button v-if="draft" type="button" class="column-text-clear" :aria-label="`清空${label}`"
      @mousedown.prevent @click="clear"><X :size="14"/></button>
  </div>
</template>
<style scoped>
.column-text-filter{position:relative;min-width:0;width:100%}
.column-text-filter input{width:100%;min-width:0;padding-right:27px}
.column-text-filter input::-webkit-search-cancel-button{display:none}
.column-text-clear{position:absolute;right:5px;top:50%;transform:translateY(-50%);display:flex;align-items:center;justify-content:center;width:22px;height:24px;padding:0;border:0;background:transparent;color:var(--mj-muted)}
.column-text-clear:hover{color:var(--mj-primary)}
</style>
