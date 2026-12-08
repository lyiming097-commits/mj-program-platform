<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

defineProps({ fields: Array, values: Object, canEdit: Boolean, numeric: Boolean, help: Object, validationPath: String });
const emit = defineEmits(['change']);
</script>

<template>
  <div class="settings-rule-list">
    <label v-for="[key, label] in fields" :key="key" class="settings-rule-line">
      <span class="settings-rule-label">{{ label }}</span>
      <span v-if="numeric" class="settings-rule-control"><ProcurementDisabledHint :disabled="!canEdit" reason="当前账号没有修改采购设置的权限，需要应用管理员权限。"><input v-validation-field="{ key: `${validationPath}.${key}`, value: values[key], required: numeric }" v-model.number="values[key]" type="number" min="0" step="1" :disabled="!canEdit" :aria-label="`${label}（天）`" @input="emit('change')"/></ProcurementDisabledHint><span>天</span></span>
      <ProcurementDisabledHint v-else :disabled="!canEdit" reason="当前账号没有修改采购设置的权限，需要应用管理员权限。"><input v-validation-field="{ key: `${validationPath}.${key}`, value: values[key], required: numeric }"  v-model="values[key]" type="checkbox" :disabled="!canEdit" @change="emit('change')"/></ProcurementDisabledHint>
      <span class="settings-rule-help">{{ help?.[key] }}</span>
    </label>
  </div>
</template>
