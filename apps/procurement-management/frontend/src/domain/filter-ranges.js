export function rangeValue(value, type = "date-range") {
  const keys = type === "number-range" ? ["min", "max"] : ["from", "to"];
  return Object.fromEntries(keys.map((key, index) => [key,
    (Array.isArray(value) ? value[index] : value?.[key]) ?? "",
  ]));
}

export function numericValue(value) {
  if (typeof value !== "number" && typeof value !== "string") return null;
  const text = String(value).trim();
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(text)) return null;
  const number = Number(text);
  return Number.isFinite(number) ? number : null;
}

export function dateValue(value) {
  if (typeof value !== "string") return "";
  const date = value.trim();
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/.exec(date);
  if (!match) return "";
  const [, year, month, day, hour, minute, second, zone] = match;
  const calendar = new Date(0);
  calendar.setFullYear(Number(year), Number(month) - 1, Number(day));
  if (calendar.getFullYear() !== Number(year) || calendar.getMonth() !== Number(month) - 1 || calendar.getDate() !== Number(day)
    || Number(hour || 0) > 23 || Number(minute || 0) > 59 || Number(second || 0) > 59) return "";
  // Date-only/local timestamps retain their calendar day. Zoned timestamps use the browser's display timezone.
  if (!zone) return `${year}-${month}-${day}`;
  const parsed = new Date(date.replace(" ", "T"));
  if (Number.isNaN(parsed.getTime())) return "";
  return `${parsed.getFullYear()}-${String(parsed.getMonth() + 1).padStart(2, "0")}-${String(parsed.getDate()).padStart(2, "0")}`;
}

export function rangeError(value, type) {
  const range = rangeValue(value, type);
  const keys = Object.keys(range);
  const parse = type === "number-range" ? numericValue : dateValue;
  const values = keys.map((key) => range[key] === "" ? null : parse(range[key]));
  if (values.some((value, index) => range[keys[index]] !== "" && (value === null || value === ""))) return type === "number-range" ? "请输入有效数值。" : "请选择有效日期。";
  if (values[0] !== null && values[1] !== null && values[0] > values[1]) return type === "number-range" ? "最小值不能大于最大值。" : "开始日期不能晚于结束日期。";
  return "";
}

export function matchesRange(actual, value, definition) {
  const type = definition.type;
  if (rangeError(value, type)) return false;
  const range = rangeValue(value, type);
  if (type === "number-range") {
    const number = numericValue(actual);
    return number !== null && (range.min === "" || number >= Number(range.min)) && (range.max === "" || number <= Number(range.max));
  }
  const fromBoundary = dateValue(range.from), toBoundary = dateValue(range.to);
  if (definition.overlap) {
    const from = dateValue(actual?.from), to = dateValue(actual?.to);
    if ((!from && !to) || (actual?.from && !from) || (actual?.to && !to) || (from && to && from > to)) return false;
    return (!fromBoundary || !to || to >= fromBoundary) && (!toBoundary || !from || from <= toBoundary);
  }
  const date = dateValue(actual);
  return Boolean(date) && (!fromBoundary || date >= fromBoundary) && (!toBoundary || date <= toBoundary);
}
