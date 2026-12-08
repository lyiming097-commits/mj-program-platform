function rootIdForDefect(defect) {
  const path = Array.isArray(defect?.productPath) ? defect.productPath : [];
  return Number(path[0]?.id) || Number(defect?.customScopeNodeId) || null;
}

export function groupSoftwareDefectsByProductSeries(tree = null, defects = []) {
  if (!tree || !Array.isArray(tree.nodes)) return [];
  return tree.nodes
    .filter((node) => node.parentId == null)
    .sort((left, right) => (
      Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
      || String(left.name || "").localeCompare(String(right.name || ""), "zh-CN")
      || Number(left.id) - Number(right.id)
    ))
    .map((node) => ({
      key: String(node.id),
      label: node.name || "未命名产品系列",
      items: defects.filter((defect) => rootIdForDefect(defect) === Number(node.id)),
    }));
}
