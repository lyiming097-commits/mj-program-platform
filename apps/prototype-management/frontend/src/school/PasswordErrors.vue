<script setup lang="ts">
import { computed } from 'vue';
import { fieldMessages } from './password-policy';
const props = defineProps<{ messages?: unknown }>();
const reasons = computed(() => fieldMessages(props.messages));
</script>

<template>
  <p v-if="reasons.length" role="alert"><span v-for="(reason, index) in reasons" :key="index" class="password-error-reason">{{ reason }}</span></p>
</template>

<style scoped>
.password-error-reason { display: block; overflow-wrap: anywhere; }
</style>
