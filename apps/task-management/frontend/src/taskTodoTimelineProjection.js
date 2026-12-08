import { taskTimelineWeekForDate } from "./taskTimelineProjection.js";
import { isPersonalFallbackRole } from "./taskPersonalFallback.js";
import { normalizeTaskWorkflowState } from "./taskWorkflow.js";
import { groupTimelineIncoming } from "./taskTodoIncoming.js";
import { isOriginalTimelineTask } from "./taskReferenceIdentity.js";
import { isOwnUnifiedMemoTask } from "./taskPersonalTaskMembership.js";
import { createDailyStructureSelector, dailyStructureSelection } from "./taskTodoDailyStructure.js";
import { personalCollectionGroups } from "./taskPersonalCollectionTree.js";
import { personalTaskMembership } from "./taskPersonalTaskMembership.js";
import { DAILY_INCOMING_ID, dailyIncomingByDate } from "./taskDailyIncoming.js";

const TERMINAL_STATES = new Set(["completed", "terminated"]);
const DATE_PATTERN = /^\d{4}-(0[1-9]|1[0-2])-([0-2]\d|3[01])$/;
const DAY_IN_MILLISECONDS = 24 * 60 * 60 * 1000;
const WEEKDAY_LABELS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"];
const businessDateFormatter = new Intl.DateTimeFormat("en-US", { timeZone: "Asia/Shanghai", year: "numeric",
  month: "2-digit", day: "2-digit" });

export const TODO_TIMELINE_UNCATEGORIZED_ID = "";
export const TODO_TIMELINE_BASELINE_DATE = "0001-01-01";

export function todoTimelineVersions(options = {}) {
  if (Array.isArray(options.versions) && options.versions.length) {
    return options.versions.filter((version) => version.effectiveDate === TODO_TIMELINE_BASELINE_DATE
      || validDateOnly(version.effectiveDate)).slice()
      .sort((a, b) => a.effectiveDate.localeCompare(b.effectiveDate));
  }
  return [{ effectiveDate: TODO_TIMELINE_BASELINE_DATE,
    categories: options.categories || [], taskCategories: options.assignments || [] }];
}

function versionAt(versions, day, dailyArrangements = false) {
  if (dailyArrangements) return versions.find((version) => version.dailyArrangement && version.effectiveDate === day);
  const shared = versions.find((version) => version.sharedTree);
  if (shared) return shared;
  let low = 0;
  let high = versions.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (versions[middle].effectiveDate <= day) low = middle + 1;
    else high = middle;
  }
  const version = versions[low - 1];
  return version?.dateOnly && version.effectiveDate !== day ? undefined : version;
}

export function todoTimelineStateForDate(options, day) {
  return versionAt(todoTimelineVersions(options), day, options.dailyArrangements) || {
    ...(options.dailyArrangements ? { effectiveDate: day, version: 0, dateOnly: true, dailyArrangement: true } : {}),
    categories: [], taskCategories: [], taskPlacements: [] };
}

// Responses include structure and the changed assignment, never unfiltered
// task IDs. Preserve other dates and their already authorized assignments.
export function applyTodoTimelineMutation(options, response, today) {
  const version = response.timelineVersion;
  if (!version?.effectiveDate) throw new Error("时间图已保存，但日期版本未同步，请刷新后重试");
  const versions = todoTimelineVersions(options);
  // Full authoritative snapshots include the boundary restored after a past
  // edit. Apply both together so the next day never temporarily inherits it.
  if (Array.isArray(version.taskPlacements) && Array.isArray(version.taskCategories)) {
    const { preservedVersions = [], ...saved } = version;
    const replacements = new Map([...preservedVersions, saved].map((row) => [row.effectiveDate, row]));
    const updated = [...versions.filter((row) => !replacements.has(row.effectiveDate)), ...replacements.values()]
      .sort((a, b) => a.effectiveDate.localeCompare(b.effectiveDate));
    const current = versionAt(updated, today, options.dailyArrangements) || { categories: [], taskCategories: [] };
    return { todoTimelineVersions: updated, todoCategories: current.categories, todoTaskCategories: current.taskCategories };
  }
  const previous = versionAt(versions, version.effectiveDate);
  const categoryIds = new Set(version.categories.map((category) => String(category.id)));
  const assignments = categoryAssignmentMap(previous?.taskCategories);
  if (response.taskId) {
    if (response.categoryId) assignments.set(String(response.taskId), String(response.categoryId));
    else assignments.delete(String(response.taskId));
  }
  const placements = new Map((previous?.taskPlacements || []).map((item) => [String(item.taskId), { ...item }]));
  for (const item of response.placementChanges || []) {
    placements.set(String(item.taskId), { ...item });
    if (item.categoryId) assignments.set(String(item.taskId), String(item.categoryId));
    else assignments.delete(String(item.taskId));
  }
  if (response.taskId && !(response.placementChanges || []).length) {
    placements.set(String(response.taskId), { taskId: String(response.taskId),
      parentTaskId: "", categoryId: String(response.categoryId || ""), sortOrder: 0 });
  }
  for (const item of placements.values()) {
    if (item.categoryId && !categoryIds.has(String(item.categoryId))) item.categoryId = "";
  }
  const next = { ...version, taskPlacements: [...placements.values()], taskCategories: [...assignments.entries()]
    .filter(([, categoryId]) => categoryIds.has(categoryId))
    .map(([taskId, categoryId]) => ({ taskId, categoryId })) };
  const updated = [...versions.filter((item) => item.effectiveDate !== version.effectiveDate), next]
    .sort((a, b) => a.effectiveDate.localeCompare(b.effectiveDate));
  const current = versionAt(updated, today, options.dailyArrangements) || { categories: [], taskCategories: [] };
  return { todoTimelineVersions: updated, todoCategories: current.categories, todoTaskCategories: current.taskCategories };
}

