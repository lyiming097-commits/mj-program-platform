<script setup>
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { recordRow as vRecordRow } from "@/utils/recordRow.js";
import { computed } from "vue";
import { usePagedWarehouseList } from '@/composables/usePagedWarehouseList.js';
import WarehousePagination from '@/components/common/WarehousePagination.vue';
import { useWarehouseStore } from "@/data/warehouseStore.js";
import MovementDialog from "@/components/movements/MovementDialog.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import WarehouseTableScroll from "@/components/common/WarehouseTableScroll.vue";
import { quantityGroups } from "@/data/warehouseSelectors.js";
import { formatNumber, formatQuantityGroups } from "@/utils/formatters.js";

const props = defineProps({ kind: { type: String, default: "" }, suspended: Boolean });
const emit = defineEmits(["close", "open-record"]);
const { state } = useWarehouseStore();
const list=usePagedWarehouseList(()=>`overview:today:${props.kind}`,'operations/movement-records',()=>({direction:props.kind,
  filters:JSON.stringify({dateStart:state.meta.businessDate,dateEnd:state.meta.businessDate})}),{enabled:()=>Boolean(props.kind),direction:()=>props.kind});
const rows = list.rows;
const quantities = computed(() => list.result.value.summary.byUnit || []);
</script>

<template>
  <MovementDialog :open="Boolean(kind)" :suspended="suspended" :title="kind === 'inbound' ? '今日入库明细' : '今日出库明细'" @close="emit('close')">
    <p class="wm-detail-note">{{ state.meta.businessDate }} · {{ list.result.value.pagination.total }} 单 · {{ formatQuantityGroups(quantities) }} · 包含当日各状态单据</p>
    <WarehouseTableScroll label="今日单据明细" min-width="950px"><table class="wm-data-table"><thead><tr><th>单据号</th><th>业务类型</th><th>日期</th><th>{{ kind === 'inbound' ? '往来方' : '去向' }}</th><th>仓库</th><th>物料种类</th><th>数量</th><th>状态</th></tr></thead><tbody>
      <tr v-for="row in rows" :key="row.recordKey" v-record-row="{ open: () => emit('open-record', { kind: row.kind || kind, record: row }), disabled: list.result.value.loading || suspended , reason: (list.result.value.loading ? ('正在加载列表，请稍候') : ('请先完成或关闭上层窗口')) }"><td><button type="button" class="wm-link-button" @click="emit('open-record', { kind:row.kind || kind, record: row })">{{ row.number }}</button><small class="block text-slate-500">{{ row.companyName }}</small></td><td>{{ row.type }}</td><td><WarehouseTime :value="row.date || row.planDate" precision="date" /></td><td>{{ kind === 'inbound' ? row.party : row.target }}</td><td>{{ row.warehouse }}</td><td>{{ row.items.length }}</td><td>{{ formatNumber(row.quantity) }}</td><td><WarehouseStatusBadge :status="row.status" /></td></tr>
      <tr v-if="!rows.length"><td colspan="8" class="wm-table-empty">今日暂无单据</td></tr>
    </tbody></table></WarehouseTableScroll>
    <WarehousePagination :request-key="list.result.value.ticket" :loaded="list.result.value.hasResult" v-model:page="list.page.value" v-model:page-size="list.pageSize.value" :total="list.result.value.pagination.total" :loading="list.result.value.loading" :error="list.result.value.error" @retry="list.reload()" />
    <template #footer="{ requestClose }"><button type="button" class="wm-secondary-button" @click="requestClose">关闭</button></template>
  </MovementDialog>
</template>
