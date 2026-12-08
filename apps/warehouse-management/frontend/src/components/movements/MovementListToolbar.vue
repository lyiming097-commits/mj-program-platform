<script setup>
import { provide, ref, watch } from 'vue';
import '@/styles/movement-toolbar.css';

const props = defineProps({ scope: String, statusVisible: Boolean, summaryVisible: Boolean });
const activeMenu = ref(null);
provide('movementToolbarMenu', activeMenu);
watch(() => props.scope, () => { activeMenu.value = null; });
</script>

<template>
  <div class="wm-movement-toolbar" role="region" aria-label="出入库列表工具栏">
    <header class="wm-movement-toolbar-row wm-movement-toolbar-primary">
      <slot name="sources" />
      <div class="wm-page-toolbar-actions"><slot name="actions" /></div>
    </header>
    <div class="wm-movement-toolbar-row wm-movement-toolbar-secondary">
      <div class="wm-movement-toolbar-views"><slot name="views" /></div>
      <slot name="batch" />
      <div v-if="$slots.tools" class="wm-movement-toolbar-tools"><slot name="tools" /></div>
    </div>
    <div v-if="statusVisible" class="wm-movement-toolbar-status"><slot name="status" /></div>
    <div v-if="summaryVisible" class="wm-movement-toolbar-summary"><slot name="summary" /></div>
  </div>
</template>
