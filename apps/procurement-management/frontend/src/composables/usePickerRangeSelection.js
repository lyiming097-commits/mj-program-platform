import { watch } from 'vue';
import { createListRangeSelection, updateListSelection } from '../domain/list-range-selection.js';

// The shared picker exposes its teleported menu and active option through ARIA.
export function usePickerRangeSelection(picker, enabled, modelValue, publish) {
  const range = createListRangeSelection();
  const key = option => option.dataset.value;
  const selected = option => option.getAttribute('aria-selected') === 'true';
  const eligible = option => option.getAttribute('aria-disabled') !== 'true';
  const options = {
    key, selected, eligible, members: row => [row], memberKey: key,
    apply: changes => publish(updateListSelection(Array.isArray(modelValue()) ? modelValue().map(String) : [], changes, key)),
  };

  watch(() => enabled() ? picker.value?.menuRef : null, (menu, _, onCleanup) => {
    if (!menu) return;
    const list = menu.querySelector('[role="listbox"][aria-multiselectable="true"]');
    const trigger = document.getElementById(menu.dataset.platformPickerTrigger);
    if (!list || !trigger) return;
    const rows = () => [...list.querySelectorAll('[role="option"][data-value]')];
    const desktop = () => window.matchMedia('(min-width: 768px)').matches;
    function click(event) {
      const option = event.target.closest('[role="option"]');
      if (!desktop() || !option || !list.contains(option) || !eligible(option)) return;
      const items = rows(), index = items.indexOf(option);
      if (event.shiftKey) {
        event.preventDefault();
        event.stopImmediatePropagation();
        range.extend(items, index, index, { ...options, value: !selected(option) });
      } else range.start(items, index, !selected(option), options);
    }
    function keydown(event) {
      if (!desktop() || event.defaultPrevented || (event.target !== trigger && !menu.contains(event.target))
        || event.target.closest('[data-picker-actions]')) return;
      const items = rows();
      const from = items.findIndex(option => option.id === trigger.getAttribute('aria-activedescendant'));
      const option = items[from];
      if (!option || list.getAttribute('aria-busy') === 'true') return;
      if (event.key === 'Enter' && eligible(option)) {
        range.start(items, from, !selected(option), options);
      } else if (event.shiftKey && ['ArrowUp', 'ArrowDown'].includes(event.key)) {
        const to = from + (event.key === 'ArrowUp' ? -1 : 1);
        if (items[to]) range.extend(items, from, to, { ...options, value: true });
      }
    }
    menu.addEventListener('click', click, true);
    menu.addEventListener('input', range.reset, true);
    window.addEventListener('keydown', keydown, true);
    onCleanup(() => {
      range.reset();
      menu.removeEventListener('click', click, true);
      menu.removeEventListener('input', range.reset, true);
      window.removeEventListener('keydown', keydown, true);
    });
  }, { flush: 'post' });
}
