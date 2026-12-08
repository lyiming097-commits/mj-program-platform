<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Download, FileText, Minus, Paperclip, Plus, Printer, X } from "@lucide/vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";

const props = defineProps({
  open: Boolean,
  title: { type: String, default: "合同预览" },
  order: { type: Object, default: null },
  contract: { type: Object, default: null },
  crmRecord: { type: Object, default: null },
  downloadUrl: { type: String, default: "" },
  filename: { type: String, default: "销售合同" },
});
const emit = defineEmits(["close"]);

const scale = ref(1);
const previewLayerRef = ref(null);
const documentRef = ref(null);
const titleId = `contract-preview-title-${Math.random().toString(36).slice(2, 9)}`;
const openerRef = ref(null);
const { values: businessSettings, loadBusinessSettings } = useBusinessSettings();

const focusableSelector = [
  "button:not([disabled]):not([tabindex='-1'])",
  "input:not([disabled]):not([type='hidden']):not([tabindex='-1'])",
  "select:not([disabled]):not([tabindex='-1'])",
  "textarea:not([disabled]):not([tabindex='-1'])",
  "a[href]:not([tabindex='-1'])",
  "[tabindex]:not([tabindex='-1'])",
].join(",");

function focusableElements() {
  return Array.from(previewLayerRef.value?.querySelectorAll(focusableSelector) || [])
    .filter((element) => !element.hasAttribute("hidden") && element.getClientRects().length > 0);
}

function focusInitial() {
  const target = previewLayerRef.value?.querySelector("[data-ai-action='contract.download']")
    || focusableElements()[0]
    || previewLayerRef.value;
  target?.focus?.({ preventScroll: true });
}

function rememberOpener() {
  const active = document.activeElement;
  openerRef.value = active instanceof HTMLElement && !previewLayerRef.value?.contains(active) ? active : null;
}

