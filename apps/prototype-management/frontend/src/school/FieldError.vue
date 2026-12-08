<script setup>
import { computed } from 'vue';
const props = defineProps({ errors: Object, field: String });
const message = computed(() => { const value = props.errors?.[props.field]; return Array.isArray(value) ? value.join(' ') : value || ''; });
</script>
<template><p v-if="message" :id="`school-error-${field}`" class="prototype-field-error" role="alert">{{ message }}</p></template>
