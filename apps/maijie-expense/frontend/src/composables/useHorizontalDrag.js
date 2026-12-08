import { reactive, readonly } from "vue";

const INTERACTIVE_SELECTOR = "button, a, input, select, textarea, [role='button'], [contenteditable='true']";

export function useHorizontalDrag() {
  const state = reactive({
    dragging: false,
    moved: false,
    startX: 0,
    scrollLeft: 0,
    suppressClick: false,
  });

  function onPointerDown(event) {
    if (event.button !== 0 || event.pointerType === "touch") return;
    if (event.target.closest(INTERACTIVE_SELECTOR)) return;
    const container = event.currentTarget;
    if (container.scrollWidth <= container.clientWidth) return;
    state.dragging = true;
    state.moved = false;
    state.startX = event.clientX;
    state.scrollLeft = container.scrollLeft;
    container.setPointerCapture?.(event.pointerId);
  }

  function onPointerMove(event) {
    if (!state.dragging) return;
    const distance = event.clientX - state.startX;
    if (Math.abs(distance) > 5) state.moved = true;
    event.currentTarget.scrollLeft = state.scrollLeft - distance;
  }

  function onPointerUp(event) {
    if (!state.dragging) return;
    state.dragging = false;
    state.suppressClick = state.moved;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    window.setTimeout(() => {
      state.suppressClick = false;
    }, 0);
  }

  function onClickCapture(event) {
    if (!state.suppressClick) return;
    event.preventDefault();
    event.stopPropagation();
  }

  return {
    state: readonly(state),
    onPointerDown,
    onPointerMove,
    onPointerUp,
    onClickCapture,
  };
}
