function calendarDay(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return null;
  const time = Date.parse(`${value}T00:00:00Z`);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value ? time / 86400000 : null;
}

export function expenseRangeDays(start, end) {
  const first = calendarDay(start), last = calendarDay(end);
  return first !== null && last !== null && last >= first ? last - first + 1 : null;
}

export function expenseRangeError(start, end, required = false) {
  if (required && !start) return "请选择费用开始日期。";
  if (required && !end) return "请选择费用结束日期。";
  if (start && calendarDay(start) === null) return "费用开始日期无效。";
  if (end && calendarDay(end) === null) return "费用结束日期无效。";
  if (start && end && end < start) return "费用结束日期不能早于开始日期。";
  return "";
}
