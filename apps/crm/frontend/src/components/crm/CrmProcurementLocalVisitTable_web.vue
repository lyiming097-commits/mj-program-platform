<script setup>
import CrmLocalVisitTable from './CrmCustomerLocalVisitTable_web.vue';

defineOptions({ inheritAttrs: false });
</script>

<template>
  <CrmLocalVisitTable v-bind="$attrs" />
</template>
