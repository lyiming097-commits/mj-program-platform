import { buildRequirementProductPreview } from "./requirement-product-preview.js";
import { requirementRichTextSummary } from "./requirement-rich-text.js";

function text(value) {
  return String(value ?? "").trim();
}

const requirementDescriptionCache = new WeakMap();

export function requirementCardDescription(item) {
  if (!item || typeof item !== "object") return requirementRichTextSummary(item?.description);
  const source = String(item.description ?? "");
  const cached = requirementDescriptionCache.get(item);
  if (cached?.source === source) return cached.summary;
  const summary = requirementRichTextSummary(source);
  requirementDescriptionCache.set(item, { source, summary });
  return summary;
}

export function requirementCardProduct(item, catalogProducts = []) {
  const preview = buildRequirementProductPreview(item, catalogProducts);
  if (preview) {
    return [text(preview.abbr) || text(preview.name), text(preview.model)]
      .filter(Boolean)
      .join(" ") || "未指定产品归属";
  }

  const productPath = Array.isArray(item?.productPath)
    ? item.productPath.map((entry) => text(entry?.name ?? entry)).filter(Boolean)
    : [];
  if (productPath.length) return productPath.join(" / ");

  return [
    item?.productDomain,
    item?.productCategoryA,
    item?.productCategoryB,
    item?.levelFour,
    item?.product,
  ].map(text).filter(Boolean).join(" / ") || "未指定产品归属";
}

export function requirementCardProductLabel(item, catalogProducts = []) {
  if (requirementCardProduct(item, catalogProducts) === "未指定产品归属") return "产品归属";
  return ["product", "customProduct"].includes(text(item?.productScopeLevel))
    ? "关联产品"
    : "目录范围";
}
