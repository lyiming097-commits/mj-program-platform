import { formatDecimal } from '../domain/stock-quantity.js';
import { moneyUnits, moneyInputText } from '../domain/money.js';
import { taskResponsibilityReason } from '../domain/task-responsibility.js';
import { createValidationGate } from '../validation/validation-gate.js';
import { serverFieldErrors } from '../domain/form-validation.js';
import { computed, reactive, ref, watch } from 'vue';

/** A failed transport keeps the exact command available for idempotent retry. */
export function useDirectPurchase(props, emit) {
  const validation = createValidationGate();
  const fieldErrors = ref({});
  const lines = reactive({}), supplier = ref(''), busy = ref(false), error = ref(''), pending = ref(null);
  const userId=props.state?.context?.userId||props.state?.server?.access?.userId;
  const storageKey=userId?`procurement:direct-purchase:${userId}:${props.task.id}`:'';
  function remember(command) {
    if(!storageKey||typeof sessionStorage==='undefined')return;
    try { if(command)sessionStorage.setItem(storageKey,JSON.stringify(command));else sessionStorage.removeItem(storageKey); } catch { /* The active drawer still retains the command if browser storage is unavailable. */ }
  }
  if(storageKey&&typeof sessionStorage!=='undefined'){
    try { const saved=JSON.parse(sessionStorage.getItem(storageKey)||'null');
      if(saved?.taskId===props.task.id&&saved.operationId&&Array.isArray(saved.items))pending.value=saved;
    } catch { remember(null); }
  }
  const products = computed(() => (props.detail.taskFlow.products || []).filter(row => (row.executionMode||props.task.executionMode||'direct_purchase')==='direct_purchase'&&(!props.productId || row.id === props.productId)));
  const compatibilityReason = computed(() => taskResponsibilityReason(props.state));
  const canEdit = computed(() => !compatibilityReason.value && props.writable && !props.suspended && props.detail.taskFlow.purchaseCapabilities?.canEdit && !props.detail.taskFlow.archive?.archivedAt);
  const dirty = computed(() => Boolean(pending.value || supplier.value || Object.values(lines).some(row => row.selected)));
  watch(products, rows => {
    for (const product of rows) if (!lines[product.id]) {
      const saved=pending.value?.items.find(row=>row.productId===product.id);
      lines[product.id] = { selected: Boolean(saved), quantity: formatDecimal(saved?.quantity, ''), unitPrice: moneyInputText(saved?.unitPrice) };
    }
    if(pending.value)supplier.value=pending.value.supplierProfileId||'';
  }, { immediate: true });
  watch([dirty, busy], ([changed, saving]) => emit('dirty-change', changed || saving), { immediate: true, flush: 'sync' });
  function discard() {
    if (busy.value) return false;
    // Leaving may discard local edits; the uncertain command is restored on reopen.
    if(pending.value)return true;
    supplier.value = ''; error.value = '';
    Object.values(lines).forEach(row => Object.assign(row, { selected: false, quantity: '', unitPrice: '' }));
    return true;
  }
  function toggle(product, selected) {
    if (!canEdit.value || busy.value || pending.value) return;
    Object.assign(lines[product.id], { selected, quantity: selected ? formatDecimal(product.remainingQuantity, '') : '', unitPrice: '' });
  }
  async function submit() {
    if (!canEdit.value || busy.value) return;
    if (!pending.value && !validation.validate()) return;
    error.value = ''; fieldErrors.value = {};
    if (!pending.value) {
      const items = products.value.filter(row => lines[row.id]?.selected).map(row => ({
        productId: row.id, quantity: String(lines[row.id].quantity), unitPrice: String(lines[row.id].unitPrice || '0'),
      }));
      if (!items.length) { error.value = '请先选择需要采购的辅料。'; return; }
      if (items.some(row => !Number.isFinite(Number(row.quantity)) || Number(row.quantity) <= 0
          || Number(row.quantity) > Number(products.value.find(product => product.id === row.productId).remainingQuantity)
          || (()=>{try{moneyUnits(row.unitPrice,{maxIntegerDigits:16});return false;}catch{return true;}})())) {
        error.value = '请核对数量和单价，采购数量不能超过剩余需求。'; return;
      }
      pending.value = { operationId: crypto.randomUUID(), expectedVersion: props.detail.taskFlow.taskVersion,
        taskId: props.task.id, supplierProfileId: supplier.value || null, items };
      remember(pending.value);
    }
    busy.value = true;
    try {
      const result = await props.command('saveDirectPurchase', pending.value);
      remember(null); pending.value = null; busy.value = false; discard();
      emit('reload-execution');
      if (result.purchaseLineId) emit('purchase', result.purchaseLineId);
    } catch (cause) {
      fieldErrors.value = serverFieldErrors(cause);
      // A definite business rejection did not commit. Preserve editable inputs;
      // an unavailable server or lost response keeps the original command frozen.
      if (cause.status && cause.status < 500 || cause.integration && cause.fields && Object.keys(cause.fields).length) { remember(null); pending.value = null; }
      error.value = cause.message || '创建结果尚未确认，请重试核对原请求。';
    } finally { busy.value = false; }
  }
  return { validation, fieldErrors, products, lines, supplier, canEdit, compatibilityReason, busy, error, pending, dirty, toggle, discard, submit };
}
