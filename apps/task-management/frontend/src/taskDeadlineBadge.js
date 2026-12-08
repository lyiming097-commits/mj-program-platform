import { taskWorkflowTodayDateOnly } from "./taskWorkflow.js";

const DAY_IN_MILLISECONDS = 24 * 60 * 60 * 1000;
const DEADLINE_BADGE_MAX_DAYS = 999;

function calendarDayNumber(value) {
  const match = String(value ?? "").trim().match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})/);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1) return null;
  // Date.UTC treats 00–99 as 1900–1999; calendar dates use their literal year.
  const parsed = new Date(0);
  parsed.setUTCFullYear(year, month - 1, day);
  if (
    parsed.getUTCFullYear() !== year
    || parsed.getUTCMonth() !== month - 1
    || parsed.getUTCDate() !== day
  ) return null;
  return Math.floor(parsed.getTime() / DAY_IN_MILLISECONDS);
}

export function taskDeadlineBadge(date, state, now = new Date()) {
  if (["completed", "terminated"].includes(state)) return null;
  const completionDay = calendarDayNumber(date);
  if (completionDay === null) return null;
  const today = calendarDayNumber(typeof now === "string" ? now : taskWorkflowTodayDateOnly(now));
  if (today === null) return null;
  const daysUntilDue = completionDay - today;
  if (daysUntilDue > 3) {
    return {
      label: `-${Math.min(daysUntilDue, DEADLINE_BADGE_MAX_DAYS)}`,
      tone: "upcoming",
      description: daysUntilDue > DEADLINE_BADGE_MAX_DAYS
        ? `距离要求完成日期还有 ${daysUntilDue} 天，气泡按下限显示 -${DEADLINE_BADGE_MAX_DAYS}`
        : `距离要求完成日期还有 ${daysUntilDue} 天`,
    };
  }
  if (daysUntilDue >= 0 && daysUntilDue <= 3) {
    return {
      label: daysUntilDue === 0 ? "0" : `-${daysUntilDue}`,
      tone: "warning",
      description: daysUntilDue === 0 ? "今天到期" : `距离要求完成日期还有 ${daysUntilDue} 天`,
    };
  }
  if (daysUntilDue < 0) {
    const overdueDays = Math.abs(daysUntilDue);
    return {
      label: `+${Math.min(overdueDays, DEADLINE_BADGE_MAX_DAYS)}`,
      tone: "overdue",
      description: overdueDays > DEADLINE_BADGE_MAX_DAYS
        ? `已逾期 ${overdueDays} 天，气泡按上限显示 +${DEADLINE_BADGE_MAX_DAYS}`
        : `已逾期 ${overdueDays} 天`,
    };
  }
  return null;
}
