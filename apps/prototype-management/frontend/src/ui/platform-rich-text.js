// App-local adaptation of platform-ui/platform-rich-text.js; shared limits remain unchanged.
const ALLOWED_RICH_TEXT_TAGS = new Set([
  "A",
  "B",
  "BLOCKQUOTE",
  "BR",
  "CODE",
  "DIV",
  "EM",
  "H2",
  "H3",
  "I",
  "IMG",
  "LI",
  "OL",
  "P",
  "PRE",
  "SPAN",
  "STRONG",
  "U",
  "UL",
]);

const SAFE_IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/gif", "image/webp"]);
const MAX_PASTED_IMAGE_FILE_SIZE = 40 * 1024 * 1024;
const MAX_INLINE_IMAGE_DATA_URL_LENGTH = Math.ceil(MAX_PASTED_IMAGE_FILE_SIZE / 3) * 4 + 32;

function normalizedText(value) {
  return String(value ?? "").trim();
}

function isSafeLink(value) {
  const href = normalizedText(value);
  return !href || /^(https?:|mailto:|tel:|\/|#)/i.test(href);
}

function isSafeImageSource(value) {
  const source = normalizedText(value);
  return source.length <= MAX_INLINE_IMAGE_DATA_URL_LENGTH
    && /^data:image\/(?:png|jpeg|gif|webp);base64,[a-z0-9+/=]+$/i.test(source);
}

export function sanitizeRichHtml(value) {
  const raw = String(value || "");
  if (!raw || typeof document === "undefined") return raw;

  const template = document.createElement("template");
  template.innerHTML = raw;
  template.content.querySelectorAll("script,style,iframe,object,embed,link,meta").forEach((node) => node.remove());
  template.content.querySelectorAll("*").forEach((node) => {
    if (!ALLOWED_RICH_TEXT_TAGS.has(node.tagName)) {
      node.replaceWith(...node.childNodes);
      return;
    }
    const href = node.tagName === "A" ? node.getAttribute("href") || "" : "";
    const src = node.tagName === "IMG" ? node.getAttribute("src") || "" : "";
    [...node.attributes].forEach((attribute) => node.removeAttribute(attribute.name));
    if (node.tagName === "A" && isSafeLink(href) && href) {
      node.setAttribute("href", href);
      node.setAttribute("target", "_blank");
      node.setAttribute("rel", "noopener noreferrer");
    }
    if (node.tagName === "IMG") {
      if (!isSafeImageSource(src)) {
        node.remove();
        return;
      }
      node.setAttribute("src", src);
      node.setAttribute("alt", "");
      node.setAttribute("loading", "lazy");
    }
  });
  return template.innerHTML.trim();
}

export function richTextToPlainText(value) {
  const html = sanitizeRichHtml(value);
  if (!html || typeof document === "undefined") return normalizedText(html);
  const wrapper = document.createElement("div");
  wrapper.innerHTML = html;
  wrapper.querySelectorAll("img").forEach((image) => image.replaceWith(document.createTextNode("[图片]")));
  return normalizedText(wrapper.textContent).replace(/\s+/g, " ");
}

export function preparePastedImage(file) {
  return new Promise((resolve, reject) => {
    const type = String(file?.type || "").toLowerCase();
    if (!SAFE_IMAGE_TYPES.has(type)) {
      reject(new Error("仅支持 PNG、JPG、GIF 或 WebP 图片"));
      return;
    }
    if (Number(file?.size || 0) > MAX_PASTED_IMAGE_FILE_SIZE) {
      reject(new Error("图片不能超过 40 MB"));
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("图片读取失败，请重试"));
    reader.onload = () => {
      const source = String(reader.result || "");
      if (!isSafeImageSource(source)) {
        reject(new Error("图片读取失败，请重试"));
        return;
      }
      resolve(source);
    };
    reader.readAsDataURL(file);
  });
}
