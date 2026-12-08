import { onBeforeUnmount } from "vue";

import { isImageAttachment } from "@/utils/attachmentFiles";

export function useAttachmentUrls() {
  const localUrls = new Map();

  function localUrl(entry) {
    const file = entry?.file;
    if (typeof Blob === "undefined" || !(file instanceof Blob)) return "";
    if (!localUrls.has(file)) localUrls.set(file, URL.createObjectURL(file));
    return localUrls.get(file);
  }

  function previewUrl(entry) {
    if (entry?.previewUrl) return entry.previewUrl;
    const local = localUrl(entry);
    if (local) return local;
    if (isImageAttachment(entry) && entry?.url) return `${entry.url}${entry.url.includes("?") ? "&" : "?"}inline=1`;
    return "";
  }

  function downloadUrl(entry) {
    return entry?.url || localUrl(entry);
  }

  onBeforeUnmount(() => {
    localUrls.forEach((url) => URL.revokeObjectURL(url));
    localUrls.clear();
  });

  return { downloadUrl, isImageAttachment, previewUrl };
}