function taskId(task) {
  return String(task?.id ?? task?.taskId ?? task?.task_id ?? "").trim();
}

function validDateOnly(value) {
  const normalized = String(value ?? "").trim().slice(0, 10);
  if (!DATE_PATTERN.test(normalized)) return "";
  const [year, month, day] = normalized.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year
    && date.getUTCMonth() === month - 1
    && date.getUTCDate() === day
    ? normalized
    : "";
}

function businessDateOnly(value) {
  if (typeof value !== "string" || !value.trim()) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return validDateOnly(value);
  const timestamp = Date.parse(value);
  if (!Number.isFinite(timestamp)) return "";
  const parts = businessDateFormatter.formatToParts(timestamp);
  const part = (type) => parts.find((item) => item.type === type)?.value;
  return validDateOnly(`${part("year")}-${part("month")}-${part("day")}`);
}

function outgoingCreationDate(task, userId) {
  const creatorId = String(task?.createdBy ?? task?.createdByUserId ?? "");
  if (!userId || creatorId !== String(userId)) return "";
  const assignees = Array.isArray(task?.assignees) && task.assignees.length
    ? task.assignees.map((person) => String(person.userId ?? person.id ?? ""))
    : Array.isArray(task?.assigneeUserIds) && task.assigneeUserIds.length
      ? task.assigneeUserIds.map(String) : [String(task?.assigneeUserId ?? "")];
  // Unassigned work follows the same creator-only date rule as work delegated
  // to someone else. Assigning it to oneself restores the ordinary date union.
  if (assignees.includes(creatorId)) return "";
  return businessDateOnly(task?.createdAt ?? task?.created_at);
}

function uniqueTasks(tasks) {
  const result = [];
  const seen = new Set();
  for (const [sourceIndex, task] of (Array.isArray(tasks) ? tasks : []).entries()) {
    const id = taskId(task);
    if (!id || seen.has(id) || !task || typeof task !== "object" || task.isTask === false) continue;
    seen.add(id);
    result.push({ id, task, sourceIndex });
  }
  return result;
}

function taskStartDate(task) {
  return validDateOnly(task?.startDate ?? task?.start_date)
    || validDateOnly(task?.estimatedCompletionDate ?? task?.estimated_completion_date);
}

function taskEndDate(task) {
  return validDateOnly(task.timelineEndDate || task.actualCompletionDate || task.completedAt || task.terminatedAt);
}

export function taskTimelinePeriods(task, today) {
  const stage = normalizeTaskWorkflowState(task, undefined, today);
  const periods = Array.isArray(task.timelinePeriods) && task.timelinePeriods.length
    ? task.timelinePeriods
    : [{ startDate: task.startDate ?? task.start_date,
      estimatedCompletionDate: task.estimatedCompletionDate ?? task.estimated_completion_date,
      endDate: TERMINAL_STATES.has(stage) ? taskEndDate(task) : "",
      workflowStage: stage }];
  return periods.map((period, index) => {
    const startDate = validDateOnly(period.startDate);
    const estimatedCompletionDate = validDateOnly(period.estimatedCompletionDate);
    const planStartDate = startDate || estimatedCompletionDate;
    return { ...period, startDate, estimatedCompletionDate, endDate: validDateOnly(period.endDate),
      // The server sends the actual restart boundary. The fallback also keeps
      // older responses from projecting a superseded round into future dates.
      supersededDate: validDateOnly(period.supersededDate) || (index < periods.length - 1
        ? validDateOnly(periods[index + 1].startDate) || validDateOnly(period.endDate) : ""),
      planStartDate,
      planEndDate: planStartDate && (estimatedCompletionDate > planStartDate ? estimatedCompletionDate : planStartDate) };
  });
}

