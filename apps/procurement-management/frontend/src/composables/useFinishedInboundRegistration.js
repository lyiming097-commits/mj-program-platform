import { computed, inject, onBeforeUnmount, ref, watch } from 'vue';
import { apiGet } from '../api.js';
import { API } from '../data/server/common.js';
import { reservationBusyKey } from './reservation-busy.js';

// A saved registration and its dispatch request are one idempotent command.
export function useFinishedInboundRegistration(props, { form, draft, baseline, busy, enabled }) {
  const options = ref(null), loading = ref(false), error = ref(''), uncertain = ref(false);
  const globalBusy = inject(reservationBusyKey, ref(false));
  let generation = 0, submitted = null;
  const disabledReason = computed(() => loading.value ? '正在读取仓储目标范围，请稍候。'
    : !options.value ? error.value || '请先读取仓储目标范围。'
    : !options.value.warehouses?.length ? '当前账套没有可用的目标仓库，请先检查仓储绑定。' : '');
  watch(() => enabled.value && busy.value || uncertain.value, value => { globalBusy.value = value; }, { flush: 'sync' });
  watch(() => draft.value.unitCost, () => { draft.value.zeroCostConfirmed = false; });
  function reset() { generation++; options.value = null; loading.value = false; error.value = ''; uncertain.value = false; submitted = null; }
  async function refresh() {
    if (busy.value || uncertain.value || !enabled.value || form.value.registrationId) return;
    const current = ++generation;
    loading.value = true; error.value = ''; options.value = null;
    try {
      const result = await apiGet(`${API}/tasks/${props.task.id}/finished-inbound-options`);
      if (current !== generation) return;
      options.value = result.item;
      if (!draft.value.warehouseId && result.item.warehouses.length === 1) {
        draft.value.warehouseId = String(result.item.warehouses[0].id);
        baseline.value = JSON.stringify({ ...JSON.parse(baseline.value), warehouseId: draft.value.warehouseId });
      }
    } catch (cause) { if (current === generation) error.value = cause.message || '仓储目标范围读取失败'; }
    finally { if (current === generation) loading.value = false; }
  }
  async function execute(run, input) {
    submitted ||= JSON.parse(JSON.stringify(input));
    try {
      const result = await run(submitted);
      uncertain.value = false; submitted = null;
      return result;
    } catch (cause) {
      uncertain.value = uncertain.value || !cause.status || cause.status >= 500;
      if (!uncertain.value) submitted = null;
      throw cause;
    }
  }
  onBeforeUnmount(() => { generation++; globalBusy.value = false; });
  return { options, loading, error, uncertain, disabledReason, refresh, reset, execute };
}
