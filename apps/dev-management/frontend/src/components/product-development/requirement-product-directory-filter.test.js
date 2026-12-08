import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { buildCustomRequirementSourceTree } from "./custom-product-tree.js";
import {
  buildRequirementDirectorySearch,
  parseRequirementDirectoryNavigation,
} from "./requirement-mind-map-navigation.js";
import {
  buildProductDirectoryPickerItems,
  createProductDirectoryScope,
  findProductDirectoryPickerNode,
  findProductDirectoryPickerRoot,
  flattenProductDirectoryPickerItems,
  normalizeArchiveDirectoryScope,
  normalizeCustomDirectoryNodeId,
  productDirectoryScopeKey,
  requirementMatchesProductDirectory,
  restrictArchiveRequirementTree,
  visibleCustomDirectoryNodes,
} from "./requirement-product-directory-filter.js";

const directoryFilterSource = readFileSync(
  new URL("./RequirementProductDirectoryFilter.vue", import.meta.url),
  "utf8",
);

const archiveTree = [{
  key: "domain:network",
  name: "网络产品",
  count: 4,
  items: [{ id: "domain-demand" }],
  categoriesA: [{
    key: "category-a:switch",
    name: "交换机",
    count: 3,
    items: [{ id: "series-demand" }],
    categoriesB: [{
      key: "category-b:managed",
      name: "网管型",
      count: 2,
      items: [{ id: "category-demand" }],
      products: [{
        key: "product:10",
        name: "S10核心交换机",
        productArchiveId: 10,
        abbr: "S系列",
        model: "S10-X",
        brand: "迈杰",
        kingdeeCode: "KD-S10",
        hasCoverImage: true,
        count: 1,
        items: [{ id: "product-demand" }],
      }, {
        key: "product:11",
        name: "无简称产品",
        productArchiveId: 11,
        model: "M-11",
        count: 0,
        items: [],
      }, {
        key: "product:12",
        name: "有简称产品",
        productArchiveId: 12,
        abbr: "简称12",
        count: 0,
        items: [],
      }, {
        key: "product:13",
        name: "仅有产品全称",
        productArchiveId: 13,
        count: 0,
        items: [],
      }],
    }, {
      key: "category-b:other",
      name: "非网管型",
      count: 0,
      items: [],
      products: [],
    }],
  }, {
    key: "category-a:historical",
    name: "历史分类",
    isHistorical: true,
    count: 0,
    items: [],
    categoriesB: [],
  }],
}];

const customTree = {
  id: 7,
  name: "教育产品目录",
  nodes: [
    { id: 1, parentId: null, kind: "domain", name: "教学终端", depth: 0, sortOrder: 0, active: true, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "教学终端" }] },
    { id: 2, parentId: 1, kind: "directory", name: "讲台", levelLabel: "产品系列", depth: 1, sortOrder: 0, active: true, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "教学终端" }, { id: 2, kind: "directory", name: "讲台" }] },
    { id: 3, parentId: 2, kind: "product", name: "讲台 P1", abbreviation: "P1讲台", model: "JT-P1", brand: "迈杰", internalCode: "KD-P1", hasCover: true, coverThumbnailUrl: "/media/custom-products/3/thumbnail", depth: 2, sortOrder: 0, active: true, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "教学终端" }, { id: 2, kind: "directory", name: "讲台" }, { id: 3, kind: "product", name: "讲台 P1" }] },
    { id: 4, parentId: 1, kind: "directory", name: "停用系列", depth: 1, sortOrder: 1, active: false, effectiveActive: false, path: [{ id: 1, kind: "domain", name: "教学终端" }, { id: 4, kind: "directory", name: "停用系列" }] },
    { id: 5, parentId: 4, kind: "product", name: "历史产品", depth: 2, sortOrder: 0, active: true, effectiveActive: false, path: [{ id: 1, kind: "domain", name: "教学终端" }, { id: 4, kind: "directory", name: "停用系列" }, { id: 5, kind: "product", name: "历史产品" }] },
    { id: 6, parentId: 1, kind: "directory", name: "无需求停用系列", depth: 1, sortOrder: 2, active: false, effectiveActive: false, path: [{ id: 1, kind: "domain", name: "教学终端" }, { id: 6, kind: "directory", name: "无需求停用系列" }] },
  ],
};

const customRequirements = [{
  id: "custom-history",
  productSource: "custom",
  customTreeId: 7,
  customScopeNodeId: 5,
  productPath: customTree.nodes.find((node) => node.id === 5).path,
}];

