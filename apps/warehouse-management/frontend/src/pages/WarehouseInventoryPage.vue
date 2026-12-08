<script setup>
import { nextTick, ref } from 'vue';
import { lazyView } from '@/components/common/lazyView.js';
import InventoryAgingDialog from '@/components/inventory/InventoryAgingDialog.vue';
import InventoryReport from '@/components/inventory/reports/InventoryReport.vue';
import WarehouseRecordActions from '@/components/actions/WarehouseRecordActions.vue';
import { usePageInteractionState } from '@/composables/usePageInteractionState.js';
import { inventoryScanPath } from '@/data/warehouseScan.js';
import { loadWarehouseWorkspace, useWarehouseStore } from '@/data/warehouseStore.js';
import { materialBarcode } from '@/data/warehouseSelectors.js';
import { printBarcodeLabel } from '@/utils/warehouseFiles.js';
import { useWarehouseToast } from '@/composables/useWarehouseToast.js';
import { useWarehouseConfirm } from '@/composables/useWarehouseConfirm.js';
import ReportSourceDrawer from '@/components/inventory/reports/ReportSourceDrawer.vue';

const WarehouseActionDialog = lazyView(() => import('@/components/actions/WarehouseActionDialog.vue'));
const emit = defineEmits(['dirty-change', 'busy-change', 'navigate']);
const { state, actions } = useWarehouseStore();
const interaction = usePageInteractionState(emit);
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const actionDialog = ref(null);
const recordActions = ref(null);
const action = ref('');
const actionRecord = ref(null);
const actionPreset = ref(null);
const selected = ref({ kind: '', id: '' });
const agingOpen = ref(false);
const agingActionFocus = ref(null);

function normalizeLegacyViewUrl() {
  const url = new URL(window.location.href);
  if (!url.searchParams.has('view')) return;
  url.searchParams.delete('view');
  window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
}
normalizeLegacyViewUrl();

async function handleResult(result) {
  result = await result;
  if (!result) return;
  feedback.fromResult(result, { successFallback: '库存操作已完成', errorFallback: '库存操作失败' });
}

function openAction(nextAction, record = null, preset = null) {
  if (state.meta.companyId === 'all' && nextAction !== 'scan') {
    feedback.warning('全部公司仅供查看，请先选择具体公司再办理');
    return;
  }
  if (state.workingCount) {
    feedback.info('正在处理另一项操作，请稍后再试');
    return;
  }
  action.value = nextAction;
  actionRecord.value = record;
  actionPreset.value = preset;
}

function closeAction() {
  const focusTarget = agingActionFocus.value;
  action.value = '';
  actionRecord.value = null;
  actionPreset.value = null;
  agingActionFocus.value = null;
  if (focusTarget) {
    void nextTick(() => {
      void nextTick(() => {
        if (focusTarget.isConnected && focusTarget.getClientRects().length) focusTarget.focus();
      });
    });
  }
}

function openDetail(row) {
  if (!row?.id) return;
  selected.value = { kind: 'stock', id: row.id };
}

async function printStock(row) {
  if (state.meta.companyId === 'all') {
    feedback.warning('全部公司仅供查看，请先选择具体公司再打印条码');
    return;
  }
  if (state.workingCount) {
    feedback.info('正在处理另一项操作，请稍后再试');
    return;
  }
  interaction.setBusy('print', true);
  try {
    await loadWarehouseWorkspace(state.meta.companyId, 'barcode');
    const label = {
      companyId: row.companyId,
      companyName: row.companyName,
      code: materialBarcode(row.materialCode),
      type: '物料条码',
      target: `${row.materialCode} · ${row.materialName}`,
      scene: '库存台账',
    };
    if (!printBarcodeLabel(label, {
      rules: state.barcodeRules,
      register: () => actions.recordBarcodePrint(label),
      beforeRegister: () => confirmation.request({
        title: '确认发起条码打印吗？',
        message: '确认后将登记一次条码打印发起，并打开系统打印。',
        confirmText: '确认打印',
        summary: [{ label: '内容', value: label.target }],
      }),
      onConfirmationDone: () => confirmation.release(),
      onResult: handleResult,
      onBusy: value => interaction.setBusy('print', value),
    })) {
      feedback.error('浏览器阻止了打印窗口，请允许弹出窗口后重试。');
    }
  } catch (error) {
    feedback.error(error.message || '条码规则加载失败');
  } finally {
    interaction.setBusy('print', false);
  }
}

