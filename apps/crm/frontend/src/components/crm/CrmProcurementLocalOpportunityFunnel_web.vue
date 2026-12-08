<script setup>
import { ref } from 'vue';
import Detail from './CrmOpportunityFunnel_web.vue';

// Compatibility entry only. All desktop fields, permissions and saves live in Detail.
defineOptions({ inheritAttrs: false });
const detailRef = ref(null);
defineExpose({
  hasPendingChanges: () => Boolean(detailRef.value?.hasPendingChanges?.()),
  isBusy: () => Boolean(detailRef.value?.isBusy?.()),
  openOpportunityDetailById: (...args) => detailRef.value?.openOpportunityDetailById?.(...args),
  openOpportunitySolutionProductsById: (...args) => detailRef.value?.openOpportunitySolutionProductsById?.(...args),
  exportSolutionProducts: (...args) => detailRef.value?.exportSolutionProducts?.(...args),
});
</script>

<template>
  <Detail ref="detailRef" v-bind="$attrs" />
</template>
