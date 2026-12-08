export function territoryDirectory(tree) {
  const rows = [], byCode = new Map(), children = new Map();
  function visit(items, parent = null, level = 'province') {
    for (const item of items || []) {
      const row = { ...item, level, parentCode: parent?.code || '', path: parent ? `${parent.path} / ${item.name}` : item.name };
      rows.push(row); byCode.set(row.code, row);
      if (!children.has(row.parentCode)) children.set(row.parentCode, []);
      children.get(row.parentCode).push(row);
      if (level === 'province') visit(item.cities, row, 'city');
      if (level === 'city') visit(item.districts, row, 'district');
    }
  }
  visit(tree);
  function parents(code) {
    const result = [];
    let row = byCode.get(code);
    while (row?.parentCode) { result.push(row.parentCode); row = byCode.get(row.parentCode); }
    return result;
  }
  return { rows, byCode, children, parents };
}

export function territoryStates(selected, directory) {
  const values = new Set(selected);
  const states = new Map();
  function visit(row, ancestorSelected = false) {
    const selected = ancestorSelected || values.has(row.code);
    const children = (directory.children.get(row.code) || []).map(child => visit(child, selected));
    const state = selected || (children.length > 0 && children.every(state => state === 'full'))
      ? 'full' : children.some(state => state !== 'empty') ? 'partial' : 'empty';
    states.set(row.code, state);
    return state;
  }
  for (const province of directory.children.get('') || []) visit(province);
  return states;
}

export function territoryState(code, selected, directory) {
  return territoryStates(selected, directory).get(code) || 'empty';
}

export function changeTerritory(selected, code, checked, directory) {
  if (checked) {
    if (territoryState(code, selected, directory) === 'full') return [...selected];
    return [...selected.filter(item => !directory.parents(item).includes(code)), code].sort();
  }
  const result = [];
  function retain(scope) {
    if (scope === code || directory.parents(scope).includes(code)) return;
    if (directory.parents(code).includes(scope)) {
      for (const child of directory.children.get(scope) || []) retain(child.code);
    } else result.push(scope);
  }
  selected.forEach(retain);
  return [...new Set(result)].sort();
}

export function territoryProvinceSummaries(selected, directory, states = territoryStates(selected, directory)) {
  return (directory.children.get('') || []).filter(province => states.get(province.code) !== 'empty').map(province => {
    const full = states.get(province.code) === 'full';
    const cities = (directory.children.get(province.code) || [])
      .filter(city => states.get(city.code) !== 'empty')
      .map(city => ({ code: city.code, name: city.name, full: states.get(city.code) === 'full' }));
    return {
      code: province.code, name: province.name, full, cities,
      label: `${province.name}(${full ? '全' : cities.length})`,
      description: full ? `${province.name}：全省` : `${province.name}：${cities.map(city => `${city.name}${city.full ? '' : '（部分区域）'}`).join('、')}`,
    };
  });
}
