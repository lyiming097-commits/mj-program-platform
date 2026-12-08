import assert from "node:assert/strict";
import test from "node:test";

import {
  buildRequirementProductTree,
  filterRequirementMindMapCatalog,
} from "./requirement-product-tree.js";

function requirement(id, domain, categoryA, categoryB, product, productArchiveId = id) {
  return { id, productDomain: domain, productCategoryA: categoryA, productCategoryB: categoryB, product, productArchiveId };
}

test("builds the four-level Product Archive hierarchy with aggregate counts", () => {
  const tree = buildRequirementProductTree([
    requirement(1, "域甲", "分类甲", "产品分类一", "产品一", 10),
    requirement(2, "域甲", "分类甲", "产品分类一", "产品一", 10),
    requirement(3, "域甲", "分类乙", "产品分类二", "产品二", 20),
    requirement(4, "域乙", "分类甲", "产品分类一", "产品三", 30),
  ]);
  assert.equal(tree.length, 2);
  assert.equal(tree[0].count, 3);
  assert.deepEqual(tree[0].categoriesA.map((node) => [node.name, node.count]), [["分类甲", 2], ["分类乙", 1]]);
  assert.equal(tree[0].categoriesA[0].categoriesB[0].products[0].count, 2);
  assert.deepEqual(tree[0].categoriesA[0].categoriesB[0].products[0].items.map((item) => item.id), [1, 2]);
});

test("keeps duplicate names on different paths and products with distinct archive IDs separate", () => {
  const tree = buildRequirementProductTree([
    requirement(1, "域甲", "共同分类", "共同产品分类", "同名产品", 10),
    requirement(2, "域乙", "共同分类", "共同产品分类", "同名产品", 20),
    requirement(3, "域乙", "共同分类", "共同产品分类", "同名产品", 21),
  ]);
  assert.notEqual(tree[0].categoriesA[0].key, tree[1].categoriesA[0].key);
  assert.equal(tree[1].categoriesA[0].categoriesB[0].products.length, 2);
});

test("uses Product Archive sort order and places historical paths after live paths", () => {
  const products = [
    { productArchiveId: 2, productDomain: "域乙", categoryA: "分类二", categoryB: "产品分类二", name: "产品二", productDomainSortOrder: 1 },
    { productArchiveId: 1, productDomain: "域甲", categoryA: "分类一", categoryB: "产品分类一", name: "产品一", productDomainSortOrder: 2 },
  ];
  const tree = buildRequirementProductTree([
    requirement(1, "历史域", "历史分类", "历史产品分类", "历史产品", 99),
    requirement(2, "域甲", "分类一", "产品分类一", "产品一", 1),
    requirement(3, "域乙", "分类二", "产品分类二", "产品二", 2),
  ], products);
  assert.deepEqual(tree.map((node) => node.name), ["域乙", "域甲", "历史域"]);
});

test("keeps missing historical snapshots visible under explicit history nodes", () => {
  const tree = buildRequirementProductTree([requirement(1, "", "", "", "", 0)]);
  assert.equal(tree[0].name, "历史产品域");
  assert.equal(tree[0].categoriesA[0].name, "历史二级分类");
  assert.equal(tree[0].categoriesA[0].categoriesB[0].name, "历史产品分类");
  assert.equal(tree[0].categoriesA[0].categoriesB[0].products[0].name, "历史产品");
});

test("keeps inactive Product Archive products at their current directory", () => {
  const products = [
    { productArchiveId: 10, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "产品甲", kingdeeCode: "KD-10", isActive: true },
    { productArchiveId: 20, productDomain: "域乙", categoryA: "二级乙", categoryB: "分类乙", name: "产品乙", isActive: false },
  ];
  const taxonomy = [
    { productDomain: "域甲", categoryA: "二级甲", categoryB: "空分类", productDomainSortOrder: 1, categoryASortOrder: 1, categoryBSortOrder: 1 },
  ];
  const tree = buildRequirementProductTree([], products, taxonomy);

  assert.deepEqual(tree.map((domain) => [domain.name, domain.count]), [["域甲", 0], ["域乙", 0]]);
  assert.deepEqual(
    tree[0].categoriesA[0].categoriesB.map((category) => [category.name, category.products.length, category.count]),
    [["空分类", 0, 0], ["分类甲", 1, 0]],
  );
  assert.equal(tree[0].categoriesA[0].categoriesB[1].products[0].kingdeeCode, "KD-10");
});

