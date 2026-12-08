import { customProductNodeLevelLabel } from "./custom-product-level.js";

function text(value) {
  return String(value || "").trim();
}

// Applied only by the desktop materials workspace, after live data and history merge.
export function isHiddenMaterialProductDomain(name) {
  return ["合作设备", "合作家具"].includes(text(name));
}

export function filterMaterialProductCatalogTree(tree) {
  return tree.filter((domain) => !isHiddenMaterialProductDomain(domain.name));
}

function sortValue(value) {
  const normalized = Number(value);
  return Number.isFinite(normalized) ? normalized : 1_000_000;
}

function orderedCatalogProducts(products) {
  return [...products].sort((left, right) => (
    sortValue(left.productDomainSortOrder) - sortValue(right.productDomainSortOrder)
    || sortValue(left.categoryASortOrder) - sortValue(right.categoryASortOrder)
    || sortValue(left.categoryBSortOrder) - sortValue(right.categoryBSortOrder)
    || text(left.name).localeCompare(text(right.name), "zh-CN")
    || Number(left.productArchiveId) - Number(right.productArchiveId)
  ));
}

function snapshotProduct(branch) {
  return {
    productArchiveId: Number(branch.productArchiveId) || null,
    productDomain: text(branch.productDomain) || "历史产品域",
    categoryA: text(branch.productCategoryA) || "历史二级分类",
    categoryB: text(branch.productCategoryB) || "历史产品分类",
    name: text(branch.product) || "历史产品",
    abbr: "",
    model: "",
    brand: "",
    kingdeeCode: text(branch.productKingdeeCode),
    hasCoverImage: false,
    isActive: false,
    lifecycle: "历史快照",
  };
}

