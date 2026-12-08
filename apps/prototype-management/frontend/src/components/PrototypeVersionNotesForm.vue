<script setup>
defineProps({ inputId: String, modelValue: String, error: String, disabled: Boolean });
const emit = defineEmits(["update:modelValue", "save", "cancel"]);
</script>

<template>
  <form novalidate @submit.prevent="emit('save')">
    <label :for="inputId" class="prototype-muted">版本更新日志 <span class="prototype-required">*</span></label>
    <textarea :id="inputId" data-version-notes :value="modelValue" required rows="3" maxlength="4000" class="prototype-version-textarea" :aria-invalid="Boolean(error)" :aria-describedby="error ? `${inputId}-error` : undefined" @input="emit('update:modelValue', $event.target.value)" />
    <p v-if="error" :id="`${inputId}-error`" class="prototype-field-error" role="alert">{{ error }}</p>
    <div class="prototype-inline-actions"><button type="submit" class="prototype-button primary" :disabled="disabled">保存日志</button><button type="button" class="prototype-button" @click="emit('cancel')">取消</button></div>
  </form>
</template>