test("directory product totals count active products only and ignore stale taxonomy totals", () => {
  const products = [
    { productArchiveId: 10, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "有效产品", isActive: true, lifecycle: "成熟产品" },
    { productArchiveId: 11, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "停用产品", isActive: false, lifecycle: "新产品" },
    { productArchiveId: 12, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "淘汰产品", isActive: true, lifecycle: "淘汰产品" },
    { productArchiveId: 13, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "已下架产品", isActive: true, lifecycle: "成熟产品", status: "已下架" },
  ];
  const tree = buildRequirementProductTree([], products, [{
    productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", productCount: 99,
  }]);
  const domain = tree[0];
  const categoryA = domain.categoriesA[0];
  const categoryB = categoryA.categoriesB[0];

  assert.equal(categoryB.products.length, 4, "inactive products remain available in the directory");
  assert.deepEqual([categoryB.productCount, categoryA.productCount, domain.productCount], [1, 1, 1]);
});

test("attaches requirements to preloaded catalog products without duplicating nodes", () => {
  const products = [
    { productArchiveId: 10, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "产品甲" },
  ];
  const tree = buildRequirementProductTree([
    requirement(1, "域甲", "二级甲", "分类甲", "产品甲", 10),
  ], products);

  const productNodes = tree[0].categoriesA[0].categoriesB[0].products;
  assert.equal(productNodes.length, 1);
  assert.equal(productNodes[0].count, 1);
  assert.deepEqual(productNodes[0].items.map((item) => item.id), [1]);
});

test("attaches a Mall pending requirement to its stable Product Archive product", () => {
  const products = [
    { productArchiveId: 456, productDomain: "商城域", categoryA: "二级目录", categoryB: "商品分类", name: "商城产品", isActive: true },
  ];
  const mallRequirement = {
    ...requirement(789, "商城域", "二级目录", "商品分类", "商城产品", 456),
    productSource: "archive",
    productScopeLevel: "product",
    stage: "待审核",
  };

  const tree = buildRequirementProductTree([mallRequirement], products);
  const product = tree[0].categoriesA[0].categoriesB[0].products[0];
  assert.equal(product.productArchiveId, 456);
  assert.equal(product.items[0].id, 789);
  assert.equal(product.items[0].stage, "待审核");
  assert.equal(product.isHistorical, false);
});

test("uses the stable Product Archive ID when a Mall requirement has an older product snapshot", () => {
  const products = [
    { productArchiveId: 456, productDomain: "新产品域", categoryA: "新二级目录", categoryB: "新商品分类", name: "商城产品新名称", isActive: true },
  ];
  const mallRequirement = {
    ...requirement(789, "旧产品域", "旧二级目录", "旧商品分类", "商城产品旧名称", 456),
    productSource: "archive",
    productScopeLevel: "product",
    stage: "待审核",
  };

  const tree = buildRequirementProductTree([mallRequirement], products);
  assert.equal(tree.length, 1);
  assert.equal(tree[0].name, "新产品域");
  assert.equal(tree[0].categoriesA[0].name, "新二级目录");
  assert.equal(tree[0].categoriesA[0].categoriesB[0].name, "新商品分类");
  const product = tree[0].categoriesA[0].categoriesB[0].products[0];
  assert.equal(product.name, "商城产品新名称");
  assert.equal(product.productArchiveId, 456);
  assert.deepEqual(product.items.map((item) => item.id), [789]);
  assert.equal(product.isHistorical, false);
});

