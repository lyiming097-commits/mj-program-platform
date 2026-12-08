<script setup>
import { ref, onBeforeUnmount } from 'vue';
import SettingsExpenseInfoMobile from './SettingsExpenseInfoMobile.vue';
import SettingsInformationCatalogs from './SettingsInformationCatalogs.vue';
defineEmits(['saved', 'error', 'dirty-change', 'busy-change']);
const media = window.matchMedia('(min-width: 768px)');
const desktop = ref(media.matches);
const dirty = ref(false), busy = ref(false);
const resize = () => { if (!dirty.value && !busy.value) desktop.value = media.matches; };
media.addEventListener('change', resize);
onBeforeUnmount(() => media.removeEventListener('change', resize));
</script>
<template>
  <component :is="desktop ? SettingsInformationCatalogs : SettingsExpenseInfoMobile"
    @saved="$emit('saved', $event)" @error="$emit('error', $event)"
    @dirty-change="dirty = $event; $emit('dirty-change', $event)" @busy-change="busy = $event; $emit('busy-change', $event)" />
</template>
