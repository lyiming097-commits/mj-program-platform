import { onBeforeUnmount, shallowRef, watch } from 'vue';

/** Position the state inside the visible body without changing the scroll owner. */
export function useTablePlaceholder(region, anchor, active) {
  const style = shallowRef({ visibility: 'hidden' });
  let frame = 0, observer, parents = [];
  const clips = value => /^(auto|scroll|hidden|clip|overlay)$/.test(value);
  const containsFixed = css => css.transform !== 'none' || css.perspective !== 'none'
    || css.filter !== 'none' || (css.backdropFilter && css.backdropFilter !== 'none')
    || /\b(layout|paint|strict|content)\b/.test(css.contain)
    || /\b(transform|perspective|filter)\b/.test(css.willChange);
  const motionEvents = ['transitionend', 'transitioncancel', 'animationend', 'animationcancel'];
  function motionEnd(event) {
    if (event.target === region.value || parents.includes(event.target)) schedule();
  }

  function updateStyle(next) {
    const previous = style.value;
    const keys = Object.keys(next);
    if (keys.length !== Object.keys(previous).length || keys.some(key => next[key] !== previous[key])) {
      style.value = next;
    }
  }

  function measure() {
    frame = 0;
    const element = region.value;
    if (!active.value || !anchor.value || !element?.clientWidth || !element.clientHeight) {
      updateStyle({ visibility: 'hidden' });
      return;
    }
    const bounds = element.getBoundingClientRect();
    const originLeft = bounds.left + element.clientLeft;
    const originTop = bounds.top + element.clientTop;
    const viewport = window.visualViewport;
    let left = Math.max(originLeft, viewport?.offsetLeft || 0);
    let top = Math.max(originTop, viewport?.offsetTop || 0);
    let right = Math.min(originLeft + element.clientWidth, (viewport?.offsetLeft || 0) + (viewport?.width || innerWidth));
    let bottom = Math.min(originTop + element.clientHeight, (viewport?.offsetTop || 0) + (viewport?.height || innerHeight));
    let viewportFixed = getComputedStyle(element).position === 'fixed';
    const rootCss = getComputedStyle(document.documentElement);
    for (const parent of parents) {
      const css = getComputedStyle(parent), rect = parent.getBoundingClientRect();
      // A viewport-fixed dialog escapes overflow on body / its normal ancestors.
      // A transformed or contained ancestor establishes a new fixed containing block.
      if (css.display === 'contents' || (viewportFixed && !containsFixed(css))) continue;
      viewportFixed = false;
      // With visible root overflow, body overflow is propagated to the viewport.
      // Its short content box is not an additional clipping boundary.
      if (parent === document.body && rootCss.overflowX === 'visible' && rootCss.overflowY === 'visible'
        && !/\b(layout|paint|strict|content)\b/.test(`${css.contain} ${rootCss.contain}`)) continue;
      if (clips(css.overflowX)) {
        left = Math.max(left, rect.left + parent.clientLeft);
        right = Math.min(right, rect.left + parent.clientLeft + parent.clientWidth);
      }
      if (clips(css.overflowY)) {
        top = Math.max(top, rect.top + parent.clientTop);
        bottom = Math.min(bottom, rect.top + parent.clientTop + parent.clientHeight);
      }
      if (css.position === 'fixed') viewportFixed = true;
    }
    // Both header rows remain outside the state, including sticky headers.
    const header = element.querySelector('thead');
    if (header) top = Math.max(top, header.getBoundingClientRect().bottom);
    const anchorBounds = anchor.value.getBoundingClientRect();
    updateStyle({
      visibility: right > left && bottom > top ? 'visible' : 'hidden',
      left: `${left - anchorBounds.left}px`,
      top: `${top - anchorBounds.top}px`,
      width: `${Math.max(0, right - left)}px`,
      height: `${Math.max(0, bottom - top)}px`,
    });
  }
  function schedule() {
    if (!frame) frame = requestAnimationFrame(measure);
  }
  function stop() {
    observer?.disconnect();
    observer = undefined;
    window.removeEventListener('scroll', schedule, true);
    window.removeEventListener('resize', schedule);
    motionEvents.forEach(name => window.removeEventListener(name, motionEnd, true));
    window.visualViewport?.removeEventListener('scroll', schedule);
    window.visualViewport?.removeEventListener('resize', schedule);
    if (frame) cancelAnimationFrame(frame);
    frame = 0;
    parents = [];
  }
  watch([region, anchor, active], ([element, stateAnchor, enabled]) => {
    stop();
    if (!element || !stateAnchor || !enabled) {
      updateStyle({ visibility: 'hidden' });
      return;
    }
    for (let parent = element.parentElement; parent; parent = parent.parentElement) parents.push(parent);
    observer = new ResizeObserver(schedule);
    [element, element.querySelector('thead'), ...parents].filter(Boolean).forEach(node => observer.observe(node));
    // Capture includes outer dialog scrolling as well as the table's own scroll.
    window.addEventListener('scroll', schedule, { capture: true, passive: true });
    window.addEventListener('resize', schedule, { passive: true });
    // Translated drawer entrances change clipping without triggering ResizeObserver.
    motionEvents.forEach(name => window.addEventListener(name, motionEnd, true));
    window.visualViewport?.addEventListener('scroll', schedule, { passive: true });
    window.visualViewport?.addEventListener('resize', schedule, { passive: true });
    // The post-flush anchor is ready: position before paint instead of hiding
    // an already visible state until a later frame when listeners are rebound.
    measure();
  }, { flush: 'post' });
  onBeforeUnmount(stop);
  return style;
}
