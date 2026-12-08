import { isLabelNode } from "./taskNodePresentation.js";
import { normalizeTaskWorkflowState } from "./taskWorkflow.js";
import { calendarDate } from "./taskCalendar.js";

const ENDED_STATES = new Set(["completed", "terminated"]);
const HORIZONS = [{ key: "short", title: "短期任务" }, { key: "long", title: "长期任务" }];

function taskHorizon(node) {
  return (node.task?.planningHorizon ?? node.planningHorizon) === "long" ? "long" : "short";
}

function horizonCopy(node, horizon, children) {
  const suffix = `:horizon-${horizon}`;
  return { ...node, id: `${node.id}${suffix}`,
    sourceId: `${node.sourceId || node.id}${suffix}`,
    timelineTaskHorizon: horizon, children };
}

function fullHorizonCopy(node, horizon) {
  return horizonCopy(node, horizon, (node.children || []).map((child) => fullHorizonCopy(child, horizon)));
}

// Only tasks matching this horizon seed the view. Ancestors and every
// descendant of a seed remain visible as context, regardless of their type.
function horizonBranch(node, horizon) {
  const seeds = node.kind === "task" && !isLabelNode(node) && taskHorizon(node) === horizon;
  if (seeds) return fullHorizonCopy(node, horizon);
  const children = (node.children || []).map((child) => horizonBranch(child, horizon)).filter(Boolean);
  return children.length ? horizonCopy(node, horizon, children) : null;
}

function splitHorizonGroups(root, { incoming = false } = {}) {
  root.children = root.children.map((archive) => {
    const originalChildren = archive.children;
    const hasAnyTask = (node) => node.kind === "task" && !isLabelNode(node)
      || (node.children || []).some(hasAnyTask);
    archive.children = HORIZONS.map(({ key, title }) => {
      const id = `${archive.id}:horizon-${key}`;
      const sourceNodes = incoming ? originalChildren : [{ children: originalChildren }];
      const children = sourceNodes.flatMap((source) => {
        const selected = (source.children || []).map((branch) => horizonBranch(branch, key)
          || (key === "short" && archive.timelineTaskGroup === "active" && !hasAnyTask(branch)
            ? fullHorizonCopy(branch, key) : null)).filter(Boolean);
        return incoming && selected.length
          ? [horizonCopy(source, key, selected)] : selected;
      });
      return { id, sourceId: id, title, kind: "map", virtual: true, fixedRoot: true,
        minimalRoot: true, timelineProjection: true, timelineType: "task-horizon-group",
        timelineDate: archive.timelineDate,
        timelineTaskHorizon: key, timelineTaskGroup: archive.timelineTaskGroup,
        timelineIncomingGroup: archive.timelineIncomingGroup,
        canRenameRoot: false, canMove: false, canDelete: false,
        canCreateCategory: !incoming && archive.timelineTaskGroup === "active" && key !== "long",
        canCreateTask: !incoming && archive.timelineTaskGroup === "active" && key !== "long",
        canAcceptDrop: false,
        children };
    });
    return archive;
  });
  return root;
}

export function personalTaskBranchIsArchived(node, today) {
  const archiveBefore = calendarDate(today);
  const classify = (branch) => {
    let hasTask = branch.kind === "task" && !isLabelNode(branch);
    const endDate = calendarDate(branch.timelineEndDate);
    let retainActive = hasTask && (!ENDED_STATES.has(normalizeTaskWorkflowState(branch, undefined, today))
      || !archiveBefore || !endDate || endDate >= archiveBefore);
    for (const child of branch.children || []) {
      const state = classify(child);
      hasTask ||= state.hasTask;
      retainActive ||= state.retainActive;
    }
    return { hasTask, retainActive };
  };
  const state = classify(node);
  return state.hasTask && !state.retainActive;
}

