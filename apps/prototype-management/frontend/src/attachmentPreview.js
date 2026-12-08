// Adapted from this App's migrated software requirement attachment preview helpers.
const IMAGE_EXTENSIONS = new Set(["avif", "bmp", "gif", "ico", "jpeg", "jpg", "png", "svg", "webp"]);
const SPREADSHEET_EXTENSIONS = new Set(["csv", "xls", "xlsx"]);
const HTML_EXTENSIONS = new Set(["htm", "html"]);
const TEXT_EXTENSIONS = new Set([
  "c", "conf", "cpp", "css", "env", "go", "h", "hpp", "ini", "java", "js", "json",
  "jsx", "log", "md", "properties", "py", "rb", "rs", "sh", "sql", "toml", "ts", "tsx", "txt",
  "vue", "xml", "yaml", "yml",
]);

export const OFFICE_PREVIEW_LIMIT = 500 * 1024 * 1024;
export const TEXT_PREVIEW_LIMIT = 125 * 1024 * 1024;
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
  if ((attachment.storageType || attachment.storage_type) === "folder") return "folder";
  const contentType = attachmentContentType(attachment);
  const extension = attachmentExtension(attachment);

  // A known extension wins over a generic or incorrect upload MIME.
  if (["doc", "ppt", "pptx", "zip"].includes(extension)) return "unsupported";
  if (HTML_EXTENSIONS.has(extension)) return "html";
  if (["mp4", "webm", "mov"].includes(extension)) return "video";
  if (extension === "pdf") return "pdf";
  if (IMAGE_EXTENSIONS.has(extension)) return "image";
  if (extension === "docx") return "docx";
  if (SPREADSHEET_EXTENSIONS.has(extension)) return "spreadsheet";
  if (TEXT_EXTENSIONS.has(extension)) return "text";
  if (contentType === "text/html") return "html";
  if (contentType.startsWith("video/")) return "video";
  if (contentType === "application/pdf") return "pdf";
  if (contentType.startsWith("image/")) return "image";
  if (contentType === "application/vnd.openxmlformats-officedocument.wordprocessingml.document") return "docx";
  if (["text/csv", "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"].includes(contentType)) return "spreadsheet";
  if (contentType.startsWith("text/") || contentType === "application/json") return "text";
  return "unsupported";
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
    return `文件超过 ${OFFICE_PREVIEW_LIMIT / 1024 / 1024}MB，暂不进行在线解析，请下载后查看`;
  }
  if (kind === "text" && size > TEXT_PREVIEW_LIMIT) {
    return `文本文件超过 ${TEXT_PREVIEW_LIMIT / 1024 / 1024}MB，暂不进行在线解析，请下载后查看`;
  }
  return "";
}

export function preferredPreviewMime(kind, attachment = {}) {
  const contentType = attachmentContentType(attachment);
  if (kind === "pdf") return "application/pdf";
  if (kind === "video") return ({ mp4: "video/mp4", webm: "video/webm", mov: "video/quicktime" })[attachmentExtension(attachment)] || contentType;
  if (kind === "image") {
    const extension = attachmentExtension(attachment);
    const imageMime = { jpg: "image/jpeg", svg: "image/svg+xml", ico: "image/x-icon" };
    if (IMAGE_EXTENSIONS.has(extension)) return imageMime[extension] || `image/${extension}`;
    if (contentType.startsWith("image/")) return contentType;
  }
  return contentType || "application/octet-stream";
}

export function canPreviewAttachment(attachment = {}) {
  return ["folder", "image", "pdf", "text", "docx", "spreadsheet", "html", "video"].includes(attachmentPreviewKind(attachment));
}

export function decodeAttachmentText(bytes) {
  const view = new Uint8Array(bytes);
  if (view[0] === 0xff && view[1] === 0xfe) return new TextDecoder("utf-16le").decode(bytes);
  if (view[0] === 0xfe && view[1] === 0xff) return new TextDecoder("utf-16be").decode(bytes);
  try { return new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
  catch { return new TextDecoder("gb18030").decode(bytes); }
}
