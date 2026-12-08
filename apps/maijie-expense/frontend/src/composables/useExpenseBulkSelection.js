import { computed, ref, watch } from 'vue';
import { expenseSelectionKey } from '@/utils/expenseBulkEdit';

export function useExpenseBulkSelection(items, pageEntries, scope) {
  const active = ref(false), keys = ref(new Set());
  const selected = computed(() => items.value.filter(item => keys.value.has(expenseSelectionKey(item))));
  const pageItems = computed(() => pageEntries.value.map(entry => entry.item));
  const pageSelected = computed(() => pageItems.value.filter(isSelected).length);
  const allPageSelected = computed(() => pageItems.value.length > 0 && pageSelected.value === pageItems.value.length);
  const somePageSelected = computed(() => pageSelected.value > 0 && !allPageSelected.value);
  const hiddenCount = computed(() => selected.value.length - pageSelected.value);
  function isSelected(item) { return keys.value.has(expenseSelectionKey(item)); }
  function toggle(item, checked) {
    const next = new Set(keys.value), key = expenseSelectionKey(item);
    if (checked) next.add(key); else next.delete(key);
    keys.value = next;
  }
  function togglePage(checked) { pageItems.value.forEach(item => toggle(item, checked)); }
  function clear() { keys.value = new Set(); }
  function finish() { active.value = false; clear(); }
  watch(scope, finish);
  watch(() => items.value.map(expenseSelectionKey), ids => {
    const valid = new Set(ids);
    keys.value = new Set([...keys.value].filter(id => valid.has(id)));
  });
  return { active, selected, hiddenCount, allPageSelected, somePageSelected, isSelected, toggle, togglePage, clear, finish };
}
