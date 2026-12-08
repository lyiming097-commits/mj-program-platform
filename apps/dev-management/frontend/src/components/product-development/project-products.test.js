import assert from "node:assert/strict";
import test from "node:test";
import { projectProductCard, projectProductCardStatus, projectProducts, projectProductSelections, projectMatchesRequirementScope, projectProductSearchValues } from "./project-products.js";
import { buildScheduleProductGroups } from "./schedule-product-groups.js";
import { projectCardSummary } from "./project-loading.js";

const archive = { productSource: "archive", productArchiveId: 11, product: "同名产品", productDomain: "硬件域" };
const custom = (treeId, id) => ({ productSource: "custom", customTreeId: treeId, customProductId: id, product: "同名产品",
  productIsActive: true, productPath: [{ id: 101, name: "软件域" }, { id, name: "同名产品" }] });

test("product collections are authoritative and legacy snapshots remain readable", () => {
  assert.deepEqual(projectProducts(archive), [archive]);
  assert.deepEqual(projectProducts({ ...archive, products: [] }), []);
  assert.equal(projectProducts({ products: [archive, archive, custom(1, 22), custom(2, 22)] }).length, 3);
  assert.deepEqual(projectProductSelections([archive, custom(1, 22)]), [
    { productSource: "archive", productArchiveId: 11 }, { productSource: "custom", customProductId: 22 },
  ]);
});

test("software scope matches any active product while history stays readable", () => {
  const scope = { productSource: "custom", customTreeId: 1, customScopeNodeId: 101, productScopeLevel: "customDomain" };
  const project = { ...archive, products: [archive, custom(1, 22), custom(2, 33)] };
  assert.equal(projectMatchesRequirementScope(scope, project, { requireActive: true }), true);
  project.products[1].productIsActive = false;
  assert.equal(projectMatchesRequirementScope(scope, project), true);
  assert.equal(projectMatchesRequirementScope(scope, project, { requireActive: true }), false);
  assert.ok(projectProductSearchValues(project).includes("软件域"));
});

test("conversion can explicitly accept unassigned projects without relaxing assigned product scopes", () => {
  const scope = { productSource: "custom", customTreeId: 1, customScopeNodeId: 101, productScopeLevel: "customDomain" };
  const conversion = { requireActive: true, allowUnassigned: true };
  assert.equal(projectMatchesRequirementScope(scope, { products: [] }), false);
  assert.equal(projectMatchesRequirementScope(scope, { ...archive, products: [] }, conversion), true);
  assert.equal(projectMatchesRequirementScope(scope, {}, conversion), true);
  assert.equal(projectMatchesRequirementScope(scope, { products: [archive] }, conversion), false);
  assert.equal(projectMatchesRequirementScope(scope, { products: [custom(2, 22)] }, conversion), false);
  assert.equal(projectMatchesRequirementScope(scope, { products: [{ ...custom(1, 22), productIsActive: false }] }, conversion), false);
  assert.equal(projectMatchesRequirementScope(scope, { products: [custom(1, 22)] }, conversion), true);
});

test("schedule projects appear once in each product group without duplicating the input list", () => {
  const project = { id: 4, ...archive, products: [archive, custom(1, 22), custom(2, 22), archive] };
  const groups = buildScheduleProductGroups([project, project], { kind: "project" });
  assert.deepEqual(groups.map((group) => group.key).sort(), ["archive:product:11", "custom:tree:1:product:22", "custom:tree:2:product:22"]);
  assert.ok(groups.every((group) => group.items.length === 1 && group.items[0] === project));
  assert.equal(new Set(groups.flatMap((group) => group.items.map((item) => item.id))).size, 1);
  assert.equal(buildScheduleProductGroups([{ id: 9, products: [] }], { kind: "project" })[0].key, "unassigned");
  const filtered = buildScheduleProductGroups([project], { kind: "project", includeProduct: (product) => product.productSource === "archive" });
  assert.equal(filtered.length, 1);
  assert.strictEqual(filtered[0].items[0], project);
  assert.equal(project.products.length, 4);
});

test("card summaries retain all products and separate collection mutations from detail records", () => {
  const project = { id: 1, products: [archive, custom(1, 22)], stages: [], access: {}, requirementIds: [], softwareDefectIds: [] };
  const summary = projectCardSummary(project);
  assert.deepEqual(summary.products, project.products);
  summary.products.pop();
  summary.products[0].product = "草稿";
  assert.equal(project.products.length, 2);
  assert.equal(project.products[0].product, "同名产品");
});

test("associated product cards enrich archive snapshots without changing the association", () => {
  const association = { ...archive, productKingdeeCode: "SNAPSHOT-11" };
  const saved = structuredClone(association);
  const card = projectProductCard(association, [{ productArchiveId: 11, name: "完整产品名", abbr: "简称",
    model: "MODEL-11", kingdeeCode: "CURRENT-11", hasCoverImage: true, isActive: true }], true);
  assert.equal(card.name, "完整产品名");
  assert.equal(card.abbr, "简称");
  assert.equal(card.model, "MODEL-11");
  assert.equal(card.hasCoverImage, true);
  assert.equal(projectProductCardStatus(card), "有效");
  assert.deepEqual(association, saved);
});

test("catalog latency or failure retains snapshots without declaring them historical", () => {
  const association = { ...archive, productKingdeeCode: "SNAPSHOT-11" };
  const pending = projectProductCard(association, [], false);
  assert.equal(pending.name, association.product);
  assert.equal(pending.kingdeeCode, "SNAPSHOT-11");
  assert.equal(pending.isHistorical, false);
  assert.equal(projectProductCardStatus(pending), "未确认");
  const historical = projectProductCard(association, [], true);
  assert.equal(historical.isHistorical, true);
  assert.equal(projectProductCardStatus(historical), "历史");
  const inactive = projectProductCard({ ...association, productIsActive: false }, [], false);
  assert.equal(projectProductCardStatus(inactive), "已停用");
  const legacy = projectProductCard({ product: "旧名称", productKingdeeCode: "OLD" });
  assert.equal(legacy.name, "旧名称");
  assert.equal(projectProductCardStatus(legacy), "历史");
});

test("custom cards use supplied summaries across trees and preserve inactive products", () => {
  for (const treeId of [1, 2]) {
    const association = { ...custom(treeId, 22), productIsActive: false,
      customProduct: { name: "完整自定义名称", abbreviation: "自定义简称", model: "CUSTOM-22", internalCode: "C-22",
        effectiveActive: false, hasCover: true, coverThumbnailUrl: "/api/custom-cover/22" } };
    const card = projectProductCard(association);
    assert.equal(card.customTreeId, treeId);
    assert.equal(card.customProductId, 22);
    assert.equal(card.abbr, "自定义简称");
    assert.equal(card.model, "CUSTOM-22");
    assert.equal(card.kingdeeCode, "C-22");
    assert.equal(card.hasCoverImage, true);
    assert.equal(card.coverThumbnailUrl, "/api/custom-cover/22");
    assert.equal(projectProductCardStatus(card), "已停用");
  }
});
