<script setup>
import { LoaderCircle } from "@lucide/vue";
import { useProcurementLoadingFeedback } from "../../composables/useProcurementLoadingFeedback.js";

const props = defineProps({
  active: { type: Boolean, default: true },
  label: { type: String, default: "正在加载…" },
  variant: {
    type: String,
    default: "page",
    validator: (value) => ["page", "panel", "inline", "button"].includes(value),
  },
  requestKey: { type: [String, Number], default: "" },
  submission: Boolean,
});

const { visible, longWait } = useProcurementLoadingFeedback(
  () => props.active,
  () => props.requestKey,
);
</script>

<template>
  <component
    :is="variant === 'inline' || variant === 'button' ? 'span' : 'div'"
    v-if="active"
    class="pm-loading-state"
    :class="[`pm-loading-${variant}`, { 'procurement-loading-page': variant === 'page' }]"
    :role="variant === 'button' ? undefined : 'status'"
    :aria-live="variant === 'button' ? undefined : 'polite'"
    :aria-atomic="variant === 'button' ? undefined : true"
    :aria-busy="true"
  >
    <LoaderCircle v-if="visible" class="pm-loading-state-icon" aria-hidden="true" />
    <span v-if="visible || variant === 'button'">{{ label }}</span>
    <span v-if="longWait && variant === 'button' && !submission" class="pm-loading-explanation pm-loading-button-explanation">耗时较长，请稍候。</span>
    <span v-if="longWait && variant !== 'button'" class="pm-loading-explanation">耗时较长，请稍候。{{ submission ? "请勿重复提交。" : "" }}</span>
  </component>
</template>
