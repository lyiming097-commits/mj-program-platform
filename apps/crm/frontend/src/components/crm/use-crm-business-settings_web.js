import { computed, onBeforeUnmount, ref } from 'vue';
import { apiGet, apiPut } from '@/api';

export function useCrmBusinessSettings(endpoint) {
  const data = ref(null), draft = ref(null), loading = ref(false), saving = ref(false), error = ref('');
  const busy = computed(() => loading.value || saving.value);
  const dirty = computed(() => Boolean(data.value) && JSON.stringify(draft.value) !== JSON.stringify(data.value.settings));
  let generation = 0;

  function reset() {
    draft.value = data.value ? JSON.parse(JSON.stringify(data.value.settings)) : null;
    error.value = '';
  }

  async function request(method, settings, reason) {
    if (busy.value) return false;
    const write = method === 'PUT';
    const version = ++generation;
    const state = write ? saving : loading;
    state.value = true;
    error.value = '';
    try {
      const result = write ? await apiPut(endpoint(), { settings, revision: data.value.revision, reason }) : await apiGet(endpoint());
      if (version !== generation) return false;
      data.value = result;
      reset();
      return true;
    } catch (cause) {
      if (version === generation) error.value = cause?.status === 404 && !write ? '当前服务尚未提供此设置接口' : cause?.message || '操作失败，请重试';
      return false;
    } finally {
      if (version === generation) state.value = false;
    }
  }

  onBeforeUnmount(() => { generation++; });
  return { data, draft, error, saving, loading, busy, dirty, reset,
    load: () => request('GET'), save: (settings = draft.value, reason = '') => request('PUT', settings, reason) };
}
