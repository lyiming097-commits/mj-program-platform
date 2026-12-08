import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { buildRequirementProductTree } from "./requirement-product-tree.js";
import { requirementMatchesProductDirectory } from "./requirement-product-directory-filter.js";
import {
  groupSelfMadeRequirements,
  UNASSIGNED_SELF_MADE_SERIES_LABEL,
} from "./requirement-self-made-lanes.js";
import { canDragRequirementForView, groupRequirementsByStage, requirementLaneMutation } from "./requirement-lane-drag.js";

const approvedStages = ["待审核", "未排期", "排期中", "待讨论", "开发中", "暂停", "已完成"];
const taxonomy = [
  { productDomain: "自制设备", categoryA: "讲台", categoryB: "讲台系列产品", productDomainSortOrder: 1, categoryASortOrder: 1, categoryBSortOrder: 1 },
  { productDomain: "自制设备", categoryA: "讲台", categoryB: "讲台显示器系列产品", productDomainSortOrder: 1, categoryASortOrder: 1, categoryBSortOrder: 2 },
  { productDomain: "自制设备", categoryA: "板书", categoryB: "单板形式板书产品", productDomainSortOrder: 1, categoryASortOrder: 2, categoryBSortOrder: 1 },
  { productDomain: "自制设备", categoryA: "板书", categoryB: "推拉形式板书产品", productDomainSortOrder: 1, categoryASortOrder: 2, categoryBSortOrder: 2 },
  { productDomain: "自制设备", categoryA: "板书", categoryB: "大屏配套板书产品", productDomainSortOrder: 1, categoryASortOrder: 2, categoryBSortOrder: 3 },
  { productDomain: "自制设备", categoryA: "讲台", categoryB: "重复分类", productDomainSortOrder: 1, categoryASortOrder: 1, categoryBSortOrder: 3 },
  { productDomain: "自制设备", categoryA: "板书", categoryB: "重复分类", productDomainSortOrder: 1, categoryASortOrder: 2, categoryBSortOrder: 4 },
];

const requirement = (id, categoryA = "", categoryB = "", values = {}) => ({
  id,
  productSource: "archive",
  productScopeLevel: categoryB ? "categoryB" : categoryA ? "categoryA" : "productDomain",
  productDomain: "自制设备",
  productCategoryA: categoryA,
  productCategoryB: categoryB,
  stage: "未排期",
  ...values,
});

const directory = (rows = taxonomy, requirements = []) => buildRequirementProductTree(requirements, [], rows);
const lanes = (tree, requirements, stages = approvedStages) => groupSelfMadeRequirements(tree, requirements, stages);
const desktopLanes = (tree, requirements) => groupSelfMadeRequirements(tree, requirements, approvedStages, {
  allDomains: true, hideEmpty: true,
});

test("product series use categoryB order and retain empty catalog categories", () => {
  const requirements = [
    requirement(1, "板书", "推拉形式板书产品"),
    requirement(2, "讲台", "讲台系列产品"),
  ];
  const groups = lanes(directory([...taxonomy].reverse()), requirements);

  assert.deepEqual(groups.map((group) => group.label), [
    "讲台系列产品",
    "讲台显示器系列产品",
    "讲台 / 重复分类",
    "单板形式板书产品",
    "推拉形式板书产品",
    "大屏配套板书产品",
    "板书 / 重复分类",
  ]);
  assert.deepEqual(groups.map((group) => group.items.map((item) => item.id)), [
    [2],
    [],
    [],
    [],
    [1],
    [],
    [],
  ]);
});

test("duplicate categoryB names stay separate by categoryA path", () => {
  const groups = lanes(directory(), [
    requirement(1, "讲台", "重复分类"),
    requirement(2, "板书", "重复分类"),
  ]);

  assert.deepEqual(
    groups.filter((group) => group.items.length).map((group) => [group.label, group.items.map((item) => item.id)]),
    [["讲台 / 重复分类", [1]], ["板书 / 重复分类", [2]]],
  );
});

test("requirement-only categoryB paths are appended even without catalog products", () => {
  const requirements = [requirement(1, "新二级分类", "新产品系列")];
  const groups = lanes(directory(taxonomy.slice(0, 1)), requirements);

  assert.deepEqual(groups.map((group) => group.label), ["讲台系列产品", "新产品系列"]);
  assert.deepEqual(groups.at(-1).items.map((item) => item.id), [1]);
});

