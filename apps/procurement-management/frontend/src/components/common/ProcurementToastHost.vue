<script setup>
import ProcurementToast from "./ProcurementToast.vue";

defineProps({ notices: { type: Array, default: () => [] } });
const emit = defineEmits(["dismiss"]);
</script>

<template>
  <Teleport to="body">
    <div class="pm-toast-stack" aria-live="polite">
      <TransitionGroup name="pm-toast" tag="div" class="pm-toast-stack-list">
        <ProcurementToast
          v-for="notice in notices"
          :key="notice.id"
          :message="notice.message"
          :tone="notice.tone"
          @close="emit('dismiss', notice.id)"
        />
      </TransitionGroup>
    </div>
  </Teleport>
</template>
