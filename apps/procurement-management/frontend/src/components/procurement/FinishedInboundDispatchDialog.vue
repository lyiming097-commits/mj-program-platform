<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { isZeroMoney } from '../../domain/money.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { computed, reactive } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import BusinessDialog from './BusinessDialog.vue';
import FormField from './FormField.vue';
import { useFinishedInboundDispatch } from '../../composables/useFinishedInboundDispatch.js';

const props = defineProps({ task: Object, registration: Object, product: Object, suspended: Boolean, requestLeave: Function });
const emit = defineEmits(['close', 'dirty-change', 'reload']);
const ui = reactive(useFinishedInboundDispatch(props, emit));
const statuses = { queued: '等待下推', running: '正在下推', retry_wait: '等待重试核对', failed: '下推失败', succeeded: '已下推' };
const warehouse = computed(() => ui.info?.dispatch?.warehouse);

const zero = computed(() => isZeroMoney(ui.draft.unitCost));
</script>

<template>
  <BusinessDialog open title="成品入库下推仓库" :subtitle="task.number" :busy="ui.busy" :suspended="suspended" @close="ui.close">
    <form v-form-validation="{ gate: ui.validation, errors: ui.fieldErrors }" class="pm-dialog-form" @submit.prevent="ui.submit">
      <div class="pm-dialog-body">
        <dl class="pm-fields-grid">
          <div><dt>产品</dt><dd>{{ product.name }} · {{ product.code }}</dd></div>
          <div><dt>登记数量</dt><dd>{{ formatDecimal(registration.quantity) }} {{ product.unit }}</dd></div>
          <div><dt>登记日期</dt><dd>{{ registration.registeredDate }}</dd></div>
          <div><dt>经办人</dt><dd>{{ registration.handlerName }}</dd></div>
          <div><dt>目标公司</dt><dd>{{ ui.info?.options?.companyName || ui.info?.dispatch?.payload.companyName || '—' }}</dd></div>
        </dl>
        <p v-if="!ui.info && ui.busy" role="status">正在读取仓储目标范围…</p>
        <ProcurementDisabledHint  :disabled="ui.locked || !ui.info || Boolean(ui.info.disabledReason)" reason="仓储目标尚未就绪或正在下推，请核对下推状态。" region><fieldset class="pm-flow-preparation-fields" :disabled="ui.locked || !ui.info || Boolean(ui.info.disabledReason)">
          <div class="pm-form-grid">
            <FormField label="目标仓库" required>
              <PlatformSearchSelect v-validation-field="{ key: 'warehouseId', value: ui.draft.warehouseId }" v-if="!ui.locked || ui.uncertain" v-model="ui.draft.warehouseId" :disabled="ui.locked" :options="(ui.info?.options?.warehouses || []).map(row => ({value: row.id, label: row.name}))" aria-label="目标仓库" :menu-z-index="220" required />
              <output v-else>{{ warehouse?.warehouseName || ui.draft.warehouseName || '—' }}</output>
            </FormField>
            <FormField v-slot="{ invalid, describedby }" label="库存单位成本" required >
              <input data-money="true" v-validation-field="{ key: 'unitCost', value: ui.draft.unitCost }" v-model="ui.draft.unitCost" aria-label="库存单位成本" inputmode="decimal" type="text" required :aria-invalid="invalid" :aria-describedby="describedby" />
            </FormField>
          </div>
          <label v-if="zero" class="pm-stock-call-checkbox"><input v-validation-field="{ key: 'zeroCostConfirmed', value: ui.draft.zeroCostConfirmed }" v-model="ui.draft.zeroCostConfirmed" type="checkbox" required />我已确认本次按零成本登记，仓储确认入库时仍须确认零成本记账</label>
          <FormField label="入库备注"><textarea v-validation-field="{ key: 'note', value: ui.draft.note }" v-model="ui.draft.note" aria-label="入库备注" rows="3" maxlength="10000" /></FormField>
        </fieldset></ProcurementDisabledHint>
        <p class="pm-muted">生成其他入库草稿；仓储核验、上架并确认实际入库后更新采购进度。</p>
        <section v-if="ui.info?.dispatch" aria-label="成品入库下推状态" class="pm-info-section">
          <strong>{{ statuses[ui.info.dispatch.status] }}</strong>
          <p v-if="warehouse?.documentNumber">仓储单号：{{ warehouse.documentNumber }} · {{ warehouse.status }}</p>
          <p v-if="warehouse?.postedQuantity != null">实际入库：{{ formatDecimal(warehouse.postedQuantity) }} {{ product.unit }}</p>
          <p v-if="ui.info.dispatch.error" class="pm-inline-warning" role="alert">{{ ui.info.dispatch.error }}</p>
        </section>
        <p v-if="ui.info?.disabledReason" class="pm-inline-warning" role="alert">{{ ui.info.disabledReason }}</p>
        <p v-if="ui.error" class="pm-inline-warning" role="alert">{{ ui.error }}</p>
      </div>
      <footer class="pm-dialog-footer">
        <ProcurementDisabledHint  :disabled="ui.busy" reason="正在办理或读取数据，请稍候再操作。"><button type="button" class="pm-button" :disabled="ui.busy" @click="ui.close">关闭</button></ProcurementDisabledHint>
        <ProcurementDisabledHint  :disabled="ui.busy" reason="正在办理或读取数据，请稍候再操作。"><button type="button" class="pm-button" :disabled="ui.busy" @click="ui.refresh">刷新状态</button></ProcurementDisabledHint>
        <ProcurementDisabledHint v-if="!ui.active && ui.info?.dispatch?.status !== 'succeeded'" :disabled="ui.busy || !ui.info || Boolean(ui.info.disabledReason)" reason="仓储目标尚未就绪或正在下推，请核对下推状态。"><button  type="submit" class="pm-button pm-primary" :disabled="ui.busy || !ui.info || Boolean(ui.info.disabledReason)">{{ ui.uncertain ? '核对原下推请求' : '确认下推仓库' }}</button></ProcurementDisabledHint>
      </footer>
    </form>
  </BusinessDialog>
</template>
