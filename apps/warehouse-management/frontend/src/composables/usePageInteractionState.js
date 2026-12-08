import { onBeforeUnmount, reactive } from "vue";

export function usePageInteractionState(emit) {
  const dirty = reactive({});
  const busy = reactive({});
  const update = (flags, event, key, value) => { flags[key] = Boolean(value); emit(event, Object.values(flags).some(Boolean)); };
  function reset() {
    for (const flags of [dirty, busy]) Object.keys(flags).forEach((key) => delete flags[key]);
    emit("dirty-change", false);
    emit("busy-change", false);
  }
  onBeforeUnmount(reset);
  return { setDirty: (key, value) => update(dirty, "dirty-change", key, value), setBusy: (key, value) => update(busy, "busy-change", key, value), reset };
}
