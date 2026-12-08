import { resolveArchiveRequirementProducts } from "./archive-product-ownership.js";
import { isCountedArchiveProduct } from "./requirement-filter-counts.js";

const MISSING_DOMAIN = "历史产品域";
const MISSING_CATEGORY_A = "历史二级分类";
const MISSING_CATEGORY_B = "历史产品分类";
const MISSING_PRODUCT = "历史产品";

function text(value) {
  return String(value ?? "").trim();
}

function nodeKey(level, path) {
  return `${level}:${path.map((part) => encodeURIComponent(part)).join("/")}`;
}

function sortValue(value) {
  const normalized = Number(value);
  return Number.isFinite(normalized) ? normalized : 1_000_000;
}

function catalogRanks(products, taxonomy) {
  const maps = { domain: new Map(), categoryA: new Map(), categoryB: new Map(), product: new Map() };
  [...taxonomy, ...products]
    .sort((left, right) => (
      sortValue(left.productDomainSortOrder) - sortValue(right.productDomainSortOrder)
      || sortValue(left.categoryASortOrder) - sortValue(right.categoryASortOrder)
      || sortValue(left.categoryBSortOrder) - sortValue(right.categoryBSortOrder)
      || text(left.name).localeCompare(text(right.name), "zh-CN")
      || Number(left.productArchiveId) - Number(right.productArchiveId)
    ))
    .forEach((product) => {
      const domain = text(product.productDomain) || MISSING_DOMAIN;
      const categoryA = text(product.categoryA ?? product.productCategoryA) || MISSING_CATEGORY_A;
      const categoryB = text(product.categoryB ?? product.productCategoryB) || MISSING_CATEGORY_B;
      const name = text(product.name ?? product.product);
      const archiveId = Number(product.productArchiveId) || 0;
      const keys = {
        domain: nodeKey("domain", [domain]),
        categoryA: nodeKey("category-a", [domain, categoryA]),
        categoryB: nodeKey("category-b", [domain, categoryA, categoryB]),
      };
      if (name && archiveId) {
        keys.product = nodeKey("product", [domain, categoryA, categoryB, `${archiveId}:${name}`]);
      }
      Object.entries(keys).forEach(([level, key]) => {
        if (!maps[level].has(key)) maps[level].set(key, maps[level].size);
      });
    });
  return maps;
}

function compareNodes(left, right, ranks) {
  const leftRank = ranks.has(left.key) ? ranks.get(left.key) : Number.POSITIVE_INFINITY;
  const rightRank = ranks.has(right.key) ? ranks.get(right.key) : Number.POSITIVE_INFINITY;
  return leftRank - rightRank || left.order - right.order;
}

