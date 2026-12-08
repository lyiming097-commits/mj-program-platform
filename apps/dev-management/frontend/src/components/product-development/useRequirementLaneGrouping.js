import { computed, reactive } from "vue";
import {
  buildRequirementLaneSections, loadRequirementLaneGroupingState, requirementLaneGroupingOptions,
  requirementLaneSectionDomId, requirementLaneSectionKey, saveRequirementLaneGroupingState,
  supportsRequirementLaneGrouping,
} from "./requirement-lane-grouping.js";

export function useRequirementLaneGrouping(kind, activeView, groups, context) {
  const state = reactive(loadRequirementLaneGroupingState(kind));
  const showLaneGrouping = computed(() => supportsRequirementLaneGrouping(activeView.value));
  const groupingOptions = computed(() => requirementLaneGroupingOptions(activeView.value, kind));
  const groupingStrategy = computed({
    get: () => state.strategies[activeView.value] || "none",
    set: (value) => {
      if (!groupingOptions.value.some((option) => option.value === value)) return;
      state.strategies[activeView.value] = value;
      persist();
    },
  });
  const groupingActive = computed(() => showLaneGrouping.value && groupingStrategy.value !== "none");
  const renderedGroups = computed(() => groups.value.map((group) => ({
    ...group, sections: buildRequirementLaneSections(group.items, groupingStrategy.value, context.value),
  })));
  const sectionKey = (lane, section) => requirementLaneSectionKey(activeView.value, groupingStrategy.value, lane, section);
  function persist() {
    // Keep the current in-memory choice even when storage is blocked or full.
    saveRequirementLaneGroupingState(kind, state);
  }
  function toggleSection(lane, section) {
    const key = sectionKey(lane, section);
    if (state.expanded[key]) delete state.expanded[key];
    else state.expanded[key] = true;
    persist();
  }
  function expandItemSection(view, lane, item) {
    if (activeView.value !== view || !groupingActive.value) return;
    const group = renderedGroups.value.find((entry) => String(entry.key) === String(lane));
    const section = group?.sections.find((entry) => entry.items.some((record) => record.id === item?.id));
    if (!section) return;
    state.expanded[sectionKey(lane, section.key)] = true;
    persist();
  }
  return {
    showLaneGrouping, groupingOptions, groupingStrategy, groupingActive, renderedGroups,
    sectionExpanded: (lane, section) => state.expanded[sectionKey(lane, section)] === true,
    sectionPanelId: (lane, section) => requirementLaneSectionDomId(kind, activeView.value, groupingStrategy.value, lane, section),
    toggleSection, expandItemSection,
  };
}
