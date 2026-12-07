<script setup lang="ts">
import { PlatformDetailDrawer } from '@platform-ui'
import DrawerResizeHandle from './DrawerResizeHandle.vue'
import { isPortalRecordPreview } from './portal-entry'

defineOptions({ inheritAttrs: false })
defineProps<{ open?: boolean; suspended?: boolean; labelledBy?: string; resizeLabel?: string; contentFirst?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const homepageRecord = isPortalRecordPreview()
</script>

<template>
  <PlatformDetailDrawer v-bind="$attrs" :open="open" :suspended="suspended" :labelled-by="labelledBy" @close="emit('close')">
    <DrawerResizeHandle v-if="open && !contentFirst" :label="resizeLabel" viewport-relative :max-viewport-ratio="homepageRecord ? 0.75 : 1" />
    <slot />
    <DrawerResizeHandle v-if="open && contentFirst" :label="resizeLabel" viewport-relative :max-viewport-ratio="homepageRecord ? 0.75 : 1" />
  </PlatformDetailDrawer>
</template>
