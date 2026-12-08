import {
  Banknote,
  ClipboardList,
  FileText,
  ReceiptText,
  Settings2,
  Truck,
  Target,
} from "@lucide/vue";

export const navigationItems = [
  { id: "opportunities", label: "商机管理", icon: Target },
  { id: "contracts", label: "合同管理", icon: FileText },
  { id: "orders", label: "订单管理", icon: ClipboardList },
  { id: "shipping", label: "发货", icon: Truck },
  { id: "payment", label: "收款", icon: Banknote },
  { id: "invoice", label: "开票", icon: FileText },
  { id: "expense", label: "费用", icon: ReceiptText },
  { id: "settings", label: "设置", icon: Settings2 },
];

export const orderSteps = [
  { id: "contract", label: "合同" },
  { id: "pending", label: "接单" },
  { id: "purchase", label: "备料" },
  { id: "assembly", label: "装配" },
  { id: "quality", label: "检验" },
  { id: "warehouse", label: "入库" },
  { id: "shipping", label: "出库" },
  { id: "invoice", label: "开票" },
  { id: "payment", label: "收款" },
  { id: "expense", label: "费用" },
  { id: "archive", label: "归档" },
];

export const productSteps = [
  { id: "pending", label: "接单" },
  { id: "purchase", label: "备料" },
  { id: "assembly", label: "装配" },
  { id: "quality", label: "检验" },
  { id: "warehouse", label: "入库" },
  { id: "shipped", label: "出库" },
  { id: "delivered", label: "签收" },
];

// These execution nodes remain part of the server workflow and historical
// records, but are intentionally hidden from the order-facing workspace until
// the corresponding screens are ready to be exposed again.
export const hiddenOrderStepIds = new Set(["purchase", "assembly", "quality", "warehouse"]);

export const stageTabs = [
  { id: "done", label: "全部已完成" },
  { id: "", label: "全部执行中" },
  { id: "contract", label: "合同中", step: "contract" },
  { id: "pool", label: "未接单" },
  { id: "shipping", label: "发货中", step: "shipping" },
  { id: "invoice", label: "开票中", step: "invoice" },
  { id: "payment", label: "收款中", step: "payment" },
  { id: "archive", label: "待归档", step: "archive" },
];

export const statusTone = (status) => {
  if (["done", "completed", "closed", "signed", "approved", "delivered", "claimed", "allocated", "paid", "handoff"].includes(status)) return "success";
  if (["rejected", "void", "returned", "blocked"].includes(status)) return "danger";
  if (["pending", "pool", "draft", "unclaimed", "queued"].includes(status)) return "warning";
  return "info";
};
