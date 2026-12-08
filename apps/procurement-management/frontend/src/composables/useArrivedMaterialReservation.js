import { ref } from 'vue';
import { scaled } from '../data/server/decimals.js';
import { serverFieldErrors } from '../domain/form-validation.js';

// Keep the commercial order locked. This command only reserves received stock
// for its original BOM demand and shares the durable reservation retry protocol.
export function useArrivedMaterialReservation(props, state) {
  const pending = ref(null);
  function saved(part) {
    try {
      return scaled(part.quantity) > 0n && scaled(part.savedStockQuantity) >= scaled(part.quantity)
        && scaled(part.ownPlannedQuantity) >= scaled(part.quantity);
    } catch { return false; }
  }
  function reason(part) {
    if (state.busy.value) return '正在保存，请稍候。';
    if (pending.value && pending.value !== part.id) return '请先重试原到料库存计划，核对处理结果。';
    if (saved(part)) return '本行到料库存计划已保存。';
    if (!state.inventory.value) return '请先刷新仓储实时库存。';
    return '';
  }
  async function save(part) {
    part ||= state.draft.value.parts.find(row => row.id === pending.value);
    if (!part || reason(part)) return;
    if (!state.reservation.uncertain.value && state.validation && !state.validation.validate({ only: key => key === 'note' })) return;
    if (state.fieldErrors) state.fieldErrors.value = {};
    pending.value = part.id;
    state.busy.value = true;
    state.error.value = '';
    try {
      const input = { ...state.draft.value, operationId: state.draft.value.operationId,
        runId: state.run.value.id, runVersion: state.run.value.version,
        inventorySignature: state.inventory.value.signature,
        items: [{ runLineId: part.id, action: 'reserve', quantity: String(part.quantity),
          extraStockQuantity: '0', note: state.draft.value.note }] };
      delete input.parts;
      const result = await state.reservation.execute(saved => props.command('savePreparation', saved,
        { refresh: 'preparation', runId: state.run.value.id }), input);
      pending.value = null;
      state.busy.value = false;
      await state.continueParts(result, []);
    } catch (cause) {
      if (state.fieldErrors) state.fieldErrors.value = serverFieldErrors(cause);
      if (!state.reservation.uncertain.value) pending.value = null;
      state.error.value = cause.message || '到料库存计划保存失败，请核对后重试';
    } finally { state.busy.value = false; }
  }
  return { pending, saved, reason, save };
}
