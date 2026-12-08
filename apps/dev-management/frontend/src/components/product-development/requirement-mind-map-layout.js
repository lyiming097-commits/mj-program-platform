import { markRaw } from "vue";
import { resolveArchiveRequirementProducts } from "./archive-product-ownership.js";
import { isCountedArchiveProduct } from "./requirement-filter-counts.js";

export const REQUIREMENT_CATALOG_ROOT_ID = "requirement-catalog-root";

const MIND_MAP_VIRTUALIZATION_THRESHOLD = 80;

export const REQUIREMENT_MIND_MAP_METRICS = Object.freeze({
  rootWidth: 184,
  rootHeight: 52,
  directoryWidth: 196,
  directoryHeight: 60,
  productWidth: 248,
  productHeight: 62,
  requirementWidth: 280,
  requirementHeight: 92,
  horizontalGap: 40,
  verticalGap: 14,
  startX: 40,
  startY: 0,
});

function text(value) {
  return String(value ?? "").trim();
}

function normalizedSearch(value) {
  return text(value).toLocaleLowerCase("zh-CN");
}

function matchesSearch(values, query) {
  return values.some((value) => normalizedSearch(value).includes(query));
}

export function requirementMatches(item, query) {
  return matchesSearch([
    item?.id,
    item?.requirementNo,
    item?.title,
    item?.requirementType,
    item?.owner,
    item?.createdBy,
    item?.createdByUserId,
    item?.customer,
    item?.productDomain,
    item?.productCategoryA,
    item?.productCategoryB,
    item?.levelFour,
    item?.product,
    item?.productKingdeeCode,
  ], query);
}

function productMatches(product, path, query) {
  return matchesSearch([
    ...path,
    product?.name,
    product?.abbr,
    product?.brand,
    product?.model,
    product?.kingdeeCode,
    product?.lifecycle,
  ], query);
}

function catalogNodeKey(level, path) {
  return `${level}:${path.map((part) => encodeURIComponent(text(part))).join("/")}`;
}

function withReadOnlySoftwarePaths(tree = [], items = []) {
  const next = tree.map((domain) => ({
    ...domain,
    categoriesA: (domain.categoriesA || []).map((categoryA) => ({
      ...categoryA,
      categoriesB: (categoryA.categoriesB || []).map((categoryB) => ({
        ...categoryB,
        products: [...(categoryB.products || [])],
      })),
    })),
  }));
  let order = next.reduce((max, domain) => Math.max(max, Number(domain.order) || 0), 0) + 1;

  for (const item of items || []) {
    const domainName = text(item?.productDomain);
    const categoryAName = text(item?.productCategoryA);
    const categoryBName = text(item?.productCategoryB);
    const productId = Number(item?.productArchiveId) || 0;
    const productName = text(item?.product)
      || text(item?.productPath?.find((part) => part?.kind === "product")?.name)
      || "历史产品";
    const level = text(item?.productScopeLevel);
    if (!domainName || !["productDomain", "categoryA", "categoryB", "product"].includes(level)) continue;
    if (level !== "productDomain" && !categoryAName) continue;
    if ((level === "categoryB" || level === "product") && !categoryBName) continue;
    if (level === "product" && !productId) continue;

    const domainKey = catalogNodeKey("domain", [domainName]);
    let domain = next.find((node) => node.key === domainKey);
    if (!domain) {
      domain = {
        key: domainKey, name: domainName, count: 0, productCount: null,
        hasChildren: true, isHistorical: true, order: order++, items: [], proposalItems: [], categoriesA: [],
      };
      next.push(domain);
    }
    if (level === "productDomain") continue;

    const categoryAKey = catalogNodeKey("category-a", [domainName, categoryAName]);
    let categoryA = domain.categoriesA.find((node) => node.key === categoryAKey);
    if (!categoryA) {
      categoryA = {
        key: categoryAKey, name: categoryAName, count: 0, productCount: null,
        hasChildren: true, isHistorical: true, order: order++, items: [], proposalItems: [], categoriesB: [],
      };
      domain.categoriesA.push(categoryA);
    }
    if (level === "categoryA") continue;

    const categoryBKey = catalogNodeKey("category-b", [domainName, categoryAName, categoryBName]);
    let categoryB = categoryA.categoriesB.find((node) => node.key === categoryBKey);
    if (!categoryB) {
      categoryB = {
        key: categoryBKey, name: categoryBName, count: 0, productCount: null,
        hasChildren: true, isHistorical: true, order: order++, items: [], proposalItems: [], products: [],
      };
      categoryA.categoriesB.push(categoryB);
    }
    if (level !== "product") continue;

    const productKey = catalogNodeKey("product", [
      domainName, categoryAName, categoryBName, `${productId}:${productName}`,
    ]);
    if (!categoryB.products.some((product) => product.key === productKey)) {
      categoryB.products.push({
        key: productKey, name: productName, productArchiveId: productId,
        kingdeeCode: text(item?.productKingdeeCode), abbr: "", model: "", brand: "",
        hasCoverImage: false, isHistorical: true, isActive: false, lifecycle: "",
        count: 0, order: order++, items: [], proposalItems: [],
      });
    }
  }
  return next;
}

