export const MAX_ATTACHMENT_UPLOAD_BYTES = 500 * 1024 * 1024;
export const ATTACHMENT_UPLOAD_TIMEOUT_MS = 30 * 60 * 1000;

export function attachmentUploadError(file) {
  if (Number(file?.size || 0) <= MAX_ATTACHMENT_UPLOAD_BYTES) return "";
  const name = String(file?.name || "附件");
  return `${name} 超过 500MB`;
}

export function acceptedAttachmentFiles(files, onError = () => {}) {
  return Array.from(files || []).filter((file) => {
    const error = attachmentUploadError(file);
    if (!error) return true;
    onError(error, file);
    return false;
  });
}

export function clipboardAttachmentFiles(clipboardData) {
  const files = Array.from(clipboardData?.files || []);
  if (files.length) return files;

  return Array.from(clipboardData?.items || []).flatMap((item) => {
    if (item?.kind !== "file" || typeof item.getAsFile !== "function") return [];
    const file = item.getAsFile();
    return file ? [file] : [];
  });
}

export function isTextEditingTarget(target) {
  if (!target || target.nodeType !== 1) return false;
  if (
    target.isContentEditable
    || target.closest?.("textarea, [role='textbox'], [contenteditable]:not([contenteditable='false'])")
  ) return true;
  const input = target.closest?.("input");
  return Boolean(input && ["text", "search", "url", "tel", "email", "password", "number"].includes(
    String(input.type || "text").toLowerCase(),
  ));
}
