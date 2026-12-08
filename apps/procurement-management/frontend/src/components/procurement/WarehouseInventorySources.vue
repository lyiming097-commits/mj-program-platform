<script setup>
import DataTable from './DataTable.vue';
import { formatStockQuantity } from '../../domain/stock-quantity.js';
defineProps({ item: Object, title: { type: String, default: '全公司库存来源' } });
const columns = [
  {key: 'companyName', label: '公司', width: 180},
  {key: 'warehouseName', label: '仓库', width: 140},
  {key: 'qualifiedOnHand', label: '合格现存', width: 120},
  {key: 'reservedQuantity', label: '仓储锁定', width: 120},
  {key: 'plannedQuantity', label: '采购计划', width: 120},
  {key: 'freeQuantity', label: '可分配库存', width: 120},
  {key: 'allocatable', label: '分配状态', width: 180},
];
</script>
<template>
  <section class="pm-info-section" :aria-label="title">
    <h3>{{ title }}</h3>
    <p v-if="item.planningBlockedReason" class="pm-inline-warning" role="alert">{{ item.planningBlockedReason }}</p>
    <DataTable :rows="item.positions || []" :columns="columns" label="公司与仓库库存明细">
      <template #cell="{row, column, value}">
        <span v-if="column.key === 'allocatable'">{{ row.allocatable ? '参与分配' : `不参与：${row.companyStatus !== '启用' ? '公司停用' : row.warehouseStatus !== '在用' ? '仓库停用' : '物料停用'}` }}</span>
        <span v-else-if="['qualifiedOnHand','reservedQuantity','plannedQuantity','freeQuantity'].includes(column.key)">{{ formatStockQuantity(value) }}</span>
        <span v-else>{{ value }}</span>
      </template>
    </DataTable>
    <p v-if="!(item.positions || []).length" class="pm-muted">仓储物料已匹配，当前没有仓库库存。</p>
  </section>
</template>
