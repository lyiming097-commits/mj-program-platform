export const APP_HISTORY_EVENT = 'prototype-management-history-change';
export const APP_HISTORY_KEY = '__prototype_managementHistoryIndex';

export function writeAppHistory(url, replace = false) {
  const state = { ...(window.history.state || {}) };
  if (!replace) state[APP_HISTORY_KEY] = (Number(state[APP_HISTORY_KEY]) || 0) + 1;
  window.history[replace ? 'replaceState' : 'pushState'](state, '', url);
  window.dispatchEvent(new CustomEvent(APP_HISTORY_EVENT, { detail: { index: state[APP_HISTORY_KEY] } }));
}
