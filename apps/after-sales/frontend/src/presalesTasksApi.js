import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost } from "@/api";

const ROOT = "/api/after-sales/presales/tasks";
export const taskApi = {
  list: params => apiGet(ROOT, params),
  options: params => apiGet(ROOT + "/options", params),
  workload: params => apiGet("/api/after-sales/presales/workload", params),
  statistics: params => apiGet(ROOT + "/statistics", params),
  detail: id => apiGet(ROOT + "/" + encodeURIComponent(id)),
  create: body => apiPost(ROOT, body),
  update: (id, body) => apiPatch(ROOT + "/" + encodeURIComponent(id), body),
  remove: (id, revision) => apiDelete(ROOT + "/" + encodeURIComponent(id), { body: { expectedRevision: revision } }),
  transition: (id, body) => apiPost(ROOT + "/" + encodeURIComponent(id) + "/transition", body),
  remind: (id, body) => apiPost(ROOT + "/" + encodeURIComponent(id) + "/reminder", body),
  log: (id, body) => apiPost(ROOT + "/" + encodeURIComponent(id) + "/work-logs", body),
  voidLog: (id, logId, revision) => apiDelete(ROOT + "/" + encodeURIComponent(id) + "/work-logs/" + encodeURIComponent(logId), { body: { expectedRevision: revision } }),
  removeAttachment: id => apiDelete("/api/after-sales/attachments/" + encodeURIComponent(id)),
  employees: () => apiGet("/api/after-sales/employees/directory"),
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
