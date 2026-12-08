import { customProductNodeLevelLabel } from "./custom-product-level.js";

export const PRODUCT_DIRECTORY_ARCHIVE_SOURCE = "archive";
export const PRODUCT_DIRECTORY_CUSTOM_SOURCE = "custom";

function text(value) {
  return String(value ?? "").trim();
}

function positiveInteger(value) {
  const number = Number(value);
  return Number.isInteger(number) && number > 0 ? number : null;
}

function historicalLabel(label, historical, inactiveLabel = "历史") {
  return historical ? `${label}（${inactiveLabel}）` : label;
}

function productPickerLabel({ name, abbreviation, model } = {}) {
  return [text(abbreviation) || text(name) || "未命名产品", text(model)]
    .filter(Boolean)
    .join(" ");
}

export function createProductDirectoryScope(values = {}) {
  const source = values?.source === PRODUCT_DIRECTORY_CUSTOM_SOURCE
    ? PRODUCT_DIRECTORY_CUSTOM_SOURCE
    : PRODUCT_DIRECTORY_ARCHIVE_SOURCE;
  return {
    source,
    treeId: source === PRODUCT_DIRECTORY_CUSTOM_SOURCE ? positiveInteger(values?.treeId) : null,
    domain: source === PRODUCT_DIRECTORY_ARCHIVE_SOURCE ? text(values?.domain) : "",
    categoryA: source === PRODUCT_DIRECTORY_ARCHIVE_SOURCE ? text(values?.categoryA) : "",
    categoryB: source === PRODUCT_DIRECTORY_ARCHIVE_SOURCE ? text(values?.categoryB) : "",
    ...(source === PRODUCT_DIRECTORY_ARCHIVE_SOURCE && values?.categoryB && text(values?.levelFour) ? { levelFour: text(values.levelFour) } : {}),
    productId: source === PRODUCT_DIRECTORY_ARCHIVE_SOURCE ? positiveInteger(values?.productId) : null,
    nodeId: source === PRODUCT_DIRECTORY_CUSTOM_SOURCE ? positiveInteger(values?.nodeId) : null,
  };
}

export function requirementMatchesProductDirectory(requirement, scope = {}) {
  const normalized = createProductDirectoryScope(scope);
  const requirementSource = requirement?.productSource === PRODUCT_DIRECTORY_CUSTOM_SOURCE
    ? PRODUCT_DIRECTORY_CUSTOM_SOURCE
    : PRODUCT_DIRECTORY_ARCHIVE_SOURCE;
  if (requirementSource !== normalized.source) return false;

  if (normalized.source === PRODUCT_DIRECTORY_CUSTOM_SOURCE) {
    if (!normalized.treeId || Number(requirement?.customTreeId) !== normalized.treeId) return false;
    if (!normalized.nodeId) return true;
    return (requirement?.productPath || []).some(
      (entry) => Number(entry?.id) === normalized.nodeId,
    ) || Number(requirement?.customScopeNodeId) === normalized.nodeId;
  }

  if (normalized.productId) {
    return Number(requirement?.productArchiveId) === normalized.productId;
  }
  if (normalized.domain && text(requirement?.productDomain) !== normalized.domain) return false;
  if (normalized.categoryA && text(requirement?.productCategoryA) !== normalized.categoryA) return false;
  if (normalized.levelFour && text(requirement?.levelFour) !== normalized.levelFour) return false;
  if (normalized.categoryB && text(requirement?.productCategoryB) !== normalized.categoryB) return false;
  return true;
}

export function normalizeArchiveDirectoryScope(scope = {}, tree = []) {
  const current = createProductDirectoryScope({ ...scope, source: PRODUCT_DIRECTORY_ARCHIVE_SOURCE });
  if (current.productId) {
    for (const candidateDomain of tree || []) {
      for (const candidateCategoryA of candidateDomain.categoriesA || []) {
        for (const candidateCategoryB of candidateCategoryA.categoriesB || []) {
          const product = (candidateCategoryB.products || []).find(
            (item) => Number(item?.productArchiveId) === current.productId,
          );
          if (product) {
            return createProductDirectoryScope({
              source: PRODUCT_DIRECTORY_ARCHIVE_SOURCE,
              domain: candidateDomain.name,
              categoryA: candidateCategoryA.name,
              categoryB: candidateCategoryB.name,
              levelFour: product.levelFour,
              productId: product.productArchiveId,
            });
          }
        }
      }
    }
  }
  const domain = tree.find((item) => text(item?.name) === current.domain);
  if (!domain) return createProductDirectoryScope();
  const result = { ...current, domain: text(domain.name), categoryA: "", categoryB: "", productId: null };
  delete result.levelFour;
  const categoryA = (domain.categoriesA || []).find((item) => text(item?.name) === current.categoryA);
  if (!categoryA) return result;
  result.categoryA = text(categoryA.name);
  const categoryB = (categoryA.categoriesB || []).find((item) => text(item?.name) === current.categoryB);
  if (!categoryB) return result;
  result.categoryB = text(categoryB.name);
  if (fourthNames(categoryB).includes(current.levelFour)) result.levelFour = current.levelFour;
  return result;
}

