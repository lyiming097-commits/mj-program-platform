export const sameListOrder = (left, right) => left.length === right.length
  && left.every((key, index) => key === right[index]);

export function updateListSelection(values, changes, key) {
  const next = new Set(values);
  for (const { row, checked } of changes) checked ? next.add(key(row)) : next.delete(key(row));
  return [...next];
}

export function createListRangeSelection() {
  let anchor, original, order, checked, applied;

  function reset() {
    anchor = undefined;
    original = new Map();
    order = [];
    applied = new Set();
  }
  reset();

  function start(rows, index, value, { key }) {
    anchor = key(rows[index]);
    order = rows.map(key);
    checked = value;
    original = new Map();
    applied = new Set();
  }

  function extend(rows, from, to, options) {
    const { key, selected, eligible, apply, value, members, memberKey } = options;
    if (anchor === undefined || !sameListOrder(order, rows.map(key))) {
      start(rows, from, value, options);
    }
    const index = order.indexOf(anchor);
    const first = Math.min(index, to), last = Math.max(index, to);
    const next = new Set(), available = new Map();
    const changes = [];
    for (const [position, row] of rows.entries()) {
      if (!eligible(row)) continue;
      for (const member of members(row)) {
        const id = memberKey(member);
        available.set(id, member);
        if (position >= first && position <= last) next.add(id);
      }
    }
    for (const [id, row] of available) {
      if (!next.has(id) && !applied.has(id)) continue;
      const current = Boolean(selected(row));
      if (!original.has(id)) original.set(id, current);
      const target = next.has(id) ? checked : original.get(id);
      if (current !== target) changes.push({ row, checked: target });
    }
    if (changes.length && apply(changes) === false) return false;
    applied = next;
    return { checked };
  }

  return { start, extend, reset };
}
