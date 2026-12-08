import { onBeforeUnmount, shallowRef, watch } from "vue";

const CARD_SELECTOR = ".mind-node.kind-task";
const PANE_SELECTOR = ".mind-canvas";
const VIEW_INSET = 10;
const EDITOR_WIDTH = 400;
const SIDE_MIN_WIDTH = 340;
const EDITOR_MIN_HEIGHT = 220;
const OUTSIDE_CLICK_TOLERANCE = 5;
const canvases = new WeakMap();

export function registerTaskProcessCanvas(pane, controls) {
  if (pane) canvases.set(pane, controls);
}

export function taskProcessAnchor(trigger) {
  const card = trigger?.closest?.(CARD_SELECTOR);
  const pane = card?.closest(PANE_SELECTOR);
  return pane ? { card, pane, nodeId: card.dataset.nodeId } : null;
}

function fit(start, size, min, max) {
  return Math.max(min, Math.min(start, max - size));
}

function watchOutsideClick(panel, dismiss) {
  const owner = panel.ownerDocument;
  const view = owner.defaultView;
  let press = null;
  let released = false;

  function reset() { press = null; released = false; }
  function isOutside(target) {
    if (!target || panel.contains(target) || target.closest?.('[aria-modal="true"], dialog[open]')) return false;
    const picker = target.closest?.("[data-platform-picker-trigger]");
    return !picker || !panel.contains(owner.getElementById(picker.dataset.platformPickerTrigger));
  }
  function pointerdown(event) {
    reset();
    if (event.pointerType === "mouse" && event.isPrimary && event.button === 0 && isOutside(event.target)) {
      press = { id: event.pointerId, x: event.clientX, y: event.clientY };
    }
  }
  function pointermove(event) {
    if (press?.id === event.pointerId && Math.hypot(event.clientX - press.x, event.clientY - press.y) > OUTSIDE_CLICK_TOLERANCE) reset();
  }
  function pointerup(event) {
    pointermove(event);
    released = press?.id === event.pointerId && event.button === 0
      && isOutside(owner.elementFromPoint(event.clientX, event.clientY));
  }
  function click(event) {
    const shouldDismiss = released && (event.pointerId == null || event.pointerId === press?.id)
      && event.button === 0 && event.detail > 0 && isOutside(event.target);
    reset();
    if (shouldDismiss) dismiss();
  }
  const listeners = { pointerdown, pointermove, pointerup, pointercancel: reset, click };
  for (const [type, listener] of Object.entries(listeners)) view.addEventListener(type, listener, true);
  view.addEventListener("blur", reset);
  return () => {
    for (const [type, listener] of Object.entries(listeners)) view.removeEventListener(type, listener, true);
    view.removeEventListener("blur", reset);
  };
}

