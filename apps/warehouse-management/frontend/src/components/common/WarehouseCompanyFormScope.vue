<script setup>
import { computed, inject } from "vue";
import { COMPANY_FORM_SCOPE } from "@/composables/useCompanyWorkspace.js";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WarehouseSearchSelect from "./WarehouseSearchSelect.vue";
import WarehouseLoadingState from './WarehouseLoadingState.vue';
import WarehouseFieldLabel from './WarehouseFieldLabel.vue';
const scope=inject(COMPANY_FORM_SCOPE,null);
defineProps({ hideSelector: Boolean });
const companies = computed(() => scope?.companies.value?.filter(row => row.status === "启用" || row.id === scope.selected.value) || []);
const selectedLabel = computed(() => companies.value.find(row => String(row.id) === String(scope?.selected.value || ""))?.name || "");
</script>

<template>
  <div v-if="scope" class="wm-company-form-scope">
    <label v-if="!hideSelector" class="wm-form-field"><WarehouseFieldLabel :required="!scope.locked.value">所属公司</WarehouseFieldLabel><WarehouseSearchSelect
      :required="!scope.locked.value"
      :model-value="scope.selected.value"
      :options="companies.map(company => ({ value: company.id, label: `${company.name}${company.status === '停用' ? '（停用）' : ''}` }))"
      :selected-label="selectedLabel"
      placeholder="请选择公司"
      aria-label="业务所属公司"
      :disabled="scope.locked.value || scope.loading.value" :disabled-reason="(scope.locked.value ? ('已有单据的所属公司不能修改') : ('正在加载所选公司的资料，请稍候'))"
      @change="scope.select"
    /></label>
    <WarehouseLoadingState :active="scope.loading.value" variant="panel" label="正在加载公司资料…" :request-key="scope.selected.value" />
    <div v-if="scope.error.value" class="wm-form-error" role="alert">{{ scope.error.value }} <button type="button" class="wm-secondary-button" @click="scope.retry">重新加载</button></div>
    <p v-if="!scope.selected.value">先选择公司，再选择来源、物料和仓库。</p>
    <UnsavedChangesDialog :open="scope.confirmOpen.value" fallback-focus-selector=".wm-dialog" @cancel="scope.cancel" @confirm="scope.confirm" />
  </div>
</template>
