import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { restrictArchiveRequirementTree } from "./requirement-product-directory-filter.js";
import {
  REQUIREMENT_CATALOG_ROOT_ID,
  buildRequirementMindMapLayout,
  buildRequirementMindMapLayoutFromSource,
  buildRequirementMindMapSourceTree,
  collectRequirementMindMapExpandedIds,
  filterRequirementMindMapTree,
  normalizeRequirementMindMapRequirementNodeSize,
  requirementMindMapNodeId,
  separateRequirementMindMapProposals,
} from "./requirement-mind-map-layout.js";

function fixtures() {
  const products = [
    {
      productArchiveId: 101,
      productDomain: "工业网络",
      categoryA: "边缘产品",
      categoryB: "网关",
      name: "接入终端",
      abbr: "AT-1",
      brand: "品牌甲",
      model: "M-101",
      kingdeeCode: "K-101",
      isActive: true,
    },
    {
      productArchiveId: 102,
      productDomain: "工业网络",
      categoryA: "边缘产品",
      categoryB: "传感器",
      name: "采集终端",
      model: "M-102",
      kingdeeCode: "K-102",
      isActive: true,
    },
    {
      productArchiveId: 201,
      productDomain: "园区平台",
      categoryA: "边缘产品",
      categoryB: "网关",
      name: "接入终端",
      model: "M-201",
      kingdeeCode: "K-201",
      isActive: true,
    },
  ];
  const requirements = [
    {
      id: 1,
      requirementNo: "REQ-001",
      title: "支持批量设备接入",
      requirementType: "客户需求",
      createdByUserId: "creator-001",
      createdBy: "创建甲",
      owner: "张三",
      customer: "客户甲",
      priority: "P0",
      stage: "未排期",
      targetMonth: "2026-09",
      productArchiveId: 101,
      productDomain: "工业网络",
      productCategoryA: "边缘产品",
      productCategoryB: "网关",
      product: "接入终端",
      productKingdeeCode: "K-101",
    },
    {
      id: 2,
      requirementNo: "REQ-002",
      title: "增加温度采集",
      requirementType: "内部规划",
      owner: "李四",
      customer: "客户乙",
      priority: "P2",
      stage: "排期中",
      targetMonth: "2026-10",
      productArchiveId: 102,
      productDomain: "工业网络",
      productCategoryA: "边缘产品",
      productCategoryB: "传感器",
      product: "采集终端",
      productKingdeeCode: "K-102",
    },
    {
      id: 9,
      requirementNo: "REQ-009",
      title: "保留历史能力",
      requirementType: "历史导入",
      owner: "王五",
      customer: "客户丙",
      priority: "P3",
      stage: "已完成",
      targetMonth: "2025-12",
      productArchiveId: 999,
      productDomain: "历史域",
      productCategoryA: "历史二级",
      productCategoryB: "历史分类",
      product: "退市终端",
      productKingdeeCode: "OLD-999",
    },
  ];
  return {
    products,
    requirements,
    tree: buildRequirementProductTree(requirements, products, products),
  };
}

function fullyExpanded(tree) {
  return [...collectRequirementMindMapExpandedIds(tree)];
}

test("mind-map product totals exclude retired archive products", () => {
  const products = [
    { productArchiveId: 1, productDomain: "产品域", categoryA: "系列", categoryB: "分类", name: "有效产品", isActive: true },
    { productArchiveId: 2, productDomain: "产品域", categoryA: "系列", categoryB: "分类", name: "淘汰产品", isActive: false, lifecycle: "淘汰产品" },
  ];
  const tree = buildRequirementProductTree([], products, products);
  const source = buildRequirementMindMapSourceTree(tree);
  const domain = source.catalogChildren[0];
  const categoryA = domain.catalogChildren[0];
  const categoryB = categoryA.catalogChildren[0];

  assert.deepEqual([source.productCount, domain.productCount, categoryA.productCount, categoryB.productCount], [1, 1, 1, 1]);
});

test("viewport culling preserves the full expanded layout and seeds offscreen geometry", () => {
  const children = Array.from({ length: 100 }, (_, index) => ({
    id: `item:${index}`, kind: "requirement", title: `需求${index}`, children: [],
  }));
  const source = { id: "root", kind: "root", productCount: 1, requirementCount: 100, children };
  const options = { selectedNodeId: "item:90", requirementNodeSizes: { "item:90": { height: 180 } } };
  const original = buildRequirementMindMapLayoutFromSource(source, options);
  const virtual = buildRequirementMindMapLayoutFromSource(source, { ...options, virtualize: true });
  assert.equal(original.virtualized, false);
  assert.equal(virtual.virtualized, true);
  assert.deepEqual(virtual.nodes.map(({ dimensions, handleBounds, computedPosition, ...node }) => node), original.nodes);
  assert.deepEqual(virtual.edges, original.edges);
  assert.deepEqual(virtual.bounds, original.bounds);
  assert.deepEqual(virtual.sourceById, original.sourceById);
  assert.equal(virtual.nodes.length, 101);
  assert.equal(virtual.requirementCount, 100);
  const measured = virtual.nodes.find((node) => node.id === "item:90");
  assert.deepEqual(measured.dimensions, { width: 280, height: 180 });
  assert.equal(measured.handleBounds.source[0].position, "right");
  assert.equal(measured.handleBounds.target[0].position, "left");
  assert.equal(measured.handleBounds.source[0].y + 3, 90);
  assert.ok(virtual.nodes.every((node) => node.computedPosition.x === node.position.x
    && node.computedPosition.y === node.position.y), "culling and edges use the latest absolute coordinates");
  assert.equal(source.children[90].dimensions, undefined, "source records remain untouched");
  assert.equal(buildRequirementMindMapLayoutFromSource({ ...source, children: children.slice(0, 2) }, { virtualize: true }).virtualized, false);
});

