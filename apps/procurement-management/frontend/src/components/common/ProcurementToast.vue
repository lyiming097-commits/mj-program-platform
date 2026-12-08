<script setup>
import { CheckCircle2, CircleAlert, Info, TriangleAlert, X } from "@lucide/vue";

const props = defineProps({
  message: { type: String, default: "" },
  tone: {
    type: String,
    default: "info",
    validator: (value) => ["success", "info", "warning", "error"].includes(value),
  },
});

defineEmits(["close"]);

const icons = { success: CheckCircle2, info: Info, warning: TriangleAlert, error: CircleAlert };
</script>

<template>
  <div
    v-if="message"
    class="pm-toast"
    :data-tone="props.tone"
    :role="props.tone === 'error' ? 'alert' : 'status'"
  >
    <component :is="icons[props.tone] || Info" class="h-4 w-4" aria-hidden="true" />
    <span>{{ props.message }}</span>
    <button type="button" aria-label="关闭提示" @click="$emit('close')">
      <X class="h-4 w-4" />
    </button>
  </div>
</template>
