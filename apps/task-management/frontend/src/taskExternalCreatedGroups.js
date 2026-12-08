import { isLabelNode } from "./taskNodePresentation.js";
import { personalTaskMembership, taskResponsibleId } from "./taskPersonalTaskMembership.js";

export const EXTERNAL_ASSIGNEE_GROUPS = Object.freeze([
  { key: "mine", title: "我负责的" },
  { key: "unassigned", title: "未分配的" },
  { key: "outgoing", title: "交办他人的" },
]);

export function externalAssigneeSourceId(id) {
  return String(id || "").replace(/:external-assignee-(mine|unassigned|outgoing)$/, "");
}

export function uniqueExternalAssigneeIds(ids) {
  const seen = new Set();
  return ids.filter((id) => {
    const key = externalAssigneeSourceId(String(id).replace(/:horizon-(?:short|long)$/, ""));
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

const isTask = (node) => node.kind === "task" && !isLabelNode(node) && !node.quickCreate;

// These are views of existing positions. Keep nodeId and all mutation targets;
// only the canvas IDs differ when a shared path appears in multiple groups.
export function groupExternalCreatedTasks(root, userId, date) {
  const visit = (node) => {
    if (!node || (node.timelineDate && node.timelineDate !== date)) return node;
    const children = (node.children || []).map(visit);
    if (node.timelineDefaultRole !== "external-created" || node.timelineContentTaskId
      || node.timelineDate !== date) {
      return children.some((child, index) => child !== node.children[index]) ? { ...node, children } : node;
    }
    const covered = new Set();
    const groups = EXTERNAL_ASSIGNEE_GROUPS.map(({ key, title }, index) => {
      const copy = (branch, selectedChildren) => {
        covered.add(branch.id);
        return { ...branch, id: `${branch.id}:external-assignee-${key}`,
          sourceId: `${branch.sourceId || branch.id}:external-assignee-${key}`,
          timelineAssigneeBranch: key, children: selectedChildren };
      };
      const carry = (branch) => copy(branch, (branch.children || []).map(carry));
      const select = (branch) => {
        if (isTask(branch) && personalTaskMembership(branch, "master", userId)) {
          const responsible = taskResponsibleId(branch);
          const bucket = !responsible ? "unassigned" : responsible === String(userId) ? "mine" : "outgoing";
          if (bucket === key) return carry(branch);
        }
        const selected = (branch.children || []).map(select).filter(Boolean);
        return selected.length ? copy(branch, selected) : null;
      };
      const id = `${node.id}:assignee-group-${key}`;
      return { id, sourceId: id, kind: "map", title, virtual: true, fixedRoot: true, textRoot: true,
        minimalRoot: true, timelineProjection: true, timelineType: "external-assignee-group",
        timelineDate: node.timelineDate, timelineAssigneeGroup: key, sortOrder: index,
        canRenameRoot: false, canInlineRename: false, canManage: false, canMove: false,
        canDelete: false, canCreateCategory: false, canCreateTask: false, canAcceptDrop: false,
        children: children.map(select).filter(Boolean) };
    });
    // Labels have no responsible person. Keep any label-only branches outside
    // the filters rather than assigning them to "unassigned" or losing them.
    const remaining = (branch) => {
      const rest = (branch.children || []).map(remaining).filter(Boolean);
      return covered.has(branch.id) && !rest.length ? null : { ...branch, children: rest };
    };
    return { ...node, children: [...children.map(remaining).filter(Boolean), ...groups] };
  };
  return visit(root);
}
