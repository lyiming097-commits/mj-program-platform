<script setup>
import { computed } from 'vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

const props = defineProps({ label: String, count: Number, disabledReason: String, type: { type: String, default: 'submit' } });
const emit = defineEmits(['click']);
const reason = computed(() => props.disabledReason || '');
</script>

<template>
  <ProcurementDisabledHint :disabled="Boolean(reason)" :reason="reason">
    <button class="pm-button pm-primary" :type="type" :disabled="Boolean(reason)" @click="emit('click', $event)">
      {{ label }}（{{ count }} 项）
    </button>
  </ProcurementDisabledHint>
</template>
