<script setup>
import { ref } from "vue";
import { PlatformDetailDrawer } from "@platform-ui";
import { useWarehouseDrawerLayout } from "@/composables/useWarehouseDrawerLayout.js";
import "@/styles/drawer-layout.css";

defineOptions({ inheritAttrs: false });
const props = defineProps({
  open: Boolean,
  labelledBy: { type: String, default: "platform-detail-drawer-title" },
  suspended: Boolean,
  closeOnBackdrop: { type: Boolean, default: true },
  closeOnEscape: { type: Boolean, default: true },
});
const emit = defineEmits(["close", "update:open"]);
const content = ref(null);
useWarehouseDrawerLayout(content);
</script>

<template>
  <PlatformDetailDrawer v-bind="props" @close="emit('close')" @update:open="emit('update:open', $event)">
    <div ref="content" class="wm-detail-drawer-content"><slot /></div>
  </PlatformDetailDrawer>
</template>