function customDemandNodeIds(tree, requirements) {
  const demanded = new Set();
  const nodes = new Map((tree?.nodes || []).map((node) => [Number(node.id), node]));
  (requirements || [])
    .filter((item) => (
      item?.productSource === PRODUCT_DIRECTORY_CUSTOM_SOURCE
      && Number(item?.customTreeId) === Number(tree?.id)
    ))
    .forEach((item) => {
      const pathIds = (item.productPath || []).map((entry) => positiveInteger(entry?.id)).filter(Boolean);
      const directId = positiveInteger(item.customScopeNodeId);
      if (directId) pathIds.push(directId);
      pathIds.forEach((id) => demanded.add(id));
      let node = nodes.get(directId);
      while (node) {
        demanded.add(Number(node.id));
        node = nodes.get(Number(node.parentId));
      }
    });
  return demanded;
}

export function visibleCustomDirectoryNodes(tree, requirements = []) {
  const demanded = customDemandNodeIds(tree, requirements);
  return (tree?.nodes || []).filter((node) => (
    node?.effectiveActive !== false || demanded.has(Number(node?.id))
  ));
}

export function normalizeCustomDirectoryNodeId(tree, requirements = [], nodeId = null) {
  const normalizedId = positiveInteger(nodeId);
  if (!normalizedId) return null;
  const visibleNodes = visibleCustomDirectoryNodes(tree, requirements);
  const nodesById = new Map(visibleNodes.map((node) => [Number(node.id), node]));
  const node = nodesById.get(normalizedId);
  return node ? Number(node.id) : null;
}

function scopeToken(value) {
  return encodeURIComponent(text(value));
}

export function productDirectoryScopeKey(scope = {}) {
  const current = createProductDirectoryScope(scope);
  if (current.source === PRODUCT_DIRECTORY_CUSTOM_SOURCE) {
    if (!current.treeId) return PRODUCT_DIRECTORY_ARCHIVE_SOURCE;
    return current.nodeId
      ? `custom:${current.treeId}:node:${current.nodeId}`
      : `custom:${current.treeId}`;
  }
  if (!current.domain) return PRODUCT_DIRECTORY_ARCHIVE_SOURCE;
  const path = [scopeToken(current.domain)];
  if (!current.categoryA) return `archive:domain:${path.join(":")}`;
  path.push(scopeToken(current.categoryA));
  if (!current.categoryB) return `archive:category-a:${path.join(":")}`;
  path.push(scopeToken(current.categoryB));
  if (current.productId) return `archive:product:${current.productId}`;
  if (current.levelFour) return `archive:level-four:${path.join(":")}:${scopeToken(current.levelFour)}`;
  return `archive:category-b:${path.join(":")}`;
}

function fourthNames(series) {
  return [...new Set([...(series.levelFourOptions || []),
    ...(series.products || []).map((product) => product.levelFour),
    ...(series.items || []).filter((item) => item.productScopeLevel === "levelFour").map((item) => item.levelFour),
  ].filter(Boolean))];
}

function productDirectoryPickerNode({
  key,
  parentKey = null,
  depth = 1,
  label,
  metaLabel,
  path,
  scope,
  children = [],
  keywords = "",
  loaded = true,
  loadTreeId = null,
  loading = false,
  error = "",
  isProduct = false,
  isHistorical = false,
  thumbnailUrl = "",
}) {
  const pathLabels = (path || []).map(text).filter(Boolean);
  return {
    key,
    parentKey,
    depth,
    label: text(label) || "未命名节点",
    metaLabel: text(metaLabel),
    pathLabels,
    displayLabel: pathLabels.join(" / "),
    keywords: [...pathLabels, metaLabel, keywords].map(text).filter(Boolean).join(" "),
    scope: createProductDirectoryScope(scope),
    children,
    hasChildren: children.length > 0 || (!loaded && Boolean(loadTreeId)),
    loaded,
    loadTreeId: positiveInteger(loadTreeId),
    loading: Boolean(loading),
    error: text(error),
    isProduct: Boolean(isProduct),
    isHistorical: Boolean(isHistorical),
    thumbnailUrl: text(thumbnailUrl),
  };
}