function stableArchiveProductId(value) {
  const id = Number(value);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

function isDeletedRequirement(item) {
  return item?.isDeleted === true || item?.deleted === true || Boolean(item?.deletedAt);
}

function isLiveHardwareProductRequirement(item, rejectedStage) {
  if (!item || isDeletedRequirement(item)) return false;
  if (String(item.stage ?? "") === String(rejectedStage || "已驳回")) return false;
  if (item.recordKind === "software" || item.isSoftwareDefect === true) return false;
  if (item.productSource === "custom" || String(item.productScopeLevel || "product") !== "product") return false;
  if (item.productIsDeleted === true) return false;
  return stableArchiveProductId(item.productArchiveId) !== null;
}

export function filterRequirementMindMapCatalog(products = [], requirements = [], rejectedStage = "已驳回") {
  const productsWithLiveRequirements = new Set();
  requirements.forEach((item) => {
    if (!isLiveHardwareProductRequirement(item, rejectedStage)) return;
    productsWithLiveRequirements.add(stableArchiveProductId(item.productArchiveId));
  });

  const visibleProducts = products.filter((product) => (
    Boolean(product)
    && (isCountedArchiveProduct(product)
      || productsWithLiveRequirements.has(stableArchiveProductId(product.productArchiveId)))
  ));
  const visibleProductIds = new Set(visibleProducts
    .map((product) => stableArchiveProductId(product.productArchiveId))
    .filter((id) => id !== null));
  const hiddenRetiredProductIds = new Set(products
    .filter((product) => product && !visibleProductIds.has(stableArchiveProductId(product.productArchiveId)))
    .map((product) => stableArchiveProductId(product.productArchiveId))
    .filter((id) => id !== null));
  const visibleRequirements = requirements.filter((item) => {
    if (!item || isDeletedRequirement(item)) return false;
    if (item.productSource === "custom" || String(item.productScopeLevel || "product") !== "product") return true;
    const archiveId = stableArchiveProductId(item.productArchiveId);
    return archiveId === null || !hiddenRetiredProductIds.has(archiveId);
  });

  return { products: visibleProducts, requirements: visibleRequirements };
}

export function buildRequirementProductTree(requirements = [], products = [], taxonomy = []) {
  // Inactive is not deleted: retain current location without permitting writes.
  const visibleProducts = products.filter(Boolean);
  const visibleTaxonomy = taxonomy;
  const visibleProductByArchiveId = new Map(
    visibleProducts
      .map((product) => [Number(product?.productArchiveId) || 0, product])
      .filter(([archiveId]) => archiveId > 0),
  );
  const domains = new Map();
  let nextOrder = 0;

  function ensureDomain(domainName, source = null) {
    const domainKey = nodeKey("domain", [domainName]);
    if (!domains.has(domainKey)) {
      domains.set(domainKey, {
        key: domainKey,
        name: domainName,
        count: 0,
        productCount: source?.productCount == null ? null : Number(source.productCount || 0),
        hasChildren: source?.hasChildren !== false,
        isHistorical: !source,
        order: nextOrder++,
        items: [],
        categoriesA: new Map(),
      });
    } else if (source) {
      domains.get(domainKey).isHistorical = false;
      if (source.productCount != null) domains.get(domainKey).productCount = Number(source.productCount || 0);
    }
    return domains.get(domainKey);
  }

  function ensureCategoryA(domainName, categoryAName, source = null) {
    const domain = ensureDomain(domainName, source ? {} : null);
    const categoryAKey = nodeKey("category-a", [domainName, categoryAName]);
    if (!domain.categoriesA.has(categoryAKey)) {
      domain.categoriesA.set(categoryAKey, {
        key: categoryAKey,
        name: categoryAName,
        count: 0,
        productCount: source?.productCount == null ? null : Number(source.productCount || 0),
        hasChildren: source?.hasChildren !== false,
        isHistorical: !source,
        order: nextOrder++,
        items: [],
        categoriesB: new Map(),
      });
    } else {
      const categoryA = domain.categoriesA.get(categoryAKey);
      if (source) {
        categoryA.isHistorical = false;
        if (source.productCount != null) categoryA.productCount = Number(source.productCount || 0);
      }
    }
    return { domain, categoryA: domain.categoriesA.get(categoryAKey) };
  }

  function ensurePath(domainName, categoryAName, categoryBName, source = null) {
    const categoryBKey = nodeKey("category-b", [domainName, categoryAName, categoryBName]);
    const { domain, categoryA } = ensureCategoryA(domainName, categoryAName, source ? {} : null);
    if (!categoryA.categoriesB.has(categoryBKey)) {
      categoryA.categoriesB.set(categoryBKey, {
        key: categoryBKey,
        name: categoryBName,
        count: 0,
        productCount: source?.productCount == null ? null : Number(source.productCount || 0),
        hasChildren: source?.hasChildren !== false,
        isHistorical: !source,
        order: nextOrder++,
        items: [],
        products: new Map(),
      });
    } else {
      const categoryB = categoryA.categoriesB.get(categoryBKey);
      if (source) {
        categoryB.isHistorical = false;
        if (source.productCount != null) categoryB.productCount = Number(source.productCount || 0);
      }
    }
    return {
      domain,
      categoryA,
      categoryB: categoryA.categoriesB.get(categoryBKey),
    };
  }

  visibleTaxonomy.forEach((row) => {
    if (row.archiveScopeLevel === "productDomain") {
      ensureDomain(text(row.productDomain), row);
      return;
    }
    if (row.archiveScopeLevel === "categoryA") {
      ensureCategoryA(text(row.productDomain), text(row.categoryA), row);
      return;
    }
    const { categoryB } = ensurePath(
      text(row?.productDomain) || MISSING_DOMAIN,
      text(row?.categoryA ?? row?.productCategoryA) || MISSING_CATEGORY_A,
      text(row?.categoryB ?? row?.productCategoryB) || MISSING_CATEGORY_B,
      row,
    );
    if (row.levelFourOptions?.length) categoryB.levelFourOptions = [...row.levelFourOptions];
  });

  visibleProducts.forEach((product) => {
    const domainName = text(product?.productDomain) || MISSING_DOMAIN;
    const categoryAName = text(product?.categoryA ?? product?.productCategoryA) || MISSING_CATEGORY_A;
    const categoryBName = text(product?.categoryB ?? product?.productCategoryB) || MISSING_CATEGORY_B;
    const productName = text(product?.name ?? product?.product) || MISSING_PRODUCT;
    const archiveId = Number(product?.productArchiveId) || 0;
    const { categoryB } = ensurePath(domainName, categoryAName, categoryBName, product);
    const productKey = nodeKey("product", [
      domainName,
      categoryAName,
      categoryBName,
      `${archiveId}:${productName}`,
    ]);
    if (!categoryB.products.has(productKey)) {
      categoryB.products.set(productKey, {
        key: productKey,
        name: productName,
        productArchiveId: archiveId || null,
        ...(product?.levelFour ? { levelFour: product.levelFour } : {}),
        kingdeeCode: text(product?.kingdeeCode),
        abbr: text(product?.abbr),
        model: text(product?.model),
        brand: text(product?.brand),
        hasCoverImage: product?.hasCoverImage === true,
        isHistorical: false,
        isActive: typeof product?.isActive === "boolean" ? product.isActive : null,
        lifecycle: text(product?.lifecycle),
        status: text(product?.status),
        count: 0,
        order: nextOrder++,
        items: [],
      });
    }
  });

  resolveArchiveRequirementProducts(requirements, products).forEach((item) => {
    const archiveId = Number(item?.productArchiveId) || 0;
    const scopeLevel = text(item?.productScopeLevel) || "product";
    const catalogProduct = scopeLevel === "product"
      ? visibleProductByArchiveId.get(archiveId)
      : null;
    const domainName = text(catalogProduct?.productDomain ?? item?.productDomain) || MISSING_DOMAIN;
    const categoryAName = text(
      catalogProduct?.categoryA ?? catalogProduct?.productCategoryA ?? item?.productCategoryA,
    ) || MISSING_CATEGORY_A;
    const categoryBName = text(
      catalogProduct?.categoryB ?? catalogProduct?.productCategoryB ?? item?.productCategoryB,
    ) || MISSING_CATEGORY_B;
    const productName = text(catalogProduct?.name ?? catalogProduct?.product ?? item?.product) || MISSING_PRODUCT;
    const domain = ensureDomain(domainName);
    domain.count += 1;
    if (scopeLevel === "productDomain") {
      domain.items.push(item);
      return;
    }

    const { categoryA } = ensureCategoryA(domainName, categoryAName);
    categoryA.count += 1;
    if (scopeLevel === "categoryA") {
      categoryA.items.push(item);
      return;
    }

    const { categoryB } = ensurePath(domainName, categoryAName, categoryBName);
    categoryB.count += 1;
    if (scopeLevel === "categoryB" || scopeLevel === "levelFour") {
      categoryB.items.push(item);
      return;
    }

    const productKey = nodeKey("product", [domainName, categoryAName, categoryBName, `${archiveId}:${productName}`]);

    if (!categoryB.products.has(productKey)) {
      categoryB.products.set(productKey, {
        key: productKey,
        name: productName,
        productArchiveId: archiveId || null,
        kingdeeCode: text(item?.productKingdeeCode),
        abbr: "",
        model: "",
        brand: "",
        hasCoverImage: false,
        isHistorical: item?.productIsDeleted !== false && item?.productIsDeleted !== null,
        isActive: item?.productIsActive ?? null,
        count: 0,
        order: nextOrder++,
        items: [],
      });
    }
    const product = categoryB.products.get(productKey);
    product.count += 1;
    product.items.push(item);
  });

  const ranks = catalogRanks(visibleProducts, visibleTaxonomy);
  const result = [...domains.values()]
    .sort((left, right) => compareNodes(left, right, ranks.domain))
    .map(({ order, categoriesA, ...domain }) => ({
      ...domain,
      categoriesA: [...categoriesA.values()]
        .sort((left, right) => compareNodes(left, right, ranks.categoryA))
        .map(({ order: categoryAOrder, categoriesB, ...categoryA }) => ({
          ...categoryA,
          categoriesB: [...categoriesB.values()]
            .sort((left, right) => compareNodes(left, right, ranks.categoryB))
            .map(({ order: categoryBOrder, products: groupedProducts, ...categoryB }) => ({
              ...categoryB,
              products: [...groupedProducts.values()]
                .sort((left, right) => compareNodes(left, right, ranks.product))
                .map(({ order: productOrder, ...product }) => product),
            })),
        })),
    }));

  result.forEach((domain) => {
    domain.categoriesA.forEach((categoryA) => {
      categoryA.categoriesB.forEach((categoryB) => {
        categoryB.productCount = categoryB.products.filter(isCountedArchiveProduct).length;
      });
      categoryA.productCount = categoryA.categoriesB.reduce((total, categoryB) => total + categoryB.productCount, 0);
    });
    domain.productCount = domain.categoriesA.reduce((total, categoryA) => total + categoryA.productCount, 0);
  });

  return result;
}
