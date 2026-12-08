export function presentNumber(value, divisor = 1) {
  if (!["string", "number"].includes(typeof value) || String(value).trim() === "") return "";
  const number = Number(value);
  return Number.isFinite(number) ? new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 }).format(number / divisor) : "";
}

export function projectDate(value) {
  if (!value) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value.replaceAll("-", ".");
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(date).replaceAll("-", ".") : "";
}

export function personnelNames(selection) {
  if (!selection || typeof selection !== "object") return "";
  const members = Array.isArray(selection.members) ? selection.members : [selection];
  return [...new Set(members.filter(person => person.userId).map(person => person.name || person.userId))].join("、");
}

export function nodeState(node) {
  if (node?.enabled === false) return "未启用";
  return node?.statusLabel || ({ pending: "未开始", active: "进行中", completed: "已完成", skipped: "已跳过" })[node?.status] || "";
}

export const projectStageLabels = ["方案渗透", "方案深化", "投标报价", "中标合同", "深化设计", "生产备货", "进场施工", "验收交付", "质保运维", "项目结项"];
export const designConfirmationLabels = ["空间规划与方案确认", "效果图与设计方案交付", "施工图（含智能化）交付", "中标回款或施工配合完成"];
export const presalesAccrualLabels = ["需求调研", "方案制作", "招投标配合"];
