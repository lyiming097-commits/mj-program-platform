<script setup>
defineProps({ images: { type: Object, required: true } });
function imageError(event, images) { const id = event.target?.dataset?.proposalImageId; if (id) images.failed(id); }
</script>
<template><div class="rich-content proposal-image-content" @click="images.handle" @error.capture="imageError($event, images)" v-html="images.renderedHtml.value" /></template>
