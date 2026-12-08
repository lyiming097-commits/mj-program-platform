const DAY_MS = 86400000;
export const CALENDAR_DAY_COUNT = 42;
export const CALENDAR_WEEKDAYS = ["一", "二", "三", "四", "五", "六", "日"];

export function calendarDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return "";
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.valueOf()) && parsed.toISOString().slice(0, 10) === value ? value : "";
}

export function shiftCalendarDate(date, days) {
  return new Date(new Date(`${date}T00:00:00Z`).valueOf() + days * DAY_MS).toISOString().slice(0, 10);
}

export function calendarWeekStart(date) {
  const weekday = new Date(`${date}T00:00:00Z`).getUTCDay();
  return shiftCalendarDate(date, -((weekday + 6) % 7));
}

export function calendarMonthStart(month) {
  return calendarWeekStart(`${month}-01`);
}

export function calendarDays(start) {
  return Array.from({ length: CALENDAR_DAY_COUNT }, (_, index) => shiftCalendarDate(start, index));
}

// The dominant visible month names the calendar. Equal counts keep the earlier
// month, so the result does not depend on scroll direction or selection.
export function calendarHeadingMonth(start) {
  const counts = new Map();
  for (const date of calendarDays(start)) {
    const month = date.slice(0, 7);
    counts.set(month, (counts.get(month) || 0) + 1);
  }
  let heading = "";
  let largestCount = 0;
  for (const [month, count] of counts) {
    if (count > largestCount) {
      heading = month;
      largestCount = count;
    }
  }
  return heading;
}

export function calendarContains(start, date) {
  return Boolean(start && date && date >= start && date <= shiftCalendarDate(start, CALENDAR_DAY_COUNT - 1));
}
