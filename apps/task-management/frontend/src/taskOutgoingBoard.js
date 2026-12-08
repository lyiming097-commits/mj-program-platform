import { normalizeTaskWorkflowState } from "./taskWorkflow.js";
import { taskCreatorId, taskResponsibleId } from "./taskPersonalTaskMembership.js";

export const OUTGOING_BOARD_ID = "todo-timeline:outgoing-board";
const names = new Intl.Collator("zh-CN-u-co-pinyin", { numeric: true, sensitivity: "base" });

export function matchesOutgoingHorizon(task, horizon = "all") {
  return horizon === "all" || (task.planningHorizon === "long" ? "long" : "short") === horizon;
}

// Keep the authorized people list stable, including people with no matching
// tasks. Counts/ranking follow the cycle filter; closed work never counts.
export function boardPersonId(task, incoming = false) {
  return incoming ? taskCreatorId(task) : taskResponsibleId(task);
}

export function outgoingAssigneeOptions(tasks, today, employees = [], horizon = "all", { incoming = false, reminders = false } = {}) {
  const people = new Map(employees.map(person => [String(person.userId || person.id), person]));
  const groups = new Map(), seen = new Set();
  for (const task of tasks) {
    const id = String(task.taskId || task.id), personId = boardPersonId(task, incoming);
    if (!personId || seen.has(id)) continue;
    seen.add(id);
    if (!groups.has(personId)) {
      const person = people.get(personId);
      groups.set(personId, { value: personId,
        label: person?.name || (incoming ? task.createdByName || task.creatorName || task.originUserName
          : task.person || task.assigneeUserName) || personId,
        pinyin: person?.pinyin, pinyinInitials: person?.pinyinInitials, count: 0 });
    }
    if (matchesOutgoingHorizon(task, horizon)
      && (reminders || !["completed", "terminated"].includes(normalizeTaskWorkflowState(task, undefined, today)))) groups.get(personId).count++;
  }
  const options = [...groups.values()].sort((a, b) => b.count - a.count || names.compare(a.label, b.label) || names.compare(a.value, b.value));
  return options.map(option => ({ ...option, description: `${option.count}项${reminders ? "提醒" : "未结束"}` }));
}

// Only change canvas presentation. Retain the underlying summary nodes for
// task identity, permissions, detail navigation, search and workflow actions.
export function outgoingBoardTree(root) {
  if (!root) return root;
  if (root.id === "todo-timeline:outgoing") return {
    id: OUTGOING_BOARD_ID, sourceId: OUTGOING_BOARD_ID, title: "交办任务看板",
    kind: "map", virtual: true, fixedRoot: true, collapsible: false, outgoingBoard: true,
    canMove: false, canAcceptDrop: false, children: root.children,
  };
  return root.children?.length ? { ...root, children: root.children.map(outgoingBoardTree) } : root;
}
