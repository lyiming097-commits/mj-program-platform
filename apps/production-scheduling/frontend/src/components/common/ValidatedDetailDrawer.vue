<script setup>
import { PlatformDetailDrawer } from '@platform-ui';
defineOptions({ inheritAttrs: false });
defineProps({ validation: Object });
</script>
<template>
  <PlatformDetailDrawer v-bind="$attrs">
    <div v-form-validation="validation" class="pm-validation-scope"><slot /></div>
  </PlatformDetailDrawer>
</template>
