import { nextTick } from 'vue';

function visibleOptions(root, selector) {
  return Array.from(root.querySelectorAll(selector)).filter(el => el.offsetParent !== null);
}

function relativeTop(el, ancestor) {
  const elRect = el.getBoundingClientRect();
  const ancestorRect = ancestor.getBoundingClientRect();
  return elRect.top - ancestorRect.top + ancestor.scrollTop;
}

function resolveRoot(source, options) {
  if (options.root) return options.root;
  const node = source?.target || source;
  if (!node?.closest) return null;
  return node.closest(options.rootSelector || '.crm-filter-menu,[data-keyboard-menu]');
}

export function keepKeyboardHighlightVisible(source, activeIndex, options = {}) {
  nextTick(() => {
    requestAnimationFrame(() => {
      const root = resolveRoot(source, options);
      if (!root || activeIndex == null || activeIndex < 0) return;

      const scroller = options.scrollSelector ? root.querySelector(options.scrollSelector) : root;
      if (!scroller) return;

      const selector = options.optionSelector || '[data-keyboard-option],.crm-filter-option';
      const items = visibleOptions(root, selector);
      const active = items[activeIndex];
      if (!active) return;

      const stickyHeader = options.stickyHeaderSelector === null ? null : root.querySelector(options.stickyHeaderSelector || '.crm-filter-search-wrap');
      const topInset = stickyHeader && scroller === root ? stickyHeader.getBoundingClientRect().height : 0;
      const itemTop = relativeTop(active, scroller);
      const itemBottom = itemTop + active.getBoundingClientRect().height;
      const visibleTop = scroller.scrollTop + topInset;
      const visibleBottom = scroller.scrollTop + scroller.clientHeight;

      if (itemTop < visibleTop) {
        scroller.scrollTop = Math.max(0, itemTop - topInset);
      } else if (itemBottom > visibleBottom) {
        scroller.scrollTop = itemBottom - scroller.clientHeight;
      }
    });
  });
}

export function resetKeyboardMenuScroll(options = {}) {
  nextTick(() => {
    requestAnimationFrame(() => {
      const rootSelector = options.rootSelector || '.crm-filter-menu,[data-keyboard-menu]';
      document.querySelectorAll(rootSelector).forEach(root => {
        const scroller = options.scrollSelector ? root.querySelector(options.scrollSelector) : root;
        if (scroller) scroller.scrollTop = 0;
        root.querySelectorAll('[data-keyboard-scroll]').forEach(el => {
          el.scrollTop = 0;
        });
      });
    });
  });
}
