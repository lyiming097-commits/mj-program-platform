<script setup>
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed } from 'vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import WarehouseLoadingState from './WarehouseLoadingState.vue';

const props = defineProps({ busy: Boolean, label: { type: String, default: '正在处理…' } });
const { state, actions } = useWarehouseStore();
const phase = computed(() => state.operation?.phase);
const active = computed(() => Boolean(props.busy || phase.value === 'refreshing' || state.refreshRequired));
</script>

<template>
  <div v-if="active" class="wm-operation-feedback">
    <WarehouseLoadingState :active="busy || phase === 'refreshing'" variant="inline" instant :request-key="state.operation?.id" :submission="Boolean(phase)"
      :label="phase === 'refreshing' ? '提交已成功，正在刷新数据…' : label" />
    <div v-if="state.refreshRequired" class="wm-refresh-recovery" role="alert">
      <span>操作已成功，数据尚未更新。{{ state.refreshError }}</span>
      <WarehouseDisabledHint  :disabled="state.workingCount > 0" :reason="'正在提交或刷新业务数据，请稍候'"><button type="button" class="wm-link-button" :disabled="state.workingCount > 0" @click="actions.reloadData()">重新加载数据</button></WarehouseDisabledHint>
    </div>
  </div>
</template>
