export const CUSTOM_PRODUCT_COVER_ACCEPT = "image/jpeg,image/png,image/webp,image/gif";
export const CUSTOM_PRODUCT_COVER_MAX_BYTES = 30 * 1024 * 1024;

const CUSTOM_PRODUCT_COVER_TYPES = new Set(CUSTOM_PRODUCT_COVER_ACCEPT.split(","));
const CUSTOM_PRODUCT_COVER_EXTENSIONS = new Set(["jpg", "jpeg", "png", "webp", "gif"]);

export function customProductKindLabel(kind) {
  if (kind === "domain") return "产品域";
  if (kind === "product") return "产品";
  return "目录";
}

export function formatCustomProductFileSize(bytes) {
  const size = Number(bytes || 0);
  if (size < 1024 * 1024) return `${Math.max(1, Math.ceil(size / 1024))} KB`;
  return `${(size / (1024 * 1024)).toFixed(size >= 10 * 1024 * 1024 ? 0 : 1)} MB`;
}

export function validateCustomProductCover(file) {
  if (!file) return "请选择封面图片";
  if (Number(file.size || 0) > CUSTOM_PRODUCT_COVER_MAX_BYTES) return "产品封面不能超过30MB";
  const type = String(file.type || "").trim().toLowerCase();
  const extension = String(file.name || "").split(".").pop()?.toLowerCase() || "";
  if ((type && !CUSTOM_PRODUCT_COVER_TYPES.has(type)) || (!type && !CUSTOM_PRODUCT_COVER_EXTENSIONS.has(extension))) {
    return "产品封面必须是 JPEG、PNG、WEBP 或 GIF 图片";
  }
  return "";
}

export function customProductPreview(form, target, coverUrl) {
  return {
    productSource: "custom",
    customProductId: Number(target?.id) || null,
    name: String(form?.name || "").trim(),
    abbr: String(form?.abbreviation || "").trim(),
    model: String(form?.model || "").trim(),
    kingdeeCode: String(form?.internalCode || "").trim(),
    brand: String(form?.brand || "").trim(),
    lifecycle: String(form?.lifecycle || "").trim(),
    isActive: target?.effectiveActive !== false,
    isHistorical: target?.active === false,
    hasCoverImage: Boolean(coverUrl),
    coverThumbnailUrl: coverUrl || "",
  };
}