export function requirementMindMapNodeId(requirement) {
  return `requirement:${encodeURIComponent(text(requirement?.viewKey ?? requirement?.id))}`;
}

export function separateRequirementMindMapProposals(tree = [], pendingReviewStage = "待审核") {
  const isProposal = (item) => item.originApp === "maijie-mall" && item.stage === pendingReviewStage;

  function separate(node) {
    const childKey = ["categoriesA", "categoriesB", "products"]
      .find((key) => Array.isArray(node[key]));
    const children = childKey ? node[childKey].map(separate) : [];
    const proposalItems = (node.items || []).filter(isProposal);
    const items = (node.items || []).filter((item) => !isProposal(item));
    return {
      ...node,
      items,
      proposalItems,
      count: items.length + children.reduce((total, child) => total + child.count, 0),
      proposalCount: proposalItems.length + children.reduce((total, child) => total + child.proposalCount, 0),
      ...(childKey ? { [childKey]: children } : {}),
    };
  }
  return tree.map(separate);
}

export function filterRequirementMindMapTree(tree = [], searchQuery = "", options = {}) {
  const query = normalizedSearch(searchQuery);
  if (options.preserveCatalog) {
    const matches = (item) => (!options.requirementPredicate || options.requirementPredicate(item))
      && (!query || requirementMatches(item, query));
    function project(node) {
      const childKey = ["categoriesA", "categoriesB", "products"].find((key) => Array.isArray(node[key]));
      const children = childKey ? node[childKey].map(project) : [];
      const items = (node.items || []).filter(matches);
      const proposalItems = (node.proposalItems || []).filter(matches);
      return {
        ...node,
        items, proposalItems,
        count: items.length + children.reduce((total, child) => total + child.count, 0),
        proposalCount: proposalItems.length + children.reduce((total, child) => total + child.proposalCount, 0),
        ...(childKey ? { [childKey]: children } : {}),
      };
    }
    return tree.map(project);
  }
  if (!query) return tree;

  return tree.flatMap((domain) => {
    const domainItems = (domain.items || []).filter((item) => requirementMatches(item, query));
    const domainProposals = (domain.proposalItems || []).filter((item) => requirementMatches(item, query));
    const categoriesA = (domain.categoriesA || []).flatMap((categoryA) => {
      const categoryAItems = (categoryA.items || []).filter((item) => requirementMatches(item, query));
      const categoryAProposals = (categoryA.proposalItems || []).filter((item) => requirementMatches(item, query));
      const categoriesB = (categoryA.categoriesB || []).flatMap((categoryB) => {
        const path = [domain.name, categoryA.name, categoryB.name];
        const categoryMatches = matchesSearch(path, query);
        const categoryBItems = (categoryB.items || []).filter((item) => requirementMatches(item, query));
        const categoryBProposals = (categoryB.proposalItems || []).filter((item) => requirementMatches(item, query));
        const products = (categoryB.products || []).flatMap((product) => {
          const items = (product.items || []).filter((item) => requirementMatches(item, query));
          const proposalItems = (product.proposalItems || []).filter((item) => requirementMatches(item, query));
          if (!productMatches(product, path, query) && !items.length && !proposalItems.length) return [];
          return [{ ...product, count: items.length, proposalCount: proposalItems.length, items, proposalItems }];
        });
        if (!categoryMatches && !categoryBItems.length && !categoryBProposals.length && !products.length) return [];
        return [{
          ...categoryB,
          items: categoryBItems,
          proposalItems: categoryBProposals,
          count: categoryBItems.length + products.reduce((total, product) => total + product.count, 0),
          proposalCount: categoryBProposals.length + products.reduce((total, product) => total + product.proposalCount, 0),
          productCount: products.length,
          hasChildren: Boolean(categoryBItems.length || categoryBProposals.length || products.length),
          products,
        }];
      });
      if (!matchesSearch([domain.name, categoryA.name], query) && !categoryAItems.length && !categoryAProposals.length && !categoriesB.length) return [];
      return [{
        ...categoryA,
        items: categoryAItems,
        proposalItems: categoryAProposals,
        count: categoryAItems.length + categoriesB.reduce((total, categoryB) => total + categoryB.count, 0),
        proposalCount: categoryAProposals.length + categoriesB.reduce((total, categoryB) => total + categoryB.proposalCount, 0),
        productCount: categoriesB.reduce((total, categoryB) => total + categoryB.productCount, 0),
        hasChildren: Boolean(categoryAItems.length || categoryAProposals.length || categoriesB.length),
        categoriesB,
      }];
    });
    if (!matchesSearch([domain.name], query) && !domainItems.length && !domainProposals.length && !categoriesA.length) return [];
    return [{
      ...domain,
      items: domainItems,
      proposalItems: domainProposals,
      count: domainItems.length + categoriesA.reduce((total, categoryA) => total + categoryA.count, 0),
      proposalCount: domainProposals.length + categoriesA.reduce((total, categoryA) => total + categoryA.proposalCount, 0),
      productCount: categoriesA.reduce((total, categoryA) => total + categoryA.productCount, 0),
      hasChildren: Boolean(domainItems.length || domainProposals.length || categoriesA.length),
      categoriesA,
    }];
  });
}

