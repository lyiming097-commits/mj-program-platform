<script setup>
import {computed} from 'vue';
import WarehouseSelectionHint from '@/components/common/WarehouseSelectionHint.vue';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import WarehouseDatePicker from '@/components/common/WarehouseDatePicker.vue';
import WarehouseLoadingState from '@/components/common/WarehouseLoadingState.vue';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
const props=defineProps({list:{type:Object,required:true}});
const eligible=computed(()=>props.list.rows.value.filter(row=>row.canWork));
const allSelected=computed(()=>eligible.value.length>0&&eligible.value.every(row=>props.list.selected.value.includes(row.recordKey)));
const reason=row=>props.list.loading.value?'正在加载候选单据，请稍候':row.disabledReason||'';
</script>
<template>
  <section class="wm-outbound-batch-candidates wm-movement-form-card">
    <header><h3>可办理单据</h3></header>
    <div class="wm-outbound-batch-query">
      <label><span>单号／来源／物料</span><input v-model="list.draft.q" aria-label="批量出库查询关键词" placeholder="输入单号、来源或物料" @keydown.enter.prevent="list.apply" /></label>
      <label><span>开始日期</span><WarehouseDatePicker v-model="list.draft.dateStart" aria-label="批量出库开始日期" /></label>
      <label><span>结束日期</span><WarehouseDatePicker v-model="list.draft.dateEnd" aria-label="批量出库结束日期" /></label>
      <button type="button" class="wm-secondary-button" @click="list.apply">查询</button>
      <button type="button" class="wm-link-button" @click="list.reset">重置</button>
      <span role="status">已选 {{ list.selectedRows.value.length }} 张，仅选择当前页</span>
    </div>
    <WarehouseLoadingState v-if="list.loading.value" label="正在加载本阶段单据…" />
    <p v-if="list.error.value" class="wm-form-error" role="alert">{{ list.error.value }}</p>
    <WarehouseTableScroll label="批量出库候选单据" min-width="720px">
      <table class="wm-data-table wm-product-style-table wm-outbound-batch-candidate-table">
        <colgroup><col class="wm-batch-select-col" /><col class="wm-batch-document-col" /><col class="wm-batch-status-col" /><col class="wm-batch-count-col" /><col /></colgroup>
        <thead><tr>
        <th><WarehouseSelectionHint :reason="list.loading.value?'正在加载候选单据':eligible.length?'':'当前页没有可办理的单据'" label="全选提示">
          <input type="checkbox" aria-label="全选当前页可办理出库单据" :checked="allSelected" :indeterminate="list.selectedRows.value.length>0&&!allSelected" :disabled="list.loading.value||!eligible.length" @change="list.selectAll($event.target.checked)" /></WarehouseSelectionHint></th>
        <th>单据号／来源</th><th>当前状态</th><th>明细数</th><th>办理条件</th>
      </tr></thead><tbody :aria-busy="list.loading.value">
        <tr v-for="row in list.rows.value" :key="row.recordKey">
          <td><WarehouseSelectionHint :reason="reason(row)" :label="`${row.number} 选择提示`"><input type="checkbox" :aria-label="`选择 ${row.number}`" :checked="list.selected.value.includes(row.recordKey)" :disabled="Boolean(reason(row))" @change="list.toggle(row,$event.target.checked)" /></WarehouseSelectionHint></td>
          <td><strong>{{ row.number }}</strong><small>{{ row.record.sourceDisplay||row.record.taskNo||row.record.salesOrderNo }}</small></td>
          <td>{{ row.status }}</td><td>{{ (row.record.feedingLines||row.record.lines||[]).length }}</td>
          <td>{{ reason(row)||'可办理' }}</td>
        </tr>
        <tr v-if="list.loaded.value&&!list.loading.value&&!list.error.value&&!list.rows.value.length"><td colspan="5">本阶段没有符合条件的单据</td></tr>
      </tbody></table>
    </WarehouseTableScroll>
    <WarehousePagination v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :page-sizes="[20,50,100,200]" :loaded="list.loaded.value" :total="list.total.value" :loading="list.loading.value" :error="list.error.value" @retry="list.reload" />
  </section>
</template>
