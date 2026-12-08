<script setup>
import PlatformNotificationAttachmentPreview from "@platform-ui/PlatformNotificationAttachmentPreview.vue";
import { apiFetchRaw } from "@/api";
defineProps({ attachment: { type: Object, required: true } });
const emit = defineEmits(["close"]);
</script>

<template>
  <PlatformNotificationAttachmentPreview :attachment="attachment" :fetch-attachment="apiFetchRaw" @close="emit('close')" />
</template>