function buildArchivePickerNodes(tree, parentKey, parentPath, scope = {}, depth = 2) {
  return (tree || []).map((node) => {
    const name = text(node?.name);
    const historical = node?.isHistorical === true;
    const label = historicalLabel(name, historical);
    const path = [...parentPath, label];
    const currentScope = createProductDirectoryScope({ ...scope, domain: name });
    const key = productDirectoryScopeKey(currentScope);
    const children = (node.categoriesA || []).map((categoryA) => {
      const categoryAName = text(categoryA?.name);
      const categoryAHistorical = categoryA?.isHistorical === true;
      const categoryALabel = historicalLabel(categoryAName, categoryAHistorical);
      const categoryAPath = [...path, categoryALabel];
      const categoryAScope = createProductDirectoryScope({
        ...currentScope,
        categoryA: categoryAName,
      });
      const categoryAKey = productDirectoryScopeKey(categoryAScope);
      const categoryAChildren = (categoryA.categoriesB || []).map((categoryB) => {
        const categoryBName = text(categoryB?.name);
        const categoryBHistorical = categoryB?.isHistorical === true;
        const categoryBLabel = historicalLabel(categoryBName, categoryBHistorical);
        const categoryBPath = [...categoryAPath, categoryBLabel];
        const categoryBScope = createProductDirectoryScope({
          ...categoryAScope,
          categoryB: categoryBName,
        });
        const categoryBKey = productDirectoryScopeKey(categoryBScope);
        const productsIn = (leaf) => (categoryB.products || []).filter((product) => (product.levelFour || "") === leaf).map((product) => {
          const productId = positiveInteger(product?.productArchiveId);
          if (!productId) return null;
          const productHistorical = product?.isHistorical === true || product?.isActive === false;
          const productLabel = historicalLabel(productPickerLabel({
            name: product?.name,
            abbreviation: product?.abbr,
            model: product?.model,
          }), productHistorical);
          const productScope = createProductDirectoryScope({
            ...categoryBScope, levelFour: leaf,
            productId,
          });
          return productDirectoryPickerNode({
            key: productDirectoryScopeKey(productScope),
            parentKey: leaf ? productDirectoryScopeKey({ ...categoryBScope, levelFour: leaf }) : categoryBKey,
            depth: depth + (leaf ? 4 : 3),
            label: productLabel,
            metaLabel: productHistorical ? "产品 · 历史" : "产品",
            path: [...categoryBPath, leaf, productLabel].filter(Boolean),
            scope: productScope,
            isProduct: true,
            isHistorical: productHistorical,
            thumbnailUrl: product?.hasCoverImage === true
              ? `/api/product-archive/products/${productId}/image/?slot=cover&variant=thumbnail`
              : "",
            keywords: [
              product?.productArchiveId,
              product?.name,
              product?.abbr,
              product?.model,
              product?.brand,
              product?.kingdeeCode,
              product?.lifecycle,
            ].join(" "),
          });
        }).filter(Boolean);
        return productDirectoryPickerNode({
          key: categoryBKey,
          parentKey: categoryAKey,
          depth: depth + 2,
          label: categoryBLabel,
          isHistorical: categoryBHistorical,
          metaLabel: categoryBHistorical ? "产品分类 · 历史" : "产品分类",
          path: categoryBPath,
          scope: categoryBScope,
          children: [...fourthNames(categoryB).map((leaf) => {
            const scope = createProductDirectoryScope({ ...categoryBScope, levelFour: leaf });
            return productDirectoryPickerNode({
              key: productDirectoryScopeKey(scope), parentKey: categoryBKey, depth: depth + 3,
              label: leaf, metaLabel: "四级分类", path: [...categoryBPath, leaf], scope, children: productsIn(leaf),
            });
          }), ...productsIn("")],
        });
      });
      return productDirectoryPickerNode({
        key: categoryAKey,
        parentKey: key,
        depth: depth + 1,
        label: categoryALabel,
        isHistorical: categoryAHistorical,
        metaLabel: categoryAHistorical ? "二级分类 · 历史" : "二级分类",
        path: categoryAPath,
        scope: categoryAScope,
        children: categoryAChildren,
      });
    });
    return productDirectoryPickerNode({
      key,
      parentKey,
      depth,
      label,
      isHistorical: historical,
      metaLabel: historical ? "产品域 · 历史" : "产品域",
      path,
      scope: currentScope,
      children,
    });
  });
}

