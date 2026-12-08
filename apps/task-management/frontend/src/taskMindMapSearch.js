import { visualNodeKind } from "./taskNodePresentation.js";

export function normalizeMindMapSearchText(value) {
  return String(value ?? "")
    .normalize("NFKC")
    .toLocaleLowerCase()
    .replace(/\s+/gu, " ")
    .trim();
}

export function mindMapSearchTokens(query) {
  return normalizeMindMapSearchText(query).split(" ").filter(Boolean);
}

function values(items, selector) {
  return (Array.isArray(items) ? items : [])
    .map(selector)
    .filter(Boolean);
}

function normalizedTokens(queryOrTokens) {
  return Array.isArray(queryOrTokens)
    ? queryOrTokens.map(normalizeMindMapSearchText).filter(Boolean)
    : mindMapSearchTokens(queryOrTokens);
}

export function taskMindMapSearchText(task = {}) {
  const title = task.content ?? task.title ?? task.name ?? "";
  const detailsRedacted = task.detailsRedacted === true
    || task.canViewDetails === false
    || task.isProjectionContext === true
    || task.projectionRole === "context";

  if (detailsRedacted) return normalizeMindMapSearchText(title);

  const assigneeNames = [
    ...(Array.isArray(task.assigneeUserNames) ? task.assigneeUserNames : []),
    ...values(task.assignees, (assignee) => assignee?.userName ?? assignee?.name),
    task.assigneeUserName,
    task.assigneeDepartmentName,
  ];
  const recipientNames = values(task.recipients, (recipient) => recipient?.name);

  return normalizeMindMapSearchText([
    title,
    task.detailText,
    ...(task.archiveSnapshot ? [task.archiveSearchText] : []),
    ...values(task.taskLabels, (label) => label),
    ...assigneeNames,
    task.originUserName,
    task.createdByName,
    task.originDepartmentName,
    ...recipientNames,
  ].filter(Boolean).join(" "));
}

export function taskMatchesMindMapSearch(task, queryOrTokens) {
  const tokens = normalizedTokens(queryOrTokens);
  if (!tokens.length) return false;
  const searchText = taskMindMapSearchText(task);
  return tokens.every((token) => searchText.includes(token));
}

export function findMindMapSearchResults(root, queryOrTokens, tasksById = new Map()) {
  const tokens = normalizedTokens(queryOrTokens);
  if (!tokens.length) return [];

  const results = [];
  const visit = (node, ancestorIds, path) => {
    if (!node || typeof node !== "object" || path.has(node) || node.timelineUnavailable) return;
    const nodeId = String(node.sourceId || node.id || "");
    const visible = Boolean(nodeId) && node.hidden !== true && node.quickCreate !== true;
    const title = String(node.title ?? node.name ?? node.content ?? "");

    if (visible) {
      const canonicalTask = node.kind === "task"
        ? (node.archiveSnapshot ? node : tasksById.get(String(node.taskId || node.entityId || "")) || node)
        : null;
      const matches = canonicalTask
        ? taskMatchesMindMapSearch(canonicalTask, tokens)
        : tokens.every((token) => normalizeMindMapSearchText(title).includes(token));
      if (matches) {
        results.push({ nodeId, ancestorIds: [...ancestorIds], title, kind: visualNodeKind(node) });
      }
    }

    // Collapsed descendants are still searchable; hidden forest wrappers are
    // omitted from paths so navigation expands only real canvas ancestors.
    const nextAncestors = visible ? [...ancestorIds, nodeId] : ancestorIds;
    const nextPath = new Set(path).add(node);
    for (const child of Array.isArray(node.children) ? node.children : []) {
      visit(child, nextAncestors, nextPath);
    }
  };
  visit(root, [], new Set());
  return results;
}

export function nextMindMapSearchResultId(results, currentId, direction = 1) {
  if (!Array.isArray(results) || !results.length) return "";
  const step = direction < 0 ? -1 : 1;
  const index = results.findIndex((result) => result.nodeId === String(currentId ?? ""));
  if (index < 0) return results[step < 0 ? results.length - 1 : 0].nodeId;
  return results[(index + step + results.length) % results.length].nodeId;
}

// A temporary display projection: retain the union of result paths, without
// editing documents, stored folding, display modes or the search's own index.
export function projectMindMapSearchPaths(root, results, requiredNodeIds = []) {
  if (!root) return root;
  const visible = new Set([...requiredNodeIds, ...results.flatMap(result => [result.nodeId, ...result.ancestorIds])]);
  const visiting = new Set();
  const visit = (node, top = false) => {
    if (!node || visiting.has(node)) return null;
    visiting.add(node);
    const children = (node.children || []).map(child => visit(child)).filter(Boolean);
    visiting.delete(node);
    const kept = visible.has(String(node.sourceId || node.id || ""));
    if (node.viewTaskBoard) {
      if (!visible.has(node.id.replace(/^view-board:/, ""))) return null;
      return { ...node, children, allViewTasks: node.viewTasks,
        viewTasks: node.viewTasks.filter(task => [task.id, ...(task.viewOccurrenceIds || [])].some(id => visible.has(id))) };
    }
    if (!top && !kept && !children.length) return null;
    return { ...node, children };
  };
  return visit(root, true);
}
