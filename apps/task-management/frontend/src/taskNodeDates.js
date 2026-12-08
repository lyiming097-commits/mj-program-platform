import { formatDateOnly } from "./taskApi.js";
import { normalizeTaskWorkflowState, taskWorkflowTodayDateOnly } from "./taskWorkflow.js";

function dateLabel(formatted, today, placeholder = "") {
  const [year, month, day] = formatted.split("/");
  return !year || !month || !day ? placeholder
    : year === today.slice(0, 4) ? `${month}-${day}` : `${year.slice(-2)}-${month}-${day}`;
}

function actualDateOnly(value) {
  const raw = String(value ?? "").trim();
  const match = raw.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?=$|[T ])/);
  if (!match) return "";
  const date = `${match[1]}-${match[2].padStart(2, "0")}-${match[3].padStart(2, "0")}`;
  const calendarDate = new Date(`${date}T00:00:00Z`);
  if (!Number.isFinite(calendarDate.getTime()) || calendarDate.toISOString().slice(0, 10) !== date) return "";
  if (raw === match[0]) return date;
  // Completion timestamps represent instants, so use the same Shanghai
  // business day as the workflow rather than the UTC date prefix.
  const timestamp = new Date(raw);
  return Number.isFinite(timestamp.getTime()) ? taskWorkflowTodayDateOnly(timestamp) : "";
}

export function taskNodeActualCompletionDate(task = {}, today = taskWorkflowTodayDateOnly()) {
  if (normalizeTaskWorkflowState(task, undefined, today) !== "completed") return null;
  const date = [task.timelineEndDate, task.timeline_end_date, task.actualCompletionDate,
    task.actual_completion_date, task.completedAt, task.completed_at, task.endedAt, task.ended_at]
    .map(actualDateOnly).find(Boolean);
  if (!date) return null;
  return { date, label: dateLabel(formatDateOnly(date, ""), today), title: `实际完成日期：${date}` };
}

export function taskNodeDateFields(task, today) {
  return [
    { key: "startDate", inputKey: "start-date", name: "开始日期", placeholder: "??-??", date: task.startDate || task.start_date },
    { key: "estimatedCompletionDate", inputKey: "estimated-completion-date", name: "要求完成日期", placeholder: "??-??",
      editable: task.canEditRequiredCompletionDate !== false,
      date: task.estimatedCompletionDate || task.estimated_completion_date },
  ].map(field => {
    const formatted = formatDateOnly(field.date, "");
    return { ...field, value: formatted.replaceAll("/", "-"), label: dateLabel(formatted, today, field.placeholder) };
  });
}