test("carries Product Archive identity and cover metadata into product cards", () => {
  const products = [
    {
      productArchiveId: 10,
      productDomain: "域甲",
      categoryA: "二级甲",
      categoryB: "分类甲",
      name: "同名产品",
      abbr: "产品简称",
      model: "MODEL-A",
      brand: "迈杰",
      kingdeeCode: "KD-10",
      hasCoverImage: true,
    },
    {
      productArchiveId: 11,
      productDomain: "域甲",
      categoryA: "二级甲",
      categoryB: "分类甲",
      name: "同名产品",
      abbr: "产品简称",
      model: "MODEL-B",
      brand: "迈杰",
      kingdeeCode: "KD-11",
      hasCoverImage: false,
    },
  ];
  const tree = buildRequirementProductTree([], products);
  const nodes = tree[0].categoriesA[0].categoriesB[0].products;

  assert.equal(nodes.length, 2);
  assert.deepEqual(nodes.map((node) => ({
    id: node.productArchiveId,
    abbr: node.abbr,
    model: node.model,
    brand: node.brand,
    hasCoverImage: node.hasCoverImage,
    historical: node.isHistorical,
  })), [
    { id: 10, abbr: "产品简称", model: "MODEL-A", brand: "迈杰", hasCoverImage: true, historical: false },
    { id: 11, abbr: "产品简称", model: "MODEL-B", brand: "迈杰", hasCoverImage: false, historical: false },
  ]);
});

test("marks requirement-only product nodes as historical snapshots", () => {
  const tree = buildRequirementProductTree([
    { ...requirement(1, "历史域", "历史二级", "历史分类", "历史产品", 99), productKingdeeCode: "KD-H" },
  ]);
  const product = tree[0].categoriesA[0].categoriesB[0].products[0];
  assert.equal(product.isHistorical, true);
  assert.equal(product.kingdeeCode, "KD-H");
  assert.equal(product.hasCoverImage, false);
  assert.equal(product.abbr, "");
  assert.equal(product.model, "");
});

test("attaches direct requirements at every catalog scope while retaining subtree counts", () => {
  const products = [
    { productArchiveId: 10, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "产品甲", isActive: true },
  ];
  const tree = buildRequirementProductTree([
    { ...requirement(1, "域甲", "", "", "", null), productScopeLevel: "productDomain" },
    { ...requirement(2, "域甲", "二级甲", "", "", null), productScopeLevel: "categoryA" },
    { ...requirement(3, "域甲", "二级甲", "分类甲", "", null), productScopeLevel: "categoryB" },
    { ...requirement(4, "域甲", "二级甲", "分类甲", "产品甲", 10), productScopeLevel: "product" },
  ], products, products);

  const domain = tree[0];
  const categoryA = domain.categoriesA[0];
  const categoryB = categoryA.categoriesB[0];
  assert.deepEqual(domain.items.map((item) => item.id), [1]);
  assert.deepEqual(categoryA.items.map((item) => item.id), [2]);
  assert.deepEqual(categoryB.items.map((item) => item.id), [3]);
  assert.deepEqual(categoryB.products[0].items.map((item) => item.id), [4]);
  assert.deepEqual([domain.count, categoryA.count, categoryB.count], [4, 3, 2]);
});

test("inactive products are current while deleted products retain historical paths", () => {
  const tree = buildRequirementProductTree([
    {
      ...requirement(1, "域甲", "二级甲", "分类甲", "淘汰产品", 10),
      productScopeLevel: "product",
      productIsActive: false,
    },
    {
      ...requirement(2, "历史域", "历史二级", "历史分类", "历史产品", 99),
      productScopeLevel: "product",
      productIsActive: null,
    },
    {
      ...requirement(3, "域甲", "", "", "", null),
      productScopeLevel: "productDomain",
      productIsActive: null,
    },
  ], [
    { productArchiveId: 10, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "淘汰产品", isActive: false },
  ]);

  const retiredProduct = tree.find((domain) => domain.name === "域甲")
    .categoriesA[0].categoriesB[0].products[0];
  assert.equal(tree.find((domain) => domain.name === "域甲").items[0].id, 3);
  assert.equal(retiredProduct.productArchiveId, 10);
  assert.equal(retiredProduct.isHistorical, false);
  assert.equal(retiredProduct.isActive, false);
  assert.equal(retiredProduct.items[0].id, 1);
  assert.equal(tree.find((domain) => domain.name === "历史域")
    .categoriesA[0].categoriesB[0].products[0].items[0].id, 2);
});

