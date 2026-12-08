<script setup>
import { computed, nextTick, onBeforeUnmount, shallowRef, useTemplateRef, watch } from "vue";
import { apiGet } from "@/api";
import { expensePrintFiles, expenseTaxPrintFiles, groupExpensePrintItems, printableApprovalHistory, printExpenseAllocations, printExpenseTypeTotals } from "@/utils/expensePrint";
import { expenseRecipientNames } from "@/utils/expenseRecipients";
import { formatCurrency, formatDateTime } from "@/utils/formatters";
import { readAttachmentBlob } from "@/utils/readAttachmentBlob";

const props = defineProps({
  claim: { type: Object, default: null },
});

const printClaim = shallowRef(null);
const sheets = shallowRef([]);
const printOutput = useTemplateRef("printOutput");
const originalUrls = new Set();
let preparation = null;
let previousTitle = null;

const printItems = computed(() => printClaim.value?.items || []);
const typeTotals = computed(() => printExpenseTypeTotals(printItems.value));
const history = computed(() => printableApprovalHistory(printClaim.value?.comments));
const isApproved = computed(() => ["payment", "paid", "completed"].includes(printClaim.value?.status));
const approval = computed(() => isApproved.value ? history.value.findLast(action => (
  action.action === "approve" && (action.submissionRound ?? 1) === (printClaim.value.submissionRound ?? 1)
  && !/付款|出纳/.test(action.role || "")
)) : null);
const financeActors = computed(() => [...new Set(history.value.filter(action => (
  action.action === "approve" && /财务/.test(action.role || "") && !/付款|出纳/.test(action.role || "")
  && (action.submissionRound ?? 1) === (printClaim.value?.submissionRound ?? 1)
)).map(action => action.author).filter(Boolean))].join("、"));
const deductibleTax = computed(() => printClaim.value?.deductibleTax ??
  typeTotals.value.reduce((total, row) => total + Math.round(row.deductibleTax * 100), 0) / 100);

function voucherDate(value) {
  if (!value) return "—";
  return String(value).includes("T") ? formatDateTime(value).split(" ")[0] : String(value).slice(0, 10);
}

function cleanupPrint() {
  window.removeEventListener("afterprint", cleanupPrint);
  preparation?.abort();
  preparation = null;
  document.body.classList.remove("expense-printing-claim");
  if (previousTitle !== null) document.title = previousTitle;
  previousTitle = null;
  originalUrls.forEach(url => URL.revokeObjectURL(url));
  originalUrls.clear();
  sheets.value = [];
  printClaim.value = null;
}

async function printableImage(blob, signal) {
  signal.throwIfAborted();
  const url = URL.createObjectURL(blob);
  const image = new Image();
  image.src = url;
  try {
    await image.decode();
    signal.throwIfAborted();
    originalUrls.add(url);
    return url;
  } catch (error) {
    URL.revokeObjectURL(url);
    throw error;
  }
}

async function appendFile(entries, file, signal) {
  const name = file.name || "未命名附件";
  const extension = name.split(".").pop().toLowerCase();
  try {
    if (file.available === false) {
      entries.push({ name, reason: "附件原件缺失" });
    } else if (extension === "pdf" || extension === "ofd" || file.type === "application/pdf") {
      const isOfd = extension === "ofd";
      const source = isOfd ? { url: file.printPdfUrl } : file;
      if (isOfd && !source.url) {
        entries.push({ name, reason: "当前服务未提供 OFD 打印转换，请随单另附原件" });
        return;
      }
      const { renderExpenseAttachmentPdf } = await import("@/utils/expenseAttachmentPdf");
      const blob = await readAttachmentBlob(source, signal);
      for await (const { image, number, total } of renderExpenseAttachmentPdf(blob, signal)) {
        entries.push({ name: total > 1 ? name + "（" + number + "/" + total + "）" : name, image: await printableImage(image, signal) });
      }
    } else if (["jpg", "jpeg", "png"].includes(extension) || /^image\/(?:jpeg|png)$/.test(file.type || "")) {
      entries.push({ name, image: await printableImage(await readAttachmentBlob(file, signal), signal) });
    } else {
      entries.push({ name, reason: "请随报销单另附该格式原件" });
    }
  } catch {
    signal.throwIfAborted();
    entries.push({ name, reason: "附件未能显示，请随报销单另附原件" });
  }
}