test("teaching software archive scope receives read-only software records only on its full path", () => {
  const products = [
    { productArchiveId: 101, productDomain: "自制设备", categoryA: "教学软件系列产品", categoryB: "课堂教学", name: "教学客户端", isActive: true },
    { productArchiveId: 102, productDomain: "其他设备", categoryA: "教学软件系列产品", categoryB: "课堂教学", name: "教学客户端", isActive: true },
    { productArchiveId: 103, productDomain: "自制设备", categoryA: "其他系列", categoryB: "课堂教学", name: "教学软件系列产品", isActive: true },
  ];
  const historical = {
    id: 9001, title: "历史教学需求", productScopeLevel: "product", productArchiveId: 999,
    productDomain: "自制设备", productCategoryA: "教学软件系列产品", productCategoryB: "课堂教学",
    product: "历史教学客户端",
  };
  const software = {
    id: 901, title: "教学软件真实记录", recordKind: "software", isReadOnlySoftwareRequirement: true,
    productSource: "archive", productScopeLevel: "product", productArchiveId: 101,
    productDomain: "自制设备", productCategoryA: "教学软件系列产品", productCategoryB: "课堂教学",
    product: "教学客户端",
  };
  const tree = separateRequirementMindMapProposals(buildRequirementProductTree([historical], products, products));
  const source = buildRequirementMindMapSourceTree(tree, { readOnlySoftwareRequirements: [software] });
  const domain = source.catalogChildren.find((node) => node.title === "自制设备");
  const series = domain.catalogChildren.find((node) => node.title === "教学软件系列产品");
  const category = series.catalogChildren.find((node) => node.title === "课堂教学");
  const targetProducts = category.catalogChildren;

  const targetProduct = targetProducts.find((node) => node.productArchiveId === 101);
  const historicalProduct = targetProducts.find((node) => node.productArchiveId === 999);
  assert.equal(domain.requirementCount, 1, "unconverted hardware history remains a hardware record");
  assert.equal(series.requirementCount, 1);
  assert.equal(series.softwareRequirementCount, 1);
  assert.equal(category.softwareRequirementCount, 1);
  assert.equal(targetProduct.softwareRequirementCount, 1);
  assert.equal(targetProduct.requirementChildren[0].item.recordKind, "software");
  assert.equal(historicalProduct.softwareRequirementCount, 0, "a snapshot path alone does not reclassify hardware history");
  assert.equal(source.catalogChildren.find((node) => node.title === "其他设备").softwareRequirementCount, 0);
  assert.equal(domain.catalogChildren.find((node) => node.title === "其他系列").softwareRequirementCount, 0);
});

test("linked software follows the stable current product identity without inferring from its old name", () => {
  const liveProduct = {
    productArchiveId: 101,
    productDomain: "自制设备",
    categoryA: "智能讲台系列产品",
    categoryB: "智慧中控系列产品",
    name: "智慧校园管理融合平台V3.0",
    isActive: true,
  };
  const software = {
    id: 901,
    title: "历史教学软件记录",
    recordKind: "software",
    isReadOnlySoftwareRequirement: true,
    productSource: "archive",
    productScopeLevel: "product",
    productArchiveId: 101,
    productDomain: "自制设备",
    productCategoryA: "教学软件系列产品",
    productCategoryB: "多媒体教室",
    product: "智慧校园管理融合平台V3.0",
  };
  const source = buildRequirementMindMapSourceTree(
    separateRequirementMindMapProposals(buildRequirementProductTree([], [liveProduct], [liveProduct])),
    { readOnlySoftwareRequirements: [software] },
  );
  const domain = source.catalogChildren.find((node) => node.title === "自制设备");
  const teachingSeries = domain.catalogChildren.find((node) => node.title === "教学软件系列产品");
  const currentSeries = domain.catalogChildren.find((node) => node.title === "智能讲台系列产品");
  const currentProduct = currentSeries.catalogChildren[0].catalogChildren
    .find((node) => node.productArchiveId === 101);

  assert.equal(teachingSeries, undefined, "moving does not create an old historical branch");
  assert.equal(currentProduct.softwareRequirementCount, 1);
  assert.equal(currentProduct.requirementChildren[0].item.id, 901);
  assert.equal(currentProduct.requirementChildren[0].item.recordKind, "software");
  assert.equal(currentProduct.requirementChildren[0].item.isReadOnlySoftwareRequirement, true);
  assert.equal(source.requirementCount, 0, "software records remain outside the hardware requirement count");
});

test("read-only software snapshots retain a historical archive path after its product leaves the catalog", () => {
  const software = {
    id: 902, title: "历史教学软件记录", recordKind: "software", isReadOnlySoftwareRequirement: true,
    productSource: "archive", productScopeLevel: "product", productArchiveId: 999,
    productDomain: "自制设备", productCategoryA: "教学软件系列产品", productCategoryB: "课堂教学",
    product: "已停用教学产品",
  };
  const source = buildRequirementMindMapSourceTree([], { readOnlySoftwareRequirements: [software] });
  const domain = source.catalogChildren.find((node) => node.title === "自制设备");
  const series = domain.catalogChildren.find((node) => node.title === "教学软件系列产品");
  const category = series.catalogChildren.find((node) => node.title === "课堂教学");
  const product = category.catalogChildren.find((node) => node.productArchiveId === 999);

  assert.equal(domain.requirementCount, 0, "software records do not enter the hardware count");
  assert.equal(domain.softwareRequirementCount, 1);
  assert.equal(product.isHistorical, true);
  assert.equal(product.requirementChildren[0].item.isReadOnlySoftwareRequirement, true);
  assert.equal(product.requirementChildren[0].item.id, 902);
});

