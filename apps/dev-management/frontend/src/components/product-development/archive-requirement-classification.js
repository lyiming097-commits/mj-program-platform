// Mirrors the server's exact, direct-scope identities; never infer from names.
export function archiveScopeIdentity(scope = {}) {
  const level = scope.productScopeLevel;
  if (level === "product") return JSON.stringify([level, Number(scope.productArchiveId)]);
  const path = [scope.productDomain || ""];
  if (["categoryA", "categoryB"].includes(level)) path.push(scope.productCategoryA || "");
  if (level === "categoryB") path.push(scope.productCategoryB || "");
  return JSON.stringify([level, ...path]);
}

export function isSoftwareArchiveScope(scope = {}, scopes = []) {
  return scope.productSource !== "custom"
    && scopes.some((candidate) => archiveScopeIdentity(candidate) === archiveScopeIdentity(scope));
}

export function isArchiveRequirement(item = {}) {
  return item.productSource === "archive";
}

export function softwareArchiveCatalog(products = [], taxonomy = [], scopes = []) {
  const items = products.filter((product) => isSoftwareArchiveScope({
    productScopeLevel: "product", productArchiveId: product.productArchiveId,
  }, scopes));
  const paths = scopes.filter((scope) => scope.productScopeLevel !== "product").map((scope) => ({
    archiveScopeLevel: scope.productScopeLevel,
    productDomain: scope.productDomain, categoryA: scope.productCategoryA || "", categoryB: scope.productCategoryB || "",
  }));
  return { items, taxonomy: paths };
}
