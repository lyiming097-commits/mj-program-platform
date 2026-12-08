<script setup>
defineProps({ message: { type: String, default: "" } });
</script>

<template>
  <Teleport to="body">
    <Transition name="toast">
      <div v-if="message" role="status" aria-live="polite" class="toast">{{ message }}</div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.toast { position: fixed; z-index: 120; top: 18px; left: 50%; max-width: calc(100vw - 32px); transform: translateX(-50%); border-radius: 6px; background: #0f172a; padding: 10px 16px; color: #fff; font-size: 13px; font-weight: 650; box-shadow: 0 12px 30px rgba(15, 23, 42, .24); }
.toast-enter-active, .toast-leave-active { transition: opacity .16s ease, transform .16s ease; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translate(-50%, -8px); }
</style>
