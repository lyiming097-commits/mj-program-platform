<script setup>
import { computed, ref, useId } from 'vue';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props=defineProps({result:Object,loading:Boolean,mobile:Boolean,unit:{type:String,default:'条记录'},details:{type:String,default:''}});
const emit=defineEmits(['change']);
const sizes=[20,50,100].map(value=>({value:String(value),label:`每页 ${value}`}));
const summary=computed(()=>`共 ${props.result?.total ?? '—'} ${props.unit}${props.details ? ` · ${props.details}` : ''}`);
const summaryId=`procurement-pagination-summary-${useId()}`;
const tooltipDismissed=ref(false);
</script>
<template>
  <nav class="pm-table-footer pm-workbench-pagination" :class="{'pm-pagination-mobile':mobile}" aria-label="列表分页">
    <span class="pm-workbench-summary" :class="{'is-tooltip-dismissed':tooltipDismissed}" tabindex="0" :aria-describedby="summaryId" @mouseenter="tooltipDismissed=false" @focus="tooltipDismissed=false" @keydown.esc.stop.prevent="tooltipDismissed=true">
      <span class="pm-workbench-summary-text">{{summary}}</span>
      <span :id="summaryId" class="pm-workbench-summary-tooltip" role="tooltip">{{summary}}</span>
    </span>
    <div class="pm-workbench-page-controls">
      <ProcurementFilterControl class="pm-workbench-page-size" disabled-reason="正在加载列表，请稍候。" type="search-select" v-validation-field="{ key: [].join('.'), value: String(result?.pageSize||20) }" :model-value="String(result?.pageSize||20)" :options="sizes" aria-label="每页数量" :clearable="false" :disabled="loading" :size="mobile?'filter':'compact'" @update:model-value="emit('change',{page:1,pageSize:$event})" />
      <ProcurementDisabledHint as="span" class="pm-workbench-page-action" :disabled="loading || !result || result.page<=1" :reason="loading?'正在加载列表。':'当前为第一页。'"><button type="button" class="pm-button pm-small" aria-label="上一页" :disabled="loading || !result || result.page<=1" @click="emit('change',{page:result.page-1})">上一页</button></ProcurementDisabledHint>
      <span class="pm-workbench-page-number" aria-live="polite">{{result?.page||1}} / {{result?.totalPages||1}}</span>
      <ProcurementDisabledHint as="span" class="pm-workbench-page-action" :disabled="loading || !result || result.page>=result.totalPages" :reason="loading?'正在加载列表。':'当前为最后一页。'"><button type="button" class="pm-button pm-small" aria-label="下一页" :disabled="loading || !result || result.page>=result.totalPages" @click="emit('change',{page:result.page+1})">下一页</button></ProcurementDisabledHint>
    </div>
  </nav>
</template>
<style scoped>
.pm-workbench-pagination.pm-table-footer {
  --pm-pagination-control-height: 30px;
  --pm-pagination-size-width: 112px;
  --pm-pagination-gap: 8px;
  --pm-pagination-padding-block: 5px;
  --pm-pagination-padding-inline: 10px;
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) max-content;
  align-items: center;
  gap: var(--pm-pagination-gap);
  min-height: 0;
  padding: var(--pm-pagination-padding-block) var(--pm-pagination-padding-inline);
}
.pm-workbench-summary { min-width:0;outline-offset:2px; }
.pm-workbench-summary-text { display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap; }
.pm-workbench-summary-tooltip {
  display: none;
  position: absolute;
  bottom: 100%;
  left: var(--pm-pagination-padding-inline);
  z-index: var(--mj-layer-sticky, 10);
  width: max-content;
  max-width: calc(100% - 2 * var(--pm-pagination-padding-inline));
  padding: var(--pm-pagination-padding-block) var(--pm-pagination-gap);
  border: 1px solid var(--mj-border);
  border-radius: 6px;
  background: var(--mj-surface, #fff);
  color: var(--mj-text);
  white-space: normal;
  overflow-wrap: anywhere;
}
.pm-workbench-summary:not(.is-tooltip-dismissed):is(:hover,:focus-within) .pm-workbench-summary-tooltip { display:block; }
.pm-workbench-page-controls { display:flex;flex-wrap:nowrap;gap:var(--pm-pagination-gap);align-items:center;min-width:0;white-space:nowrap; }
.pm-workbench-page-size { display:inline-flex;flex:0 0 var(--pm-pagination-size-width);width:var(--pm-pagination-size-width);min-width:0; }
.pm-workbench-page-size :deep(:is(.platform-table-filter,.platform-search-select)) { width:100%;min-width:0; }
.pm-workbench-page-action { display:inline-flex;flex:0 0 auto; }
.pm-workbench-page-action .pm-button { height:var(--pm-pagination-control-height);min-height:var(--pm-pagination-control-height);padding-block:0; }
.pm-workbench-page-number { flex:0 0 auto;font-variant-numeric:tabular-nums; }
.pm-workbench-pagination.pm-pagination-mobile { --pm-pagination-control-height:44px; --mj-filter-height:44px; grid-template-columns:minmax(0,1fr); }
.pm-pagination-mobile .pm-workbench-page-controls { justify-content:space-between;gap:4px; }
.pm-pagination-mobile .pm-workbench-page-size { --mj-filter-height:44px; }
</style>
