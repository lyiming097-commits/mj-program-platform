export const endpoint = "/api/production-order-new/crm-parity/opportunities";
export const stages = [
  ["在跟线索", "border-blue-100 bg-[#f4f7fa] text-blue-600"],
  ["确认商机", "border-amber-100 bg-[#fcf8f3] text-amber-600"],
  ["方案渗透", "border-orange-100 bg-[#fcf6f0] text-orange-500"],
  ["标前准备", "border-yellow-100 bg-[#fdf9f3] text-yellow-600"],
  ["挂网投标", "border-lime-100 bg-[#f7fbef] text-lime-700"],
  ["中标待签", "border-emerald-100 bg-[#f2fbf5] text-emerald-600"],
  ["待审合同", "border-amber-100 bg-[#fff8ed] text-amber-700"],
  ["已签合同", "border-teal-100 bg-[#effaf6] text-teal-600"],
  ["失败/放弃", "border-red-200 bg-[#fef2f2] text-red-600"],
].map(([name, tone]) => ({ name, tone }));
export const localWorkflowStages = [
  { value: "preorder", name: "预订单", tone: "border-amber-200 bg-amber-50 text-amber-700" },
  { value: "formal_order", name: "正式订单", tone: "border-emerald-200 bg-emerald-50 text-emerald-700" },
  { value: "completed", name: "已结单", tone: "border-slate-200 bg-slate-100 text-slate-700" },
  { value: "cancelled", name: "已取消", tone: "border-red-200 bg-red-50 text-red-700" },
];
export const boardStages = [
  ...stages.slice(0, -1),
  { name: "商机下单", tone: "border-indigo-200 bg-indigo-50 text-indigo-700" },
  stages.at(-1),
];
export const displayStage = item => localWorkflowStages.find(stage => stage.value === item.localWorkflowStage)?.name || boardStage(item);
export const boardDisplayStage = item => item.localWorkflowStage ? "商机下单" : boardStage(item);
export const breakdownStages = new Set(stages.slice(2, 8).map(item => item.name));
export const splitAmountStages = new Set(["方案渗透", "标前准备", "挂网投标"]);
export const currentYear = new Intl.DateTimeFormat("en", { year: "numeric", timeZone: "Asia/Shanghai" }).format(new Date());
export function departmentNames(item) {
  const names = Array.isArray(item.departmentNames) ? item.departmentNames : [];
  const departments = Array.isArray(item.departments) ? item.departments.map(row => typeof row === 'string' ? row : row?.name || row?.deptName || row?.department) : [];
  return [...new Set((names.filter(Boolean).length ? names : departments.filter(Boolean).length ? departments : [item.department || item.dept]).filter(Boolean))];
}
export const opportunityYear = item => String(item.projectTime || item.expectedCloseDate || "").slice(0, 4);
export const opportunityMonth = item => String(item.projectTime || item.expectedCloseDate || "").slice(5, 7);
export const integrationTypes = ['工程', '布线', '设备', '家具'];
export const integrationKey = item => item.orderType === '项目销售' ? integrationTypes.filter(type => item.integrationWorkTypes?.includes(type)).join(',') : '';
export const integrationOptions = ['工程,设备,家具', '工程,设备', '工程,家具', '布线,设备', '布线,家具', '工程'].map(value => ({ value, label: value.replaceAll(',', '+') }));
export const recent = item => { const time = new Date(item.updatedAt || item.createdAt || "").getTime(); return Number.isFinite(time) && Date.now() >= time && Date.now() - time <= 7 * 86400000; };
export function sortOpportunities(items, stage) {
  return [...items].sort((a, b) => {
    if (stage === "挂网投标") {
      const bid = row => Date.parse(String(row.bidTime || "").replace(" ", "T")) || Infinity;
      if (bid(a) !== bid(b)) return bid(a) - bid(b);
    }
    return Number(recent(b)) - Number(recent(a)) || Number(b.ourAmount || 0) - Number(a.ourAmount || 0) || (Date.parse(b.updatedAt) || 0) - (Date.parse(a.updatedAt) || 0) || String(a.name).localeCompare(String(b.name), "zh-CN");
  });
}
export const boardStage = item => item.status === "失败/放弃" || item.stage === "失败/放弃" ? "失败/放弃" : item.stage || "在跟线索";
export const isMissing = value => value === null || value === undefined || value === "";
export const numericAmount = value => isMissing(value) || !Number.isFinite(Number(value)) ? null : Number(value);
export const weightedAmount = item => numericAmount(item.ourAmount) === null || numericAmount(item.probability) === null ? null : Number(item.ourAmount) * Number(item.probability) / 100;
export const probabilityText = value => numericAmount(value) === null ? '—' : `${Number(value)}%`;
export function money(value, digits = 2) {
  return isMissing(value) || !Number.isFinite(Number(value)) ? "—" : Number(value).toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
export function display(value) {
  if (isMissing(value)) return "—";
  if (Array.isArray(value)) return value.map(item => typeof item === "object" ? item.name || item.label || "" : item).filter(Boolean).join("、") || "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  return String(value);
}
export function chinaDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(date);
}
export function metricRows(item) {
  return [
    { key: "ourAmount", label: "我方金额", value: money(item.ourAmount, 0), primary: true },
    { key: "totalAmount", label: "项目总金额", value: money(item.totalAmount, 0) },
    { key: "weightedAmount", label: "权重金额", value: money(weightedAmount(item), 0), profit: true },
    { key: "probability", label: "成功率", value: probabilityText(item.probability) },
  ];
}
export function cardDetails(item, integrators = []) {
  const stage = boardStage(item);
  const text = value => display(value).replace(/^—$/, "-");
  const customer = ["终端用户", text(item.customerName)];
  const dealer = ["经销商", text(item.dealerCustomerName)];
  const partners = ["经销商", integrators.length ? integrators.map(row => row.name || "-") : ["-"]];
  if (["待审合同", "已签合同"].includes(stage)) return [["合同用户", text(item.signingCustomerName)], customer, dealer];
  if (stage === "中标待签") return [customer, dealer];
  if (breakdownStages.has(stage)) return [customer, partners];
  return [customer, ["终端用户省市区域", [item.customerProvince, item.customerCity].filter(Boolean).join("-") || "-"], partners];
}
