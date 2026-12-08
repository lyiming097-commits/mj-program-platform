<script setup>
import { ref } from 'vue';
import CrmPermissionSettingsBase from "@/components/crm/CrmPermissionSettingsBase.vue";
import {
  loadCrmRegions,
  loadCrmSalesOrgSettings,
  loadCrmDepartedMembers,
  loadCrmPermissionDirectory,
  loadCrmPermissions,
  saveCrmSalesOrgSettings,
  saveCrmPermissions,
} from "@/components/crm/crm-api_web";

defineProps({
  subPage: {
    type: String,
    default: "crm-sales-org-management",
  },
});
const emit = defineEmits(["dirty-change", "saved", "open-territories"]);
const settingsRef = ref(null);
defineExpose({
  isBusy: () => Boolean(settingsRef.value?.isBusy?.()),
  hasPendingChanges: () => Boolean(settingsRef.value?.hasPendingChanges?.()),
});

function handleDirtyChange(dirty) {
  emit("dirty-change", dirty);
}
</script>

<template>
  <CrmPermissionSettingsBase
    ref="settingsRef"
    :sub-page="subPage"
    desktop-permissions
    :load-crm-permission-directory="loadCrmPermissionDirectory"
    :load-crm-permissions="loadCrmPermissions"
    :save-crm-permissions="saveCrmPermissions"
    :load-crm-sales-org-settings="loadCrmSalesOrgSettings"
    :load-crm-departed-members="loadCrmDepartedMembers"
    :save-crm-sales-org-settings="saveCrmSalesOrgSettings"
    :load-crm-regions="loadCrmRegions"
    @dirty-change="handleDirtyChange"
    @saved="emit('saved')"
    @open-territories="emit('open-territories', $event)"
  />
</template>
