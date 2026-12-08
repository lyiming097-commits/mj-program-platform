export const SELF_MADE_DOMAIN = "自制设备";
export const UNASSIGNED_SELF_MADE_SERIES_KEY = "self-made:unassigned";
export const UNASSIGNED_SELF_MADE_SERIES_LABEL = "未指定产品系列";

function text(value) {
  return String(value ?? "").trim();
}

function seriesKey(productDomain, categoryA, categoryB, allDomains) {
  const path = allDomains ? [productDomain, categoryA, categoryB] : [categoryA, categoryB];
  return `self-made:category-b:${path.map(encodeURIComponent).join(":")}`;
}

function requirementSeriesPath(item, allDomains) {
  const productDomain = text(item?.productDomain);
  const categoryA = text(item?.productCategoryA);
  const categoryB = text(item?.productCategoryB);
  // The catalog snapshot is the authoritative grouping path. Historical
  // records can retain a broader scope level while still carrying a valid
  // categoryB snapshot; keep those requirements in their real series lane.
  if (!categoryB || (!allDomains && !categoryA)) return null;
  return { productDomain, categoryA, categoryB };
}

function eligibleRequirement(item, approved, allDomains) {
  return approved.has(item?.stage)
    && item?.productSource !== "custom"
    && (allDomains || text(item?.productDomain) === SELF_MADE_DOMAIN);
}

function catalogSeries(domains, allDomains) {
  const result = [];
  const seen = new Set();
  domains.forEach((domain) => {
    const productDomain = text(domain?.name);
    (domain?.categoriesA || []).forEach((categoryA) => {
      if (categoryA?.isHistorical === true) return;
      const categoryAName = text(categoryA?.name);
      if (!categoryAName) return;
      (categoryA.categoriesB || []).forEach((categoryB) => {
        const categoryBName = text(categoryB?.name);
        if (!categoryBName || categoryB?.isHistorical === true) return;
        const key = seriesKey(productDomain, categoryAName, categoryBName, allDomains);
        if (seen.has(key)) return;
        seen.add(key);
        result.push({
          key,
          productDomain,
          categoryA: categoryAName,
          categoryB: categoryBName,
          items: [],
        });
      });
    });
  });
  return result;
}

export function groupSelfMadeRequirements(
  directoryTree = [], requirements = [], approvedStages = [],
  { allDomains = false, hideEmpty = false } = {},
) {
  // Callers can opt into all domains and omit empty catalog lanes.
  const domains = directoryTree.filter((node) => (
    !node.isHistorical && (allDomains || text(node?.name) === SELF_MADE_DOMAIN)
  ));
  const approved = new Set(approvedStages);
  const groups = catalogSeries(domains, allDomains);
  const groupsByKey = new Map(groups.map((group) => [group.key, group]));
  let unassigned = null;

  function ensureUnassigned() {
    if (!unassigned) {
      unassigned = {
        key: UNASSIGNED_SELF_MADE_SERIES_KEY,
        productDomain: "",
        categoryA: "",
        categoryB: "",
        items: [],
      };
      groups.push(unassigned);
    }
    return unassigned;
  }

  (requirements || []).forEach((item) => {
    if (!eligibleRequirement(item, approved, allDomains)) return;
    const path = requirementSeriesPath(item, allDomains);
    if (!path) {
      ensureUnassigned().items.push(item);
      return;
    }
    const key = seriesKey(path.productDomain, path.categoryA, path.categoryB, allDomains);
    let group = groupsByKey.get(key);
    if (!group) {
      group = {
        key,
        productDomain: path.productDomain,
        categoryA: path.categoryA,
        categoryB: path.categoryB,
        items: [],
      };
      groupsByKey.set(key, group);
      groups.push(group);
    }
    group.items.push(item);
  });

  const visibleGroups = hideEmpty ? groups.filter((group) => group.items.length > 0) : groups;
  const nameCounts = new Map();
  visibleGroups.forEach((group) => {
    if (group !== unassigned) {
      nameCounts.set(group.categoryB, (nameCounts.get(group.categoryB) || 0) + 1);
    }
  });

  return visibleGroups.map(({ productDomain, categoryA, categoryB, items, ...group }) => ({
    ...group,
    label: group.key === UNASSIGNED_SELF_MADE_SERIES_KEY
      ? UNASSIGNED_SELF_MADE_SERIES_LABEL
      : nameCounts.get(categoryB) > 1
        ? allDomains
          ? `${productDomain || "未指定产品域"} / ${categoryA || "未指定二级分类"} / ${categoryB}`
          : `${categoryA} / ${categoryB}`
        : categoryB,
    items,
  }));
}
