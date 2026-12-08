const PERIOD_PATTERN = /^(\d{4})-(0[1-9]|1[0-2])$/;
const DEVELOPMENT_MONTH_PATTERN = /^(\d{1,2})月$/;
export const UNPLANNED_DEVELOPMENT_PERIOD = "__unplanned__";

export function isUnplannedDevelopmentPeriod(period) {
  return period == null || period === "" || period === UNPLANNED_DEVELOPMENT_PERIOD;
}

export function developmentPeriodPayload(period) {
  if (isUnplannedDevelopmentPeriod(period)) return { devYear: null, devMonth: null };
  const parts = developmentPeriodParts(period);
  if (!parts) throw new TypeError("Invalid requirement development period");
  return { devYear: parts.devYear, devMonth: parts.devMonth };
}

export function developmentPeriodFromParts(devYear, devMonth) {
  const year = Number(devYear);
  const monthMatch = String(devMonth || "").trim().match(DEVELOPMENT_MONTH_PATTERN);
  const month = Number(monthMatch?.[1]);
  if (!Number.isInteger(year) || year < 2000 || year > 9999 || month < 1 || month > 12) return "";
  return `${year}-${String(month).padStart(2, "0")}`;
}

export function developmentPeriodParts(period) {
  const match = String(period || "").trim().match(PERIOD_PATTERN);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  return { year, month, devYear: year, devMonth: `${month}月` };
}

export function formatDevelopmentPeriod(period) {
  if (isUnplannedDevelopmentPeriod(period)) return "待规划";
  const parts = developmentPeriodParts(period);
  return parts ? `${parts.year}年${String(parts.month).padStart(2, "0")}月` : "";
}

export function currentDevelopmentPeriod(now = new Date(), timeZone = "Asia/Shanghai") {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
  }).formatToParts(now);
  const year = parts.find((part) => part.type === "year")?.value;
  const month = parts.find((part) => part.type === "month")?.value;
  return `${year}-${month}`;
}

export function addDevelopmentMonths(period, offset) {
  const parts = developmentPeriodParts(period);
  if (!parts || !Number.isInteger(offset)) return "";
  const absoluteMonth = parts.year * 12 + parts.month - 1 + offset;
  const year = Math.floor(absoluteMonth / 12);
  const month = (absoluteMonth % 12) + 1;
  return `${year}-${String(month).padStart(2, "0")}`;
}

export function buildDevelopmentPeriodOptions(currentPeriod, count = 12) {
  if (!developmentPeriodParts(currentPeriod)) return [];
  return Array.from({ length: count }, (_, index) => {
    const value = addDevelopmentMonths(currentPeriod, index);
    return { value, label: formatDevelopmentPeriod(value) };
  });
}

export function isSelectableDevelopmentPeriod(period, currentPeriod) {
  return buildDevelopmentPeriodOptions(currentPeriod).some((option) => option.value === period);
}

export function buildRequirementDevelopmentPeriodOptions(currentPeriod) {
  return [
    { value: UNPLANNED_DEVELOPMENT_PERIOD, label: "待规划" },
    ...buildDevelopmentPeriodOptions(currentPeriod),
  ];
}

export function isSelectableRequirementDevelopmentPeriod(period, currentPeriod) {
  return isUnplannedDevelopmentPeriod(period) || isSelectableDevelopmentPeriod(period, currentPeriod);
}

export function buildRequirementMonthGroups(
  requirements,
  { currentPeriod, isTerminal = () => false } = {},
) {
  const fixedPeriods = buildDevelopmentPeriodOptions(currentPeriod).map((option) => option.value);
  const fixedPeriodSet = new Set(fixedPeriods);
  const historicalPeriods = [...new Set((requirements || [])
    .filter((item) => (
      developmentPeriodParts(item?.targetMonth)
      && item.targetMonth < currentPeriod
      && !isTerminal(item)
    ))
    .map((item) => item.targetMonth))]
    .sort();

  return [{
    key: UNPLANNED_DEVELOPMENT_PERIOD,
    label: "待规划",
    unplanned: true,
    historical: false,
    items: (requirements || []).filter((item) => isUnplannedDevelopmentPeriod(item?.targetMonth)),
  }, ...[...historicalPeriods, ...fixedPeriods].map((period) => {
    const historical = !fixedPeriodSet.has(period);
    return {
      key: period,
      label: formatDevelopmentPeriod(period),
      historical,
      items: (requirements || []).filter((item) => (
        item.targetMonth === period && (!historical || !isTerminal(item))
      )),
    };
  })];
}

export function buildScheduleDevelopmentPeriodOptions(requirements) {
  const periods = [...new Set((requirements || [])
    .map((item) => item?.targetMonth)
    .filter((period) => developmentPeriodParts(period)))]
    .sort();
  return [
    { value: "全部月份", label: "全部月份" },
    ...((requirements || []).some((item) => isUnplannedDevelopmentPeriod(item?.targetMonth))
      ? [{ value: UNPLANNED_DEVELOPMENT_PERIOD, label: "待规划" }]
      : []),
    ...periods.map((value) => ({ value, label: formatDevelopmentPeriod(value) })),
  ];
}
