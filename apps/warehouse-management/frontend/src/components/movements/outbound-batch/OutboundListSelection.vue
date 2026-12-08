<script setup>
import PlatformSelect from '@platform-ui/PlatformSelect.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import {OUTBOUND_BATCH_TYPES} from '@/data/batchOutbound/catalog.js';
defineProps({selection:{type:Object,required:true},sourceType:String});
defineEmits(['work','create']);
</script>
<template>
  <div class="wm-movement-toolbar-batch" role="region" aria-label="出库列表多选">
    <label v-if="sourceType==='all'"><span class="sr-only">批量出库类型</span><PlatformSelect v-model="selection.type.value" aria-label="批量出库类型" size="filter" :options="[{value:'',label:'批量出库类型'},...OUTBOUND_BATCH_TYPES]" /></label>
    <label><span class="sr-only">办理阶段</span><WarehouseDisabledHint :disabled="!selection.type.value" reason="请先选择一种出库类型，同批仅处理同一种类型"><PlatformSelect v-model="selection.stage.value" aria-label="批量办理阶段" size="filter" :options="selection.stages.value" :disabled="!selection.type.value" /></WarehouseDisabledHint></label>
    <span>已选择 {{ selection.selected.value.length }} 笔</span>
    <WarehouseDisabledHint :disabled="Boolean(selection.disabledReason.value)" :reason="selection.disabledReason.value"><button type="button" class="wm-primary-button" :disabled="Boolean(selection.disabledReason.value)" @click="$emit('work')">批量{{ selection.stageLabel.value }}</button></WarehouseDisabledHint>
    <WarehouseDisabledHint v-if="selection.canCreate.value" :disabled="Boolean(selection.scopeReason.value)" :reason="selection.scopeReason.value"><button type="button" class="wm-primary-button" :disabled="Boolean(selection.scopeReason.value)" @click="$emit('create')">{{ selection.type.value==='transfer'?'批量创建调拨':'批量创建其他出库' }}</button></WarehouseDisabledHint>
  </div>
</template>
