import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";

// Tab workspaces keep their business navigation owner and its draft guard.
export function useSoftwareSuggestionsTabNavigation(appId, { activePage, suggestionsRef, commitPage, requestNavigation, defaultPage }) {
  let acceptedPath = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  function commit(page, path, method = "pushState") {
    window.history[method]({ ...window.history.state, __mjSuggestionsPage: page }, "", path);
    acceptedPath = path;
    commitPage(page);
    if (page === "suggestions") nextTick(() => suggestionsRef.value?.navigate(path));
  }
  function navigatePage(page, path) {
    const target = path || (page === "suggestions" ? `/${appId}/suggestions/`
      : activePage.value === "suggestions" ? `/${appId}/` : `${window.location.pathname}${window.location.search}${window.location.hash}`);
    requestNavigation(() => commit(page, target));
  }
  function pop(event) {
    const path = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    const page = isSoftwareSuggestionsPath(appId, path) ? "suggestions" : event.state?.__mjSuggestionsPage || defaultPage;
    const previousPath = activePage.value === "suggestions" ? suggestionsRef.value?.getLocation() || acceptedPath : acceptedPath;
    let committed = false;
    requestNavigation(() => { commit(page, path, committed ? "pushState" : "replaceState"); committed = true; });
    if (!committed) {
      window.history.pushState({ ...window.history.state, __mjSuggestionsPage: activePage.value }, "", previousPath);
      // A later confirmed action must create an entry after the restored draft.
      committed = true;
    }
  }
  useSoftwareSuggestionsContext(appId, path => navigatePage("suggestions", path));
  onMounted(() => {
    window.history.replaceState({ ...window.history.state, __mjSuggestionsPage: activePage.value }, "");
    window.addEventListener("popstate", pop);
  });
  onBeforeUnmount(() => window.removeEventListener("popstate", pop));
  return { navigateSuggestionsPage: navigatePage };
}

export function useSoftwareSuggestionsGuard() {
  const suggestionsRef = ref(null);
  const suggestionsDirty = ref(false);
  const suggestionsBusy = ref(false);
  const suggestionsConfirmOpen = ref(false);
  let pendingAction;
  function requestSuggestionsAction(action) {
    if (suggestionsBusy.value || suggestionsConfirmOpen.value) return false;
    if (!suggestionsDirty.value) { action(); return true; }
    pendingAction = action;
    suggestionsConfirmOpen.value = true;
    return false;
  }
  function interceptSuggestionsAction(action) {
    if (!suggestionsDirty.value && !suggestionsBusy.value) return false;
    requestSuggestionsAction(action);
    return true;
  }
  function cancelSuggestionsLeave() { pendingAction = null; suggestionsConfirmOpen.value = false; }
  function confirmSuggestionsLeave() {
    if (suggestionsBusy.value) return;
    const action = pendingAction;
    pendingAction = null;
    suggestionsConfirmOpen.value = false;
    suggestionsRef.value?.discard();
    suggestionsDirty.value = false;
    action?.();
  }
  function beforeUnload(event) {
    if (!suggestionsDirty.value && !suggestionsBusy.value) return;
    event.preventDefault(); event.returnValue = "";
  }
  onMounted(() => window.addEventListener("beforeunload", beforeUnload));
  onBeforeUnmount(() => window.removeEventListener("beforeunload", beforeUnload));
  return { suggestionsRef, suggestionsDirty, suggestionsBusy, suggestionsConfirmOpen,
    requestSuggestionsAction, interceptSuggestionsAction, cancelSuggestionsLeave, confirmSuggestionsLeave };
}

export function isSoftwareSuggestionsPath(appId, path = window.location.pathname) {
  if (typeof path !== "string") return false;
  try {
    const target = new URL(path, window.location.origin);
    return target.origin === window.location.origin
      && target.pathname.replace(/\/+$/, "") === `/${appId}/suggestions`;
  } catch { return false; }
}

// The navigation owner supplies its existing dirty/busy guard.
export function useSoftwareSuggestionsContext(appId, navigate) {
  const path = `/${appId}/suggestions/`;
  function handleMessage(event) {
    if (window.parent === window || event.source !== window.parent
      || event.origin !== window.location.origin
      || event.data?.type !== "mj.portal.suggestions.navigate"
      || !isSoftwareSuggestionsPath(appId, event.data.path || "/")) return;
    navigate(event.data.path);
  }
  onMounted(() => {
    if (window.parent !== window) window.parent.postMessage({
      type: "mj.portal.suggestions.context", appId, path,
    }, window.location.origin);
    window.addEventListener("message", handleMessage);
  });
  onBeforeUnmount(() => window.removeEventListener("message", handleMessage));
}