function buildCustomPickerNodes(tree, requirements, parentKey, parentPath, depth = 2) {
  const visibleNodes = visibleCustomDirectoryNodes(tree, requirements);
  const nodesByParent = new Map();
  visibleNodes.forEach((node) => {
    const parentId = positiveInteger(node?.parentId) || 0;
    if (!nodesByParent.has(parentId)) nodesByParent.set(parentId, []);
    nodesByParent.get(parentId).push(node);
  });
  nodesByParent.forEach((nodes) => nodes.sort((left, right) => (
    Number(left.sortOrder || 0) - Number(right.sortOrder || 0)
    || text(left.name).localeCompare(text(right.name), "zh-CN")
    || Number(left.id) - Number(right.id)
  )));

  function build(parentId, currentParentKey, currentPath, currentDepth) {
    return (nodesByParent.get(parentId) || []).map((node) => {
      const inactive = node?.effectiveActive === false || node?.active === false;
      const isProduct = node?.kind === "product";
      const label = historicalLabel(isProduct ? productPickerLabel({
        name: node?.name,
        abbreviation: node?.abbreviation,
        model: node?.model,
      }) : text(node?.name), inactive, "已停用");
      const nodeScope = createProductDirectoryScope({
        source: PRODUCT_DIRECTORY_CUSTOM_SOURCE,
        treeId: tree.id,
        nodeId: node.id,
      });
      const key = productDirectoryScopeKey(nodeScope);
      const path = [...currentPath, label];
      const children = build(Number(node.id), key, path, currentDepth + 1);
      return productDirectoryPickerNode({
        key,
        parentKey: currentParentKey,
        depth: currentDepth,
        label,
        metaLabel: `${customProductNodeLevelLabel(node)}${inactive ? " · 已停用" : ""}`,
        path,
        scope: nodeScope,
        children,
        isProduct,
        thumbnailUrl: isProduct && node?.hasCover === true ? node?.coverThumbnailUrl : "",
        keywords: [
          node?.name,
          node?.pathText,
          ...(node?.path || []).map((entry) => entry?.name),
          node?.levelLabel,
          node?.abbreviation,
          node?.internalCode,
          node?.model,
          node?.brand,
        ].join(" "),
      });
    }).filter(Boolean);
  }

  return build(0, parentKey, parentPath, depth);
}

function mapValue(source, key) {
  if (source instanceof Map) return source.get(key);
  return source?.[key];
}

function setHas(source, key) {
  if (source instanceof Set) return source.has(key);
  return Array.isArray(source) && source.some((item) => Number(item) === Number(key));
}

export function buildProductDirectoryPickerItems({
  archiveTree = [],
  customTrees = [],
  customTreeDetails = new Map(),
  requirements = [],
  loadingTreeIds = new Set(),
  treeErrors = new Map(),
} = {}) {
  const archiveScope = createProductDirectoryScope({ source: PRODUCT_DIRECTORY_ARCHIVE_SOURCE });
  const archiveKey = productDirectoryScopeKey(archiveScope);
  const archiveRoot = productDirectoryPickerNode({
    key: archiveKey,
    depth: 1,
    label: "产品档案",
    metaLabel: "标准产品目录",
    path: ["产品档案"],
    scope: archiveScope,
    children: buildArchivePickerNodes(archiveTree, archiveKey, ["产品档案"], archiveScope),
    keywords: "标准产品目录",
  });
  const customRoots = (customTrees || []).map((tree) => {
    const treeId = positiveInteger(tree?.id);
    if (!treeId) return null;
    const inactive = tree?.active === false;
    const label = historicalLabel(text(tree?.name), inactive, "已停用");
    const scope = createProductDirectoryScope({
      source: PRODUCT_DIRECTORY_CUSTOM_SOURCE,
      treeId,
    });
    const key = productDirectoryScopeKey(scope);
    const detail = mapValue(customTreeDetails, treeId) || null;
    return productDirectoryPickerNode({
      key,
      depth: 1,
      label,
      metaLabel: inactive ? "自定义产品目录 · 已停用" : "自定义产品目录",
      path: [label],
      scope,
      children: detail
        ? buildCustomPickerNodes(detail, requirements, key, [label])
        : [],
      keywords: `${tree?.description || ""} 自定义产品树`,
      loaded: Boolean(detail),
      loadTreeId: treeId,
      loading: setHas(loadingTreeIds, treeId),
      error: mapValue(treeErrors, treeId),
    });
  }).filter(Boolean);
  return [archiveRoot, ...customRoots];
}

