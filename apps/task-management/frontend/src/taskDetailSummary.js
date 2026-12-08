import { richTextToPlainText } from "@platform-ui";

export function taskDetailSummary(task = {}) {
  if (task.detailsRedacted === true || task.canViewDetails === false
    || task.isProjectionContext === true || task.projectionRole === "context") return null;

  const html = String(task.detailHtml ?? task.detail_html ?? "");
  let hasImage = false;
  // Remove image payloads before parsing; the card only needs one image marker.
  const textHtml = html.replace(/<img\b[^>]*>/giu, () => {
    hasImage = true;
    return " ";
  }).replace(/<br\b[^>]*>|<\/(?:p|div|li|h[1-6]|blockquote|pre)>/giu, " ");
  let text = (html.trim()
    ? richTextToPlainText(textHtml)
    : String(task.detailText ?? task.detail_text ?? ""));
  // Workspace responses omit HTML and represent every image as [图片].
  if (!html.trim()) {
    text = text.replace(/\[图片\]|【图片】/gu, () => {
      hasImage = true;
      return " ";
    });
  }
  text = text.replace(/\s+/gu, " ").trim();
  return hasImage || text ? { text, hasImage } : null;
}
