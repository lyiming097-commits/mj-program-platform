const beijingDayFormatter = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
});

export function projectGroupingDay(now = new Date()) {
  const parts = Object.fromEntries(beijingDayFormatter.formatToParts(now)
    .filter((part) => part.type !== "literal").map((part) => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function validCalendarDay(value) {
  const match = typeof value === "string" && value.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return "";
  const [, year, month, day] = match.map(Number);
  const check = new Date(0);
  check.setUTCFullYear(year, month - 1, day);
  return year > 0 && check.getUTCFullYear() === year
    && check.getUTCMonth() === month - 1 && check.getUTCDate() === day ? value : "";
}

export function projectDeadlineMonth(project, today) {
  if (!validCalendarDay(today)) throw new TypeError("A valid current calendar day is required");
  const due = validCalendarDay(project?.due);
  const start = validCalendarDay(project?.start);
  // Keep overdue projects in their deadline month; future projects must not move into this month early.
  const day = due && due < today ? due : start && start > today ? start : today;
  const key = day.slice(0, 7);
  return { key, label: `${key.slice(0, 4)}年${Number(key.slice(5))}月`, order: key };
}

export function isProjectOverdue(project, today) {
  if (!validCalendarDay(today)) throw new TypeError("A valid current calendar day is required");
  const due = validCalendarDay(project?.due);
  return Boolean(due && due < today);
}

function compareProjectStart(left, right) {
  return String(left.start || "").localeCompare(String(right.start || ""));
}

function compareProjectName(left, right) {
  return String(left.name || "").localeCompare(String(right.name || ""), "zh-CN");
}

function compareProjectPriority(left, right, priorityRank) {
  return priorityRank(left.priority) - priorityRank(right.priority);
}

function compareProjectDeadline(left, right) {
  const leftDue = validCalendarDay(left.due);
  const rightDue = validCalendarDay(right.due);
  if (!leftDue && rightDue) return 1;
  if (leftDue && !rightDue) return -1;
  return leftDue.localeCompare(rightDue);
}

function compareProjects(left, right, priorityRank, sortBy) {
  const priorityFirst = sortBy === "priority";
  const primaryOrder = priorityFirst
    ? compareProjectPriority(left, right, priorityRank)
    : compareProjectDeadline(left, right);
  return primaryOrder
    || (priorityFirst ? 0 : compareProjectPriority(left, right, priorityRank))
    || compareProjectStart(left, right)
    || compareProjectName(left, right);
}

export function groupProjectMonths(projects, {
  today, priorityRank = () => 0, sortBy = "deadline",
}) {
  const priorityFirst = sortBy === "priority";
  const rows = projects.map((project) => ({
    project, group: projectDeadlineMonth(project, today),
  })).sort((left, right) => {
    const groupOrder = left.group.order.localeCompare(right.group.order);
    return groupOrder || compareProjects(
      left.project, right.project, priorityRank, priorityFirst ? "priority" : "deadline",
    );
  });
  const groups = new Map();
  for (const { project, group } of rows) {
    if (!groups.has(group.key)) groups.set(group.key, { key: group.key, label: group.label, projects: [] });
    groups.get(group.key).projects.push(project);
  }
  return [...groups.values()];
}

function projectOwnerGroup(project) {
  const ownerId = String(project?.ownerUserId ?? "").trim();
  const ownerName = String(project?.owner ?? "").trim();
  if (ownerId) return { key: `owner:id:${ownerId}`, ownerId, ownerName, unassigned: false };
  if (ownerName && ownerName !== "未指定" && ownerName !== "未指定负责人") {
    return { key: `owner:name:${ownerName}`, ownerId: "", ownerName, unassigned: false };
  }
  return { key: "owner:unassigned", ownerId: "", ownerName: "", unassigned: true };
}

export function groupProjectOwners(projects, {
  priorityRank = () => 0, sortBy = "deadline", unassignedFirst = false,
} = {}) {
  const groups = new Map();
  for (const project of projects) {
    const identity = projectOwnerGroup(project);
    if (!groups.has(identity.key)) {
      groups.set(identity.key, { ...identity, projects: [], ownerNames: new Set() });
    }
    const group = groups.get(identity.key);
    if (identity.ownerName) group.ownerNames.add(identity.ownerName);
    group.projects.push(project);
  }

  return [...groups.values()]
    .map((group) => {
      const ownerName = [...group.ownerNames].sort((left, right) => left.localeCompare(right, "zh-CN"))[0] || "";
      const label = group.unassigned
        ? "未指定负责人"
        : ownerName || "未命名负责人";
      return {
        key: group.key,
        label,
        ownerId: group.ownerId,
        ownerName,
        projects: [...group.projects].sort((left, right) => (
          compareProjects(left, right, priorityRank, sortBy)
        )),
      };
    })
    .sort((left, right) => {
      if (left.key === "owner:unassigned") return right.key === left.key ? 0 : (unassignedFirst ? -1 : 1);
      if (right.key === "owner:unassigned") return unassignedFirst ? 1 : -1;
      const nameOrder = left.ownerName.localeCompare(right.ownerName, "zh-CN");
      return nameOrder || left.key.localeCompare(right.key, "zh-CN");
    });
}

function groupNode(group, axis, collapsePath, children = null) {
  const projectCount = children
    ? children.reduce((total, child) => total + child.projectCount, 0)
    : group.projects.length;
  return {
    ...group,
    axis,
    mode: axis,
    collapseKey: JSON.stringify(collapsePath),
    projectCount,
    children: children || null,
    projects: children ? [] : group.projects,
  };
}

function nestedMonthGroups(projects, { today, priorityRank, sortBy, groupingMode, parentKey }) {
  return groupProjectMonths(projects, { today, priorityRank, sortBy })
    .map((month) => groupNode(
      month,
      "month",
      [groupingMode, parentKey, "month", month.key],
    ));
}

function nestedOwnerGroups(projects, { priorityRank, sortBy, groupingMode, parentKey }) {
  return groupProjectOwners(projects, { priorityRank, sortBy })
    .map((owner) => groupNode(
      owner,
      "owner",
      [groupingMode, parentKey, "owner", owner.key],
    ));
}

export function groupProjectHierarchy(projects, {
  today, priorityRank = () => 0, sortBy = "deadline", groupingMode = "owner-month",
}) {

  const overdue = projects.filter((project) => isProjectOverdue(project, today));
  const current = projects.filter((project) => !isProjectOverdue(project, today));
  const regularGroups = groupingMode === "month-owner"
    ? groupProjectMonths(current, { today, priorityRank, sortBy })
      .map((month) => groupNode(
        month,
        "month",
        [groupingMode, "month", month.key],
        nestedOwnerGroups(month.projects, {
          priorityRank, sortBy, groupingMode, parentKey: month.key,
        }),
      ))
    : groupProjectOwners(current, { priorityRank, sortBy, unassignedFirst: true })
      .map((owner) => groupNode(
        owner,
        "owner",
        [groupingMode, "owner", owner.key],
        nestedMonthGroups(owner.projects, {
          today, priorityRank, sortBy, groupingMode, parentKey: owner.key,
        }),
      ));

  if (!overdue.length) return regularGroups;

  const overdueGroup = groupNode(
    { key: "overdue", label: "逾期项目", projects: [] },
    "overdue",
    ["overdue"],
    groupProjectOwners(overdue, { priorityRank, sortBy }).map((owner) => groupNode(
      owner,
      "owner",
      ["overdue", "owner", owner.key],
    )),
  );
  return [overdueGroup, ...regularGroups];
}

export function createProjectMonthClock({
  isActive, onDayChange, now = () => new Date(), documentRef = globalThis.document,
  setTimer = globalThis.setTimeout, clearTimer = globalThis.clearTimeout,
}) {
  let running = false;
  let timer = null;
  let previousDay = "";

  function clearScheduledCheck() {
    if (timer !== null) clearTimer(timer);
    timer = null;
  }

  function sync() {
    clearScheduledCheck();
    if (!running || !isActive() || documentRef?.visibilityState === "hidden") return;
    const day = projectGroupingDay(now());
    if (day !== previousDay) {
      previousDay = day;
      onDayChange(day);
    }
    timer = setTimer(sync, 60_000);
  }

  return {
    sync,
    start() {
      if (running) return;
      running = true;
      documentRef?.addEventListener("visibilitychange", sync);
      sync();
    },
    stop() {
      running = false;
      clearScheduledCheck();
      documentRef?.removeEventListener("visibilitychange", sync);
    },
  };
}
