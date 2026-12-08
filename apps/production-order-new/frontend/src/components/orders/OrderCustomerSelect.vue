<script setup>
import { Plus } from '@lucide/vue';
import { PlatformSearchSelect } from '@platform-ui';

defineOptions({ inheritAttrs: false });
const props = defineProps({ disabled: Boolean });
const emit = defineEmits(['create']);

async function createCustomer(close) {
  if (props.disabled) return;
  await close({ restoreFocus: true });
  emit('create', { restoreFocus: () => close({ restoreFocus: true }) });
}
</script>

<template>
  <PlatformSearchSelect v-bind="$attrs" :disabled="disabled">
    <template #option="{ option }">
      <span class="party-customer-option"><span class="party-customer-name" :title="option.label">{{ option.label }}</span><small v-if="option.description" class="party-customer-owner" :title="`销售：${option.description}`">{{ option.description }}</small></span>
    </template>
    <template #footer="{ close }">
      <button type="button" class="party-customer-create" :disabled="disabled" @click="createCustomer(close)"><Plus :size="15" aria-hidden="true" />新增客户</button>
    </template>
  </PlatformSearchSelect>
</template>

<style scoped>
.party-customer-option { display: flex; flex: 1; min-width: 0; align-items: center; gap: 12px; }
.party-customer-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; }
.party-customer-owner { flex: none; white-space: nowrap; color: #64748b; font-weight: 400; }
.party-customer-create { display: flex; align-items: center; justify-content: center; gap: 6px; width: 100%; min-height: 32px; border: 0; border-radius: 6px; background: #eff6ff; color: #1d4ed8; font: inherit; cursor: pointer; }
.party-customer-create:hover { background: #dbeafe; }
.party-customer-create:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.party-customer-create:disabled { opacity: .5; cursor: not-allowed; }
</style>
