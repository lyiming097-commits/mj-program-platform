import { isExternalPersonId } from "../../data/business-person.js";
import { isTaskCompleted, isCompletedTaskOlderThanDays } from "./task-completion.js";
import { EXTERNAL_DEPARTMENT, UNASSIGNED_DEPARTMENT } from "./task-departments.js";

// The list and its option counts share one predicate. A facet omits only its
// own selection, so selecting a status does not hide the other status counts.
export function createTaskFilterMatcher(filters, { workflow, matchesOwner, now } = {}) {
  const keyword = filters.search.trim().toLowerCase();
  const statusMatches = (task) => {
    const selected = filters.status;
    if (Array.isArray(selected)) {
      return selected.includes("全部") || selected.some((status) => (
        status === workflow.completedStatus ? isTaskCompleted(task, workflow) : task.status === status
      ));
    }
    return selected === "全部"
      || (selected === workflow.completedStatus ? isTaskCompleted(task, workflow) : task.status === selected);
  };
  return (task, omit = "") => (
    (omit === "owner" || matchesOwner(task))
    && (omit === "status" || statusMatches(task))
    && (omit === "risk" || filters.risk === "全部" || task.risk === filters.risk)
    && (!filters.hideOldCompleted || !isCompletedTaskOlderThanDays(task, 30, workflow, now))
    && (!keyword || [task.name, task.owner, task.projectName, task.stage, task.status, task.risk]
      .join(" ").toLowerCase().includes(keyword))
  );
}

export function countTaskFilterOptions(tasks, filters, context) {
  const matches = createTaskFilterMatcher(filters, context);
  const counts = {
    owners: new Map([["全部", 0]]), statuses: new Map([["全部", 0]]), risks: new Map([["全部", 0]]),
    departments: new Map(), people: new Map(),
  };
  const people = new Map(context.departmentOwners.map((owner) => [owner.value, owner]));
  const increment = (map, key) => map.set(key, (map.get(key) || 0) + 1);
  for (const task of tasks) {
    if (matches(task, "owner")) {
      increment(counts.owners, "全部");
      const owner = context.ownerId(task);
      if (owner) increment(counts.owners, `owner:${owner}`);
      const userId = String(task.assigneeUserId || "").trim();
      if (userId) increment(counts.people, userId);
      const memberships = people.get(userId)?.departmentValues
        || [isExternalPersonId(userId) ? EXTERNAL_DEPARTMENT.value : UNASSIGNED_DEPARTMENT.value];
      // A task may belong to several direct departments sharing an ancestor.
      const scopes = new Set(memberships);
      memberships.forEach((value) => context.departmentIndex.byValue.get(value)?.ancestors.forEach((ancestor) => scopes.add(ancestor)));
      scopes.forEach((value) => increment(counts.departments, value));
    }
    if (matches(task, "status")) {
      increment(counts.statuses, "全部");
      const statuses = new Set([task.status]);
      if (isTaskCompleted(task, context.workflow)) statuses.add(context.workflow.completedStatus);
      statuses.forEach((status) => increment(counts.statuses, status));
    }
    if (matches(task, "risk")) {
      increment(counts.risks, "全部");
      increment(counts.risks, task.risk);
    }
  }
  return counts;
}
