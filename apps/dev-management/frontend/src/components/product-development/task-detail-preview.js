import createDOMPurify from "dompurify";

const HTML_CONTENT_PATTERN = /<\/?[a-z][\s\S]*>/i;
const HTML_ENTITY_PATTERN = /&(?:#\d+|#x[\da-f]+|[a-z][a-z\d]+);/iu;
const RICH_MEDIA_SELECTOR = "img, video, audio, picture, svg, canvas, figure";
const BLOCK_SELECTOR = "p, div, li, section, article, header, footer, blockquote, pre, h1, h2, h3, h4, h5, h6";
const PROGRESS_ALLOWED_TAGS = [
  "p", "div", "br", "ul", "ol", "li", "strong", "b", "em", "i", "u", "s", "strike",
  "blockquote", "pre", "code", "a", "h1", "h2", "h3", "h4", "h5", "h6",
];
const PROGRESS_FORBIDDEN_TAGS = [
  "script", "style", "template", "noscript", "iframe", "object", "embed", "portal",
  "img", "video", "audio", "source", "track", "picture", "svg", "math", "canvas", "figure",
];
const DROP_WITH_CONTENT_PATTERN = /<(script|style|template|noscript|iframe|object|embed|portal|video|audio|picture|svg|math|canvas|figure)\b[^>]*>[\s\S]*?<\/\1\s*>/giu;
const ALLOWED_PROGRESS_TAG_SET = new Set(PROGRESS_ALLOWED_TAGS);

let purifierWindow = null;
let purifier = null;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function decodeBasicEntities(value) {
  return String(value || "")
    .replace(/&#(\d+);/gu, (_, code) => String.fromCodePoint(Number(code)))
    .replace(/&#x([\da-f]+);/giu, (_, code) => String.fromCodePoint(Number.parseInt(code, 16)))
    .replace(/&nbsp;/giu, " ")
    .replace(/&lt;/giu, "<")
    .replace(/&gt;/giu, ">")
    .replace(/&quot;/giu, '"')
    .replace(/&#39;|&apos;/giu, "'")
    .replace(/&amp;/giu, "&");
}

function fallbackProgressSanitize(value) {
  let source = String(value || "");
  let previous = "";
  while (source !== previous) {
    previous = source;
    source = source.replace(DROP_WITH_CONTENT_PATTERN, "");
  }
  source = source.replace(/<(?:img|source|track)\b[^>]*\/?\s*>/giu, "");
  return source.split(/(<[^>]*>)/gu).map((token) => {
    if (!token.startsWith("<")) return token;
    const match = token.match(/^<\s*(\/?)\s*([a-z\d]+)(?:\s[^>]*)?\/?\s*>$/iu);
    if (!match) return "";
    const [, closing, rawTag] = match;
    const tag = rawTag.toLowerCase();
    if (!ALLOWED_PROGRESS_TAG_SET.has(tag)) return "";
    if (tag === "br") return "<br>";
    return closing ? `</${tag}>` : `<${tag}>`;
  }).join("");
}

function resolvePurifier(documentRef) {
  const windowRef = documentRef?.defaultView || globalThis.window;
  if (!windowRef) return null;
  if (purifier && purifierWindow === windowRef) return purifier;
  purifierWindow = windowRef;
  purifier = typeof createDOMPurify.sanitize === "function"
    ? createDOMPurify
    : createDOMPurify(windowRef);
  return purifier;
}

function sanitizeHtml(value, config, { documentRef = globalThis.document, sanitizer } = {}) {
  const source = String(value || "");
  const activeSanitizer = sanitizer || resolvePurifier(documentRef);
  if (typeof activeSanitizer?.sanitize === "function") return activeSanitizer.sanitize(source, config);
  if (typeof activeSanitizer === "function") return activeSanitizer(source, config);
  return null;
}

function stripProgressMedia(value, documentRef = globalThis.document) {
  const source = String(value || "");
  if (!documentRef?.createElement) return fallbackProgressSanitize(source);
  // Parse clipboard HTML inertly: detached div images may still fire load/error events.
  const container = documentRef.createElement("template");
  container.innerHTML = source;
  container.content.querySelectorAll(PROGRESS_FORBIDDEN_TAGS.join(", ")).forEach((node) => node.remove());
  return container.innerHTML;
}

export function plainTextToRichHtml(value) {
  const source = String(value || "").trim();
  return source ? escapeHtml(source).replace(/\r?\n/gu, "<br>") : "";
}

function richTextInputHtml(value, { inputFormat = "auto" } = {}) {
  const source = String(value || "");
  if (inputFormat === "html") return source;
  if (inputFormat === "text") return plainTextToRichHtml(source);
  // Stored HTML can consist of a single text node: entities do not need tags.
  // Keep it encoded exactly once; never recursively decode historical content.
  if (HTML_CONTENT_PATTERN.test(source)) return source;
  if (HTML_ENTITY_PATTERN.test(source)) return source.replace(/\r?\n/gu, "<br>");
  return plainTextToRichHtml(source);
}

export function sanitizeTaskDetailHtml(value, options = {}) {
  const source = richTextInputHtml(value, options);
  if (!source) return "";
  return sanitizeHtml(source, {}, options) ?? fallbackProgressSanitize(source);
}

export function taskDetailHtml(value, options = {}) {
  return sanitizeTaskDetailHtml(value, options);
}

export function taskProgressSanitizerConfig() {
  return {
    ALLOWED_TAGS: [...PROGRESS_ALLOWED_TAGS],
    ALLOWED_ATTR: ["href", "title"],
    FORBID_TAGS: [...PROGRESS_FORBIDDEN_TAGS],
    ALLOW_UNKNOWN_PROTOCOLS: false,
  };
}

export function richTextPlainText(value, documentRef = globalThis.document) {
  const source = String(value || "");
  if (!source) return "";
  if (!HTML_CONTENT_PATTERN.test(source)) return decodeBasicEntities(source);
  if (!documentRef?.createElement) {
    return decodeBasicEntities(source
      .replace(/<br\s*\/?>/giu, " ")
      .replace(/<\/(?:p|div|li|blockquote|pre|h[1-6])\s*>/giu, " ")
      .replace(/<[^>]+>/gu, ""));
  }
  const container = documentRef.createElement("template");
  container.innerHTML = source;
  container.content.querySelectorAll("br").forEach((node) => node.replaceWith(documentRef.createTextNode(" ")));
  container.content.querySelectorAll(BLOCK_SELECTOR).forEach((node) => node.append(documentRef.createTextNode(" ")));
  return container.content.textContent || "";
}

export function sanitizeTaskProgressHtml(value, options = {}) {
  const html = richTextInputHtml(value, options);
  if (!html.trim()) return "";
  const mediaFreeHtml = stripProgressMedia(html, options.documentRef);
  const sanitized = (sanitizeHtml(mediaFreeHtml, taskProgressSanitizerConfig(), options) ?? fallbackProgressSanitize(mediaFreeHtml)).trim();
  return normalizePreviewText(richTextPlainText(sanitized, options.documentRef)) ? sanitized : "";
}

export function taskProgressHtml(value, options = {}) {
  return sanitizeTaskProgressHtml(value, options);
}

function normalizePreviewText(value) {
  return String(value || "").replace(/\s+/gu, " ").trim();
}

export function parseTaskDetailHtml(source, documentRef = globalThis.document) {
  if (!documentRef?.createElement) {
    return {
      text: richTextPlainText(source, documentRef),
      hasRichMedia: RICH_MEDIA_SELECTOR.split(", ").some((tag) => new RegExp(`<${tag}\\b`, "iu").test(String(source || ""))),
    };
  }
  const container = documentRef.createElement("template");
  container.innerHTML = String(source || "");
  container.content.querySelectorAll("script, style, template, noscript, iframe, object, embed").forEach((node) => node.remove());
  const hasRichMedia = Boolean(container.content.querySelector(RICH_MEDIA_SELECTOR));
  container.content.querySelectorAll("br").forEach((node) => node.replaceWith(documentRef.createTextNode(" ")));
  container.content.querySelectorAll(BLOCK_SELECTOR).forEach((node) => node.append(documentRef.createTextNode(" ")));
  return { text: container.content.textContent || "", hasRichMedia };
}

export function taskDetailPreview(value, parseHtml = parseTaskDetailHtml) {
  const source = String(value || "").trim();
  if (!source) {
    return { text: "暂无任务详情", fullText: "暂无任务详情", hasContent: false, hasRichMedia: false };
  }
  if (!HTML_CONTENT_PATTERN.test(source)) {
    const text = normalizePreviewText(richTextPlainText(source));
    return { text: text || "暂无任务详情", fullText: text || "暂无任务详情", hasContent: Boolean(text), hasRichMedia: false };
  }
  const parsed = parseHtml(source) || {};
  const fullText = normalizePreviewText(parsed.text);
  const hasRichMedia = Boolean(parsed.hasRichMedia);
  const text = fullText || (hasRichMedia ? "包含图文详情" : "暂无任务详情");
  return { text, fullText: fullText || text, hasContent: Boolean(fullText || hasRichMedia), hasRichMedia };
}

export function taskProgressPreview(value, parseHtml = parseTaskDetailHtml) {
  const source = String(value || "").trim();
  if (!source) return { text: "暂无进展", fullText: "暂无进展", hasContent: false };
  const parsed = HTML_CONTENT_PATTERN.test(source) ? parseHtml(source) || {} : { text: richTextPlainText(source) };
  const fullText = normalizePreviewText(parsed.text);
  return {
    text: fullText || "暂无进展",
    fullText: fullText || "暂无进展",
    hasContent: Boolean(fullText),
  };
}
