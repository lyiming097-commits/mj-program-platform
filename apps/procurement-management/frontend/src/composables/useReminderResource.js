import { onScopeDispose, ref, shallowRef } from 'vue';

/** Every context change invalidates previous reads, including failures and loading flags. */
export function useReminderResource(read) {
  const data = shallowRef(null), loading = ref(false), error = ref('');
  let generation = 0;
  function clear() { generation++; data.value = null; error.value = ''; loading.value = false; }
  async function load(...args) {
    const current = ++generation;
    data.value = null; error.value = ''; loading.value = true;
    try { const result = await read(...args); if (current === generation) data.value = result; }
    catch (reason) { if (current === generation) error.value = reason.message || '催办加载失败，请重试。'; }
    finally { if (current === generation) loading.value = false; }
  }
  onScopeDispose(clear);
  return {data,loading,error,load,clear};
}
