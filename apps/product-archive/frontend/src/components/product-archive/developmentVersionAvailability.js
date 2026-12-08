import { onBeforeUnmount, ref, watch } from "vue";
import { useProductArchiveApi } from "@/api";

const MAX_CONCURRENT_READS = 4;

export function useDevelopmentVersionAvailability(targets) {
  const { apiGet } = useProductArchiveApi();
  const states = ref({});
  let generation = 0;
  let running = 0;
  let pending = [];
  let stopped = false;

  function pump() {
    while (!stopped && running < MAX_CONCURRENT_READS && pending.length) {
      const job = pending.shift();
      running += 1;
      apiGet(`/api/product-archive/products/${encodeURIComponent(job.id)}/development-versions/availability/`)
        .then(response => {
          if (stopped || job.generation !== generation) return;
          const data = response?.data;
          if (response?.ok !== true || String(data?.productArchiveId) !== job.id
              || !job.kinds.every(kind => typeof data?.available?.[kind] === "boolean")) {
            throw new Error("版本状态读取失败");
          }
          states.value[job.id] = { status: "loaded", available: data.available };
        })
        .catch(() => {
          if (!stopped && job.generation === generation) states.value[job.id] = { status: "error" };
        })
        .finally(() => { running -= 1; pump(); });
    }
  }

  watch(targets, rows => {
    generation += 1;
    states.value = Object.fromEntries(rows.map(row => [String(row.id), { status: "loading" }]));
    pending = rows.map(row => ({ ...row, id: String(row.id), generation }));
    pump();
  }, { immediate: true });

  function stateFor(productId, kind) {
    const state = states.value[String(productId)];
    if (state?.status !== "loaded") return state?.status || "loading";
    return state.available[kind] === true ? "available" : "empty";
  }

  function retry(productId) {
    const id = String(productId);
    const row = targets.value.find(target => String(target.id) === id);
    if (!row || states.value[id]?.status !== "error") return;
    states.value[id] = { status: "loading" };
    pending.push({ ...row, id, generation });
    pump();
  }

  onBeforeUnmount(() => { stopped = true; generation += 1; pending = []; });
  return { stateFor, retry };
}
