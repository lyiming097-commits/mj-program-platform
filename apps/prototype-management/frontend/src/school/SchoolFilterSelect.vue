<script setup>


import DesktopFilterSelect from './DesktopFilterSelect.vue';

defineOptions({ inheritAttrs: false });





</script>

<template>
  <component :is="DesktopFilterSelect" v-bind="$attrs" />
</template>
