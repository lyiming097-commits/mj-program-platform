<script setup>
import { ref } from "vue";

defineProps({ active: Boolean, kind: { type: String, default: "task" } });
const indicator = ref(null);
function setPosition(clientX, clientY) {
  if (!indicator.value || !Number.isFinite(clientX) || !Number.isFinite(clientY)) return;
  indicator.value.style.setProperty("--drag-pointer-x", `${clientX}px`);
  indicator.value.style.setProperty("--drag-pointer-y", `${clientY}px`);
}
defineExpose({ setPosition });
</script>

<template>
  <Teleport to="body">
    <span v-show="active" ref="indicator" class="mind-drag-pointer"
      :class="{ 'is-category': kind === 'category' }" aria-hidden="true" />
  </Teleport>
</template>
