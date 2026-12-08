export const STATISTICS_PATH = "/dev-management/statistics/";
export const STATISTICS_PAGE_SIZE = 20;
export const STATISTICS_MULTI_KEYS = ["submitterId", "handlerId", "reviewResult", "currentStage"];
const DATE_KEYS = ["submittedFrom", "submittedTo", "handledFrom", "handledTo"];
const FILTER_KEYS = [...STATISTICS_MULTI_KEYS, ...DATE_KEYS];
export const STATISTICS_REVIEW_RESULTS = ["待审核", "通过", "驳回"];
export const STATISTICS_STAGES = ["待审核", "未排期", "待讨论", "排期中", "开发中", "暂停", "已完成", "已驳回"];
const values = value => [...new Set((Array.isArray(value) ? value : value ? [value] : []).filter(Boolean))];
export const emptyStatisticsFilters = () => ({ ...Object.fromEntries(STATISTICS_MULTI_KEYS.map(key => [key, []])), ...Object.fromEntries(DATE_KEYS.map(key => [key, ""])), page: 1 });

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().slice(0, 10) === value && value >= "0001-01-01" && value < "9999-12-31";
}

export function statisticsFilterError(filters) {
  for (const [key, label] of [["submitterId", "提交人"], ["handlerId", "处理人"]]) {
    if (values(filters[key]).some(value => String(value).length > 64)) return `${label}参数无效，请重新选择`;
  }
  if (values(filters.reviewResult).some(value => !STATISTICS_REVIEW_RESULTS.includes(value))) return "审核结果参数无效，请重新选择";
  if (values(filters.currentStage).some(value => !STATISTICS_STAGES.includes(value))) return "当前需求阶段参数无效，请重新选择";
  for (const [prefix, label] of [["submitted", "提交"], ["handled", "处理"]]) {
    const start = filters[`${prefix}From`], end = filters[`${prefix}To`];
    if ([start, end].some(value => value && !validDate(value))) return `${label}日期无效，请重新选择`;
    if (start && end && start > end) return `${label}开始日期不能晚于结束日期`;
  }
  return "";
}

export function parseStatisticsLocation(location) {
  const url = new URL(location, "http://localhost");
  const filters = { ...Object.fromEntries(STATISTICS_MULTI_KEYS.map(key => [key, values(url.searchParams.getAll(key))])),
    ...Object.fromEntries(DATE_KEYS.map(key => [key, url.searchParams.get(key) || ""])) };
  const rawPage = url.searchParams.get("page");
  const page = /^\d+$/.test(rawPage || "") && Number.isSafeInteger(Number(rawPage)) && Number(rawPage) > 0 ? Number(rawPage) : 1;
  const legacyReviewResult = filters.reviewResult.includes("历史未记录");
  if (legacyReviewResult) filters.reviewResult = filters.reviewResult.filter(value => value !== "历史未记录");
  return { ...filters, page: legacyReviewResult ? 1 : page };
}

export function statisticsLocation(location, filters) {
  const url = new URL(location, "http://localhost");
  url.pathname = STATISTICS_PATH;
  for (const key of FILTER_KEYS) {
    url.searchParams.delete(key);
    if (STATISTICS_MULTI_KEYS.includes(key)) values(filters[key]).forEach(value => url.searchParams.append(key, value));
    else if (filters[key]) url.searchParams.set(key, filters[key]);
  }
  if (filters.page > 1) url.searchParams.set("page", String(filters.page));
  else url.searchParams.delete("page");
  return `${url.pathname}${url.search}${url.hash}`;
}

export function statisticsQuery(filters) {
  return { ...Object.fromEntries(FILTER_KEYS.filter(key => STATISTICS_MULTI_KEYS.includes(key) ? values(filters[key]).length : filters[key])
    .map(key => [key, STATISTICS_MULTI_KEYS.includes(key) ? values(filters[key]) : filters[key]])), page: filters.page, pageSize: STATISTICS_PAGE_SIZE };
}

const timeFormatter = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
});
export function formatStatisticsTime(value, fallback = "历史未记录") {
  if (!value) return fallback;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return fallback;
  return timeFormatter.format(date).replaceAll("/", "-");
}

export function statisticsSubmitterOptions(submitters, employees = [], identity = "submitter") {
  submitters = submitters.map(item => ({ submitterId: item[`${identity}Id`], submitterName: item[`${identity}Name`] }));
  const directory = new Map(employees.map(employee => [String(employee.userId), employee]));
  const duplicateNames = new Map();
  submitters.forEach(item => duplicateNames.set(item.submitterName, (duplicateNames.get(item.submitterName) || 0) + 1));
  return submitters.map(item => {
    const employee = directory.get(String(item.submitterId));
    return {
      value: String(item.submitterId),
      label: duplicateNames.get(item.submitterName) > 1 ? `${item.submitterName}（${item.submitterId}）` : item.submitterName,
      name: item.submitterName,
      pinyin: employee?.pinyin || "", pinyinInitials: employee?.pinyinInitials || "",
      keywords: [employee?.pinyin, employee?.pinyinInitials, item.submitterId].filter(Boolean).join(" "),
    };
  });
}

export function contentSummary(content) {
  if (!content) return "历史未记录";
  return [content.title, content.description, content.expectedOutcome].filter(Boolean).join("；") || "未填写内容";
}

export function statisticsExportFilename(disposition = "") {
  const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  try {
    const filename = encoded ? decodeURIComponent(encoded) : disposition.match(/filename="?([^";]+)"?/i)?.[1];
    if (/^商城提议明细_\d{8}_\d{6}\.xlsx$/.test(filename || "")) return filename;
  } catch { /* Use a safe, readable filename for an unexpected header. */ }
  return "商城提议明细.xlsx";
}
