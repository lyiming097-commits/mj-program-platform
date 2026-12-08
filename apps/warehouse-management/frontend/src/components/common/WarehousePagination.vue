<script setup>
import { computed } from 'vue';
import { PlatformSelect } from '@platform-ui';
import WarehouseLoadingState from './WarehouseLoadingState.vue';
import WarehouseDisabledHint from './WarehouseDisabledHint.vue';
const props = defineProps({ page: { type: Number, default: 1 }, pageSize: { type: Number, default: 50 }, pageSizes: { type: Array, default: () => [20, 50, 100] }, total: { type: Number, default: 0 }, loading: Boolean, requestKey: { type: [String, Number], default: '' }, loaded: Boolean, error: { type: String, default: '' }, disabled: Boolean, disabledReason: { type: String, default: '' }, showLoading: { type: Boolean, default: true } });
const emit = defineEmits(['update:page', 'update:pageSize', 'retry']);
const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)));
const blockedReason = computed(() => props.loading ? '正在加载列表，请稍候再翻页' : props.disabled ? props.disabledReason || '请先关闭当前详情或完成当前办理' : '');
</script>
<template>
  <div class="wm-pagination" :data-list-loading="loading" :aria-busy="loading">
    <WarehouseLoadingState v-if="showLoading" :active="loading" variant="inline" label="正在加载列表…" :request-key="requestKey" />
    <span v-if="!loading && error" role="alert">{{ loaded ? '刷新失败，当前内容尚未更新：' : '' }}{{ error }} <button type="button" class="wm-link-button" @click="emit('retry')">重试</button></span>
    <span v-else-if="!loading">共 {{ total }} 条</span>
    <label>每页 <WarehouseDisabledHint :disabled="loading || disabled" :reason="blockedReason" label="每页条数"><PlatformSelect :model-value="pageSize" :options="pageSizes.map(value => ({ value, label: value }))" size="compact" :disabled="loading || disabled" aria-label="每页条数" @update:model-value="emit('update:pageSize', Number($event))" /></WarehouseDisabledHint> 条</label>
    <WarehouseDisabledHint  :disabled="loading || disabled || page <= 1" :reason="blockedReason || '当前已是第一页'"><button type="button" class="wm-secondary-button" :disabled="loading || disabled || page <= 1" @click="emit('update:page', page - 1)">上一页</button></WarehouseDisabledHint>
    <span aria-live="polite">第 {{ page }} / {{ pages }} 页</span>
    <WarehouseDisabledHint  :disabled="loading || disabled || page >= pages" :reason="blockedReason || '当前已是最后一页'"><button type="button" class="wm-secondary-button" :disabled="loading || disabled || page >= pages" @click="emit('update:page', page + 1)">下一页</button></WarehouseDisabledHint>
  </div>
</template>
<style scoped>
.wm-pagination { display:flex; align-items:center; flex-wrap:wrap; gap:7px; padding:7px; border-top:1px solid var(--wm-border,#e2e8f0); color:#64748b; font-size:12px; flex-shrink:0; }
.wm-pagination > span:first-child { margin-right:auto; }
.wm-pagination label { display:flex; align-items:center; gap:4px; flex-shrink:0; white-space:nowrap; }
</style>