test("Mall pending proposals count separately and render alongside requirement cards", () => {
  const products = [{ productArchiveId: 101, productDomain: "工业网络", categoryA: "边缘产品", categoryB: "网关", name: "接入终端", isActive: true }];
  const base = {
    productSource: "archive", productScopeLevel: "product", productArchiveId: 101,
    productDomain: "工业网络", productCategoryA: "边缘产品", productCategoryB: "网关", product: "接入终端",
  };
  const items = [
    { ...base, id: 1, title: "待处理提议", originApp: "maijie-mall", stage: "待审核" },
    { ...base, id: 2, title: "通过的提议", originApp: "maijie-mall", stage: "未排期" },
    { ...base, id: 3, title: "手工待审核", originApp: "", stage: "待审核" },
  ];
  const original = buildRequirementProductTree(items, products);
  const tree = separateRequirementMindMapProposals(original);
  const domain = tree[0];
  const product = domain.categoriesA[0].categoriesB[0].products[0];
  assert.deepEqual([domain.proposalCount, domain.count, product.proposalCount, product.count], [1, 2, 1, 2]);
  assert.deepEqual(product.items.map((item) => item.id), [2, 3]);
  assert.deepEqual(product.proposalItems.map((item) => item.id), [1]);
  assert.equal(original[0].count, 3, "other consumers of the catalog tree remain unchanged");

  const layout = buildRequirementMindMapLayout(tree, { expandedIds: fullyExpanded(tree) });
  assert.equal(layout.requirementCount, 2);
  assert.equal(layout.sourceById.get(REQUIREMENT_CATALOG_ROOT_ID).proposalCount, 1);
  assert.deepEqual(
    [layout.nodes.find((node) => node.id === domain.key).data.proposalCount,
      layout.nodes.find((node) => node.id === product.key).data.requirementCount],
    [1, 2],
  );
  assert.deepEqual(
    layout.nodes.filter((node) => node.data.kind === "requirement").map((node) => node.data.item.id),
    [2, 3, 1],
  );
  assert.equal(layout.nodes.filter((node) => node.id === requirementMindMapNodeId(items[0])).length, 1);
  assert.equal(layout.nodes.find((node) => node.id === requirementMindMapNodeId(items[0])).data.item.stage, "待审核");

  const accepted = separateRequirementMindMapProposals(buildRequirementProductTree([
    { ...items[0], stage: "未排期" },
  ], products));
  assert.deepEqual([accepted[0].proposalCount, accepted[0].count], [0, 1]);
});

