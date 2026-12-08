import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  buildCustomProductHierarchy,
  customDirectoryPathIds,
} from "./concrete-product-hierarchy.js";

const apiUrl = new URL("../../api/dev-management.js", import.meta.url);
const pickerUrl = new URL("./ConcreteProductSourcePicker.vue", import.meta.url);
const versionsUrl = new URL("./VersionsBoard.vue", import.meta.url);
const scheduleUrl = new URL("./ScheduleBoard.vue", import.meta.url);

test("API payloads and mappings preserve separate archive and custom identifiers", async () => {
  const api = await readFile(apiUrl, "utf8");

  assert.match(api, /productSource === "custom"[\s\S]*customScopeNodeId: Number\(values\.customScopeNodeId\) \|\| null/);
  assert.match(api, /productSource: item\.productSource \|\| null,[\s\S]*customProductId: Number\(item\.customProductId\) \|\| null/);
  assert.match(api, /values\.productSource === "custom"[\s\S]*customProductId: Number\(values\.customProductId\) \|\| null/);
  assert.match(api, /productSource: item\.productSource \|\| branch\?\.productSource \|\| "archive"/);
  assert.match(api, /customProduct: mapCustomProductSummary\(item\.customProduct\)/);
  assert.match(api, /custom-product-trees\/\$\{treeId\}\/nodes/);
});

test("shared product picker clears stale identities whenever source or tree changes", async () => {
  const picker = await readFile(pickerUrl, "utf8");

  assert.match(picker, /function clearedSelection\(productSource, customTreeId = null\)/);
  assert.match(picker, /emit\("change", clearedSelection\("archive"\)\)/);
  assert.match(picker, /emit\("change", clearedSelection\("custom", treeId\)\)/);
  assert.match(picker, /async function changeCustomTree\(treeId\)[\s\S]*emit\("change", clearedSelection\("custom", id\)\)/);
  assert.match(picker, /@change="changeCustomTree"/);
  assert.match(picker, /allowEmpty && !requiredSource/);
});

test("custom product hierarchy follows arbitrary parent depth and keeps direct products", () => {
  const nodes = [
    { id: 10, parentId: null, kind: "domain", name: "产品域乙", sortOrder: 2, effectiveActive: true, path: [{ id: 10, kind: "domain", name: "产品域乙" }] },
    { id: 1, parentId: null, kind: "domain", name: "产品域甲", sortOrder: 1, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "产品域甲" }] },
    { id: 2, parentId: 1, kind: "directory", name: "目录一", levelLabel: "产品系列", sortOrder: 1, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "产品域甲" }, { id: 2, kind: "directory", name: "目录一" }] },
    { id: 3, parentId: 2, kind: "directory", name: "目录二", levelLabel: "产品分类", sortOrder: 1, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "产品域甲" }, { id: 2, kind: "directory", name: "目录一" }, { id: 3, kind: "directory", name: "目录二" }] },
    { id: 20, parentId: null, kind: "product", name: "根级产品", sortOrder: 1, effectiveActive: true, path: [{ id: 20, kind: "product", name: "根级产品" }] },
    { id: 21, parentId: 1, kind: "product", name: "域级产品", sortOrder: 1, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "产品域甲" }, { id: 21, kind: "product", name: "域级产品" }] },
    { id: 22, parentId: 3, kind: "product", name: "深层产品", sortOrder: 1, effectiveActive: true, path: [{ id: 1, kind: "domain", name: "产品域甲" }, { id: 2, kind: "directory", name: "目录一" }, { id: 3, kind: "directory", name: "目录二" }, { id: 22, kind: "product", name: "深层产品" }] },
    { id: 23, parentId: 3, kind: "product", name: "停用产品", sortOrder: 2, effectiveActive: false, path: [] },
  ];

  const root = buildCustomProductHierarchy(nodes, []);
  assert.deepEqual(root.levels[0].options.map((option) => option.value), ["1", "10"]);
  assert.deepEqual(root.products.map((node) => node.id), [20]);

  const domain = buildCustomProductHierarchy(nodes, [1]);
  assert.equal(domain.levels[1].label, "一级目录");
  assert.equal(domain.levels[1].options[0].label, "目录一 · 产品系列 · 一级目录");
  assert.equal(domain.levels[1].options[0].selectedLabel, "目录一 · 产品系列 · 一级目录");
  assert.deepEqual(domain.products.map((node) => node.id), [21]);

  const deep = buildCustomProductHierarchy(nodes, [1, 2, 3]);
  assert.deepEqual(deep.pathIds, [1, 2, 3]);
  assert.equal(deep.levels[2].label, "二级目录");
  assert.equal(deep.levels[2].options[0].label, "目录二 · 产品分类 · 二级目录");
  assert.deepEqual(deep.products.map((node) => node.id), [22]);
  assert.deepEqual(customDirectoryPathIds({ customProductId: 22 }, nodes), [1, 2, 3]);
});

