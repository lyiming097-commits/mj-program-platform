import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { buildScheduleProductGroups, buildScheduleProductRows, scheduleProductIdentity, SCHEDULE_PRODUCT_ROW_SORT_OPTIONS } from "./schedule-product-groups.js";

const archive = (id, productId, values = {}) => ({
  id, productSource: "archive", productScopeLevel: "product", productArchiveId: productId,
  product: "同名产品", productDomain: "硬件", productCategoryA: "终端", productCategoryB: "控制器", ...values,
});
const custom = (id, treeId, nodeId, values = {}) => ({
  id, productSource: "custom", productScopeLevel: "customProduct", customTreeId: treeId, customScopeNodeId: nodeId,
  product: "同名产品", productPath: [{ id: 1, name: "控制系统" }, { id: nodeId, name: "同名产品" }],
  customProduct: { name: "同名产品", abbr: "控制器", model: "S-1", isActive: true }, ...values,
});

test("stable product identities separate names, sources and custom trees without duplicating records", () => {
  const records = [archive(1, 11), archive(2, 11), archive(3, 12), custom(4, 1, 11), custom(5, 2, 11)];
  const groups = buildScheduleProductGroups(records);
  assert.equal(groups.length, 4);
  assert.deepEqual(groups.find((group) => group.key === "archive:product:11").items.map((item) => item.id), [1, 2]);
  assert.deepEqual(groups.flatMap((group) => group.items.map((item) => item.id)).sort(), [1, 2, 3, 4, 5]);
  assert.equal(new Set(groups.map((group) => group.key)).size, 4);
});

test("projects use their own product, independently of linked requirement products", () => {
  const records = [
    { ...archive(1, 21), productScopeLevel: undefined, requirementIds: [99] },
    { ...custom(2, 5, 42), customScopeNodeId: undefined, customProductId: 42, productScopeLevel: undefined },
    { id: 3, productSource: null, requirementIds: [99] },
  ];
  const groups = buildScheduleProductGroups(records, { kind: "project" });
  assert.deepEqual(new Set(groups.map((group) => group.key)), new Set(["archive:product:21", "custom:tree:5:product:42", "unassigned"]));
  assert.equal(groups.at(-1).name, "未指定产品归属");
});

test("directory scopes group at their real range rather than expanding into descendants", () => {
  const records = [
    archive(1, null, { product: "", productScopeLevel: "productDomain", productCategoryA: "", productCategoryB: "" }),
    archive(2, null, { product: "", productScopeLevel: "categoryA", productCategoryB: "" }),
    archive(3, 3),
    custom(4, 1, 20, { productScopeLevel: "customDirectory", productPath: [{ id: 20, name: "目录" }] }),
    custom(5, 2, 20, { productScopeLevel: "customDirectory", productPath: [{ id: 20, name: "目录" }] }),
  ];
  const groups = buildScheduleProductGroups(records);
  assert.equal(groups.length, 5);
  assert.equal(groups.filter((group) => group.type === "directory").length, 4);
  assert.ok(groups.some((group) => group.name === "目录范围：硬件 / 终端"));
  assert.equal(groups.flatMap((group) => group.items).length, records.length);
});

test("historical snapshots and missing ownership stay visible and retain distinct paths", () => {
  const records = [
    archive(1, null, { productDomain: "旧域甲" }),
    archive(2, null, { productDomain: "旧域乙" }),
    { id: 3 }, { id: 4, productScopeLevel: "product", productSource: "archive", productArchiveId: null },
    custom(5, 1, 7, { productIsActive: false, customProduct: { name: "旧产品", isActive: false } }),
  ];
  const groups = buildScheduleProductGroups(records);
  assert.equal(groups.length, 4);
  assert.deepEqual(groups.at(-1).items.map((item) => item.id), [3, 4]);
  assert.equal(groups.find((group) => group.key === "custom:tree:1:product:7").product.isHistorical, true);
});

test("catalog enrichment uses shared card fields and failure does not imply deletion", () => {
  const record = archive(1, 11);
  assert.equal(scheduleProductIdentity(record, "requirement", [], false).product.isHistorical, false);
  assert.equal(scheduleProductIdentity(record, "requirement", [], true).product.isHistorical, true);
  const enriched = scheduleProductIdentity(record, "requirement", [{
    productArchiveId: 11, name: "当前产品名", abbr: "简称", model: "T-100", hasCoverImage: true,
  }], true);
  assert.equal(enriched.product.name, "当前产品名");
  assert.equal(enriched.product.abbr, "简称");
  assert.equal(enriched.product.model, "T-100");
  assert.equal(enriched.product.hasCoverImage, true);
  assert.equal(enriched.key, "archive:product:11");
});

