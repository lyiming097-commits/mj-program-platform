<script setup>
defineProps({
  label: { type: String, required: true },
  canvas: { type: Boolean, default: false },
});
</script>

<template>
  <div
    class="requirement-map-loading"
    :class="{ 'requirement-map-loading--canvas': canvas }"
    role="status"
    aria-live="polite"
    aria-atomic="true"
  >
    <strong>{{ label }}</strong>
    <span class="requirement-map-loading-track" aria-hidden="true">
      <i></i>
    </span>
  </div>
</template>

<style scoped>
.requirement-map-loading {
  display: flex;
  width: 100%;
  height: 100%;
  box-sizing: border-box;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  border: 1px solid #cfd4dc;
  border-radius: 4px;
  background: #fff;
  padding: 14px 18px;
  color: #566273;
  font-family: "Helvetica Neue", Arial, sans-serif;
  text-align: center;
}

.requirement-map-loading strong {
  max-width: 100%;
  overflow-wrap: anywhere;
  font-size: 11px;
  font-weight: 700;
  line-height: 16px;
  letter-spacing: 0;
}

.requirement-map-loading-track {
  width: 104px;
  max-width: 100%;
  height: 3px;
  overflow: hidden;
  border-radius: 2px;
  background: #e1e5eb;
}

.requirement-map-loading-track i {
  display: block;
  width: 42%;
  height: 100%;
  border-radius: inherit;
  background: #002fa7;
  animation: requirement-map-loading-pulse 1.1s ease-in-out infinite;
}

.requirement-map-loading--canvas {
  min-height: 320px;
  flex: 1 1 auto;
  border: 0;
  background-color: var(--pd-canvas-surface-color);
  background-image: var(--pd-canvas-grid-image);
  background-size: 20px 20px;
  color: var(--pd-canvas-strong-text-color);
}

.requirement-map-loading--canvas strong {
  font-size: 13px;
  line-height: 20px;
}

@keyframes requirement-map-loading-pulse {
  from { transform: translateX(-120%); }
  to { transform: translateX(240%); }
}

@media (prefers-reduced-motion: reduce) {
  .requirement-map-loading-track i {
    width: 100%;
    animation: none;
    transform: none;
  }
}
</style>
