import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';

/** Optional flat-table windowing. Drafts and selection stay in the parent. */
export function useVirtualTable(props, region) {
  const enabled = computed(() => props.virtualRows && !props.groups && !Object.keys(props.rowSpans).length);
  const viewport = reactive({ top: 0, height: 360, header: 0 });
  const revision = ref(0), pinned = ref(null);
  const heights = new Map(), elements = new Map();
  const overscan = 4;
  let observer, scrollElement;
  const geometry = computed(() => {
    revision.value;
    let offset = 0;
    return props.rows.map((row, index) => {
      const height = heights.get(row.id) || props.virtualEstimate;
      const result = { row, index, offset, height };
      offset += height;
      return result;
    });
  });
  const entries = computed(() => {
    if (!enabled.value) return [];
    const rows = geometry.value;
    const top = Math.max(0, viewport.top - viewport.header);
    let start = rows.findIndex(row => row.offset + row.height > top);
    if (start < 0) start = Math.max(0, rows.length - 1);
    let end = start;
    while (end < rows.length && rows[end].offset < top + viewport.height) end++;
    start = Math.max(0, start - overscan); end = Math.min(rows.length, end + overscan);
    const indices = new Set(Array.from({ length: end - start }, (_, i) => start + i));
    const focus = rows.findIndex(row => row.row.id === pinned.value);
    if (focus >= 0) indices.add(focus);
    const result = [];
    let offset = 0;
    for (const index of [...indices].sort((a,b) => a-b)) {
      const row = rows[index];
      if (row.offset > offset) result.push({ key: `space-${index}`, spacer: row.offset - offset });
      result.push({ ...row, key: row.row.id });
      offset = row.offset + row.height;
    }
    const total = rows.length ? rows.at(-1).offset + rows.at(-1).height : 0;
    if (total > offset) result.push({ key: 'space-end', spacer: total - offset });
    return result;
  });
  function measureViewport() {
    const el = region.value;
    if (!el) return;
    const scroll = scrollElement || el;
    viewport.top = scroll === el ? el.scrollTop : Math.max(0, scroll.getBoundingClientRect().top - el.getBoundingClientRect().top);
    viewport.height = scroll.clientHeight || 360;
    viewport.header = el.querySelector('thead')?.getBoundingClientRect().height || 0;
  }
  function rowRef(element, id) {
    if (!enabled.value) return;
    const old = elements.get(id);
    if (old === element) return;
    if (old) observer?.unobserve(old);
    if (!element) { elements.delete(id); return; }
    elements.set(id, element);
    if (enabled.value) observer?.observe(element);
  }
  async function revealRow(id) {
    if (!enabled.value) return;
    const row = geometry.value.find(row => row.row.id === id);
    if (!row || !region.value) return;
    pinned.value = id;
    const scroll = scrollElement || region.value;
    if (scroll === region.value) scroll.scrollTop = row.offset;
    else scroll.scrollTop += region.value.getBoundingClientRect().top - scroll.getBoundingClientRect().top + row.offset;
    measureViewport();
    await nextTick();
  }
  function focus(event) {
    const row = event.target.closest('[data-virtual-row-index]');
    if (row) pinned.value = props.rows[Number(row.dataset.virtualRowIndex)]?.id ?? null;
  }
  function focusable(root) {
    return [...root.querySelectorAll('input,button,select,textarea,a[href],[tabindex="0"]')]
      .filter(el => !el.disabled && el.tabIndex >= 0 && el.getClientRects().length);
  }
  async function keydown(event) {
    if (!enabled.value || event.key !== 'Tab' || event.defaultPrevented) return;
    const row = event.target.closest('[data-virtual-row-index]');
    if (!row || !region.value.contains(row)) return;
    const controls = focusable(row);
    const edge = event.shiftKey ? controls[0] : controls.at(-1);
    if (event.target !== edge) return;
    const step = event.shiftKey ? -1 : 1;
    let index = Number(row.dataset.virtualRowIndex) + step;
    if (!props.rows[index]) return;
    event.preventDefault();
    // Even a currently mounted neighbour can disappear when a pending scroll
    // update flushes. Mount and focus explicitly at every row boundary.
    for (; props.rows[index]; index += step) {
      const next = props.rows[index];
      await revealRow(next.id);
      const element = elements.get(next.id);
      const targets = element ? focusable(element) : [];
      const target = event.shiftKey ? targets.at(-1) : targets[0];
      if (target) { target.focus(); return; }
    }
    // Disabled/read-only trailing rows must not trap the keyboard in the table.
    const outside = focusable(document).filter(el => !region.value.contains(el));
    const direction = event.shiftKey ? Node.DOCUMENT_POSITION_PRECEDING : Node.DOCUMENT_POSITION_FOLLOWING;
    const candidates = outside.filter(el => region.value.compareDocumentPosition(el) & direction);
    (event.shiftKey ? candidates.at(-1) : candidates[0])?.focus();
  }
  onMounted(() => {
    if (!enabled.value) return;
    // The existing dialog body owns vertical scrolling; the table region
    // continues to own horizontal scrolling. Do not introduce a nested viewport.
    scrollElement = region.value.closest('.pm-dialog-body') || region.value;
    if (scrollElement !== region.value) scrollElement.addEventListener('scroll', measureViewport, { passive: true });
    observer = new ResizeObserver(records => {
      let changed = false;
      for (const record of records) {
        if (record.target === region.value || record.target === scrollElement) continue;
        const index = Number(record.target.dataset.virtualRowIndex), row = props.rows[index];
        const height = record.target.getBoundingClientRect().height;
        if (row && height > 0 && heights.get(row.id) !== height) { heights.set(row.id, height); changed = true; }
      }
      if (changed) revision.value++;
      measureViewport();
    });
    observer.observe(scrollElement);
    elements.forEach(el => { if (enabled.value) observer.observe(el); });
    measureViewport();
  });
  watch(() => props.rows, async () => {
    const ids = new Set(props.rows.map(row => row.id));
    for (const id of heights.keys()) if (!ids.has(id)) heights.delete(id);
    if (!ids.has(pinned.value)) pinned.value = null;
    await nextTick(); measureViewport();
  });
  onBeforeUnmount(() => { observer?.disconnect(); scrollElement?.removeEventListener('scroll', measureViewport); });
  return reactive({ enabled, entries, rowRef, revealRow, focus, keydown, measureViewport });
}