test("a moved archive product keeps one schedule group at its current path", () => {
  const records = [archive(1, 601, {
    productDomain: "旧域", productCategoryA: "旧系列", productCategoryB: "旧分类",
  })];
  const groups = buildScheduleProductGroups(records, {
    catalogLoaded: true,
    catalogProducts: [{
      productArchiveId: 601, name: "当前产品", productDomain: "新域",
      categoryA: "新系列", categoryB: "新分类", isActive: false,
    }],
  });

  assert.equal(groups.length, 1);
  assert.equal(groups[0].key, "archive:product:601");
  assert.equal(groups[0].path, "产品档案 · 新域 / 新系列 / 新分类 / 当前产品");
});

test("group sorting keeps child order and filtered records determine counts", () => {
  const records = [archive(4, 1, { product: "乙" }), archive(2, 2, { product: "甲" }), archive(1, 1, { product: "乙" }), { id: 3 }];
  const groups = buildScheduleProductGroups(records);
  assert.deepEqual(groups.map((group) => group.name), ["甲", "乙", "未指定产品归属"]);
  assert.deepEqual(groups[1].items.map((item) => item.id), [4, 1]);
  const filtered = buildScheduleProductGroups(records.filter((item) => item.id === 1));
  assert.equal(filtered.length, 1);
  assert.equal(filtered[0].items.length, 1);
});

test("row sort defaults and unsupported modes retain the existing product name and identity order", () => {
  const records = [archive(4, 2, { product: "B" }), archive(2, 1, { product: "A" }), archive(1, 2, { product: "B" }), { id: 3 }];
  const expected = ["archive:product:1", "archive:product:2", "unassigned"];
  assert.deepEqual(SCHEDULE_PRODUCT_ROW_SORT_OPTIONS.map((option) => option.value), ["product-name", "requirement-priority", "requirement-month", "project-deadline"]);
  for (const sortBy of [undefined, "product-name", "unsupported"]) {
    const rows = buildScheduleProductRows(records, [], { sortBy });
    assert.deepEqual(rows.map((row) => row.key), expected);
    assert.deepEqual(rows[1].requirements.map((item) => item.id), [4, 1]);
  }
  assert.deepEqual(records.map((item) => item.id), [4, 2, 1, 3]);
});

test("priority rows use the highest configured visible priority and put missing or unknown values last", () => {
  const requirements = [
    archive(1, 11, { product: "B", priority: "P3" }), archive(2, 11, { product: "B", priority: "P0" }),
    archive(3, 12, { product: "A", priority: "P1" }), archive(4, 13, { product: "C", priority: "unknown" }),
    archive(5, 14, { product: "D", priority: "" }), { id: 6, priority: "P0" },
  ];
  const projects = [archive(7, 15, { product: "E" })];
  const options = { sortBy: "requirement-priority" };
  const rows = buildScheduleProductRows(requirements, projects, options);
  assert.deepEqual(rows.map((row) => row.key), [11, 12, 13, 14, 15].map((id) => `archive:product:${id}`).concat("unassigned"));
  assert.deepEqual(rows[0].requirements.map((item) => item.id), [1, 2]);
  assert.equal(buildScheduleProductRows(requirements, projects, { ...options, priorities: ["P1", "P0", "P3"] })[0].key, "archive:product:12");
  assert.equal(buildScheduleProductRows(requirements.filter((item) => item.id !== 2), projects, options)[0].key, "archive:product:12");
});