// Collect projected records rather than applying a second, different search to batch actions.
export function collectRequirementMindMapItems(tree) {
  const items = [];
  function visit(node) {
    if (node.kind === "requirement") { items.push(node.item); return; }
    items.push(...(node.items || []), ...(node.proposalItems || []));
    const children = node.children || node.categoriesA || node.categoriesB || node.products || [];
    children.forEach(visit);
  }
  (Array.isArray(tree) ? tree : tree ? [tree] : []).forEach(visit);
  return items;
}

export function collectRequirementMindMapExpandedIds(tree = []) {
  const expanded = new Set();
  tree.forEach((domain) => {
    if (domain.items?.length || domain.proposalItems?.length || domain.categoriesA?.length) expanded.add(domain.key);
    (domain.categoriesA || []).forEach((categoryA) => {
      if (categoryA.items?.length || categoryA.proposalItems?.length || categoryA.categoriesB?.length) expanded.add(categoryA.key);
      (categoryA.categoriesB || []).forEach((categoryB) => {
        if (categoryB.items?.length || categoryB.proposalItems?.length || categoryB.products?.length) expanded.add(categoryB.key);
        for (const item of [...(categoryB.items || []), ...(categoryB.proposalItems || [])]) {
          if (item.productScopeLevel === "levelFour") expanded.add(catalogNodeKey("level-four", [domain.name, categoryA.name, categoryB.name, item.levelFour]));
        }
        (categoryB.products || []).forEach((product) => {
          if (product.levelFour) expanded.add(catalogNodeKey("level-four", [domain.name, categoryA.name, categoryB.name, product.levelFour]));
          if (product.items?.length || product.proposalItems?.length) expanded.add(product.key);
        });
      });
    });
  });
  return expanded;
}

