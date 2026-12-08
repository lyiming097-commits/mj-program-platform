import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { apiGet } from '@/api';

export function usePortalApprovals({ active, available, identity }) {
  const data = ref(null);
  const loading = ref(false);
  const error = ref('');
  let generation = 0;
  let timer;

  async function refresh() {
    if (!active.value || !available.value || document.hidden) return;
    const request = ++generation;
    loading.value = true;
    error.value = '';
    try {
      const [result, categories] = await Promise.all([
        apiGet('/api/form-designer/portal/home'),
        apiGet('/api/form-designer/workflow-categories'),
      ]);
      if (request !== generation) return;
      if (!result?.sections || !Array.isArray(result.workflows) || !Array.isArray(categories)) throw new Error('审批数据格式异常，请重试');
      data.value = { ...result, categories };
    } catch (reason) {
      if (request !== generation) return;
      data.value = null;
      error.value = Number(reason?.status) === 403 ? '尚未获得新版审批使用权限，请联系应用管理员'
        : reason instanceof Error ? reason.message : '审批数据加载失败，请重试';
    } finally {
      if (request === generation) loading.value = false;
    }
  }
  watch([active, available, identity], (_next, previous) => {
    ++generation;
    loading.value = false;
    if (!available.value || identity.value !== previous?.[2]) { data.value = null; error.value = ''; }
    void refresh();
  }, { immediate: true });
  const resume = () => { if (!loading.value) void refresh(); };
  onMounted(() => {
    window.addEventListener('focus', resume);
    document.addEventListener('visibilitychange', resume);
    timer = window.setInterval(resume, 60000);
  });
  onBeforeUnmount(() => {
    ++generation;
    clearInterval(timer);
    window.removeEventListener('focus', resume);
    document.removeEventListener('visibilitychange', resume);
  });
  return { data, loading, error, refresh };
}

export function approvalEntry(action, id = '', scope = 'pending') {
  const url = new URL('/form-designer/', window.location.origin);
  url.searchParams.set('portalAction', action);
  if (id) url.searchParams.set(action === 'start' ? 'workflowId' : 'recordId', id);
  url.searchParams.set('scope', scope);
  return url.pathname + url.search;
}