test("directory scope matches archive and custom descendants", () => {
  const archiveRequirement = {
    productSource: "archive",
    productDomain: "网络产品",
    productCategoryA: "交换机",
    productCategoryB: "网管型",
    productArchiveId: 10,
  };
  assert.equal(requirementMatchesProductDirectory(archiveRequirement, {
    source: "archive", domain: "网络产品", categoryA: "交换机",
  }), true);
  assert.equal(requirementMatchesProductDirectory(archiveRequirement, {
    source: "archive", domain: "网络产品", categoryA: "交换机",
    categoryB: "网管型", productId: 10,
  }), true);
  assert.equal(requirementMatchesProductDirectory({
    ...archiveRequirement,
    productDomain: "旧产品域",
    productCategoryA: "旧分类",
    productCategoryB: "旧产品组",
  }, {
    source: "archive", domain: "网络产品", categoryA: "交换机",
    categoryB: "网管型", productId: 10,
  }), true);
  assert.equal(requirementMatchesProductDirectory(archiveRequirement, {
    source: "archive", domain: "网络产品", categoryA: "交换机",
    categoryB: "网管型", productId: 11,
  }), false);
  assert.equal(requirementMatchesProductDirectory(archiveRequirement, {
    source: "archive", domain: "其他产品域",
  }), false);
  assert.equal(requirementMatchesProductDirectory(customRequirements[0], {
    source: "custom", treeId: 7, nodeId: 4,
  }), true);
  assert.equal(requirementMatchesProductDirectory(customRequirements[0], {
    source: "custom", treeId: 7, nodeId: 2,
  }), false);
});

test("archive scope keeps the nearest valid parent and clears descendants", () => {
  const scope = createProductDirectoryScope({
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "不存在",
    productId: 99,
  });
  assert.deepEqual(normalizeArchiveDirectoryScope(scope, archiveTree), {
    source: "archive",
    treeId: null,
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "",
    productId: null,
    nodeId: null,
  });
});

test("archive product scopes retain the stable product id and repair stale paths", () => {
  const scope = createProductDirectoryScope({
    source: "archive",
    domain: "旧产品域",
    categoryA: "旧二级分类",
    categoryB: "旧产品分类",
    productId: 10,
  });
  assert.equal(scope.productId, 10);
  assert.deepEqual(normalizeArchiveDirectoryScope(scope, archiveTree), {
    source: "archive",
    treeId: null,
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
    productId: 10,
    nodeId: null,
  });
  assert.deepEqual(normalizeArchiveDirectoryScope({
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
    productId: 999,
  }, archiveTree), {
    source: "archive",
    treeId: null,
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
    productId: null,
    nodeId: null,
  });
});

test("archive product pruning keeps ancestors and only the selected product requirements", () => {
  const [domain] = restrictArchiveRequirementTree(archiveTree, {
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
    productId: 10,
  });
  assert.deepEqual(domain.items, []);
  assert.equal(domain.categoriesA.length, 1);
  assert.deepEqual(domain.categoriesA[0].items, []);
  assert.equal(domain.categoriesA[0].categoriesB.length, 1);
  assert.deepEqual(domain.categoriesA[0].categoriesB[0].items, []);
  assert.equal(domain.categoriesA[0].categoriesB[0].products.length, 1);
  assert.deepEqual(domain.categoriesA[0].categoriesB[0].products[0].items, [{ id: "product-demand" }]);
  assert.equal(domain.count, 1);
  assert.equal(domain.productCount, 1);
});

test("custom scope includes active nodes and only referenced inactive branches", () => {
  assert.deepEqual(
    visibleCustomDirectoryNodes(customTree, customRequirements).map((node) => node.id),
    [1, 2, 3, 4, 5],
  );
  assert.equal(normalizeCustomDirectoryNodeId(customTree, customRequirements, 3), 3);
  assert.equal(normalizeCustomDirectoryNodeId(customTree, customRequirements, 5), 5);
  assert.equal(normalizeCustomDirectoryNodeId(customTree, customRequirements, 6), null);
});