export function findProductDirectoryPickerNode(items = [], key = "") {
  for (const item of items || []) {
    if (item.key === key) return item;
    const match = findProductDirectoryPickerNode(item.children, key);
    if (match) return match;
  }
  return null;
}

export function findProductDirectoryPickerRoot(items = [], key = "") {
  let current = findProductDirectoryPickerNode(items, key);
  if (!current) return null;
  while (current.parentKey) {
    const parent = findProductDirectoryPickerNode(items, current.parentKey);
    if (!parent) break;
    current = parent;
  }
  return current;
}

export function flattenProductDirectoryPickerItems(items = [], {
  expandedKeys = new Set(),
  query = "",
} = {}) {
  const normalizedQuery = text(query).toLocaleLowerCase("zh-CN");
  const rows = [];
  function visit(nodes) {
    (nodes || []).forEach((node) => {
      if (!normalizedQuery || node.keywords.toLocaleLowerCase("zh-CN").includes(normalizedQuery)) {
        rows.push(node);
      }
      if (normalizedQuery || expandedKeys.has(node.key)) visit(node.children);
    });
  }
  visit(items);
  return rows;
}

function archiveProductCount(product) {
  return (product?.items || []).length;
}

function recountCategoryB(categoryB) {
  const products = categoryB.products || [];
  return {
    ...categoryB,
    productCount: products.length,
    count: (categoryB.items || []).length
      + products.reduce((total, product) => total + archiveProductCount(product), 0),
  };
}

function recountCategoryA(categoryA) {
  const categoriesB = (categoryA.categoriesB || []).map(recountCategoryB);
  return {
    ...categoryA,
    categoriesB,
    productCount: categoriesB.reduce(
      (total, categoryB) => total + Number(categoryB.productCount || 0),
      0,
    ),
    count: (categoryA.items || []).length
      + categoriesB.reduce((total, categoryB) => total + Number(categoryB.count || 0), 0),
  };
}

function recountDomain(domain) {
  const categoriesA = (domain.categoriesA || []).map(recountCategoryA);
  return {
    ...domain,
    categoriesA,
    productCount: categoriesA.reduce(
      (total, categoryA) => total + Number(categoryA.productCount || 0),
      0,
    ),
    count: (domain.items || []).length
      + categoriesA.reduce((total, categoryA) => total + Number(categoryA.count || 0), 0),
  };
}

export function restrictArchiveRequirementTree(tree = [], scope = {}) {
  const current = normalizeArchiveDirectoryScope(scope, tree);
  if (!current.domain) return tree;
  const domain = tree.find((item) => text(item?.name) === current.domain);
  if (!domain) return tree;
  if (!current.categoryA) return [domain];
  const categoryA = (domain.categoriesA || []).find((item) => text(item?.name) === current.categoryA);
  if (!categoryA) return [domain];
  if (!current.categoryB) {
    return [recountDomain({ ...domain, items: [], categoriesA: [categoryA] })];
  }
  const categoryB = (categoryA.categoriesB || []).find((item) => text(item?.name) === current.categoryB);
  if (!categoryB) return [domain];
  if (current.levelFour && !current.productId) {
    const leaf = current.levelFour;
    return [recountDomain({ ...domain, items: [], categoriesA: [{ ...categoryA, items: [], categoriesB: [{
      ...categoryB, levelFourOptions: [leaf], items: (categoryB.items || []).filter((item) => item.levelFour === leaf),
      products: (categoryB.products || []).filter((product) => product.levelFour === leaf),
    }] }] })];
  }
  if (current.productId) {
    const product = (categoryB.products || []).find(
      (item) => Number(item?.productArchiveId) === current.productId,
    );
    if (!product) return [recountDomain({
      ...domain,
      items: [],
      categoriesA: [{
        ...categoryA,
        items: [],
        categoriesB: [categoryB],
      }],
    })];
    return [recountDomain({
      ...domain,
      items: [],
      categoriesA: [{
        ...categoryA,
        items: [],
        categoriesB: [{
          ...categoryB,
          items: [],
          products: [product],
        }],
      }],
    })];
  }
  return [recountDomain({
    ...domain,
    items: [],
    categoriesA: [{
      ...categoryA,
      items: [],
      categoriesB: [categoryB],
    }],
  })];
}
