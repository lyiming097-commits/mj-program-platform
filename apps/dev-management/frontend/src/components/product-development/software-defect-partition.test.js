import assert from "node:assert/strict";
import test from "node:test";
import { buildSoftwareDefectPartitions, softwareDefectPartitionRows, softwareDefectPartitionColor, softwareDefectPartitionRowMinWidth, toggleSoftwareDefectListSelection, SOFTWARE_DEFECT_PARTITION_ROOT_TITLE } from "./software-defect-partition.js";
import { buildSoftwareDefectDirectorySearch, parseSoftwareDefectDirectoryNavigation } from "./software-defect-navigation.js";

const tree = { id: 10, nodes: [
  { id: 1, name: "软件", kind: "domain", parentId: null, sortOrder: 0 },
  { id: 2, name: "平台", kind: "directory", parentId: 1, sortOrder: 10 },
  { id: 3, name: "乙产品", model: "MODEL-B", kind: "product", parentId: 2, sortOrder: 0 },
  { id: 4, name: "甲产品", internalCode: "CODE-A", kind: "product", parentId: 2, sortOrder: 0 },
  { id: 5, name: "深层目录", kind: "directory", parentId: 2, sortOrder: 20 },
  { id: 6, name: "历史产品", kind: "product", active: false, effectiveActive: false, parentId: 5, sortOrder: 30 },
  { id: 7, name: "空目录", kind: "directory", parentId: 1, sortOrder: 20 },
  { id: 8, name: "直属产品", kind: "product", parentId: 1, sortOrder: 10 },
  { id: 9, name: "零需求产品", kind: "product", parentId: 2, sortOrder: 40 },
] };
const records = [
  { id: 1, customScopeNodeId: 3, title: "名称搜索", stage: "未排期", priority: "P1" },
  { id: 2, customScopeNodeId: 4, title: "其他需求", stage: "已完成", priority: "P2" },
  { id: 3, customScopeNodeId: 5, title: "深层目录需求", stage: "未排期", priority: "P0" },
  { id: 4, customScopeNodeId: 2, title: "平台目录需求", stage: "未排期", priority: "P1" },
  { id: 5, customScopeNodeId: 6, title: "历史需求", stage: "已完成", priority: "P2" },
].map((item) => ({ ...item, productSource: "custom", customTreeId: 10 }));

