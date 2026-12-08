import { computed, ref } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";

const items = ref([]);
let loadingPromise = null;

export async function loadBusinessSettings({ force = false } = {}) {
  if (!force && items.value.length) return items.value;
  if (!force && loadingPromise) return loadingPromise;
  loadingPromise = productionOrderApi.settings({}).then((response) => {
    items.value = response.items || [];
    return items.value;
  }).finally(() => { loadingPromise = null; });
  return loadingPromise;
}

export function useBusinessSettings() {
  const values = computed(() => Object.fromEntries(items.value.map((item) => [item.key, item.value])));
  const list = (key, fallback = []) => computed(() => values.value[key] || fallback);
  const object = (key, fallback = {}) => computed(() => values.value[key] || fallback);
  return { items, values, list, object, loadBusinessSettings };
}
