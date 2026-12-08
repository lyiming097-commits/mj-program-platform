export function categoryParameters(value) {
  return value === 'uncategorized' ? {uncategorized: true} : value ? {categoryId: value, includeDescendants: true} : {};
}

export function categoryOptions(nodes, {assignable = false, pending = false} = {}) {
  return [
    ...(pending ? [{value:'uncategorized', label:'待归类'}] : []),
    ...nodes.map(row => ({value:row.id, label:row.code?.startsWith('PA.') ? row.path : `${row.code} · ${row.path}`, disabled:assignable && !row.effectiveActive,
      disabledReason:assignable && !row.effectiveActive ? '分类或上级分类已停用，不能用于新归类' : ''})),
  ];
}

export function categoryTreeRows(nodes, expanded, search = '') {
  const children = new Map(), visible = new Set();
  const byId = new Map(nodes.map(row => [row.id, row]));
  const needle = search.trim().toLocaleLowerCase();
  for (const row of nodes) {
    const parent = row.parentId || '';
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(row);
    if (needle && `${row.code} ${row.name} ${row.path}`.toLocaleLowerCase().includes(needle)) {
      let current = row;
      while (current && !visible.has(current.id)) { visible.add(current.id); current = byId.get(current.parentId); }
    }
  }
  for (const rows of children.values()) rows.sort((a,b) => a.sortOrder-b.sortOrder || a.code.localeCompare(b.code, 'zh-CN', {numeric:true}));
  const result = [];
  function visit(parent, depth) {
    for (const row of children.get(parent) || []) {
      if (needle && !visible.has(row.id)) continue;
      const hasChildren = children.has(row.id);
      result.push({...row, depth, hasChildren});
      if (needle || expanded.has(row.id)) visit(row.id, depth+1);
    }
  }
  visit('', 0);
  return result;
}
