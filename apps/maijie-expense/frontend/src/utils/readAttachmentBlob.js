import { apiFetchRaw } from "@/api";

// Local originals and authorized server attachments share the same read path.
export async function readAttachmentBlob(file, signal) {
  if (file?.available === false) throw new Error("原件已缺失，请重新上传");
  if (file?.file instanceof Blob) return file.file;
  const source = file?.url || file?.previewUrl;
  if (!source) throw new Error("无法读取这个附件，请重新上传");
  const response = await apiFetchRaw(source, {}, null, { signal, timeoutMs: 60_000 });
  if (signal?.aborted) {
    await response.body?.cancel();
    throw new DOMException("预览已关闭", "AbortError");
  }
  return response.blob();
}