export function buildRequirementMindMapSourceTree(tree = [], { readOnlySoftwareRequirements = [] } = {}) {
  const products = tree.flatMap((domain) => (domain.categoriesA || []).flatMap((categoryA) => (
    (categoryA.categoriesB || []).flatMap((categoryB) => (categoryB.products || [])
      .filter((product) => !product.isHistorical)
      .map((product) => ({ ...product, productDomain: domain.name, categoryA: categoryA.name, categoryB: categoryB.name })))
  )));
  readOnlySoftwareRequirements = resolveArchiveRequirementProducts(readOnlySoftwareRequirements, products);
  let productCount = 0;
  let requirementCount = 0;
  let softwareRequirementCount = 0;
  const softwareByScope = new Map();
  const scopeKey = (...parts) => parts.map((part) => encodeURIComponent(text(part))).join("/");
  for (const item of readOnlySoftwareRequirements || []) {
    const domain = text(item?.productDomain);
    const categoryA = text(item?.productCategoryA);
    const categoryB = text(item?.productCategoryB);
    const level = text(item?.productScopeLevel);
    const key = level === "productDomain" ? scopeKey("productDomain", domain) : level === "categoryA"
      ? scopeKey("categoryA", domain, categoryA)
      : level === "categoryB"
        ? scopeKey("categoryB", domain, categoryA, categoryB)
        : level === "product"
          ? scopeKey("product", domain, categoryA, categoryB, Number(item?.productArchiveId) || 0)
          : "";
    if (!key) continue;
    if (!softwareByScope.has(key)) softwareByScope.set(key, []);
    softwareByScope.get(key).push({
      ...item,
      viewKey: `software:${item.id}`,
      recordKind: "software",
      isReadOnlySoftwareRequirement: true,
    });
    softwareRequirementCount += 1;
  }

  function softwareNodes(items = []) {
    return items.map((item) => ({
      id: requirementMindMapNodeId(item),
      kind: "requirement",
      title: item.title,
      requirementCount: 0,
      softwareRequirementCount: 1,
      isReadOnlySoftwareRequirement: true,
      item,
      children: [],
    }));
  }

  function requirementNodes(items = [], isProposal = false) {
    if (!isProposal) requirementCount += items.length;
    return items.map((item) => ({
      id: requirementMindMapNodeId(item),
      kind: "requirement",
      title: item.title,
      requirementCount: isProposal ? 0 : 1,
      proposalCount: isProposal ? 1 : 0,
      item,
      children: [],
    }));
  }

  function directRequirementNodes(node, relatedSoftware = []) {
    return [
      ...requirementNodes(node.items || []),
      ...requirementNodes(node.proposalItems || [], true),
      ...relatedSoftware,
    ];
  }

  const domains = withReadOnlySoftwarePaths(tree, readOnlySoftwareRequirements).map((domain) => {
    const categoriesA = (domain.categoriesA || []).map((categoryA) => {
      const categoriesB = (categoryA.categoriesB || []).map((categoryB) => {
        const products = (categoryB.products || []).map((product) => {
          if (isCountedArchiveProduct(product)) productCount += 1;
          const relatedSoftware = softwareNodes(softwareByScope.get(scopeKey(
            "product", domain.name, categoryA.name, categoryB.name, Number(product.productArchiveId) || 0,
          )));
          const requirementChildren = directRequirementNodes(product, relatedSoftware);
          return {
            id: product.key,
            kind: "product",
            title: product.name,
            requirementCount: product.items?.length || 0,
            softwareRequirementCount: relatedSoftware.length,
            proposalCount: product.proposalCount || 0,
            product,
            isHistorical: product.isHistorical,
            productScopeLevel: "product",
            productArchiveId: product.productArchiveId,
            levelFour: product.levelFour || "",
            productDomain: domain.name,
            categoryA: categoryA.name,
            categoryB: categoryB.name,
            requirementLabel: "硬件需求",
            requirementChildren,
            catalogChildren: [],
            children: requirementChildren,
          };
        });
        const relatedSoftware = softwareNodes(softwareByScope.get(scopeKey("categoryB", domain.name, categoryA.name, categoryB.name)));
        const directChildren = directRequirementNodes(categoryB, relatedSoftware);
        const fourthGroups = new Map();
        function group(leaf) {
          if (!fourthGroups.has(leaf)) fourthGroups.set(leaf, {
            id: catalogNodeKey("level-four", [domain.name, categoryA.name, categoryB.name, leaf]),
            kind: "level-four", title: leaf, productScopeLevel: "levelFour",
            productDomain: domain.name, categoryA: categoryA.name, categoryB: categoryB.name, levelFour: leaf,
            productCount: 0, requirementCount: 0, proposalCount: 0, softwareRequirementCount: 0,
            requirementChildren: [], catalogChildren: [], children: [],
          });
          return fourthGroups.get(leaf);
        }
        const requirementChildren = directChildren.filter((child) => {
          if (child.item?.productScopeLevel !== "levelFour" || !child.item.levelFour) return true;
          const node = group(child.item.levelFour);
          node.requirementChildren.push(child);
          node.requirementCount += child.requirementCount;
          node.proposalCount += child.proposalCount;
          return false;
        });
        const directProducts = products.filter((product) => {
          if (!product.levelFour) return true;
          const node = group(product.levelFour);
          node.catalogChildren.push(product);
          node.productCount += Number(isCountedArchiveProduct(product.product));
          node.requirementCount += product.requirementCount;
          node.proposalCount += product.proposalCount;
          node.softwareRequirementCount += product.softwareRequirementCount;
          return false;
        });
        // Empty scopes remain selectable in the directory picker. The map shows demand.
        const fourthNodes = [...fourthGroups.values()];
        for (const node of fourthNodes) node.children = [...node.requirementChildren, ...node.catalogChildren];
        const catalogChildren = [...fourthNodes, ...directProducts];
        return {
          id: categoryB.key,
          kind: "category-b",
          title: categoryB.name,
          productCount: categoryB.productCount != null && Number.isFinite(Number(categoryB.productCount))
            ? Number(categoryB.productCount)
            : products.filter(isCountedArchiveProduct).length,
          requirementCount: categoryB.count || 0,
          softwareRequirementCount: relatedSoftware.length
            + products.reduce((total, product) => total + (product.softwareRequirementCount || 0), 0),
          proposalCount: categoryB.proposalCount || 0,
          hasChildren: categoryB.hasChildren !== false,
          productDomain: domain.name,
          categoryA: categoryA.name,
          categoryB: categoryB.name,
          requirementLabel: "硬件需求",
          isHistorical: categoryB.isHistorical,
          productScopeLevel: "categoryB",
          requirementChildren,
          catalogChildCount: catalogChildren.length,
          catalogChildren,
          children: [...requirementChildren, ...catalogChildren],
        };
      });
      const relatedSoftware = softwareNodes(softwareByScope.get(scopeKey("categoryA", domain.name, categoryA.name)));
      const requirementChildren = directRequirementNodes(categoryA, relatedSoftware);
      return {
        id: categoryA.key,
        kind: "category-a",
        title: categoryA.name,
        productCount: categoryA.productCount != null && Number.isFinite(Number(categoryA.productCount))
          ? Number(categoryA.productCount)
          : categoriesB.reduce((total, categoryB) => total + categoryB.productCount, 0),
        requirementCount: categoryA.count || 0,
        softwareRequirementCount: relatedSoftware.length
          + categoriesB.reduce((total, categoryB) => total + (categoryB.softwareRequirementCount || 0), 0),
        proposalCount: categoryA.proposalCount || 0,
        hasChildren: categoryA.hasChildren !== false,
        productDomain: domain.name,
        categoryA: categoryA.name,
        requirementLabel: "硬件需求",
        isHistorical: categoryA.isHistorical,
        productScopeLevel: "categoryA",
        requirementChildren,
        catalogChildCount: categoriesB.length,
        catalogChildren: categoriesB,
        children: [...requirementChildren, ...categoriesB],
      };
    });
    const relatedSoftware = softwareNodes(softwareByScope.get(scopeKey("productDomain", domain.name)));
    const requirementChildren = directRequirementNodes(domain, relatedSoftware);
    return {
      id: domain.key,
      kind: "domain",
      title: domain.name,
      productCount: domain.productCount != null && Number.isFinite(Number(domain.productCount))
        ? Number(domain.productCount)
        : categoriesA.reduce((total, categoryA) => total + categoryA.productCount, 0),
      requirementCount: domain.count || 0,
      softwareRequirementCount: relatedSoftware.length
        + categoriesA.reduce((total, categoryA) => total + (categoryA.softwareRequirementCount || 0), 0),
      proposalCount: domain.proposalCount || 0,
      hasChildren: domain.hasChildren !== false,
      productDomain: domain.name,
      requirementLabel: "硬件需求",
      isHistorical: domain.isHistorical,
      productScopeLevel: "productDomain",
      requirementChildren,
      catalogChildren: categoriesA,
      children: [...requirementChildren, ...categoriesA],
    };
  });

  function labelByActualKind(node) {
    const hardware = Number(node.requirementCount) || 0;
    const software = Number(node.softwareRequirementCount) || 0;
    node.requirementLabel = software ? hardware ? "需求" : "软件需求" : "硬件需求";
    (node.catalogChildren || []).forEach(labelByActualKind);
  }
  domains.forEach(labelByActualKind);
  return {
    id: REQUIREMENT_CATALOG_ROOT_ID,
    kind: "root",
    title: "产品档案",
    productCount: domains.reduce((total, domain) => total + domain.productCount, 0) || productCount,
    requirementCount,
    softwareRequirementCount,
    proposalCount: domains.reduce((total, domain) => total + domain.proposalCount, 0),
    requirementChildren: [],
    catalogChildren: domains,
    children: domains,
  };
}

