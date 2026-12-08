import { apiFetchRaw, apiUpload } from "@/api";

const OCR_FILE_EXTENSIONS = new Set(["pdf", "ofd", "jpg", "jpeg", "png"]);

export function isInvoiceOcrFile(file) {
  const extension = String(file?.name || "").split(".").pop()?.toLowerCase() || "";
  return OCR_FILE_EXTENSIONS.has(extension);
}

export async function readInvoiceReceipt(entry) {
  if (entry.file instanceof File) return entry.file;
  const url = new URL(entry.url, window.location.origin);
  if (url.origin !== window.location.origin || !url.pathname.startsWith("/api/maijie-expense/")) {
    throw new Error("原始票据地址无效，请重新上传");
  }
  const response = await apiFetchRaw(url.pathname + url.search);
  return new File([await response.blob()], entry.name, { type: entry.type || "application/octet-stream" });
}

export function useInvoiceOcr() {
  async function recognizeInvoice(file) {
    const formData = new FormData();
    formData.append("file", file, file.name);
    return apiUpload("/api/maijie-expense/ocr/recognize", formData, { timeoutMs: 90000 });
  }

  return { recognizeInvoice };
}
