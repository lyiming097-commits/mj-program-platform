const REQUIREMENT_RICH_TEXT_TAG_PATTERN = /<\/?(?:a|b|blockquote|br|code|div|em|h2|h3|i|img|li|ol|p|pre|span|strong|u|ul)\b[^>]*>/iu;
const HTML_TAG_PATTERN = /<\/?[a-z][^>]*>/iu;
const HTML_ENTITY_PATTERN = /&(?:#\d+|#x[\da-f]+|[a-z][a-z\d]+);/iu;

function isRichTextDocument(value) {
  return REQUIREMENT_RICH_TEXT_TAG_PATTERN.test(value) || HTML_ENTITY_PATTERN.test(value);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function plainTextAsHtml(value) {
  return escapeHtml(value).replace(/\r\n?|\n/gu, "<br>");
}

function sanitizedHtml(value, sanitizer) {
  return typeof sanitizer === "function" ? sanitizer(value) : plainTextAsHtml(value);
}

export function requirementRichTextForEditor(value, sanitize = null) {
  const source = String(value ?? "");
  if (!source) return "";
  if (isRichTextDocument(source)) return sanitizedHtml(source, sanitize);
  return plainTextAsHtml(source);
}

export function sanitizeRequirementRichText(value, sanitize = null) {
  const source = String(value ?? "");
  if (!source || !isRichTextDocument(source)) return source;
  return sanitizedHtml(source, sanitize);
}

export function requirementRichTextHtml(value, sanitize = null) {
  const source = String(value ?? "");
  if (!source) return "";
  if (isRichTextDocument(source)) return sanitizedHtml(source, sanitize);
  return plainTextAsHtml(source);
}

function decodeBasicEntities(value) {
  return String(value ?? "")
    .replace(/&#(\d+);/gu, (_, code) => String.fromCodePoint(Number(code)))
    .replace(/&#x([\da-f]+);/giu, (_, code) => String.fromCodePoint(Number.parseInt(code, 16)))
    .replace(/&nbsp;/giu, " ")
    .replace(/&lt;/giu, "<")
    .replace(/&gt;/giu, ">")
    .replace(/&quot;/giu, '"')
    .replace(/&#39;|&apos;/giu, "'")
    .replace(/&amp;/giu, "&");
}

function fallbackPlainText(value) {
  return String(value ?? "")
    .replace(/<(script|style|iframe|object|embed)\b[^>]*>[\s\S]*?<\/\1\s*>/giu, " ")
    .replace(/<img\b[^>]*>/giu, " [图片] ")
    .replace(/<br\s*\/?\s*>/giu, " ")
    .replace(/<\/(?:p|div|li|blockquote|pre|h[1-6])\s*>/giu, " ")
    .replace(/<[^>]*>/gu, " ");
}

export function requirementRichTextSummary(value) {
  const source = String(value ?? "").trim();
  if (!source) return "";
  if (!isRichTextDocument(source) && !HTML_TAG_PATTERN.test(source)) return source.trim();
  let plain = decodeBasicEntities(fallbackPlainText(source));
  if (typeof document !== "undefined" && document.createElement) {
    const template = document.createElement("template");
    template.innerHTML = source;
    template.content.querySelectorAll("script,style,iframe,object,embed,portal").forEach((node) => node.remove());
    template.content.querySelectorAll("img").forEach((image) => image.replaceWith(document.createTextNode(" [图片] ")));
    plain = template.content.textContent || "";
  }
  return String(plain ?? "").replace(/\s+/gu, " ").trim();
}
