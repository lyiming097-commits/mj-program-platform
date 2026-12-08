import { computed, provide } from 'vue';

export const SEARCH_SELECT_SCOPE = Symbol('warehouse-search-select-scope');

// Invalidate open suggestions when another field or the company changes.
// This scope carries query criteria only; it never owns business drafts.
export function provideSearchSelectScope(criteria) {
  const scope = computed(() => JSON.stringify(criteria()));
  provide(SEARCH_SELECT_SCOPE, scope);
  return scope;
}
