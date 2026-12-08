<script setup>
import { ref } from 'vue';
import Detail from './CrmCustomerManagement_web.vue';

// Compatibility entry only. All desktop fields, permissions and saves live in Detail.
defineOptions({ inheritAttrs: false });
const detailRef = ref(null);
defineExpose({
  hasPendingChanges: () => Boolean(detailRef.value?.hasPendingChanges?.()),
  isBusy: () => Boolean(detailRef.value?.isBusy?.()),
});
</script>

<template>
  <Detail ref="detailRef" v-bind="$attrs" />
</template>