test("execution month rows use their earliest valid year-month, not unplanned or malformed months", () => {
  const requirements = [
    archive(1, 11, { product: "B", targetMonth: "2027-11" }), archive(2, 11, { product: "B", targetMonth: "2026-02" }),
    archive(3, 12, { product: "A", targetMonth: "2026-10" }), archive(4, 13, { product: "C", targetMonth: "__unplanned__" }),
    archive(5, 14, { product: "D", targetMonth: "2026-13" }), archive(6, 15, { product: "E", targetMonth: "2月" }),
    { id: 7, targetMonth: "2020-01" },
  ];
  const rows = buildScheduleProductRows(requirements, [archive(8, 16, { product: "F" })], { sortBy: "requirement-month" });
  assert.deepEqual(rows.map((row) => row.key), [11, 12, 13, 14, 15, 16].map((id) => `archive:product:${id}`).concat("unassigned"));
  assert.deepEqual(rows[0].requirements.map((item) => item.id), [1, 2]);
});

test("deadline rows use the earliest real calendar day including overdue and leap dates without sorting cards", () => {
  const projects = [
    archive(1, 11, { product: "B", due: "2027-01-01" }), archive(2, 11, { product: "B", due: "2024-02-29" }),
    archive(3, 12, { product: "A", due: "2026-11-01" }), archive(4, 13, { product: "C", due: "2025-02-29" }),
    archive(5, 14, { product: "D", due: "2026-04-31" }), archive(6, 15, { product: "E", due: "not-a-date" }),
    archive(7, 16, { product: "F", due: null }), { id: 8, due: "2020-01-01" },
  ];
  const rows = buildScheduleProductRows([archive(9, 17, { product: "G" })], projects, { sortBy: "project-deadline" });
  assert.deepEqual(rows.map((row) => row.key), [11, 12, 13, 14, 15, 16, 17].map((id) => `archive:product:${id}`).concat("unassigned"));
  assert.deepEqual(rows[0].projects.map((item) => item.id), [1, 2]);
  assert.deepEqual(projects.map((item) => item.id), [1, 2, 3, 4, 5, 6, 7, 8]);
});

test("equal row sort values fall back to name, path and stable identity and empty input stays empty", () => {
  const records = [
    archive(1, 12, { product: "A", priority: "P1", productDomain: "B" }),
    archive(2, 11, { product: "A", priority: "P1", productDomain: "A" }),
    archive(3, 10, { product: "A", priority: "P1", productDomain: "A" }),
  ];
  assert.deepEqual(buildScheduleProductRows(records, [], { sortBy: "requirement-priority" }).map((row) => row.key),
    ["archive:product:10", "archive:product:11", "archive:product:12"]);
  for (const { value: sortBy } of SCHEDULE_PRODUCT_ROW_SORT_OPTIONS) assert.deepEqual(buildScheduleProductRows([], [], { sortBy }), []);
});

test("row priority sort keys are calculated once per record instead of during comparisons", () => {
  let reads = 0;
  const records = Array.from({ length: 40 }, (_, index) => {
    const item = archive(index + 1, index + 1, { product: `Product ${index}` });
    Object.defineProperty(item, "priority", { enumerable: false, get: () => { reads += 1; return `P${index % 4}`; } });
    return item;
  });
  assert.equal(buildScheduleProductRows(records, [], { sortBy: "requirement-priority" }).length, 40);
  assert.equal(reads, records.length);
});

test("desktop schedule rows always show records beside a static, labelled product card", () => {
  const board = readFileSync(new URL("./ScheduleBoard.vue", import.meta.url), "utf8");
  const shell = readFileSync(new URL("./ScheduleProductGroup.vue", import.meta.url), "utf8");

  assert.match(shell, /<ProductCatalogCardSummary/);
  assert.match(shell, /class="pd-schedule-product-card"[^>]*role="group"[^>]*:aria-label="group.name"[^>]*tabindex="-1"/);
  assert.match(shell, /<div class="pd-schedule-product-summary"/);
  assert.doesNotMatch(shell, /<button|aria-expanded|aria-controls|ChevronDown|selectedCount|requirementLabel|pd-schedule-product-rail/);
  assert.match(board, /<table class="pd-schedule-table"[\s\S]*<th scope="col"[\s\S]*<th scope="row"/);
  assert.equal((board.match(/<div class="pd-schedule-row-items">/g) || []).length, 2);
  assert.doesNotMatch(board, /collapsedProductKeys|productRowExpanded|toggleProductRow|expandProjectProduct|productPanelId|selectedGroupCount/);
  assert.match(board, /if \(isVisible\(productCard\)\) productCard.focus\(\)/);
});

