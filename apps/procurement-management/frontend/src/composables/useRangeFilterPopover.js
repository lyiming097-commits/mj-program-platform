import { nextTick, onScopeDispose, ref } from "vue";
import { hasOpenChildPicker, pickerContains } from "@platform-ui/picker-dom.js";

export function useRangeFilterPopover({ root, panel, trigger, disabled, reset }) {
  const open = ref(false), position = ref({});
  let hostObserver, sizeObserver;
  function locate() {
    if (!open.value || !root.value || !panel.value) return;
    const rect = trigger.value.getBoundingClientRect();
    if (!root.value.isConnected || root.value.closest('[inert], [aria-hidden="true"], [hidden]')) return close();
    const view = window.visualViewport;
    const left = (view?.offsetLeft || 0) + 8, topEdge = (view?.offsetTop || 0) + 8;
    const right = left + (view?.width || innerWidth) - 16, bottom = topEdge + (view?.height || innerHeight) - 16;
    const width = Math.min(300, right - left);
    const height = Math.min(panel.value.scrollHeight + 2, bottom - topEdge);
    const below = bottom - rect.bottom - 6;
    const top = below < height && rect.top - topEdge > below ? rect.top - height - 6 : rect.bottom + 6;
    let layer = 90;
    for (let host = root.value; host; host = host.parentElement) {
      const hostLayer = Number(getComputedStyle(host).zIndex);
      if (Number.isFinite(hostLayer)) layer = Math.max(layer, hostLayer + 10);
    }
    position.value = {
      zIndex: layer,
      left: `${Math.max(left, Math.min(rect.left, right - width))}px`,
      top: `${Math.max(topEdge, Math.min(top, bottom - height))}px`,
      width: `${width}px`, maxHeight: `${bottom - topEdge}px`,
    };
  }
  function outside(event) { if (!pickerContains(root.value, event.target)) close(); }
  function key(event) {
    if (event.key !== "Escape" || hasOpenChildPicker(panel.value)) return;
    event.preventDefault();
    event.stopPropagation();
    close(true);
  }
  function listen(add) {
    const method = add ? "addEventListener" : "removeEventListener";
    document[method]("pointerdown", outside, true);
    document[method]("focusin", outside, true);
    document[method]("keydown", key, true);
    window[method]("resize", locate);
    window[method]("scroll", locate, true);
    window.visualViewport?.[method]("resize", locate);
    window.visualViewport?.[method]("scroll", locate);
  }
  function close(restoreFocus = false) {
    open.value = false;
    listen(false);
    hostObserver?.disconnect();
    sizeObserver?.disconnect();
    if (restoreFocus) nextTick(() => { if (trigger.value?.isConnected) trigger.value.focus(); });
  }
  async function toggle() {
    if (open.value) return close(true);
    if (disabled()) return;
    reset();
    open.value = true;
    listen(true);
    await nextTick();
    if (!open.value) return;
    locate();
    if (!open.value) return;
    hostObserver = new MutationObserver(locate);
    for (let host = root.value; host; host = host.parentElement) hostObserver.observe(host, { attributes: true, attributeFilter: ["inert", "aria-hidden", "hidden"] });
    sizeObserver = new ResizeObserver(locate);
    if (panel.value) sizeObserver.observe(panel.value);
    panel.value?.querySelector('input, button')?.focus();
  }
  onScopeDispose(() => close());
  return { open, position, toggle, close };
}
