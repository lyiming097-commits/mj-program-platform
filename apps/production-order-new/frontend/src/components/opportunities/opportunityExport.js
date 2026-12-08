import { apiFetchRaw } from "@/api";
import { endpoint } from "./opportunityDisplay";

function queryString(params) {
  return new URLSearchParams(Object.entries(params).filter(([, value]) => value !== "" && value != null)).toString();
}
async function download(path, params, name) {
  const response = await apiFetchRaw(`${endpoint}/${path}?${queryString(params)}`, { method: "GET" }, null, { timeoutMs: 60000 });
  const objectUrl = URL.createObjectURL(await response.blob());
  const anchor = document.createElement("a");
  anchor.href = objectUrl; anchor.download = name;
  document.body.appendChild(anchor); anchor.click(); anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}
export const exportOpportunities = params => download("export", { ...params, view: "list" }, "商机列表.xlsx");