async function print(scope = "all") {
  const selected = props.claim;
  if (!selected || preparation) return;
  const controller = new AbortController();
  const { signal } = controller;
  preparation = controller;
  try {
    // List responses omit attachments. Always read the saved detail before printing.
    const claim = selected.recordId
      ? (await apiGet(`/api/maijie-expense/claims/${selected.recordId}`, null, { signal, timeoutMs: 60_000 })).item
      : selected;
    signal.throwIfAborted();
    if (!claim || claim.recordId !== selected.recordId || !Array.isArray(claim.items)) throw new Error("单据详情未完整加载");
    printExpenseAllocations(claim); // Preserve the existing allocation check before printing.
    printClaim.value = claim;
    const groups = [], taxGroups = [], rendered = new Map();
    async function filePages(file) {
      if (!rendered.has(file)) {
        const pages = [];
        await appendFile(pages, file, signal);
        rendered.set(file, pages);
      }
      return rendered.get(file);
    }
    for (const { category, entries: items } of groupExpensePrintItems(printItems.value)) {
      const entries = [], taxEntries = [];
      for (const { item, index } of items) {
        for (const file of expensePrintFiles(item, scope)) {
          entries.push(...await filePages(file));
        }
        for (const file of expenseTaxPrintFiles(item, scope)) {
          taxEntries.push(...await filePages(file));
        }
        if (scope !== "document" && Number(item.deductibleTax) > 0 && !item.receiptFiles?.length) {
          taxEntries.push({ name: `第 ${index + 1} 条费用的抵扣票据`, reason: "未上传原始票据，请随报销单另附原件" });
        }
      }
      groups.push({ category, files: entries });
      taxGroups.push({ category, files: taxEntries });
    }
    signal.throwIfAborted();
    const pages = [];
    for (const [section, taxCopy] of [[groups, false], [taxGroups, true]]) {
      const files = section.flatMap(group => group.files.map(file => ({ ...file, category: group.category })));
      for (let index = 0; index < files.length; index += 2) pages.push({ files: files.slice(index, index + 2), taxCopy });
    }
    sheets.value = pages;
    await nextTick();
    signal.throwIfAborted();
    previousTitle = document.title;
    document.title = (printClaim.value.documentType || "普通报销单") + "-" + printClaim.value.claimNumber;
    document.body.classList.add("expense-printing-claim");
    // Decode the actual print nodes as well as the generated attachment images.
    await Promise.all([...printOutput.value.querySelectorAll("img")].map(image => image.decode()));
    await document.fonts?.ready;
    signal.throwIfAborted();
    window.addEventListener("afterprint", cleanupPrint, { once: true });
    window.print();
  } catch (error) {
    if (preparation === controller) cleanupPrint();
    if (error.name !== "AbortError") throw error;
  }
}

watch(() => props.claim?.id, cleanupPrint);
onBeforeUnmount(cleanupPrint);
defineExpose({ print });
</script>

