export function projectTemplateDueDate(start, template) {
  if (!template?.id || template.isActive === false || !Array.isArray(template.stages) || !template.stages.length) return "";
  if (typeof start !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(start) || start.startsWith("0000")) return "";
  const date = new Date(`${start}T00:00:00Z`);
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== start) return "";

  let days = 0;
  for (const stage of template.stages) {
    const value = stage?.dueDays ?? stage?.estimatedDays;
    if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) return "";
    days += value;
    if (!Number.isSafeInteger(days)) return "";
  }
  if (!days) return "";

  // Match the server's working_date_after: exclude the start and skip Sundays.
  date.setUTCDate(date.getUTCDate() + 1);
  if (date.getUTCDay() === 0) date.setUTCDate(date.getUTCDate() + 1);
  const offset = days - 1;
  const weekday = (date.getUTCDay() + 6) % 7;
  date.setUTCDate(date.getUTCDate() + offset + Math.floor((weekday + offset) / 6));
  if (!Number.isFinite(date.getTime()) || date.getUTCFullYear() > 9999) return "";
  return date.toISOString().slice(0, 10);
}
