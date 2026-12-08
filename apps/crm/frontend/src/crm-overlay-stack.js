const CRM_LAYER_START = 10000;

const SEMANTIC_OVERLAY_SELECTOR = [
  "[data-crm-overlay]",
  "[data-crm-overlay-backdrop]",
  "[data-crm-overlay-root]",
  "[data-keyboard-menu]",
  "[role='dialog']",
  "[role='listbox']",
  "[role='menu']",
  "[popover]",
  ".crm-filter-menu",
  ".crm-searchable-select__menu",
  ".crm-phone-opp-filter-panel",
  // Shared confirmations teleport their fixed backdrop without a `.fixed` class.
  ".platform-confirm-backdrop",
  ".platform-unsaved-backdrop",
  "[class*='-dialog']",
  "[class*='-dropdown']",
  "[class*='-float']",
  "[class*='-mask']",
  "[class*='-menu']",
  "[class*='-modal']",
  "[class*='-popover']",
  "[class*='-preview']",
  "[class*='-toast']",
  "[class*='-tooltip']",
].join(",");

const OVERLAY_CANDIDATE_SELECTOR = [
  ".fixed",
  ".absolute",
  SEMANTIC_OVERLAY_SELECTOR,
].join(",");

function isHtmlElement(value) {
  return typeof HTMLElement !== "undefined" && value instanceof HTMLElement;
}

function numericZIndex(style) {
  const value = Number.parseInt(style.zIndex, 10);
  return Number.isFinite(value) ? value : null;
}

function isOverlayCandidate(element) {
  if (!isHtmlElement(element)) return false;
  // Opt-in local surfaces own their stacking order relative to siblings.
  // Promoting a tooltip must not promote its whole map over a customer panel.
  if (element.hasAttribute("data-crm-layer-boundary")) return false;
  const style = window.getComputedStyle(element);
  if (style.position === "fixed") return true;
  if (style.position !== "absolute") return false;
  return element.matches(SEMANTIC_OVERLAY_SELECTOR)
    || (numericZIndex(style) ?? 0) >= 40;
}

function isVisible(element) {
  if (!element.isConnected) return false;
  const style = window.getComputedStyle(element);
  if (style.display === "none" || style.visibility === "hidden" || style.visibility === "collapse") return false;
  if (Number.parseFloat(style.opacity || "1") === 0) return false;
  return element.getClientRects().length > 0;
}

function compositeLayerRootFor(element) {
  const explicitRoot = element.closest("[data-crm-overlay-root]");
  if (element.hasAttribute("data-crm-overlay-backdrop") && explicitRoot !== element) return explicitRoot;
  if (!element.matches("[class*='-mask'], [class*='backdrop']")) return null;
  const parent = element.parentElement;
  if (!parent || window.getComputedStyle(element).position !== "absolute") return null;
  return window.getComputedStyle(parent).position === "fixed" ? parent : null;
}

function isPositionedStackOwner(element) {
  const style = window.getComputedStyle(element);
  if (style.position === "fixed" || style.position === "sticky") return true;
  if (style.position === "static") return false;
  return style.zIndex !== "auto"
    || Boolean(style.transform && style.transform !== "none")
    || Boolean(style.perspective && style.perspective !== "none")
    || Boolean(style.filter && style.filter !== "none")
    || style.isolation === "isolate"
    || (style.contain || "").includes("paint")
    || Number.parseFloat(style.opacity || "1") < 1;
}

function layerOwnersFor(element) {
  const owners = [];
  let nearestStackOwnerFound = false;

  for (let current = element.parentElement; current && current !== document.body; current = current.parentElement) {
    if (current.hasAttribute("data-crm-layer-boundary")) break;
    const style = window.getComputedStyle(current);
    const isFixedOwner = style.position === "fixed";
    const isNearestStackOwner = !nearestStackOwnerFound && isPositionedStackOwner(current);

    if (isNearestStackOwner) nearestStackOwnerFound = true;
    if (isFixedOwner || isNearestStackOwner || current.hasAttribute("data-crm-layer")) owners.push(current);
  }

  return owners.reverse();
}

function elementsIn(root) {
  if (!isHtmlElement(root)) return [];
  const elements = [];
  if (root.matches(OVERLAY_CANDIDATE_SELECTOR)) elements.push(root);
  elements.push(...root.querySelectorAll(OVERLAY_CANDIDATE_SELECTOR));
  return elements;
}

export function installCrmOverlayStack() {
  if (typeof window === "undefined" || typeof document === "undefined" || !document.body) return () => {};

  let nextLayer = CRM_LAYER_START;
  let scanFrame = 0;
  const visibleState = new WeakMap();

  function assignLayer(element) {
    nextLayer += 1;
    element.setAttribute("data-crm-layer", String(nextLayer));
    element.style.setProperty("--crm-layer-z", String(nextLayer));
  }

  function promote(element) {
    const chain = [...layerOwnersFor(element), element];
    const uniqueChain = chain.filter((item, index) => chain.indexOf(item) === index);
    uniqueChain.forEach(assignLayer);
  }

  function register(element, promoteWhenNew = true) {
    if (!isOverlayCandidate(element)) {
      visibleState.set(element, false);
      return;
    }

    const visible = isVisible(element);
    const wasVisible = visibleState.get(element) === true;
    visibleState.set(element, visible);
    if (visible && !wasVisible && promoteWhenNew) {
      promote(compositeLayerRootFor(element) || element);
    }
  }

  function scan(root, promoteWhenNew = true) {
    elementsIn(root).forEach((element) => register(element, promoteWhenNew));
  }

  function scheduleFullScan() {
    if (scanFrame) return;
    scanFrame = window.requestAnimationFrame(() => {
      scanFrame = 0;
      scan(document.body);
    });
  }

  scan(document.body, false);

  const observer = new MutationObserver((mutations) => {
    mutations.forEach((mutation) => {
      if (mutation.type === "childList") {
        mutation.addedNodes.forEach((node) => scan(node));
        return;
      }
      if (isHtmlElement(mutation.target) && mutation.target.matches(OVERLAY_CANDIDATE_SELECTOR)) {
        register(mutation.target);
      }
    });
  });

  observer.observe(document.body, {
    attributes: true,
    attributeFilter: ["class", "hidden", "open", "style"],
    childList: true,
    subtree: true,
  });

  window.addEventListener("focusin", scheduleFullScan, true);
  window.addEventListener("pointerdown", scheduleFullScan, true);
  window.addEventListener("pointerout", scheduleFullScan, true);
  window.addEventListener("pointerover", scheduleFullScan, true);

  return () => {
    observer.disconnect();
    window.removeEventListener("focusin", scheduleFullScan, true);
    window.removeEventListener("pointerdown", scheduleFullScan, true);
    window.removeEventListener("pointerout", scheduleFullScan, true);
    window.removeEventListener("pointerover", scheduleFullScan, true);
    if (scanFrame) window.cancelAnimationFrame(scanFrame);
    document.querySelectorAll("[data-crm-layer]").forEach((element) => {
      element.removeAttribute("data-crm-layer");
      element.style.removeProperty("--crm-layer-z");
    });
  };
}
