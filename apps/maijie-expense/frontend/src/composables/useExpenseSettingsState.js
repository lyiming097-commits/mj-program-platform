import { onBeforeUnmount, watch } from "vue";

export function useExpenseSettingsState(emit, dirty, busy) {
  watch(dirty, (value) => emit("dirty-change", value), { immediate: true, flush: "sync" });
  watch(busy, (value) => emit("busy-change", value), { immediate: true, flush: "sync" });
  onBeforeUnmount(() => { emit("dirty-change", false); emit("busy-change", false); });
}
