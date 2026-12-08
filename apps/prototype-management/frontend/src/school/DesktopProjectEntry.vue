<script setup>
import { ref } from 'vue';
import ProjectDrawer from './ProjectDrawer.vue';
import ProjectWorkspace from './ProjectWorkspace.vue';
defineOptions({ inheritAttrs: false });
const content = ref(null);
defineExpose({ discard: () => content.value?.discard(), refreshProposals: () => content.value?.refreshProposals() });
</script>
<template>
  <ProjectWorkspace v-if="!$attrs.recycled && $attrs.id !== 'new' && $attrs.tab === 'workspace'" ref="content" v-bind="$attrs"/>
  <ProjectDrawer v-else ref="content" v-bind="$attrs" :details-panel="!$attrs.recycled && $attrs.id !== 'new' && $attrs.tab === 'details'" direct/>
</template>
