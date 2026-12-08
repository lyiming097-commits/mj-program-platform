import { INVOICE_TYPE_OPTIONS } from "./invoiceTax.js";

const invoiceTypes = new Map(INVOICE_TYPE_OPTIONS
  .filter(type => type !== "其他票据")
  .map(type => [type.normalize("NFKC"), type]));

export async function inspectInvoiceBatch(entries, recognize, { isCurrent = () => true, onProgress } = {}) {
  const receipts = [];
  let batchType = "";
  let unidentified = null;
  for (const entry of entries) {
    if (!isCurrent()) return null;
    let result, error;
    try {
      result = await recognize(entry);
    } catch (reason) {
      error = reason instanceof Error ? reason.message : "票据识别失败，请手工填写";
    }
    if (!isCurrent()) return null;
    receipts.push({ entry, result, error });
    onProgress?.(receipts.length);
    const type = result?.status === "failed" ? "" : invoiceTypes.get(String(result?.fields?.invoiceType || "").normalize("NFKC").trim());
    if (!type) unidentified ||= entry;
    else if (batchType && type !== batchType) {
      return { receipts: [], error: `同一批只能上传一种票证。本批包含「${batchType}」和「${type}」，请按票种分开上传。` };
    } else {
      batchType = type;
    }
  }
  if (entries.length > 1 && unidentified) {
    return { receipts: [], error: `无法确认「${unidentified.name}」的票种，请单独上传该文件，或换用清晰的票据。` };
  }
  return { receipts, error: "" };
}