test("single directory picker includes archive and custom products", () => {
  const loadingItems = buildProductDirectoryPickerItems({
    archiveTree,
    customTrees: [{ id: 7, name: "教育产品目录", active: true }],
    loadingTreeIds: new Set([7]),
  });
  assert.deepEqual(loadingItems.map((item) => item.label), ["产品档案", "教育产品目录"]);
  assert.equal(loadingItems[1].loaded, false);
  assert.equal(loadingItems[1].loading, true);
  assert.equal(loadingItems[1].hasChildren, true);

  const items = buildProductDirectoryPickerItems({
    archiveTree,
    customTrees: [{ id: 7, name: "教育产品目录", active: true }],
    customTreeDetails: new Map([[7, customTree]]),
    requirements: customRequirements,
  });
  const archiveCategoryKey = productDirectoryScopeKey({
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
  });
  const archiveCategory = findProductDirectoryPickerNode(items, archiveCategoryKey);
  assert.equal(archiveCategory.displayLabel, "产品档案 / 网络产品 / 交换机 / 网管型");
  assert.equal(archiveCategory.children.length, 4);
  const archiveProduct = archiveCategory.children[0];
  assert.equal(archiveProduct.key, productDirectoryScopeKey({
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
    productId: 10,
  }));
  assert.equal(archiveProduct.displayLabel, "产品档案 / 网络产品 / 交换机 / 网管型 / S系列 S10-X");
  assert.equal(archiveProduct.metaLabel, "产品");
  assert.equal(archiveProduct.isProduct, true);
  assert.equal(
    archiveProduct.thumbnailUrl,
    "/api/product-archive/products/10/image/?slot=cover&variant=thumbnail",
  );
  assert.equal(archiveCategory.isProduct, false);
  assert.equal(archiveCategory.thumbnailUrl, "");
  assert.equal(archiveCategory.children[1].label, "无简称产品 M-11");
  assert.equal(archiveCategory.children[1].thumbnailUrl, "");
  assert.equal(archiveCategory.children[2].label, "简称12");
  assert.equal(archiveCategory.children[3].label, "仅有产品全称");

  const customNodeKey = productDirectoryScopeKey({ source: "custom", treeId: 7, nodeId: 4 });
  const customNode = findProductDirectoryPickerNode(items, customNodeKey);
  assert.match(customNode.displayLabel, /教育产品目录 \/ 教学终端 \/ 停用系列/);
  assert.match(customNode.metaLabel, /已停用/);
  const historicalProduct = findProductDirectoryPickerNode(
    items,
    productDirectoryScopeKey({ source: "custom", treeId: 7, nodeId: 5 }),
  );
  assert.match(historicalProduct.displayLabel, /停用系列（已停用） \/ 历史产品（已停用）/);
  assert.match(historicalProduct.metaLabel, /产品.*已停用/);
  const customProduct = findProductDirectoryPickerNode(
    items,
    productDirectoryScopeKey({ source: "custom", treeId: 7, nodeId: 3 }),
  );
  assert.equal(customProduct.label, "P1讲台 JT-P1");
  assert.equal(customProduct.displayLabel, "教育产品目录 / 教学终端 / 讲台 / P1讲台 JT-P1");
  assert.equal(customProduct.isProduct, true);
  assert.equal(customProduct.thumbnailUrl, "/media/custom-products/3/thumbnail");
  assert.equal(findProductDirectoryPickerNode(
    items,
    productDirectoryScopeKey({ source: "custom", treeId: 7, nodeId: 6 }),
  ), null);

  const collapsed = flattenProductDirectoryPickerItems(items);
  assert.deepEqual(collapsed.map((item) => item.key), ["archive", "custom:7"]);
  const expanded = flattenProductDirectoryPickerItems(items, {
    expandedKeys: new Set(["archive", "custom:7"]),
  });
  assert.ok(expanded.some((item) => item.label === "网络产品"));
  assert.ok(expanded.some((item) => item.label === "教学终端"));
  const searchResults = flattenProductDirectoryPickerItems(items, { query: "S10" });
  assert.deepEqual(searchResults.map((item) => item.key), [archiveProduct.key]);
  ["S10核心交换机", "S系列", "S10-X", "迈杰", "KD-S10"].forEach((query) => {
    assert.ok(flattenProductDirectoryPickerItems(items, { query })
      .some((item) => item.key === archiveProduct.key));
  });
  const customProductKey = productDirectoryScopeKey({ source: "custom", treeId: 7, nodeId: 3 });
  ["P1讲台", "JT-P1", "迈杰", "KD-P1"].forEach((query) => {
    assert.ok(flattenProductDirectoryPickerItems(items, { query })
      .some((item) => item.key === customProductKey));
  });
});

