import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";

import {
  buildCustomVersionProductCatalogTree,
  buildVersionProductCatalogTree,
  filterMaterialProductCatalogTree,
  isHiddenMaterialProductDomain,
} from "./version-product-catalog.js";
import {
  expandedVersionCatalogLeafPaths,
  getVersionWorkspaceStorage,
  loadVersionCatalogExpansion,
  loadVersionWorkspaceSelection,
  resolveVersionWorkspaceSelection,
  saveVersionCatalogExpansion,
  saveVersionWorkspaceSelection,
  VERSION_CATALOG_EXPANSION_STORAGE_KEY,
  VERSION_WORKSPACE_SELECTION_STORAGE_KEY,
} from "./version-workspace-state.js";

const products = [
  { productArchiveId: 2, productDomain: "域乙", categoryA: "二级乙", categoryB: "分类乙", name: "产品乙", isActive: true, productDomainSortOrder: 1, categoryASortOrder: 1, categoryBSortOrder: 1 },
  { productArchiveId: 1, productDomain: "域甲", categoryA: "二级甲", categoryB: "分类甲", name: "产品甲全称", abbr: "产品甲", model: "MODEL-A", brand: "迈杰", kingdeeCode: "KD-1", hasCoverImage: true, lifecycle: "在售", isActive: true, productDomainSortOrder: 2, categoryASortOrder: 2, categoryBSortOrder: 2 },
];

test("桌面资料目录在合并后整组隐藏合作产品，保留其他目录顺序、引用及分类计数", () => {
  const source = ["普通乙", " 合作设备 ", "合作家具", "普通甲", "合作设备配件"].map((productDomain, index) => ({
    productArchiveId: index + 1, productDomain, categoryA: "合作设备", categoryB: "合作家具",
    name: `产品${index}`, productDomainSortOrder: index, isActive: true,
  }));
  const taxonomy = source.map((product) => ({ ...product, productCount: 10 }));
  taxonomy.push({ productDomain: "合作设备", categoryA: "空系列", categoryB: "空目录", productCount: 0 });
  const tree = buildVersionProductCatalogTree([], source, taxonomy);
  const before = structuredClone(tree);
  const visible = filterMaterialProductCatalogTree(tree);
  assert.deepEqual(visible.map((domain) => domain.name), ["普通乙", "普通甲", "合作设备配件"]);
  assert.equal(visible.reduce((count, domain) => count + domain.productCount, 0), 30);
  assert.equal(visible[0], tree[0]);
  assert.deepEqual(tree, before);
  assert.equal(source.length, 5);
  assert.equal(visible[0].categoriesA[0].name, "合作设备");
  assert.equal(visible[0].categoriesA[0].categoriesB[0].name, "合作家具");
});

test("资料目录过滤覆盖历史统计和版本分支的兜底路径，包括目录接口失败", () => {
  const branches = [{ id: 1, productArchiveId: 91, productDomain: "合作设备", product: "历史设备", branchType: "main", versionCount: 2 }];
  const summary = { loaded: true, items: [
    { productArchiveId: 92, productDomain: " 合作家具 ", product: "历史家具", versionCount: 3 },
    { productArchiveId: 93, productDomain: "其他产品", product: "保留快照", versionCount: 4 },
  ] };
  const tree = buildVersionProductCatalogTree(branches, [], [], summary);
  const visible = filterMaterialProductCatalogTree(tree);
  assert.deepEqual(visible.map((domain) => domain.name), ["其他产品"]);
  assert.equal(visible[0].categoriesA[0].categoriesB[0].products[0].productArchiveId, 93);
  assert.equal(visible[0].versionCount, 4);
  assert.equal(tree.length, 3, "未过滤的共享/手机输入保持完整");
  for (const name of ["合作设备", " 合作家具\t"]) assert.equal(isHiddenMaterialProductDomain(name), true);
  for (const name of ["合作设备配件", "合作 家具", "其他产品", null]) assert.equal(isHiddenMaterialProductDomain(name), false);
});