test("custom product hierarchy preserves inactive historical paths without making them selectable", () => {
  const nodes = [
    { id: 7, parentId: null, kind: "domain", name: "历史域", effectiveActive: false, path: [{ id: 7, kind: "domain", name: "历史域" }] },
    { id: 8, parentId: 7, kind: "directory", name: "历史目录", effectiveActive: false, path: [{ id: 7, kind: "domain", name: "历史域" }, { id: 8, kind: "directory", name: "历史目录" }] },
    { id: 9, parentId: 8, kind: "product", name: "历史产品", effectiveActive: false, path: [{ id: 7, kind: "domain", name: "历史域" }, { id: 8, kind: "directory", name: "历史目录" }, { id: 9, kind: "product", name: "历史产品" }] },
  ];
  const value = { customProductId: 9, productPath: nodes[2].path };
  const hierarchy = buildCustomProductHierarchy(
    nodes,
    customDirectoryPathIds(value, nodes),
    { snapshotPath: value.productPath },
  );

  assert.deepEqual(hierarchy.pathIds, [7, 8]);
  assert.equal(hierarchy.levels[0].options[0].disabled, true);
  assert.match(hierarchy.levels[0].options[0].label, /历史记录/);
  assert.equal(hierarchy.levels[1].options[0].disabled, true);
  assert.deepEqual(hierarchy.products, []);
});

test("project creation and details enable hierarchical selection and intermediate navigation stays local", async () => {
  const [picker, projects, createDialog] = await Promise.all([
    readFile(pickerUrl, "utf8"),
    readFile(new URL("./ProjectsBoard.vue", import.meta.url), "utf8"),
    readFile(new URL("./ProjectCreateDialog.vue", import.meta.url), "utf8"),
  ]);

  assert.match(picker, /hierarchical: \{ type: Boolean, default: false \}/);
  assert.match(projects, /<ConcreteProductSourcePicker[\s\S]*:disabled="projectManagementLocked \|\| saving"[\s\S]*hierarchical/);
  assert.match(createDialog, /<ProjectProductsPicker[\s\S]*@change="projectDraft.products = \$event"/);
  assert.match(picker, /function changeArchiveHierarchy\(level, value\)[\s\S]*nextProductScope/);
  assert.match(picker, /function changeCustomHierarchyLevel\(index, value\)[\s\S]*customHierarchyPath\.value/);
  assert.match(picker, /if \(!props\.hierarchical\) emit\("change", clearedSelection\("custom", id\)\)/);
  assert.match(picker, /v-if="!hierarchical \|\| archiveHierarchyReady"/);
  assert.match(picker, /\.concrete-product-hierarchy-fields \{[^}]*grid-template-columns: repeat\(2, minmax\(0, 1fr\)\)/);

});

test("version and schedule views keep source-aware product selection and filtering", async () => {
  const [versions, schedule] = await Promise.all([
    readFile(versionsUrl, "utf8"),
    readFile(scheduleUrl, "utf8"),
  ]);

  assert.match(versions, /selectedProductSource = ref\(initialMaterialSelection\?\.source \|\| "archive"\)/);
  assert.match(versions, /productSource: "custom", customProductId: selectedProductId\.value/);
  assert.match(versions, /branch\.productSource === "custom"/);
  assert.match(schedule, /parts\[0\] === "custom"/);
  assert.match(schedule, /item\.productSource === "custom"/);
  assert.match(schedule, /item\.productPath \|\| \[\]/);
});

test("schedule project cards omit product paths while requirements and filters keep them", async () => {
  const schedule = await readFile(scheduleUrl, "utf8");
  const card = await readFile(new URL("./ScheduleRecordCard.vue", import.meta.url), "utf8");
  const requirementCard = card.match(/<template v-if="kind === 'requirement'">[\s\S]*?<\/template>/)?.[0] || "";
  const projectCard = card.match(/<template v-else>[\s\S]*?<\/template>/)?.[0] || "";

  assert.match(requirementCard, /<p>\{\{ productPath \}\} · \{\{ requirementLabel \}\}类型：/);
  assert.match(projectCard, /<p>\{\{ item\.owner \}\} · \{\{ formatDate\(item\.start\) \}\} 至 \{\{ formatDate\(item\.due\) \|\| "未定" \}\} · 已关联 \{\{ linkedCount\(item, workItemType\) \}\} 条\{\{ requirementLabel \}\}<\/p>/);
  assert.doesNotMatch(projectCard, /itemProductPath\(project\)/);
  assert.match(schedule, /matchesDirectory\(project, scheduleDirectoryFilter\.value\)/);
  assert.match(schedule, /aria-label="排期产品来源和路径筛选"/);
});
