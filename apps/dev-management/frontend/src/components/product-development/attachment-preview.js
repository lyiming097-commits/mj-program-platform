const IMAGE_EXTENSIONS = new Set(["avif", "bmp", "gif", "ico", "jpeg", "jpg", "png", "svg", "webp"]);
const AUDIO_EXTENSIONS = new Set(["aac", "flac", "m4a", "mp3", "oga", "ogg", "wav"]);
const VIDEO_EXTENSIONS = new Set(["m4v", "mov", "mp4", "ogv", "webm"]);
const SPREADSHEET_EXTENSIONS = new Set(["csv", "xlsx"]);
const HTML_EXTENSIONS = new Set(["htm", "html"]);
const TEXT_EXTENSIONS = new Set([
  "c", "conf", "cpp", "css", "env", "go", "h", "hpp", "ini", "java", "js", "json",
  "jsx", "log", "md", "properties", "py", "rb", "rs", "sh", "sql", "toml", "ts", "tsx", "txt",
  "vue", "xml", "yaml", "yml",
]);

export const OFFICE_PREVIEW_LIMIT = 20 * 1024 * 1024;
export const TEXT_PREVIEW_LIMIT = 5 * 1024 * 1024;
export const SHEET_ROW_LIMIT = 500;
export const SHEET_COLUMN_LIMIT = 80;

export function attachmentName(attachment = {}) {
  return String(attachment?.name || attachment?.originalName || attachment?.file?.name || "未命名附件");
}

export function attachmentExtension(attachment = {}) {
  const name = attachmentName(attachment);
  const match = name.toLowerCase().match(/\.([^.]+)$/);
  return match ? match[1] : "";
}

export function attachmentContentType(attachment = {}) {
  return String(attachment?.contentType || attachment?.type || attachment?.file?.type || "")
    .split(";", 1)[0]
    .trim()
    .toLowerCase();
}

export function attachmentSize(attachment = {}) {
  return Number(attachment?.size ?? attachment?.sizeBytes ?? attachment?.file?.size ?? 0) || 0;
}

export function attachmentPreviewKind(attachment = {}) {
  const contentType = attachmentContentType(attachment);
  const extension = attachmentExtension(attachment);

  if (contentType === "application/pdf" || extension === "pdf") return "pdf";
  if (contentType.startsWith("image/") || IMAGE_EXTENSIONS.has(extension)) return "image";
  if (contentType.startsWith("audio/") || AUDIO_EXTENSIONS.has(extension)) return "audio";
  if (contentType.startsWith("video/") || VIDEO_EXTENSIONS.has(extension)) return "video";
  if (contentType === "text/html" || HTML_EXTENSIONS.has(extension)) return "html";
  if (
    extension === "docx"
    || contentType === "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
  ) return "docx";
  if (
    SPREADSHEET_EXTENSIONS.has(extension)
    || contentType === "text/csv"
    || contentType === "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
  ) return "spreadsheet";
  if (contentType.startsWith("text/") || TEXT_EXTENSIONS.has(extension)) return "text";
  return "unsupported";
}

export function attachmentPreviewUrl(attachment = {}) {
  return String(attachment?.previewUrl || attachment?.downloadUrl || attachment?.url || "");
}

export function attachmentDownloadUrl(attachment = {}) {
  return String(attachment?.downloadUrl || attachment?.url || attachment?.previewUrl || "");
}

export function attachmentFile(attachment = {}) {
  if (attachment instanceof Blob) return attachment;
  return attachment?.file instanceof Blob ? attachment.file : null;
}

export function attachmentNativeDownloadUrl(attachment, apiBaseUrl) {
  const url = attachmentDownloadUrl(attachment);
  if (!url) return "";
  try {
    return new URL(url, apiBaseUrl).toString();
  } catch {
    return "";
  }
}

export function downloadAttachmentFile(attachment, apiBaseUrl) {
  const blob = attachmentFile(attachment);
  const objectUrl = blob ? URL.createObjectURL(blob) : "";
  const downloadUrl = objectUrl || attachmentNativeDownloadUrl(attachment, apiBaseUrl);
  if (!downloadUrl) throw new Error("附件下载地址不存在");
  const link = document.createElement("a");
  link.href = downloadUrl;
  link.download = attachmentName(attachment);
  if (!blob) {
    link.target = "_blank";
    link.rel = "noopener";
  }
  link.style.display = "none";
  document.body.appendChild(link);
  link.click();
  link.remove();
  if (objectUrl) window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

export function formatAttachmentSize(value) {
  const size = Number(value || 0);
  if (!size) return "0 B";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(size < 10 * 1024 ? 1 : 0)} KB`;
  return `${(size / (1024 * 1024)).toFixed(size < 10 * 1024 * 1024 ? 1 : 0)} MB`;
}

export function previewLimitMessage(kind, size) {
  if (["docx", "spreadsheet", "html"].includes(kind) && size > OFFICE_PREVIEW_LIMIT) {
    return "文件超过 20MB，暂不进行在线解析，请下载后查看";
  }
  if (kind === "text" && size > TEXT_PREVIEW_LIMIT) {
    return "文本文件超过 5MB，暂不进行在线解析，请下载后查看";
  }
  return "";
}

export function preferredPreviewMime(kind, attachment = {}) {
  const contentType = attachmentContentType(attachment);
  if (contentType && contentType !== "application/octet-stream") return contentType;
  if (kind === "pdf") return "application/pdf";
  if (kind === "image") return `image/${attachmentExtension(attachment) === "jpg" ? "jpeg" : attachmentExtension(attachment)}`;
  if (kind === "audio") return `audio/${attachmentExtension(attachment)}`;
  if (kind === "video") return `video/${attachmentExtension(attachment)}`;
  return contentType || "application/octet-stream";
}
