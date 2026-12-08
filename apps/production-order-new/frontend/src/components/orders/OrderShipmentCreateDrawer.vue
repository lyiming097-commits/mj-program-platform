<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, reactive, ref } from 'vue';
import { CheckCircle2, Loader2, Save, Truck, X } from '@lucide/vue';

import { createCrmShipment } from '@/api/crmParityApi';
import { useDialogFocus } from '@/composables/useDialogFocus';
import { loadLoginSession } from '@/session';

const props = defineProps({
  contract: { type: Object, required: true },
  source: { type: Object, required: true },
});

const emit = defineEmits(['close', 'saved']);

const drawerRef = ref(null);
const discardDialogRef = ref(null);
const discardConfirmOpen = ref(false);
const saving = ref(false);
const error = ref('');
const savedShipment = ref(null);
const completeButtonRef = ref(null);
const actualFreightInputRef = ref(null);

function currentUserName() {
  const session = loadLoginSession() || {};
  return String(
    session.actorName
      || session.name
      || session.nick
      || session.actorUserId
      || session.userId
      || '',
  ).trim();
}

function today() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function quantity(value) {
  return number(value).toLocaleString('zh-CN', { maximumFractionDigits: 3 });
}

function text(value) {
  return String(value ?? '').trim() || '-';
}

function deliveryAddress(source) {
  const details = source?.contractDetails || source?.details || {};
  const delivery = details?.delivery || {};
  return String(delivery?.address || '').trim();
}

function buildItems(source) {
  return (Array.isArray(source?.shipmentProducts) ? source.shipmentProducts : []).map((item) => ({
    productLineId: String(item?.splitProductLineId || item?.productLineId || '').trim(),
    productId: item?.productId || '',
    kingdeeCode: item?.kingdeeCode || '',
    productName: item?.productName || '',
    specModel: item?.specModel || item?.specification || '',
    brandModel: item?.brandModel || '',
    unit: item?.unit || '',
    sourceContractProductName: item?.sourceContractProductName || '',
    splitQuantity: number(item?.splitQuantity ?? item?.contractQuantity),
    shippedQuantity: number(item?.shippedQuantity),
    remainingQuantity: number(item?.remainingQuantity),
    selected: false,
    quantity: '',
  })).filter(item => item.productLineId);
}

const form = reactive({
  shipmentDate: today(),
  logisticsCompany: '',
  trackingNo: '',
  actualFreight: '',
  registrar: currentUserName(),
  deliveryAddress: deliveryAddress(props.source),
  note: '',
  items: buildItems(props.source),
});

const initialState = JSON.stringify(form);
const formChanged = computed(() => !savedShipment.value && JSON.stringify(form) !== initialState);
const selectedRows = computed(() => form.items.filter(item => item.selected));
const selectedItemCount = computed(() => selectedRows.value.length);
const selectedQuantity = computed(() => selectedRows.value.reduce(
  (sum, item) => sum + number(item.quantity),
  0,
));
const productNameCounts = computed(() => form.items.reduce((counts, item) => {
  const name = String(item.productName || '拆单产品').trim();
  counts.set(name, (counts.get(name) || 0) + 1);
  return counts;
}, new Map()));
const projectName = computed(() => String(
  props.source?.name || props.source?.projectName || props.contract?.name || props.contract?.projectName || '',
).trim());
const contractNo = computed(() => String(props.source?.contractNo || props.contract?.contractNo || '').trim());

function hasPendingChanges() {
  return Boolean(saving.value || formChanged.value);
}

defineExpose({ hasPendingChanges });

const { handleKeydown: handleDrawerKeydown } = useDialogFocus(drawerRef, {
  initialSelector: '[data-dialog-close]',
  onEscape: requestClose,
  lockScroll: true,
});

const { handleKeydown: handleDiscardKeydown } = useDialogFocus(discardDialogRef, {
  open: discardConfirmOpen,
  initialSelector: '[data-discard-cancel]',
  onEscape: () => { discardConfirmOpen.value = false; },
});

function toggleProduct(row) {
  error.value = '';
  row.quantity = row.selected ? row.remainingQuantity : '';
}

function productControlName(row) {
  const name = String(row.productName || '拆单产品').trim();
  if ((productNameCounts.value.get(name) || 0) <= 1) return name;
  const detail = String(row.kingdeeCode || row.specModel || row.productLineId || '').trim();
  return detail ? `${name}（${detail}）` : name;
}