test("directory picker renders compact product thumbnails without changing tree controls", () => {
  assert.match(directoryFilterSource, /import \{[^}]*Package[^}]*\} from "@lucide\/vue"/);
  assert.match(directoryFilterSource, /v-if="node\.isProduct" class="product-directory-thumbnail" aria-hidden="true"/);
  assert.match(directoryFilterSource, /v-if="showThumbnail\(node\)"[\s\S]*:src="node\.thumbnailUrl"[\s\S]*alt=""[\s\S]*@error="handleThumbnailError\(node\)"/);
  assert.match(directoryFilterSource, /<Package v-else :size="18" \/>/);
  assert.match(directoryFilterSource, /return `\$\{node\?\.key \|\| ""\}\\n\$\{node\?\.thumbnailUrl \|\| ""\}`/);
  assert.match(directoryFilterSource, /--product-directory-product-row-height: 46px;/);
  assert.match(directoryFilterSource, /--product-directory-thumbnail-size: 34px;/);
  assert.match(directoryFilterSource, /\.product-directory-select\.is-product \{[\s\S]*min-height: var\(--product-directory-product-row-height\)/);
  assert.match(directoryFilterSource, /\.product-directory-thumbnail \{[\s\S]*width: var\(--product-directory-thumbnail-size\);[\s\S]*height: var\(--product-directory-thumbnail-size\)/);
  assert.match(directoryFilterSource, /const selectedLabel = computed\(\(\) => selectedNode\.value\?\.displayLabel/);
  assert.match(directoryFilterSource, /@keydown="handleRowKeydown\(node, \$event\)"/);
});

test("directory picker resolves the current catalog root for one-click clearing", () => {
  const items = buildProductDirectoryPickerItems({
    archiveTree,
    customTrees: [{ id: 7, name: "教育产品目录", active: true }],
    customTreeDetails: new Map([[7, customTree]]),
    requirements: customRequirements,
  });
  const archiveCategoryKey = productDirectoryScopeKey({
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
  });
  const customNodeKey = productDirectoryScopeKey({ source: "custom", treeId: 7, nodeId: 4 });

  assert.equal(findProductDirectoryPickerRoot(items, archiveCategoryKey)?.key, "archive");
  assert.equal(findProductDirectoryPickerRoot(items, customNodeKey)?.key, "custom:7");
  assert.equal(findProductDirectoryPickerRoot(items, "custom:7")?.key, "custom:7");
  assert.equal(findProductDirectoryPickerRoot(items, "missing"), null);
});

test("custom mind map pruning keeps the selected path and excludes ancestor demand", () => {
  const directRequirements = [{
    id: "domain-demand",
    productSource: "custom",
    customTreeId: 7,
    customScopeNodeId: 1,
    productPath: customTree.nodes[0].path,
  }, ...customRequirements];
  const result = buildCustomRequirementSourceTree(customTree, directRequirements, { scopeNodeId: 5 });
  const domain = result.catalogChildren[0];
  const inactiveDirectory = domain.catalogChildren[0];
  assert.equal(domain.rawNodeId, 1);
  assert.equal(domain.directRequirementCount, 0);
  assert.equal(domain.catalogChildCount, 1);
  assert.equal(inactiveDirectory.rawNodeId, 4);
  assert.equal(inactiveDirectory.directRequirementCount, 0);
  assert.equal(inactiveDirectory.catalogChildren[0].rawNodeId, 5);
  assert.equal(result.requirementCount, 1);
});

test("directory navigation persists every view and normalizes incompatible paths", () => {
  const selfMadeSearch = buildRequirementDirectorySearch("?unused=1", {
    view: "self-made", source: "archive", domain: "自制设备", categoryA: "电源",
  });
  assert.equal(selfMadeSearch, "unused=1&view=self-made&domain=%E8%87%AA%E5%88%B6%E8%AE%BE%E5%A4%87&categoryA=%E7%94%B5%E6%BA%90");
  assert.deepEqual(parseRequirementDirectoryNavigation(`?${selfMadeSearch}`), {
    view: "self-made", source: "archive", treeId: null, domain: "自制设备", categoryA: "电源",
    categoryB: "", productId: null, nodeId: null, needsNormalization: false,
  });
  assert.deepEqual(parseRequirementDirectoryNavigation(
    "?view=priority&source=custom&treeId=7&nodeId=5",
  ), {
    view: "priority",
    source: "custom",
    treeId: 7,
    domain: "",
    categoryA: "",
    categoryB: "",
    productId: null,
    nodeId: 5,
    needsNormalization: false,
  });
  assert.equal(buildRequirementDirectorySearch("?unused=1", {
    view: "month",
    source: "archive",
    domain: "网络产品",
    categoryA: "交换机",
    categoryB: "网管型",
    productId: 10,
  }), "unused=1&view=month&domain=%E7%BD%91%E7%BB%9C%E4%BA%A7%E5%93%81&categoryA=%E4%BA%A4%E6%8D%A2%E6%9C%BA&categoryB=%E7%BD%91%E7%AE%A1%E5%9E%8B&productId=10");
  const productNavigation = parseRequirementDirectoryNavigation(
    "?view=stage&domain=%E7%BD%91%E7%BB%9C%E4%BA%A7%E5%93%81&categoryA=%E4%BA%A4%E6%8D%A2%E6%9C%BA&categoryB=%E7%BD%91%E7%AE%A1%E5%9E%8B&productId=10",
  );
  assert.equal(productNavigation.productId, 10);
  assert.equal(productNavigation.needsNormalization, false);
  const incompleteProductNavigation = parseRequirementDirectoryNavigation(
    "?view=stage&domain=%E7%BD%91%E7%BB%9C%E4%BA%A7%E5%93%81&productId=10",
  );
  assert.equal(incompleteProductNavigation.productId, null);
  assert.equal(incompleteProductNavigation.needsNormalization, true);
});

test("ownership relocation URLs keep the target tree but clear directory cropping", () => {
  const archiveSearch = buildRequirementDirectorySearch(
    "?view=product&domain=%E8%87%AA%E5%88%B6%E8%AE%BE%E5%A4%87&categoryA=%E7%B3%BB%E5%88%97&categoryB=%E5%9E%8B%E5%8F%B7&productId=47&keep=1",
    {
      view: "product",
      source: "archive",
      domain: "",
      categoryA: "",
      categoryB: "",
      productId: null,
    },
  );
  const archiveParams = new URLSearchParams(archiveSearch);
  assert.equal(archiveParams.get("view"), "product");
  assert.equal(archiveParams.get("keep"), "1");
  assert.equal(archiveParams.has("domain"), false);
  assert.equal(archiveParams.has("categoryA"), false);
  assert.equal(archiveParams.has("categoryB"), false);
  assert.equal(archiveParams.has("productId"), false);

  const customSearch = buildRequirementDirectorySearch(
    "?view=product&source=custom&treeId=6&nodeId=18&keep=1",
    {
      view: "product",
      source: "custom",
      treeId: 9,
      nodeId: null,
    },
  );
  const customParams = new URLSearchParams(customSearch);
  assert.equal(customParams.get("view"), "product");
  assert.equal(customParams.get("source"), "custom");
  assert.equal(customParams.get("treeId"), "9");
  assert.equal(customParams.get("keep"), "1");
  assert.equal(customParams.has("nodeId"), false);
});

test("四级提议按完整路径筛选、计数，在审核目录中保持独立归属", async () => {
  const { buildRequirementProductTree } = await import("./requirement-product-tree.js");
  const { buildRequirementMindMapSourceTree, separateRequirementMindMapProposals } = await import("./requirement-mind-map-layout.js");
  const { productTransferSelection } = await import("./requirement-product-transfer.js");
  const { requirementDirectoryKeys } = await import("./filter-counts.js");
  const leaf = { productSource: "archive", productDomain: "设备", productCategoryA: "讲台",
    productCategoryB: "标准系列", levelFour: "默认分类", productScopeLevel: "levelFour" };
  const parent = { ...leaf, productScopeLevel: "categoryB", levelFour: "" };
  const sibling = { ...leaf, productCategoryB: "其他系列" };
  const rows = [leaf, parent, sibling].map((row, index) => ({
    ...row, id: index + 1, title: "分类反馈", originApp: "maijie-mall", stage: "待审核",
  }));
  const tree = buildRequirementProductTree(rows, [], [{ productDomain: "设备", categoryA: "讲台", categoryB: "标准系列", levelFourOptions: ["默认分类"] }]);
  const scope = createProductDirectoryScope({ domain: "设备", categoryA: "讲台", categoryB: "标准系列", levelFour: "默认分类" });
  const key = productDirectoryScopeKey(scope);
  assert.deepEqual(rows.filter((row) => requirementMatchesProductDirectory(row, scope)).map((row) => row.id), [1]);
  assert.equal(rows.filter((row) => requirementDirectoryKeys(row).includes(key)).length, 1);
  assert.deepEqual(productTransferSelection(scope).payload, { ...leaf, productArchiveId: null });
  const map = buildRequirementMindMapSourceTree(separateRequirementMindMapProposals(tree));
  const series = map.catalogChildren[0].catalogChildren[0].catalogChildren.find((node) => node.title === "标准系列");
  assert.equal(series.requirementChildren.length, 1);
  assert.equal(series.catalogChildren[0].productScopeLevel, "levelFour");
  assert.equal(series.catalogChildren[0].proposalCount, 1);
  assert.equal(series.catalogChildren[0].productCount, 0);
  const picker = buildProductDirectoryPickerItems({ archiveTree: tree });
  assert.equal(findProductDirectoryPickerNode(picker, key).displayLabel, "产品档案 / 设备 / 讲台 / 标准系列 / 默认分类");
});