export function buildVersionProductCatalogTree(branches = [], products = [], taxonomy = [], summaryState = null) {
  const summaries = summaryState?.items || [];
  const summariesById = new Map(summaries.map((item) => [Number(item.productArchiveId), item]));
  const ranks = {
    domain: new Map(),
    categoryA: new Map(),
    categoryB: new Map(),
    product: new Map(),
  };
  orderedCatalogProducts([...taxonomy, ...products]).forEach((item, index) => {
    const domain = text(item.productDomain);
    const categoryA = text(item.categoryA ?? item.productCategoryA);
    const categoryB = text(item.categoryB ?? item.productCategoryB);
    const archiveId = Number(item.productArchiveId) || null;
    if (!ranks.domain.has(domain)) ranks.domain.set(domain, index);
    if (!ranks.categoryA.has(JSON.stringify([domain, categoryA]))) {
      ranks.categoryA.set(JSON.stringify([domain, categoryA]), index);
    }
    if (!ranks.categoryB.has(JSON.stringify([domain, categoryA, categoryB]))) {
      ranks.categoryB.set(JSON.stringify([domain, categoryA, categoryB]), index);
    }
    if (archiveId && !ranks.product.has(archiveId)) ranks.product.set(archiveId, index);
  });

  const branchGroups = new Map();
  branches.forEach((branch) => {
    const archiveId = Number(branch.productArchiveId) || null;
    if (!archiveId) return;
    if (!branchGroups.has(archiveId)) branchGroups.set(archiveId, []);
    branchGroups.get(archiveId).push(branch);
  });

  const productById = new Map();
  orderedCatalogProducts(products).forEach((product) => {
    const archiveId = Number(product.productArchiveId) || null;
    if (archiveId && !productById.has(archiveId)) productById.set(archiveId, { ...product });
  });
  [...summaries, ...branches].forEach((branch) => {
    const archiveId = Number(branch.productArchiveId) || null;
    if (archiveId && !productById.has(archiveId)) productById.set(archiveId, snapshotProduct(branch));
  });

  const domains = new Map();
  const taxonomyCounts = new Map();
  function ensurePath(domain, categoryA, categoryB) {
    if (!domains.has(domain)) domains.set(domain, new Map());
    const categoriesA = domains.get(domain);
    if (!categoriesA.has(categoryA)) categoriesA.set(categoryA, new Map());
    const categoriesB = categoriesA.get(categoryA);
    if (!categoriesB.has(categoryB)) categoriesB.set(categoryB, []);
    return categoriesB.get(categoryB);
  }

  taxonomy.forEach((row) => {
    const productDomain = text(row.productDomain) || "历史产品域";
    const categoryA = text(row.categoryA ?? row.productCategoryA) || "历史二级分类";
    const categoryB = text(row.categoryB ?? row.productCategoryB) || "历史产品分类";
    ensurePath(productDomain, categoryA, categoryB);
    const pathKey = JSON.stringify([productDomain, categoryA, categoryB]);
    taxonomyCounts.set(pathKey, Math.max(
      taxonomyCounts.get(pathKey) || 0,
      Number(row.productCount || 0),
    ));
  });

  productById.forEach((product, archiveId) => {
    const domain = text(product.productDomain) || "历史产品域";
    const categoryA = text(product.categoryA ?? product.productCategoryA) || "历史二级分类";
    const categoryB = text(product.categoryB ?? product.productCategoryB) || "历史产品分类";
    const productBranches = branchGroups.get(archiveId) || [];
    ensurePath(domain, categoryA, categoryB).push({
      ...product,
      productArchiveId: archiveId,
      name: text(product.name ?? product.product) || "历史产品",
      abbr: text(product.abbr),
      model: text(product.model),
      brand: text(product.brand),
      kingdeeCode: text(product.kingdeeCode ?? product.productKingdeeCode),
      hasCoverImage: product.hasCoverImage === true,
      branches: productBranches,
      mainBranchCount: summariesById.get(archiveId)?.mainBranchCount ?? productBranches.filter((branch) => branch.branchType === "main").length,
      versionCount: summariesById.get(archiveId)?.versionCount ?? (
        !summaryState || summaryState.loaded || productBranches.length
          ? productBranches.reduce((total, branch) => total + Number(branch.versionCount || 0), 0)
          : null
      ),
      isHistorical: !products.some((item) => Number(item.productArchiveId) === archiveId),
    });
  });

  const rankCompare = (rankMap, keyFor) => (left, right) => (
    (rankMap.get(keyFor(left)) ?? Number.POSITIVE_INFINITY)
    - (rankMap.get(keyFor(right)) ?? Number.POSITIVE_INFINITY)
    || left.name.localeCompare(right.name, "zh-CN")
  );
  const sum = (items, key) => items.some((item) => item[key] === null)
    ? null : items.reduce((total, item) => total + Number(item[key] || 0), 0);

  return [...domains.entries()].map(([name, categoriesA]) => {
    const categoryANodes = [...categoriesA.entries()].map(([categoryAName, categoriesB]) => {
      const categoryBNodes = [...categoriesB.entries()].map(([categoryBName, productRows]) => {
        const path = { productDomain: name, categoryA: categoryAName, categoryB: categoryBName };
        const pathKey = JSON.stringify([path.productDomain, path.categoryA, path.categoryB]);
        const productNodes = [...productRows].sort((left, right) => (
          (ranks.product.get(left.productArchiveId) ?? Number.POSITIVE_INFINITY)
          - (ranks.product.get(right.productArchiveId) ?? Number.POSITIVE_INFINITY)
          || left.name.localeCompare(right.name, "zh-CN")
        ));
        return {
          name: categoryBName,
          ...path,
          products: productNodes,
          productCount: taxonomyCounts.has(pathKey)
            ? taxonomyCounts.get(pathKey)
            : productNodes.length,
          versionCount: sum(productNodes, "versionCount"),
        };
      }).sort(rankCompare(ranks.categoryB, (node) => JSON.stringify([name, categoryAName, node.name])));
      return {
        name: categoryAName,
        categoriesB: categoryBNodes,
        productCount: sum(categoryBNodes, "productCount"),
        versionCount: sum(categoryBNodes, "versionCount"),
      };
    }).sort(rankCompare(ranks.categoryA, (node) => JSON.stringify([name, node.name])));
    return {
      name,
      categoriesA: categoryANodes,
      productCount: sum(categoryANodes, "productCount"),
      versionCount: sum(categoryANodes, "versionCount"),
    };
  }).sort(rankCompare(ranks.domain, (node) => node.name));
}

