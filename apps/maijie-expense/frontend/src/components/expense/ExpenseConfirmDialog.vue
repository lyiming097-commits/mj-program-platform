<script setup>
import PlatformUnsavedChangesDialog from "@platform-ui/PlatformUnsavedChangesDialog.vue";
defineProps({ open: { type: Boolean, default: false } });
defineEmits(["cancel", "confirm"]);
</script>
<template>
  <PlatformUnsavedChangesDialog :open="open" @cancel="$emit('cancel')" @confirm="$emit('confirm')" />
</template>
