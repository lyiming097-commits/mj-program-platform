import { computed, nextTick, onBeforeUnmount, onMounted, ref, toValue, watch } from "vue";
import { loginSessionIdentityKey } from "@platform-ui";
import { LOGIN_SESSION_CHANGE_EVENT, loadLoginSession } from "@/session";
import { getRequirementTreePreference, updateRequirementTreePreference } from "@/api/dev-management";
import { createRequirementTreePreferenceStore } from "./requirement-tree-preferences.js";
import {
  nextRequirementTreeExpansion, pruneRequirementSourceTree, requirementSourceCatalogIds,
} from "./requirement-tree-display.js";

const preferences = createRequirementTreePreferenceStore({ get: getRequirementTreePreference, update: updateRequirementTreePreference });
let identity = "";

function setPreferenceIdentity(key) {
  if (key !== identity) { preferences.reset(); identity = key; }
}
function handlePreferenceSessionChange(event) {
  setPreferenceIdentity(loginSessionIdentityKey(event?.detail?.session ?? loadLoginSession()));
}
// Keep queued saves alive when navigating to a different page, while stopping
// them immediately on logout/identity changes even with no requirement page open.
if (typeof window !== "undefined") window.addEventListener(LOGIN_SESSION_CHANGE_EVENT, handlePreferenceSessionChange);
if (import.meta.hot) import.meta.hot.dispose(() => {
  window.removeEventListener(LOGIN_SESSION_CHANGE_EVENT, handlePreferenceSessionChange);
  preferences.reset();
});

export function useRequirementTreeSettings(kind, session, active, standalone = true) {
  const controller = { settings: computed(() => preferences.state.settings[kind]), state: preferences.state,
    update: (values) => preferences.update(kind, values), retry: preferences.retry };
  // Nested details never display these controls and must not become owners of
  // the page preference cache (or reset it with an absent detail session).
  if (!standalone) return controller;
  watch([() => loginSessionIdentityKey(toValue(session)), () => toValue(active)], ([key, enabled]) => {
    setPreferenceIdentity(key);
    if (enabled) void preferences.load();
  }, { immediate: true });
  return controller;
}

export function useRequirementTreeDisplay({ props, source, comments, showComments, shell, emit }) {
  // VueFlow initializes its node store during mount. Apply display preferences
  // after that initial synchronization, otherwise it can restore the old nodes.
  const mounted = ref(false);
  onMounted(async () => { await nextTick(); mounted.value = true; });
  const displayedSource = computed(() => mounted.value && props.pruneAfterFilter && props.filterSignature
    ? pruneRequirementSourceTree(source.value, {
      showComments: showComments.value,
      commentsReady: comments.readyForPruning.value,
      commentCounts: comments.matchedCounts.value,
    }) : source.value);
  const catalogPruned = computed(() => requirementSourceCatalogIds(displayedSource.value).length
    !== requirementSourceCatalogIds(source.value).length);

  watch([displayedSource, mounted, () => props.filterSignature, () => props.expandAfterFilter, () => props.active], ([tree]) => {
    if (!mounted.value || !props.active || !tree) return;
    props.filterState[tree.id] ||= {};
    const added = nextRequirementTreeExpansion(props.filterState[tree.id], tree, props.filterSignature, props.expandAfterFilter);
    if (added.length) emit("expand-nodes", added);
  }, { immediate: true, flush: "post" });

  watch(displayedSource, async (tree, previous) => {
    const focused = document.activeElement;
    if (!shell.value?.contains(focused)) return;
    const card = focused.closest("[data-requirement-map-node-id]");
    if (!card) return;
    const retained = new Set(requirementSourceCatalogIds(tree));
    const path = [];
    function find(node) {
      if (!node) return false;
      path.push(node.id);
      if (node.id === card.dataset.requirementMapNodeId) return true;
      if ((node.children || []).some(find)) return true;
      path.pop();
      return false;
    }
    find(previous);
    const fallbackId = path.reverse().find((id) => retained.has(id));
    await nextTick();
    if (focused.isConnected || !props.active || ![document.body, null].includes(document.activeElement)) return;
    const fallback = [...(shell.value?.querySelectorAll("[data-requirement-map-node-id]") || [])]
      .find((node) => node.dataset.requirementMapNodeId === fallbackId);
    (fallback?.querySelector("button") || shell.value)?.focus({ preventScroll: true });
  });
  return { displayedSource, catalogPruned };
}

export function useRequirementTreeFlowSync(props, layout, flowApi) {
  let revision = 0;
  watch([layout, flowApi], async () => {
    const requested = ++revision;
    await nextTick();
    if (requested !== revision || !flowApi.value || !props.preserveCatalog
      || (!props.pruneAfterFilter && !props.expandAfterFilter)) return;
    // VueFlow pauses prop synchronization while initializing/measuring nodes.
    // Commit the latest complete projection after that tick; don't fit the view.
    flowApi.value.setNodes(layout.value.nodes);
    flowApi.value.setEdges(layout.value.edges);
  }, { flush: "post" });
  onBeforeUnmount(() => { revision += 1; });
}