function productNodeHeight(nodeId, productNodeHeights) {
  const rawHeight = productNodeHeights instanceof Map
    ? productNodeHeights.get(nodeId)
    : productNodeHeights?.[nodeId];
  const height = Number(rawHeight);
  if (!Number.isFinite(height) || height <= 0) return REQUIREMENT_MIND_MAP_METRICS.productHeight;
  return Math.max(REQUIREMENT_MIND_MAP_METRICS.productHeight, Math.ceil(height));
}

export function normalizeRequirementMindMapRequirementNodeSize(rawSize) {
  const rawHeight = Number(rawSize?.height);
  const height = Number.isFinite(rawHeight) && rawHeight > 0
    ? Math.max(REQUIREMENT_MIND_MAP_METRICS.requirementHeight, Math.ceil(rawHeight))
    : REQUIREMENT_MIND_MAP_METRICS.requirementHeight;
  return { width: REQUIREMENT_MIND_MAP_METRICS.requirementWidth, height };
}

function requirementNodeSize(nodeId, requirementNodeSizes) {
  const rawSize = requirementNodeSizes instanceof Map
    ? requirementNodeSizes.get(nodeId)
    : requirementNodeSizes?.[nodeId];
  return normalizeRequirementMindMapRequirementNodeSize(rawSize);
}