function applySavedQuantities(saved) {
  const shippedByLine = new Map((Array.isArray(saved?.items) ? saved.items : []).map((item) => [
    String(item?.splitProductLineId || item?.productLineId || '').trim(),
    number(item?.shippedQuantity ?? item?.quantity),
  ]));
  for (const row of form.items) {
    const shippedNow = shippedByLine.get(row.productLineId) || 0;
    if (shippedNow <= 0) continue;
    row.shippedQuantity = Math.round((row.shippedQuantity + shippedNow) * 1000) / 1000;
    row.remainingQuantity = Math.max(
      0,
      Math.round((row.remainingQuantity - shippedNow) * 1000) / 1000,
    );
  }
}

function validationMessage() {
  if (!form.shipmentDate) return '请选择发货日期';
  const actualFreight = String(form.actualFreight ?? '').trim();
  const actualFreightValidity = actualFreightInputRef.value?.validity;
  if (
    actualFreightValidity?.badInput
    || actualFreightValidity?.rangeUnderflow
    || actualFreightValidity?.stepMismatch
    || (
      actualFreight
      && (
      !/^\d+(\.\d{1,2})?$/.test(actualFreight)
      || !Number.isFinite(Number(actualFreight))
      || Number(actualFreight) < 0
      )
    )
  ) {
    return '实际运费必须为大于等于0的有效金额，且最多保留两位小数';
  }
  if (!selectedRows.value.length) return '请至少选择一个拆单产品';
  for (const row of selectedRows.value) {
    const value = String(row.quantity ?? '').trim();
    if (!/^\d+(\.\d{1,3})?$/.test(value) || number(value) <= 0) {
      return `${row.productName || '拆单产品'}的本次发货数量必须大于0，且最多保留三位小数`;
    }
    if (number(value) > row.remainingQuantity) {
      return `${row.productName || '拆单产品'}的本次发货数量超过待发数量${quantity(row.remainingQuantity)}`;
    }
  }
  return '';
}

function requestClose() {
  if (saving.value) return;
  if (savedShipment.value) {
    emit('close');
    return;
  }
  if (formChanged.value) {
    discardConfirmOpen.value = true;
    return;
  }
  emit('close');
}

function confirmDiscard() {
  discardConfirmOpen.value = false;
  emit('close');
}

