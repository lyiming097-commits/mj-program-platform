import { computed, ref, toValue, watch } from 'vue';
import { resolveFilterDefinitions } from '../domain/table-filter-definitions.js';

export function useTableFilterDefinitions(legacy, schema) {
  return computed(() => resolveFilterDefinitions(toValue(legacy), toValue(schema)));
}

export function useTableFilters(initial = {}, scope) {
  const filters = ref(structuredClone(initial));
  if (scope) watch(scope, () => { filters.value = structuredClone(initial); }, { flush: 'sync' });
  return filters;
}
