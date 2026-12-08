<script setup>
import { useId } from "vue";
defineProps({ label: String, error: String, required: Boolean, wide: Boolean, name: String });
const id = useId();
</script>
<template>
  <label class="pm-field" :data-validation-required="required || undefined" :data-validation-error="error || undefined" :data-field="name" :class="{ 'pm-field-wide': wide, 'pm-field-invalid': Boolean(error) }"
    ><span
      >{{ label }}
      <span v-if="required" class="pm-required" aria-hidden="true"
        >*</span
      ></span
    ><slot
      :invalid="error ? true : undefined"
      :describedby="error ? `${id}-error` : undefined"
    /><small v-if="error" :id="`${id}-error`" class="pm-field-error">{{
      error
    }}</small></label
  >
</template>