function dimensions(kind, nodeId, productNodeHeights, requirementNodeSizes) {
  if (kind === "root") {
    return {
      width: REQUIREMENT_MIND_MAP_METRICS.rootWidth,
      height: REQUIREMENT_MIND_MAP_METRICS.rootHeight,
    };
  }
  if (kind === "product") {
    return {
      width: REQUIREMENT_MIND_MAP_METRICS.productWidth,
      height: productNodeHeight(nodeId, productNodeHeights),
    };
  }
  if (kind === "requirement") {
    return requirementNodeSize(nodeId, requirementNodeSizes);
  }
  return {
    width: REQUIREMENT_MIND_MAP_METRICS.directoryWidth,
    height: REQUIREMENT_MIND_MAP_METRICS.directoryHeight,
  };
}

function buildLayoutNode(
  source,
  depth,
  expandedIds,
  parentId,
  parentById,
  sourceById,
  productNodeHeights,
  requirementNodeSizes,
) {
  const { width, height } = dimensions(
    source.kind,
    source.id,
    productNodeHeights,
    requirementNodeSizes,
  );
  const visibleSourceChildren = source.children || [];
  const expandable = visibleSourceChildren.length > 0 || source.hasChildren === true;
  const expanded = source.kind === "root" || (expandable && expandedIds.has(source.id));
  const children = expanded
    ? visibleSourceChildren.map((child) => buildLayoutNode(
      child,
      depth + 1,
      expandedIds,
      source.id,
      parentById,
      sourceById,
      productNodeHeights,
      requirementNodeSizes,
    ))
    : [];
  const childrenHeight = children.reduce(
    (total, child, index) => total + child.subtreeHeight + (index ? REQUIREMENT_MIND_MAP_METRICS.verticalGap : 0),
    0,
  );

  parentById.set(source.id, parentId);
  sourceById.set(source.id, source);
  return {
    id: source.id,
    source,
    depth,
    expanded,
    expandable,
    childCount: visibleSourceChildren.length,
    catalogChildCount: source.catalogChildCount ?? (source.catalogChildren || []).length,
    directRequirementCount: (source.requirementChildren || []).filter((child) => !child.proposalCount && !child.isReadOnlySoftwareRequirement).length,
    directSoftwareRequirementCount: (source.requirementChildren || []).filter((child) => child.isReadOnlySoftwareRequirement).length,
    directProposalCount: (source.requirementChildren || []).filter((child) => child.proposalCount).length,
    x: 0,
    y: 0,
    width,
    height,
    subtreeHeight: Math.max(height, childrenHeight),
    children,
  };
}

