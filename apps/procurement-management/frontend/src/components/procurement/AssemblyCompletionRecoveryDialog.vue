<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { isZeroMoney } from '../../domain/money.js';
import OperationLedgerField from "./OperationLedgerField.vue";


import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { createWorkshopGateway } from '../../data/workshop-gateway.js';
import { createValidationGate } from '../../validation/validation-gate.js';
import { serverFieldErrors } from '../../domain/form-validation.js';

const props = defineProps({ task: Object, state: Object, record: Object, detail: Object, suspended: Boolean,
  command: Function, requestLeave: Function });
const emit = defineEmits(['close', 'saved', 'dirty-change', 'busy-change']);
const gateway = createWorkshopGateway(), validation = createValidationGate();
const busy = ref(false), loading = ref(false), error = ref(''), loadError = ref(''), fieldErrors = ref({});
const options = ref(null);
let generation = 0;
const draft = ref({ operationId: crypto.randomUUID(), expectedVersion: props.detail.taskFlow.taskVersion,
  productId: props.record.productId, splitKey: props.record.splitKey, recordId: props.record.recordId,
  warehouseId: '', unitCost: '', zeroCostConfirmed: false, confirmed: false });
const baseline = ref(JSON.stringify(draft.value));
const dirty = computed(() => busy.value || JSON.stringify(draft.value) !== baseline.value);
const warehouses = computed(() => (options.value?.warehouses || []).map(row => ({ value: String(row.id), label: row.name })));
const zeroCost = computed(() => isZeroMoney(draft.value.unitCost));
const rules = computed(() => [
  { key: 'warehouseId', value: draft.value.warehouseId, required: true, choice: true, label: '目标仓库' },
  { key: 'unitCost', value: draft.value.unitCost, required: true, label: '库存单位成本', money: true },
  { key: 'zeroCostConfirmed', value: draft.value.zeroCostConfirmed || '', required: zeroCost.value,
    message: '零成本入库须明确确认。' },
  { key: 'confirmed', value: draft.value.confirmed || '', required: true,
    message: '请核实该批实物已装配完成且尚未另行办理入库。' },
]);
watch(dirty, value => emit('dirty-change', value), { immediate: true, flush: 'sync' });
watch(busy, value => emit('busy-change', value), { flush: 'sync' });
async function loadOptions() {
  const current = ++generation;
  loading.value = true; loadError.value = '';
  try {
    const { item } = await gateway.read(`tasks/${props.task.id}/assembly-completion-options`);
    if (current !== generation) return;
    if (!item?.companyId || !item.warehouses?.length) throw new Error('未获取到当前账套允许的仓库。');
    options.value = item;
  } catch (cause) { if (current === generation) loadError.value = cause.message || '目标仓库加载失败。'; }
  finally { if (current === generation) loading.value = false; }
}
onMounted(loadOptions);
onBeforeUnmount(() => { generation++; });
function close() {
  if (busy.value) return;
  if (dirty.value && props.requestLeave) props.requestLeave(() => emit('close'));
  else emit('close');
}
async function submit() {
  if (busy.value || loading.value || !options.value || !validation.validate()) return;
  busy.value = true; error.value = ''; fieldErrors.value = {};
  try {
    await props.command('saveAssemblyCompletionInbound', { taskId: props.task.id, ...draft.value,
      unitCost: String(draft.value.unitCost) });
    baseline.value = JSON.stringify(draft.value); emit('saved');
  } catch (cause) {
    fieldErrors.value = serverFieldErrors(cause);
    error.value = cause.message || '补下推失败，已保留填写内容。';
  } finally { busy.value = false; }
}
</script>

<template>
  <BusinessDialog open title="补下推装配入库单" :subtitle="`${record.name} · ${task.number}`" :busy="busy" :suspended="suspended" @close="close">
    <form v-form-validation="{ gate: validation, errors: fieldErrors, rules: () => rules }" class="pm-dialog-form" @submit.prevent="submit">
      <div class="pm-dialog-body"><OperationLedgerField  :model-value="task.accountId" :state="state" readonly/>
        <p>原完成记录：{{record.completedDate}} · {{record.workerName}} · 本批 {{ formatDecimal(record.quantity) }} {{record.unit}}</p>
        <p class="pm-muted">本批已登记装配完成，尚未生成入库单。确认后生成仓储「其他入库」草稿，仓库实际过账后更新入库进度。</p>
        <p v-if="options">入库公司：{{options.companyName}}</p>
        <p v-if="loading" role="status">正在读取目标仓库…</p>
        <p v-if="loadError" class="pm-inline-warning" role="alert">{{loadError}} <button class="pm-link" type="button" @click="loadOptions">重新加载仓库</button></p>
        <ProcurementDisabledHint region :disabled="busy" reason="正在补下推，请稍候。">
          <fieldset class="pm-flow-preparation-fields" :disabled="busy">
            <div class="pm-form-grid">
              <label class="pm-field">目标仓库<PlatformSearchSelect v-validation-field="{ key: 'warehouseId', value: draft.warehouseId, required: true }" v-model="draft.warehouseId" :options="warehouses" :disabled="loading||!options" :required="true" aria-label="目标仓库" :menu-z-index="180"/></label>
              <label class="pm-field">库存单位成本<input data-money="true" v-validation-field="{ key: 'unitCost', value: draft.unitCost }" :value="draft.unitCost" @input="draft.unitCost=$event.target.value;draft.zeroCostConfirmed=false" required type="text" inputmode="decimal" min="0" step="0.000001"/></label>
              <label v-if="zeroCost" class="pm-field"><span><input v-validation-field="{ key: 'zeroCostConfirmed', value: draft.zeroCostConfirmed }" v-model="draft.zeroCostConfirmed" type="checkbox" required/> 确认按零成本入库</span></label>
            </div>
            <label><input v-validation-field="{ key: 'confirmed', value: draft.confirmed }" v-model="draft.confirmed" type="checkbox" required/> 我已核实该批实物已装配完成且尚未另行办理入库</label>
          </fieldset>
        </ProcurementDisabledHint>
        <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
      </div>
      <footer class="pm-dialog-footer">
        <ProcurementDisabledHint :disabled="busy" reason="正在保存，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint>
        <ProcurementDisabledHint :disabled="busy||loading||!options" :reason="busy?'正在保存，请稍候。':'请先加载当前账套的目标仓库。'"><button class="pm-button pm-primary" type="submit" :disabled="busy||loading||!options">{{busy?'正在补下推…':'确认补下推'}}</button></ProcurementDisabledHint>
      </footer>
    </form>
  </BusinessDialog>
</template>
