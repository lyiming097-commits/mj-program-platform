<script setup>
import { computed } from "vue";
import { LoaderCircle } from "@lucide/vue";
import { useLoadingFeedback } from '@/composables/useLoadingFeedback.js';

const props = defineProps({
  active: { type: Boolean, default: true },
  label: { type: String, default: "正在加载…" },
  variant: { type: String, default: 'page', validator: value => ['page', 'panel', 'inline', 'button'].includes(value) },
  requestKey: { type: [String, Number], default: '' },
  submission: Boolean,
  instant: Boolean,
});
const { visible, longWait } = useLoadingFeedback(() => props.active, () => props.requestKey);
const shown = computed(() => visible.value || props.instant || props.variant === 'panel' || props.variant === 'button');
</script>

<template>
  <component
    :is="variant === 'inline' || variant === 'button' ? 'span' : 'div'"
    v-if="active"
    class="wm-loading-state"
    :class="[`wm-loading-${variant}`, { 'app-state-card app-loading-state': variant === 'page' }]"
    :role="variant === 'button' ? undefined : 'status'"
    :aria-live="variant === 'button' ? undefined : 'polite'"
    :aria-atomic="variant === 'button' ? undefined : true"
    :aria-busy="true"
  >
    <LoaderCircle v-if="shown" class="app-loading-state-icon" aria-hidden="true" />
    <span v-if="shown">{{ label }}</span>
    <span v-if="longWait && variant === 'button' && !submission" class="wm-loading-explanation wm-loading-button-explanation">耗时较长，请稍候。</span>
    <span v-if="longWait && variant !== 'button'" class="wm-loading-explanation">耗时较长，请稍候。{{ submission ? '请勿重复提交。' : '' }}</span>
  </component>
</template>