function positionSubtree(node, x, y) {
  node.x = x;
  node.y = y + (node.subtreeHeight - node.height) / 2;
  if (!node.children.length) return;

  const childrenHeight = node.children.reduce(
    (total, child, index) => total + child.subtreeHeight + (index ? REQUIREMENT_MIND_MAP_METRICS.verticalGap : 0),
    0,
  );
  const childX = node.x + node.width + REQUIREMENT_MIND_MAP_METRICS.horizontalGap;
  let childY = y + (node.subtreeHeight - childrenHeight) / 2;
  node.children.forEach((child) => {
    positionSubtree(child, childX, childY);
    childY += child.subtreeHeight + REQUIREMENT_MIND_MAP_METRICS.verticalGap;
  });
}

function selectedPath(selectedNodeId, parentById) {
  const path = new Set();
  let current = selectedNodeId;
  while (current) {
    path.add(current);
    current = parentById.get(current) || "";
  }
  return path;
}

function nodeType(kind) {
  if (kind === "root") return "catalog-root";
  if (kind === "product") return "catalog-product";
  if (kind === "requirement") return "catalog-requirement";
  return "catalog-directory";
}

function boundsOf(nodes) {
  if (!nodes.length) return { minX: 0, minY: 0, maxX: 0, maxY: 0 };
  return nodes.reduce((bounds, node) => ({
    minX: Math.min(bounds.minX, node.position.x),
    minY: Math.min(bounds.minY, node.position.y),
    maxX: Math.max(bounds.maxX, node.position.x + Number.parseFloat(node.style.width)),
    maxY: Math.max(bounds.maxY, node.position.y + Number.parseFloat(node.style.height)),
  }), {
    minX: Number.POSITIVE_INFINITY,
    minY: Number.POSITIVE_INFINITY,
    maxX: Number.NEGATIVE_INFINITY,
    maxY: Number.NEGATIVE_INFINITY,
  });
}

