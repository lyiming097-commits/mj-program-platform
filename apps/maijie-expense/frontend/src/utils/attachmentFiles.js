const IMAGE_EXTENSIONS = new Set([".jpg", ".jpeg", ".png"]);

function extensionOf(name) {
  const match = String(name || "").toLowerCase().match(/(\.[^.]+)$/);
  return match?.[1] || "";
}

export function isImageAttachment(entry) {
  const mimeType = String(entry?.type || entry?.file?.type || "").toLowerCase();
  return ["image/jpeg", "image/png"].includes(mimeType) || IMAGE_EXTENSIONS.has(extensionOf(entry?.name || entry?.file?.name));
}

export function isPdfAttachment(entry) {
  const mimeType = String(entry?.type || entry?.file?.type || "").split(";", 1)[0].trim().toLowerCase();
  return mimeType === "application/pdf" || extensionOf(entry?.name || entry?.file?.name) === ".pdf";
}

export function formatAttachmentSize(size) {
  const bytes = Number(size || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 102.4) / 10} KB`;
  return `${Math.round(bytes / (1024 * 102.4)) / 10} MB`;
}

export function attachmentKey(entry, index) {
  if (entry?.id) return `server-${entry.id}`;
  return `local-${entry?.name || "file"}-${Number(entry?.size || 0)}-${index}`;
}
