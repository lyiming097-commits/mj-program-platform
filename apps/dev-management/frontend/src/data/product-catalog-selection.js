function text(value) {
  return String(value ?? "").trim();
}

function normalizedScope(scope = {}) {
  return {
    productArchiveId: Number(scope.productArchiveId) || null,
    productDomain: text(scope.productDomain),
    productCategoryA: text(scope.productCategoryA ?? scope.categoryA),
    productCategoryB: text(scope.productCategoryB ?? scope.categoryB),
    product: text(scope.product ?? scope.name),
    productKingdeeCode: text(scope.productKingdeeCode ?? scope.kingdeeCode),
  };
}

function pathLabel(parts) {
  return parts.map(text).filter(Boolean).join(" / ");
}

function uniqueOptions(products, createOption) {
  const options = new Map();
  products.forEach((product) => {
    const option = createOption(product);
    if (option.value && !options.has(option.value)) options.set(option.value, option);
  });
  return [...options.values()];
}

export function mergeProductCardOptions(products = [], selectedProduct = null, idField = "productArchiveId") {
  const items = [];
  const seen = new Set();
  const append = (product) => {
    const id = Number(product?.[idField]);
    if (!Number.isInteger(id) || id <= 0 || seen.has(id)) return;
    seen.add(id);
    items.push(product);
  };
  products.forEach(append);
  if (selectedProduct) append({ ...selectedProduct, disabled: true });
  return items;
}

function parsePath(value, length) {
  if (!text(value)) return null;
  try {
    const parts = JSON.parse(value);
    return Array.isArray(parts) && parts.length === length ? parts.map(text) : null;
  } catch {
    return null;
  }
}

function historicalOption(value, label, selectedLabel) {
  return {
    value,
    label: `${label}（历史记录）`,
    selectedLabel,
    keywords: "历史记录 已停用 已淘汰",
    disabled: true,
  };
}

function addSnapshotOption(options, option) {
  if (!option?.value || options.some((item) => String(item.value) === String(option.value))) return options;
  return [option, ...options];
}

export function productCategoryAPathValue(scope = {}) {
  const normalized = normalizedScope(scope);
  if (!normalized.productCategoryA) return "";
  return JSON.stringify([normalized.productDomain, normalized.productCategoryA]);
}

export function productCategoryBPathValue(scope = {}) {
  const normalized = normalizedScope(scope);
  if (!normalized.productCategoryB) return "";
  return JSON.stringify([
    normalized.productDomain,
    normalized.productCategoryA,
    normalized.productCategoryB,
  ]);
}

export function buildProductDomainOptions(products = [], snapshot = null) {
  const options = uniqueOptions(products, (product) => ({
    value: text(product.productDomain),
    label: text(product.productDomain),
  }));
  const normalized = normalizedScope(snapshot || {});
  return normalized.productDomain
    ? addSnapshotOption(options, historicalOption(normalized.productDomain, normalized.productDomain, normalized.productDomain))
    : options;
}

export function buildProductCategoryAOptions(products = [], { productDomain = "", snapshot = null } = {}) {
  const domain = text(productDomain);
  const options = uniqueOptions(
    products.filter((product) => !domain || text(product.productDomain) === domain),
    (product) => ({
      value: JSON.stringify([text(product.productDomain), text(product.categoryA)]),
      label: pathLabel([product.productDomain, product.categoryA]),
      selectedLabel: text(product.categoryA),
      keywords: pathLabel([product.productDomain, product.categoryA]),
    }),
  );
  const normalized = normalizedScope(snapshot || {});
  if (!normalized.productCategoryA) return options;
  const value = productCategoryAPathValue(normalized);
  return addSnapshotOption(options, historicalOption(
    value,
    pathLabel([normalized.productDomain, normalized.productCategoryA]),
    normalized.productCategoryA,
  ));
}

export function buildProductCategoryBOptions(
  products = [],
  { productDomain = "", productCategoryA = "", snapshot = null } = {},
) {
  const domain = text(productDomain);
  const categoryA = text(productCategoryA);
  const options = uniqueOptions(
    products.filter((product) => (
      (!domain || text(product.productDomain) === domain)
      && (!categoryA || text(product.categoryA) === categoryA)
    )),
    (product) => ({
      value: JSON.stringify([text(product.productDomain), text(product.categoryA), text(product.categoryB)]),
      label: pathLabel([product.productDomain, product.categoryA, product.categoryB]),
      selectedLabel: text(product.categoryB),
      keywords: pathLabel([product.productDomain, product.categoryA, product.categoryB]),
    }),
  );
  const normalized = normalizedScope(snapshot || {});
  if (!normalized.productCategoryB) return options;
  const value = productCategoryBPathValue(normalized);
  return addSnapshotOption(options, historicalOption(
    value,
    pathLabel([normalized.productDomain, normalized.productCategoryA, normalized.productCategoryB]),
    normalized.productCategoryB,
  ));
}

