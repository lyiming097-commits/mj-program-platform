<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, ref, toRef, watch } from "vue";
import { BriefcaseBusiness, CheckCircle2, Download, ExternalLink, FileText, Loader2, LockKeyhole, Package, Paperclip, WalletCards, X } from "@lucide/vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ContractPreviewDialog from "@/components/contracts/ContractPreviewDialog.vue";
import { useDialogFocus } from "@/composables/useDialogFocus";

const props = defineProps({
  open: Boolean,
  loading: Boolean,
  error: { type: String, default: "" },
  detail: { type: Object, default: null },
});
const emit = defineEmits(["close", "review"]);

const contractStageOptions = ["销售发起", "商务审核", "合同归档"];
const contractTypeOptions = ["标准合同", "标准合同（改）", "非标合同"];
const businessFields = [
  { key: "fullName", label: "全称" }, { key: "taxNumber", label: "税号" },
  { key: "bankName", label: "开户行" }, { key: "bankAccount", label: "账号" },
  { key: "address", label: "地址" }, { key: "phone", label: "电话" },
];
const sectionDefinitions = [
  { key: "section2", label: "第二条 质量与技术标准" },
  { key: "section3", label: "第三条 付款及结算期限、方式" },
  { key: "section4", label: "第四条 交货时间、地点、验收及物权交付" },
  { key: "section5", label: "第五条 违约责任" },
  { key: "section6", label: "第六条 争议解决" },
  { key: "section7", label: "第七条 其他约定" },
];
const workspaceTabs = ["basic", "signing"];
const workspaceTab = ref("basic");
const previewOpen = ref(false);
const dialogRef = ref(null);

const record = computed(() => props.detail?.item || null);
const details = computed(() => record.value?.contractDetails && typeof record.value.contractDetails === "object" ? record.value.contractDetails : {});
const payment = computed(() => details.value.payment && typeof details.value.payment === "object" ? details.value.payment : {});
const delivery = computed(() => details.value.delivery && typeof details.value.delivery === "object" ? details.value.delivery : {});
const auxiliaryExpenses = computed(() => Array.isArray(record.value?.auxiliaryExpenses) ? record.value.auxiliaryExpenses : []);
const contractKey = computed(() => String(record.value?.id || record.value?.contractId || "").trim());
function attachmentItems(value) {
  if (Array.isArray(value)) return value;
  if (value && typeof value === "object") {
    for (const key of ["items", "attachments", "files"]) {
      if (Array.isArray(value[key])) return value[key];
    }
    return [value];
  }
  if (typeof value === "string") {
    const text = value.trim();
    if (!text) return [];
    if (text.startsWith("[") || text.startsWith("{")) {
      try {
        const parsed = JSON.parse(text);
        if (parsed !== value) return attachmentItems(parsed);
      } catch {
        // Keep malformed legacy values visible as a filename.
      }
    }
    return [text];
  }
  return value == null || value === "" ? [] : [value];
}

