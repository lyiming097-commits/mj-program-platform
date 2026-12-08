import { computed, onBeforeUnmount, ref, toValue, watch } from 'vue';
import { useWarehouseStore } from '@/data/warehouseStore.js';
import { pageRows } from '@/data/listAdapters.js';
import { querySignature } from '@/data/pagedQueries.js';

export function usePagedWarehouseList(name, resource, parameters = () => ({}), { enabled = () => true, direction = () => 'inbound', workspace = null } = {}) {
  const { state, queries } = workspace || useWarehouseStore();
  const page = ref(1), pageSize = ref(50), exporting = ref(false);
  const result = computed(() => queries.pageState(toValue(name)));
  const rows = computed(() => pageRows(state, toValue(resource), result.value.items || [], toValue(direction)));
  let timer, disposed = false, composing = false;
  let unobserve=()=>{};
  watch(()=>[toValue(name),toValue(enabled),state.meta.companyId],()=>{
    unobserve();unobserve=toValue(enabled)?queries.observePage(toValue(name)):()=>{};
  },{immediate:true,flush:'sync'});
  async function reload(force = true) {
    if (!toValue(enabled) || disposed) return;
    const requested = querySignature([queryKey.value, page.value, pageSize.value]);
    try {
      const response = await queries.page(toValue(name), toValue(resource), { ...toValue(parameters), page: page.value, pageSize: pageSize.value }, { force });
      // Each view owns its cached result, but the page refs follow the active
      // view. A late response may populate its cache without moving that view.
      if (response && !disposed && toValue(enabled) && requested === querySignature([queryKey.value, page.value, pageSize.value])) {
        page.value = response.pagination.page;
      }
    } catch { /* The query owns its local error and retry UI. */ }
  }
  const queryKey = computed(() => querySignature([state.meta.companyId, toValue(name), toValue(resource), toValue(parameters)]));
  function comparable(value) {
    const {page: _page, pageSize: _size, companyId: _company, ...filters}=value || {};
    return querySignature(filters);
  }
  watch(queryKey, () => {
    const saved=result.value;
    if(saved.resource===toValue(resource) && saved.params?.companyId===state.meta.companyId && comparable(saved.params)===comparable(toValue(parameters))) {
      pageSize.value=saved.pagination.pageSize;
      page.value=saved.pagination.page;
    } else {
      page.value=1;
      if(toValue(enabled))queries.invalidatePage(toValue(name));
    }
  }, { immediate:true, flush: 'sync' });
  watch(pageSize, () => { page.value = 1; }, { flush: 'sync' });
  watch([queryKey, page, pageSize, () => toValue(enabled)], (_, previous) => {
    clearTimeout(timer);
    if (!toValue(enabled)) return;
    const before=previous?.[0] && JSON.parse(previous[0]);
    const after=JSON.parse(queryKey.value);
    // Company/view/sort/navigation should start immediately. Text filtering waits
    // for a pause; a composition session defers all reads until compositionend.
    const changed=before && before.slice(0,3).every((value,index)=>value===after[index]) && before[3]?.sort===after[3]?.sort && previous[1]===page.value && previous[2]===pageSize.value && before[3]!==after[3];
    result.value.loading = true;
    timer = setTimeout(() => { if (!composing) void reload(false); }, changed ? 300 : 0);
  }, { immediate: true, flush: 'post' });
  const compositionStart = () => { composing = true; clearTimeout(timer); };
  const compositionEnd = () => { composing = false; clearTimeout(timer); timer = setTimeout(() => void reload(false), 300); };
  document.addEventListener('compositionstart', compositionStart);
  document.addEventListener('compositionend', compositionEnd);
  onBeforeUnmount(() => {
    unobserve();
    disposed = true; clearTimeout(timer);
    document.removeEventListener('compositionstart', compositionStart);
    document.removeEventListener('compositionend', compositionEnd);
  });
  async function exportRows() {
    if (exporting.value) throw new Error('正在导出，请稍后');
    exporting.value = true;
    const exportResource = toValue(resource), exportDirection = toValue(direction);
    try {
      const items = await queries.exportAll(exportResource, toValue(parameters));
      return pageRows(state, exportResource, items, exportDirection);
    } finally { exporting.value = false; }
  }
  return { page, pageSize, result, rows, exporting, reload, exportRows };
}
