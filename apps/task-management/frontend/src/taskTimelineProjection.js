import {
  normalizeTaskWorkflowState,
  taskScheduleState,
  TASK_WORKFLOW_DISPLAY_STATES as TASK_WORKFLOW_STATES,
  taskWorkflowDisplayState,
} from "./taskWorkflow.js";

const DAY_IN_MILLISECONDS = 24 * 60 * 60 * 1000;
const DATE_ONLY_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;
const MONTH_PATTERN = /^(\d{4})-(\d{2})$/;

function padNumber(value) {
  return String(value).padStart(2, "0");
}

function epochToDateOnly(epoch) {
  const date = new Date(epoch);
  return [
    date.getUTCFullYear(),
    padNumber(date.getUTCMonth() + 1),
    padNumber(date.getUTCDate()),
  ].join("-");
}

function dateOnlyToEpoch(value) {
  const match = DATE_ONLY_PATTERN.exec(String(value ?? "").trim());
  if (!match) return null;

  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  const day = Number(match[3]);
  const epoch = Date.UTC(year, monthIndex, day);
  const date = new Date(epoch);

  if (
    date.getUTCFullYear() !== year
    || date.getUTCMonth() !== monthIndex
    || date.getUTCDate() !== day
  ) return null;

  return epoch;
}

function parseMonth(month) {
  const normalizedMonth = String(month ?? "").trim();
  const match = MONTH_PATTERN.exec(normalizedMonth);
  if (!match) throw new TypeError("month must use YYYY-MM format");

  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  if (monthIndex < 0 || monthIndex > 11) {
    throw new RangeError("month must be a valid calendar month");
  }

  return { month: normalizedMonth, year, monthIndex };
}

function mondayOffset(epoch) {
  return (new Date(epoch).getUTCDay() + 6) % 7;
}

function isoWeekForMonday(weekStartEpoch) {
  const thursdayEpoch = weekStartEpoch + (3 * DAY_IN_MILLISECONDS);
  const weekYear = new Date(thursdayEpoch).getUTCFullYear();
  const januaryFourth = Date.UTC(weekYear, 0, 4);
  const firstMonday = januaryFourth - (mondayOffset(januaryFourth) * DAY_IN_MILLISECONDS);

  return {
    weekYear,
    weekNumber: Math.floor((weekStartEpoch - firstMonday) / (7 * DAY_IN_MILLISECONDS)) + 1,
  };
}

export function taskTimelineWeekForDate(value) {
  const epoch = dateOnlyToEpoch(value);
  if (epoch === null) return null;
  const weekStartEpoch = epoch - (mondayOffset(epoch) * DAY_IN_MILLISECONDS);
  const { weekYear, weekNumber } = isoWeekForMonday(weekStartEpoch);
  const startDate = epochToDateOnly(weekStartEpoch);
  return {
    key: `${weekYear}-W${padNumber(weekNumber)}`,
    label: `第${weekNumber}周`,
    weekYear,
    weekNumber,
    startDate,
    endDate: epochToDateOnly(weekStartEpoch + (6 * DAY_IN_MILLISECONDS)),
  };
}

export function taskTimelineEstimatedCompletionDate(task) {
  const value = task?.estimatedCompletionDate
    ?? task?.estimated_completion_date
    // Read the former field only for workspaces returned during a rolling
    // backend deployment. New writes never use it.
    ?? task?.dueDate
    ?? task?.due_date;
  const epoch = dateOnlyToEpoch(value);
  return epoch === null ? "" : epochToDateOnly(epoch);
}

export function isTaskNotStarted(task, today) {
  const state = normalizeTaskWorkflowState(task, undefined, today);
  return state === "not_started" || (["unassigned", "pending_acceptance"].includes(state)
    && taskScheduleState(task, today) === "not_started");
}

export function completeWeeksForMonth(month) {
  const parsed = parseMonth(month);
  const firstDay = Date.UTC(parsed.year, parsed.monthIndex, 1);
  const lastDay = Date.UTC(parsed.year, parsed.monthIndex + 1, 0);
  const rangeStartEpoch = firstDay - (mondayOffset(firstDay) * DAY_IN_MILLISECONDS);
  const rangeEndEpoch = lastDay + ((6 - mondayOffset(lastDay)) * DAY_IN_MILLISECONDS);
  const weeks = [];

  for (
    let weekStartEpoch = rangeStartEpoch;
    weekStartEpoch <= rangeEndEpoch;
    weekStartEpoch += 7 * DAY_IN_MILLISECONDS
  ) {
    const { weekYear, weekNumber } = isoWeekForMonday(weekStartEpoch);
    const startDate = epochToDateOnly(weekStartEpoch);
    weeks.push({
      key: startDate,
      label: `第${weekNumber}周`,
      weekYear,
      weekNumber,
      startDate,
      endDate: epochToDateOnly(weekStartEpoch + (6 * DAY_IN_MILLISECONDS)),
      tasks: [],
    });
  }

  return {
    month: parsed.month,
    rangeStart: epochToDateOnly(rangeStartEpoch),
    rangeEnd: epochToDateOnly(rangeEndEpoch),
    weeks,
  };
}