const attachments = computed(() => {
  const sources = [
    record.value?.contractAttachment,
    details.value.attachments,
    details.value.contractAttachment,
    record.value?.attachments,
    props.detail?.attachments,
  ];
  const seen = new Set();
  const result = [];
  sources.flatMap(attachmentItems).forEach((raw, index) => {
    const item = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
    const rawText = typeof raw === "string" ? raw.trim() : "";
    const id = String(item.id || item.attachmentId || item.fileId || "").trim();
    const path = String(item.url || item.downloadUrl || item.path || item.filePath || rawText || "").trim();
    const pathName = path.split(/[?#]/)[0].split("/").pop() || "";
    const name = String(item.name || item.fileName || item.filename || item.title || pathName || rawText || `合同附件${index + 1}`).trim();
    const key = id || path || name;
    if (!key || seen.has(key)) return;
    seen.add(key);
    const directUrl = /^(https?:\/\/|\/[^\/])/i.test(path) ? path : "";
    const proxyUrl = id && contractKey.value
      ? productionOrderApi.crmContractAttachmentUrl(contractKey.value, id)
      : "";
    const openUrl = proxyUrl || directUrl;
    const downloadUrl = proxyUrl
      ? productionOrderApi.crmContractAttachmentUrl(contractKey.value, id, { download: true })
      : directUrl;
    const extension = (name.split(".").pop() || "").toLowerCase();
    const kind = extension === "pdf" ? "PDF" : ["dwg", "dxf", "step", "stp", "iges", "igs"].includes(extension) ? "CAD" : ["png", "jpg", "jpeg", "gif", "webp", "bmp"].includes(extension) ? "图片" : "文件";
    result.push({
      id: id || `attachment-${index}`,
      name,
      size: Number(item.size) > 0 ? Number(item.size) : 0,
      uploadedAt: String(item.uploadedAt || item.createdAt || "").trim(),
      uploadedBy: String(item.uploadedBy || item.createdBy || "").trim(),
      kind,
      openUrl,
      downloadUrl,
    });
  });
  return result;
});
const products = computed(() => {
  const rows = Array.isArray(details.value.productLines) ? details.value.productLines : [];
  return rows.map((row, index) => ({
    id: row?.id || `contract-line-${index}`,
    productName: row?.productName || "",
    productCode: row?.kingdeeCode || row?.productCode || "",
    specModel: row?.specModel || "",
    unit: row?.unit || "件",
    quantity: numberValue(row?.quantity),
    salePrice: numberValue(row?.salePrice),
    taxRate: numberValue(row?.taxRate),
    brandModel: row?.brandModel || "",
    remark: row?.remark || row?.description || "",
  }));
});
const contractStage = computed(() => contractStageOptions.includes(record.value?.contractStage) ? record.value.contractStage : "销售发起");
const contractStageIndex = computed(() => contractStageOptions.indexOf(contractStage.value));
const buyerBusinessInfo = computed(() => {
  const contractInfo = details.value.buyerBusinessInfo && typeof details.value.buyerBusinessInfo === "object" ? details.value.buyerBusinessInfo : {};
  const customerInfo = record.value?.customerBusinessInfo && typeof record.value.customerBusinessInfo === "object" ? record.value.customerBusinessInfo : {};
  return Object.values(contractInfo).some(Boolean) ? contractInfo : customerInfo;
});
const sellerBusinessInfo = computed(() => details.value.sellerBusinessInfo && typeof details.value.sellerBusinessInfo === "object" ? details.value.sellerBusinessInfo : {});
const productTotal = computed(() => products.value.reduce((sum, row) => sum + row.salePrice * row.quantity, 0));
const contractAmount = computed(() => numberValue(record.value?.contractAmount ?? record.value?.ourAmount, productTotal.value));
const advancePercent = computed(() => Math.min(100, Math.max(0, numberValue(payment.value.advancePercent, 30))));
const sectionTexts = computed(() => {
  const overrides = details.value.sectionOverrides && typeof details.value.sectionOverrides === "object" ? details.value.sectionOverrides : {};
  const clauses = details.value.clauses && typeof details.value.clauses === "object" ? details.value.clauses : {};
  const balancePercent = 100 - advancePercent.value;
  const seller = record.value?.sellerName || record.value?.signingCompany || "乙方";
  const defaults = {
    section2: `${clauses.quality || "乙方提供的产品应符合合同产品清单约定的规格、型号、技术参数及配置要求。"}${details.value.warrantyYears === "" || details.value.warrantyYears == null ? "" : ` 质保${details.value.warrantyYears}年。`}`,
    section3: payment.value.mode === "manual" ? (payment.value.manualTerm || "-") : `合同签订后，甲方支付合同总额的${advancePercent.value}%（${money(contractAmount.value * advancePercent.value / 100)}），剩余${balancePercent}%（${money(contractAmount.value * balancePercent / 100)}）在发货前付清。`,
    section4: `交货时间：${delivery.value.leadTimeText || "-"}\n交货地点：${delivery.value.address || "-"}\n包装要求：${delivery.value.packageRequirement || "-"}\n运输要求：${delivery.value.transportRequirement || "-"}`,
    section5: clauses.breach || "任何一方违约，应承担继续履行、采取补救措施或赔偿损失等违约责任。",
    section6: clauses.dispute || "合同争议由双方友好协商解决；协商不成的，依法向有管辖权的人民法院提起诉讼。",
    section7: clauses.other || `本合同自双方盖章之日起生效，履行过程中如需变更，须由双方协商一致并签订书面补充协议。乙方：${seller}`,
  };
  return { ...defaults, ...overrides };
});

function numberValue(value, fallback = 0) {
  const number = Number(String(value ?? "").replace(/,/g, ""));
  return Number.isFinite(number) ? number : fallback;
}

function numberText(value) {
  return numberValue(value).toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}

function money(value) {
  return `¥${numberValue(value).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function lineAmount(row) {
  return row.salePrice * row.quantity;
}

function attachmentSize(value) {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function attachmentMeta(attachment) {
  return [attachment.kind, attachmentSize(attachment.size), attachment.uploadedBy].filter(Boolean).join(" · ");
}

const previewFilename = computed(() => `${record.value?.contractNo || "销售合同"}-合同预览.pdf`);
const previewDownloadUrl = computed(() => record.value?.id ? productionOrderApi.crmContractPreviewUrl(record.value.id, { download: true }) : "");
function openPreview() { if (record.value?.id) previewOpen.value = true; }
function closePreview() { previewOpen.value = false; }
function requestClose() {
  if (previewOpen.value) {
    closePreview();
    return;
  }
  emit("close");
}

function handleWorkspaceTabKeydown(event, currentTab) {
  const currentIndex = workspaceTabs.indexOf(currentTab);
  if (currentIndex < 0) return;
  let nextIndex = currentIndex;
  if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % workspaceTabs.length;
  else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + workspaceTabs.length) % workspaceTabs.length;
  else if (event.key === "Home") nextIndex = 0;
  else if (event.key === "End") nextIndex = workspaceTabs.length - 1;
  else return;
  event.preventDefault();
  workspaceTab.value = workspaceTabs[nextIndex];
  const tabs = event.currentTarget.closest('[role="tablist"]')?.querySelectorAll('[role="tab"]');
  tabs?.[nextIndex]?.focus();
}

const { handleKeydown } = useDialogFocus(dialogRef, {
  open: toRef(props, "open"),
  initialSelector: "[data-dialog-initial]",
  onEscape: requestClose,
  lockScroll: true,
});

watch(() => props.open, (open) => {
  if (open) {
    workspaceTab.value = "basic";
  } else {
    closePreview();
  }
});
watch(() => record.value?.id, () => {
  workspaceTab.value = "basic";
  closePreview();
});
</script>

<template>
  <Teleport to="body">
    <div ref="dialogRef" v-if="open" class="fixed inset-0 z-[1100] flex justify-end" role="dialog" aria-modal="true" aria-label="CRM合同详情" :aria-busy="loading || undefined" tabindex="-1" @keydown="handleKeydown">
      <button type="button" class="absolute inset-0 cursor-default bg-slate-950/35" tabindex="-1" aria-label="关闭合同详情" v-backdrop-dismiss="requestClose" />
      <aside class="crm-contract-drawer-in relative flex h-full w-full max-w-[1180px] flex-col bg-slate-50 shadow-2xl" @click.stop>
        <header class="flex shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-5 py-4">
          <div class="min-w-0"><div class="text-xs font-medium text-slate-400">合同清单</div><h3 class="mt-1 truncate text-base font-semibold text-slate-900">{{ record?.contractNo || record?.name || '合同详情' }}</h3></div>
          <button type="button" class="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100" data-dialog-initial title="关闭" aria-label="关闭合同详情" @click="requestClose"><X class="h-4 w-4" /></button>
        </header>

        <div v-if="loading" class="flex min-h-0 flex-1 items-center justify-center text-sm text-slate-500" role="status"><Loader2 class="mr-2 h-4 w-4 animate-spin" />加载合同详情...</div>
        <div v-else-if="error" class="m-5 rounded-md border border-red-100 bg-red-50 px-3 py-2 text-sm text-red-600" role="alert">{{ error }}</div>
        <div v-else-if="record" class="min-h-0 flex-1 overflow-y-auto p-5">
          <section class="mb-4 rounded-md border border-slate-200 bg-white p-4">
            <div class="mb-3 flex items-center justify-between gap-3"><div class="flex items-center gap-2 text-sm font-semibold text-slate-900"><span class="h-4 w-1 rounded-full bg-blue-600" />绑定商机</div><span class="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-semibold text-slate-500"><LockKeyhole class="h-3 w-3" />已锁定</span></div>
            <div class="flex min-h-10 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-2"><BriefcaseBusiness class="h-4 w-4 shrink-0 text-blue-600" /><div class="min-w-0 flex-1"><div class="truncate text-sm font-semibold text-slate-800" :title="record.name">{{ record.name || '-' }}</div><div v-if="record.customerName" class="mt-0.5 truncate text-xs text-slate-500">{{ record.customerName }}</div></div><span v-if="record.opportunityId" class="shrink-0 font-mono text-[11px] text-slate-400">{{ record.opportunityId }}</span></div>
          </section>

          <section class="mb-5 rounded-lg border border-gray-200 bg-white p-4 shadow-sm" aria-label="合同阶段">
            <div class="mb-3 flex items-center justify-between gap-3"><div class="flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">合同阶段</h4></div><span class="rounded-full border border-blue-100 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700">{{ contractStage }}</span></div>
            <div class="flex items-center gap-1 sm:gap-2" role="list" aria-label="合同阶段进度">
              <template v-for="(stage, index) in contractStageOptions" :key="stage"><div class="flex min-w-0 flex-1 items-center justify-center gap-1 rounded-md border px-1 py-2 text-center text-[10px] font-semibold sm:gap-2 sm:px-3 sm:text-xs" :class="index <= contractStageIndex ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-gray-200 bg-gray-50 text-gray-400'"><span class="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px]" :class="index <= contractStageIndex ? 'bg-blue-600 text-white' : 'bg-gray-200 text-gray-500'">{{ index < contractStageIndex ? '✓' : index + 1 }}</span><span class="whitespace-nowrap">{{ stage }}</span></div><span v-if="index < contractStageOptions.length - 1" class="h-px w-2 shrink-0 sm:w-4" :class="index < contractStageIndex ? 'bg-blue-300' : 'bg-gray-200'" /></template>
            </div>
          </section>

          <div class="mb-5 border-b border-gray-200"><div class="flex items-end gap-6" role="tablist" aria-label="合同详情页签"><button id="crm-contract-tab-basic" type="button" role="tab" aria-controls="crm-contract-panel-basic" :aria-selected="workspaceTab === 'basic'" :tabindex="workspaceTab === 'basic' ? 0 : -1" class="relative h-10 px-1 text-sm font-semibold after:absolute after:inset-x-0 after:bottom-[-1px] after:h-0.5" :class="workspaceTab === 'basic' ? 'text-blue-600 after:bg-blue-600' : 'text-gray-500 after:bg-transparent hover:text-gray-800'" @click="workspaceTab = 'basic'" @keydown="handleWorkspaceTabKeydown($event, 'basic')">基础信息</button><button id="crm-contract-tab-signing" type="button" role="tab" aria-controls="crm-contract-panel-signing" :aria-selected="workspaceTab === 'signing'" :tabindex="workspaceTab === 'signing' ? 0 : -1" class="relative h-10 px-1 text-sm font-semibold after:absolute after:inset-x-0 after:bottom-[-1px] after:h-0.5" :class="workspaceTab === 'signing' ? 'text-blue-600 after:bg-blue-600' : 'text-gray-500 after:bg-transparent hover:text-gray-800'" @click="workspaceTab = 'signing'" @keydown="handleWorkspaceTabKeydown($event, 'signing')">合同签订</button></div></div>

          <div id="crm-contract-panel-basic" v-show="workspaceTab === 'basic'" class="space-y-5" role="tabpanel" aria-labelledby="crm-contract-tab-basic">
            <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">合同信息</h4></div>
              <div class="grid grid-cols-1 items-stretch gap-x-8 gap-y-4 md:grid-cols-2">
                <div class="border-b border-gray-50 py-2 md:col-span-2"><p class="mb-1.5 text-xs text-gray-400">合同编号</p><div class="font-mono text-[15px] font-semibold text-gray-800">{{ record.contractNo || details.contractNo || '-' }}</div></div>
                <div class="border-b border-gray-50 py-2"><p class="mb-0.5 text-xs text-gray-400">合同金额</p><div class="font-mono text-[15px] font-semibold text-gray-800">{{ money(contractAmount) }}</div></div>
                <div class="border-b border-gray-50 py-2"><p class="mb-1.5 text-xs text-gray-400">签订日期</p><div class="text-[15px] font-semibold text-gray-800">{{ record.signingDate || '-' }}</div></div>
                <div class="min-w-0 border-b border-gray-100 py-2 md:flex md:flex-col"><p class="mb-2 text-xs text-gray-400">甲方（买方）</p><div class="truncate text-[15px] font-semibold text-gray-800">{{ details.buyerName || record.buyerName || record.customerFullName || record.customerName || '-' }}</div><div class="mt-3 flex-1 rounded-md border border-slate-100 bg-slate-50/70 p-3"><p class="mb-2 text-[11px] font-semibold text-slate-500">甲方工商信息</p><div class="grid grid-cols-1 gap-2 sm:grid-cols-2"><div v-for="field in businessFields" :key="`buyer-${field.key}`" class="min-w-0"><span class="mb-1 block text-[11px] text-slate-400">{{ field.label }}</span><span class="block truncate text-xs font-medium text-slate-700" :title="buyerBusinessInfo[field.key] || '-'">{{ buyerBusinessInfo[field.key] || '-' }}</span></div></div></div></div>
                <div class="min-w-0 border-b border-gray-100 py-2 md:flex md:flex-col"><p class="mb-2 text-xs text-gray-400">乙方（卖方）</p><div class="truncate text-[15px] font-semibold text-gray-800">{{ record.sellerName || record.signingCompany || '-' }}</div><div class="mt-3 flex-1 rounded-md border border-slate-100 bg-slate-50/70 p-3"><p class="mb-2 text-[11px] font-semibold text-slate-500">乙方工商信息</p><div class="grid grid-cols-1 gap-2 sm:grid-cols-2"><div v-for="field in businessFields" :key="`seller-${field.key}`" class="min-w-0"><span class="mb-1 block text-[11px] text-slate-400">{{ field.label }}</span><span class="block truncate text-xs font-medium text-slate-700" :title="sellerBusinessInfo[field.key] || '-'">{{ sellerBusinessInfo[field.key] || '-' }}</span></div></div></div></div>
                <div class="border-t border-gray-100 pt-3 md:col-span-2"><h5 class="mb-3 text-xs font-semibold text-gray-500">交货信息</h5><div class="grid grid-cols-1 gap-4 md:grid-cols-2"><div><span class="text-xs text-gray-400">交货日期</span><strong class="mt-1 block text-sm text-gray-800">{{ delivery.date || '-' }}</strong></div><div><span class="text-xs text-gray-400">标准货期</span><strong class="mt-1 block text-sm text-gray-800">{{ delivery.standardLeadDays ? `${delivery.standardLeadDays}天` : '-' }}</strong></div><div class="md:col-span-2"><span class="text-xs text-gray-400">交货时间说明</span><div class="mt-1 whitespace-pre-wrap text-sm text-gray-700">{{ delivery.leadTimeText || '-' }}</div></div><div><span class="text-xs text-gray-400">包装要求</span><div class="mt-1 whitespace-pre-wrap text-sm text-gray-700">{{ delivery.packageRequirement || '-' }}</div></div><div><span class="text-xs text-gray-400">运输要求</span><div class="mt-1 whitespace-pre-wrap text-sm text-gray-700">{{ delivery.transportRequirement || '-' }}</div></div><div><span class="text-xs text-gray-400">收货人 / 电话</span><strong class="mt-1 block text-sm text-gray-800">{{ [delivery.consignee, delivery.phone].filter(Boolean).join(' · ') || '-' }}</strong></div><div><span class="text-xs text-gray-400">收货地址</span><div class="mt-1 text-sm text-gray-700">{{ delivery.address || '-' }}</div></div></div></div>
              </div>
            </section>

            <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" aria-label="合同附件">
              <div class="mb-4 flex items-center justify-between gap-3"><div class="flex items-center gap-2"><Paperclip class="h-4 w-4 text-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">合同附件</h4></div><span class="text-xs text-gray-400">{{ attachments.length }} 份</span></div>
              <div v-if="attachments.length" class="divide-y divide-gray-100 rounded-md border border-gray-200">
                <div v-for="attachment in attachments" :key="attachment.id" class="flex min-w-0 items-center gap-3 px-3 py-3 hover:bg-blue-50/30">
                  <div class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-blue-50 text-blue-600"><FileText class="h-4 w-4" /></div>
                  <div class="min-w-0 flex-1"><div class="truncate text-sm font-semibold text-gray-800" :title="attachment.name">{{ attachment.name }}</div><div class="mt-0.5 truncate text-[11px] text-gray-400">{{ attachmentMeta(attachment) || '已登记' }}<span v-if="attachment.uploadedAt"> · {{ attachment.uploadedAt }}</span></div></div>
                  <div class="flex shrink-0 items-center gap-2">
                    <template v-if="attachment.openUrl">
                      <a :href="attachment.openUrl" target="_blank" rel="noopener" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700 hover:bg-blue-100" data-ai-action="crm-contract.attachment.open"><ExternalLink class="h-3.5 w-3.5" />打开</a>
                      <a :href="attachment.downloadUrl || attachment.openUrl" :download="attachment.name" class="inline-flex h-7 items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-600 hover:bg-slate-50" data-ai-action="crm-contract.attachment.download"><Download class="h-3.5 w-3.5" />下载</a>
                    </template>
                    <span v-else class="text-xs text-slate-400">仅登记文件名</span>
                  </div>
                </div>
              </div>
              <div v-else class="rounded-md border border-dashed border-gray-200 px-3 py-8 text-center text-sm text-gray-400"><Paperclip class="mx-auto mb-2 h-5 w-5 text-gray-300" />暂无合同附件</div>
            </section>

            <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm">
              <div class="mb-4 flex items-center justify-between gap-3"><div class="flex items-center gap-2"><Package class="h-4 w-4 text-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">产品明细</h4></div><span class="text-xs text-gray-400">{{ products.length }} 项</span></div>
              <div class="overflow-x-auto rounded-md border border-gray-200"><table class="w-full min-w-[1160px] border-collapse text-left"><thead class="bg-gray-50 text-center"><tr><th class="w-52 px-2 py-2.5 text-xs font-semibold text-gray-500">产品名称</th><th class="w-40 px-2 py-2.5 text-xs font-semibold text-gray-500">规格型号</th><th class="w-20 px-2 py-2.5 text-xs font-semibold text-gray-500">单位</th><th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">数量</th><th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">单价（元）</th><th class="w-24 px-2 py-2.5 text-xs font-semibold text-gray-500">税率</th><th class="w-32 px-2 py-2.5 text-xs font-semibold text-gray-500">金额（元）</th><th class="w-36 px-2 py-2.5 text-xs font-semibold text-gray-500">品牌型号</th><th class="w-56 px-2 py-2.5 text-xs font-semibold text-gray-500">备注（定制要求等）</th></tr></thead><tbody class="divide-y divide-gray-100"><tr v-for="row in products" :key="row.id" class="hover:bg-blue-50/30"><td class="px-2 py-2.5"><span class="block text-sm font-semibold text-gray-800">{{ row.productName || '-' }}</span><small v-if="row.productCode" class="mt-0.5 block font-mono text-[11px] text-gray-400">{{ row.productCode }}</small></td><td class="px-2 py-2.5 text-sm text-gray-700">{{ row.specModel || '-' }}</td><td class="px-2 py-2.5 text-center text-sm text-gray-700">{{ row.unit || '-' }}</td><td class="px-2 py-2.5 text-right font-mono text-sm text-gray-700">{{ numberText(row.quantity) }}</td><td class="px-2 py-2.5 text-right font-mono text-sm text-gray-700">{{ money(row.salePrice) }}</td><td class="px-2 py-2.5 text-right font-mono text-sm text-gray-700">{{ numberText(row.taxRate) }}%</td><td class="px-2 py-2.5 text-right font-mono text-sm font-semibold text-gray-800">{{ money(lineAmount(row)) }}</td><td class="px-2 py-2.5 text-sm text-gray-700">{{ row.brandModel || '-' }}</td><td class="whitespace-pre-wrap px-2 py-2.5 text-sm text-gray-700">{{ row.remark || '-' }}</td></tr><tr v-if="!products.length"><td colspan="9" class="px-3 py-10 text-center text-sm text-gray-400"><Package class="mx-auto mb-2 h-6 w-6 text-gray-300" />暂无产品明细</td></tr></tbody></table></div>
              <div class="mt-3 grid w-full grid-cols-2 divide-x divide-gray-200 overflow-hidden rounded-md border border-gray-200 bg-gray-50 text-sm font-semibold text-gray-800"><div class="flex min-w-0 items-center gap-3 px-3 py-3"><span class="shrink-0 text-[11px] text-gray-500">总金额（大写）：</span><span class="min-w-0 flex-1 text-right">{{ details.amountUppercase || '-' }}</span></div><div class="flex min-w-0 items-center gap-3 px-3 py-3"><span class="shrink-0 text-[11px] text-gray-500">总金额（￥）：</span><span class="min-w-0 flex-1 text-right font-mono font-bold text-blue-700">{{ money(productTotal) }}</span></div></div>
            </section>

            <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm"><div class="mb-5 flex items-center gap-2"><div class="h-3.5 w-1 rounded-sm bg-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">辅助费用信息</h4></div><div class="overflow-x-auto rounded-md border border-gray-200"><table class="w-full min-w-[760px] table-fixed border-collapse"><colgroup><col class="w-[150px]" /><col class="w-[130px]" /><col class="w-[190px]" /><col /></colgroup><thead class="bg-gray-50 text-center"><tr><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">费用项目</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">承担方</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">费用预算</th><th class="px-3 py-2.5 text-xs font-semibold text-gray-500">说明 / 计算公式</th></tr></thead><tbody class="divide-y divide-gray-100"><tr v-for="row in auxiliaryExpenses" :key="row.key || row.name"><td class="px-3 py-3 text-center text-sm font-semibold text-gray-800">{{ row.name || '-' }}</td><td class="px-3 py-3 text-center text-sm text-gray-700">{{ row.payer || '-' }}</td><td class="px-3 py-3 text-right font-mono text-sm font-semibold text-gray-800">{{ row.budget === '' || row.budget == null ? '-' : money(row.budget) }}</td><td class="whitespace-pre-wrap px-3 py-3 text-sm text-gray-700">{{ row.note || '-' }}</td></tr><tr v-if="!auxiliaryExpenses.length"><td colspan="4" class="px-3 py-8 text-center text-sm text-gray-400">暂无辅助费用</td></tr></tbody></table></div></section>

            <section class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm"><div class="mb-5 flex items-center gap-2"><WalletCards class="h-4 w-4 text-blue-600" /><h4 class="text-[13px] font-semibold text-gray-900">履约信息</h4></div><div class="max-w-[28rem]"><span class="mb-1.5 block text-xs text-gray-400">质保年限</span><strong class="font-mono text-sm text-gray-800">{{ details.warrantyYears === '' || details.warrantyYears == null ? '-' : `${details.warrantyYears}年` }}</strong></div><div class="mt-5 border-t border-gray-100 pt-5"><div class="grid grid-cols-1 gap-4 md:grid-cols-10"><div class="md:col-span-3"><span class="mb-1.5 block text-xs text-gray-400">付款方式</span><strong class="text-sm text-gray-800">{{ payment.mode === 'manual' ? '手工条款' : '标准付款' }}</strong></div><template v-if="payment.mode !== 'manual'"><div class="md:col-span-3"><span class="mb-1.5 block text-xs text-gray-400">预付款比例</span><strong class="font-mono text-sm text-gray-800">{{ numberText(advancePercent) }}%</strong></div><div class="md:col-span-2"><span class="mb-1.5 block text-xs text-gray-400">预付款金额</span><strong class="font-mono text-sm text-gray-800">{{ money(contractAmount * advancePercent / 100) }}</strong></div><div class="md:col-span-2"><span class="mb-1.5 block text-xs text-gray-400">发货前余额</span><strong class="font-mono text-sm text-gray-800">{{ money(contractAmount * (100 - advancePercent) / 100) }}</strong></div></template><div v-else class="md:col-span-7"><span class="mb-1.5 block text-xs text-gray-400">付款条款</span><div class="whitespace-pre-wrap text-sm text-gray-800">{{ payment.manualTerm || '-' }}</div></div></div></div></section>
          </div>

          <section id="crm-contract-panel-signing" v-show="workspaceTab === 'signing'" class="rounded-lg border border-gray-200 bg-white p-5 shadow-sm" role="tabpanel" aria-labelledby="crm-contract-tab-signing">
            <div class="flex flex-wrap items-center gap-x-5 gap-y-3"><span class="text-[13px] font-semibold text-gray-900">合同种类</span><div class="flex flex-wrap gap-2"><span v-for="option in contractTypeOptions" :key="option" class="inline-flex h-8 items-center rounded-full border px-3.5 text-xs font-semibold" :class="record.contractType === option ? 'border-blue-600 bg-blue-600 text-white shadow-sm' : 'border-gray-200 bg-gray-50 text-gray-600'">{{ option }}</span></div></div>
            <div v-if="record.contractType === '标准合同（改）'" class="mt-5 space-y-4 border-t border-gray-100 pt-5"><div v-for="section in sectionDefinitions" :key="section.key"><h5 class="mb-2 text-xs font-semibold text-gray-700">{{ section.label }}</h5><div class="whitespace-pre-wrap rounded-md border border-gray-100 bg-gray-50 px-3 py-3 text-sm leading-6 text-gray-700">{{ sectionTexts[section.key] || '-' }}</div></div></div>
          </section>
        </div>

        <footer v-if="record" class="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-slate-200 bg-white px-5 py-3">
          <button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 hover:bg-blue-100" data-ai-action="crm-contract.preview" @click="openPreview">合同预览</button>
          <button v-if="record.canContractReview" type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700" data-ai-action="crm-contract.review.open" @click="emit('review', record)"><CheckCircle2 class="h-4 w-4" />审核合同</button>
          <button type="button" class="h-8 rounded-md border border-slate-200 px-3 text-sm text-slate-700 hover:bg-slate-50" @click="requestClose">关闭</button>
        </footer>
      </aside>
    </div>

    <ContractPreviewDialog :open="previewOpen" :crm-record="record" :download-url="previewDownloadUrl" :filename="previewFilename" title="CRM合同预览" @close="closePreview" />
  </Teleport>
</template>

<style scoped>
.crm-contract-drawer-in { animation: crm-contract-drawer-in 160ms cubic-bezier(0.16, 1, 0.3, 1) both; }
@keyframes crm-contract-drawer-in { from { transform: translateX(100%); } to { transform: translateX(0); } }
@media (prefers-reduced-motion: reduce) { .crm-contract-drawer-in { animation: none; } }
</style>