export function useTaskProcessAnchor(open, anchor, panel, onOutsideClick) {
  const placement = shallowRef(null);
  let frame, markedCard, previousInert, signature, panRequest, pinnedPane;

  function markCard(card) {
    if (card === markedCard) return;
    if (markedCard) {
      markedCard.inert = previousInert;
      markedCard.removeAttribute("data-task-process-active");
    }
    markedCard = card;
    if (card) {
      previousInert = card.inert;
      card.inert = true;
      card.setAttribute("data-task-process-active", "");
    }
  }

  function update(reveal = false) {
    const context = anchor();
    if (!open() || !context?.pane.isConnected || !panel.value) return;
    const { pane } = context;
    if (!context.card?.isConnected || !pane.contains(context.card)) {
      context.card = context.nodeId
        ? pane.querySelector(`${CARD_SELECTOR}[data-node-id="${CSS.escape(context.nodeId)}"]`)
        : null;
    }
    const card = context.card?.getBoundingClientRect();
    const paneBox = pane.getBoundingClientRect();
    if (!paneBox.width || !paneBox.height) return;
    const filters = pane.parentElement?.querySelector(":scope > .mvp-tree-canvas-controls");
    const filtersBottom = filters?.getBoundingClientRect().bottom || 0;
    const minX = Math.max(paneBox.left, 0) + VIEW_INSET;
    const maxX = Math.min(paneBox.right, window.innerWidth) - VIEW_INSET;
    const maxY = Math.min(paneBox.bottom, window.innerHeight) - VIEW_INSET;
    const topClearance = maxY - filtersBottom >= EDITOR_MIN_HEIGHT ? filtersBottom : 0;
    const minY = Math.max(paneBox.top, topClearance, 0) + VIEW_INSET;
    const viewWidth = Math.max(1, maxX - minX), viewHeight = Math.max(1, maxY - minY);
    const stack = viewWidth - (card?.width || 0) < SIDE_MIN_WIDTH;
    const useSummary = !card?.width || card.height > viewHeight || stack && (
      card.width > viewWidth || viewHeight - card.height < EDITOR_MIN_HEIGHT);
    markCard(card?.width ? context.card : null);
    const cardMode = useSummary ? "summary" : "";
    if (markedCard?.getAttribute("data-task-process-active") !== cardMode) {
      markedCard?.setAttribute("data-task-process-active", cardMode);
    }
    const width = Math.min(EDITOR_WIDTH, viewWidth - (stack || useSummary ? 0 : card.width));
    const maxHeight = stack && !useSummary ? viewHeight - card.height : viewHeight;
    const height = Math.min(panel.value.offsetHeight, maxHeight);
    let left, top, side, dx = 0, dy = 0;

    if (useSummary) {
      left = fit(card?.left ?? minX, width, minX, maxX);
      top = fit(card?.top ?? minY, height, minY, maxY);
      side = "summary";
    } else if (stack) {
      const below = card.bottom + height <= maxY || card.top - height < minY;
      side = below ? "below" : "above";
      const groupLeft = fit(card.left, Math.max(card.width, width), minX, maxX);
      const groupTop = below ? card.top : card.top - height;
      dx = groupLeft - card.left;
      dy = fit(groupTop, card.height + height, minY, maxY) - groupTop;
      left = groupLeft;
      top = groupTop + dy + (below ? card.height : 0);
    } else {
      const right = card.right + width <= maxX || card.left - width < minX;
      side = right ? "right" : "left";
      const groupLeft = right ? card.left : card.left - width;
      const groupTop = fit(card.top, Math.max(card.height, height), minY, maxY);
      dx = fit(groupLeft, card.width + width, minX, maxX) - groupLeft;
      dy = groupTop - card.top;
      left = groupLeft + dx + (right ? card.width : 0);
      top = groupTop;
    }

    const nextSignature = [side, left, top, width, maxHeight].join(":");
    if (nextSignature !== signature) {
      signature = nextSignature;
      placement.value = { side, style: { left: `${left}px`, top: `${top}px`, width: `${width}px`, maxHeight: `${maxHeight}px` } };
    }

    // Reposition through the canvas's pan state so the card and its edges
    // stay together. During a gesture wait for it to finish before correcting.
    const delta = Math.abs(dx) > .5 || Math.abs(dy) > .5 ? `${dx.toFixed(1)}:${dy.toFixed(1)}` : "";
    const canvas = canvases.get(pane);
    if (delta && (reveal || !canvas?.moving()) && (reveal || delta !== panRequest)) {
      panRequest = delta;
      canvas?.panBy(dx, dy, reveal);
    } else if (!delta) panRequest = null;
  }

  function track() {
    update();
    frame = window.requestAnimationFrame(track);
  }
  function stop() {
    window.cancelAnimationFrame(frame);
    markCard(null);
    canvases.get(pinnedPane)?.pin("");
    pinnedPane = null;
    placement.value = null;
    signature = panRequest = null;
  }
  watch([open, anchor, panel], ([visible, context, element], _previous, onCleanup) => {
    stop();
    if (!visible || !context || !element) return;
    pinnedPane = context.pane;
    canvases.get(pinnedPane)?.pin(context.nodeId);
    track();
    if (onOutsideClick) onCleanup(watchOutsideClick(element, onOutsideClick));
  }, { flush: "post" });
  onBeforeUnmount(stop);
  return { placement, reveal: () => update(true) };
}
