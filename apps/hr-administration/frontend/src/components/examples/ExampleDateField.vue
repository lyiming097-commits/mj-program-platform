<script setup>
import { PlatformDateField, PlatformDatePicker } from "@platform-ui";
defineOptions({ inheritAttrs: false });
defineProps({ calendar: Boolean });
</script>

<template>
  <PlatformDatePicker v-if="calendar && $attrs.type === 'date'" v-bind="$attrs" />
  <PlatformDateField v-else v-bind="$attrs" />
</template>
