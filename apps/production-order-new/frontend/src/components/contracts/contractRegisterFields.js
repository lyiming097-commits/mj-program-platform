import { Banknote, Building2, CalendarDays, FileText, Hash, Phone, Tags, UserRound } from "@lucide/vue";

export const contractTypes = [
  { value: "sales", label: "销售合同" }, { value: "purchase", label: "采购合同" },
  { value: "service", label: "服务合同" }, { value: "other", label: "其他合同" },
];
export const contractStatuses = [
  { value: "draft", label: "草稿" }, { value: "pending", label: "待签署" },
  { value: "signed", label: "已签署" }, { value: "executing", label: "履行中" },
  { value: "completed", label: "已完成" }, { value: "void", label: "已作废" },
];
export const orderEffects = [
  { value: "base", label: "主合同（计入全额）" },
  { value: "adjustment", label: "金额变更协议（仅计入增减额）" },
  { value: "reference", label: "其他补充协议（不增加金额）" },
];
export const contractGroups = [
  { title: "合同信息", tab: "basic", fields: [
    { key: "name", label: "合同名称", required: true, max: 255, icon: FileText, fullWidth: true },
    { key: "orderEffect", label: "订单金额归属", type: "select", options: orderEffects, required: true, icon: Tags, fullWidth: true },
    { key: "adjustmentAmount", label: "订单金额增减（元）", type: "number", icon: Banknote },
    { key: "amount", label: "合同金额（元）", type: "number", required: true, icon: Banknote },
    { key: "signingDate", label: "签订日期", type: "date", icon: CalendarDays },
    { key: "ownerName", label: "经办人", readonly: true, icon: UserRound },
    { key: "status", label: "合同状态", type: "select", options: contractStatuses, required: true, icon: Tags },
    { key: "partyA", label: "甲方", required: true, max: 255, icon: Building2 },
    { key: "partyB", label: "乙方", required: true, max: 255, icon: Building2 },
    { key: "contactName", label: "对方联系人", max: 128, icon: UserRound },
    { key: "contactPhone", label: "联系电话", type: "tel", max: 64, icon: Phone },
  ] },
  { title: "交货与履约", tab: "basic", fields: [
    { key: "deliveryDate", label: "约定交付日期", type: "date", icon: CalendarDays, fullWidth: true },
    { key: "startDate", label: "生效日期", type: "date", icon: CalendarDays },
    { key: "endDate", label: "到期日期", type: "date", icon: CalendarDays },
    { key: "paymentTerms", label: "付款约定", type: "textarea", max: 5000, icon: Banknote },
  ] },
  { title: "备注", tab: "basic", fields: [
    { key: "notes", label: "备注", type: "textarea", max: 5000, icon: FileText },
  ] },
  { title: "合同附件", tab: "attachments", fields: [
    { key: "contractType", label: "合同类型", type: "select", options: contractTypes, required: true, icon: Tags },
    { key: "contractNo", label: "合同编号", required: true, max: 128, icon: Hash },
  ] },
];
export const contractTabForField = key => contractGroups.find(group => group.fields.some(field => field.key === key))?.tab || "basic";
export function newContractDraft(row = {}) {
  const draft = Object.fromEntries(contractGroups.flatMap(group => group.fields).filter(field => !field.readonly).map(field => [field.key, row[field.key] ?? ""]));
  return { ...draft, orderId: row.orderId || "", orderEffect: row.orderEffect || "base", adjustmentAmount: row.adjustmentAmount ?? "0", contractType: row.contractType || "sales", status: row.status || "draft", opportunityId: row.opportunityId || "" };
}
export const money = value => Number(value || 0).toLocaleString("zh-CN", { style: "currency", currency: "CNY" });
export const typeLabel = value => contractTypes.find(item => item.value === value)?.label || value;
export const statusLabel = value => contractStatuses.find(item => item.value === value)?.label || value;
export const statusClass = value => ({
  draft: "bg-slate-100 text-slate-600", pending: "bg-amber-50 text-amber-700",
  signed: "bg-blue-50 text-blue-700", executing: "bg-blue-50 text-blue-700",
  completed: "bg-emerald-50 text-emerald-700", void: "bg-red-50 text-red-600",
}[value] || "bg-slate-100 text-slate-600");
