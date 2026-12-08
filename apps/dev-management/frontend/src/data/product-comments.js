export const PRODUCT_COMMENT_POLL_INTERVAL_MS = 60_000;

export function productCommentKey(productSource, productId) {
  const source = productSource === "custom" ? "custom" : "archive";
  const id = Number(productId);
  return Number.isInteger(id) && id > 0 ? `${source}:${id}` : "";
}

export function productCommentTargetForNode(node = {}) {
  if (node?.kind !== "product") return null;
  const productSource = node.productSource === "custom"
    || node.product?.productSource === "custom"
    ? "custom"
    : "archive";
  const productId = productSource === "custom"
    ? Number(node.customScopeNodeId || node.rawNodeId || node.product?.customProductId || node.product?.id)
    : Number(node.productArchiveId || node.product?.productArchiveId);
  const key = productCommentKey(productSource, productId);
  return key ? { key, productSource, productId } : null;
}

export function productCommentTotalForTree(root, countMap = {}) {
  const seen = new Set();
  let total = 0;

  function visit(node) {
    if (!node) return;
    const target = productCommentTargetForNode(node);
    if (target && !seen.has(target.key)) {
      seen.add(target.key);
      total += Math.max(0, Number(countMap?.[target.key]?.count) || 0);
    }
    for (const child of Array.isArray(node.catalogChildren) ? node.catalogChildren : []) {
      visit(child);
    }
  }

  visit(root);
  return total;
}

export function productCommentBadgeText(count) {
  const normalized = Math.max(0, Number(count) || 0);
  return normalized > 99 ? "99+" : String(normalized);
}

export function productCommentCountMap(items = []) {
  const result = {};
  for (const item of Array.isArray(items) ? items : []) {
    const key = productCommentKey(item?.productSource, item?.productId);
    if (key) {
      result[key] = {
        count: Math.max(0, Number(item?.count) || 0),
        ...(item.matchedCount === undefined ? {} : { matchedCount: Math.max(0, Number(item.matchedCount) || 0) }),
        revision: String(item?.revision || ""),
      };
    }
  }
  return result;
}

export function normalizeProductCommentAcceptors(item = {}) {
  const legacyAcceptor = (
    item.acceptedByUserId
    || item.acceptedByName
    || item.acceptedAt
  ) ? [{
    userId: item.acceptedByUserId,
    name: item.acceptedByName,
    acceptedAt: item.acceptedAt,
  }] : [];
  return (Array.isArray(item.acceptors) ? item.acceptors : legacyAcceptor).map(
    (acceptor) => ({
      userId: String(acceptor?.userId || ""),
      name: String(acceptor?.name || acceptor?.userId || "未知受理人"),
      acceptedAt: String(acceptor?.acceptedAt || ""),
    }),
  );
}

export function mergeProductComments(...groups) {
  const comments = new Map();
  for (const group of groups) {
    for (const item of Array.isArray(group) ? group : []) {
      const id = Number(item?.id);
      if (id > 0) comments.set(id, item);
    }
  }
  return [...comments.values()].sort((left, right) => {
    const time = String(left.createdAt || "").localeCompare(String(right.createdAt || ""));
    return time || Number(left.id) - Number(right.id);
  });
}
