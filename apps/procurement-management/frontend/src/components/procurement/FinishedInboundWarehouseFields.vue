<script setup>
import { isZeroMoney } from '../../domain/money.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';

const props = defineProps({ ui: Object });
const options = computed(() => props.ui.inbound.options);
const draft = computed(() => props.ui.draft);
const zero = computed(() => isZeroMoney(draft.value.unitCost));
</script>

<template>
  <section class="pm-stock-call-card" aria-label="自动下推仓库信息">
    <div class="pm-stock-call-heading"><h3>入库目标与成本</h3><span>{{ options?.companyName || '按当前账套的仓储绑定确定公司' }}</span></div>
    <p v-if="ui.inbound.loading" role="status">正在读取仓储目标范围…</p>
    <p v-else-if="ui.inbound.disabledReason" class="pm-inline-warning" role="alert">{{ ui.inbound.disabledReason }}</p>
    <button v-if="!ui.inbound.loading && ui.inbound.disabledReason" type="button" class="pm-button" @click="ui.inbound.refresh">重新读取仓储范围</button>
    <div class="pm-form-grid pm-stock-call-grid">
      <FormField label="目标仓库" required>
        <ProcurementDisabledHint  :disabled="ui.inbound.loading" reason="正在办理或读取数据，请稍候再操作。"><PlatformSearchSelect v-validation-field="{ key: 'warehouseId', value: draft.warehouseId }" v-model="draft.warehouseId" :options="(options?.warehouses || []).map(row => ({ value: String(row.id), label: row.name }))" aria-label="目标仓库" :menu-z-index="180" :disabled="ui.inbound.loading" required /></ProcurementDisabledHint>
      </FormField>
      <FormField label="库存单位成本" required>
        <input data-money="true" v-validation-field="{ key: 'unitCost', value: draft.unitCost }" v-model="draft.unitCost" aria-label="库存单位成本" inputmode="decimal" type="text" required />
      </FormField>
    </div>
    <label v-if="zero" class="pm-stock-call-checkbox"><input v-validation-field="{ key: 'zeroCostConfirmed', value: draft.zeroCostConfirmed }" v-model="draft.zeroCostConfirmed" type="checkbox" required />我已确认本次按零成本登记，仓储确认入库时仍须确认零成本记账</label>
    <p class="pm-stock-call-help">保存后自动下推仓储“其他入库”草稿，可在历史执行登记中查看状态；库存与采购进度以仓储实际入库结果为准。</p>
  </section>
</template>
