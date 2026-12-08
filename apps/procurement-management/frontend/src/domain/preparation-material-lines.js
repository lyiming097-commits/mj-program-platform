/** Bought whole components hide their inputs; customer-supplied outsourcing does not. */
export function preparationMaterialLines(lines, type) {
  const byId = new Map(lines.map(line => [line.id, line]));
  return lines.filter(line => {
    if (type === 'parts') {
      if (typeof line.purchaseMaterial === 'boolean') return line.purchaseMaterial;
      if (!['buy', 'purchase'].includes(line.sourceType)) return false;
    } else if (!['make', 'outsource'].includes(line.sourceType) || line.isProductRoot) return false;
    for (let parent = byId.get(line.parentLineId); parent; parent = byId.get(parent.parentLineId)) {
      if (['buy', 'purchase'].includes(parent.sourceType)) return false;
    }
    return true;
  });
}
