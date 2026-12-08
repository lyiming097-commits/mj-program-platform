<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseSearchSelect from '@/components/common/WarehouseSearchSelect.vue';
defineProps({
  draft: { type: Object, required: true },
  editing: { type: Boolean, default: false },
});
</script>

<template>
  <div class="wm-form-grid">
    <label><WarehouseFieldLabel :required="!editing">参数名称</WarehouseFieldLabel><input v-model="draft.name" required :readonly="editing" /></label>
    <label><WarehouseFieldLabel required>适用范围</WarehouseFieldLabel><input v-model="draft.scope" required /></label>
    <label><span>状态</span><WarehouseSearchSelect v-model="draft.status" :options="['启用','停用']" aria-label="参数状态" :clearable="false" /></label>
    <label><WarehouseFieldLabel required>图标</WarehouseFieldLabel><input v-model="draft.icon" required /></label>
    <label class="wm-form-full"><WarehouseFieldLabel required>参数说明 / 规则值</WarehouseFieldLabel><textarea v-model="draft.value" required /></label>
  </div>
</template>
