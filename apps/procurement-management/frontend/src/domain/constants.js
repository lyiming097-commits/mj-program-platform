import { formatDecimal } from './stock-quantity.js';
import { formatMoney } from './money.js';
export const ROLES = [
  { value: "admin", label: "应用管理员", name: "陈总" },
  { value: "purchaser", label: "采购人员", name: "陈楠" },
];
export const BUYERS = ["陈楠", "李强", "沈洁", "郑海燕", "谢凯波", "龙茹茹", "周工"];
export const SUPPLIERS = [
  "嘉兴线束科技",
  "杭州精工钣金",
  "杭州包装制品厂",
  "杭州启智装备",
  "宁波科锐电子",
  "临安木作加工厂",
];
export const STAGES = [
  ["review", "接单审批"],
  ["pending", "任务接收"],
  ["purchase", "备料"],
  ["assembly", "装配"],
  ["quality", "检验"],
  ["warehouse", "入库"],
  ["shipping", "客户发货"],
  ["expense", "辅费登记"],
  ["invoice", "发票"],
  ["payment", "付款"],
  ["archive", "归档"],
];
export const WORKFLOW_TABS = [
  ["all", "全部执行中"],
  ["pending", "待接收"],
  ["purchase", "备料中"],
  ["assembly", "装配中"],
  ["quality", "检验中"],
  ["warehouse", "入库中"],
  ["shipping", "发货中"],
  ["expense", "辅费登记"],
  ["invoice", "发票处理中"],
  ["payment", "付款处理中"],
  ["archive", "待归档"],
  ["completed", "全部已完成"],
];
export const EXECUTION_NODES = [
  ["review", "接单审批"],
  ["pending", "任务接收"],
  ["purchase", "备料"],
  ["assembly", "装配"],
  ["quality", "检验"],
  ["warehouse", "入库"],
  ["shipping", "客户发货"],
  ["expense", "辅费登记"],
  ["invoice", "发票"],
  ["payment", "付款"],
  ["archive", "归档"],
];
export const REVIEW_LABELS = {
  pending: "待接单审批",
  returned: "已退回修改",
  approved: "审批通过 · 待接单",
  received: "已接单",
};
export const HANDLING = [
  "库存占用",
  "跨帐套调拨",
  "制作采购合同",
  "下发生产任务单",
  "制作委外合同",
  "暂缓处理",
  "异常待确认",
];
export const DOCUMENT_LABELS = {
  purchase: "采购合同",
  production: "生产任务单",
  outsource: "委外合同",
};
export const PURCHASE_LABELS = {
  draft: "草稿",
  pending: "待采购审批",
  returned: "已退回",
  approved: "审批通过",
  ordered: "已下单",
  merged: "已合并",
};
export const RETURN_LABELS = {
  pending: "已申请 · 待退回",
  shipped: "已退回 · 待处理",
  completed: "已处理完成",
  cancelled: "已撤销",
};
export const HOME_VIEWS = [
  {
    id: "workflow",
    label: "流程节点",
    description: "处理采购与节点任务",
    icon: "workflow",
  },
  {
    id: "progress",
    label: "进度视图",
    description: "查看订单与生产状态",
    icon: "progress",
  },
  {
    id: "plan",
    label: "到货跟进",
    description: "到货、延期与验货异常",
    icon: "plan",
  },
  {
    id: "stock",
    label: "库存与备库",
    description: "库存预警、申请与入库进度",
    icon: "stock",
  },
];
export const WORKSPACES = [
  { id: "purchaseTasks", label: "采购任务管理", path: "/procurement-management/" },
  {
    id: "bomBreakdown",
    label: "BOM拆料",
    path: "/procurement-management/purchase-tasks/bom-breakdown/",
  },
  {
    id: "inventoryMerge",
    label: "合并库存",
    path: "/procurement-management/purchase-tasks/inventory-merge/",
  },
  {
    id: "technicalEvaluation",
    label: "技术评估",
    path: "/procurement-management/purchase-tasks/technical-evaluation/",
  },
  {
    id: "productionTask",
    label: "生产任务",
    path: "/procurement-management/purchase-tasks/production-task/",
  },
];
export const canPurchase = role => ["admin", "supervisor", "purchaser"].includes(role);
export const canDemand = canPurchase;
export const canReview = role => ["admin", "supervisor"].includes(role);
export const roleName = (role) =>
  ROLES.find((item) => item.value === role)?.name || "当前用户";
export const round = (value) =>
  Math.round((Number(value) || 0) * 10000) / 10000;
export const money = value => `¥${formatMoney(value || '0')}`;
export const quantity = value => formatDecimal(value, '0', { grouped: true });
export function today() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}
export function tone(value = "") {
  if (/退回|异常|逾期|缺料|待评估/.test(value)) return "danger";
  if (/已完成|已接单|通过|正常|已齐套|已确认/.test(value)) return "success";
  if (/待|草稿|未/.test(value)) return "warning";
  return "info";
}