test("row indices use the repeating prototype palette with a blue fallback", () => {
  assert.deepEqual([0, 1, 2, 3, 13, "14"].map(softwareDefectPartitionColor), [
    "#2a78d6", "#eb6834", "#1baf7a", "#2a78d6", "#eb6834", "#1baf7a",
  ]);
  for (const index of [undefined, null, "", "invalid", -1, 1.5, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(softwareDefectPartitionColor(index), "#2a78d6");
  }
});

test("row colors reach both directory levels, direct and flattened products and directory entries", () => {
  for (const [rowIndex, domainId, expected] of [[1, 14, "#eb6834"], [2, 15, "#1baf7a"]]) {
    const colorTree = { ...tree, nodes: [...tree.nodes.map((node) => ({
      ...node, id: node.id === 1 ? domainId : node.id,
      parentId: node.parentId === 1 ? domainId : node.parentId,
    })), ...Array.from({ length: rowIndex }, (_, index) => ({
      id: 100 + index, kind: "domain", name: `前置产品域${index}`, parentId: null, sortOrder: index - rowIndex,
    }))] };
    const projection = buildSoftwareDefectPartitions(colorTree, records);
    const root = projection.rows.at(-1).items[0];
    assert.equal(root.isDomain, true);
    const visit = (node) => {
      assert.equal(node.accentColor, expected, node.key);
      if (node.entry) assert.equal(node.entry.accentColor, expected, node.key);
      for (const row of node.rows || []) row.items.forEach(visit);
    };
    visit(root);
    projection.entries.forEach((entry) => assert.equal(entry.accentColor, expected, entry.key));
    assert.equal(projection.count, 5);
    assert.equal(projection.entries.get("product:9").items.length, 0);
  }
  const noDomain = buildSoftwareDefectPartitions({ id: 10, nodes: [
    { id: 2, name: "历史根目录", kind: "directory", parentId: null },
    { id: 3, name: "直属历史产品", kind: "product", parentId: 2 },
  ] });
  assert.equal(noDomain.rows[0].items[0].isDomain, false);
  assert.equal(noDomain.rows[0].items[0].accentColor, "#2a78d6");
  assert.equal(noDomain.entries.get("product:3").accentColor, "#2a78d6");
});

test("renaming, child sorting, filters and refreshed requirements preserve row colors", () => {
  const colorTree = { ...tree, nodes: [...tree.nodes.map((node) => ({
    ...node, id: node.id === 1 ? 14 : node.id,
    parentId: node.parentId === 1 ? 14 : node.parentId,
  })), { id: 100, kind: "domain", name: "前置产品域", parentId: null, sortOrder: -1 }] };
  const snapshot = structuredClone(colorTree);
  const reordered = { ...colorTree, nodes: colorTree.nodes.map((node) => ({
    ...node, name: `${node.name}改名`, sortOrder: node.parentId == null ? node.sortOrder : 100 - (node.sortOrder || 0),
  })).reverse() };
  const refreshed = records.map((item) => ({ ...item, title: `${item.title}刷新`, priority: "P0" }));
  for (const projection of [
    buildSoftwareDefectPartitions(colorTree, records),
    buildSoftwareDefectPartitions(reordered, refreshed),
    buildSoftwareDefectPartitions(colorTree, records, { searchQuery: "MODEL-B" }),
    buildSoftwareDefectPartitions(colorTree, records, { scopeNodeId: 5 }),
    buildSoftwareDefectPartitions(colorTree, records.filter((item) => item.stage === "已完成"), { pruneEmpty: true }),
  ]) {
    assert.ok(projection.entries.size > 0);
    assert.equal(projection.rows.at(-1).items[0].accentColor, "#eb6834");
    projection.entries.forEach((entry) => assert.equal(entry.accentColor, "#eb6834", entry.key));
  }
  assert.deepEqual(colorTree, snapshot);
});

test("all domains in a row share its color regardless of IDs and API order", () => {
  const rowTree = { id: 10, nodes: [
    { id: 1, name: "第三行", kind: "domain", parentId: null, sortOrder: 30 },
    { id: 2, name: "第一行甲", kind: "domain", parentId: null, sortOrder: 10 },
    { id: 3, name: "第一行乙", kind: "domain", parentId: null, sortOrder: 10 },
    { id: 4, name: "第二行", kind: "domain", parentId: null, sortOrder: 20 },
    { id: 5, name: "第四行", kind: "domain", parentId: null, sortOrder: 40 },
  ] };
  const snapshot = structuredClone(rowTree);
  const projection = buildSoftwareDefectPartitions(rowTree);
  assert.deepEqual(projection.rows.map((row) => row.items.map((node) => node.nodeId)), [[2, 3], [4], [1], [5]]);
  assert.deepEqual(projection.rows.map((row) => row.items.map((node) => node.accentColor)), [
    ["#2a78d6", "#2a78d6"], ["#eb6834"], ["#1baf7a"], ["#2a78d6"],
  ]);
  const filtered = buildSoftwareDefectPartitions(rowTree, [], { searchQuery: "第一行乙" });
  assert.equal(filtered.rows[0].items[0].accentColor, "#2a78d6");
  const thirdRow = buildSoftwareDefectPartitions(rowTree, [], { scopeNodeId: 1 });
  assert.equal(thirdRow.rows[0].items[0].accentColor, "#1baf7a");
  assert.deepEqual(rowTree, snapshot);
});

test("partition rows use strict sortOrder groups and stable API order", () => {
  const nodes = [{ key: "b", sortOrder: 2 }, { key: "a", sortOrder: 2 }, { key: "c", sortOrder: 1 }];
  assert.deepEqual(softwareDefectPartitionRows(nodes).map((row) => row.items.map((item) => item.key)), [["c"], ["b", "a"]]);
  assert.equal(nodes[0].key, "b");
});
test("adaptive mixed rows leave room for each directory level and its product cards", () => {
  const products = [{ kind: "product" }, { kind: "directory" }];
  assert.equal(softwareDefectPartitionRowMinWidth(products), 180);
  const directory = { kind: "partition", depth: 2 };
  assert.equal(softwareDefectPartitionRowMinWidth([...products, directory]), 206);
  const domain = { kind: "partition", depth: 1 };
  assert.equal(softwareDefectPartitionRowMinWidth([directory, domain, ...products]), 452);
  assert.equal(softwareDefectPartitionRowMinWidth([domain, domain]), 452);
  assert.equal(softwareDefectPartitionRowMinWidth([]), 180);
  assert.deepEqual(products, [{ kind: "product" }, { kind: "directory" }]);
});
test("two directory levels flatten deeper products and retain independent directory associations", () => {
  const projection = buildSoftwareDefectPartitions(tree, records);
  const root = projection.rows[0].items[0];
  assert.equal(root.depth, 1);
  assert.equal(projection.rootTitle, SOFTWARE_DEFECT_PARTITION_ROOT_TITLE);
  assert.equal(root.name, "软件");
  assert.equal(root.rows.length, 2);
  const directory = root.rows[0].items[0];
  assert.equal(directory.depth, 2);
  assert.deepEqual(root.rows[0].items.map((item) => item.key), ["directory:2", "product:8"]);
  assert.deepEqual(directory.rows[0].items.map((item) => item.key), ["product:3", "product:4"]);
  assert.equal(directory.entry.items[0].id, 4);
  assert.equal(directory.rows[1].items[0].key, "directory:5");
  assert.equal(projection.entries.get("directory:5").path, "软件 / 平台 / 深层目录");
  assert.equal(projection.entries.get("product:6").path, "软件 / 平台 / 深层目录 / 历史产品");
  assert.equal(projection.entries.get("product:4").model, "CODE-A");
  assert.equal(projection.entries.get("product:3").items.length, 1);
  assert.equal(projection.entries.get("product:9").items.length, 0);
  assert.equal(projection.count, 5);
  assert.deepEqual(new Set(projection.items.map((item) => item.id)), new Set(records.map((item) => item.id)));
  assert.deepEqual(directory.rows.flatMap((row) => row.items).filter((item) => item.kind === "partition"), []);
});
test("scope, search and dimension filters share entries, lists and the batch range", () => {
  const scoped = buildSoftwareDefectPartitions(tree, records, { scopeNodeId: 5 });
  assert.deepEqual(new Set(scoped.items.map((item) => item.id)), new Set([3, 5]));
  assert.equal(scoped.rows[0].items[0].rows[0].items[0].entry, null);
  assert.equal(scoped.entries.has("product:3"), false);
  const searched = buildSoftwareDefectPartitions(tree, records, { searchQuery: "MODEL-B" });
  assert.deepEqual(searched.items.map((item) => item.id), [1]);
  assert.equal(searched.rootTitle, SOFTWARE_DEFECT_PARTITION_ROOT_TITLE);
  assert.equal(searched.rows[0].items[0].name, "软件");
  assert.equal(searched.rows[0].items[0].rows[0].items[0].name, "平台");
  assert.equal(buildSoftwareDefectPartitions(tree, records, { searchQuery: "名称搜索" }).count, 1);
  const dimension = buildSoftwareDefectPartitions(tree, records.filter((item) => item.stage === "已完成"), { pruneEmpty: true });
  assert.equal(dimension.count, 2);
  assert.equal(dimension.entries.has("product:9"), false);
  assert.equal(dimension.entries.has("directory:2"), false);
  assert.equal(dimension.rows[0].items[0].rows.length, 1);
  assert.equal(buildSoftwareDefectPartitions(tree, records, { searchQuery: "无匹配" }).rows.length, 0);
  assert.equal(buildSoftwareDefectPartitions(null, records), null);
});
test("list select-all preserves selections outside the list and toggles only editable IDs", () => {
  assert.deepEqual([...toggleSoftwareDefectListSelection(new Set([1, 8]), [1, 2])], [1, 8, 2]);
  assert.deepEqual([...toggleSoftwareDefectListSelection(new Set([1, 2, 8]), [1, 2])], [8]);
  assert.deepEqual([...toggleSoftwareDefectListSelection(new Set([8]), [])], [8]);
});
test("software partition URL preserves scope and unrelated parameters", () => {
  const search = buildSoftwareDefectDirectorySearch("?keep=yes", { view: "partition", treeId: 10, nodeId: 5 });
  const navigation = parseSoftwareDefectDirectoryNavigation(search);
  assert.equal(navigation.view, "partition");
  assert.equal(navigation.treeId, 10);
  assert.equal(navigation.nodeId, 5);
  assert.equal(new URLSearchParams(search).get("keep"), "yes");
});
