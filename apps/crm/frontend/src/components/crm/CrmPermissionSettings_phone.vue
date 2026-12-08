<script setup>
import CrmPermissionSettingsBase from "@/components/crm/CrmPermissionSettingsBase.vue";
import {
  loadCrmRegions,
  loadCrmSalesOrgSettings,
  loadCrmPermissionDirectory,
  loadCrmPermissions,
  saveCrmSalesOrgSettings,
  saveCrmPermissions,
} from "@/components/crm/crm-api_phone";

defineProps({
  subPage: {
    type: String,
    default: "crm-sales-org-management",
  },
});
const emit = defineEmits(["dirty-change", "saved"]);

function handleDirtyChange(dirty) {
  emit("dirty-change", dirty);
}
</script>

<template>
  <CrmPermissionSettingsBase
    compact
    :sub-page="subPage"
    :load-crm-permission-directory="loadCrmPermissionDirectory"
    :load-crm-permissions="loadCrmPermissions"
    :save-crm-permissions="saveCrmPermissions"
    :load-crm-sales-org-settings="loadCrmSalesOrgSettings"
    :save-crm-sales-org-settings="saveCrmSalesOrgSettings"
    :load-crm-regions="loadCrmRegions"
    @dirty-change="handleDirtyChange"
    @saved="emit('saved')"
  />
</template>
