import { nextTick, onBeforeUnmount, reactive, watch, watchPostEffect } from 'vue';

// Each application owns its copy. Only data pages are shared with the API;
// scroll state and pending requests live for the lifetime of this list.
export function proposalPage(data, requested = 1) {
  const total = data.total ?? data.count ?? 0;
  const pages = data.pages ?? Math.max(1, Math.ceil(total / 20));
  return { items: data.items ?? data.results ?? [], total, pages, page: Math.min(requested, pages) };
}

/** @param {any} options */
export function useProposalFeed({ read, key, root, active = () => true, initialPage = () => 1, invalidated = () => {}, settled = () => {} }) {
  const state = reactive({ items: /** @type {any[]} */ ([]), total: 0, page: 0, pages: 1,
    loading: false, loadingMore: false, error: '', moreError: '', hasMore: false,
    reload, more, retry, clear, remember });
  let generation = 0, controller, disposed = false, frame = 0, position = { top: 0, left: 0 }, restorePending = false;
  let retryAppend = false, observer, resize, attributes, connectedRoot, connectedEnd;
  const selector = '[data-proposal-id], [data-preview-proposal-id]';
  const idOf = node => node?.dataset.proposalId || node?.dataset.previewProposalId;
  function visible() {
    const element = root();
    return !disposed && !document.hidden && active() && !!element?.getClientRects().length && element.clientHeight > 0
      && !element.closest('[inert], [aria-hidden="true"]');
  }
  function remember() {
    const element = root();
    if (!element?.getClientRects().length || restorePending) return;
    const bounds = element.getBoundingClientRect();
    const anchor = [...element.querySelectorAll(selector)].find(node => node.getBoundingClientRect().bottom > bounds.top + 1);
    position = { top: element.scrollTop, left: element.scrollLeft,
      ...(anchor ? { id: idOf(anchor), offset: anchor.getBoundingClientRect().top - bounds.top } : {}) };
  }
  function restore() {
    if (!restorePending || !visible()) return;
    const element = root();
    const anchor = position.id && [...element.querySelectorAll(selector)].find(node => idOf(node) === position.id);
    element.scrollLeft = position.left;
    element.scrollTop = anchor ? element.scrollTop + anchor.getBoundingClientRect().top - element.getBoundingClientRect().top - (position.offset || 0) : position.top;
    restorePending = false;
  }
  function schedule() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      restore();
      const element = root();
      if (visible() && !restorePending && !state.loading && !state.loadingMore && !state.error && !state.moreError
        && state.hasMore && element.scrollHeight - element.scrollTop - element.clientHeight <= 160) void more();
    });
  }
  function stop() { generation++; controller?.abort(); state.loading = state.loadingMore = false; }
  function clear() {
    stop(); state.items = []; state.total = 0; state.page = 0; state.pages = 1;
    state.error = state.moreError = ''; state.hasMore = false; position = { top: 0, left: 0 }; restorePending = false;
  }
  function fail(reason, append) {
    const status = Number(reason.status || reason.code);
    if ([401, 403, 404, 409].includes(status)) {
      state.items = []; state.total = 0; state.hasMore = false;
      state.error = reason.message || '当前无权访问提议。'; invalidated(reason); return;
    }
    retryAppend = append;
    if (state.items.length) state.moreError = reason.message || '提议加载失败，请重试。';
    else state.error = reason.message || '提议加载失败，请重试。';
  }
  async function reload({ preserve = false, target = 1 } = {}) {
    if (!key() || disposed) { clear(); return; }
    if (preserve) remember();
    else { position = { top: 0, left: 0 }; restorePending = true; }
    const count = preserve ? Math.max(1, state.page) : Math.max(1, Number(target) || 1);
    stop(); const token = generation; controller = new AbortController(); const signal = controller.signal;
    state.loading = true; state.error = state.moreError = '';
    if (!preserve) { state.items = []; state.page = 0; state.hasMore = false; }
    try {
      let result, rows = [], last = 0;
      const seen = new Set();
      for (let page = 1; page <= count; page++) {
        result = proposalPage(await read(page, signal), page);
        if (token !== generation || signal.aborted) return;
        for (const row of result.items) if (!seen.has(row.id)) { seen.add(row.id); rows.push(row); }
        last = result.page;
        if (page >= result.pages || !result.items.length || result.page < page) break;
      }
      state.items = rows; state.total = result.total; state.pages = result.pages; state.page = last;
      state.hasMore = last < result.pages && result.items.length > 0;
      if (!preserve && count > 1) {
        const anchor = rows[Math.min((Math.min(count, last) - 1) * 20, Math.max(0, rows.length - 1))];
        if (anchor) position = { top: 0, left: 0, id: anchor.id, offset: 0 };
      }
      restorePending = true;
    } catch (reason) { if (token === generation && !signal.aborted) fail(reason, false); }
    finally {
      if (token === generation) { state.loading = false; await nextTick(); restore(); settled(); schedule(); }
    }
  }
  async function more() {
    if (!visible() || !state.hasMore || state.loading || state.loadingMore || state.error || state.moreError) return;
    const token = generation, page = state.page + 1;
    controller = new AbortController(); const signal = controller.signal; state.loadingMore = true;
    try {
      const result = proposalPage(await read(page, signal), page);
      if (token !== generation || signal.aborted) return;
      if (result.page < page) return reload({ preserve: true });
      const seen = new Set(state.items.map(row => row.id));
      state.items.push(...result.items.filter(row => { if (seen.has(row.id)) return false; seen.add(row.id); return true; }));
      state.total = result.total; state.pages = result.pages; state.page = result.page;
      state.hasMore = result.page >= page && page < result.pages && result.items.length > 0;
    } catch (reason) {
      if (token === generation && !signal.aborted) {
        // A disappearing last page must be checked from page one before treating
        // a 404 as lost project access. The first-page read still authorizes it.
        if (Number(reason.status || reason.code) === 404) return reload({ preserve: true });
        fail(reason, true);
      }
    }
    finally { if (token === generation) { state.loadingMore = false; await nextTick(); settled(); schedule(); } }
  }
  function retry() { const append = retryAppend; state.error = state.moreError = ''; return append ? more() : reload({ preserve: !!state.items.length, target: initialPage() }); }
  function scrolled() { remember(); schedule(); }
  function disconnect() {
    observer?.disconnect(); resize?.disconnect(); attributes?.disconnect();
    connectedRoot?.removeEventListener('scroll', scrolled);
  }
  watch(() => key(), value => value ? void reload({ target: initialPage() }) : clear(), { immediate: true });
  watch(() => active(), async value => { if (!value) remember(); else { await nextTick(); restore(); schedule(); } }, { flush: 'post' });
  watchPostEffect(() => {
    // Reconnect when a conditional table/empty state is mounted.
    void state.items.length; void state.loading;
    const element = root(), end = element?.querySelector('[data-proposal-feed-end]');
    if (element !== connectedRoot || end !== connectedEnd) {
      disconnect(); connectedRoot = element; connectedEnd = end;
      if (element) {
        element.addEventListener('scroll', scrolled, { passive: true });
        if (typeof IntersectionObserver !== 'undefined' && end) {
          observer = new IntersectionObserver(schedule, { root: element, rootMargin: '0px 0px 160px 0px' }); observer.observe(end);
        }
        if (typeof ResizeObserver !== 'undefined') { resize = new ResizeObserver(schedule); resize.observe(element); }
        attributes = new MutationObserver(schedule);
        for (let node = element; node; node = node.parentElement) attributes.observe(node, { attributes: true, attributeFilter: ['inert', 'hidden', 'style', 'class', 'aria-hidden'] });
      }
    }
    schedule();
  });
  document.addEventListener('visibilitychange', schedule);
  onBeforeUnmount(() => { disposed = true; stop(); disconnect(); cancelAnimationFrame(frame); document.removeEventListener('visibilitychange', schedule); state.items = []; });
  return state;
}
