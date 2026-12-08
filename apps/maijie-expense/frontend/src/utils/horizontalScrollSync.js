export function createHorizontalScrollSync(viewport, scrollbar, {
  requestFrame = (callback) => window.requestAnimationFrame(callback),
  cancelFrame = (id) => window.cancelAnimationFrame(id),
} = {}) {
  const positions = new Map([[viewport, viewport.scrollLeft], [scrollbar, scrollbar.scrollLeft]]);
  let frame = null;
  let source = null;

  function flush() {
    frame = null;
    const target = source === viewport ? scrollbar : viewport;
    const position = source.scrollLeft;
    positions.set(source, position);
    if (target.scrollLeft !== position) target.scrollLeft = position;
    // Scroll events arrive asynchronously; remember the browser's applied position to ignore feedback.
    positions.set(target, target.scrollLeft);
    source = null;
  }

  function schedule(origin, force = false) {
    if (!force && origin.scrollLeft === positions.get(origin)) return;
    positions.set(origin, origin.scrollLeft);
    source = origin;
    if (frame === null) frame = requestFrame(flush);
  }

  const onTableScroll = () => schedule(viewport);
  const onBarScroll = () => schedule(scrollbar);
  viewport.addEventListener("scroll", onTableScroll, { passive: true });
  scrollbar.addEventListener("scroll", onBarScroll, { passive: true });

  return {
    refresh() {
      if (frame === null && scrollbar.scrollLeft !== viewport.scrollLeft) schedule(viewport, true);
    },
    dispose() {
      viewport.removeEventListener("scroll", onTableScroll);
      scrollbar.removeEventListener("scroll", onBarScroll);
      if (frame !== null) cancelFrame(frame);
      frame = null;
      source = null;
    },
  };
}
