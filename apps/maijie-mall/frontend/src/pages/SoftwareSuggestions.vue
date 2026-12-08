<script setup>
import { ref } from "vue";
import { PlatformSoftwareSuggestions } from "@platform-ui";
import { apiGet, apiPost, apiPatch, apiUpload, apiDelete } from "@/api";
defineProps({ suspended: Boolean });
const emit = defineEmits(["dirty-change", "busy-change", "request-leave"]);
const workspace = ref(null);
defineExpose({ discard: () => workspace.value?.discard(), getLocation: () => workspace.value?.getLocation(), navigate: path => workspace.value?.navigate(path) });
</script>
<template>
  <PlatformSoftwareSuggestions ref="workspace" app-id="maijie-mall" :api-get="apiGet" :api-post="apiPost" :api-patch="apiPatch" :api-upload="apiUpload" :api-delete="apiDelete" :suspended="suspended" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)" @request-leave="emit('request-leave',$event)" />
</template>
