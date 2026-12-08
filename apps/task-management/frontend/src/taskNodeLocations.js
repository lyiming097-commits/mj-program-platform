import { isPersonalFallbackNode } from "./taskPersonalFallback.js";

export function mixedNodePath(node, nodes, categories, tasks) {
  const titles = [];
  const seen = new Set();
  let current = node;
  let kind = "task";
  while (current) {
    const key = `${kind}:${current.id || current.nodeId}`;
    if (seen.has(key)) break;
    seen.add(key);
    titles.unshift(kind === "task" ? tasks.get(String(current.taskId))?.content || "未命名任务" : current.name || "未命名标签");
    const parentNodeId = current.parentNodeId || (kind === "task" ? current.parentId : "");
    const parentCategoryId = kind === "category" ? current.parentId : current.categoryId;
    if (parentNodeId) { current = nodes.get(String(parentNodeId)); kind = "task"; }
    else { current = categories.get(String(parentCategoryId || "")); kind = "category"; }
  }
  return titles.join(" > ");
}

export function datedTaskLocations(root, taskId, date) {
  const locations = [];
  const seenPositions = new Set();
  const visit = (node, path) => {
    if (!node) return;
    const nextPath = [...path, node.title || node.name || ""].filter(Boolean);
    if (node.kind === "task" && node.displayType !== "label"
      && String(node.taskId) === String(taskId) && node.timelineDate === date && !seenPositions.has(node.nodeId)) {
      seenPositions.add(node.nodeId);
      locations.push({ nodeId: node.nodeId, taskId: String(taskId), timelineDate: date,
        timeline: true, treeScope: "person", canNavigate: true,
        isOriginal: node.isOriginal === true,
        pathText: nextPath.join(" > "), viewLabel: "工作计划", visualId: node.id });
    }
    // A mixed branch may appear in both horizons, but is still one position.
    // Real references remain distinct because they have their own node IDs.
    for (const child of node.children || []) visit(child, nextPath);
  };
  visit(root, []);
  return locations;
}

// Read the same dated projection as the canvas, including folded descendants.
// Ordinary personal-tree storage rows are not extra calendar occurrences.
export function projectedDatedTaskLocations(projection, taskId, date, monthKey = date.slice(0, 7), {
  incomingOnly = false, collectionScope = "", legacyMemo = false,
} = {}) {
  const month = (projection.years || []).flatMap((year) => year.months || []).find((row) => row.key === monthKey);
  const day = month?.weeks.flatMap((week) => week.days).find((row) => row.date === date);
  if (!day) return [];
  const locations = [];
  const visit = (row, path) => {
    if (collectionScope === "memo" && isPersonalFallbackNode(row)) return;
    const entry = row.task ? row : row.taskEntry;
    const nextPath = [...path, entry ? entry.task.content : row.name].filter(Boolean);
    if (entry && String(entry.id) === String(taskId)) {
      const nodeId = `todo-timeline:${monthKey}:${date}:${entry.instanceId || entry.id}`;
      locations.push({ nodeId, taskId: String(taskId), timelineDate: date, timelineMonthKey: monthKey,
        timeline: true, treeScope: "person", canNavigate: true, isOriginal: entry.isOriginal === true,
        pathText: nextPath.join(" > "), viewLabel: "工作计划", visualId: `task:${nodeId}` });
    }
    for (const child of [...(row.children || row.categories || []), ...(row.entries || [])]) visit(child, nextPath);
  };
  const [year, monthNumber, dayNumber] = date.split("-").map(Number);
  const roots = incomingOnly ? day.categories.filter((row) => row.incomingRoot) : [...day.categories, ...day.rootEntries];
  for (const row of roots) {
    const memo = row.defaultRole === "memo" || (legacyMemo && isPersonalFallbackNode(row));
    if ((collectionScope === "memo" && !memo) || (collectionScope === "master" && memo)) continue;
    const prefix = collectionScope === "memo" ? [] : collectionScope === "master" ? ["全部任务"]
      : incomingOnly ? [] : [`${year}年${monthNumber}月${dayNumber}日 ${day.label || ""}`.trim()];
    visit(row, prefix);
  }
  return locations;
}

export function sortTaskLocations(locations) {
  const scopeOrder = { company: 0, department: 1, person: 2 };
  return [...locations].sort((left, right) => (
    Number(right.isOriginal === true) - Number(left.isOriginal === true)
    || (scopeOrder[left.treeScope] ?? 3) - (scopeOrder[right.treeScope] ?? 3)
    || left.viewLabel.localeCompare(right.viewLabel, "zh-CN")
    || left.pathText.localeCompare(right.pathText, "zh-CN")
    || left.nodeId.localeCompare(right.nodeId, undefined, { numeric: true })
  ));
}
