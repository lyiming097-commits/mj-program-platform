const PREVIEW_EXTENSION = /\.(pdf|png|jpe?g|jfif|gif|webp|bmp|avif|ico)$/i;

export function canPreviewNotificationAttachment(attachment) {
  if (attachment?.previewUrl) return true;
  const file = attachment?.file || attachment;
  return typeof Blob !== "undefined" && file instanceof Blob && PREVIEW_EXTENSION.test(file.name || "");
}
