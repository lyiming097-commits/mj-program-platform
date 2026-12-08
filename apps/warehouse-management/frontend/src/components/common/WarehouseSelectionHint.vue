<script setup>
import { useDisabledToast } from "@/composables/useDisabledToast.js";
import { ownsInteraction } from '@/utils/interactionLayer.js';

const props = defineProps({
  reason: { type: String, default: "" },
  id: { type: String, default: "" },
  label: { type: String, default: "不可选择" },
});

const emit = defineEmits(["blocked"]);
const notifyReason = useDisabledToast();

function notify(event) {
  const reason = String(props.reason || "").trim();
  if (!reason || !ownsInteraction(event.currentTarget)) return;
  notifyReason(reason);
  emit("blocked", { reason });
}
</script>

<template>
  <span
    v-if="reason"
    class="wm-selection-guard"
    role="button"
    tabindex="0"
    :aria-label="`${label}：${reason}`"
    :aria-describedby="id || undefined"
    @click.prevent.stop="notify"
    @keydown.enter.prevent.stop="notify"
    @keydown.space.prevent.stop="notify"
  >
    <span class="wm-selection-guard-control"><slot /></span>
    <span v-if="id && reason" :id="id" class="sr-only">{{ reason }}</span>
  </span>
  <slot v-else />
</template>
