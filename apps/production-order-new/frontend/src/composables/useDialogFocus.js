import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

// Keep drawers and dialogs on the same interaction path as the CRM workspace:
// focus enters the surface, Tab stays inside it, Escape closes it, and focus
// returns to the control that opened it.
const FOCUSABLE_SELECTOR = [
  "button:not([disabled]):not([tabindex='-1'])",
  "input:not([disabled]):not([type='hidden']):not([tabindex='-1'])",
  "select:not([disabled]):not([tabindex='-1'])",
  "textarea:not([disabled]):not([tabindex='-1'])",
  "a[href]:not([tabindex='-1'])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

// A drawer is rendered through a body teleport, so locking only the drawer's
// own scroll area still lets the page underneath move when the browser chains
// wheel/touch scrolling at an edge. Keep a small reference-counted lock here so
// nested dialogs can share the document lock without clobbering each other's
// original inline styles.
const documentScrollLock = {
  count: 0,
  html: null,
  body: null,
};

function lockDocumentScroll() {
  if (typeof document === "undefined") return;
  if (documentScrollLock.count === 0) {
    const html = document.documentElement;
    const body = document.body;
    documentScrollLock.html = {
      overflow: html.style.overflow,
      overscrollBehavior: html.style.overscrollBehavior,
    };
    documentScrollLock.body = {
      overflow: body.style.overflow,
      overscrollBehavior: body.style.overscrollBehavior,
      paddingRight: body.style.paddingRight,
    };
    const scrollbarWidth = Math.max(0, window.innerWidth - html.clientWidth);
    html.style.overflow = "hidden";
    html.style.overscrollBehavior = "none";
    body.style.overflow = "hidden";
    body.style.overscrollBehavior = "none";
    // Avoid a horizontal layout shift when a desktop scrollbar disappears.
    if (scrollbarWidth > 0) body.style.paddingRight = `${scrollbarWidth}px`;
  }
  documentScrollLock.count += 1;
}

function unlockDocumentScroll() {
  if (typeof document === "undefined" || documentScrollLock.count <= 0) return;
  documentScrollLock.count -= 1;
  if (documentScrollLock.count > 0) return;
  const html = document.documentElement;
  const body = document.body;
  const previousHtml = documentScrollLock.html || {};
  const previousBody = documentScrollLock.body || {};
  html.style.overflow = previousHtml.overflow || "";
  html.style.overscrollBehavior = previousHtml.overscrollBehavior || "";
  body.style.overflow = previousBody.overflow || "";
  body.style.overscrollBehavior = previousBody.overscrollBehavior || "";
  body.style.paddingRight = previousBody.paddingRight || "";
  documentScrollLock.html = null;
  documentScrollLock.body = null;
}

function isFocusable(element) {
  return element instanceof HTMLElement
    && !element.hasAttribute("hidden")
    && element.getAttribute("aria-hidden") !== "true"
    && element.getClientRects().length > 0;
}

/**
 * Manage keyboard focus for a mounted dialog or a dialog controlled by a ref.
 * `open` is optional: omit it when the component itself is mounted with the
 * dialog (for example an order detail drawer), or pass a ref when the dialog
 * lives inside a page and toggles with v-if (for example the workshop drawer).
 */
export function useDialogFocus(dialogRef, {
  open = null,
  initialSelector = "",
  fallbackFocusSelector = "",
  onEscape,
  lockScroll = false,
} = {}) {
  const opener = ref(null);
  let wasOpen = false;
  let scrollLocked = false;

  function focusableElements() {
    return Array.from(dialogRef.value?.querySelectorAll(FOCUSABLE_SELECTOR) || []).filter(isFocusable);
  }

  function focusInitial() {
    const root = dialogRef.value;
    if (!root) return;
    const preferred = initialSelector ? root.querySelector(initialSelector) : null;
    const target = isFocusable(preferred) ? preferred : focusableElements()[0] || root;
    target.focus?.({ preventScroll: true });
  }

  function enterDialog() {
    if (wasOpen) return;
    wasOpen = true;
    if (lockScroll && !scrollLocked) {
      lockDocumentScroll();
      scrollLocked = true;
    }
    const active = document.activeElement;
    opener.value = active instanceof HTMLElement && !dialogRef.value?.contains(active) ? active : null;
    nextTick(focusInitial);
  }

  function leaveDialog() {
    if (!wasOpen) return;
    wasOpen = false;
    if (scrollLocked) {
      unlockDocumentScroll();
      scrollLocked = false;
    }
    const previousTarget = opener.value;
    opener.value = null;
    const fallbackSelector = typeof fallbackFocusSelector === "function"
      ? fallbackFocusSelector()
      : fallbackFocusSelector;
    let target = previousTarget;
    if (!target || !target.isConnected || target.hasAttribute("disabled")) {
      try {
        target = fallbackSelector ? document.querySelector(fallbackSelector) : null;
      } catch {
        target = null;
      }
    }
    if (!target || !target.isConnected || target.hasAttribute("disabled")) return;
    nextTick(() => target.focus({ preventScroll: true }));
  }

  function handleKeydown(event) {
    // Nested controls may consume Escape themselves (for example, closing an
    // open combobox). Do not let that same key press close the parent dialog.
    if (event.defaultPrevented) return;
    if (event.key === "Escape") {
      event.preventDefault();
      onEscape?.(event);
      return;
    }
    if (event.key !== "Tab") return;
    const elements = focusableElements();
    if (!elements.length) {
      event.preventDefault();
      dialogRef.value?.focus?.({ preventScroll: true });
      return;
    }
    const first = elements[0];
    const last = elements[elements.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus({ preventScroll: true });
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus({ preventScroll: true });
    }
  }

  if (open) {
    watch(open, (value) => {
      if (value) nextTick(enterDialog);
      else leaveDialog();
    }, { flush: "post", immediate: true });
  } else {
    onMounted(enterDialog);
  }

  onBeforeUnmount(leaveDialog);

  return { handleKeydown, focusInitial };
}
