import { computed, shallowRef, toValue, watch } from "vue";

export function useExpensePagination(items, { pageSize = 20, resetSources = [] } = {}) {
  const size = Math.max(1, Math.floor(Number(pageSize) || 20));
  const page = shallowRef(1);
  const sourceRows = computed(() => toValue(items) || []);
  const total = computed(() => sourceRows.value.length);
  const pages = computed(() => Math.max(1, Math.ceil(total.value / size)));
  const rows = computed(() => sourceRows.value.slice((page.value - 1) * size, page.value * size));

  function setPage(value) {
    page.value = Math.min(pages.value, Math.max(1, Math.floor(Number(value) || 1)));
  }

  watch(pages, () => setPage(page.value), { flush: "sync" });
  if (resetSources.length) watch(resetSources, (values, previous) => {
    // A shallow ref can force this watcher to run when another source's
    // dependency refreshes, even if its resolved record ID/filter is unchanged.
    if (values.some((value, index) => !Object.is(value, previous[index]))) setPage(1);
  }, { flush: "sync" });
  return { page, pages, total, rows, pageSize: size, setPage };
}
