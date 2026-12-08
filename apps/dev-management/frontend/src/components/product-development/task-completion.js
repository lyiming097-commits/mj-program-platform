export const TASK_COMPLETED_STATUSES = Object.freeze(["完成", "提前完成", "延期完成"]);

export function isTaskCompleted(task, workflow = {}) {
  const status = typeof task === "string" ? task : task?.status;
  return (workflow.completedStatuses || TASK_COMPLETED_STATUSES).includes(status)
    || status === (workflow.completedStatus || "完成");
}

export function taskStatusLabel(status) {
  return status === "完成" ? "已完成" : status;
}

const beijingDateFormatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
});

export function taskCalendarDate(value) {
  if (!value) return "";
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const parsed = new Date(`${value}T00:00:00Z`);
    return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value ? value : "";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "";
  const parts = Object.fromEntries(beijingDateFormatter.formatToParts(parsed).map(({ type, value: part }) => [type, part]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function taskGroupingDate(task, workflow) {
  return (isTaskCompleted(task, workflow) && taskCalendarDate(task.completedAt)) || taskCalendarDate(task.due);
}

export function taskTimeBucket(task, workflow, now = new Date()) {
  const value = taskGroupingDate(task, workflow);
  if (!value) return "后期";
  const today = new Date(`${taskCalendarDate(now)}T00:00:00Z`);
  const date = new Date(`${value}T00:00:00Z`);
  const weekStart = today.getTime() - ((today.getUTCDay() || 7) - 1) * 86400000;
  if (date.getTime() < weekStart) return "早期";
  if (date.getTime() < weekStart + 7 * 86400000) return "本周";
  if (date.getUTCFullYear() === today.getUTCFullYear() && date.getUTCMonth() === today.getUTCMonth()) return "本月";
  const nextMonth = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth() + 1, 1));
  if (date.getUTCFullYear() === nextMonth.getUTCFullYear() && date.getUTCMonth() === nextMonth.getUTCMonth()) return "次月";
  return "后期";
}

export function isCompletedTaskOlderThanDays(task, days, workflow, now = new Date()) {
  if (!isTaskCompleted(task, workflow)) return false;
  const date = taskGroupingDate(task, workflow);
  if (!date) return false;
  return (Date.parse(`${taskCalendarDate(now)}T00:00:00Z`) - Date.parse(`${date}T00:00:00Z`)) / 86400000 > days;
}
