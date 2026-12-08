<script setup>
defineProps({
  items: { type: Array, required: true },
  modelValue: { type: String, required: true },
  label: { type: String, required: true },
});

const emit = defineEmits(["update:modelValue"]);
</script>

<template>
  <div class="wm-tabs" role="tablist" :aria-label="label">
    <button
      v-for="item in items"
      :id="`${label}-${item.id}-tab`"
      :key="item.id"
      type="button"
      class="wm-tab"
      :class="{ active: modelValue === item.id }"
      role="tab"
      :aria-selected="modelValue === item.id"
      :tabindex="modelValue === item.id ? 0 : -1"
      @click="emit('update:modelValue', item.id)"
    >
      {{ item.label }}
    </button>
  </div>
</template>