function compareCustomNodes(left, right) {
  return sortValue(left.sortOrder) - sortValue(right.sortOrder)
    || (left.apiOrder != null && right.apiOrder != null ? left.apiOrder - right.apiOrder : 0)
    || text(left.name).localeCompare(text(right.name), "zh-CN")
    || Number(left.rawNodeId || 0) - Number(right.rawNodeId || 0);
}

function customTreeKey(treeId) {
  return `custom:tree:${treeId || "history"}`;
}

function customCatalogNodeKey(treeId, nodeId, pathIndex, name) {
  return nodeId
    ? `custom:tree:${treeId || "history"}:node:${nodeId}`
    : `custom:tree:${treeId || "history"}:path:${pathIndex}:${encodeURIComponent(text(name))}`;
}

function customProductKey(treeId, productId) {
  return `custom:tree:${treeId || "history"}:product:${productId}`;
}

function createCustomTreeNode(tree = {}, treeId = null) {
  const isHistorical = tree.historical === true || !tree.id;
  return {
    key: customTreeKey(treeId),
    kind: "tree",
    name: text(tree.name) || (treeId ? `历史自定义产品树 #${treeId}` : "历史自定义产品树"),
    treeId,
    sortOrder: sortValue(tree.sortOrder),
    inactive: !isHistorical && tree.active === false,
    isHistorical,
    loaded: Array.isArray(tree.nodes) || isHistorical,
    canLoad: Boolean(tree.id) && !Array.isArray(tree.nodes),
    declaredProductCount: Number(tree.productCount || 0),
    children: [],
    productCount: 0,
    versionCount: 0,
    nodesById: new Map(),
    pathNodesByKey: new Map(),
  };
}

function createCustomCatalogNode(source, treeId, { depth = null, historical = false, key = "" } = {}) {
  const normalized = {
    ...source,
    depth: depth ?? source?.depth,
  };
  return {
    key: key || customCatalogNodeKey(treeId, Number(source?.id) || null, depth, source?.name),
    treeId,
    rawNodeId: Number(source?.id) || null,
    parentId: source?.parentId == null ? null : Number(source.parentId),
    kind: source?.kind === "domain" ? "domain" : "directory",
    name: text(source?.name) || "历史目录",
    levelLabel: customProductNodeLevelLabel(normalized, source?.path),
    sortOrder: sortValue(source?.sortOrder),
    inactive: !historical && (source?.effectiveActive === false || source?.active === false),
    isHistorical: historical,
    children: [],
    productCount: 0,
    versionCount: 0,
  };
}

function createCustomProductNode(product, treeId) {
  const productId = Number(product?.customProductId || product?.id) || null;
  return {
    key: customProductKey(treeId, productId),
    treeId,
    rawNodeId: productId,
    kind: "product",
    name: text(product?.name) || "历史自定义产品",
    sortOrder: sortValue(product?.sortOrder),
    isHistorical: product?.isHistorical === true,
    product,
    children: [],
    productCount: 1,
    versionCount: product?.versionCount === null ? null : Number(product?.versionCount || 0),
  };
}

function appendChild(parent, child) {
  if (!parent.children.some((item) => item.key === child.key)) parent.children.push(child);
}

function updateCustomCounts(node) {
  if (node.kind === "product") return;
  node.children.sort(compareCustomNodes);
  node.children.forEach(updateCustomCounts);
  node.productCount = node.canLoad ? node.declaredProductCount
    : node.children.reduce((total, child) => total + Number(child.productCount || 0), 0);
  node.versionCount = node.children.some((child) => child.versionCount === null)
    ? null : node.children.reduce((total, child) => total + Number(child.versionCount || 0), 0);
}

