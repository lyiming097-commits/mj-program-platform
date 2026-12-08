<script setup>
defineProps({
  message: { type: String, default: "" },
});
</script>

<template>
  <Teleport to="body">
    <Transition name="dev-management-toast">
      <div
        v-if="message"
        class="dev-management-toast"
        role="status"
        aria-live="polite"
        aria-atomic="true"
      >
        {{ message }}
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.dev-management-toast {
  position: fixed;
  top: 18px;
  left: 50%;
  z-index: var(--dev-management-layer-feedback, 2800);
  max-width: min(440px, calc(100vw - 32px));
  overflow-wrap: anywhere;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  background: #eff6ff;
  padding: 10px 16px;
  color: #1d4ed8;
  box-shadow: 0 12px 30px rgb(15 23 42 / 14%);
  font-size: 13px;
  font-weight: 650;
  line-height: 1.45;
  pointer-events: none;
  transform: translateX(-50%);
}

.dev-management-toast-enter-active,
.dev-management-toast-leave-active {
  transition: opacity 160ms ease, transform 160ms ease;
}

.dev-management-toast-enter-from,
.dev-management-toast-leave-to {
  opacity: 0;
  transform: translate(-50%, -8px);
}
</style>
