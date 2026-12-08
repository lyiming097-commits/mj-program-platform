import { apiPost } from '../api.js';
import { API } from '../data/server/common.js';
import { watch } from 'vue';

const key = part => JSON.stringify([part.itemId, part.sourceKey]);
const inputs = part => Object.fromEntries(['selected', 'reserveQuantity', 'supplierProfileId', 'unitPrice', 'requiredDate', 'purchaserUserId'].map(field => [field, part[field]]));

/** Continue registering materials without losing the unsubmitted rows. */
export function useProductionPreparationContinuation(props, { form, draft, baseline, run, inventory, buildParts, selectedParts }) {
  watch(() => props.detail.taskFlow.taskVersion, version => {
    if ((form.value?.type !== 'production') || !baseline.value) return;
    draft.value.expectedVersion = version;
    baseline.value = JSON.stringify({ ...JSON.parse(baseline.value), expectedVersion: version });
  });
  function issued(part) {
    part.locked = true; part.selected = false;
    const saved = JSON.parse(baseline.value);
    saved.parts = saved.parts.map(row => key(row) === key(part) ? { ...row, locked: true, selected: false } : row);
    baseline.value = JSON.stringify(saved);
  }
  async function resume(result, partIds) {
    const previous = new Map(JSON.parse(baseline.value).parts.map(part => [key(part), part]));
    const saved = new Set(selectedParts(partIds).map(key));
    // Both stock holds and commercial commitments invalidate the previous plan.
    const current = (await apiPost(`${API}/bom-runs`, { taskProductId: form.value.row.product.id,
      splitKey: form.value.row.splitKey || '', expectedVersion: result.taskVersion,
      liveInventory: true, ...(props.state.server?.access?.features?.partsCalculationProjection ? {projection:'workbench'} : {}), planningScope: 'production', planningQuantity: draft.value.quantity })).item;
    const fresh = new Map(buildParts(current, draft.value.quantity, 'production').map(part => [key(part), part]));
    if (fresh.size !== draft.value.parts.length || draft.value.parts.some(part => !fresh.has(key(part)))) {
      throw new Error('执行登记已保存，但 BOM 结构发生变化，请重新打开车间生产核对。');
    }
    const parts = draft.value.parts.map(part => {
      const next = fresh.get(key(part));
      return saved.has(key(part)) || next.locked ? next : { ...next, ...inputs(part) };
    });
    run.value = current;
    inventory.value = current.inventory;
    draft.value = { ...draft.value, parts, operationId: crypto.randomUUID(), expectedVersion: result.taskVersion };
    baseline.value = JSON.stringify({ ...draft.value, parts: parts.map(part => {
      const original = previous.get(key(part));
      return !saved.has(key(part)) && !part.locked && original ? { ...part, ...inputs(original), selected: part.selected } : part;
    }) });
  }
  return { resume, issued };
}
