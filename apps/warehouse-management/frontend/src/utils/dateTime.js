// Presentation only. Keep API values intact for filters, sorting and revisions.
const MISSING = "—";
const formatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Shanghai", calendar: "gregory", numberingSystem: "latn",
  year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});

function parse(value) {
  if (typeof value !== "string") return null;
  const match = value.trim().match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-]\d{2}:?\d{2})?)?$/);
  if (!match) return null;
  const [, year, month, day, hour, minute, second, fraction, zone] = match;
  const date = new Date(0);
  date.setUTCFullYear(Number(year), Number(month) - 1, Number(day));
  date.setUTCHours(Number(hour || 0), Number(minute || 0), Number(second || 0), Number((fraction || "").padEnd(3, "0").slice(0, 3)));
  // Date constructors normalize impossible dates; reject them before conversion.
  if (!Number(year) || date.getUTCFullYear() !== Number(year) || date.getUTCMonth() !== Number(month) - 1
    || date.getUTCDate() !== Number(day) || Number(hour || 0) > 23
    || Number(minute || 0) > 59 || Number(second || 0) > 59) return null;
  if (hour === undefined) return { date: `${year}-${month}-${day}` };
  // Legacy text already expresses a Beijing wall clock, never the host clock.
  if (!zone) return { date: `${year}-${month}-${day}`, time: `${hour}:${minute}:${second || "00"}` };
  let offset = 0;
  if (zone !== "Z") {
    const digits = zone.slice(1).replace(":", "");
    const hours = Number(digits.slice(0, 2)), minutes = Number(digits.slice(2));
    if (hours > 23 || minutes > 59) return null;
    offset = (zone[0] === "+" ? 1 : -1) * (hours * 60 + minutes);
  }
  const parts = Object.fromEntries(formatter.formatToParts(new Date(date.getTime() - offset * 60000))
    .map(part => [part.type, part.value]));
  return { date: `${parts.year.padStart(4, "0")}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}:${parts.second}` };
}

/** Business date, or the Beijing calendar date of an instant. */
export function formatDate(value) {
  return parse(value)?.date || MISSING;
}

/** List precision. Date-only values never gain a fabricated midnight. */
export function formatDateTime(value) {
  const parsed = parse(value);
  return parsed ? parsed.date + (parsed.time ? ` ${parsed.time.slice(0, 5)}` : "") : MISSING;
}

/** Operation/audit precision; also used by list hover text. */
export function formatDateTimeSeconds(value) {
  const parsed = parse(value);
  return parsed ? parsed.date + (parsed.time ? ` ${parsed.time}` : "") : MISSING;
}
