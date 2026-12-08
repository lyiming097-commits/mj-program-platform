import { computed, nextTick, useId, watch } from 'vue';
import { createListRangeSelection, sameListOrder, updateListSelection } from '../domain/list-range-selection.js';

const desktop = () => window.matchMedia('(min-width: 768px)').matches;

export function useListRangeSelection(rows, {
  key = row => row.id,
  selected = row => row.selected,
  eligible = () => true,
  update = (row, checked) => { row.selected = checked; },
  apply = changes => changes.forEach(change => update(change.row, change.checked)),
  members = row => [row],
  memberKey = key,
  group,
  scope,
  reveal,
} = {}) {
  const range = createListRangeSelection();
  const id = useId();
  const rowId = row => `pm-list-range-${id}-${key(row)}`;
  const indexOf = (items, row) => items.findIndex(item => key(item) === key(row));
  const currentRows = () => rows() || [];
  const listFor = row => group ? currentRows().filter(item => group(item) === group(row)) : currentRows();
  const options = { key, selected, eligible, apply, members, memberKey };

  watch(() => currentRows().map(key), (next, previous) => {
    if (!sameListOrder(next, previous)) range.reset();
  }, { flush: 'sync' });
  if (scope) watch(scope, range.reset, { flush: 'sync' });

  function click(row, event, fromRow = false) {
    const items = listFor(row), index = indexOf(items, row);
    if (index < 0 || !eligible(items[index])) {
      event.preventDefault();
      return;
    }
    const entries = members(items[index]);
    const checked = fromRow ? !entries.every(selected) : event.currentTarget.checked;
    if (desktop() && event.shiftKey) {
      const result = range.extend(items, index, index, { ...options, value: checked });
      if (!result || fromRow) event.preventDefault();
      if (result && fromRow) {
        document.getElementById(rowId(row))?.focus({ preventScroll: true });
      } else if (result) {
        // A native click already toggled the checkbox, which may differ from the anchor action.
        event.currentTarget.checked = result.checked;
      }
    } else if (apply(entries.map(entry => ({ row: entry, checked }))) === false) {
      event.preventDefault();
    } else if (desktop()) {
      const current = listFor(row), position = indexOf(current, row);
      if (position >= 0) range.start(current, position, checked, options);
    }
  }

  async function move(row, event) {
    if (!desktop() || !event.shiftKey || event.defaultPrevented || !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
    const items = listFor(row), from = indexOf(items, row);
    if (from < 0 || !eligible(items[from])) return;
    event.preventDefault();
    const step = event.key === 'ArrowUp' ? -1 : 1;
    let to = from + step;
    while (items[to] !== undefined && !eligible(items[to])) to += step;
    if (items[to] === undefined || !range.extend(items, from, to, { ...options, value: true })) return;
    const origin = event.currentTarget;
    const targetId = rowId(items[to]);
    if (reveal && !document.getElementById(targetId)) await reveal(items[to]);
    else await nextTick();
    if (document.activeElement === origin || !origin.isConnected && document.activeElement === document.body) {
      document.getElementById(targetId)?.focus();
    }
  }

  function bind(row) {
    return {
      id: rowId(row),
      'aria-keyshortcuts': 'Shift+ArrowUp Shift+ArrowDown',
      onClick: event => click(row, event),
      onKeydown: event => move(row, event),
    };
  }

  return { bind, click, move, reset: range.reset };
}

export function useListValueRangeSelection(rows, { values, setValues, key = row => row.id, ...options }) {
  const selected = computed(() => new Set(values()));
  return useListRangeSelection(rows, {
    ...options,
    key,
    selected: row => selected.value.has(key(row)),
    apply: changes => setValues(updateListSelection(values(), changes, key)),
  });
}