test("自定义版本目录保留产品域和任意深度目录", () => {
  const trees = [{
    id: 7,
    name: "教学产品线",
    sortOrder: 1,
    active: true,
    nodes: [
      { id: 10, parentId: null, kind: "domain", name: "教学终端", depth: 0, sortOrder: 1, effectiveActive: true },
      { id: 11, parentId: 10, kind: "directory", name: "讲台", levelLabel: "产品系列", depth: 1, sortOrder: 1, effectiveActive: true },
      { id: 12, parentId: 11, kind: "directory", name: "尊贵款", levelLabel: "产品分组", depth: 2, sortOrder: 1, effectiveActive: true },
      { id: 13, parentId: 12, kind: "product", name: "尊贵款讲台-001", depth: 3, sortOrder: 1, effectiveActive: true },
      { id: 14, parentId: 10, kind: "directory", name: "空目录", depth: 1, sortOrder: 2, effectiveActive: true },
    ],
  }];
  const customProducts = [{
    customTreeId: 7,
    customTreeName: "教学产品线",
    customProductId: 13,
    name: "尊贵款讲台-001",
    isActive: true,
    versionCount: 3,
    sortOrder: 1,
  }];

  const tree = buildCustomVersionProductCatalogTree(trees, customProducts);
  const domain = tree[0].children[0];
  const firstDirectory = domain.children[0];
  const secondDirectory = firstDirectory.children[0];

  assert.equal(tree[0].key, "custom:tree:7");
  assert.equal(tree[0].isHistorical, false);
  assert.equal(domain.levelLabel, "产品域");
  assert.equal(firstDirectory.levelLabel, "产品系列 · 一级目录");
  assert.equal(secondDirectory.levelLabel, "产品分组 · 二级目录");
  assert.equal(secondDirectory.children[0].product.customProductId, 13);
  assert.deepEqual([tree[0].productCount, tree[0].versionCount], [1, 3]);
  assert.equal(domain.children[1].name, "空目录");
});

test("桌面自定义目录按完整 API 同级顺序排列并保留真实停用产品", () => {
  const trees = [{ id: 7, name: "现场目录", sortOrder: 1, nodes: [
    { id: 1, kind: "domain", parentId: null, name: "产品域", sortOrder: 0 },
    { id: 9, kind: "directory", parentId: 1, name: "Z目录", sortOrder: 0 },
    { id: 2, kind: "product", parentId: 1, name: "A停用产品", sortOrder: 0 },
  ] }];
  const products = [{ customTreeId: 7, customProductId: 2, name: "A停用产品", sortOrder: 0, isActive: false }];
  const result = buildCustomVersionProductCatalogTree(trees, products, { preserveApiOrder: true });
  assert.deepEqual(result[0].children[0].children.map(item => item.rawNodeId), [9, 2]);
  assert.equal(result[0].children[0].children[1].isHistorical, false);
  assert.equal(result[0].children[0].children[1].treeId, 7);
});

test("历史自定义产品使用快照路径恢复分级目录", () => {
  const path = [
    { id: 30, kind: "domain", name: "历史产品域" },
    { id: 31, kind: "directory", name: "历史系列", levelLabel: "产品系列" },
    { id: 32, kind: "directory", name: "历史型号组" },
    { id: 33, kind: "product", name: "历史产品" },
  ];
  const tree = buildCustomVersionProductCatalogTree([], [{
    customTreeId: 9,
    customTreeName: "历史产品树",
    customProductId: 33,
    name: "历史产品",
    productPath: path,
    isHistorical: true,
    isActive: false,
    versionCount: 2,
  }]);

  const domain = tree[0].children[0];
  assert.equal(tree[0].isHistorical, true);
  assert.equal(domain.children[0].levelLabel, "产品系列 · 一级目录");
  assert.equal(domain.children[0].children[0].levelLabel, "二级目录");
  assert.equal(domain.children[0].children[0].children[0].product.name, "历史产品");
  assert.equal(tree[0].versionCount, 2);
});

test("版本目录遵循产品档案排序并把历史快照排在最后", () => {
  const tree = buildVersionProductCatalogTree([
    { id: 1, productArchiveId: 1, productDomain: "域甲", productCategoryA: "二级甲", productCategoryB: "分类甲", product: "产品甲", branchType: "main", versionCount: 2 },
    { id: 2, productArchiveId: 99, productDomain: "历史域", productCategoryA: "历史二级", productCategoryB: "历史分类", product: "历史产品", branchType: "main", versionCount: 1 },
  ], products);

  assert.deepEqual(tree.map((domain) => domain.name), ["域乙", "域甲", "历史域"]);
});