function restoreOpener() {
  const opener = openerRef.value;
  openerRef.value = null;
  if (!opener || !opener.isConnected || opener.hasAttribute("disabled")) return;
  nextTick(() => opener.focus({ preventScroll: true }));
}

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}
function firstValue(...values) {
  return values.find((value) => String(value ?? "").trim() !== "") ?? "";
}
function numberValue(value, fallback = 0) {
  const parsed = Number(String(value ?? "").replace(/,/g, ""));
  return Number.isFinite(parsed) ? parsed : fallback;
}
function money(value) {
  return `¥${numberValue(value).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
function numberText(value) {
  return numberValue(value).toLocaleString("zh-CN", { maximumFractionDigits: 3 });
}
function text(value, fallback = "未填写") {
  const result = String(value ?? "").trim();
  return result || fallback;
}
function contractTypeLabel(value) {
  const raw = String(value || "");
  if (raw === "nonstandard" || raw.includes("非标")) return "非标合同";
  if (raw.includes("改")) return "标准合同（改）";
  return "标准合同";
}

const source = computed(() => asObject(props.contract || props.crmRecord || props.order?.contract));
const details = computed(() => asObject(source.value.contractDetails || source.value.details));
const sellerProfile = computed(() => {
  const current = source.value;
  const unit = firstValue(current.signingUnit, current.signingCompany, details.value.signingUnit, current.sellerName);
  const configured = businessSettings.value?.contract_signing_unit_profiles;
  const configuredProfile = configured && typeof configured === "object"
    ? configured[unit]
    : null;
  const sellerInfo = current.sellerBusinessInfo || details.value.sellerBusinessInfo;
  const candidates = [
    current.signingUnitProfile,
    current.standardSnapshot?.signingUnitProfile,
    details.value.signingUnitProfile,
    sellerInfo,
    configuredProfile,
  ];
  const raw = candidates.find((item) => item && typeof item === "object" && !Array.isArray(item)) || {};
  return {
    fullName: firstValue(raw.fullName, unit),
    title: firstValue(raw.title, "销售合同"),
    taxNo: firstValue(raw.taxNo, raw.taxNumber),
    bank: firstValue(raw.bank, raw.bankName),
    account: firstValue(raw.account, raw.bankAccount),
    bankLine: firstValue(raw.bankLine),
    deliveryLeadTime: firstValue(raw.deliveryLeadTime),
    productMode: firstValue(raw.productMode, "standard"),
  };
});
const payment = computed(() => asObject(source.value.paymentPlan || source.value.payment || details.value.payment));
const delivery = computed(() => asObject(source.value.deliveryInfo || source.value.delivery || details.value.delivery || props.order?.shippingRequirements));
const clauses = computed(() => asObject(source.value.clauses || details.value.clauses));
const lines = computed(() => {
  const rows = source.value.lines || details.value.productLines || source.value.products || props.order?.products || [];
  return (Array.isArray(rows) ? rows : []).map((row, index) => {
    const item = asObject(row);
    const quantity = numberValue(firstValue(item.quantity, item.orderedQuantity));
    const unitPrice = numberValue(firstValue(item.unitPrice, item.salePrice, item.taxIncludedUnitPrice));
    return {
      id: item.id || item.productNo || `line-${index}`,
      name: firstValue(item.productName, item.name, item.label),
      code: firstValue(item.productCode, item.kingdeeCode, item.productNo, item.code),
      specification: firstValue(item.specification, item.specModel, item.model),
      unit: firstValue(item.unit, "件"),
      quantity,
      unitPrice,
      amount: numberValue(firstValue(item.amount, item.saleAmount), quantity * unitPrice),
      taxRate: numberValue(firstValue(item.taxRate, 13)),
      brand: firstValue(item.brand, item.brandModel),
      type: firstValue(item.productType, item.type),
      remark: firstValue(item.remark, item.description, item.requirement, item.customContent),
    };
  });
});
const fees = computed(() => {
  const rows = source.value.fees || source.value.auxiliaryExpenses || details.value.auxiliaryExpenses || [];
  return (Array.isArray(rows) ? rows : []).map((row, index) => {
    const item = asObject(row);
    return {
      id: item.id || item.key || `fee-${index}`,
      name: firstValue(item.name, item.category, item.subject),
      owner: firstValue(item.owner, item.payer),
      amount: firstValue(item.amount, item.budget, item.estimate?.amount),
      note: firstValue(item.note, item.budgetDetail?.formulaDetail, item.estimate?.formulaDetail),
    };
  });
});
const contract = computed(() => {
  const current = source.value;
  const order = asObject(props.order);
  const customer = asObject(current.customer || current.crmCustomer || order.crmCustomer);
  const paymentTerm = firstValue(
    current.paymentTerms,
    current.paymentTerm,
    payment.value.manualTerm,
    payment.value.presetTerm,
    order.paymentTerms,
  );
  const advancePercent = numberValue(firstValue(payment.value.advancePercent, current.paymentPercent, 30));
  return {
    no: firstValue(current.contractNo, current.no, order.orderMeta?.contract, "待生成"),
    type: contractTypeLabel(firstValue(current.contractType, current.type)),
    signingUnit: firstValue(current.signingUnit, current.signingCompany),
    signingUnitProfile: sellerProfile.value,
    proposedSignDate: firstValue(current.proposedSignDate, current.signDate, current.signingDate),
    customer: firstValue(current.customerName, current.customer, customer.name, order.customer),
    customerContact: firstValue(current.customerContact, customer.contact, customer.contactName),
    customerPhone: firstValue(current.customerPhone, customer.phone),
    customerAddress: firstValue(current.customerAddress, customer.address, delivery.value.address),
    projectName: firstValue(current.projectName, order.title, order.orderMeta?.projectName),
    deliveryDate: firstValue(current.deliveryDate, delivery.value.date, order.shipDate),
    deliveryLead: firstValue(delivery.value.leadTimeText, delivery.value.leadTime, delivery.value.standardLeadDays ? `${delivery.value.standardLeadDays}天` : "", sellerProfile.value.deliveryLeadTime),
    packageRequirement: firstValue(delivery.value.packageRequirement, delivery.value.package),
    transportRequirement: firstValue(delivery.value.transportRequirement, delivery.value.transport),
    consignee: firstValue(delivery.value.consignee, delivery.value.receiver),
    paymentTerm,
    advancePercent,
    warranty: firstValue(current.warrantyYears, current.warrantyPeriod, order.warrantyPeriod),
    clauses: clauses.value,
    attachments: Array.isArray(current.attachments) ? current.attachments : (Array.isArray(current.signedFiles) ? current.signedFiles : (Array.isArray(order.attachments) ? order.attachments : [])),
  };
});
const total = computed(() => lines.value.reduce((sum, line) => sum + line.amount, 0));
const hasDownload = computed(() => Boolean(props.downloadUrl) || Boolean(lines.value.length || contract.value.no));

const clauseRows = computed(() => [
  ["质量与技术标准", firstValue(clauses.value.quality, clauses.value.technical)],
  ["发票开具", clauses.value.invoice],
  ["保管权交接与签收", clauses.value.custodySignoff],
  ["货物物权交接", clauses.value.ownershipTransfer],
  ["违约责任", clauses.value.breach],
  ["不可抗力声明", clauses.value.forceMajeure],
  ["纠纷解决方式", clauses.value.dispute],
  ["其他约定", clauses.value.other],
].filter(([, value]) => String(value ?? "").trim()));

function close() { emit("close"); }
function zoom(delta) { scale.value = Math.min(1.35, Math.max(0.75, Number((scale.value + delta).toFixed(2)))); }
function resetZoom() { scale.value = 1; }
function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const elements = focusableElements();
  if (!elements.length) {
    event.preventDefault();
    previewLayerRef.value?.focus?.({ preventScroll: true });
    return;
  }
  const first = elements[0];
  const last = elements[elements.length - 1];
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>\"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[character]));
}

function documentHtml() {
  const lineMarkup = lines.value.map((line) => `<tr><td>${escapeHtml(text(line.name))}</td><td>${escapeHtml(text(line.code))}</td><td>${escapeHtml(text(line.specification))}</td><td>${escapeHtml(text(line.unit))}</td><td>${escapeHtml(numberText(line.quantity))}</td><td>${escapeHtml(money(line.unitPrice))}</td><td>${escapeHtml(money(line.amount))}</td><td>${escapeHtml(text(line.remark))}</td></tr>`).join("");
  const html = `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>${escapeHtml(contract.value.no)} - 合同</title><style>body{font-family:Arial,"Microsoft YaHei",sans-serif;color:#172033;line-height:1.6;margin:40px}h1{text-align:center;font-size:22px}h2{font-size:15px;border-bottom:1px solid #dbe3ee;padding-bottom:6px;margin-top:24px}table{width:100%;border-collapse:collapse;font-size:12px}th,td{border:1px solid #cbd5e1;padding:7px;text-align:left}th{background:#f1f5f9}.meta{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;font-size:13px}.meta div{border-bottom:1px solid #e2e8f0;padding:5px}.muted{color:#64748b}</style><body><h1>${escapeHtml(contract.value.signingUnitProfile.title || "销售合同")}</h1><div class="meta"><div>合同编号：${escapeHtml(contract.value.no)}</div><div>合同类型：${escapeHtml(contract.value.type)}</div><div>签约单位：${escapeHtml(text(contract.value.signingUnit))}</div><div>拟签/签订日期：${escapeHtml(text(contract.value.proposedSignDate))}</div><div>甲方（客户）：${escapeHtml(text(contract.value.customer))}</div><div>项目名称：${escapeHtml(text(contract.value.projectName))}</div><div>交货日期：${escapeHtml(text(contract.value.deliveryDate))}</div><div>付款方式：${escapeHtml(text(contract.value.paymentTerm))}</div></div><h2>产品明细</h2><table><thead><tr><th>产品名称</th><th>产品编码</th><th>规格型号</th><th>单位</th><th>数量</th><th>单价</th><th>金额</th><th>备注</th></tr></thead><tbody>${lineMarkup || '<tr><td colspan="8">暂无产品明细</td></tr>'}</tbody></table><p style="text-align:right;font-weight:bold">合同金额：${escapeHtml(money(total.value))}</p><h2>交付与履约</h2><p>交货说明：${escapeHtml(text(contract.value.deliveryLead))}</p><p>包装要求：${escapeHtml(text(contract.value.packageRequirement))}</p><p>运输要求：${escapeHtml(text(contract.value.transportRequirement))}</p><p>收货人/电话：${escapeHtml(text([contract.value.consignee, contract.value.customerPhone].filter(Boolean).join(" · ")))}</p><p>收货地址：${escapeHtml(text(contract.value.customerAddress))}</p><p>质保年限：${escapeHtml(text(contract.value.warranty, "未设置"))}</p>${fees.value.length ? `<h2>辅助费用</h2><table><thead><tr><th>费用项目</th><th>承担方</th><th>预算</th><th>说明</th></tr></thead><tbody>${fees.value.map((fee) => `<tr><td>${escapeHtml(text(fee.name))}</td><td>${escapeHtml(text(fee.owner))}</td><td>${escapeHtml(fee.amount === "" ? "未填写" : money(fee.amount))}</td><td>${escapeHtml(text(fee.note))}</td></tr>`).join("")}</tbody></table>` : ""}${clauseRows.value.length ? `<h2>合同条款</h2>${clauseRows.value.map(([label, value]) => `<p><strong>${escapeHtml(label)}：</strong>${escapeHtml(text(value))}</p>`).join("")}` : ""}`;
  const profile = contract.value.signingUnitProfile || {};
  const profileMarkup = [
    "<h2>签约主体与收款账户</h2>",
    `<div class="meta"><div>乙方（卖方）主体全称：${escapeHtml(text(profile.fullName))}</div><div>合同标题：${escapeHtml(text(profile.title))}</div><div>统一社会信用代码 / 税号：${escapeHtml(text(profile.taxNo))}</div><div>开户银行：${escapeHtml(text(profile.bank))}</div><div>银行账号：${escapeHtml(text(profile.account))}</div><div>默认交货时间：${escapeHtml(text(profile.deliveryLeadTime))}</div></div>`,
    `<p>乙方收款账户信息：${escapeHtml(text(profile.bankLine || [profile.bank, profile.account].filter(Boolean).join(" · ")))}</p>`,
    `<div class="meta"><div>甲方（盖章）：${escapeHtml(text(contract.value.customer))}</div><div>乙方（盖章）：${escapeHtml(text(profile.fullName))}</div><div>甲方代表人（签字）：</div><div>乙方代表人（签字）：</div></div>`,
  ].join("");
  return `${html}${profileMarkup}</body></html>`;
}

function documentText() {
  const profile = contract.value.signingUnitProfile || {};
  const lineRows = lines.value.map((line, index) => `${index + 1}. ${text(line.name)} | 编码：${text(line.code, "无编码")} | 规格：${text(line.specification)} | ${numberText(line.quantity)} ${text(line.unit)} | 单价：${money(line.unitPrice)} | 金额：${money(line.amount)} | 备注：${text(line.remark)}`).join("\n");
  const feeRows = fees.value.map((fee) => `- ${text(fee.name)} | 承担方：${text(fee.owner)} | 预算：${fee.amount === "" ? "未填写" : money(fee.amount)} | ${text(fee.note)}`).join("\n");
  const clauseRowsText = clauseRows.value.map(([label, value]) => `${label}：${text(value)}`).join("\n");
  return [
    contract.value.signingUnitProfile.title || "销售合同",
    `合同编号：${contract.value.no}`,
    `合同类型：${contract.value.type}`,
    `签约单位：${text(contract.value.signingUnit)}`,
    `乙方主体全称：${text(profile.fullName)}`,
    `甲方（客户）：${text(contract.value.customer)}`,
    `项目名称：${text(contract.value.projectName)}`,
    `拟签/签订日期：${text(contract.value.proposedSignDate)}`,
    `交货日期：${text(contract.value.deliveryDate)}`,
    `付款方式：${text(contract.value.paymentTerm)}`,
    "",
    "产品明细：",
    lineRows || "暂无产品明细",
    `合同金额：${money(total.value)}`,
    "",
    "交付与履约：",
    `交货说明：${text(contract.value.deliveryLead)}`,
    `包装要求：${text(contract.value.packageRequirement)}`,
    `运输要求：${text(contract.value.transportRequirement)}`,
    `收货人 / 电话：${text([contract.value.consignee, contract.value.customerPhone].filter(Boolean).join(" · "))}`,
    `收货地址：${text(contract.value.customerAddress)}`,
    `质保年限：${text(contract.value.warranty, "未设置")}`,
    ...(fees.value.length ? ["", "辅助费用：", feeRows] : []),
    ...(clauseRows.value.length ? ["", "合同条款：", clauseRowsText] : []),
    "",
    `乙方收款账户：${text(profile.bankLine || [profile.bank, profile.account].filter(Boolean).join(" · "))}`,
  ].join("\n");
}

function triggerBlobDownload(content, filename, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function download(format = "html") {
  if (typeof window === "undefined" || !hasDownload.value) return;
  if (props.downloadUrl) {
    const link = document.createElement("a");
    link.href = props.downloadUrl;
    link.download = props.filename;
    link.rel = "noopener";
    link.click();
    return;
  }
  const normalized = String(format || "html").toLowerCase();
  const baseName = props.filename || contract.value.no || "销售合同";
  if (normalized === "pdf") {
    print();
    return;
  }
  if (normalized === "doc") {
    triggerBlobDownload(documentHtml(), `${baseName}.doc`, "application/msword;charset=utf-8");
    return;
  }
  if (normalized === "txt") {
    triggerBlobDownload(documentText(), `${baseName}.txt`, "text/plain;charset=utf-8");
    return;
  }
  triggerBlobDownload(documentHtml(), `${baseName}.html`, "text/html;charset=utf-8");
}

function print() {
  if (typeof window === "undefined") return;
  const html = documentHtml();
  const printWindow = typeof window.open === "function" ? window.open("", "_blank") : null;
  if (!printWindow) {
    window.print?.();
    return;
  }
  printWindow.document.open();
  printWindow.document.write(html);
  printWindow.document.close();
  printWindow.focus?.();
  printWindow.setTimeout?.(() => printWindow.print?.(), 200);
}

defineExpose({ download, print, documentText });

watch(() => props.open, (open, wasOpen) => {
  if (open && !wasOpen) {
    scale.value = 1;
    nextTick(() => {
      rememberOpener();
      focusInitial();
    });
  } else if (!open && wasOpen) {
    restoreOpener();
  }
});
onMounted(() => {
  // CRM contract responses can omit the seller profile; load settings lazily
  // so the preview still uses the configured legal entity in that case.
  loadBusinessSettings().catch(() => {});
  window.addEventListener("keydown", handleKeydown);
  if (props.open) {
    rememberOpener();
    nextTick(focusInitial);
  }
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
  restoreOpener();
});
</script>

<template>
  <Teleport to="body">
    <div v-if="open" ref="previewLayerRef" class="contract-preview-layer" role="dialog" aria-modal="true" :aria-labelledby="titleId" tabindex="-1" v-backdrop-dismiss="close">
      <section class="contract-preview-dialog" @mousedown.stop>
        <header class="contract-preview-toolbar">
          <div class="contract-preview-title"><FileText /><div><h2 :id="titleId">{{ title }}</h2><span>{{ contract.no }} · {{ contract.customer }}</span></div></div>
          <div class="contract-preview-actions">
            <div class="contract-zoom-controls" aria-label="预览缩放">
              <button class="icon-button" type="button" title="缩小" aria-label="缩小" @click="zoom(-0.1)"><Minus /></button>
              <button class="contract-zoom-value" type="button" title="重置缩放" @click="resetZoom">{{ Math.round(scale * 100) }}%</button>
              <button class="icon-button" type="button" title="放大" aria-label="放大" @click="zoom(0.1)"><Plus /></button>
            </div>
            <button class="secondary-button" type="button" data-ai-action="contract.print" @click="print"><Printer />打印</button>
            <button v-if="hasDownload" class="secondary-button" type="button" data-ai-action="contract.download" @click="download"><Download />{{ downloadUrl ? "下载PDF" : "合同导出" }}</button>
            <button class="icon-button" type="button" title="关闭预览" aria-label="关闭预览" @click="close"><X /></button>
          </div>
        </header>

        <div class="contract-preview-scroll">
          <article ref="documentRef" class="contract-document" :style="{ '--contract-preview-scale': scale }">
            <header class="contract-document-heading"><h1>{{ contract.signingUnitProfile.title || '销售合同' }}</h1><p>合同编号：<strong>{{ contract.no }}</strong></p><span v-if="contract.proposedSignDate">签订日期：{{ contract.proposedSignDate }}</span></header>
            <section class="contract-document-section"><h3>一、合同基本信息</h3><div class="contract-document-grid"><div><span>合同类型</span><strong>{{ contract.type }}</strong></div><div><span>签约单位</span><strong>{{ text(contract.signingUnit) }}</strong></div><div class="wide"><span>乙方（卖方）主体全称</span><strong>{{ text(contract.signingUnitProfile.fullName) }}</strong></div><div><span>乙方税号</span><strong>{{ text(contract.signingUnitProfile.taxNo) }}</strong></div><div><span>乙方开户银行</span><strong>{{ text(contract.signingUnitProfile.bank) }}</strong></div><div><span>乙方银行账号</span><strong>{{ text(contract.signingUnitProfile.account) }}</strong></div><div><span>甲方（客户）</span><strong>{{ text(contract.customer) }}</strong></div><div><span>项目名称</span><strong>{{ text(contract.projectName) }}</strong></div><div><span>联系人</span><strong>{{ text(contract.customerContact) }}</strong></div><div><span>联系电话</span><strong>{{ text(contract.customerPhone) }}</strong></div><div class="wide"><span>客户地址</span><strong>{{ text(contract.customerAddress) }}</strong></div></div></section>
            <section class="contract-document-section"><h3>二、产品明细</h3><div class="contract-document-table-wrap"><table class="contract-document-table"><thead><tr><th>产品名称 / 编码</th><th>规格型号</th><th>品牌</th><th>单位</th><th>数量</th><th>单价</th><th>金额</th><th>备注</th></tr></thead><tbody><tr v-for="line in lines" :key="line.id"><td><strong>{{ text(line.name) }}</strong><small>{{ text(line.code, "无编码") }}</small></td><td>{{ text(line.specification) }}</td><td>{{ text(line.brand) }}</td><td>{{ text(line.unit) }}</td><td>{{ numberText(line.quantity) }}</td><td>{{ money(line.unitPrice) }}</td><td>{{ money(line.amount) }}</td><td>{{ text(line.remark) }}</td></tr><tr v-if="!lines.length"><td colspan="8" class="contract-document-empty">暂无产品明细</td></tr></tbody></table></div><p class="contract-document-total">合同金额：<strong>{{ money(total) }}</strong></p></section>
            <section class="contract-document-section"><h3>三、交付与付款</h3><div class="contract-document-grid"><div><span>交货日期</span><strong>{{ text(contract.deliveryDate) }}</strong></div><div><span>交货说明</span><strong>{{ text(contract.deliveryLead) }}</strong></div><div><span>包装要求</span><strong>{{ text(contract.packageRequirement) }}</strong></div><div><span>运输要求</span><strong>{{ text(contract.transportRequirement) }}</strong></div><div><span>收货人 / 电话</span><strong>{{ text([contract.consignee, contract.customerPhone].filter(Boolean).join(' · ')) }}</strong></div><div><span>质保年限</span><strong>{{ text(contract.warranty, '未设置') }}</strong></div><div class="wide"><span>收货地址</span><strong>{{ text(contract.customerAddress) }}</strong></div><div class="wide"><span>付款方式</span><strong>{{ text(contract.paymentTerm) }}</strong><small v-if="payment.mode !== 'manual'">预付款比例：{{ numberText(contract.advancePercent) }}%</small></div><div class="wide"><span>乙方收款账户</span><strong>{{ text(contract.signingUnitProfile.bankLine || [contract.signingUnitProfile.bank, contract.signingUnitProfile.account].filter(Boolean).join(' · ')) }}</strong></div></div></section>
            <section v-if="fees.length" class="contract-document-section"><h3>四、辅助费用</h3><div class="contract-document-table-wrap"><table class="contract-document-table"><thead><tr><th>费用项目</th><th>承担方</th><th>预算</th><th>说明 / 计算公式</th></tr></thead><tbody><tr v-for="fee in fees" :key="fee.id"><td>{{ text(fee.name) }}</td><td>{{ text(fee.owner) }}</td><td>{{ fee.amount === '' ? '未填写' : money(fee.amount) }}</td><td>{{ text(fee.note) }}</td></tr></tbody></table></div></section>
            <section v-if="clauseRows.length" class="contract-document-section"><h3>五、合同条款</h3><dl class="contract-clause-list"><template v-for="([label, value]) in clauseRows" :key="label"><dt>{{ label }}</dt><dd>{{ value }}</dd></template></dl></section>
            <section class="contract-document-section"><h3>六、附件与签章信息</h3><div v-if="contract.attachments.length" class="contract-attachment-list"><span v-for="attachment in contract.attachments" :key="attachment"><Paperclip />{{ attachment }}</span></div><p v-else class="contract-document-empty">暂无合同附件</p><div class="contract-signature-grid"><div class="contract-signature-box"><strong>甲方（盖章）：{{ text(contract.customer) }}</strong><span>代表人（签字）：</span><span>开户银行：</span><span>税号：</span><span>账号：</span><span>签约时间：{{ text(contract.proposedSignDate) }}</span></div><div class="contract-signature-box"><strong>乙方（盖章）：{{ text(contract.signingUnitProfile.fullName) }}</strong><span>代表人（签字）：</span><span>开户银行：{{ text(contract.signingUnitProfile.bank) }}</span><span>税号：{{ text(contract.signingUnitProfile.taxNo) }}</span><span>账号：{{ text(contract.signingUnitProfile.account) }}</span><span>签约时间：{{ text(contract.proposedSignDate) }}</span></div></div></section>
            <footer class="contract-document-footer"><span>本预览由商务管理系统根据当前合同结构化数据生成</span><span>预览不替代正式签章文件</span></footer>
          </article>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.contract-preview-layer { position: fixed; inset: 0; z-index: 1450; display: flex; align-items: center; justify-content: center; background: rgb(15 23 42 / 55%); padding: 14px; }
.contract-preview-dialog { display: flex; width: min(1280px, 100%); height: min(94dvh, 980px); min-height: 0; flex-direction: column; overflow: hidden; border: 1px solid #cbd5e1; border-radius: 8px; background: #f1f5f9; box-shadow: 0 24px 70px rgb(15 23 42 / 28%); }
.contract-preview-toolbar { display: flex; min-height: 56px; align-items: center; justify-content: space-between; gap: 12px; border-bottom: 1px solid #dbe3ee; background: #fff; padding: 8px 12px; }
.contract-preview-title, .contract-preview-actions, .contract-zoom-controls { display: flex; align-items: center; gap: 7px; }
.contract-preview-title { min-width: 0; color: #2563eb; }
.contract-preview-title > svg { width: 19px; height: 19px; }
.contract-preview-title h2 { margin: 0; color: #0f172a; font-size: 14px; line-height: 1.25; }
.contract-preview-title span { display: block; max-width: 440px; overflow: hidden; color: #94a3b8; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }
.contract-zoom-controls { border: 1px solid #dbe3ee; border-radius: 7px; background: #f8fafc; padding: 2px; }
.contract-zoom-controls .icon-button { width: 28px; height: 28px; flex-basis: 28px; border: 0; background: transparent; }
.contract-zoom-value { min-width: 48px; height: 28px; border: 0; background: transparent; color: #475569; font-size: 11px; font-weight: 750; }
.contract-preview-scroll { min-height: 0; flex: 1; overflow: auto; padding: 22px; }
.contract-document { width: min(980px, 100%); min-height: 100%; margin: 0 auto; transform: scale(var(--contract-preview-scale)); transform-origin: top center; border: 1px solid #dbe3ee; background: #fff; padding: 42px 48px; color: #172033; box-shadow: 0 8px 25px rgb(15 23 42 / 7%); }
.contract-document-heading { border-bottom: 2px solid #1e3a8a; padding-bottom: 18px; text-align: center; }
.contract-document-heading h1 { margin: 0 0 10px; color: #0f172a; font-size: 26px; letter-spacing: 2px; }
.contract-document-heading p { margin: 0; color: #334155; font-size: 13px; }
.contract-document-heading > span { display: block; margin-top: 4px; color: #64748b; font-size: 11px; }
.contract-document-section { margin-top: 24px; }
.contract-document-section h3 { margin: 0 0 11px; border-left: 3px solid #2563eb; color: #1e3a8a; padding-left: 8px; font-size: 14px; }
.contract-document-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); border-top: 1px solid #e2e8f0; border-left: 1px solid #e2e8f0; }
.contract-document-grid > div { min-width: 0; border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; padding: 8px 10px; }
.contract-document-grid > div.wide { grid-column: 1 / -1; }
.contract-document-grid span { display: block; color: #94a3b8; font-size: 10px; }
.contract-document-grid strong { display: block; margin-top: 3px; color: #334155; font-size: 12px; font-weight: 650; line-height: 1.5; overflow-wrap: anywhere; }
.contract-document-grid small { display: block; margin-top: 2px; color: #94a3b8; font-size: 10px; }
.contract-document-table-wrap { overflow-x: auto; border: 1px solid #cbd5e1; }
.contract-document-table { width: 100%; min-width: 760px; border-collapse: collapse; font-size: 11px; }
.contract-document-table th, .contract-document-table td { border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; padding: 8px 7px; text-align: left; vertical-align: top; }
.contract-document-table th:last-child, .contract-document-table td:last-child { border-right: 0; }
.contract-document-table th { background: #f1f5f9; color: #475569; font-weight: 800; white-space: nowrap; }
.contract-document-table td { color: #334155; }
.contract-document-table td strong, .contract-document-table td small { display: block; }
.contract-document-table td small { margin-top: 2px; color: #94a3b8; font-size: 10px; }
.contract-document-empty { margin: 0; color: #94a3b8; text-align: center; }
.contract-document-total { margin: 12px 0 0; color: #334155; font-size: 13px; text-align: right; }
.contract-document-total strong { color: #1d4ed8; font-size: 16px; }
.contract-clause-list { display: grid; grid-template-columns: 170px minmax(0, 1fr); margin: 0; border-top: 1px solid #e2e8f0; border-left: 1px solid #e2e8f0; font-size: 11px; }
.contract-clause-list dt, .contract-clause-list dd { margin: 0; border-right: 1px solid #e2e8f0; border-bottom: 1px solid #e2e8f0; padding: 8px 10px; }
.contract-clause-list dt { background: #f8fafc; color: #64748b; font-weight: 750; }
.contract-clause-list dd { white-space: pre-wrap; color: #334155; }
.contract-attachment-list { display: flex; flex-wrap: wrap; gap: 7px; }
.contract-attachment-list span { display: inline-flex; align-items: center; gap: 5px; border: 1px solid #dbe3ee; border-radius: 6px; background: #f8fafc; color: #475569; padding: 5px 8px; font-size: 11px; }
.contract-attachment-list svg { width: 13px; height: 13px; color: #2563eb; }
.contract-signature-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin-top: 18px; }
.contract-signature-box { display: grid; gap: 7px; min-height: 150px; border-top: 1px solid #334155; padding-top: 10px; color: #475569; font-size: 11px; }
.contract-signature-box strong { color: #1e293b; font-size: 12px; }
.contract-document-footer { display: flex; justify-content: space-between; gap: 12px; margin-top: 34px; border-top: 1px solid #e2e8f0; padding-top: 10px; color: #94a3b8; font-size: 10px; }
@media (max-width: 720px) { .contract-preview-layer { padding: 0; }.contract-preview-dialog { height: 100dvh; border: 0; border-radius: 0; }.contract-preview-toolbar { align-items: flex-start; flex-direction: column; }.contract-preview-actions { width: 100%; overflow-x: auto; }.contract-preview-scroll { padding: 12px; }.contract-document { padding: 26px 18px; }.contract-document-grid { grid-template-columns: 1fr; }.contract-document-grid > div.wide { grid-column: auto; }.contract-clause-list { grid-template-columns: 1fr; }.contract-clause-list dt { border-bottom: 0; }.contract-signature-grid { grid-template-columns: 1fr; }.contract-document-footer { flex-direction: column; } }
@media print { .contract-preview-layer { position: static; display: block; background: #fff; padding: 0; }.contract-preview-dialog { width: 100%; height: auto; border: 0; box-shadow: none; }.contract-preview-toolbar { display: none; }.contract-preview-scroll { overflow: visible; padding: 0; }.contract-document { width: 100%; min-height: auto; transform: none; border: 0; box-shadow: none; padding: 0; } }
</style>
