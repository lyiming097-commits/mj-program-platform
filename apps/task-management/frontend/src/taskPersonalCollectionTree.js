import { personalTaskSource } from "./taskPersonalTaskMembership.js";
import { normalizeTaskWorkflowState } from "./taskWorkflow.js";

const entryOf = (node) => node.task ? node : node.taskEntry;
const childrenOf = (node) => [...(node.children || node.categories || []), ...(node.entries || [])];

// Source directories are presentation only. Each group selects seeds from the
// same complete structure, keeps their descendants and their single parent path.
export function personalCollectionGroups(roots, mode, userId, today, retained) {
  const sources = new Map();
  const inspect = (node) => {
    const entry = entryOf(node);
    const source = entry && personalTaskSource(entry.task, mode, userId);
    if (source) sources.set(source.key, source);
    childrenOf(node).forEach(inspect);
  };
  roots.forEach(inspect);
  const archived = (root) => {
    let hasTask = false, open = false;
    const visit = (node) => {
      const entry = entryOf(node);
      if (entry) {
        hasTask = true;
        const task = entry.task;
        open ||= !["completed", "terminated"].includes(normalizeTaskWorkflowState(task, undefined, today))
          || !task.timelineEndDate || task.timelineEndDate >= today;
      }
      childrenOf(node).forEach(visit);
    };
    visit(root);
    return hasTask && !open;
  };
  return [...sources.values()].map((source) => {
    const select = (node, carried = false) => {
      const entry = entryOf(node);
      const seed = entry && personalTaskSource(entry.task, mode, userId)?.key === source.key;
      const selected = childrenOf(node).map((child) => select(child, carried || seed)).filter(Boolean);
      if (!carried && !seed && !selected.length) return null;
      const categories = selected.filter((child) => !child.task), entries = selected.filter((child) => child.task);
      const suffix = `collection:${mode}:${source.key}:${entry?.instanceId || node.id}`;
      if (entry) {
        const copy = { ...entry, instanceId: suffix, hidden: false, incomingEntry: true,
          identityIncomingEntry: entry.identityIncomingEntry ?? entry.incomingEntry === true,
          outgoingEntry: mode === "outgoing", personalCollectionSeed: Boolean(seed),
          categories, entries };
        retained.push(copy);
        return copy;
      }
      return { ...node, instanceId: suffix, incomingGroup: true, children: categories, entries, tasks: [] };
    };
    const selected = roots.map((root) => {
      const branch = select(root);
      return branch ? { ...branch, personalCollectionArchived: archived(root) } : null;
    }).filter(Boolean);
    return { id: `source:${source.key}`, name: source.name, incomingGroup: true,
      sourceType: source.type, children: selected.filter((node) => !node.task),
      entries: selected.filter((node) => node.task), tasks: [], taskCount: 0 };
  }).sort((a, b) => ({ company: 0, department: 1, person: 2 }[a.sourceType]
    - { company: 0, department: 1, person: 2 }[b.sourceType]) || a.name.localeCompare(b.name, "zh-CN"));
}