function taskPeriodOn(source, day, today) {
  if (source.activeEligible === false) return undefined;
  const period = source.periods.at(-1);
  if (!period) return undefined;
  if (source.outgoingCreationDate) return day === source.outgoingCreationDate ? period : undefined;
  const planned = period.planStartDate && period.planStartDate <= day && day <= period.planEndDate;
  const visible = planned || (TERMINAL_STATES.has(period.workflowStage)
    ? period.endDate === day : day === today && (!period.startDate || today >= period.startDate));
  return visible ? period : undefined;
}

function categoryAssignmentMap(assignments) {
  const result = new Map();
  if (assignments instanceof Map) return new Map(assignments);
  if (Array.isArray(assignments)) {
    assignments.forEach((assignment) => {
      const id = String(assignment?.taskId ?? assignment?.task_id ?? "").trim();
      const categoryId = String(assignment?.categoryId ?? assignment?.category_id ?? "").trim();
      if (id && categoryId) result.set(id, categoryId);
    });
    return result;
  }
  if (assignments && typeof assignments === "object") {
    Object.entries(assignments).forEach(([id, categoryId]) => {
      const normalizedCategoryId = String(categoryId ?? "").trim();
      if (id && normalizedCategoryId) result.set(String(id), normalizedCategoryId);
    });
  }
  return result;
}

function normalizedCategories(categories) {
  const seen = new Set();
  return (Array.isArray(categories) ? categories : [])
    .map((category, index) => ({
      id: String(category?.id ?? category?.categoryId ?? category?.category_id ?? "").trim(),
      parentId: String(category?.parentId ?? category?.parent_id ?? "").trim(),
      parentTaskId: String(category?.parentTaskId ?? category?.parent_task_id ?? "").trim(),
      parentOther: category?.parentOther === true,
      contentTaskId: String(category?.contentTaskId || ""),
      displayType: category?.displayType || "label",
      labelBeforeStart: category?.labelBeforeStart === true,
      isOriginal: category?.isOriginal,
      rolledFromDate: category?.rolledFromDate || "",
      keepVisible: category?.keepVisible,
      keepSubtree: category?.keepSubtree === true,
      defaultRole: category?.defaultRole || "",
      legacyMemoNodeId: category?.legacyMemoNodeId || "",
      startDate: validDateOnly(category?.startDate),
      name: String(category?.name ?? category?.categoryName ?? category?.category_name ?? "").trim(),
      sortOrder: Number(category?.sortOrder ?? category?.sort_order ?? index) || 0,
    }))
    .filter((category) => {
      if (!category.id || seen.has(category.id)) return false;
      seen.add(category.id);
      return true;
    })
    .sort((left, right) => (
      left.sortOrder - right.sortOrder
      || left.name.localeCompare(right.name, "zh-CN")
      || left.id.localeCompare(right.id, undefined, { numeric: true })
    ));
}

function dateTimestamp(value) {
  const [year, month, day] = value.split("-").map(Number);
  return Date.UTC(year, month - 1, day);
}

function dateFromTimestamp(timestamp) {
  return new Date(timestamp).toISOString().slice(0, 10);
}

function addDays(value, amount) {
  return dateFromTimestamp(dateTimestamp(value) + amount * DAY_IN_MILLISECONDS);
}

function monthWeeks(monthKey) {
  const [year, month] = monthKey.split("-").map(Number);
  const firstDate = `${monthKey}-01`;
  const lastDate = dateFromTimestamp(Date.UTC(year, month, 0));
  const firstWeek = taskTimelineWeekForDate(firstDate);
  const lastWeek = taskTimelineWeekForDate(lastDate);
  const weeks = [];
  for (
    let weekStart = firstWeek.startDate;
    weekStart <= lastWeek.startDate;
    weekStart = addDays(weekStart, 7)
  ) {
    const week = taskTimelineWeekForDate(weekStart);
    weeks.push({
      ...week,
      rangeLabel: [week.startDate, week.endDate]
        .map((date) => `${Number(date.slice(5, 7))}月${Number(date.slice(8, 10))}日`)
        .join("～"),
      days: WEEKDAY_LABELS.map((label, index) => ({
        date: addDays(weekStart, index),
        label,
      })),
    });
  }
  return weeks;
}

function compareEntries(left, right) {
  return Number(right.rolledForward) - Number(left.rolledForward)
    || left.startDate.localeCompare(right.startDate)
    || left.sourceIndex - right.sourceIndex
    || left.id.localeCompare(right.id, undefined, { numeric: true });
}

