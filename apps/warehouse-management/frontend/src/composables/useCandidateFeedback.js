import { computed, nextTick, onScopeDispose, ref, toValue, watch } from 'vue';

// Adapt loading locally while retaining the platform selector's search,
// pagination, keyboard handling and teleported menu.
export function useCandidateFeedback({ selector, fetcher, scope, loading = () => false }) {
  const fetching = ref(false), requestKey = ref(0), menu = ref(null);
  const active = computed(() => fetching.value || toValue(loading));
  async function syncMenu(ticket = requestKey.value) {
    await nextTick();
    if (ticket !== requestKey.value) return;
    const id = selector.value?.$el?.querySelector('[aria-controls]')?.getAttribute('aria-controls');
    menu.value = id ? document.getElementById(id) : null;
  }
  watch(() => toValue(scope), () => { requestKey.value++; fetching.value = false; menu.value = null; }, { flush: 'sync' });
  watch(() => toValue(loading), () => { requestKey.value++; void syncMenu(); }, { flush: 'sync' });
  const fetchOptions = computed(() => fetcher() ? async params => {
    const ticket = ++requestKey.value;
    fetching.value = true;
    void syncMenu(ticket);
    try { return await fetcher()(params); }
    finally { if (ticket === requestKey.value) fetching.value = false; }
  } : null);
  onScopeDispose(() => { requestKey.value++; fetching.value = false; menu.value = null; });
  return { active, requestKey, menu, fetchOptions, syncMenu: () => syncMenu() };
}
