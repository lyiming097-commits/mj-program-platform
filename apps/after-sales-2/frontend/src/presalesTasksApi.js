import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost } from "@/api";

const ROOT = "/api/after-sales-2/presales/tasks";
export const taskApi = {
  list: params => apiGet(ROOT, params),
  board: params => apiGet(ROOT + "/board", params),
  options: params => apiGet(ROOT + "/options", params),
  workload: params => apiGet("/api/after-sales-2/presales/workload", params),
  statistics: params => apiGet(ROOT + "/statistics", params),
  detail: id => apiGet(ROOT + "/" + encodeURIComponent(id)),
  create: body => apiPost(ROOT, body),
  update: (id, body) => apiPatch(ROOT + "/" + encodeURIComponent(id), body),
  remove: (id, revision) => apiDelete(ROOT + "/" + encodeURIComponent(id), { body: { expectedRevision: revision } }),
  transition: (id, body) => apiPost(ROOT + "/" + encodeURIComponent(id) + "/transition", body),
  remind: (id, body) => apiPost(ROOT + "/" + encodeURIComponent(id) + "/reminder", body),
  log: (id, body) => apiPost(ROOT + "/" + encodeURIComponent(id) + "/work-logs", body),
  voidLog: (id, logId, revision) => apiDelete(ROOT + "/" + encodeURIComponent(id) + "/work-logs/" + encodeURIComponent(logId), { body: { expectedRevision: revision } }),
  removeAttachment: id => apiDelete("/api/after-sales-2/attachments/" + encodeURIComponent(id)),
  employees: () => apiGet("/api/after-sales-2/employees/directory"),
  export: params => apiFetchRaw(ROOT + "/export", {}, params),
};

export const TASK_GROUPS = [
  ["week", "按周"], ["assignee", "按任务负责人"], ["solution", "按方案负责人"], ["sales", "按业务员"],
  ["project", "按项目"], ["nature", "按项目性质"], ["category", "按任务分类"],
  ["priority", "按优先级"], ["urgency", "按紧急程度"], ["status", "按任务进度"],
].map(([value, label]) => ({ value, label }));
export const TASK_PERIODS = [
  { value: "four_weeks", label: "月度四周（1–7 / 8–14 / 15–21 / 22–月末）" },
  { value: "month", label: "按月" }, { value: "quarter", label: "按季度" }, { value: "year", label: "按年度" },
];
export const choices = rows => (Array.isArray(rows) ? rows : []).map(([value, label]) => ({ value, label }));
export function taskError(error) {
  if (Number(error?.status) === 404) return "任务服务尚未就绪，暂时无法读取任务。请稍后重试。";
  return error?.message || "任务读取失败，请重试。";
}
export function shanghaiDate() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date());
}

export const TASK_PRIORITIES = [["critical","重要且紧急"],["urgent","紧急"],["normal","一般"],["low","低"]];

// Desktop presales display contract; legacy raw values remain untouched.
export const TASK_URGENCY_LEVELS = [["一般", "一般"], ["紧急", "紧急"], ["非常紧急", "非常紧急"]];
export const taskUrgencyLevel = row => row?.urgencyLevel || ({critical:"非常紧急",urgent:"紧急",normal:"一般",low:"一般"})[row?.priority] || "一般";
export const taskUrgencyRank = row => ({"非常紧急":0,"紧急":1,"一般":2})[taskUrgencyLevel(row)] ?? 2;
export const supportsTaskUrgency = (options, action="filter") => (options?.[action==="write"?"writableFields":action==="read"?"supportedFields":"supportedFilters"] || []).includes("urgencyLevel");
export const allowsTaskSelfReview = (options, userId) => typeof userId === "string" && Boolean(userId)
  && Array.isArray(options?.selfReviewUserIds) && options.selfReviewUserIds.includes(userId);

// Shanghai calendar dates, with no automatic writes to stored urgency.
export function taskUrgencySuggestion(endDate, now=new Date()) {
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(now);
  const remaining=endDate ? Math.round((Date.parse(endDate+'T00:00:00Z')-Date.parse(today+'T00:00:00Z'))/86400000) : null;
  const days=Number.isFinite(remaining)?remaining:null;
  return {level:days===null?null:days<=0?'非常紧急':days===1?'紧急':'一般',remainingDays:days,
    reason:days===null?'未设计划截止日期，请手动选择':`按上海自然日，计划截止 ${endDate}，剩余 ${days} 天`};
}
