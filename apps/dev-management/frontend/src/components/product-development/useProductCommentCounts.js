import { computed, onBeforeUnmount, onMounted, ref, toValue, watch } from "vue";

import { getProductCommentCounts } from "@/api/dev-management";
import {
  PRODUCT_COMMENT_POLL_INTERVAL_MS,
  productCommentCountMap,
  productCommentKey,
} from "@/data/product-comments";

export function useProductCommentCounts(active, search = "", identity = "") {
  const counts = ref({});
  const status = ref("idle");
  const error = ref("");
  const resolvedDuringError = ref({});
  let requestSequence = 0;
  let pollTimer = null;
  let searchTimer = null;
  let inFlight = null;
  let inFlightQuery = "";
  const loadedSearch = ref("");
  const query = computed(() => String(toValue(search) || "").trim());
  const matchedCounts = computed(() => Object.fromEntries(Object.entries(counts.value).map(([key, item]) => [key, {
    ...item,
    count: loadedSearch.value === query.value ? (item.matchedCount ?? item.count) : 0,
  }])));

  function isPollingAllowed() {
    return toValue(active) === true
      && (typeof document === "undefined" || document.visibilityState === "visible");
  }

  function clearPollTimer() {
    if (pollTimer !== null) window.clearTimeout(pollTimer);
    pollTimer = null;
  }

  function schedulePoll() {
    clearPollTimer();
    if (!isPollingAllowed()) return;
    pollTimer = window.setTimeout(async () => {
      await refreshCounts();
      schedulePoll();
    }, PRODUCT_COMMENT_POLL_INTERVAL_MS);
  }

  async function refreshCounts() {
    if (!isPollingAllowed()) return counts.value;
    if (inFlight && inFlightQuery === query.value) return inFlight;
    const sequence = ++requestSequence;
    const requestedQuery = query.value;
    if (status.value === "idle" || loadedSearch.value !== requestedQuery) status.value = "loading";
    const pending = getProductCommentCounts({ search: requestedQuery }).then((response) => {
      if (sequence !== requestSequence || !isPollingAllowed()) return counts.value;
      counts.value = productCommentCountMap(response.items);
      loadedSearch.value = requestedQuery;
      status.value = "loaded";
      error.value = "";
      resolvedDuringError.value = {};
      return counts.value;
    }).catch((requestError) => {
      if (sequence !== requestSequence) return counts.value;
      status.value = "error";
      error.value = String(requestError?.message || "留言数量加载失败");
      resolvedDuringError.value = {};
      return counts.value;
    }).finally(() => { if (inFlight === pending) inFlight = null; });
    inFlightQuery = requestedQuery;
    inFlight = pending;
    await pending;
    return counts.value;
  }

  function countFor(productSource, productId) {
    return counts.value[productCommentKey(productSource, productId)]?.count || 0;
  }

  function revisionFor(productSource, productId) {
    return counts.value[productCommentKey(productSource, productId)]?.revision || "";
  }

  function matchedCountFor(productSource, productId) {
    return matchedCounts.value[productCommentKey(productSource, productId)]?.count || 0;
  }

  function setTargetState(productSource, productId, state = {}) {
    const key = productCommentKey(productSource, productId);
    if (!key) return;
    const previous = counts.value[key] || { count: 0, revision: "" };
    if (state.count === previous.count && state.revision === previous.revision) return;
    requestSequence += 1;
    inFlight = null;
    counts.value = {
      ...counts.value,
      [key]: {
        count: state.count === undefined
          ? previous.count
          : Math.max(0, Number(state.count) || 0),
        revision: state.revision === undefined
          ? previous.revision
          : String(state.revision || ""),
        matchedCount: query.value ? (previous.matchedCount ?? 0) : Math.max(0, Number(state.count ?? previous.count) || 0),
      },
    };
    if (status.value === "error") {
      resolvedDuringError.value = { ...resolvedDuringError.value, [key]: true };
    }
    if (query.value) void refreshCounts();
  }

  function hasCountError(productSource, productId) {
    const key = productCommentKey(productSource, productId);
    return status.value === "error" && resolvedDuringError.value[key] !== true;
  }

  function syncPolling({ refresh = false } = {}) {
    clearPollTimer();
    if (!isPollingAllowed()) return;
    if (refresh) void refreshCounts();
    schedulePoll();
  }

  function handleVisibilityChange() {
    if (document.visibilityState !== "visible") { requestSequence += 1; inFlight = null; }
    syncPolling({ refresh: document.visibilityState === "visible" });
  }

  watch(() => toValue(active), (nextActive, previousActive) => {
    if (!nextActive) { requestSequence += 1; inFlight = null; }
    syncPolling({ refresh: nextActive === true && previousActive !== true });
  });

  watch([query, () => toValue(identity)], ([, nextIdentity], [, previousIdentity]) => {
    requestSequence += 1;
    inFlight = null;
    if (searchTimer !== null) window.clearTimeout(searchTimer);
    if (nextIdentity !== previousIdentity) { counts.value = {}; loadedSearch.value = ""; }
    status.value = "loading";
    error.value = "";
    searchTimer = window.setTimeout(() => { searchTimer = null; void refreshCounts(); }, 180);
  });

  onMounted(() => {
    document.addEventListener("visibilitychange", handleVisibilityChange);
    syncPolling({ refresh: true });
  });

  onBeforeUnmount(() => {
    requestSequence += 1;
    if (searchTimer !== null) window.clearTimeout(searchTimer);
    clearPollTimer();
    document.removeEventListener("visibilitychange", handleVisibilityChange);
  });

  return {
    counts,
    matchedCounts,
    readyForPruning: computed(() => status.value === "loaded" && loadedSearch.value === query.value),
    status,
    error,
    countFor,
    matchedCountFor,
    revisionFor,
    setTargetState,
    hasCountError,
    refreshCounts,
  };
}