// Group whole root branches before folding or colour filtering. These wrappers
// are display containers, never new parents in the persisted shared tree.
export function groupPersonalTaskBranches(root, today) {
  const groups = ["active", "archived"].map((group) => ({
    id: `${root.id}:tasks-${group}`,
    sourceId: `${root.id}:tasks-${group}`,
    title: group === "active" ? "进行中" : "已归档",
    kind: "map", virtual: true, fixedRoot: true, minimalRoot: true,
    timelineProjection: true, timelineType: "task-group", timelineDate: root.timelineDate,
    timelineTaskGroup: group, timelineTaskGroupRoot: true,
    canRenameRoot: false, canMove: false, canDelete: false,
    timelineIncomingGroup: root.timelineIncomingGroup === true,
    canCreateCategory: !root.timelineIncomingGroup, canCreateTask: !root.timelineIncomingGroup, canAcceptDrop: false,
    children: [],
  }));
  const tag = (node, group) => ({ ...node, timelineTaskGroup: group,
    children: (node.children || []).map((child) => tag(child, group)) });
  for (const branch of root.children || []) {
    const group = personalTaskBranchIsArchived(branch, today) ? groups[1] : groups[0];
    group.children.push(tag(branch, group.timelineTaskGroup));
  }
  return { ...root, timelineTaskArchiveRoot: true, children: groups };
}

// Incoming sources are computed directories, not business branches. Split
// each source's task branches, then keep its directory inside both groups.
export function groupIncomingTaskBranches(root, today) {
  const result = groupPersonalTaskBranches({ ...root, children: [] }, today);
  for (const source of root.children || []) {
    const split = groupPersonalTaskBranches(source, today);
    split.children.forEach((group, index) => {
      if (!group.children.length) return;
      const id = `${source.id}:tasks-${group.timelineTaskGroup}`;
      result.children[index].children.push({ ...source, id, sourceId: id,
        timelineTaskGroup: group.timelineTaskGroup, children: group.children });
    });
  }
  return result;
}

export function groupPersonalTasksByHorizon(root, today) {
  return splitHorizonGroups(groupPersonalTaskBranches(root, today));
}

export function groupIncomingTasksByHorizon(root, today) {
  return splitHorizonGroups(groupIncomingTaskBranches(root, today), { incoming: true });
}

// A compact presentation of the same groups. Keep the complete logical tree
// separately for navigation, operations and folding of the hidden collection.
export function selectPersonalTaskArchiveGroup(root, selected = "active") {
  if (!root) return root;
  if (root.timelineSelectionRoot && root.timelineTaskArchiveRoot) {
    const group = selected === "archived" ? "archived" : "active";
    const options = root.children.map((branch) => {
      const ids = new Set();
      const visit = (node) => {
        if (node.quickCreate) return;
        if (node.kind === "task" && !isLabelNode(node) && node.isTask !== false
          && !node.isProjectionContext && node.canViewDetails !== false) {
          ids.add(String(node.taskId || node.entityId || node.id));
        }
        (node.children || []).forEach(visit);
      };
      visit(branch);
      return { value: branch.timelineTaskGroup, label: branch.title, count: ids.size };
    });
    const selectedBranch = root.children.find((branch) => branch.timelineTaskGroup === group);
    return { ...selectedBranch, title: root.title, timelineSelectionRoot: true, collapsible: false,
      timelineTaskGroupSwitch: true, timelineTaskGroup: group,
      timelineTaskGroupOptions: options,
      canCreateCategory: group === "active" && selectedBranch?.canCreateCategory,
      canCreateTask: group === "active" && selectedBranch?.canCreateTask,
      children: selectedBranch?.children || [] };
  }
  return { ...root, children: (root.children || []).map((child) => selectPersonalTaskArchiveGroup(child, selected)) };
}

export function isPersonalTaskGroup(node) {
  return node?.timelineTaskGroupRoot === true;
}

export function personalTaskGroupMoveError(sources, target) {
  if (target?.timelineAssigneeGroup) return "负责人分组自动归类，请移动到具体标签或任务下";
  if (target?.timelineTaskArchiveRoot) return "请选择进行中或已归档内的具体位置";
  if (target?.timelineTaskGroup && sources.some((source) =>
    source?.timelineTaskGroup && source.timelineTaskGroup !== target.timelineTaskGroup)) {
    return "进行中和已归档按整条分支的任务状态自动归类，不能跨组移动";
  }
  return "";
}