async function save() {
  error.value = validationMessage();
  if (error.value || saving.value) return;
  saving.value = true;
  try {
    const saved = await createCrmShipment({
      contractId: props.source?.id || props.source?.contractId || props.contract?.id || props.contract?.contractId,
      shipmentDate: form.shipmentDate,
      logisticsCompany: String(form.logisticsCompany || '').trim(),
      trackingNo: String(form.trackingNo || '').trim(),
      actualFreight: String(form.actualFreight ?? '').trim() === '' ? null : Number(form.actualFreight),
      registrar: String(form.registrar || '').trim(),
      deliveryAddress: String(form.deliveryAddress || '').trim(),
      note: String(form.note || '').trim(),
      items: selectedRows.value.map(item => ({
        splitProductLineId: item.productLineId,
        productLineId: item.productLineId,
        quantity: item.quantity,
      })),
    });
    if (Object.prototype.hasOwnProperty.call(saved || {}, 'actualFreight')) {
      form.actualFreight = saved.actualFreight == null ? '' : String(saved.actualFreight);
    }
    if (Object.prototype.hasOwnProperty.call(saved || {}, 'registrar')) {
      form.registrar = String(saved.registrar || '').trim();
    }
    savedShipment.value = saved;
    applySavedQuantities(saved);
    await nextTick();
    completeButtonRef.value?.focus?.({ preventScroll: true });
    emit('saved', saved);
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '发货记录保存失败';
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <Teleport to="body">
    <div data-crm-overlay-root class="fixed inset-0 z-[2147483600] flex justify-end">
      <div class="absolute inset-0 bg-slate-950/40" v-backdrop-dismiss="requestClose" />
      <aside
        ref="drawerRef"
        class="crm-drawer-slide-in relative flex h-full w-[min(1040px,96vw)] flex-col overflow-hidden overscroll-contain border-l border-slate-200 bg-slate-50 shadow-2xl outline-none"
        role="dialog"
        aria-modal="true"
        aria-labelledby="order-shipment-create-title"
        tabindex="-1"
        @keydown.stop="handleDrawerKeydown"
      >
        <header class="flex h-[72px] shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-6">
          <div class="flex min-w-0 items-center gap-3">
            <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-700"><Truck class="h-5 w-5" /></div>
            <div class="min-w-0">
              <h2 id="order-shipment-create-title" class="truncate text-base font-bold text-slate-900">{{ savedShipment ? '发货详情' : '新增发货' }}</h2>
              <p class="mt-0.5 truncate text-xs text-slate-500">{{ projectName || '未命名项目' }}<span v-if="contractNo"> · {{ contractNo }}</span></p>
            </div>
          </div>
          <button type="button" data-dialog-close class="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:cursor-wait disabled:opacity-50" :disabled="saving" :aria-label="savedShipment ? '关闭发货详情' : saving ? '发货处理中，请稍候' : '关闭新增发货'" @click="requestClose"><X class="h-5 w-5" /></button>
        </header>

        <form id="order-shipment-create-form" novalidate class="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 py-5" @submit.prevent="save">
          <div class="space-y-4">
            <section class="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-[#002FA7]" /><h3 class="text-[13px] font-semibold text-slate-900">发货信息</h3></div>
              <div class="grid grid-cols-3 gap-4">
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">物流公司<input v-model.trim="form.logisticsCompany" maxlength="128" :readonly="Boolean(savedShipment)" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" placeholder="选填" /></label>
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">物流单号<input v-model.trim="form.trackingNo" maxlength="128" :readonly="Boolean(savedShipment)" class="h-10 rounded-md border px-3 font-mono text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" placeholder="选填" /></label>
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">实际运费<input ref="actualFreightInputRef" v-model="form.actualFreight" type="number" min="0" step="0.01" inputmode="decimal" :readonly="Boolean(savedShipment)" class="h-10 rounded-md border px-3 text-right text-sm font-normal tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" placeholder="选填" @input="error = ''" /></label>
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">发货日期<input v-model="form.shipmentDate" type="date" required :readonly="Boolean(savedShipment)" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" /></label>
                <label class="flex flex-col gap-1.5 text-xs font-semibold text-slate-600">登记人<input v-model.trim="form.registrar" maxlength="128" :readonly="Boolean(savedShipment)" class="h-10 rounded-md border px-3 text-sm font-normal text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" placeholder="选填" /></label>
                <label class="col-span-3 flex flex-col gap-1.5 text-xs font-semibold text-slate-600">收货地址<textarea v-model.trim="form.deliveryAddress" rows="2" maxlength="2000" :readonly="Boolean(savedShipment)" class="resize-y rounded-md border px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" placeholder="选填" /></label>
                <label class="col-span-3 flex flex-col gap-1.5 text-xs font-semibold text-slate-600">发货说明<textarea v-model.trim="form.note" rows="3" maxlength="5000" :readonly="Boolean(savedShipment)" class="resize-y rounded-md border px-3 py-2 text-sm font-normal leading-6 text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" :class="savedShipment ? 'border-slate-200 bg-slate-100' : 'border-slate-300 bg-white'" placeholder="选填" /></label>
              </div>
            </section>

            <section class="overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
              <div class="flex items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
                <div class="flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-[#002FA7]" /><div><h3 class="text-[13px] font-semibold text-slate-900">拆单产品</h3><p id="order-shipment-selection-hint" class="mt-1 text-[11px] text-slate-400">勾选本次发货产品，并分别填写发货数量</p></div></div>
                <div class="text-right"><p class="text-[11px] text-slate-400">本次合计</p><p class="text-sm font-bold tabular-nums text-blue-700">{{ selectedItemCount }} 项 / {{ quantity(selectedQuantity) }}</p></div>
              </div>
              <div class="overflow-x-auto">
                <table class="w-full min-w-[1040px] border-separate border-spacing-0 text-sm">
                  <caption class="sr-only">拆单产品发货数量</caption>
                  <thead class="bg-slate-50 text-xs text-slate-600"><tr><th scope="col" class="w-14 border-b border-r border-slate-200 px-2 py-2.5 text-center">选择</th><th scope="col" class="min-w-48 border-b border-r border-slate-200 px-3 py-2.5 text-left">拆单产品</th><th scope="col" class="w-28 border-b border-r border-slate-200 px-3 py-2.5 text-left">金蝶代码</th><th scope="col" class="min-w-36 border-b border-r border-slate-200 px-3 py-2.5 text-left">规格型号</th><th scope="col" class="w-16 border-b border-r border-slate-200 px-3 py-2.5 text-center">单位</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">拆单数量</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">已发数量</th><th scope="col" class="w-24 border-b border-r border-slate-200 px-3 py-2.5 text-right">待发数量</th><th scope="col" class="w-36 border-b border-slate-200 px-3 py-2.5 text-right">本次发货</th></tr></thead>
                  <tbody>
                    <tr v-if="!form.items.length"><td colspan="9" class="px-4 py-12 text-center text-sm text-slate-400">暂无可发货的拆单产品</td></tr>
                    <tr v-for="row in form.items" v-else :key="row.productLineId" class="odd:bg-white even:bg-slate-50/40">
                      <td class="border-b border-r border-slate-100 px-2 py-3 text-center"><input v-if="!savedShipment" v-model="row.selected" type="checkbox" class="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500" :disabled="row.remainingQuantity <= 0" :aria-label="`选择${productControlName(row)}发货`" @change="toggleProduct(row)" /><CheckCircle2 v-else-if="row.selected" class="mx-auto h-4 w-4 text-emerald-600" aria-label="本次已发货" /><span v-else class="text-slate-300">-</span></td>
                      <td class="border-b border-r border-slate-100 px-3 py-3"><p class="font-semibold text-slate-800">{{ text(row.productName) }}</p><p v-if="row.sourceContractProductName" class="mt-0.5 truncate text-[11px] text-slate-400" :title="row.sourceContractProductName">合同产品：{{ row.sourceContractProductName }}</p></td>
                      <td class="break-all border-b border-r border-slate-100 px-3 py-3 font-mono text-xs text-slate-600">{{ text(row.kingdeeCode) }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-3 text-slate-600">{{ text(row.specModel || row.brandModel) }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-3 text-center text-slate-600">{{ text(row.unit) }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-slate-700">{{ quantity(row.splitQuantity) }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-blue-700">{{ quantity(row.shippedQuantity) }}</td>
                      <td class="border-b border-r border-slate-100 px-3 py-3 text-right font-semibold tabular-nums text-amber-700">{{ quantity(row.remainingQuantity) }}</td>
                      <td class="border-b border-slate-100 px-3 py-2 text-right"><input v-if="!savedShipment" v-model="row.quantity" type="number" min="0.001" :max="row.remainingQuantity" step="0.001" inputmode="decimal" class="shipment-quantity-input h-9 w-full rounded-md border border-slate-300 bg-white px-3 text-right font-semibold tabular-nums text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100 disabled:text-slate-400" :disabled="!row.selected" :aria-label="`${productControlName(row)}本次发货数量`" placeholder="0" @input="error = ''" /><span v-else class="font-bold tabular-nums text-slate-800">{{ row.selected ? quantity(row.quantity) : '-' }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>

            <div v-if="savedShipment" class="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm leading-5 text-emerald-700" role="status">发货记录已保存。</div>
            <div v-if="error" class="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm leading-5 text-red-600" role="alert">{{ error }}</div>
          </div>
        </form>

        <footer class="relative z-20 flex shrink-0 items-center justify-center gap-2 border-t border-slate-200 bg-white px-6 py-4 shadow-[0_-4px_20px_-8px_rgba(0,0,0,0.05)]">
          <template v-if="!savedShipment"><button type="button" class="h-9 rounded-lg bg-slate-100 px-5 text-[13px] font-bold text-slate-600 hover:bg-slate-200 disabled:opacity-50" :disabled="saving" @click="requestClose">取消</button><button type="submit" form="order-shipment-create-form" data-ai-action="orders.shipment.create.submit" class="inline-flex h-9 items-center gap-1.5 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="saving || !selectedItemCount" :aria-busy="saving" :aria-describedby="!selectedItemCount ? 'order-shipment-selection-hint' : undefined"><Loader2 v-if="saving" class="h-3.5 w-3.5 animate-spin" /><Save v-else class="h-3.5 w-3.5" />{{ saving ? '保存中...' : '确认发货' }}</button></template>
          <button v-else ref="completeButtonRef" type="button" class="h-9 rounded-lg bg-blue-600 px-6 text-[13px] font-bold text-white shadow-sm hover:bg-blue-700" aria-label="完成查看发货详情" @click="requestClose">完成</button>
        </footer>
      </aside>

      <div v-if="discardConfirmOpen" class="fixed inset-0 z-[2147483647] flex items-center justify-center bg-slate-950/60 p-4">
        <section ref="discardDialogRef" class="w-[420px] rounded-lg border border-slate-200 bg-white p-5 shadow-2xl outline-none" role="dialog" aria-modal="true" aria-labelledby="order-shipment-discard-title" tabindex="-1" @keydown.stop="handleDiscardKeydown">
          <h3 id="order-shipment-discard-title" class="text-sm font-bold text-slate-900">是否放弃本次发货</h3>
          <p class="mt-2 text-xs leading-5 text-slate-500">已填写的发货信息和产品数量不会保留。</p>
          <div class="mt-5 flex justify-end gap-2"><button type="button" data-discard-cancel class="h-9 rounded-md border border-slate-200 px-4 text-sm font-semibold text-slate-600 hover:bg-slate-50" @click="discardConfirmOpen = false">继续填写</button><button type="button" class="h-9 rounded-md bg-red-600 px-4 text-sm font-semibold text-white hover:bg-red-700" @click="confirmDiscard">确认放弃</button></div>
        </section>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.shipment-quantity-input {
  appearance: textfield;
}

.shipment-quantity-input::-webkit-inner-spin-button,
.shipment-quantity-input::-webkit-outer-spin-button {
  margin: 0;
  appearance: none;
}
</style>