function uniqueTaskEntries(tasks) {
  const seenIds = new Set();
  const seenObjectsWithoutId = new WeakSet();
  const entries = [];

  for (const [sourceIndex, task] of (Array.isArray(tasks) ? tasks : []).entries()) {
    if (!task || typeof task !== "object") continue;

    const taskId = String(task.id ?? task.taskId ?? task.task_id ?? "").trim();
    if (taskId) {
      if (seenIds.has(taskId)) continue;
      seenIds.add(taskId);
    } else {
      if (seenObjectsWithoutId.has(task)) continue;
      seenObjectsWithoutId.add(task);
    }

    const estimatedCompletionDate = taskTimelineEstimatedCompletionDate(task);
    entries.push({
      task,
      estimatedCompletionDate,
      completionEpoch: estimatedCompletionDate ? dateOnlyToEpoch(estimatedCompletionDate) : null,
      sourceIndex,
    });
  }

  return entries;
}

function byCompletionDateThenSource(left, right) {
  return (left.completionEpoch - right.completionEpoch) || (left.sourceIndex - right.sourceIndex);
}

function timelineStages(entries, today) {
  const entriesByState = new Map(TASK_WORKFLOW_STATES.map(({ value }) => [value, []]));

  for (const entry of entries) {
    entriesByState.get(taskWorkflowDisplayState(entry.task, today))?.push(entry.task);
  }

  return TASK_WORKFLOW_STATES.map(({ value, label }) => ({
    key: value,
    value,
    label,
    tasks: entriesByState.get(value),
  }));
}

function timelineLane(lane, entries, today) {
  return {
    ...lane,
    tasks: entries.map((entry) => entry.task),
    stages: timelineStages(entries, today),
  };
}

export function buildTaskTimelineProjection(tasks, month, today) {
  const calendar = completeWeeksForMonth(month);
  const entries = uniqueTaskEntries(tasks);
  const undatedNotStartedEntries = [];
  const datedNotStartedEntries = [];
  const unscheduledEntries = [];

  for (const entry of entries) {
    if (isTaskNotStarted(entry.task, today)) {
      if (entry.estimatedCompletionDate) datedNotStartedEntries.push(entry);
      else undatedNotStartedEntries.push(entry);
    } else if (!entry.estimatedCompletionDate) {
      unscheduledEntries.push(entry);
    }
  }

  datedNotStartedEntries.sort(byCompletionDateThenSource);

  const weekEntries = new Map(calendar.weeks.map((week) => [week.key, []]));
  const rangeStartEpoch = dateOnlyToEpoch(calendar.rangeStart);
  const rangeEndEpoch = dateOnlyToEpoch(calendar.rangeEnd);

  for (const entry of entries) {
    if (
      entry.completionEpoch === null
      || entry.completionEpoch < rangeStartEpoch
      || entry.completionEpoch > rangeEndEpoch
    ) continue;

    const weekStartEpoch = entry.completionEpoch - (mondayOffset(entry.completionEpoch) * DAY_IN_MILLISECONDS);
    weekEntries.get(epochToDateOnly(weekStartEpoch))?.push(entry);
  }

  const weeks = calendar.weeks.map((week) => ({
    ...week,
    tasks: weekEntries.get(week.key).sort(byCompletionDateThenSource).map((entry) => entry.task),
  }));
  const undatedEntries = entries.filter((entry) => entry.completionEpoch === null);
  const lanes = [
    timelineLane({
      key: "unscheduled",
      type: "unscheduled",
      label: "未排期",
      startDate: "",
      endDate: "",
    }, undatedEntries, today),
    ...calendar.weeks.map((week) => timelineLane({
      key: week.key,
      type: "week",
      label: week.label,
      weekYear: week.weekYear,
      weekNumber: week.weekNumber,
      startDate: week.startDate,
      endDate: week.endDate,
    }, weekEntries.get(week.key), today)),
  ];
  const undatedTasks = undatedNotStartedEntries.map((entry) => entry.task);
  const datedTasks = datedNotStartedEntries.map((entry) => entry.task);

  return {
    month: calendar.month,
    rangeStart: calendar.rangeStart,
    rangeEnd: calendar.rangeEnd,
    notStarted: {
      tasks: [...undatedTasks, ...datedTasks],
      undatedTasks,
      datedTasks,
    },
    unscheduledTasks: unscheduledEntries.map((entry) => entry.task),
    weeks,
    lanes,
  };
}
