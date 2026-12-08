<script setup>
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref } from "vue";
import { loadRegionDirectory, regionDirectory } from './region-directory.js';

const CrmWorkspacePhone = defineAsyncComponent(() => import("@/components/crm/CrmWorkspace_phone.vue"));
const CrmWorkspaceWeb = defineAsyncComponent(() => import("@/components/crm/CrmWorkspace_web.vue"));

const isPhone = ref(typeof window !== "undefined" ? window.matchMedia("(max-width: 767px)").matches : false);

function updateViewportMode() {
  isPhone.value = window.matchMedia("(max-width: 767px)").matches;
}

onMounted(() => {
  loadRegionDirectory().catch(() => {});
  updateViewportMode();
  window.addEventListener("resize", updateViewportMode);
  window.addEventListener("orientationchange", updateViewportMode);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", updateViewportMode);
  window.removeEventListener("orientationchange", updateViewportMode);
});
</script>

<template>
  <div v-if="regionDirectory.error" role="alert" class="bg-amber-50 px-4 py-2 text-sm text-amber-800">
    {{ regionDirectory.error }}
    <button type="button" class="ml-3 underline" :disabled="regionDirectory.loading" @click="loadRegionDirectory().catch(() => {})">重新加载区域</button>
  </div>
  <CrmWorkspacePhone v-if="isPhone" />
  <CrmWorkspaceWeb v-else />
</template>
