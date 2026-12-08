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
    <label>
      <WarehouseFieldLabel :required="!editing">条码类型</WarehouseFieldLabel>
      <input v-if="editing" v-model="draft.type" readonly required />
      <WarehouseSearchSelect required v-else v-model="draft.type" :options="['物料条码','批次条码','库位条码','单据条码','周转箱条码']" aria-label="条码类型" />
    </label>
    <label><WarehouseFieldLabel required>前缀</WarehouseFieldLabel><input v-model="draft.prefix" required /></label>
    <label class="wm-form-full"><WarehouseFieldLabel required>编码格式</WarehouseFieldLabel><input v-model="draft.format" required /></label>
    <label><WarehouseFieldLabel required>标签模板</WarehouseFieldLabel><input v-model="draft.template" required /></label>
    <label><WarehouseFieldLabel required>绑定方式</WarehouseFieldLabel><input v-model="draft.binding" required /></label>
    <label class="wm-form-full"><WarehouseFieldLabel required>使用环节</WarehouseFieldLabel><textarea v-model="draft.scene" required /></label>
  </div>
</template>
