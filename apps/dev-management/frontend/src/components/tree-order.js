export function reorderCustomProductTrees(items, sourceId, targetId, placement = "before") {
  const trees = Array.isArray(items) ? [...items] : [];
  const sourceIndex = trees.findIndex((item) => String(item.id) === String(sourceId));
  const targetIndex = trees.findIndex((item) => String(item.id) === String(targetId));
  if (sourceIndex < 0 || targetIndex < 0 || sourceIndex === targetIndex
    || !["before", "after"].includes(placement)) return trees;

  let insertionIndex = targetIndex + (placement === "after" ? 1 : 0);
  const [moved] = trees.splice(sourceIndex, 1);
  if (sourceIndex < insertionIndex) insertionIndex -= 1;
  trees.splice(insertionIndex, 0, moved);
  return trees;
}
