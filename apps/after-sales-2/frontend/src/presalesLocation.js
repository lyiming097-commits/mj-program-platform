// Keep the page's return target stable while filters and detail tabs add history.
export function presalesHistoryIndex() {
  const value = window.history.state?.presalesIndex;
  return Number.isSafeInteger(value) && value >= 0 ? value : 0;
}

export function pushPresalesLocation(url, state = {}) {
  window.history.pushState({ ...window.history.state, ...state, presalesIndex: presalesHistoryIndex() + 1 }, '', url);
}
