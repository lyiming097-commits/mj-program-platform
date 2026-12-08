<script setup>
import { ref } from 'vue';
import Detail from './CrmOpportunityFunnel_web.vue';
// Entry configuration only. All desktop opportunity details use the same implementation.
defineOptions({ inheritAttrs: false });
const detailRef = ref(null);
defineExpose({
  hasPendingChanges: () => Boolean(detailRef.value?.hasPendingChanges?.()),
  isBusy: () => Boolean(detailRef.value?.isBusy?.()),
});
</script>
<template>
  <Detail ref="detailRef" v-bind="$attrs" procurement-my-pending />
</template>
