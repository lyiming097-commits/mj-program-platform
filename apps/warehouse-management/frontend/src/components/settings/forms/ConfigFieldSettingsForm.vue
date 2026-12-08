<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';

import { MOVEMENT_FIELD_SOURCE_OPTIONS } from "@/data/warehouseSettingsCatalog.js";

defineProps({
  draft: { type: Object, required: true },
});

</script>

<template>
  <div class="wm-form-grid">
    <label><WarehouseFieldLabel required>清单字段名称</WarehouseFieldLabel><input v-model="draft.label" required /></label>
    <label><span>字段数据来源</span><WarehouseSearchSelect v-model="draft.sourceKey" :options="MOVEMENT_FIELD_SOURCE_OPTIONS" aria-label="字段数据来源" /></label>
    <label><span>默认状态</span><WarehouseSearchSelect :model-value="String(draft.enabled)" :options="[{value:'true',label:'启用'},{value:'false',label:'停用'}]" aria-label="默认状态" :clearable="false" @update:model-value="draft.enabled=$event==='true'" /></label>
    <label class="wm-form-full"><WarehouseFieldLabel required>说明</WarehouseFieldLabel><textarea v-model="draft.description" required /></label>
  </div>
</template>
