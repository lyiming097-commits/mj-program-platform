const RETURN_CONTEXT_KEY = "productionOrderReturnContext";

function historyState() {
  return window.history.state && typeof window.history.state === "object"
    ? { ...window.history.state }
    : {};
}

export function openOrderFromModule({ sourceModule, focusKey, orderNo, scrollTop = 0 }) {
  if (typeof window === "undefined") return;
  const normalizedOrderNo = String(orderNo || "").trim();
  if (!normalizedOrderNo) return;

  const state = historyState();
  state[RETURN_CONTEXT_KEY] = {
    sourceModule: String(sourceModule || ""),
    focusKey: String(focusKey || ""),
    scrollTop: Math.max(0, Number(scrollTop) || 0),
  };
  window.history.replaceState(state, "", `${window.location.pathname}${window.location.search}${window.location.hash}`);

  const url = new URL(window.location.href);
  url.searchParams.set("orders-open", normalizedOrderNo);
  url.searchParams.delete("orderNo");
  url.hash = "/orders";
  window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
  window.dispatchEvent(new Event("popstate"));
}

export function consumeModuleReturnContext(sourceModule) {
  if (typeof window === "undefined") return null;
  const state = historyState();
  const context = state[RETURN_CONTEXT_KEY];
  if (!context || context.sourceModule !== sourceModule) return null;
  delete state[RETURN_CONTEXT_KEY];
  window.history.replaceState(state, "", `${window.location.pathname}${window.location.search}${window.location.hash}`);
  return context;
}