<template>
  <Teleport to="body">
    <section v-if="printClaim" ref="printOutput" class="expense-claim-print-output" aria-label="报销单打印内容">
      <article class="expense-claim-print-summary">
        <header class="expense-claim-print-header">
          <div><h1>{{ printClaim.company }}</h1><h2>{{ printClaim.documentType || "普通报销单" }}</h2></div>
          <div><span>凭证编号</span><strong>{{ printClaim.claimNumber }}</strong></div>
        </header>

        <table class="expense-claim-print-table expense-claim-print-base" aria-label="报销基本信息">
          <colgroup><col /><col /><col /></colgroup>
          <tbody>
            <tr><td><span class="expense-print-label">提单人</span>{{ printClaim.applicant || "—" }}</td><td colspan="2"><span class="expense-print-label">事由</span>{{ printClaim.reason || "—" }}</td></tr>
            <tr><td><span class="expense-print-label">费用归属</span>（按费用明细汇总）</td><td><span class="expense-print-label">提交日期</span>{{ voucherDate(printClaim.submittedAt) }}</td><td><span class="expense-print-label">批准日期</span>{{ voucherDate(approval?.time) }}</td></tr>
            <tr><td><span class="expense-print-label">报销人&amp;收款人</span>{{ expenseRecipientNames(printClaim) || "—" }}</td><td><span class="expense-print-label">收款银行</span>—</td><td><span class="expense-print-label">收款账号</span>—</td></tr>
          </tbody>
        </table>

        <table class="expense-claim-print-table expense-claim-print-totals" aria-label="报销金额汇总">
          <tbody>
            <tr><th>报销金额</th><td>{{ formatCurrency(printClaim.amount) }}</td><th>批准金额</th><td>{{ isApproved ? formatCurrency(printClaim.amount) : "—" }}</td><th>核销借款</th><td>—</td><th>应付金额</th><td>{{ isApproved ? formatCurrency(printClaim.payment?.amount ?? printClaim.amount) : "—" }}</td></tr>
            <tr><th>抵扣合计</th><td colspan="7">{{ formatCurrency(deductibleTax) }}</td></tr>
            <tr class="expense-print-signatures"><td colspan="4"><span class="expense-print-label">财务</span>{{ financeActors || "—" }}</td><td colspan="4"><span class="expense-print-label">出纳</span>{{ printClaim.payment?.actor || "—" }}</td></tr>
          </tbody>
        </table>

        <table class="expense-claim-print-table expense-claim-print-items" aria-label="报销费用明细">
          <colgroup><col class="expense-print-category-column" /><col class="expense-print-count-column" /><col class="expense-print-money-column" /><col class="expense-print-money-column" /></colgroup>
          <thead><tr><th scope="col">费用类型</th><th scope="col">单据数</th><th scope="col" class="expense-print-amount">金额</th><th scope="col" class="expense-print-amount">抵扣税额</th></tr></thead>
          <tbody>
            <tr v-for="entry in typeTotals" :key="entry.category">
              <td>{{ entry.category }}</td><td>{{ entry.count }}</td><td class="expense-print-amount">{{ formatCurrency(entry.amount) }}</td><td class="expense-print-amount">{{ formatCurrency(entry.deductibleTax) }}</td>
            </tr>
            <tr v-if="!typeTotals.length"><td colspan="4">暂无费用明细</td></tr>
          </tbody>
        </table>
      </article>

      <article v-for="(sheet, index) in sheets" :key="index" class="expense-claim-print-attachment" :aria-label="sheet.taxCopy ? '抵扣税额票据附加打印' : '报销票据及附件'">
        <header class="expense-claim-print-header">
          <div><h1>{{ printClaim.company }}</h1><h2>{{ sheet.taxCopy ? "抵扣税额票据（附加打印）" : printClaim.documentType || "普通报销单" }}</h2></div>
          <div><span>凭证编号</span><strong>{{ printClaim.claimNumber }}</strong></div>
        </header>
        <div class="expense-claim-print-slots">
          <div v-for="(file, slot) in sheet.files" :key="slot" class="expense-claim-print-file">
            <p class="expense-claim-print-file-category">{{ file.category }}</p>
            <img v-if="file.image" :src="file.image" :alt="file.name" />
            <div v-else class="expense-claim-print-unavailable"><strong>{{ file.name }}</strong><span>{{ file.reason }}</span></div>
          </div>
        </div>
      </article>
    </section>
  </Teleport>
</template>