test("retired archive products need a live, non-rejected direct hardware requirement to remain in the mind map", () => {
  const products = [
    { productArchiveId: 1, name: "有效产品", isActive: true, lifecycle: "成熟产品" },
    { productArchiveId: 2, name: "同名产品", isActive: true, lifecycle: "淘汰产品" },
    { productArchiveId: 3, name: "停用产品", isActive: false, lifecycle: "新产品" },
    { productArchiveId: 4, name: "停售产品", isActive: true, lifecycle: "成熟产品", status: "停售" },
    { productArchiveId: 5, name: "下架产品", isActive: true, lifecycle: "成熟产品", status: "已下架" },
    { productArchiveId: 6, name: "同名产品", isActive: true, lifecycle: "淘汰产品" },
    { productArchiveId: 7, name: "待审产品", isActive: true, lifecycle: "淘汰产品" },
    { productArchiveId: 8, name: "多需求产品", isActive: true, lifecycle: "淘汰产品" },
  ];
  const requirements = [
    { id: 10, productArchiveId: 2, productScopeLevel: "product", stage: "已驳回" },
    { id: 11, productArchiveId: 3, productScopeLevel: "product", stage: "已驳回" },
    { id: 12, productArchiveId: 4, productScopeLevel: "product", stage: "已驳回" },
    { id: 13, productArchiveId: 5, productScopeLevel: "product", stage: "未排期", isDeleted: true },
    { id: 14, productArchiveId: 6, productScopeLevel: "product", stage: "开发中" },
    { id: 15, productArchiveId: 7, productScopeLevel: "product", stage: "待审核" },
    { id: 16, productArchiveId: 8, productScopeLevel: "product", stage: "已驳回" },
    { id: 17, productArchiveId: 8, productScopeLevel: "product", stage: "未排期", searchText: "not the current search" },
    { id: 18, productArchiveId: null, productScopeLevel: "categoryB", productCategoryB: "共同分类", stage: "未排期" },
    { id: 19, productArchiveId: 2, productScopeLevel: "product", productSource: "custom", stage: "未排期" },
  ];

  const result = filterRequirementMindMapCatalog(products, requirements);

  assert.deepEqual(result.products.map((product) => product.productArchiveId), [1, 6, 7, 8]);
  assert.deepEqual(result.requirements.map((item) => item.id), [14, 15, 16, 17, 18, 19]);
  assert.deepEqual(requirements.map((item) => item.id), [10, 11, 12, 13, 14, 15, 16, 17, 18, 19]);
});

test("an expired product remains while any other direct requirement is live, then disappears when none remain", () => {
  const retired = { productArchiveId: 41, name: "待淘汰产品", isActive: false };
  const requirements = [
    { id: 1, productArchiveId: 41, productScopeLevel: "product", stage: "未排期", deletedAt: "2026-10-30T00:00:00Z" },
    { id: 2, productArchiveId: 41, productScopeLevel: "product", stage: "待讨论" },
  ];

  assert.deepEqual(filterRequirementMindMapCatalog([retired], requirements).products, [retired]);
  assert.deepEqual(
    filterRequirementMindMapCatalog([retired], requirements.slice(0, 1)).products,
    [],
  );
  assert.deepEqual(
    filterRequirementMindMapCatalog([retired], [{ ...requirements[1], stage: "已驳回" }]).products,
    [],
  );
});
