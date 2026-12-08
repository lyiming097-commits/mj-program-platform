import { getDocument, GlobalWorkerOptions, version } from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

GlobalWorkerOptions.workerSrc = workerUrl;
const supportUrl = import.meta.env.BASE_URL + (import.meta.env.DEV ? "node_modules/pdfjs-dist/" : "assets/pdfjs-" + version + "/");

export function openExpenseAttachmentPdf(data) {
  return getDocument({
    data,
    useSystemFonts: true,
    isEvalSupported: false,
    cMapUrl: supportUrl + "cmaps/",
    cMapPacked: true,
    standardFontDataUrl: supportUrl + "standard_fonts/",
  });
}

export async function* renderExpenseAttachmentPdf(blob, signal) {
  const data = new Uint8Array(await blob.arrayBuffer());
  signal.throwIfAborted();
  const task = openExpenseAttachmentPdf(data);
  const destroy = () => task.destroy().catch(() => {});
  signal.addEventListener("abort", destroy, { once: true });
  const canvas = document.createElement("canvas");
  try {
    const pdf = await task.promise;
    for (let number = 1; number <= pdf.numPages; number += 1) {
      signal.throwIfAborted();
      const page = await pdf.getPage(number);
      const base = page.getViewport({ scale: 1 });
      const viewport = page.getViewport({ scale: 1700 / Math.max(base.width, base.height) });
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
      const image = await new Promise(resolve => canvas.toBlob(resolve, "image/png"));
      if (!image) throw new Error("票证页面未能生成");
      page.cleanup();
      yield { image, number, total: pdf.numPages };
    }
  } finally {
    canvas.width = canvas.height = 0;
    signal.removeEventListener("abort", destroy);
    if (!signal.aborted) await destroy();
  }
}
