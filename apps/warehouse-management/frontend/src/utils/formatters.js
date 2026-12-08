import {formatQuantity} from "./quantities.js";

export function formatNumber(value, maximumFractionDigits = 2) {
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits }).format(Number(value || 0));
}

export function formatCurrency(value) {
  return new Intl.NumberFormat("zh-CN", { style: "currency", currency: "CNY", maximumFractionDigits: 0 }).format(Number(value || 0));
}

export function statusTone(status) {
  if (["已完成", "正常", "启用", "在用", "已打印", "已绑定"].includes(status)) return "success";
  if (["预警", "待审核", "待上架", "待拣货", "待开始", "待打印"].includes(status)) return "warning";
  if (["已锁定", "已封存", "停用", "锁定", "已退回"].includes(status)) return "danger";
  return "info";
}

export function formatQuantityGroups(groups = []) {
  return groups.length ? groups.map((row) => `${formatQuantity(row.quantity)} ${row.unit || '未标注单位'}`).join(" / ") : "0";
}
