<script setup>
import WarehouseFieldLabel from '@/components/common/WarehouseFieldLabel.vue';
import { computed, ref, useId, watch } from 'vue';
import { ChevronDown, ChevronUp } from '@lucide/vue';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';

const props = defineProps({ modelValue: { type: Array, default: () => [] }, warehouses: { type: Array, default: () => [] }, disabled: Boolean, disabledReason: String, required: Boolean });
const emit = defineEmits(['update:modelValue']);
const query = ref(''), page = ref(1), pageSize = ref(20), expanded = ref(false);
const optionsId = `procurement-warehouses-${useId()}`;
const matches = computed(() => {
  const term = query.value.trim().toLocaleLowerCase();
  return props.warehouses.filter(row => !term || `${row.code} ${row.name}`.toLocaleLowerCase().includes(term));
});
const visible = computed(() => matches.value.slice((page.value - 1) * pageSize.value, page.value * pageSize.value));
const unavailable = computed(() => props.modelValue.filter(id => !props.warehouses.some(row => String(row.id) === String(id))));
const selectedNames = computed(() => props.modelValue.map(id => props.warehouses.find(row => String(row.id) === String(id))?.name || '不可用仓库'));
const summary = computed(() => selectedNames.value.length
  ? `${selectedNames.value.slice(0, 2).join('、')}${selectedNames.value.length > 2 ? ` 等 ${selectedNames.value.length} 个仓库` : ''}`
  : '尚未选择收货仓库');
watch([query, pageSize, () => props.warehouses], () => { page.value = 1; });
watch(() => props.required && !props.modelValue.length, missing => { if (missing) expanded.value = true; }, { immediate: true });
function toggle(id, checked) {
  if (props.disabled) return;
  emit('update:modelValue', checked ? [...new Set([...props.modelValue, id])] : props.modelValue.filter(value => value !== id));
}
</script>

<template>
  <fieldset class="wm-procurement-warehouses" :aria-required="required" aria-label="允许收货仓库">
    <legend><WarehouseFieldLabel :required="required">允许收货仓库</WarehouseFieldLabel> · 已选 {{ modelValue.length }} 个</legend>
    <div class="wm-procurement-scope-summary">
      <span :title="selectedNames.join('、') || summary">{{ summary }}</span>
      <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason">
        <button type="button" class="wm-link-button" :disabled="disabled" :aria-expanded="expanded" :aria-controls="optionsId" @click="expanded = !expanded">
          {{ expanded ? '收起仓库选择' : '选择收货仓库' }}<component :is="expanded ? ChevronUp : ChevronDown" class="h-4 w-4" aria-hidden="true" />
        </button>
      </WarehouseDisabledHint>
    </div>
    <div v-show="expanded" :id="optionsId" class="wm-procurement-scope-options">
      <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason">
        <input v-model="query" type="search" aria-label="筛选允许收货仓库" placeholder="按仓库编码或名称筛选" :disabled="disabled" />
      </WarehouseDisabledHint>
      <div class="wm-procurement-warehouse-options">
        <WarehouseDisabledHint v-for="warehouse in visible" :key="warehouse.id" :disabled="disabled" :reason="disabledReason">
          <label class="wm-procurement-option"><input type="checkbox" :checked="modelValue.includes(String(warehouse.id))" :disabled="disabled" @change="toggle(String(warehouse.id), $event.target.checked)" />
            <span class="wm-procurement-option-name">{{ warehouse.name }}<small>{{ warehouse.code }}</small></span>
          </label>
        </WarehouseDisabledHint>
      </div>
      <p v-if="!matches.length">{{ warehouses.length ? '没有符合筛选的仓库。' : '当前公司没有有效仓库，请先维护仓库后再保存绑定。' }}</p>
      <p v-if="unavailable.length" class="wm-form-error">以下已选仓库已停用或不可用，保存前请移除：</p>
      <WarehouseDisabledHint v-for="id in unavailable" :key="id" :disabled="disabled" :reason="disabledReason">
        <label class="wm-procurement-option"><input type="checkbox" checked :disabled="disabled" @change="toggle(id, false)" />不可用仓库 {{ id }}</label>
      </WarehouseDisabledHint>
      <WarehousePagination v-if="matches.length > pageSize" v-model:page="page" v-model:page-size="pageSize" :total="matches.length" :disabled="disabled" :disabled-reason="disabledReason" />
      <p v-else class="wm-procurement-warehouse-count">共 {{ matches.length }} 个仓库</p>
    </div>
  </fieldset>
</template>

<style scoped>
.wm-procurement-warehouses {grid-column:1/-1;min-width:0;margin:0;padding:7px;border:1px solid var(--mj-border);border-radius:7px;}
.wm-procurement-warehouses legend {font-size:13px;}
.wm-procurement-scope-summary {display:flex;align-items:center;gap:7px;min-width:0;}
.wm-procurement-scope-summary>span {display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;min-width:0;flex:1;overflow:hidden;color:var(--mj-muted);font-size:13px;overflow-wrap:anywhere;}
.wm-procurement-scope-summary button {display:inline-flex;align-items:center;white-space:nowrap;flex-shrink:0;gap:4px;}
.wm-procurement-scope-options {margin-top:7px;}
.wm-procurement-warehouse-options {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:7px;margin-block:7px;}
.wm-procurement-warehouses .wm-procurement-option {display:flex;flex-direction:row;align-items:center;gap:7px;font-weight:500;overflow-wrap:anywhere;}
.wm-procurement-warehouses input[type="checkbox"] {width:16px;min-width:16px;height:16px;min-height:16px;flex:none;padding:0;}
.wm-procurement-option-name {min-width:0;font-size:13px;}
.wm-procurement-option-name small {display:block;color:var(--mj-muted);font-size:12px;}
.wm-procurement-warehouse-count {margin:7px 0 0;color:var(--mj-muted);font-size:12px;}
.wm-procurement-warehouses :deep(.wm-pagination label) {flex-direction:row;white-space:nowrap;}
</style>
