/** Project purchasable draft rows and their BOM ancestors into the same table. */
export function preparationComponentTree(lines, parts) {
  const linesById = new Map(lines.map(line => [line.id, line]));
  const partIds = new Set(parts.map(part => part.id));
  const components = new Map();
  const ancestorsByRow = new Map();
  const roots = [];

  for (const part of parts) {
    const chain = [];
    const visited = new Set([part.id]);
    let parent = linesById.get(linesById.get(part.id)?.parentLineId);
    while (parent && !visited.has(parent.id)) {
      visited.add(parent.id);
      if (!parent.isProductRoot && !partIds.has(parent.id)) chain.push(parent);
      parent = linesById.get(parent.parentLineId);
    }

    const ancestors = [];
    let siblings = roots;
    for (const line of chain.reverse()) {
      let node = components.get(line.id);
      if (!node) {
        const row = {
          id: `component:${line.sourceNodeId || line.id}`, lineId: line.id, isComponent: true,
          name: line.itemName, code: line.itemCode, unit: line.unit, bomUnitUsage: line.bomUnitUsage,
        };
        node = { row, children: [] };
        components.set(line.id, node);
        ancestorsByRow.set(row.id, [...ancestors]);
        siblings.push(node);
      }
      ancestors.push(node.row.id);
      siblings = node.children;
    }
    ancestorsByRow.set(part.id, ancestors);
    siblings.push({ row: part, children: [] });
  }

  const rows = [];
  function append(nodes) {
    // Preserve BOM order within each level while keeping registered materials at its end.
    for (const { row, children } of nodes.filter(node => !node.row.prePurchase)) {
      rows.push(row);
      append(children);
    }
    rows.push(...nodes.filter(node => node.row.prePurchase).map(node => node.row));
  }
  append(roots);
  return { rows, linesById, ancestorsByRow, hasComponents: components.size > 0 };
}