export function buildProductOptions(
  products = [],
  { productDomain = "", productCategoryA = "", productCategoryB = "", snapshot = null } = {},
) {
  const domain = text(productDomain);
  const categoryA = text(productCategoryA);
  const categoryB = text(productCategoryB);
  const options = products
    .filter((product) => (
      (!domain || text(product.productDomain) === domain)
      && (!categoryA || text(product.categoryA) === categoryA)
      && (!categoryB || text(product.categoryB) === categoryB)
    ))
    .map((product) => ({
      value: String(product.productArchiveId),
      label: pathLabel([product.productDomain, product.categoryA, product.categoryB, product.name]),
      selectedLabel: text(product.name),
      keywords: [
        product.productDomain,
        product.categoryA,
        product.categoryB,
        product.name,
        product.abbr,
        product.model,
        product.kingdeeCode,
      ].map(text).filter(Boolean).join(" "),
    }));
  const normalized = normalizedScope(snapshot || {});
  if (!normalized.productArchiveId || !normalized.product) return options;
  const value = String(normalized.productArchiveId);
  return addSnapshotOption(options, historicalOption(
    value,
    pathLabel([
      normalized.productDomain,
      normalized.productCategoryA,
      normalized.productCategoryB,
      normalized.product,
    ]),
    normalized.product,
  ));
}

function productForScope(products, scope) {
  const normalized = normalizedScope(scope);
  return products.find((product) => Number(product.productArchiveId) === normalized.productArchiveId) || null;
}

function scopeFromProduct(product) {
  return product ? {
    productArchiveId: Number(product.productArchiveId),
    productDomain: text(product.productDomain),
    productCategoryA: text(product.categoryA),
    productCategoryB: text(product.categoryB),
    ...(product.levelFour ? { levelFour: text(product.levelFour) } : {}),
    product: text(product.name),
    productKingdeeCode: text(product.kingdeeCode),
  } : {
    productArchiveId: null,
    productDomain: "",
    productCategoryA: "",
    productCategoryB: "",
    product: "",
    productKingdeeCode: "",
  };
}

export function nextProductScope(scope, level, value, products = []) {
  const current = normalizedScope(scope);
  if (level === "product") {
    if (!text(value)) return { ...current, productArchiveId: null, product: "", productKingdeeCode: "" };
    return scopeFromProduct(products.find((product) => String(product.productArchiveId) === text(value)));
  }
  if (level === "domain") {
    const productDomain = text(value);
    if (!productDomain) return scopeFromProduct(null);
    const retained = productForScope(products, current);
    if (retained && text(retained.productDomain) === productDomain) return scopeFromProduct(retained);
    return {
      ...scopeFromProduct(null),
      productDomain,
    };
  }
  if (level === "categoryA") {
    if (!text(value)) {
      return { ...scopeFromProduct(null), productDomain: current.productDomain };
    }
    const selected = parsePath(value, 2);
    if (!selected) return current;
    const [productDomain, productCategoryA] = selected;
    const retained = productForScope(products, current);
    if (
      retained
      && text(retained.productDomain) === productDomain
      && text(retained.categoryA) === productCategoryA
    ) return scopeFromProduct(retained);
    return { ...scopeFromProduct(null), productDomain, productCategoryA };
  }
  if (level === "categoryB") {
    if (!text(value)) {
      return {
        ...scopeFromProduct(null),
        productDomain: current.productDomain,
        productCategoryA: current.productCategoryA,
      };
    }
    const selected = parsePath(value, 3);
    if (!selected) return current;
    const [productDomain, productCategoryA, productCategoryB] = selected;
    const retained = productForScope(products, current);
    if (
      retained
      && text(retained.productDomain) === productDomain
      && text(retained.categoryA) === productCategoryA
      && text(retained.categoryB) === productCategoryB
    ) return scopeFromProduct(retained);
    return { ...scopeFromProduct(null), productDomain, productCategoryA, productCategoryB };
  }
  return current;
}

export function productScope(product) {
  return scopeFromProduct(product);
}

export function requirementCoversProduct(requirement, product) {
  if (!requirement || !product) return false;
  const requirementSource = requirement.productSource === "custom" ? "custom" : "archive";
  const productSource = product.productSource === "custom"
    ? "custom"
    : Number(product.productArchiveId) > 0 ? "archive" : null;
  if (!productSource || requirementSource !== productSource) return false;
  if (requirementSource === "custom") {
    const productId = Number(product.customProductId);
    const scopeNodeId = Number(requirement.customScopeNodeId);
    if (!productId || !scopeNodeId) return false;
    if (
      Number(requirement.customTreeId)
      && Number(product.customTreeId)
      && Number(requirement.customTreeId) !== Number(product.customTreeId)
    ) return false;
    if (requirement.productScopeLevel === "customProduct") return scopeNodeId === productId;
    if (!["customDomain", "customDirectory"].includes(requirement.productScopeLevel)) return false;
    return (product.productPath || []).some((entry) => Number(entry?.id) === scopeNodeId);
  }
  const productHasScope = Number(product.productArchiveId) > 0 || [
    product.productDomain,
    product.productCategoryA ?? product.categoryA,
    product.productCategoryB ?? product.categoryB,
  ].some((value) => Boolean(text(value)));
  if (!productHasScope) return false;
  const level = text(requirement.productScopeLevel) || "product";
  if (level === "product") {
    return Number(requirement.productArchiveId) === Number(product.productArchiveId);
  }
  if (text(requirement.productDomain) !== text(product.productDomain)) return false;
  if (level === "productDomain") return true;
  if (text(requirement.productCategoryA) !== text(product.productCategoryA ?? product.categoryA)) return false;
  if (level === "categoryA") return true;
  if (text(requirement.productCategoryB) !== text(product.productCategoryB ?? product.categoryB)) return false;
  return level === "categoryB" || (level === "levelFour" && Boolean(requirement.levelFour)
    && text(requirement.levelFour) === text(product.levelFour));
}
