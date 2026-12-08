<script setup>
import WarehouseToast from "./WarehouseToast.vue";

defineProps({ notices: { type: Array, default: () => [] } });
const emit = defineEmits(["dismiss"]);
</script>

<template>
  <Teleport to="body">
    <div class="wm-toast-stack" aria-live="polite">
      <TransitionGroup name="wm-toast" tag="div" class="wm-toast-stack-list">
        <WarehouseToast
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
