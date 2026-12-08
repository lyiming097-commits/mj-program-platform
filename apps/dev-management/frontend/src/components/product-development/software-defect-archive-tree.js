import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { buildRequirementMindMapSourceTree } from "./requirement-mind-map-layout.js";
import { isArchiveRequirement, softwareArchiveCatalog } from "./archive-requirement-classification.js";

function decorateArchiveNode(node, domain, categoryA, categoryB) {
  const nextDomain = node.kind === "domain" ? node.title : domain;
  const nextCategoryA = node.kind === "category-a" ? node.title : categoryA;
  const nextCategoryB = node.kind === "category-b" ? node.title : categoryB;
  const nextLevel = {
    domain: "productDomain",
    "category-a": "categoryA",
    "category-b": "categoryB",
    product: "product",
  }[node.kind] || "categoryA";
  const product = node.kind === "product" ? node.product : null;
  const catalogChildren = (node.catalogChildren || []).map((child) => decorateArchiveNode(
    child, nextDomain, nextCategoryA, nextCategoryB,
  ));
  const requirementChildren = (node.requirementChildren || []).map((child) => ({
    ...child,
    item: { ...child.item, recordKind: "software" },
  }));
  const children = [...requirementChildren, ...catalogChildren];
  return {
    ...node,
    productSource: "archive",
    productDomain: nextDomain,
    productCategoryA: nextCategoryA,
    productCategoryB: nextCategoryB,
    productScopeLevel: nextLevel,
    productArchiveId: product?.productArchiveId || null,
    productPath: [
      { kind: "productDomain", name: nextDomain },
      ...(nextCategoryA ? [{ kind: "categoryA", name: nextCategoryA }] : []),
      ...(nextCategoryB ? [{ kind: "categoryB", name: nextCategoryB }] : []),
      ...(product?.name ? [{ kind: "product", name: product.name, id: product.productArchiveId }] : []),
    ],
    requirementLabel: "软件需求",
    softwareRequirementCount: (node.softwareRequirementCount || 0)
      + requirementChildren.length
      + catalogChildren.reduce((total, child) => total + (child.softwareRequirementCount || 0), 0),
    catalogChildren,
    requirementChildren,
    children,
  };
}

export function buildSoftwareArchiveTree(requirements = [], products = [], taxonomy = [], scopes = []) {
  const visibleRequirements = (requirements || []).filter(isArchiveRequirement);
  const catalog = softwareArchiveCatalog(products, taxonomy, scopes);
  const source = buildRequirementMindMapSourceTree(buildRequirementProductTree(
    visibleRequirements,
    catalog.items,
    catalog.taxonomy,
  ));
  const children = source.catalogChildren.map((node) => decorateArchiveNode(node, "", "", ""));
  return {
    ...source,
    id: "archive:software",
    title: "产品档案",
    productSource: "archive",
    catalogChildren: children,
    children,
    softwareRequirementCount: visibleRequirements.length,
  };
}
