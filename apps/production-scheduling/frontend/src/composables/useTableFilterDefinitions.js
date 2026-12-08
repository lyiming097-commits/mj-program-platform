import { computed, onScopeDispose, ref, toValue, watch } from "vue";
import { resolveFilterDefinitions } from "../domain/table-filter-definitions.js";

export function useFilterDesktop() {
  const media = window.matchMedia("(min-width: 768px)");
  const desktop = ref(media.matches);
  const update = () => { desktop.value = media.matches; };
  media.addEventListener("change", update);
  onScopeDispose(() => media.removeEventListener("change", update));
  return desktop;
}

export function useTableFilterDefinitions(legacy, schema) {
  const desktop = useFilterDesktop();
  return computed(() => desktop.value
    ? resolveFilterDefinitions(toValue(legacy), toValue(schema))
    : toValue(legacy));
}

export function useResponsiveFilters(initial = {}, scope) {
  const desktop = useFilterDesktop();
  const desktopFilters = ref(structuredClone(initial));
  const mobileFilters = ref(structuredClone(initial));
  if (scope) watch(scope, () => {
    desktopFilters.value = structuredClone(initial);
    mobileFilters.value = structuredClone(initial);
  }, { flush: "sync" });
  return computed({
    get: () => desktop.value ? desktopFilters.value : mobileFilters.value,
    set: (value) => { if (desktop.value) desktopFilters.value = value; else mobileFilters.value = value; },
  });
}
