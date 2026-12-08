import { personalTaskMembership, taskResponsibleId } from "./taskPersonalTaskMembership.js";

export const DAILY_INCOMING_ID = "daily-incoming";
export const DAILY_INCOMING_SUBTITLE = "仅今天分配/轮询提醒";
const businessDate = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
});

export function dailyIncomingDate(task) {
  // Older APIs have no assignment timestamp. Creation is the only reliable
  // fallback; updatedAt also changes on ordinary edits and must never be used.
  const value = task?.assigneeAssignedAt || task?.createdAt;
  if (!value) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "";
  const parts = Object.fromEntries(businessDate.formatToParts(date).map((part) => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function dailyIncomingByDate(tasks, owner, today) {
  const dates = new Map(), seen = new Set();
  for (const task of tasks || []) {
    if (!personalTaskMembership(task, "master", owner) || taskResponsibleId(task) !== String(owner)) continue;
    const id = String(task.id || ""), date = dailyIncomingDate(task);
    if (!id || seen.has(id) || !date || date > today) continue;
    seen.add(id);
    if (!dates.has(date)) dates.set(date, []);
    dates.get(date).push(task);
  }
  return dates;
}

export function pinDailyIncomingLast(node) {
  if (!node?.children?.length) return;
  node.children = [...node.children.filter((child) => !child.timelineDailyInbox),
    ...node.children.filter((child) => child.timelineDailyInbox)];
  node.children.forEach(pinDailyIncomingLast);
}