<style>
.expense-claim-print-output { display: none; }
@media print {
  @page expense-voucher {
    size: A4 portrait;
    margin: 18mm 10mm 12mm 17mm;
    @bottom-right { content: counter(page); color: #222; font-size: 7pt; }
  }
  @page expense-voucher:first {
    @top-left-corner {
      content: "装订线"; color: #888; font-size: 7pt;
      text-align: center; vertical-align: middle; transform: rotate(-45deg);
    }
  }
  html:has(body.expense-printing-claim),
  body.expense-printing-claim { background: #fff !important; }
  body.expense-printing-claim > *:not(.expense-claim-print-output) { display: none !important; }
  body.expense-printing-claim > .expense-claim-print-output {
    --voucher-ink: #111;
    --voucher-muted: #555;
    --voucher-rule: .22mm solid var(--voucher-ink);
    --voucher-heading-fill: #d9d9d9;
    --voucher-body-size: 8pt;
    --voucher-label-size: 7pt;
    --voucher-row-inset: 2.6mm 1.8mm;
    --voucher-header-height: 15mm;
    display: block !important;
    page: expense-voucher;
    color: var(--voucher-ink);
    font: var(--voucher-body-size)/1.5 "SimSun", "Songti SC", "Noto Serif CJK SC", "WenQuanYi Zen Hei", serif;
    font-variant-numeric: tabular-nums;
    print-color-adjust: exact;
    -webkit-print-color-adjust: exact;
  }
  .expense-claim-print-summary { position: relative; padding-top: 2mm; }
  .expense-claim-print-header {
    display: flex; align-items: end; justify-content: space-between; gap: 6mm;
    min-height: var(--voucher-header-height); padding-bottom: 2mm;
    border-bottom: .35mm solid var(--voucher-ink); break-inside: avoid;
  }
  .expense-claim-print-header h1, .expense-claim-print-header h2 {
    margin: 0; font-size: 10.5pt; font-weight: 400; line-height: 1.8;
  }
  .expense-claim-print-header > div:last-child { display: grid; gap: 1.2mm; width: 59mm; }
  .expense-claim-print-header span { color: var(--voucher-muted); }
  .expense-claim-print-header strong { font-size: 10pt; font-weight: 400; overflow-wrap: anywhere; }
  .expense-claim-print-table { width: 100%; border-collapse: collapse; table-layout: fixed; margin: 0; }
  .expense-claim-print-table tr { break-inside: avoid; }
  .expense-claim-print-table thead { display: table-header-group; background: var(--voucher-heading-fill); }
  .expense-claim-print-table thead th { color: var(--voucher-muted); font-size: var(--voucher-label-size); font-weight: 400; }
  .expense-claim-print-table th, .expense-claim-print-table td {
    padding: var(--voucher-row-inset); border-bottom: var(--voucher-rule);
    text-align: left; vertical-align: middle; overflow-wrap: anywhere;
  }
  .expense-claim-print-table th { font-size: var(--voucher-label-size); font-weight: 400; }
  .expense-print-label { margin-right: 2.5mm; color: var(--voucher-muted); font-size: var(--voucher-label-size); }
  .expense-claim-print-base td + td { border-left: var(--voucher-rule); }
  .expense-claim-print-table .expense-print-amount { text-align: right; white-space: nowrap; }
  .expense-print-category-column { width: 44%; }
  .expense-print-count-column { width: 22%; }
  .expense-print-money-column { width: 17%; }
  .expense-claim-print-totals { break-inside: avoid; }
  .expense-claim-print-totals th, .expense-claim-print-totals td { padding-left: 1mm; padding-right: 1mm; }
  .expense-claim-print-totals td { white-space: nowrap; }
  .expense-print-signatures td + td { border-left: var(--voucher-rule); }
  .expense-claim-print-attachment {
    break-before: page; break-inside: avoid; box-sizing: border-box;
    display: grid; grid-template-rows: auto minmax(0, 1fr);
    height: 266mm; padding-top: 2mm;
  }
  .expense-claim-print-slots {
    display: grid; grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 8mm; padding: 9mm 15mm 12mm;
  }
  .expense-claim-print-file { display: grid; grid-template-rows: auto minmax(0, 1fr); place-items: center; min-height: 0; min-width: 0; }
  .expense-claim-print-file-category { margin: 0; color: var(--voucher-muted); font-size: var(--voucher-label-size); justify-self: start; }
  .expense-claim-print-file img { display: block; width: 100%; height: 100%; min-height: 0; object-fit: contain; }
  .expense-claim-print-unavailable {
    display: grid; gap: 2mm; width: 100%; padding: 6mm; text-align: center; border: .25mm dashed #888;
    overflow-wrap: anywhere;
  }
}
</style>