test("产品档案 ID 是唯一产品身份并汇总多主干版本数", () => {
  const tree = buildVersionProductCatalogTree([
    { id: 7, productArchiveId: 1, productDomain: "域甲", productCategoryA: "二级甲", productCategoryB: "分类甲", product: "旧名称", branchType: "main", versionCount: 2 },
    { id: 8, productArchiveId: 1, productDomain: "域甲", productCategoryA: "二级甲", productCategoryB: "分类甲", product: "另一个名称", branchType: "main", versionCount: 3 },
    { id: 9, productArchiveId: 1, productDomain: "域甲", productCategoryA: "二级甲", productCategoryB: "分类甲", product: "旧名称", branchType: "iterating", versionCount: 1 },
  ], products);
  const productRows = tree.find((domain) => domain.name === "域甲").categoriesA[0].categoriesB[0].products;

  assert.equal(productRows.length, 1);
  assert.equal(productRows[0].name, "产品甲全称");
  assert.deepEqual({
    abbr: productRows[0].abbr,
    model: productRows[0].model,
    brand: productRows[0].brand,
    hasCoverImage: productRows[0].hasCoverImage,
  }, {
    abbr: "产品甲",
    model: "MODEL-A",
    brand: "迈杰",
    hasCoverImage: true,
  });
  assert.equal(productRows[0].mainBranchCount, 2);
  assert.equal(productRows[0].versionCount, 6);
  assert.equal(productRows[0].isHistorical, false);
});

test("没有版本时仍展示产品和空分类", () => {
  const taxonomy = [
    { productDomain: "域甲", categoryA: "二级甲", categoryB: "空分类", productDomainSortOrder: 2, categoryASortOrder: 2, categoryBSortOrder: 1 },
  ];
  const tree = buildVersionProductCatalogTree([], products, taxonomy);

  assert.deepEqual(tree.map((domain) => [domain.name, domain.productCount]), [["域乙", 1], ["域甲", 1]]);
  const domain = tree.find((item) => item.name === "域甲");
  assert.deepEqual(
    domain.categoriesA[0].categoriesB.map((category) => [category.name, category.products.length]),
    [["空分类", 0], ["分类甲", 1]],
  );
});

test("全量产品目录使用 taxonomy 数量且一次包含分类内全部产品", () => {
  const taxonomy = [{
    productDomain: "域甲",
    categoryA: "二级甲",
    categoryB: "分类甲",
    productCount: 80,
  }];
  const tree = buildVersionProductCatalogTree([], [products[1]], taxonomy);
  const domain = tree[0];
  const categoryA = domain.categoriesA[0];
  const categoryB = categoryA.categoriesB[0];

  assert.equal(domain.productCount, 80);
  assert.equal(categoryA.productCount, 80);
  assert.equal(categoryB.productCount, 80);
  assert.equal(categoryB.products.length, 1);
  assert.equal("loading" in categoryB, false);
  assert.equal("hasMore" in categoryB, false);
});

test("上游目录不可用时历史版本快照仍可形成产品树", () => {
  const tree = buildVersionProductCatalogTree([
    { id: 3, productArchiveId: 88, productDomain: "历史域", productCategoryA: "二级", productCategoryB: "分类", product: "快照产品", productKingdeeCode: "KD-88", branchType: "main", versionCount: 4 },
  ]);
  const product = tree[0].categoriesA[0].categoriesB[0].products[0];

  assert.equal(product.productArchiveId, 88);
  assert.equal(product.kingdeeCode, "KD-88");
  assert.equal(product.versionCount, 4);
  assert.equal(product.isHistorical, true);
  assert.equal(product.isActive, false);
  assert.equal(product.hasCoverImage, false);
  assert.equal(product.abbr, "");
  assert.equal(product.model, "");
});

test("淘汰产品从实时目录过滤后仍保留有版本的历史入口", () => {
  const tree = buildVersionProductCatalogTree([
    {
      id: 10,
      productArchiveId: 77,
      productDomain: "历史域",
      productCategoryA: "历史二级",
      productCategoryB: "历史分类",
      product: "已淘汰产品",
      branchType: "main",
      versionCount: 2,
    },
  ], products);
  const historicalDomain = tree.find((domain) => domain.name === "历史域");
  const historicalProduct = historicalDomain.categoriesA[0].categoriesB[0].products[0];

  assert.equal(historicalProduct.productArchiveId, 77);
  assert.equal(historicalProduct.isHistorical, true);
  assert.equal(historicalProduct.isActive, false);
  assert.equal(historicalProduct.versionCount, 2);
});