test("the archive title counts every displayable requirement and proposal card", () => {
  const base = {
    productSource: "archive", productScopeLevel: "product", productArchiveId: 101,
    productDomain: "工业网络", productCategoryA: "边缘产品", productCategoryB: "网关", product: "接入终端",
  };
  const items = [
    { ...base, id: 1, title: "商城提议", originApp: "maijie-mall", stage: "待审核", requirementType: "优化" },
    { ...base, id: 2, title: "通过的提议", originApp: "maijie-mall", stage: "未排期", requirementType: "优化" },
    { ...base, id: 3, title: "待审核需求", originApp: "", stage: "待审核", requirementType: "新品" },
    { ...base, id: 4, title: "其他产品域需求", productDomain: "园区平台", stage: "未排期", requirementType: "优化" },
  ];
  const visibleTree = ({ scope = {}, type = "", stage = "", search = "" } = {}) => {
    const matching = items.filter((item) => (
      (!type || item.requirementType === type) && (!stage || item.stage === stage)
    ));
    const tree = restrictArchiveRequirementTree(buildRequirementProductTree(matching), scope);
    return filterRequirementMindMapTree(
      separateRequirementMindMapProposals(tree), search,
    );
  };
  const totals = (tree) => [
    tree.reduce((sum, domain) => sum + domain.count, 0),
    tree.reduce((sum, domain) => sum + domain.proposalCount, 0),
  ];
  const titleCount = (tree) => tree.reduce(
    (sum, domain) => sum + domain.count + domain.proposalCount, 0,
  );
  const scoped = { source: "archive", domain: "工业网络" };

  const scopedTree = visibleTree({ scope: scoped });
  assert.deepEqual(totals(scopedTree), [2, 1]);
  assert.equal(titleCount(scopedTree), 3);
  assert.equal(buildRequirementMindMapLayout(scopedTree).nodes.filter((node) => node.data.kind === "requirement").length, 0);
  assert.equal(buildRequirementMindMapLayout(scopedTree, { expandedIds: fullyExpanded(scopedTree) })
    .nodes.filter((node) => node.data.kind === "requirement").length, titleCount(scopedTree));
  assert.deepEqual(totals(visibleTree({ scope: scoped, type: "优化", stage: "待审核" })), [0, 1]);
  assert.equal(titleCount(visibleTree({ scope: scoped, type: "优化", stage: "待审核" })), 1);
  assert.equal(titleCount(visibleTree({ scope: scoped, stage: "待审核" })), 2);
  assert.equal(titleCount(visibleTree({ scope: { source: "archive", domain: "园区平台" } })), 1);
  assert.equal(titleCount(visibleTree({ scope: scoped, stage: "未排期" })), 1);
  assert.equal(titleCount(visibleTree({ scope: scoped, search: "商城提议" })), 1);
  assert.equal(titleCount(visibleTree({ scope: scoped, search: "不存在" })), 0);
  assert.equal(titleCount(visibleTree({ scope: scoped, search: "待审核需求" })), 1);
  items[0].stage = "未排期";
  assert.deepEqual(totals(visibleTree({ scope: scoped })), [3, 0]);
  assert.equal(titleCount(visibleTree({ scope: scoped })), 3);
  items[0].stage = "已驳回";
  assert.deepEqual(totals(visibleTree({ scope: scoped })), [3, 0]);
  assert.equal(titleCount(visibleTree({ scope: scoped })), 3);
  items[0].stage = "待审核";
  assert.deepEqual(totals(visibleTree({ scope: scoped })), [2, 1]);
  assert.equal(titleCount(visibleTree({ scope: scoped })), 3);
  items.splice(1, 1);
  assert.deepEqual(totals(visibleTree({ scope: scoped })), [1, 1]);
  assert.equal(titleCount(visibleTree({ scope: scoped })), 2);

  const board = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  assert.match(board, /const proposalCount = searchedProductTree\.value\.reduce\(\(count, domain\) => count \+ domain\.proposalCount, 0\)/);
  assert.match(board, /const hardwareRequirementCount = searchedProductTree\.value\.reduce\(\(count, domain\) => count \+ domain\.count, 0\)/);
  assert.match(board, /return proposalCount \+ displayedHardwareRequirementCount\([\s\S]*hardwareRequirementCount,[\s\S]*includesLinkedSoftware \? readOnlySoftwareRequirementsForMindMap\.value\.length : 0/);
  assert.match(board, /return groupedRequirements\.value\.reduce\(\(count, group\) => count \+ group\.items\.length, 0\)/);
  assert.equal((board.match(/class="product-count-badge"/g) || []).length, 1, "desktop and mobile use the same title count");
});

test("proposal-only products match search and expand to a requirement card", () => {
  const proposal = {
    id: 45, title: "多语言提议", originApp: "maijie-mall", stage: "待审核",
    productSource: "archive", productScopeLevel: "product", productArchiveId: 101,
    productDomain: "工业网络", productCategoryA: "边缘产品", productCategoryB: "网关", product: "接入终端",
  };
  const tree = separateRequirementMindMapProposals(buildRequirementProductTree([proposal]));
  const pruned = tree;
  const searched = filterRequirementMindMapTree(pruned, "多语言");
  const product = searched[0].categoriesA[0].categoriesB[0].products[0];
  assert.deepEqual([searched[0].proposalCount, searched[0].count, product.proposalCount, product.count], [1, 0, 1, 0]);
  assert.deepEqual(product.items, []);
  assert.deepEqual(product.proposalItems.map((item) => item.id), [45]);
  assert.equal(product.productArchiveId, 101);
  assert.deepEqual(filterRequirementMindMapTree(pruned, "不匹配"), []);
  assert.equal(fullyExpanded(searched).length, 4);
  const layout = buildRequirementMindMapLayout(searched, { expandedIds: fullyExpanded(searched) });
  assert.equal(layout.requirementCount, 0);
  assert.equal(layout.sourceById.get(REQUIREMENT_CATALOG_ROOT_ID).proposalCount, 1);
  const productNode = layout.nodes.find((node) => node.id === product.key);
  assert.equal(productNode.data.productArchiveId, 101);
  assert.equal(productNode.data.expandable, true);
  assert.equal(productNode.data.expanded, true);
  assert.equal(productNode.data.directRequirementCount, 0);
  assert.equal(productNode.data.directProposalCount, 1);
  assert.equal(productNode.data.childCount, 1);
  assert.equal(layout.nodes.find((node) => node.id === requirementMindMapNodeId(proposal)).data.item, proposal);
});

test("a directory containing only a direct proposal remains expandable", () => {
  const proposal = {
    id: 46, title: "目录提议", originApp: "maijie-mall", stage: "待审核",
    productScopeLevel: "categoryB", productDomain: "工业网络",
    productCategoryA: "边缘产品", productCategoryB: "网关",
  };
  const tree = separateRequirementMindMapProposals(
    buildRequirementProductTree([proposal]),
  );
  const categoryB = tree[0].categoriesA[0].categoriesB[0];
  const layout = buildRequirementMindMapLayout(tree, { expandedIds: fullyExpanded(tree) });
  const directoryNode = layout.nodes.find((node) => node.id === categoryB.key);
  assert.equal(categoryB.hasChildren, true);
  assert.equal(directoryNode.data.expandable, true);
  assert.equal(directoryNode.data.expanded, true);
  assert.equal(directoryNode.data.directRequirementCount, 0);
  assert.equal(directoryNode.data.directProposalCount, 1);
  assert.equal(directoryNode.data.catalogChildCount, 0);
  assert.equal(directoryNode.data.childCount, 1);
  assert(layout.nodes.some((node) => node.id === requirementMindMapNodeId(proposal)));
});

test("proposal cards reuse the current card while product badges combine requirement counts", () => {
  const canvas = readFileSync(new URL("./RequirementMindMapCanvas.vue", import.meta.url), "utf8");
  assert.doesNotMatch(canvas, /function productRequirementCardCount\(data\)/);
  assert.match(canvas, /function productRequirementSummary\(data\)[\s\S]*?showProposals\.value[\s\S]*?条提议[\s\S]*?showRequirements\.value[\s\S]*?displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\)[\s\S]*?data\.requirementLabel \|\| "硬件需求"[\s\S]*?\.filter\(Boolean\)\.join\("，"\)/);
  assert.match(canvas, /function productRequirementCountIsCompact\(data\)[\s\S]*?Number\(data\.proposalCount\)[\s\S]*?displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\)[\s\S]*?>= 100/);
  assert.match(canvas, /class="requirement-map-product-state"[\s\S]*?:class="\{ 'is-compact-count': productRequirementCountIsCompact\(data\) \}"[\s\S]*?role="group"[\s\S]*?:aria-label="productRequirementSummary\(data\)"/);
  assert.match(canvas, /requirement-map-count--proposal[\s\S]*?Number\(data\.proposalCount \|\| 0\) === 0[\s\S]*?\{\{ data\.proposalCount \|\| 0 \}\}/);
  assert.match(canvas, /requirement-map-count-separator" aria-hidden="true">-<\/i>/);
  assert.match(canvas, /requirement-map-count--requirement[\s\S]*?displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\) === 0[\s\S]*?\{\{ displayedHardwareRequirementCount\(data\.requirementCount, data\.softwareRequirementCount\) \}\}/);
  assert.match(canvas, /\.requirement-map-count--proposal \{ color: #15803d; \}/);
  assert.match(canvas, /\.requirement-map-count \{ color: #c7255d;/);
  assert.match(canvas, /\.requirement-map-count\.is-zero \{ color: #202938; \}/);
  assert.match(canvas, /\.requirement-map-product-state\.is-compact-count \{ gap: 0; \}/);
  assert.match(canvas, /\.requirement-map-product-state:not\(\.is-compact-count\) \.requirement-map-count-value \{ font-size: 1\.1em; \}/);
  assert.match(canvas, /function directoryToggleLabel\(data\)[\s\S]*?showProposals\.value[\s\S]*?data\.directProposalCount[\s\S]*?showRequirements\.value[\s\S]*?data\.requirementLabel \|\| "硬件需求"[\s\S]*?displayedHardwareRequirementCount\(data\.directRequirementCount, data\.directSoftwareRequirementCount\)/);
  assert.match(canvas, /<RequirementMindMapRequirementCard[\s\S]*?:stage="requirementStage\(data\.item\)"[\s\S]*?@open="openRequirement\(data\.item, \$event\)"/);
  assert.match(canvas, /emit\("open-requirement", item, \{ currentTarget: focusTarget \}\)/);
});

test("proposal totals follow the selected catalog path and existing stage and type filters", () => {
  const proposal = {
    id: 1, originApp: "maijie-mall", stage: "待审核", requirementType: "",
    productSource: "archive", productScopeLevel: "product", productArchiveId: 101,
    productDomain: "域甲", productCategoryA: "系列甲", productCategoryB: "分类甲", product: "产品甲",
  };
  const accepted = { ...proposal, id: 2, stage: "未排期", requirementType: "产品优化" };
  const otherPath = { ...proposal, id: 3, productDomain: "域乙", productArchiveId: 102 };
  const items = [proposal, accepted, otherPath];
  const scopedTree = restrictArchiveRequirementTree(buildRequirementProductTree(items), {
    source: "archive", domain: "域甲", categoryA: "系列甲",
  });
  const scoped = separateRequirementMindMapProposals(scopedTree);
  assert.deepEqual([scoped[0].proposalCount, scoped[0].count], [1, 1]);
  const scopedLayout = buildRequirementMindMapLayout(scoped, { expandedIds: fullyExpanded(scoped) });
  assert.deepEqual(
    scopedLayout.nodes.filter((node) => node.data.kind === "requirement").map((node) => node.id),
    [requirementMindMapNodeId(accepted), requirementMindMapNodeId(proposal)],
  );

  const pending = separateRequirementMindMapProposals(buildRequirementProductTree(
    items.filter((item) => item.stage === "待审核"),
  ));
  assert.deepEqual(pending.map((domain) => [domain.name, domain.proposalCount, domain.count]), [
    ["域甲", 1, 0], ["域乙", 1, 0],
  ]);
  const pendingLayout = buildRequirementMindMapLayout(pending, { expandedIds: fullyExpanded(pending) });
  assert.deepEqual(
    pendingLayout.nodes.filter((node) => node.data.kind === "requirement").map((node) => node.id),
    [requirementMindMapNodeId(proposal), requirementMindMapNodeId(otherPath)],
  );
  const typed = separateRequirementMindMapProposals(buildRequirementProductTree(
    items.filter((item) => item.requirementType === "产品优化"),
  ));
  assert.deepEqual([typed[0].proposalCount, typed[0].count], [0, 1]);
  const typedLayout = buildRequirementMindMapLayout(typed, { expandedIds: fullyExpanded(typed) });
  assert.deepEqual(
    typedLayout.nodes.filter((node) => node.data.kind === "requirement").map((node) => node.id),
    [requirementMindMapNodeId(accepted)],
  );
});

test("default projection shows the catalog root and every product domain only", () => {
  const { tree } = fixtures();
  const layout = buildRequirementMindMapLayout(tree);
  const domainIds = tree.map((domain) => domain.key);

  assert.deepEqual(layout.nodes.map((node) => node.id), [REQUIREMENT_CATALOG_ROOT_ID, ...domainIds]);
  assert.equal(layout.edges.length, domainIds.length);
  assert.equal(layout.productCount, 3);
  assert.equal(layout.requirementCount, 3);
});

test("progressive expansion renders only children of expanded paths", () => {
  const { tree } = fixtures();
  const domain = tree[0];
  const categoryA = domain.categoriesA[0];
  const domainLayout = buildRequirementMindMapLayout(tree, { expandedIds: [domain.key] });

  assert(domainLayout.nodes.some((node) => node.id === categoryA.key));
  assert(!domainLayout.nodes.some((node) => node.id === categoryA.categoriesB[0].key));

  const categoryLayout = buildRequirementMindMapLayout(tree, {
    expandedIds: [domain.key, categoryA.key],
  });
  assert(categoryLayout.nodes.some((node) => node.id === categoryA.categoriesB[0].key));
});

test("search keeps matched product or requirement and every ancestor path", () => {
  const { tree } = fixtures();
  const requirementResult = filterRequirementMindMapTree(tree, "客户甲");
  const productResult = filterRequirementMindMapTree(tree, "K-102");
  const creatorResult = filterRequirementMindMapTree(tree, "creator-001");

  assert.equal(requirementResult.length, 1);
  assert.equal(requirementResult[0].name, "工业网络");
  assert.equal(requirementResult[0].categoriesA[0].categoriesB[0].products[0].items[0].id, 1);
  assert.equal(fullyExpanded(requirementResult).length, 4);

  const matchedProducts = productResult[0].categoriesA[0].categoriesB
    .flatMap((category) => category.products);
  assert.deepEqual(matchedProducts.map((product) => product.productArchiveId), [102]);
  assert.deepEqual(matchedProducts[0].items.map((item) => item.id), [2]);
  assert.deepEqual(
    [productResult[0].count, productResult[0].productCount],
    [1, 1],
  );
  assert.deepEqual(
    creatorResult[0].categoriesA[0].categoriesB[0].products[0].items.map((item) => item.id),
    [1],
  );
});









test("requirement cards use compact default dimensions before content measurement", () => {
  const { tree } = fixtures();
  const layout = buildRequirementMindMapLayout(tree, { expandedIds: fullyExpanded(tree) });
  const requirementNodes = layout.nodes.filter((node) => node.data.kind === "requirement");

  assert(requirementNodes.length > 0);
  assert(requirementNodes.every((node) => node.style.width === "280px"));
  assert(requirementNodes.every((node) => node.style.height === "92px"));
});

test("measured requirement sizes keep fixed widths, grow vertically, and reflow without overlap", () => {
  const { tree } = fixtures();
  const expandedIds = fullyExpanded(tree);
  const initial = buildRequirementMindMapLayout(tree, { expandedIds });
  const requirements = initial.nodes.filter((node) => node.data.kind === "requirement");
  const requirementNodeSizes = {
    [requirements[0].id]: { width: 480, height: 138 },
    [requirements[1].id]: { width: 900, height: 172 },
  };
  const first = buildRequirementMindMapLayout(tree, { expandedIds, requirementNodeSizes });
  const second = buildRequirementMindMapLayout(tree, { expandedIds, requirementNodeSizes });

  assert.equal(first.nodes.find((node) => node.id === requirements[0].id).style.width, "280px");
  assert.equal(first.nodes.find((node) => node.id === requirements[0].id).style.height, "138px");
  assert.equal(first.nodes.find((node) => node.id === requirements[1].id).style.width, "280px");
  assert.equal(first.nodes.find((node) => node.id === requirements[1].id).style.height, "172px");
  requirements.forEach((node) => {
    assert.equal(
      first.nodes.find((candidate) => candidate.id === node.id).position.x,
      initial.nodes.find((candidate) => candidate.id === node.id).position.x,
    );
  });
  assert.deepEqual(
    first.nodes.map((node) => [node.id, node.position, node.style.width, node.style.height]),
    second.nodes.map((node) => [node.id, node.position, node.style.width, node.style.height]),
  );

  for (let leftIndex = 0; leftIndex < first.nodes.length; leftIndex += 1) {
    const left = first.nodes[leftIndex];
    const leftWidth = Number.parseFloat(left.style.width);
    const leftHeight = Number.parseFloat(left.style.height);
    for (let rightIndex = leftIndex + 1; rightIndex < first.nodes.length; rightIndex += 1) {
      const right = first.nodes[rightIndex];
      const rightWidth = Number.parseFloat(right.style.width);
      const rightHeight = Number.parseFloat(right.style.height);
      const overlaps = left.position.x < right.position.x + rightWidth
        && left.position.x + leftWidth > right.position.x
        && left.position.y < right.position.y + rightHeight
        && left.position.y + leftHeight > right.position.y;
      assert.equal(overlaps, false, `${left.id} overlaps ${right.id}`);
    }
  }

  const expectedBounds = first.nodes.reduce((bounds, node) => ({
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
  assert.deepEqual(first.bounds, expectedBounds);
});

test("invalid or undersized requirement measurements preserve compact defaults", () => {
  const { tree } = fixtures();
  const expandedIds = fullyExpanded(tree);
  const initial = buildRequirementMindMapLayout(tree, { expandedIds });
  const requirements = initial.nodes.filter((node) => node.data.kind === "requirement");
  const layout = buildRequirementMindMapLayout(tree, {
    expandedIds,
    requirementNodeSizes: new Map([
      [requirements[0].id, { width: 279, height: 91 }],
      [requirements[1].id, { width: Number.POSITIVE_INFINITY, height: "invalid" }],
    ]),
  });

  assert.equal(layout.nodes.find((node) => node.id === requirements[0].id).style.width, "280px");
  assert.equal(layout.nodes.find((node) => node.id === requirements[0].id).style.height, "92px");
  assert.equal(layout.nodes.find((node) => node.id === requirements[1].id).style.width, "280px");
  assert.equal(layout.nodes.find((node) => node.id === requirements[1].id).style.height, "92px");
});

test("requirement measurement normalization rejects non-finite values before layout", () => {
  assert.deepEqual(
    normalizeRequirementMindMapRequirementNodeSize({
      width: Number.POSITIVE_INFINITY,
      height: Number.NaN,
    }),
    { width: 280, height: 92 },
  );
  assert.deepEqual(
    normalizeRequirementMindMapRequirementNodeSize({ width: 850.2, height: 125.1 }),
    { width: 280, height: 126 },
  );
});

test("full path keys distinguish repeated category and product names", () => {
  const { tree } = fixtures();
  const firstProduct = tree[0].categoriesA[0].categoriesB
    .flatMap((category) => category.products)
    .find((product) => product.name === "接入终端");
  const secondProduct = tree[1].categoriesA[0].categoriesB
    .flatMap((category) => category.products)
    .find((product) => product.name === "接入终端");
  const firstCategory = tree[0].categoriesA[0];
  const secondCategory = tree[1].categoriesA[0];

  assert.equal(firstProduct.name, secondProduct.name);
  assert.notEqual(firstProduct.key, secondProduct.key);
  assert.equal(firstCategory.name, secondCategory.name);
  assert.notEqual(firstCategory.key, secondCategory.key);
});

test("requirements for products missing from the live catalog remain navigable", () => {
  const { tree } = fixtures();
  const history = tree.find((domain) => domain.name === "历史域")
    .categoriesA[0].categoriesB[0].products[0];
  const result = filterRequirementMindMapTree(tree, "OLD-999");

  assert.equal(history.isHistorical, true);
  assert.equal(history.items[0].id, 9);
  assert.equal(result[0].categoriesA[0].categoriesB[0].products[0].isHistorical, true);
});

test("automatic layout is stable, connected, and has no overlapping cards", () => {
  const { tree } = fixtures();
  const options = { expandedIds: fullyExpanded(tree) };
  const first = buildRequirementMindMapLayout(tree, options);
  const second = buildRequirementMindMapLayout(tree, options);

  assert.deepEqual(
    first.nodes.map((node) => [node.id, node.position]),
    second.nodes.map((node) => [node.id, node.position]),
  );
  assert.equal(first.edges.length, first.nodes.length - 1);
  assert(first.edges.every((edge) => edge.type === "default"));

  for (let leftIndex = 0; leftIndex < first.nodes.length; leftIndex += 1) {
    const left = first.nodes[leftIndex];
    const leftWidth = Number.parseFloat(left.style.width);
    const leftHeight = Number.parseFloat(left.style.height);
    for (let rightIndex = leftIndex + 1; rightIndex < first.nodes.length; rightIndex += 1) {
      const right = first.nodes[rightIndex];
      const rightWidth = Number.parseFloat(right.style.width);
      const rightHeight = Number.parseFloat(right.style.height);
      const overlaps = left.position.x < right.position.x + rightWidth
        && left.position.x + leftWidth > right.position.x
        && left.position.y < right.position.y + rightHeight
        && left.position.y + leftHeight > right.position.y;
      assert.equal(overlaps, false, `${left.id} overlaps ${right.id}`);
    }
  }

  const nodesById = new Map(first.nodes.map((node) => [node.id, node]));
  const centerY = (node) => node.position.y + Number.parseFloat(node.style.height) / 2;
  for (let leftIndex = 0; leftIndex < first.edges.length; leftIndex += 1) {
    const left = first.edges[leftIndex];
    for (let rightIndex = leftIndex + 1; rightIndex < first.edges.length; rightIndex += 1) {
      const right = first.edges[rightIndex];
      const leftSource = nodesById.get(left.source);
      const rightSource = nodesById.get(right.source);
      if (leftSource.position.x !== rightSource.position.x || left.source === right.source) continue;
      const sourceOrder = Math.sign(centerY(leftSource) - centerY(rightSource));
      const targetOrder = Math.sign(
        centerY(nodesById.get(left.target)) - centerY(nodesById.get(right.target)),
      );
      assert.equal(
        sourceOrder,
        targetOrder,
        `${left.id} and ${right.id} invert endpoint order and would cross`,
      );
    }
  }
});

test("measured product heights reflow complete subtrees without overlaps or inverted edges", () => {
  const { tree } = fixtures();
  const expandedIds = fullyExpanded(tree);
  const initial = buildRequirementMindMapLayout(tree, { expandedIds });
  const products = initial.nodes.filter((node) => node.data.kind === "product");
  const productNodeHeights = {
    [products[0].id]: 168,
    [products[1].id]: 126,
  };
  const first = buildRequirementMindMapLayout(tree, { expandedIds, productNodeHeights });
  const second = buildRequirementMindMapLayout(tree, { expandedIds, productNodeHeights });

  assert.equal(first.nodes.find((node) => node.id === products[0].id).style.height, "168px");
  assert.equal(first.nodes.find((node) => node.id === products[1].id).style.height, "126px");
  assert.deepEqual(
    first.nodes.map((node) => [node.id, node.position, node.style.height]),
    second.nodes.map((node) => [node.id, node.position, node.style.height]),
  );

  for (let leftIndex = 0; leftIndex < first.nodes.length; leftIndex += 1) {
    const left = first.nodes[leftIndex];
    const leftWidth = Number.parseFloat(left.style.width);
    const leftHeight = Number.parseFloat(left.style.height);
    for (let rightIndex = leftIndex + 1; rightIndex < first.nodes.length; rightIndex += 1) {
      const right = first.nodes[rightIndex];
      const rightWidth = Number.parseFloat(right.style.width);
      const rightHeight = Number.parseFloat(right.style.height);
      const overlaps = left.position.x < right.position.x + rightWidth
        && left.position.x + leftWidth > right.position.x
        && left.position.y < right.position.y + rightHeight
        && left.position.y + leftHeight > right.position.y;
      assert.equal(overlaps, false, `${left.id} overlaps ${right.id}`);
    }
  }

  const nodesById = new Map(first.nodes.map((node) => [node.id, node]));
  const centerY = (node) => node.position.y + Number.parseFloat(node.style.height) / 2;
  for (let leftIndex = 0; leftIndex < first.edges.length; leftIndex += 1) {
    const left = first.edges[leftIndex];
    for (let rightIndex = leftIndex + 1; rightIndex < first.edges.length; rightIndex += 1) {
      const right = first.edges[rightIndex];
      const leftSource = nodesById.get(left.source);
      const rightSource = nodesById.get(right.source);
      if (leftSource.position.x !== rightSource.position.x || left.source === right.source) continue;
      assert.equal(
        Math.sign(centerY(leftSource) - centerY(rightSource)),
        Math.sign(centerY(nodesById.get(left.target)) - centerY(nodesById.get(right.target))),
        `${left.id} and ${right.id} invert endpoint order and would cross`,
      );
    }
  }

  const expectedBounds = first.nodes.reduce((bounds, node) => ({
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
  assert.deepEqual(first.bounds, expectedBounds);
});

test("invalid or undersized measured product heights preserve the 62px default", () => {
  const { tree } = fixtures();
  const expandedIds = fullyExpanded(tree);
  const initial = buildRequirementMindMapLayout(tree, { expandedIds });
  const products = initial.nodes.filter((node) => node.data.kind === "product");
  const layout = buildRequirementMindMapLayout(tree, {
    expandedIds,
    productNodeHeights: new Map([
      [products[0].id, 60],
      [products[1].id, "invalid"],
    ]),
  });

  assert.equal(layout.nodes.find((node) => node.id === products[0].id).style.height, "62px");
  assert.equal(layout.nodes.find((node) => node.id === products[1].id).style.height, "62px");
});

test("selecting a requirement highlights its complete ancestor path", () => {
  const { tree } = fixtures();
  const selectedId = requirementMindMapNodeId({ id: 1 });
  const layout = buildRequirementMindMapLayout(tree, {
    expandedIds: fullyExpanded(tree),
    selectedNodeId: selectedId,
  });
  const selected = layout.nodes.find((node) => node.id === selectedId);
  const activeNodes = layout.nodes.filter((node) => node.data.onActivePath);
  const activeEdges = layout.edges.filter((edge) => edge.data.active);

  assert(selected);
  assert.equal(activeNodes.length, 6);
  assert.equal(activeEdges.length, 5);
  assert(layout.nodes.every((node) => !("dimmed" in node.data)));
  assert(layout.edges.every((edge) => !("opacity" in edge.style)));

  const pathBounds = activeNodes.reduce((bounds, node) => ({
    minX: Math.min(bounds.minX, node.position.x),
    maxX: Math.max(bounds.maxX, node.position.x + Number.parseFloat(node.style.width)),
  }), { minX: Number.POSITIVE_INFINITY, maxX: Number.NEGATIVE_INFINITY });
  assert.ok(
    (pathBounds.maxX - pathBounds.minX) * 0.3 <= 453,
    "the complete path must fit beside the 50% drawer at the minimum zoom",
  );
});

test("directory nodes place direct requirements before catalog children at the same depth", () => {
  const products = [
    { productArchiveId: 101, productDomain: "工业网络", categoryA: "边缘产品", categoryB: "网关", name: "接入终端", isActive: true },
  ];
  const requirements = [
    { id: 11, title: "域共同需求", productScopeLevel: "productDomain", productDomain: "工业网络" },
    { id: 12, title: "分类共同需求", productScopeLevel: "categoryA", productDomain: "工业网络", productCategoryA: "边缘产品" },
  ];
  const tree = buildRequirementProductTree(requirements, products, products);
  const domain = tree[0];
  const categoryA = domain.categoriesA[0];
  const categoryB = categoryA.categoriesB[0];
  const domainRequirementId = requirementMindMapNodeId({ id: 11 });
  const categoryRequirementId = requirementMindMapNodeId({ id: 12 });
  const layout = buildRequirementMindMapLayout(tree, {
    expandedIds: [domain.key, categoryA.key],
  });
  const domainSource = layout.sourceById.get(domain.key);
  const nodesById = new Map(layout.nodes.map((node) => [node.id, node]));
  const domainRequirement = nodesById.get(domainRequirementId);
  const categoryNode = nodesById.get(categoryA.key);
  const categoryRequirement = nodesById.get(categoryRequirementId);
  const categoryBNode = nodesById.get(categoryB.key);

  assert.deepEqual(domainSource.catalogChildren.map((node) => node.kind), ["category-a"]);
  assert.deepEqual(domainSource.requirementChildren.map((node) => node.kind), ["requirement"]);
  assert.deepEqual(domainSource.children.map((node) => node.kind), ["requirement", "category-a"]);
  assert(domainRequirement);
  assert(categoryNode);
  assert.equal(domainRequirement.position.x, categoryNode.position.x);
  assert.ok(domainRequirement.position.y < categoryNode.position.y);
  assert(categoryRequirement);
  assert(categoryBNode);
  assert.equal(categoryRequirement.position.x, categoryBNode.position.x);
  assert.ok(categoryRequirement.position.y < categoryBNode.position.y);
  assert.deepEqual(
    layout.edges.filter((edge) => edge.source === domain.key).map((edge) => edge.target),
    [domainRequirementId, categoryA.key],
  );
  assert.deepEqual(
    layout.edges.filter((edge) => edge.source === categoryA.key).map((edge) => edge.target),
    [categoryRequirementId, categoryB.key],
  );
  assert.equal(layout.edges.length, layout.nodes.length - 1);
  assert.equal("childView" in nodesById.get(domain.key).data, false);
});

test("directory nodes expand their only visible child type and disable empty expansion", () => {
  const requirementOnlyTree = [{
    key: "domain:requirements-only",
    name: "共同需求域",
    count: 1,
    productCount: 0,
    hasChildren: false,
    items: [{
      id: 21,
      title: "域级需求",
      productScopeLevel: "productDomain",
      productDomain: "共同需求域",
    }],
    categoriesA: [],
  }];
  const requirementOnly = buildRequirementMindMapLayout(requirementOnlyTree, {
    expandedIds: [requirementOnlyTree[0].key],
  });
  const requirementOnlyNode = requirementOnly.nodes.find((node) => node.id === requirementOnlyTree[0].key);

  assert.equal(requirementOnlyNode.data.expandable, true);
  assert.equal(requirementOnlyNode.data.expanded, true);
  assert.equal(requirementOnlyNode.data.directRequirementCount, 1);
  assert.equal(requirementOnlyNode.data.catalogChildCount, 0);
  assert(requirementOnly.nodes.some((node) => node.id === requirementMindMapNodeId({ id: 21 })));

  const emptyTree = [{
    key: "domain:empty",
    name: "空产品域",
    count: 0,
    productCount: 0,
    hasChildren: false,
    items: [],
    categoriesA: [],
  }];
  const empty = buildRequirementMindMapLayout(emptyTree, {
    expandedIds: [emptyTree[0].key],
  });
  const emptyNode = empty.nodes.find((node) => node.id === emptyTree[0].key);

  assert.equal(emptyNode.data.expandable, false);
  assert.equal(emptyNode.data.expanded, false);
  assert.equal(emptyNode.data.directRequirementCount, 0);
  assert.equal(emptyNode.data.catalogChildCount, 0);
});