test("requirements without categoryB go to an explicit fallback lane", () => {
  const requirements = [
    requirement(1, "讲台", "", { productScopeLevel: "categoryA" }),
    requirement(2, "", "", { productScopeLevel: "productDomain" }),
    requirement(3, "讲台", "残留分类", { productScopeLevel: "categoryA" }),
  ];
  const groups = lanes([], requirements);

  assert.deepEqual(groups.map((group) => group.label), [UNASSIGNED_SELF_MADE_SERIES_LABEL, "残留分类"]);
  assert.deepEqual(groups[0].items.map((item) => item.id), [1, 2]);
  assert.deepEqual(groups[1].items.map((item) => item.id), [3]);
});

test("a categoryB snapshot remains in its product series even when the legacy scope level is broader", () => {
  const requirements = [
    requirement(1, "讲台", "讲台系列产品", { productScopeLevel: "categoryA" }),
    requirement(2, "讲台", "讲台显示器系列产品", { productScopeLevel: "productDomain" }),
  ];

  const groups = lanes(directory(), requirements);

  assert.deepEqual(groups.find((group) => group.label === "讲台系列产品").items.map((item) => item.id), [1]);
  assert.deepEqual(groups.find((group) => group.label === "讲台显示器系列产品").items.map((item) => item.id), [2]);
  assert.equal(groups.find((group) => group.label === UNASSIGNED_SELF_MADE_SERIES_LABEL), undefined);
});

test("domain-level and historical requirements remain visible while other domains, custom trees and rejected stages stay out", () => {
  const requirements = [
    requirement(1, "讲台", "讲台系列产品"),
    requirement(2, "", "", { productScopeLevel: "productDomain" }),
    requirement(3, "讲台", "讲台系列产品", { productDomain: "其他产品域" }),
    requirement(4, "讲台", "讲台系列产品", { productSource: "custom" }),
    requirement(5, "历史二级", "历史产品系列"),
    requirement(6, "讲台", "讲台系列产品", { stage: "待审核" }),
    requirement(7, "讲台", "讲台系列产品", { stage: "已驳回" }),
  ];
  const groups = lanes(directory(taxonomy, requirements), requirements);

  assert.deepEqual(groups.flatMap((group) => group.items.map((item) => item.id)), [1, 6, 2, 5]);
  assert.equal(groups.some((group) => group.label === "历史产品系列"), true);
});

test("pending review and discussion stages remain visible before projection", () => {
  const requirements = [
    requirement(1, "讲台", "讲台系列产品", { stage: "待讨论" }),
    requirement(2, "讲台", "讲台系列产品", { stage: "待审核" }),
    requirement(3, "讲台", "讲台系列产品", { stage: "已驳回" }),
  ];
  const groups = lanes(directory(), requirements);

  assert.deepEqual(groups[0].items.map((item) => item.id), [1, 2]);
  assert.deepEqual(groupRequirementsByStage(requirements, ["待审核", "已驳回"]).map((group) => group.items.length), [1, 1]);
});

test("directory, type, stage, and search filters compose before self-made projection", () => {
  const requirements = [
    requirement(1, "讲台", "讲台系列产品", { requirementType: "优化", title: "升级讲台" }),
    requirement(2, "讲台", "讲台系列产品", { requirementType: "新品", title: "升级讲台" }),
    requirement(3, "讲台", "讲台显示器系列产品", { requirementType: "优化", title: "升级显示器" }),
  ];
  const filtered = requirements.filter((item) => (
    requirementMatchesProductDirectory(item, {
      source: "archive",
      domain: "自制设备",
      categoryA: "讲台",
      categoryB: "讲台系列产品",
    })
    && item.requirementType === "优化"
    && item.stage === "未排期"
    && item.title.includes("升级")
  ));

  assert.deepEqual(lanes(directory(), filtered).flatMap((group) => group.items.map((item) => item.id)), [1]);
});

test("desktop displays occupied categoryB lanes in every archive domain and hides empty catalog lanes", () => {
  const rows = [
    ...taxonomy,
    { productDomain: "自制家居", categoryA: "家具", categoryB: "书桌", productDomainSortOrder: 2 },
    { productDomain: "合作设备", categoryA: "终端", categoryB: "控制器", productDomainSortOrder: 3 },
  ];
  const requirements = [
    requirement(1, "终端", "控制器", { productDomain: "合作设备" }),
    requirement(2, "家具", "书桌", { productDomain: "自制家居", stage: "待审核" }),
    requirement(3, "讲台", "讲台系列产品"),
    requirement(4, "家具", "书桌", { productDomain: "自制家居", stage: "已驳回" }),
    requirement(5, "家具", "書桌", { productSource: "custom" }),
  ];
  const groups = desktopLanes(directory(rows), requirements);

  assert.deepEqual(groups.map((group) => [group.label, group.items.map((item) => item.id)]), [
    ["讲台系列产品", [3]], ["书桌", [2]], ["控制器", [1]],
  ]);
  assert.deepEqual(desktopLanes(directory(rows), []), []);
});