test("product rows join both sides, retain one-sided and scope rows and omit unused catalog entries", () => {
  const requirements = [archive(1, 11), archive(2, 12), archive(3, null, { product: "", productScopeLevel: "categoryB" })];
  const projects = [{ ...archive(4, 11), requirementIds: [] }, { ...archive(5, 13), requirementIds: [99] }, { id: 6, products: [] }];
  const rows = buildScheduleProductRows(requirements, projects, { catalogProducts: [{ productArchiveId: 14, name: "无业务产品" }] });
  assert.equal(rows.length, 5);
  assert.equal(rows.some((row) => row.key === "archive:product:14"), false);
  assert.deepEqual(rows.find((row) => row.key === "archive:product:11").requirements.map((item) => item.id), [1]);
  assert.deepEqual(rows.find((row) => row.key === "archive:product:11").projects.map((item) => item.id), [4]);
  assert.equal(rows.find((row) => row.key === "archive:product:12").projects.length, 0);
  assert.equal(rows.find((row) => row.key === "archive:product:13").requirements.length, 0);
  assert.equal(rows.filter((row) => row.type === "directory").length, 1);
  assert.equal(rows.at(-1).type, "unassigned");
  assert.deepEqual(buildScheduleProductRows([], []), []);
});

test("multi-product projects repeat across rows but not within a row and obey product filters", () => {
  const products = [archive(null, 11), archive(null, 12)];
  const project = { id: 1, products: [...products, products[0]], requirementIds: [999] };
  const rows = buildScheduleProductRows([archive(1, 11)], [project, project]);
  assert.equal(rows.length, 2);
  assert.ok(rows.every((row) => row.projects.length === 1));
  assert.equal(rows.find((row) => row.key === "archive:product:12").requirements.length, 0);
  const filtered = buildScheduleProductRows([], [project], { includeProduct: (product) => product.productArchiveId === 12 });
  assert.deepEqual(filtered.map((row) => row.key), ["archive:product:12"]);
});

test("schedule switches native type controls and keeps independent data, errors and detail components", () => {
  const board = readFileSync(new URL("./ScheduleBoard.vue", import.meta.url), "utf8");
  assert.match(board, /<div class="pd-schedule-surface">\s*<header class="pd-schedule-page-head">\s*<h2>排期计划<\/h2>\s*<div class="pd-schedule-type-switch"[\s\S]*?<\/header>/);
  assert.match(board, /workItemType = ref\("hardware"\)/);
  for (const type of ["hardware", "software"]) {
    assert.match(board, new RegExp(`:aria-pressed="workItemType === '${type}'"[\\s\\S]*?data-ai-action="schedule.type.${type}"`));
  }
  assert.match(board, /fetch: \(\) => listScheduleProjects\(\)/);
  assert.match(board, /listSoftwareDefects : listRequirements\)\(\{ stage: workflow\.scheduledStage \}\)/);
  assert.match(board, /activeResource\.value\.error \|\| resourceStates\.projects\.error/);
  assert.match(board, /data-ai-action="schedule.requirements.retry"/);
  assert.match(board, /data-ai-action="schedule.projects.retry"/);
  assert.match(board, /:shared-state="detailState"/);
  assert.match(board, /selectedIdsByType = reactive\(\{ hardware: \[\], software: \[\] \}\)/);
  assert.match(board, /workflows\.softwareDefect[\s\S]*workflows\.requirement/);
  assert.match(board, /<RequirementsBoard[\s\S]*:detail-requirement-id="detailRequirementId"/);
  assert.match(board, /<SoftwareDefectsBoard[\s\S]*:detail-software-defect-id="detailSoftwareDefectId"/);
  assert.match(board, /editor\.requestLeave\?\.\(apply\)/);
});

test("schedule typed associations use existing APIs and retain the global selection count", () => {
  const board = readFileSync(new URL("./ScheduleBoard.vue", import.meta.url), "utf8");
  assert.match(board, /projectRequirementIds\(project\)\.length > 0/);
  assert.match(board, /project\.softwareDefectIds \|\| \[\][\s\S]*project\.requirementIds \|\| \[\]/);
  assert.match(board, /convertSoftwareDefect : convertRequirement/);
  assert.match(board, /getSoftwareDefect : getRequirement/);
  assert.match(board, /linkProjectSoftwareDefects : linkProjectRequirements/);
  assert.match(board, /class="pd-selected-count">已选 \{\{ activeSelection.length \}\} 条/);
});
