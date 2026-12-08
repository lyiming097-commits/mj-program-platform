import { onBeforeUnmount, onMounted, shallowRef, watch } from "vue";
import { apiGet } from "@/api";

export function useRemoteExpenseList(endpoint, filters, source) {
  const rows = shallowRef([]);
  const page = shallowRef(1);
  const pages = shallowRef(1);
  const total = shallowRef(0);
  const options = shallowRef({ departments: [], nodes: [] });
  const error = shallowRef("");
  let timer = null;
  let requestId = 0;
  let disposed = false;
  async function refresh() {
    const id = ++requestId;
    const params = new URLSearchParams({ page: String(page.value) });
    for (const [key, value] of Object.entries(filters())) if (value && value !== "all") params.set(key, value);
    try {
      const data = await apiGet(`${endpoint}?${params}`);
      if (disposed || id !== requestId) return;
      rows.value = data.items || []; page.value = data.page || 1; pages.value = data.pages || 1; total.value = data.count || 0;
      options.value = data.filterOptions || options.value; error.value = "";
    } catch (reason) { if (!disposed && id === requestId) error.value = reason?.message || "单据加载失败，请重试"; }
  }
  function setPage(value) { page.value = value; void refresh(); }
  watch(filters, () => { page.value = 1; window.clearTimeout(timer); timer = window.setTimeout(refresh, 200); });
  watch(source, () => { void refresh(); });
  onMounted(refresh);
  onBeforeUnmount(() => { disposed = true; ++requestId; window.clearTimeout(timer); });
  return { rows, page, pages, total, options, error, setPage, refresh };
}
