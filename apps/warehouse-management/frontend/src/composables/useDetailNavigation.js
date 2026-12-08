import { computed, nextTick, ref } from "vue";
import { recordReference } from "../data/recordReference.js";

// Only the host owns a drawer. Entries retain their mounted content and local
// state while another detail is visible, then release it when popped.
export function useDetailNavigation() {
  const entries = ref([]);
  const current = computed(() => entries.value.at(-1) || null);
  const views = new Map();
  let sequence = 0;

  function entry(value, focus = null) {
    return { ...value, key: ++sequence, focus, scroll: [], dirty: false, busy: false, modal: false, loaded: false, loading: false, error: "" };
  }
  function reset(value) {
    views.clear();
    entries.value = value ? [entry(value)] : [];
  }
  function registerView(key, element) {
    if (element) views.set(key, element);
    else views.delete(key);
  }
  function capture() {
    const view = views.get(current.value?.key);
    if (view) current.value.scroll = [view, ...view.querySelectorAll("*")]
      .filter(element => element.scrollTop || element.scrollLeft)
      .map(element => ({ element, top: element.scrollTop, left: element.scrollLeft }));
  }
  function push(value, focus) {
    if (!current.value || (current.value.type === value.type && current.value.kind === value.kind && current.value.id === value.id
      && (value.type !== "source" || current.value.source.sourceType === value.source.sourceType))) return false;
    capture();
    entries.value.push(entry(value, focus));
    return true;
  }
  function openRecord(value, focus) {
    const reference = recordReference(value);
    return push({ type: "record", kind: reference.kind, id: reference.record.id }, focus);
  }
  function openSource(value, focus) {
    if (!["inbound", "outbound"].includes(value?.kind) || !value?.source?.sourceType || !String(value.source.id || "").trim()) {
      throw new Error("关联来源引用无效，无法打开详情；请重新加载原单据");
    }
    return push({ type: "source", kind: value.kind, id: String(value.source.id), source: value.source, initialTab: "detail" }, focus);
  }
  async function back() {
    if (entries.value.length < 2) return false;
    const previous = entries.value.pop();
    await nextTick();
    for (const position of current.value.scroll) {
      position.element.scrollTop = position.top;
      position.element.scrollLeft = position.left;
    }
    if (previous.focus?.isConnected && previous.focus.getClientRects().length) previous.focus.focus({ preventScroll: true });
    return true;
  }

  return { entries, current, reset, registerView, openRecord, openSource, back };
}
