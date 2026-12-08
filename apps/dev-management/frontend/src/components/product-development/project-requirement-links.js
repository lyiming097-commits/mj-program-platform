import {
  requirementCardProduct,
  requirementCardProductLabel,
} from "./requirement-card-content.js";
import { buildRequirementProductPreview } from "./requirement-product-preview.js";

const FALLBACK_PENDING_REVIEW_STAGE = "待审核";
const FALLBACK_REJECTED_STAGE = "已驳回";

function text(value) {
  return String(value ?? "").trim();
}

function searchTokens(query) {
  return text(query)
    .toLowerCase()
    .split(/[\s/／>＞|｜·•、，,；;]+/u)
    .filter(Boolean);
}

export function projectRequirementLinkable(requirement, workflow = {}) {
  const stage = String(requirement?.stage || "").trim();
  const pendingReviewStage = workflow.pendingReviewStage || FALLBACK_PENDING_REVIEW_STAGE;
  const rejectedStage = workflow.rejectedStage || FALLBACK_REJECTED_STAGE;
  return stage !== pendingReviewStage && stage !== rejectedStage;
}

export function projectRequirementSearchValues(requirement, catalogProducts = [], extraValues = []) {
  const item = requirement || {};
  const preview = buildRequirementProductPreview(item, catalogProducts);
  const customProduct = item.customProduct || {};
  const productPath = Array.isArray(item.productPath)
    ? item.productPath.map((entry) => text(entry?.name ?? entry)).filter(Boolean)
    : [];

  return [
    item.id,
    item.requirementNo,
    item.title,
    item.customer,
    item.priority,
    item.requirementType,
    item.source,
    item.owner,
    item.ownerUserId,
    item.stage,
    item.productDomain,
    item.productCategoryA,
    item.productCategoryB,
    item.product,
    item.productKingdeeCode,
    item.productArchiveId,
    item.customTreeId,
    item.customScopeNodeId,
    item.productSource === "custom" ? "自定义产品树" : "产品档案",
    ...productPath,
    productPath.join(" / "),
    requirementCardProduct(item, catalogProducts),
    requirementCardProductLabel(item, catalogProducts),
    preview?.name,
    preview?.abbr,
    preview?.model,
    preview?.brand,
    preview?.kingdeeCode,
    preview?.lifecycle,
    customProduct.name,
    customProduct.abbr,
    customProduct.abbreviation,
    customProduct.model,
    customProduct.brand,
    customProduct.kingdeeCode,
    customProduct.internalCode,
    customProduct.lifecycle,
    ...extraValues,
  ].map(text).filter(Boolean);
}

export function projectRequirementMatchesSearch(
  requirement,
  query,
  catalogProducts = [],
  extraValues = [],
) {
  const tokens = searchTokens(query);
  if (!tokens.length) return true;
  const searchableText = projectRequirementSearchValues(
    requirement,
    catalogProducts,
    extraValues,
  ).join("\n").toLowerCase();
  return tokens.every((token) => searchableText.includes(token));
}