function dayCategoryTree(categories, dayEntries, retainedInstances = [], { currentUserId = "", rootEntries = [], includeIncoming = true, fullTree = false, collectionMode = "", masterTree = false, today = "" } = {}) {
  const categoryRows = categories.map((category) => {
    return {
      ...category,
      entries: [], tasks: [], taskCount: 0,
      uncategorized: category.id === TODO_TIMELINE_UNCATEGORIZED_ID,
      children: [],
    };
  });
  const categoriesById = new Map(categoryRows.map((category) => [category.id, category]));
  const tasksById = new Map(dayEntries.map((entry) => [entry.id, entry]));
  const roots = [];
  categoryRows.forEach((category) => {
    const parent = category.parentId ? categoriesById.get(category.parentId)
      : category.parentOther ? categoriesById.get("") : null;
    const parentTask = category.parentTaskId ? tasksById.get(category.parentTaskId) : null;
    if (parent) parent.children.push(category);
    else if (parentTask) parentTask.categories.push(category);
    else roots.push(category);
  });
  dayEntries.forEach((entry) => {
    if (entry.hidden) return;
    const parentTask = entry.parentTaskId ? tasksById.get(entry.parentTaskId) : null;
    const parent = parentTask && parentTask !== entry ? parentTask
      : categoriesById.get(entry.categoryId) || categoriesById.get("");
    parent.entries.push(entry);
    if (parent.tasks) parent.tasks.push(entry.task);
  });
  // Generated fallback labels have no independent display purpose when their
  // contents are absent from this projection. Ordinary empty labels remain.
  const prune = (nodes) => nodes.filter((node) => {
    if (node.children) node.children = prune(node.children);
    if (node.categories) node.categories = prune(node.categories);
    if (node.entries) node.entries = prune(node.entries);
    return !isPersonalFallbackRole(node.defaultRole) || node.taskEntry || node.entries?.length || node.children?.length;
  });
  roots.splice(0, roots.length, ...prune(roots));
  // Other retains an entry for tasks organized elsewhere. These are visual
  // references to the same task and dated subtree, with independent UI IDs.
  const other = categoriesById.get("");
  if (collectionMode || masterTree) {
    const completeRoots = [...roots.filter((category) => category !== other), ...other.children, ...other.entries];
    if (!collectionMode || collectionMode === "all" || collectionMode === "master") {
      rootEntries.push(...completeRoots.filter((node) => node.task));
      return completeRoots.filter((node) => !node.task);
    }
    return [{ ...other, name: collectionMode === "outgoing" ? "我交办他人的" : "他人交办我的",
      incomingRoot: true, children: personalCollectionGroups(completeRoots, collectionMode, currentUserId, today, retainedInstances),
      entries: [], tasks: [] }];
  }
  if (currentUserId) {
    groupTimelineIncoming(roots, other, dayEntries, retainedInstances, rootEntries, currentUserId);
    const count = (node) => {
      const ids = new Set(node.task ? [node.id] : node.taskEntry ? [node.taskEntry.id] : []);
      [...(node.children || node.categories || []), ...node.entries].forEach((child) => {
        count(child).forEach((id) => ids.add(id));
      });
      node.taskCount = ids.size;
      return ids;
    };
    [...roots, ...rootEntries].forEach(count);
    // Automatic source groups are optional. Omitting them must preserve any
    // manually arranged occurrences and the branches carried with those tasks.
    return roots.filter((category) => !category.incomingRoot
      || (includeIncoming && (fullTree || category.taskCount > 0)));
  }
  const cloneTask = (entry, rootId, isRoot = false) => {
    const copy = { ...entry, instanceId: `${entry.id}:other:${rootId}`, otherProjectionRootId: rootId,
      otherReference: isRoot, entries: entry.entries.map((child) => cloneTask(child, rootId)),
      categories: entry.categories.map((category) => cloneCategory(category, rootId)) };
    if (isRoot) Object.assign(copy, { parentTaskId: "", categoryId: "", categoryName: "其他", sortOrder: entry.otherSortOrder });
    retainedInstances.push(copy);
    return copy;
  };
  const cloneCategory = (category, rootId) => ({ ...category, instanceId: `${category.id}:other:${rootId}`,
    otherProjectionRootId: rootId, entries: category.entries.map((entry) => cloneTask(entry, rootId)),
    children: category.children.map((child) => cloneCategory(child, rootId)) });
  const retained = dayEntries.filter((entry) => entry.retainInOther && !other.entries.includes(entry))
    .map((entry) => cloneTask(entry, entry.id, true));
  other.entries.push(...retained);
  other.tasks.push(...retained.map((entry) => entry.task));
  const countTasks = (node, path = new Set()) => {
    if (path.has(node)) return new Set();
    const next = new Set(path).add(node);
    const ids = new Set(node.task ? [node.id] : node.taskEntry ? [node.taskEntry.id] : []);
    for (const child of [...(node.children || node.categories || []), ...node.entries]) {
      for (const id of countTasks(child, next)) ids.add(id);
    }
    node.taskCount = ids.size;
    return ids;
  };
  roots.forEach((node) => countTasks(node));
  return roots;
}

