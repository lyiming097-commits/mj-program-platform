import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { apiGet } from '@/api';

export function useCustomerMapVisitShares(active, parameters) {
  const result = ref(null);
  const loading = ref(false);
  const error = ref('');
  const items = computed(() => new Map((result.value?.items || []).map(row => [row.id, row])));
  let controller;

  async function load() {
    controller?.abort();
    result.value = null;
    error.value = '';
    loading.value = false;
    if (!active()) return;
    const request = new AbortController();
    controller = request;
    loading.value = true;
    try {
      const payload = await apiGet('/api/crm/customer-map-visit-shares', parameters(), { signal: request.signal });
      if (!Array.isArray(payload.items) || !Number.isFinite(payload.total)) throw new Error('拜访占比数据不可用');
      if (!request.signal.aborted) result.value = payload;
    } catch (cause) {
      if (!request.signal.aborted) {
        error.value = cause?.status === 404 ? '拜访占比接口尚未发布' : cause?.message || '拜访占比读取失败';
      }
    } finally {
      if (!request.signal.aborted) loading.value = false;
    }
  }

  function record(parentId, childId) {
    const parent = items.value.get(parentId);
    return childId === undefined ? parent : parent?.children.find(row => row.id === childId);
  }

  function label(parentId, childId) {
    return result.value ? `${record(parentId, childId)?.percent || 0}%` : '—';
  }

  function description(parentId, childId) {
    if (error.value) return error.value;
    if (!result.value) return '拜访占比读取中';
    const denominator = childId === undefined ? result.value.total : record(parentId)?.count || 0;
    return `${result.value.area} · 历史线下拜访 ${record(parentId, childId)?.count || 0}/${denominator} 人次；同人同日同客户合并`;
  }

  watch(() => [active(), ...Object.values(parameters())], load, { immediate: true });
  onBeforeUnmount(() => controller?.abort());
  return { result, loading, error, load, record, label, description };
}
