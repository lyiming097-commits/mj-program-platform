function releasedOnBackdrop(event, element) {
  // Touch/pen and draggable content can capture the pointer. Use the hit
  // location, since event.target then remains the element holding capture.
  const document = element.ownerDocument;
  if (document?.elementFromPoint && Number.isFinite(event.clientX) && Number.isFinite(event.clientY)) {
    return document.elementFromPoint(event.clientX, event.clientY) === element;
  }
  return event.target === element;
}

/** Bind to the actual backdrop, which may also contain the dialog panel. */
export function bindBackdropDismiss(element, onDismiss) {
  const document = element.ownerDocument;
  const window = document.defaultView;
  let callback = onDismiss;
  let pressed = null;
  let completed = null;

  function reset() {
    pressed = null;
    completed = null;
  }

  function pointerdown(event) {
    reset();
    if (event.target !== element || event.isPrimary === false || event.button !== 0 || element.disabled) return;
    pressed = { pointerId: event.pointerId };
  }

  function pointerup(event) {
    const start = pressed;
    reset();
    if (start && start.pointerId === event.pointerId && event.isPrimary !== false
      && event.button === 0 && releasedOnBackdrop(event, element)) {
      completed = start;
    }
  }

  function click(event) {
    const gesture = completed;
    reset();
    if (event.target !== element) return;
    // A nested backdrop must never dismiss its parent as the event bubbles.
    event.stopPropagation();
    const keyboardActivation = element.tagName === "BUTTON" && event.detail === 0
      && (event.pointerId == null || event.pointerId === -1);
    const matchingPointer = gesture && (event.pointerId == null || event.pointerId === gesture.pointerId);
    if (!element.disabled && (keyboardActivation || matchingPointer) && typeof callback === "function") {
      // Close on click, after mouseup, so removing the mask cannot expose
      // underlying controls to the remainder of this same click.
      callback(event);
    }
  }

  function visibilitychange() {
    if (document.hidden) reset();
  }

  // Document capture also observes gestures starting/ending outside this
  // element and descendants that stop propagation. No stale press survives.
  document.addEventListener("pointerdown", pointerdown, true);
  document.addEventListener("pointerup", pointerup, true);
  document.addEventListener("pointercancel", reset, true);
  document.addEventListener("visibilitychange", visibilitychange);
  window.addEventListener("blur", reset);
  element.addEventListener("click", click);

  return {
    update(value) { callback = value; },
    destroy() {
      reset();
      document.removeEventListener("pointerdown", pointerdown, true);
      document.removeEventListener("pointerup", pointerup, true);
      document.removeEventListener("pointercancel", reset, true);
      document.removeEventListener("visibilitychange", visibilitychange);
      window.removeEventListener("blur", reset);
      element.removeEventListener("click", click);
    },
  };
}

const bindings = new WeakMap();

/** Vue: import { backdropDismiss as vBackdropDismiss } and use v-backdrop-dismiss="close". */
export const backdropDismiss = {
  mounted(element, binding) {
    bindings.set(element, bindBackdropDismiss(element, binding.value));
  },
  updated(element, binding) {
    bindings.get(element)?.update(binding.value);
  },
  beforeUnmount(element) {
    bindings.get(element)?.destroy();
    bindings.delete(element);
  },
};

// Compatibility for existing external consumers. New surfaces use the
// directive above so dismissal occurs only after the completed click.
export function createBackdropDismissHandlers(onDismiss) {
  let pressedBackdrop = null;

  function reset() {
    pressedBackdrop = null;
  }

  function pointerdown(event) {
    reset();
    if (event.target !== event.currentTarget) return;
    if (event.isPrimary === false) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    pressedBackdrop = {
      element: event.currentTarget,
      pointerId: event.pointerId,
    };
  }

  function pointerup(event) {
    const pressed = pressedBackdrop;
    reset();
    if (
      !pressed
      || pressed.element !== event.currentTarget
      || pressed.pointerId !== event.pointerId
      || !releasedOnBackdrop(event, event.currentTarget)
    ) return;
    onDismiss(event);
  }

  return {
    pointerdown,
    pointerup,
    pointercancel: reset,
  };
}