export function buildRequirementMindMapLayout(tree = [], options = {}) {
  return buildRequirementMindMapLayoutFromSource(buildRequirementMindMapSourceTree(tree), options);
}

export function buildRequirementMindMapLayoutFromSource(source, options = {}) {
  const expandedIds = new Set(options.expandedIds || []);
  if (!source) {
    return {
      nodes: [], edges: flyweightEmptyEdges, bounds: boundsOf([]), parentById: new Map(),
      sourceById: new Map(), activePath: new Set(), productCount: 0, requirementCount: 0,
    };
  }
  const parentById = new Map();
  const sourceById = new Map();
  const root = buildLayoutNode(
    source,
    0,
    expandedIds,
    "",
    parentById,
    sourceById,
    options.productNodeHeights,
    options.requirementNodeSizes,
  );
  positionSubtree(root, REQUIREMENT_MIND_MAP_METRICS.startX, REQUIREMENT_MIND_MAP_METRICS.startY);
  const activePath = selectedPath(options.selectedNodeId || "", parentById);
  const nodes = [];
  const edges = [];

  function collect(node) {
    const onActivePath = activePath.has(node.id);
    nodes.push({
      id: node.id,
      type: nodeType(node.source.kind),
      position: { x: node.x, y: node.y },
      draggable: false,
      connectable: false,
      selectable: node.source.kind !== "loading",
      focusable: false,
      style: { width: `${node.width}px`, height: `${node.height}px` },
      data: {
        ...node.source,
        expanded: node.expanded,
        expandable: node.expandable,
        childCount: node.childCount,
        catalogChildCount: node.catalogChildCount,
        directRequirementCount: node.directRequirementCount,
        directSoftwareRequirementCount: node.directSoftwareRequirementCount,
        directProposalCount: node.directProposalCount,
        onActivePath,
        selected: node.id === options.selectedNodeId,
      },
    });
    node.children.forEach((child) => {
      const active = activePath.has(node.id) && activePath.has(child.id);
      edges.push({
        id: `edge:${node.id}:${child.id}`,
        source: node.id,
        target: child.id,
        sourceHandle: "right",
        targetHandle: "left",
        type: "default",
        selectable: false,
        focusable: false,
        interactionWidth: 0,
        data: { active },
        style: {
          stroke: active ? "#002FA7" : "#C9CED6",
          strokeWidth: active ? 2 : 1.25,
        },
      });
      collect(child);
    });
  }

  collect(root);
  // Supply the geometry we already calculated before VueFlow mounts cards.
  // Without it, unmeasured offscreen nodes have zero area and are all rendered
  // even when VueFlow's viewport culling is enabled.
  const virtualized = options.virtualize === true && nodes.length > MIND_MAP_VIRTUALIZATION_THRESHOLD;
  if (virtualized) {
    for (const node of nodes) {
      const width = Number.parseFloat(node.style.width);
      const height = Number.parseFloat(node.style.height);
      node.dimensions = markRaw({ width, height });
      // VueFlow normally updates computedPosition in the mounted node wrapper.
      // Culled nodes have no wrapper, so their visibility and edge endpoints
      // must receive the new absolute position with every layout projection.
      node.computedPosition = markRaw({ ...node.position, z: 0 });
      const handle = (id, type, position, x) => ({
        id, type, position, nodeId: node.id, x, y: height / 2 - 3, width: 6, height: 6,
      });
      node.handleBounds = markRaw({
        source: [handle("right", "source", "right", width - 3)],
        target: [handle("left", "target", "left", -3)],
      });
    }
  }
  return {
    nodes,
    edges,
    virtualized,
    bounds: boundsOf(nodes),
    parentById,
    sourceById,
    activePath,
    productCount: source.productCount,
    requirementCount: source.requirementCount,
  };
}

const flyweightEmptyEdges = Object.freeze([]);
