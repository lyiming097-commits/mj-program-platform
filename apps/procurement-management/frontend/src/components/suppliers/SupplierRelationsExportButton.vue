<script setup>
import { Download } from '@lucide/vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

defineProps({ disabled: Boolean, busy: Boolean, rangeText: String });
const emit = defineEmits(['export']);
</script>

<template>
  <ProcurementDisabledHint :disabled="disabled || busy" reason="正在读取或导出供应商，请稍候。">
    <button type="button" class="pm-button pm-button-secondary pm-supplier-export" aria-label="导出供应商往来" :title="`导出供应商往来（${rangeText}）`" :disabled="disabled || busy" @click="emit('export')"><Download :size="16" aria-hidden="true"/>{{busy ? '导出中…' : '导出'}}</button>
  </ProcurementDisabledHint>
</template>
