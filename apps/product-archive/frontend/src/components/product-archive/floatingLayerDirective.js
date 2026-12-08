const FLOATING_LAYER_STATE = Symbol("productArchiveFloatingLayer");

function normalizeBinding(binding) {
  const value = binding?.value || {};
  return {
    id: String(value.id || "").trim(),
    bringToFront: typeof value.bringToFront === "function" ? value.bringToFront : null,
    release: typeof value.release === "function" ? value.release : null,
  };
}

function bringElementToFront(element) {
  const state = element[FLOATING_LAYER_STATE];
  if (!state?.binding.id || !state.binding.bringToFront) return;
  const zIndex = Number(state.binding.bringToFront(state.binding.id));
  if (Number.isFinite(zIndex)) element.style.zIndex = String(zIndex);
}

export const vFloatingLayer = {
  mounted(element, binding) {
    const state = {
      binding: normalizeBinding(binding),
      handlePointerDown: () => bringElementToFront(element),
    };
    element[FLOATING_LAYER_STATE] = state;
    element.addEventListener("pointerdown", state.handlePointerDown, true);
    bringElementToFront(element);
  },
  updated(element, binding) {
    const state = element[FLOATING_LAYER_STATE];
    if (!state) return;
    const previous = state.binding;
    state.binding = normalizeBinding(binding);
    if (previous.id !== state.binding.id) {
      previous.release?.(previous.id);
      bringElementToFront(element);
    }
  },
  beforeUnmount(element) {
    const state = element[FLOATING_LAYER_STATE];
    if (!state) return;
    element.removeEventListener("pointerdown", state.handlePointerDown, true);
    state.binding.release?.(state.binding.id);
    delete element[FLOATING_LAYER_STATE];
  },
};
