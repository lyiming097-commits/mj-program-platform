<script setup>
import {computed, ref} from 'vue';
import {ChevronDown, ChevronRight} from '@lucide/vue';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import WarehouseLoadingState from '@/components/common/WarehouseLoadingState.vue';
import {useMaterialCategories} from '@/composables/useMaterialCategories.js';
import {categoryTreeRows} from '@/data/materialCategories.js';
const props = defineProps({modelValue:{type:String,default:''}, busy:Boolean});
const emit = defineEmits(['update:modelValue']);
const {nodes, loading, error, reload} = useMaterialCategories();
const expanded = ref(new Set()), search = ref('');
const panelOpen = ref(window.matchMedia('(min-width:1200px)').matches);
const rows = computed(() => categoryTreeRows(nodes.value, expanded.value, search.value));
const selectedLabel = computed(() => {
  if (props.modelValue === 'uncategorized') return '待归类';
  if (!props.modelValue) return '全部物料';
  const row = nodes.value.find(item => String(item.id) === String(props.modelValue));
  return row ? row.name : '当前分类';
});
function toggle(id) { const next = new Set(expanded.value); next.has(id) ? next.delete(id) : next.add(id); expanded.value=next; }
</script>
<template>
  <details class="wm-category-tree" :open="panelOpen" @toggle="panelOpen=$event.target.open">
    <summary>物料分类</summary>
    <div class="wm-category-tree-body">
      <label class="wm-filter-field"><input v-model="search" type="search" aria-label="搜索物料分类" placeholder="搜索科目名称或路径" /></label>
      <div class="wm-category-tree-tools"><button type="button" class="wm-link-button" @click="expanded=new Set(nodes.map(row=>row.id))">全部展开</button><button type="button" class="wm-link-button" @click="expanded=new Set()">全部收起</button></div>
      <div class="wm-category-tree-summary" aria-live="polite"><span>当前筛选：{{ selectedLabel }}</span><span v-if="search">显示 {{ rows.length }} 项</span></div>
      <WarehouseLoadingState :active="loading" instant variant="inline" label="正在读取分类…" />
      <p v-if="error" role="alert">{{ error }} <button type="button" class="wm-link-button" @click="reload">重试</button></p>
      <WarehouseDisabledHint :disabled="busy" reason="正在处理当前设置，请稍候" region>
      <nav aria-label="物料分类树">
        <button v-for="[value,label] in [['','全部物料'],['uncategorized','待归类']]" :key="value" type="button" class="wm-category-tree-option" :aria-current="modelValue===value ? 'true' : undefined" :disabled="busy" @click="emit('update:modelValue',value)">{{ label }}</button>
        <div v-for="row in rows" :key="row.id" class="wm-category-tree-row" :style="{'--depth':row.depth}" :title="row.path">
          <button v-if="row.hasChildren" type="button" class="wm-icon-button" :aria-label="`${expanded.has(row.id)?'收起':'展开'}分类 ${row.name}`" :aria-expanded="Boolean(search || expanded.has(row.id))" @click="toggle(row.id)"><component :is="search || expanded.has(row.id) ? ChevronDown : ChevronRight" :size="14" /></button><span v-else class="wm-category-tree-spacer" />
          <button type="button" class="wm-category-tree-option" :aria-current="modelValue===row.id ? 'true' : undefined" :disabled="busy" @click="emit('update:modelValue',row.id)"><span>{{ row.name }}</span><small v-if="!row.effectiveActive">停用</small></button>
        </div>
        <p v-if="!loading && !error && !rows.length" class="wm-category-tree-empty">{{ search ? '没有匹配的分类，请调整搜索条件' : '暂无来源科目分类' }}</p>
      </nav>
      </WarehouseDisabledHint>
    </div>
  </details>
</template>
<style scoped>
.wm-category-tree{min-width:0;min-height:0;max-height:100%;overflow:auto;border:1px solid #e2e8f0;border-radius:8px;background:#fff}.wm-category-tree summary{padding:7px;cursor:pointer;font-weight:600}.wm-category-tree-body{padding:7px;display:flex;flex-direction:column;gap:7px}.wm-category-tree-body input{min-width:0;width:100%}.wm-category-tree-tools{display:flex;gap:7px;flex-wrap:wrap}.wm-category-tree-summary{display:flex;justify-content:space-between;gap:7px;color:#64748b;font-size:12px}.wm-category-tree-summary span:last-child{color:#2563eb;font-variant-numeric:tabular-nums}.wm-category-tree-empty{margin:0;border:1px dashed #cbd5e1;border-radius:7px;padding:12px;color:#64748b;font-size:12px;line-height:18px}.wm-category-tree-row{display:flex;align-items:center;padding-left:calc(var(--depth)*12px);min-width:0}.wm-category-tree-row .wm-icon-button{width:24px;min-width:24px;height:28px;min-height:28px;padding:2px}.wm-category-tree-option{display:flex;gap:7px;align-items:center;min-width:0;flex:1;text-align:left;border:0;border-radius:8px;background:transparent;color:#475569;padding:7px;cursor:pointer}.wm-category-tree-option[aria-current=true]{background:#eff6ff;color:#1d4ed8}.wm-category-tree-option:hover{background:#f1f5f9}.wm-category-tree-option span{overflow-wrap:anywhere}.wm-category-tree-spacer{width:24px;flex-shrink:0}.wm-category-tree-actions{display:flex}.wm-category-tree-option small{font-size:12px;color:#b45309}
.wm-category-tree>summary{position:sticky;top:0;z-index:1;background:var(--mj-surface)}
.wm-category-tree-tools button{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}
@media(min-width:1200px){.wm-category-tree>summary{pointer-events:none;list-style:none}.wm-category-tree:not([open])>.wm-category-tree-body{display:flex}}
</style>
