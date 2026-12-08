<script setup>
import { computed } from 'vue';
import PlatformSelect from '@platform-ui/PlatformSelect.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
const props = defineProps({ selection: { type: Object, required: true }, view: String, sourceType: String, readOnly: Boolean, loading: Boolean });
defineEmits(['work']);
const disabled = computed(() => props.readOnly || props.loading || !props.selection.batchCanWork.value);
const reason = computed(() => props.readOnly ? '全部公司仅供查看，请先选择具体公司'
  : props.loading ? '正在加载列表，请稍候' : props.selection.batchDisabledReason.value);
</script>

<template>
  <div class="wm-movement-toolbar-batch" role="region" aria-label="入库列表多选">
    <label v-if="sourceType === 'all' || sourceType === 'other'">
      <span class="sr-only">批量入库类型</span>
      <PlatformSelect v-model="selection.requestedType.value" aria-label="批量入库类型" size="filter"
        :options="[{ value: '', label: '批量入库类型' }, ...selection.batchTypes.value]" />
    </label>
    <label v-if="view === 'records'">
      <span class="sr-only">办理阶段</span>
      <WarehouseDisabledHint :disabled="!selection.batchType.value" reason="请先选择一种入库类型，同批仅处理同一种类型">
        <PlatformSelect v-model="selection.batchStage.value" aria-label="批量办理阶段" size="filter"
          :options="selection.batchStages.value" :disabled="!selection.batchType.value" />
      </WarehouseDisabledHint>
    </label>
    <span>已选择 {{ view === 'sources' ? selection.selectedSources.value.length : selection.selectedReceipts.value.length }} 笔</span>
    <WarehouseDisabledHint v-if="view === 'sources' && !['other', 'return'].includes(selection.batchType.value)" :disabled="disabled" :reason="reason">
      <button type="button" class="wm-primary-button" :disabled="disabled" @click="$emit('work', 'receipt')">{{ selection.batchType.value === 'production' ? '批量完工登记' : '批量收货' }}</button>
    </WarehouseDisabledHint>
    <WarehouseDisabledHint v-else-if="view === 'records'" :disabled="disabled" :reason="reason">
      <button type="button" class="wm-primary-button" :disabled="disabled" @click="$emit('work', selection.batchStage.value)">批量{{ selection.batchStages.value.find(row => row.value === selection.batchStage.value)?.label }}</button>
    </WarehouseDisabledHint>
    <WarehouseDisabledHint v-if="['return', 'other'].includes(selection.batchType.value)" :disabled="readOnly" reason="全部公司仅供查看，请先选择具体公司">
      <button type="button" class="wm-primary-button" :disabled="readOnly" @click="$emit('work', selection.batchType.value)">{{ selection.batchType.value === 'return' ? '批量登记退料' : '批量创建其他入库' }}</button>
    </WarehouseDisabledHint>
  </div>
</template>
