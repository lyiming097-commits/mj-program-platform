<script setup>
import { useRequiredField } from '@/composables/useRequiredFields.js';

const props = defineProps({ required: Boolean });
const showRequired = useRequiredField(() => props.required);
</script>

<template>
  <span class="wm-field-label"><slot /><span v-if="showRequired" class="wm-required-mark" aria-hidden="true" /></span>
</template>

<style scoped>
.wm-field-label { display: inline; }
.wm-required-mark { color: var(--mj-danger, #dc2626); margin-inline-start: 4px; font-weight: 600; }
/* Decoration must not become part of label text, copied values or locator names. */
.wm-required-mark::before { content: '*'; }
</style>
