<script setup>
import { useId } from 'vue';
import { PlatformDetailDrawer } from '@platform-ui';
import { X } from '@lucide/vue';
defineProps({ title: String, subtitle: String, suspended: Boolean, busy: Boolean, abovePreview: Boolean });
const emit = defineEmits(['close']);
const titleId = useId();
</script>
<template><PlatformDetailDrawer :open="true" :close-on-escape="!busy" :close-on-backdrop="!busy" :suspended="suspended" :labelled-by="titleId" @close="!busy && emit('close')"><header class="prototype-drawer-header" :data-preview-proposal="abovePreview ? '' : undefined" data-project-entry-shell data-prototype-dialog="compact"><div><h2 :id="titleId">{{ title }}</h2><p>{{ subtitle }}</p></div><button type="button" class="prototype-icon-button" :disabled="busy" :aria-label="`关闭${title}`" @click="emit('close')"><X :size="18"/></button></header><div class="school-drawer-body" :inert="busy || undefined"><slot/></div><footer class="prototype-drawer-footer"><slot name="footer"/></footer></PlatformDetailDrawer></template>
<style>
.platform-detail-drawer-root:has([data-project-entry-shell][data-preview-proposal]) { z-index: var(--mj-layer-dialog-menu, 180); }
</style>
