<script setup>
import WarehouseDisabledHint from './WarehouseDisabledHint.vue';
defineProps({
  expanded: Boolean,
  disabled: Boolean,
  label: { type: String, default: "表格字段" },
  disabledReason: { type: String, default: "当前表格正在加载或导出，请稍候" },
});
const emit = defineEmits(["update:expanded"]);
</script>

<template>
  <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason" :label="expanded ? `收起${label}` : `更多字段`">
    <button
      type="button"
      class="wm-secondary-button"
      :disabled="disabled"
      :aria-expanded="expanded"
      :aria-label="expanded ? `收起${label}` : `展开${label}`"
      @click="emit('update:expanded', !expanded)"
    >
      {{ expanded ? `收起${label}` : `更多字段` }}
    </button>
  </WarehouseDisabledHint>
</template>
