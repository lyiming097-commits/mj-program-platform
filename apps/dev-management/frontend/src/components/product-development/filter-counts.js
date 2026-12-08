import { productDirectoryScopeKey } from "./requirement-product-directory-filter.js";

export function countFacet(items, matches, valueFor, omit) {
  const values = Object.create(null);
  let total = 0;
  for (const item of items) {
    if (!matches(item, omit)) continue;
    total += 1;
    const raw = valueFor(item);
    for (const value of new Set(Array.isArray(raw) ? raw : [raw])) {
      if (value != null) values[String(value)] = (values[String(value)] || 0) + 1;
    }
  }
  return { total, values };
}

export function optionsWithCounts(options, facet, allValue) {
  return options.map(option => {
    const item = typeof option === "object" ? option : { value: String(option), label: String(option) };
    return { ...item, count: !facet ? null : String(item.value) === String(allValue) ? facet.total : facet.values[String(item.value)] || 0 };
  });
}

// Each record contributes once to each ancestor, including historical paths.
export function requirementDirectoryKeys(item) {
  if (item.productSource === "custom") {
    const prefix = `custom:${Number(item.customTreeId)}`;
    return [prefix, ...new Set([...(item.productPath || []).map(node => node.id), item.customScopeNodeId].filter(Boolean))]
      .map((id, index) => index ? `${prefix}:node:${Number(id)}` : id);
  }
  const base = { domain: item.productDomain || "", categoryA: item.productCategoryA || "", categoryB: item.productCategoryB || "" };
  return [...new Set([
    "archive",
    productDirectoryScopeKey({ domain: base.domain }),
    productDirectoryScopeKey({ domain: base.domain, categoryA: base.categoryA }),
    productDirectoryScopeKey(base),
    ...(item.levelFour ? [productDirectoryScopeKey({ ...base, levelFour: item.levelFour })] : []),
    ...(item.productArchiveId ? [`archive:product:${Number(item.productArchiveId)}`] : []),
  ])];
}

export function directoryCounts(items, matches) {
  return countFacet(items, matches, requirementDirectoryKeys, "directory").values;
}