test("desktop separates duplicate names by full domain and categoryA paths", () => {
  const requirements = [
    requirement(1, "目录甲", "相同分类"),
    requirement(2, "目录乙", "相同分类"),
    requirement(3, "目录甲", "相同分类", { productDomain: "自制家居" }),
  ];
  const groups = desktopLanes([], requirements);

  assert.deepEqual(groups.map((group) => group.label), [
    "自制设备 / 目录甲 / 相同分类", "自制设备 / 目录乙 / 相同分类", "自制家居 / 目录甲 / 相同分类",
  ]);
  assert.equal(new Set(groups.map((group) => group.key)).size, 3);
  assert.deepEqual(groups.map((group) => group.items.map((item) => item.id)), [[1], [2], [3]]);
  assert.equal(desktopLanes([], [requirements[2]])[0].label, "相同分类");
  assert.equal(desktopLanes([], [requirements[2]])[0].key, groups[2].key);
});

test("desktop appends requirement-only and historical lanes in first-seen order without dropping broader scopes", () => {
  const requirements = [
    requirement(1, "历史家具", "旧书桌", { productDomain: "退市产品域", productScopeLevel: "productDomain" }),
    requirement(2, "讲台", "讲台系列产品"),
    requirement(3, "家具", "待建分类", { productDomain: "自制家居", productScopeLevel: "categoryA" }),
    requirement(4, "历史家具", "旧书桌", { productDomain: "退市产品域" }),
    requirement(5, "家具", "", { productDomain: "自制家居" }),
    requirement(6, "", "无上级分类", { productDomain: "自制家居" }),
  ];
  const groups = desktopLanes(directory(taxonomy, requirements), requirements);

  assert.deepEqual(groups.map((group) => [group.label, group.items.map((item) => item.id)]), [
    ["讲台系列产品", [2]], ["旧书桌", [1, 4]], ["待建分类", [3]],
    [UNASSIGNED_SELF_MADE_SERIES_LABEL, [5]], ["无上级分类", [6]],
  ]);
  const ids = groups.flatMap((group) => group.items.map((item) => item.id));
  assert.equal(new Set(ids).size, requirements.length);
  assert.deepEqual(ids.sort((left, right) => left - right), requirements.map((item) => item.id));
});

test("lane options preserve their domain and empty-category query semantics", () => {
  const rows = [...taxonomy, { productDomain: "自制家居", categoryA: "家具", categoryB: "书桌" }];
  const requirements = [
    requirement(1, "讲台", "讲台系列产品"),
    requirement(2, "家具", "书桌", { productDomain: "自制家居", title: "升级书桌", requirementType: "产品优化" }),
    requirement(3, "家具", "书桌", { productDomain: "自制家居", title: "升级书桌", requirementType: "问题修复" }),
  ];
  const tree = directory(rows);
  const filtered = requirements.filter((item) => (
    requirementMatchesProductDirectory(item, { source: "archive", domain: "自制家居", categoryA: "家具" })
    && item.requirementType === "产品优化" && item.title.includes("升级") && item.stage === "未排期"
  ));
  assert.deepEqual(desktopLanes(tree, filtered).map((group) => [group.label, group.items.map((item) => item.id)]), [["书桌", [2]]]);
  assert.equal(lanes(tree, requirements).length, taxonomy.length);
  assert.deepEqual(lanes(tree, requirements).flatMap((group) => group.items.map((item) => item.id)), [1]);
  assert.equal(lanes(tree, []).length, taxonomy.length);
});

test("self-made view uses existing cards without allowing lane writes", () => {
  const board = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
  assert.match(board, /approvedSelfMadeStages = computed\([\s\S]*requirementStageOptions\.slice\(1\)[\s\S]*rejectedStage/);
  assert.match(board, /groupSelfMadeRequirements\([\s\S]*archiveDirectoryTree\.value,[\s\S]*filteredRequirements\.value,[\s\S]*approvedSelfMadeStages\.value/);
  assert.match(board, /allDomains: true, hideEmpty: true/);
  assert.match(board, /displayedRequirementCount = computed\([\s\S]*groupedRequirements\.value\.reduce/);
  assert.match(board, /productError[\s\S]*@click="retryProductCatalog"/);
  assert.match(board, /is-self-made-columns/);
  assert.equal(canDragRequirementForView({ view: "self-made", finePointer: true, canEdit: true, canManage: true }), false);
  assert.equal(requirementLaneMutation("self-made", "讲台系列产品", {}), null);
});
