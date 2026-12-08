export function formatLocalDate(date) {
  if (!(date instanceof Date) || Number.isNaN(date.getTime())) return "";
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

export function parseLocalDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ""));
  if (!match) return null;
  const date = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return formatLocalDate(date) === value ? date : null;
}

export function monthStart(value = new Date()) {
  const date = value instanceof Date ? value : parseLocalDate(value);
  const valid = date && !Number.isNaN(date.getTime()) ? date : new Date();
  return new Date(valid.getFullYear(), valid.getMonth(), 1);
}

export function addMonths(value, amount) {
  const date = monthStart(value);
  return new Date(date.getFullYear(), date.getMonth() + amount, 1);
}

export function calendarDays(value) {
  const month = monthStart(value);
  const first = new Date(month.getFullYear(), month.getMonth(), 1 - month.getDay());
  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(first.getFullYear(), first.getMonth(), first.getDate() + index);
    return {
      date,
      iso: formatLocalDate(date),
      day: date.getDate(),
      currentMonth: date.getMonth() === month.getMonth() && date.getFullYear() === month.getFullYear(),
    };
  });
}

export function orderedRange(first, second) {
  if (!first || !second) return [first || "", second || ""];
  return first <= second ? [first, second] : [second, first];
}

export function monthLabel(value) {
  const date = monthStart(value);
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月`;
}