test("版本目录产品卡片复用需求思维导图摘要样式且只负责选择产品", async () => {
  const componentDirectory = path.dirname(new URL(import.meta.url).pathname);
  const treeComponent = await readFile(path.join(componentDirectory, "VersionProductCatalogTree.vue"), "utf8");
  const customTreeComponent = await readFile(path.join(componentDirectory, "CustomVersionProductCatalogTree.vue"), "utf8");
  const boardComponent = await readFile(path.join(componentDirectory, "VersionsBoard.vue"), "utf8");
  const sharedSummary = await readFile(path.join(componentDirectory, "ProductCatalogCardSummary.vue"), "utf8");

  assert.match(treeComponent, /<ProductCatalogCardSummary :product="product" show-status \/>/);
  assert.doesNotMatch(treeComponent, /version-product-state/);
  assert.match(treeComponent, /class="version-product-count"/);
  assert.match(treeComponent, /"select-product"/);
  assert.match(treeComponent, /:aria-pressed="Number\(product\.productArchiveId\) === Number\(selectedProductId\)"/);
  assert.doesNotMatch(treeComponent, /ProductArchiveReadonlyDrawer|open-product|openProductDetail/);
  assert.match(treeComponent, /reactive\(loadVersionCatalogExpansion\(browserStorage\)\)/);
  assert.match(treeComponent, /saveVersionCatalogExpansion\(browserStorage, expanded\)/);
  assert.doesNotMatch(treeComponent, /leaf-expanded-change|load-more-products|retry-products/);
  assert.doesNotMatch(treeComponent, /version-category-load-more|version-category-retry/);
  assert.match(treeComponent, /--version-product-card-max-width: 248px/);
  assert.match(treeComponent, /\.level-product \{ max-width: var\(--version-product-card-max-width\)/);
  assert.match(treeComponent, /\.level-product \{[^}]*min-height: 70px/);
  assert.match(boardComponent, /const productCatalog = useSharedProductCatalog\(\)/);
  assert.match(boardComponent, /<CustomVersionProductCatalogTree[\s\S]*:tree="customCatalogTree"/);
  assert.match(customTreeComponent, /aria-label="自定义产品树分级目录"/);
  assert.match(customTreeComponent, /:aria-expanded="row\.node\.children\.length \|\| row\.node\.canLoad \? isExpanded\(row\.node\) : undefined"/);
  assert.match(customTreeComponent, /Math\.min\(row\.depth, MAX_VISUAL_DEPTH\)/);
  assert.match(customTreeComponent, /<ProductCatalogCardSummary :product="row\.node\.product" show-status \/>/);
  assert.doesNotMatch(boardComponent, /view: "taxonomy"|activeOnly|pageSize/);
  assert.doesNotMatch(boardComponent, /version-product-catalog-loader/);
  assert.doesNotMatch(boardComponent, /loadProductCatalog|useDevManagementDirectories/);
  assert.match(sharedSummary, /product-catalog-card-cover/);
  assert.match(sharedSummary, /props\.product\?\.abbr \|\| props\.product\?\.name/);
  assert.match(sharedSummary, /props\.product\?\.model/);
  assert.match(sharedSummary, /slot=cover&variant=thumbnail/);
  assert.match(sharedSummary, /showStatus: \{ type: Boolean, default: false \}/);
  assert.match(sharedSummary, /class="product-catalog-card-status"/);
  assert.match(sharedSummary, /defineEmits\(\["content-size-change"\]\)/);
  assert.match(sharedSummary, /new ResizeObserver\(scheduleMeasurement\)/);
  assert.match(sharedSummary, /document\.fonts\?\.ready/);
  assert.match(sharedSummary, /:data-fit="fit"/);
  assert.match(sharedSummary, /data-fit="compact"/);
  assert.match(sharedSummary, /data-fit="dense"/);
  assert.match(sharedSummary, /data-fit="wrapped"/);
  assert.match(sharedSummary, /overflow-wrap: anywhere/);
  assert.doesNotMatch(
    sharedSummary.match(/\.product-catalog-card-title-row strong,[\s\S]*?\n\}/)?.[0] || "",
    /text-overflow: ellipsis/,
  );
});

