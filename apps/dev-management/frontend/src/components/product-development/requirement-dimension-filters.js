import { computed, reactive, toValue, watch } from "vue";

export const DEFAULT_REQUIREMENT_FILTER_STAGES = Object.freeze(["待审核", "未排期", "待讨论", "排期中", "开发中"]);
export const DEFAULT_SOFTWARE_REQUIREMENT_FILTER_STAGES = Object.freeze(["未排期", "待讨论", "排期中", "开发中"]);

export function normalizeRequirementFilterValues(values, options) {
  const selected = new Set(Array.isArray(values) ? values.map(String) : []);
  return [...new Set(options.map(String))].filter((value) => selected.has(value));
}

export function defaultRequirementFilterStages(options, defaults = DEFAULT_REQUIREMENT_FILTER_STAGES) {
  return normalizeRequirementFilterValues(defaults, options);
}

export function matchesRequirementDimensions(type, stage, selections) {
  return (!selections.types.length || selections.types.includes(type))
    && (!selections.stages.length || selections.stages.includes(stage));
}

// One filter state is used at every viewport width.
export function useRequirementDimensionFilters({ typeOptions, stageOptions, defaultStages = DEFAULT_REQUIREMENT_FILTER_STAGES, defaultStagesEnabled = true }) {
  const filters = reactive({ types: [], stages: [] });
  const availableTypes = computed(() => typeOptions().map(String));
  const availableStages = computed(() => stageOptions().slice(1).map(String));
  let initialized = false;
  let stageEdited = false;

  watch([availableTypes, availableStages, () => toValue(defaultStagesEnabled)], ([types, stages, enabled], previous) => {
    filters.types = normalizeRequirementFilterValues(filters.types, types);
    // null means user preferences are still loading. Leave the initial filter
    // unrestricted, and never overwrite a choice made during that request.
    if (enabled === null && previous?.[2] !== null) {
      initialized = false;
      stageEdited = false;
      filters.stages = [];
    }
    const preferenceChanged = typeof previous?.[2] === "boolean" && typeof enabled === "boolean" && enabled !== previous[2];
    if (enabled !== null && stages.length && (!initialized || preferenceChanged)) {
      if (!stageEdited || preferenceChanged) filters.stages = enabled ? defaultRequirementFilterStages(stages, defaultStages) : [];
      initialized = true;
    } else {
      filters.stages = normalizeRequirementFilterValues(filters.stages, stages);
    }
  }, { immediate: true });

  const typeValue = computed({
    get: () => filters.types,
    set: (value) => {
      filters.types = normalizeRequirementFilterValues(value, availableTypes.value);
    },
  });
  const stageValue = computed({
    get: () => filters.stages,
    set: (value) => {
      stageEdited = true;
      filters.stages = normalizeRequirementFilterValues(value, availableStages.value);
    },
  });
  const selections = computed(() => ({ types: filters.types, stages: filters.stages }));
  const active = computed(() => Boolean(selections.value.types.length || selections.value.stages.length));

  function resetStage() {
    stageEdited = true;
    filters.stages = toValue(defaultStagesEnabled) ? defaultRequirementFilterStages(availableStages.value, defaultStages) : [];
  }
  function reset() {
    filters.types = [];
    resetStage();
  }
  return { typeValue, stageValue, selections, active, reset, resetStage };
}