export function buildCustomVersionProductCatalogTree(trees = [], products = [], { preserveApiOrder = false } = {}) {
  const treeNodes = new Map();
  const ensureTree = (treeId, snapshot = {}) => {
    const key = treeId || "history";
    if (!treeNodes.has(key)) treeNodes.set(key, createCustomTreeNode(snapshot, treeId));
    return treeNodes.get(key);
  };

  trees.forEach((tree) => {
    const treeId = Number(tree?.id) || null;
    const root = ensureTree(treeId, tree);
    const sourceNodes = Array.isArray(tree?.nodes) ? tree.nodes : [];
    sourceNodes.filter((node) => node.kind !== "product").forEach((node) => {
      const catalogNode = createCustomCatalogNode(node, treeId);
      if (preserveApiOrder) catalogNode.apiOrder = sourceNodes.indexOf(node);
      root.nodesById.set(Number(node.id), catalogNode);
    });
    sourceNodes.filter((node) => node.kind !== "product").forEach((node) => {
      const catalogNode = root.nodesById.get(Number(node.id));
      const parent = node.parentId == null ? root : root.nodesById.get(Number(node.parentId));
      appendChild(parent || root, catalogNode);
    });
  });

  products.forEach((product) => {
    const treeId = Number(product?.customTreeId) || null;
    const root = ensureTree(treeId, {
      id: treeId,
      name: product?.customTreeName,
      historical: true,
    });
    const productId = Number(product?.customProductId || product?.id) || null;
    const liveProduct = (trees.find((tree) => Number(tree?.id) === treeId)?.nodes || [])
      .find((node) => node.kind === "product" && Number(node.id) === productId);
    let parent = liveProduct?.parentId == null ? root : root.nodesById.get(Number(liveProduct.parentId));

    if (!liveProduct) {
      let directoryDepth = 0;
      (Array.isArray(product?.productPath) ? product.productPath : []).forEach((entry, pathIndex) => {
        if (entry?.kind === "product") return;
        if (entry?.kind === "directory") directoryDepth += 1;
        const entryId = Number(entry?.id) || null;
        const pathKey = customCatalogNodeKey(treeId, entryId, pathIndex, entry?.name);
        let catalogNode = (entryId && root.nodesById.get(entryId)) || root.pathNodesByKey.get(pathKey);
        if (!catalogNode) {
          catalogNode = createCustomCatalogNode(entry, treeId, {
            depth: entry?.kind === "directory" ? directoryDepth : 0,
            historical: product.isHistorical === true,
            key: pathKey,
          });
          if (entryId) root.nodesById.set(entryId, catalogNode);
          root.pathNodesByKey.set(pathKey, catalogNode);
        }
        appendChild(parent || root, catalogNode);
        parent = catalogNode;
      });
    }

    const productNode = createCustomProductNode(product, treeId);
    if (preserveApiOrder && liveProduct) productNode.apiOrder = trees.find(tree => Number(tree.id) === treeId).nodes.indexOf(liveProduct);
    appendChild(parent || root, productNode);
  });

  const result = [...treeNodes.values()];
  const treeRanks = new Map(trees.map((tree, index) => [Number(tree.id), index]));
  result.forEach((tree) => {
    updateCustomCounts(tree);
    delete tree.nodesById;
    delete tree.pathNodesByKey;
  });
  return result.sort((left, right) => (
    left.sortOrder - right.sortOrder
    || (preserveApiOrder ? (treeRanks.get(left.treeId) ?? Infinity) - (treeRanks.get(right.treeId) ?? Infinity) : 0)
    || left.name.localeCompare(right.name, "zh-CN")
    || Number(left.treeId || 0) - Number(right.treeId || 0)
  ));
}