test("版本目录展开状态可持久化并恢复已展开的产品分类", () => {
  const values = new Map();
  const storage = {
    getItem: (key) => values.get(key) || null,
    setItem: (key, value) => values.set(key, value),
  };
  const expanded = {
    '["domain","域甲"]': true,
    '["categoryA","域甲","二级甲"]': true,
    '["categoryB","域甲","二级甲","分类甲"]': true,
  };

  saveVersionCatalogExpansion(storage, expanded);

  assert.equal(values.has(VERSION_CATALOG_EXPANSION_STORAGE_KEY), true);
  assert.deepEqual(loadVersionCatalogExpansion(storage), expanded);
  assert.deepEqual(expandedVersionCatalogLeafPaths(expanded), [{
    productDomain: "域甲",
    categoryA: "二级甲",
    categoryB: "分类甲",
  }]);
});

test("版本目录忽略损坏或无效的持久化状态", () => {
  const invalidJsonStorage = { getItem: () => "{" };
  const blockedBrowser = {};
  Object.defineProperty(blockedBrowser, "localStorage", {
    get: () => { throw new Error("storage blocked"); },
  });
  assert.equal(getVersionWorkspaceStorage(blockedBrowser), null);
  assert.deepEqual(loadVersionCatalogExpansion(invalidJsonStorage), {});
  assert.deepEqual(expandedVersionCatalogLeafPaths({
    broken: true,
    '["categoryB","域甲","二级甲",""]': true,
    '["categoryB","域甲","二级甲","分类甲"]': false,
  }), []);
});

test("版本工作区持久化产品、主干、分支和停用筛选", () => {
  const values = new Map();
  const storage = {
    getItem: (key) => values.get(key) || null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
  const workspace = {
    productArchiveId: "8",
    productPath: { productDomain: "域", categoryA: "二级", categoryB: "分类" },
    mainBranchId: "11",
    activeCanvasBranchId: "13",
    includeInactive: true,
  };

  saveVersionWorkspaceSelection(storage, workspace);

  assert.equal(values.has(VERSION_WORKSPACE_SELECTION_STORAGE_KEY), true);
  assert.deepEqual(loadVersionWorkspaceSelection(storage), {
    productArchiveId: 8,
    productPath: workspace.productPath,
    mainBranchId: 11,
    activeCanvasBranchId: 13,
    includeInactive: true,
  });
  saveVersionWorkspaceSelection(storage, null);
  assert.equal(values.has(VERSION_WORKSPACE_SELECTION_STORAGE_KEY), false);
});

test("版本工作区恢复时校验归属并按层级稳定回退", () => {
  const workspace = {
    productArchiveId: 8,
    productPath: { productDomain: "域", categoryA: "二级", categoryB: "分类" },
    mainBranchId: 11,
    activeCanvasBranchId: 13,
    includeInactive: true,
  };
  const branches = [
    { id: 10, productArchiveId: 8, branchType: "main", status: "active" },
    { id: 11, productArchiveId: 8, branchType: "main", status: "inactive" },
    { id: 13, productArchiveId: 8, parentBranchId: 11, branchType: "iterating", status: "inactive" },
    { id: 14, productArchiveId: 9, parentBranchId: 11, branchType: "iterating", status: "active" },
  ];

  assert.deepEqual(resolveVersionWorkspaceSelection(workspace, branches), workspace);
  assert.deepEqual(resolveVersionWorkspaceSelection({ ...workspace, includeInactive: false }, branches), {
    ...workspace,
    includeInactive: false,
    mainBranchId: 10,
    activeCanvasBranchId: null,
  });
  assert.deepEqual(resolveVersionWorkspaceSelection({ ...workspace, includeInactive: false }, branches, {
    includeInactive: true,
  }), { ...workspace, includeInactive: false });
  assert.deepEqual(resolveVersionWorkspaceSelection({ ...workspace, mainBranchId: 99 }, branches), {
    ...workspace,
    mainBranchId: 10,
    activeCanvasBranchId: null,
  });
});

test("版本工作区忽略损坏状态和不完整产品路径", () => {
  const invalidJsonStorage = { getItem: () => "{" };
  assert.equal(loadVersionWorkspaceSelection(invalidJsonStorage), null);
  assert.equal(resolveVersionWorkspaceSelection({ productArchiveId: "invalid" }, []), null);
  assert.deepEqual(loadVersionWorkspaceSelection({
    getItem: () => JSON.stringify({
      productArchiveId: 8,
      productPath: { productDomain: "域", categoryA: "", categoryB: "分类" },
      activeCanvasBranchId: 13,
      includeInactive: "true",
    }),
  }), {
    productArchiveId: 8,
    productPath: null,
    mainBranchId: null,
    activeCanvasBranchId: null,
    includeInactive: false,
  });
});
