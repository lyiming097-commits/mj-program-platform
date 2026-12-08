import { computed, onBeforeUnmount, onMounted, readonly, ref, shallowRef } from "vue";

import { apiGet, apiPut } from "@/api";

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

export function useExpenseConfiguration(key, fallbackValue, { get = apiGet, put = apiPut } = {}) {
  const data = ref(clone(fallbackValue));
  const revision = shallowRef(0);
  const loading = shallowRef(true);
  const saving = shallowRef(false);
  const error = shallowRef("");
  const loaded = shallowRef(false);
  const snapshot = shallowRef(JSON.stringify(data.value));
  const dirty = computed(() => JSON.stringify(data.value) !== snapshot.value);
  let generation = 0;
  let disposed = false;

  async function load() {
    if (saving.value) return false;
    const request = ++generation;
    loading.value = true;
    error.value = "";
    try {
      const response = await get(`/api/maijie-expense/settings/config/${key}`);
      if (disposed || request !== generation) return false;
      revision.value = Number(response.revision || 0);
      data.value = response.data === null ? clone(fallbackValue) : clone(response.data);
      snapshot.value = JSON.stringify(data.value);
      loaded.value = true;
      return true;
    } catch (reason) {
      error.value = reason instanceof Error ? reason.message : "配置加载失败";
    } finally {
      loading.value = false;
    }
  }

  async function save() {
    if (saving.value || loading.value || !loaded.value || disposed) throw new Error("配置尚未就绪，请加载完成后再保存");
    const submitted = clone(data.value);
    saving.value = true;
    error.value = "";
    try {
      const response = await put(`/api/maijie-expense/settings/config/${key}`, {
        data: submitted,
        revision: revision.value,
      });
      if (disposed) return response;
      revision.value = Number(response.revision || revision.value + 1);
      if (JSON.stringify(data.value) === JSON.stringify(submitted)) data.value = clone(response.data);
      snapshot.value = JSON.stringify(response.data);
      return response;
    } catch (reason) {
      error.value = reason instanceof Error ? reason.message : "配置保存失败";
      throw reason;
    } finally {
      saving.value = false;
    }
  }

  onMounted(load);
  onBeforeUnmount(() => { disposed = true; generation += 1; });
  return { data, dirty, loaded: readonly(loaded), revision: readonly(revision), loading: readonly(loading), saving: readonly(saving), error: readonly(error), load, save };
}
