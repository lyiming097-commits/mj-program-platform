<script setup>
import { disabledRegion as vDisabledRegion } from '@/utils/disabledRegion.js';
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import { recordRow as vRecordRow } from '@/utils/recordRow.js';
import WarehouseStatusBadge from '@/components/common/WarehouseStatusBadge.vue';
import WarehouseTableScroll from '@/components/common/WarehouseTableScroll.vue';
defineProps({ loading: Boolean, error: String, companies: { type: Array, required: true }, busy: Boolean });
const emit = defineEmits(['edit', 'toggle', 'delete']);
</script>

<template>
  <WarehouseTableScroll label="公司管理" min-width="650px">
    <table v-disabled-region="{ disabled: loading, reason: '正在加载数据，请稍候' }" class="wm-data-table wm-settings-data-table wm-company-table">
      <colgroup><col class="wm-company-code" /><col /><col class="wm-company-short-name" /><col class="wm-company-state" /><col class="wm-company-actions-column" /></colgroup>
      <thead><tr><th scope="col">公司编码</th><th scope="col">公司名称</th><th scope="col">简称</th><th scope="col">状态</th><th scope="col">操作</th></tr></thead>
      <tbody :inert="loading ? true : undefined" :aria-busy="loading">
        <tr v-for="company in companies" :key="company.id"
          v-record-row="{ open: () => emit('edit', company), disabled: busy || loading, reason: busy ? '正在处理当前操作，请稍候' : '正在加载数据，请稍候' }">
          <td>{{ company.code }}</td><td>{{ company.name }}</td><td>{{ company.shortName || '—' }}</td>
          <td><WarehouseStatusBadge :status="company.status" /></td>
          <td><div class="wm-row-actions">
            <WarehouseDisabledHint :disabled="busy || loading" :reason="busy ? '正在处理当前操作，请稍候' : '正在加载数据，请稍候'">
              <button type="button" class="wm-link-button" :disabled="busy || loading" @click="emit('edit', company)">编辑</button>
            </WarehouseDisabledHint>
            <WarehouseDisabledHint :disabled="busy || loading" :reason="busy ? '正在处理当前操作，请稍候' : '正在加载数据，请稍候'">
              <button type="button" class="wm-link-button wm-company-toggle" :disabled="busy || loading" @click="emit('toggle', company)">{{ company.status === '停用' ? '启用' : '停用' }}</button>
            </WarehouseDisabledHint>
            <WarehouseDisabledHint :disabled="busy || loading" :reason="busy ? '正在处理当前操作，请稍候' : '正在加载数据，请稍候'">
              <button type="button" class="wm-link-button wm-company-delete" :disabled="busy || loading" @click="emit('delete', company)">删除</button>
            </WarehouseDisabledHint>
          </div></td>
        </tr>
        <tr v-if="!loading && !error && !companies.length"><td colspan="5" class="wm-table-empty">暂无公司</td></tr>
      </tbody>
    </table>
  </WarehouseTableScroll>
</template>

<style scoped>
.wm-company-table {table-layout:fixed;width:100%;}
.wm-company-code {width:150px;}
.wm-company-short-name {width:110px;}
.wm-company-state {width:76px;}
.wm-company-actions-column {width:150px;}
.wm-company-table td {white-space:normal;overflow-wrap:anywhere;}
.wm-company-table thead th {position:sticky;top:0;z-index:2;background:var(--mj-surface-soft);}
.wm-company-table thead th:last-child {z-index:3;}
.wm-company-table .wm-company-toggle {color:var(--mj-body);}
.wm-company-table .wm-company-delete {color:var(--mj-danger,#dc2626);}
</style>
