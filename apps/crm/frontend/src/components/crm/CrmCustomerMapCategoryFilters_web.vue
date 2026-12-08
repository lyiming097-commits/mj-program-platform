<script setup>
import { computed, useId } from 'vue';
import CrmSearchableSelect from './CrmSearchableSelect.vue';

const props = defineProps({
  categories: { type: Array, default: () => [] },
  level1Id: { type: String, default: '' },
  level2Id: { type: String, default: '' },
  loading: Boolean,
  error: { type: String, default: '' },
  countsReady: Boolean,
});
const emit = defineEmits(['select-level1', 'select-level2', 'retry']);
const groupId = useId();
const children = computed(() => props.categories.find(row => row.id === props.level1Id)?.children || []);
const countLabel = row => props.countsReady ? row.count.toLocaleString('zh-CN') : '—';
const childOptions = computed(() => children.value.map(row => ({ value: row.id, label: `${row.name}（${countLabel(row)}）` })));
</script>

<template>
  <div class="map-category-filters" aria-label="客户地图分类筛选" :aria-busy="loading">
    <div class="map-category-top">
      <div class="map-category-group" role="radiogroup" aria-label="一级分类" aria-required="true">
        <span class="map-category-caption" aria-hidden="true">一级分类<span class="map-category-required">*</span></span>
        <div class="map-category-options">
          <label v-for="row in categories" :key="row.id" class="map-category-choice" :class="{ 'is-selected': level1Id === row.id }">
            <input type="radio" :name="`${groupId}-level1`" :value="row.id" :checked="level1Id === row.id" required
              :aria-label="`${row.name}，${countsReady ? row.count + ' 家' : '数量待加载'}`" @change="emit('select-level1', row.id)" />
            <span>{{ row.name }}</span><span class="map-category-count" aria-hidden="true">{{ countLabel(row) }}</span>
          </label>
          <span v-if="!categories.length" class="map-category-empty" role="status">{{ loading ? '分类加载中…' : error ? '分类暂不可用' : '暂无一级分类' }}</span>
        </div>
      </div>
      <div class="map-category-actions"><slot name="actions" /></div>
    </div>
    <div class="map-category-group map-category-secondary">
      <span class="map-category-caption" aria-hidden="true">二级分类<span class="map-category-required">*</span></span>
      <CrmSearchableSelect v-if="children.length" :key="level1Id" class="map-category-select"
        :model-value="level2Id" :options="childOptions" :clearable="false" :disabled="loading"
        aria-label="客户地图二级分类" placeholder="请选择二级分类" search-placeholder="搜索二级分类" empty-text="无匹配分类"
        @update:model-value="emit('select-level2', $event)" />
      <span v-else class="map-category-empty" role="status">{{ loading ? '分类加载中…' : level1Id ? '该一级分类暂无二级分类' : '暂无可选二级分类' }}</span>
    </div>
    <div v-if="error" class="map-category-error" role="alert">
      <span>{{ error }}</span><button type="button" :disabled="loading" @click="emit('retry')">重新加载分类</button>
    </div>
  </div>
</template>

<style scoped>
.map-category-filters { flex-shrink: 0; min-width: 0; border-bottom: 1px solid #e2e8f0; padding: 8px 12px; background: #fff; }
.map-category-top { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 8px 12px; margin-bottom: 8px; }
.map-category-top > .map-category-group { flex: 1 1 420px; }
.map-category-group { display: flex; align-items: flex-start; gap: 8px; min-width: 0; }
.map-category-secondary { align-items: center; }
.map-category-select { flex: 1; min-width: 0; }
.map-category-caption { display: inline-flex; align-items: center; gap: 3px; flex: none; min-height: var(--mj-choice-height, 26px); color: #64748b; font-size: 12px; font-weight: 500; }
.map-category-required { color: #dc2626; }
.map-category-options { display: flex; flex: 1; flex-wrap: wrap; min-width: 0; gap: var(--mj-choice-gap, 6px); }
.map-category-choice { position: relative; display: inline-flex; align-items: center; gap: 6px; min-height: var(--mj-choice-height, 26px); max-width: 100%; padding: 3px 8px; border: 1px solid var(--mj-choice-border, #cbd5e1); border-radius: var(--mj-choice-radius, 6px); background: #fff; color: #475569; font-size: var(--mj-choice-font-size, 12px); line-height: 18px; cursor: pointer; }
.map-category-choice:hover { border-color: #93c5fd; background: #f8fafc; }
.map-category-choice.is-selected { border-color: #60a5fa; background: #eff6ff; color: #1d4ed8; font-weight: 600; }
.map-category-choice:focus-within { outline: 2px solid #2563eb; outline-offset: 2px; }
.map-category-choice input { position: absolute; width: 1px; height: 1px; margin: -1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.map-category-count { flex-shrink: 0; min-width: 16px; border-radius: 3px; padding: 0 4px; background: #f1f5f9; color: #64748b; text-align: center; font-variant-numeric: tabular-nums; font-size: 11px; }
.is-selected .map-category-count { background: #dbeafe; color: #1d4ed8; }
.map-category-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; margin-left: auto; }
.map-category-empty { display: flex; align-items: center; min-height: 26px; color: #64748b; font-size: 12px; }
.map-category-error { display: flex; align-items: center; gap: 8px; margin-top: 8px; color: #b91c1c; font-size: 12px; }
.map-category-error button { color: #1d4ed8; text-decoration: underline; }
</style>