function freezeEmptyCategoryTree(categories) {
  categories.forEach((category) => {
    freezeEmptyCategoryTree(category.children);
    Object.freeze(category.entries);
    Object.freeze(category.tasks);
    Object.freeze(category);
  });
  return Object.freeze(categories);
}

/**
 * Build a private todo calendar projection without creating duplicate tasks.
 * Independent daily arrangements render only persisted positions. The backend
 * owns rollover; this projection never copies tasks or populates missing dates.
 * The prior shared-tree date filters remain for older servers and collection views.
 */
export function buildTaskTodoTimelineProjection(tasks, today, options = {}) {
  const normalizedToday = validDateOnly(today);
  if (!normalizedToday) throw new TypeError("today must use a valid YYYY-MM-DD date");

  const versions = todoTimelineVersions(options).map((version) => {
    const categories = normalizedCategories(version.categories);
    const templates = [...categories,
      { id: TODO_TIMELINE_UNCATEGORIZED_ID, parentId: "", name: "其他", sortOrder: categories.length }];
    return { ...version, categories, templates, hasContentNodes: categories.some((row) => row.contentTaskId),
      categoryNames: new Map(categories.map((category) => [category.id, category.name])),
      assignments: categoryAssignmentMap(version.taskCategories),
      placements: new Map((version.taskPlacements || []).map((item) => [String(item.taskId), item])),
      emptyCategories: freezeEmptyCategoryTree(dayCategoryTree(templates.filter((row) => !row.contentTaskId), [], [], options)) };
  });
  const emptyState = { dateOnly: true, dailyArrangement: options.dailyArrangements === true,
    categories: [], templates: [{ id: "", name: "其他", parentId: "", sortOrder: 0 }],
    categoryNames: new Map(), assignments: new Map(), placements: new Map() };
  emptyState.emptyCategories = freezeEmptyCategoryTree(dayCategoryTree(emptyState.templates, [], [], options));
  const stateAt = (day) => versionAt(versions, day, options.dailyArrangements) || emptyState;
  const categories = stateAt(normalizedToday).categories;
  const entries = [];
  const sources = uniqueTasks(tasks).map((source) => {
    const periods = taskTimelinePeriods(source.task, normalizedToday);
    const creationDate = outgoingCreationDate(source.task, options.currentUserId);
    return { ...source, currentStartDate: taskStartDate(source.task),
      activeEligible: !options.masterTree || personalTaskMembership(source.task, "master", options.currentUserId),
      workflowState: normalizeTaskWorkflowState(source.task, undefined, normalizedToday), periods,
      outgoingCreationDate: creationDate };
  });
  const sourcesById = new Map(sources.map((source) => [source.id, source]));
  const dailyIncoming = options.dailyIncomingTasks
    ? dailyIncomingByDate(options.dailyIncomingTasks, options.currentUserId, normalizedToday) : null;
  // This cache lives for just this build. Switching owners, receiving a save,
  // or changing permissions always builds fresh indexes from the new inputs.
  const structureSelectors = new Map();
  const dailySources = new Map();
  function sourcesForDailyArrangement(state) {
    if (!dailySources.has(state)) {
      const arranged = new Set([...state.placements].filter(([, row]) => !row.hidden).map(([id]) => id));
      const positioned = new Set(state.placements.keys());
      for (const row of state.categories) {
        if (!row.contentTaskId) continue;
        positioned.add(row.contentTaskId);
        if (row.displayType === "task") arranged.add(row.contentTaskId);
      }
      const resolve = ids => [...ids].map(id => sourcesById.get(id)).filter(Boolean);
      dailySources.set(state, { arranged: resolve(arranged), positioned: resolve(positioned) });
    }
    return dailySources.get(state);
  }
  const calendarYears = new Set([normalizedToday.slice(0, 4)]);
  if (/^\d{4}-\d{2}$/.test(options.activeMonth || "")) calendarYears.add(options.activeMonth.slice(0, 4));
  if (options.calendarRange) {
    calendarYears.add(options.calendarRange.start.slice(0, 4));
    calendarYears.add(options.calendarRange.end.slice(0, 4));
  }
  versions.forEach((version) => {
    if (version.effectiveDate !== TODO_TIMELINE_BASELINE_DATE) calendarYears.add(version.effectiveDate.slice(0, 4));
    version.categories.forEach((row) => {
      if (row.startDate) calendarYears.add(row.startDate.slice(0, 4));
    });
  });

  const entryForDate = (source, day) => {
    const period = taskPeriodOn(source, day, normalizedToday);
    const startDate = period?.planStartDate || taskStartDate(source.task);
    const state = stateAt(day);
    const placement = state.placements.get(source.id);
    const categoryId = placement ? String(placement.categoryId || "") : state.assignments.get(source.id) || "";
    // Only the current execution supplies calendar dates and shared state;
    // older executions remain available in the task's operation history.
    return { ...source,
      startDate, effectiveDate: day, rolledForward: Boolean(period?.planEndDate && day > period.planEndDate),
      undated: !validDateOnly(source.task?.startDate ?? source.task?.start_date),
      categoryId: state.categoryNames.has(categoryId) ? categoryId : "",
      categoryName: state.categoryNames.get(categoryId) || "其他",
      parentTaskId: String(placement?.parentTaskId || ""),
      inDay: placement?.inDay === true,
      hidden: placement?.hidden === true,
      ...(state.dailyArrangement ? { originalOverride: placement?.isOriginal === true } : {}),
      retainInOther: placement?.retainInOther === true,
      otherSortOrder: Number(placement?.otherSortOrder) || 0,
      sortOrder: placement ? Number(placement.sortOrder) || 0 : 100000 + source.sourceIndex };
  };
  const entriesBySpecialDate = new Map();
  for (const source of sources) {
    if (options.dailyArrangements) continue;
    // Context-only tasks may be carried by a matching branch, but must not
    // create their own dates or reminders in the personal master tree.
    if (!source.activeEligible) continue;
    // Calendar navigation follows recorded dates, even after a task is carried
    // forward or completed. Every displayed year retains all twelve months.
    source.periods.forEach((period) => {
      if (period.endDate) calendarYears.add(period.endDate.slice(0, 4));
      if (!period.planStartDate) return;
      for (let year = Number(period.planStartDate.slice(0, 4)); year <= Number(period.planEndDate.slice(0, 4)); year++) {
        calendarYears.add(String(year).padStart(4, "0"));
      }
    });
    const currentPeriod = source.periods.at(-1);
    if (!currentPeriod) continue;
    if (source.outgoingCreationDate) {
      const date = source.outgoingCreationDate;
      if (!taskPeriodOn(source, date, normalizedToday)) continue;
      calendarYears.add(date.slice(0, 4));
      entriesBySpecialDate.set(date, [...entriesBySpecialDate.get(date) || [], entryForDate(source, date)]);
      if (date >= normalizedToday) entries.push(entryForDate(source, date));
      continue;
    }
    if (TERMINAL_STATES.has(currentPeriod.workflowStage)) {
      const finalDate = currentPeriod.endDate || currentPeriod.planStartDate;
      if (finalDate && finalDate >= normalizedToday) entries.push(entryForDate(source, finalDate));
      continue;
    }

    const effectiveDate = currentPeriod.startDate > normalizedToday ? currentPeriod.startDate : normalizedToday;
    entries.push(entryForDate(source, effectiveDate));
  }

  const entriesByDate = new Map();
  entries.forEach((entry) => {
    if (!entriesByDate.has(entry.effectiveDate)) entriesByDate.set(entry.effectiveDate, []);
    entriesByDate.get(entry.effectiveDate).push(entry);
  });
  for (const [date, rows] of entriesBySpecialDate) {
    if (!entriesByDate.has(date)) entriesByDate.set(date, []);
    entriesByDate.get(date).push(...rows.filter((row) => !entriesByDate.get(date).some((existing) => existing.id === row.id)));
  }
  entriesByDate.forEach((dateEntries) => dateEntries.sort(compareEntries));

  // Empty dates share an immutable template only within the same version.
  const monthKeys = [...calendarYears].sort().flatMap((year) => Array.from(
    { length: 12 }, (_, index) => `${year}-${String(index + 1).padStart(2, "0")}`,
  )).filter((month) => (!options.activeMonthOnly || !options.activeMonth || month === options.activeMonth)
    && (!options.calendarRange
    || (month >= options.calendarRange.start.slice(0, 7) && month <= options.calendarRange.end.slice(0, 7))));
  const taskInstances = [];
  const monthRows = monthKeys.map((monthKey) => {
    const [, monthValue] = monthKey.split("-");
    const weeks = monthWeeks(monthKey).map((week) => {
      const days = week.days.filter((day) => !options.calendarRange || (
        day.date >= options.calendarRange.start && day.date <= options.calendarRange.end
        && day.date.slice(0, 7) === monthKey
      )).map((day) => {
        const state = stateAt(day.date);
        const positions = state.dailyArrangement && !state.sharedTree ? sourcesForDailyArrangement(state) : null;
        let dateEntries = entriesByDate.get(day.date) || [];
        if (positions) {
          dateEntries = positions.arranged.map((source) => entryForDate(source, day.date)).sort(compareEntries);
        } else if (state.dailyArrangement) {
          const arrangedIds = new Set([...state.placements].filter(([, row]) => !row.hidden).map(([id]) => id));
          state.categories.forEach((row) => { if (row.contentTaskId && row.displayType === "task") arrangedIds.add(row.contentTaskId); });
          dateEntries = sources.filter((source) => arrangedIds.has(source.id))
            .map((source) => entryForDate(source, day.date)).sort(compareEntries);
        } else if (!options.activeMonth || options.includeAllMonths || monthKey === options.activeMonth) {
          dateEntries = sources.filter((source) => taskPeriodOn(source, day.date, normalizedToday))
            .map((source) => entryForDate(source, day.date)).sort(compareEntries);
        }
        const showAll = options.fullTree && day.date === (options.fullTreeDate || normalizedToday);
        const intrinsicIds = new Set(showAll ? sources.map((source) => source.id) : dateEntries.map((entry) => entry.id));
        // Date and horizon rules select active seeds only. Shared-tree context
        // is then carried without applying those filters a second time.
        const eligibleSources = positions?.positioned || (state.sharedTree || state.dailyArrangement ? sources
          : sources.filter((source) => intrinsicIds.has(source.id) || !source.currentStartDate || source.currentStartDate <= day.date));
        const selectionOptions = { fullTree: showAll, day: day.date };
        let daily = null;
        if (state.sharedTree || (state.dateOnly && state.dailyArrangement)) {
          if (!structureSelectors.has(state)) structureSelectors.set(state, createDailyStructureSelector(state, eligibleSources));
          daily = structureSelectors.get(state)(intrinsicIds, selectionOptions);
        } else if (state.dateOnly) {
          daily = dailyStructureSelection(state, eligibleSources, intrinsicIds, selectionOptions);
        }
        if (daily) {
          const selectedIds = new Set(daily.taskIds);
          const intrinsicCandidates = positions && showAll ? eligibleSources.map(source => source.id) : intrinsicIds;
          for (const id of intrinsicCandidates) if (!daily.excludedTaskIds.has(id)) selectedIds.add(id);
          dateEntries = [...selectedIds].map(id => sourcesById.get(id))
            .map((source) => ({ ...entryForDate(source, day.date),
              hidden: !daily.nodes.has(`t:${source.id}`), incomingEligible: intrinsicIds.has(source.id) })).sort(compareEntries);
        }
        if (daily) dateEntries.forEach((entry) => {
          if (entry.parentTaskId && !daily.nodes.has(`t:${entry.parentTaskId}`)) entry.parentTaskId = "";
        });
        // A complete week can include dates from the neighbouring month.
        // Those dates must display newly scheduled work in the current canvas too.
        const dayEntries = dateEntries.map((entry) => ({ ...entry, monthKey, categories: [], entries: [] }));
        const retainedInstances = [];
        const rootEntries = [];
        // Private occurrences have their own stable identity and hierarchy;
        // their content and workflow still come from the one shared task.
        const entriesById = new Map(dayEntries.map((entry) => [entry.id, entry]));
        const occurrenceEntries = [];
        const selectedTemplates = daily ? state.templates.filter((row) => !row.id || daily.nodes.has(`c:${row.id}`))
          .map((row) => row.parentTaskId && !daily.nodes.has(`t:${row.parentTaskId}`) ? { ...row, parentTaskId: "" } : row) : state.templates;
        const templates = !state.hasContentNodes ? selectedTemplates : selectedTemplates.flatMap((row) => {
          if (!row.contentTaskId) return [row];
          const source = sourcesById.get(row.contentTaskId);
          if (!source) return [];
          if (row.displayType !== "task") return [{ ...row, name: source.task.content || row.name }];
          const entry = entriesById.get(row.contentTaskId);
          if (!entry) return !state.sharedTree && row.labelBeforeStart && day.date < taskStartDate(source.task, normalizedToday)
            ? [{ ...row, displayType: "label", name: source.task.content || row.name }] : [];
          const occurrence = { ...entry, hidden: false, instanceId: `node:${row.id}`, timelineNodeId: row.id,
            legacyMemoNodeId: row.legacyMemoNodeId,
            originalOverride: row.isOriginal,
            categoryId: row.parentId, parentTaskId: row.parentTaskId, inDay: !row.parentId && !row.parentTaskId,
            sortOrder: row.sortOrder, categories: [], entries: [] };
          occurrenceEntries.push(occurrence);
          return [{ ...row, taskEntry: occurrence }];
        });
        let rootCategories = dayEntries.length || state.hasContentNodes || daily || (showAll && options.collectionMode)
          ? dayCategoryTree(templates, dayEntries, retainedInstances, { ...options,
            collectionMode: showAll ? options.collectionMode : "", today: normalizedToday, rootEntries }) : state.emptyCategories;
        const incomingEntries = (dailyIncoming?.get(day.date) || []).map((task, index) => ({
          id: String(task.id), task, instanceId: `${DAILY_INCOMING_ID}:${task.id}`,
          monthKey, effectiveDate: day.date, categoryId: DAILY_INCOMING_ID,
          categoryName: "待办提醒", incomingEntry: true, dailyIncomingEntry: true,
          workflowState: normalizeTaskWorkflowState(task, undefined, normalizedToday),
          sortOrder: index, categories: [], entries: [],
        }));
        if (dailyIncoming) rootCategories = [...rootCategories, {
          id: DAILY_INCOMING_ID, name: "待办提醒", dailyIncomingRoot: true,
          incomingGroup: true, children: [], entries: incomingEntries,
          taskCount: incomingEntries.length, sortOrder: Number.MAX_SAFE_INTEGER,
        }];
        const dayInstances = [...dayEntries, ...retainedInstances, ...occurrenceEntries, ...incomingEntries];
        taskInstances.push(...dayInstances);
        const visibleIds = new Set(occurrenceEntries.map((entry) => entry.id));
        const locationsByTaskId = new Map();
        const collectVisible = (node) => {
          const entry = node.task ? node : node.taskEntry;
          if (entry) {
            visibleIds.add(entry.id);
            if (!locationsByTaskId.has(entry.id)) locationsByTaskId.set(entry.id, new Set());
            locationsByTaskId.get(entry.id).add(entry.instanceId || entry.id);
          }
          for (const child of [...(node.children || node.categories || []), ...(node.entries || [])]) collectVisible(child);
        };
        if (dayEntries.length || incomingEntries.length) [...rootCategories, ...rootEntries].forEach(collectVisible);
        // Count the complete dated tree, before canvas folding or viewport
        // clipping. Hidden automatic placements, other dates and ordinary
        // tree locations must never inflate the personal-work corner badge.
        for (const entry of dayInstances) {
          entry.timelineLocationCount = locationsByTaskId.get(entry.id)?.size || 0;
          const identityIncoming = entry.identityIncomingEntry ?? entry.incomingEntry === true;
          entry.isOriginal = Boolean(options.currentUserId) && !identityIncoming
            && (String(entry.task.personalWorkOwnerId || "") === String(options.currentUserId)
              || isOwnUnifiedMemoTask(entry.task, options.currentUserId))
            && (!entry.task.createdByUserId || String(entry.task.createdByUserId) === String(options.currentUserId))
            && (typeof entry.originalOverride === "boolean" ? entry.originalOverride
              : daily && !entry.timelineNodeId ? !daily.primaryTaskIds.has(entry.id) && !entry.hidden
                : isOriginalTimelineTask(entry.task, options.currentUserId, entry.timelineNodeId, identityIncoming));
          entry.isReference = !entry.isOriginal;
        }
        const visibleEntries = dayEntries.filter((entry) => visibleIds.has(entry.id));
        return {
          ...day,
          categories: rootCategories,
          rootEntries,
          entries: dayEntries,
          tasks: dayEntries.map((entry) => entry.task),
          taskCount: visibleIds.size,
          visibleTaskIds: [...visibleIds],
          inMonth: day.date.slice(0, 7) === monthKey,
          current: day.date === normalizedToday,
          rolledForwardCount: visibleEntries.filter((entry) => entry.rolledForward).length,
        };
      });
      return {
        ...week,
        days,
        taskCount: new Set(days.flatMap((day) => day.visibleTaskIds)).size,
        rolledForwardCount: days.reduce((total, day) => total + day.rolledForwardCount, 0),
      };
    });
    return {
      key: monthKey,
      year: Number(monthKey.slice(0, 4)),
      month: Number(monthValue),
      label: `${Number(monthValue)}月`,
      weeks,
      visibleTaskIds: [...new Set(weeks.flatMap((week) => week.days.filter((day) => day.inMonth)
        .flatMap((day) => day.visibleTaskIds)))],
      taskCount: new Set(weeks.flatMap((week) => week.days.filter((day) => day.inMonth)
        .flatMap((day) => day.visibleTaskIds))).size,
    };
  });

  const yearsByValue = new Map();
  monthRows.forEach((month) => {
    if (!yearsByValue.has(month.year)) yearsByValue.set(month.year, []);
    yearsByValue.get(month.year).push(month);
  });
  const years = [...yearsByValue.entries()].map(([year, months]) => ({
    year,
    label: `${year}年`,
    months,
    taskCount: new Set(months.flatMap((month) => month.visibleTaskIds)).size,
  }));

  return {
    today: normalizedToday,
    currentWeek: taskTimelineWeekForDate(normalizedToday),
    categories,
    entries: options.dailyArrangements ? taskInstances.filter((entry) => entry.effectiveDate === normalizedToday && !entry.hidden) : entries,
    taskInstances,
    years,
    collectionCountsAvailable: options.collectionCountsAvailable !== false,
    taskCount: options.dailyArrangements ? new Set(taskInstances.filter((entry) => entry.effectiveDate === normalizedToday && !entry.hidden)
      .map((entry) => entry.id)).size : entries.length,
  };
}