function scanResult(result) {
  if (result.kind === 'stock') {
    openDetail(result.record);
    return;
  }
  if (['material', 'batch', 'location'].includes(result.kind)) {
    emit('navigate', { path: inventoryScanPath(result) });
    return;
  }
  selected.value = { kind: result.kind, id: result.record.id };
}

function openAgingTransfer(preset) {
  const { trigger, ...transferPreset } = preset || {};
  openAction('transfer', null, transferPreset);
  agingActionFocus.value = trigger instanceof HTMLElement
    ? trigger
    : document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
}

async function lockStock(row) {
  if (state.meta.companyId === 'all') {
    feedback.warning('全部公司仅供查看，请先选择具体公司再锁定库存');
    return;
  }
  if (state.workingCount) {
    feedback.info('正在处理另一项操作，请稍后再试');
    return;
  }
  const unlocking = row.status === '已锁定';
  if (!(await confirmation.request({
      title: unlocking ? '确认解除库存锁定吗？' : '确认锁定库存吗？',
      message: unlocking ? '确认后将解除当前库存锁定，恢复可用库存。' : '确认后将锁定当前库存余额，影响后续可用库存。',
      tone: 'danger',
      confirmText: unlocking ? '确认解锁' : '确认锁定',
      summary: [{ label: '库存', value: row.materialCode || row.code || row.id }, { label: '仓库', value: row.warehouse || '未提供' }],
    }))) return;
  interaction.setBusy('aging', true);
  try {
    await handleResult(actions.lockStock(row.id));
  } finally {
    interaction.setBusy('aging', false);
    confirmation.release();
  }
}

function discardPendingChanges() {
  actionDialog.value?.discardPendingChanges?.();
  recordActions.value?.discardPendingChanges?.();
  closeAction();
  agingOpen.value = false;
  selected.value = { kind: '', id: '' };
  interaction.reset();
}

defineExpose({ discardPendingChanges });
</script>

<template>
  <div class="wm-page wm-inventory-page">
    <h1 class="sr-only">库存台账</h1>
    <InventoryReport
      :suspended="Boolean(selected.id || action)"
      @open-stock="openDetail"
      @print-stock="printStock"
      @scan="openAction('scan')"
      @adjust="openAction('adjust')"
      @aging="agingOpen = true"
    />
  </div>

  <WarehouseActionDialog v-if="action" :key="action" ref="actionDialog"
    :open="Boolean(action)"
    :action="action"
    :record="actionRecord"
    :preset="actionPreset"
    @close="closeAction"
    @dirty-change="interaction.setDirty('flow', $event)"
    @busy-change="interaction.setBusy('flow', $event)"
    @saved="handleResult"
    @scan-result="scanResult"
  />
  <ReportSourceDrawer v-if="['adjustment', 'initialImport'].includes(selected.kind)" :kind="selected.kind" :id="selected.id" @close="selected = { kind: '', id: '' }" />
  <WarehouseRecordActions v-else ref="recordActions" :kind="selected.kind" :id="selected.id" :suspended="Boolean(action)" @close="selected = { kind: '', id: '' }" @dirty-change="interaction.setDirty('record', $event)" @busy-change="interaction.setBusy('record', $event)" @saved="handleResult" @open-record="scanResult" @scan-result="scanResult" />
  <InventoryAgingDialog :open="agingOpen" :busy="state.workingCount > 0" :suspended="Boolean(action || selected.id)" @close="agingOpen = false" @transfer="openAgingTransfer" @lock="lockStock" @open-detail="openDetail" />
</template>
