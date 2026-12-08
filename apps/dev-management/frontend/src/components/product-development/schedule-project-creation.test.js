import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { buildScheduleProductGroups } from "./schedule-product-groups.js";
import { scheduleProjectCreationContext } from "./schedule-project-creation.js";

const archive = (id, productArchiveId = 501) => ({ id, productArchiveId, productSource: "archive", productScopeLevel: "product", product: "产品旧名", productDomain: "硬件", productCategoryA: "设备", productCategoryB: "控制器" });
const catalog = [501, 502].map((productArchiveId) => ({ productArchiveId, name: "完整产品名称", abbr: "简称", isActive: true, kingdeeCode: `P-${productArchiveId}` }));
const groups = (items, catalogLoaded = true) => buildScheduleProductGroups(items, { catalogProducts: catalog, catalogLoaded });

test("creation captures this product's selection and full name, independently of names and selection order", () => {
  const records = [archive(1), archive(2), archive(3, 502)];
  const before = structuredClone(records);
  const [group] = groups(records);
  const context = scheduleProjectCreationContext(group, ["3", "2", "1"]);
  assert.deepEqual(context.requirements, [{ id: 1 }, { id: 2 }]);
  assert.equal(context.initialProjectName, "完整产品名称-硬件修复");
  assert.equal(context.initialProjectType, "硬件优化修复");
  assert.equal(context.initialProduct.products[0].productArchiveId, 501);
  assert.equal(context.initialProduct.products[0].product, "完整产品名称");
  assert.equal(context.initialProduct.products[0].productKingdeeCode, "P-501");
  assert.equal(context.disabledReason, "");
  records[0].id = 999;
  assert.equal(context.requirements[0].id, before[0].id);
});

test("custom software products preserve tree and product IDs and do not copy requirement fields", () => {
  const record = { id: 1, productSource: "custom", productScopeLevel: "customProduct", customTreeId: 7, customScopeNodeId: 12,
    product: "控制器", productPath: [{ id: 10, name: "设备" }, { id: 12, name: "控制器" }], customProduct: { name: "控制器", isActive: true },
    due: "2027-01-01", name: "需求名称", status: "排期中" };
  const group = groups([record])[0];
  const context = scheduleProjectCreationContext(group, [1], "software");
  assert.equal(context.initialProjectName, "控制器-软件修复");
  assert.equal(context.initialProjectType, "软件优化修复");
  const product = context.initialProduct.products[0];
  assert.equal(product.customTreeId, 7);
  assert.equal(product.customProductId, 12);
  assert.equal(product.productArchiveId, null);
  assert.deepEqual(product.productPath, record.productPath);
  assert.ok(!("due" in product) && !("status" in product) && !("name" in product));
  assert.notEqual(product.productPath, record.productPath);
});

test("only selected visible product groups can create, not directories or unassigned scopes", () => {
  const group = groups([archive(1), archive(2)])[0];
  assert.equal(scheduleProjectCreationContext(group, []), null);
  assert.equal(scheduleProjectCreationContext(group, [3]), null);
  assert.deepEqual(scheduleProjectCreationContext({ ...group, items: [archive(2)] }, [1, 2]).requirements, [{ id: 2 }]);
  assert.equal(scheduleProjectCreationContext({ ...group, type: "directory" }, [1]), null);
  assert.equal(scheduleProjectCreationContext({ ...group, type: "unassigned", product: null }, [1]), null);
});

test("historical and inactive products explain their disabled state without treating an offline catalog as deletion", () => {
  const group = groups([archive(1)])[0];
  assert.match(scheduleProjectCreationContext({ ...group, product: { ...group.product, isActive: false } }, [1]).disabledReason, /已停用/);
  assert.match(scheduleProjectCreationContext({ ...group, product: { ...group.product, isHistorical: true } }, [1]).disabledReason, /已失效/);
  const pending = buildScheduleProductGroups([archive(1)], { catalogProducts: [], catalogLoaded: false })[0];
  assert.equal(scheduleProjectCreationContext(pending, [1]).disabledReason, "");
  const historical = groups([{ ...archive(1), productArchiveId: null }])[0];
  assert.match(scheduleProjectCreationContext(historical, [1]).disabledReason, /已失效/);
});

test("the creation snapshot stays independent of frozen source data and later selection changes", () => {
  const records = Object.freeze([Object.freeze(archive(1)), Object.freeze(archive(2))]);
  const selected = [1, 2];
  const context = scheduleProjectCreationContext(groups(records)[0], selected);
  selected.splice(0);
  assert.deepEqual(context.requirements, [{ id: 1 }, { id: 2 }]);
  assert.deepEqual(records.map((item) => item.id), [1, 2]);
});

test("the static product card retains creation controls and the dialog snapshot contract", () => {
  const shell = readFileSync(new URL("./ScheduleProductGroup.vue", import.meta.url), "utf8");
  const board = readFileSync(new URL("./ScheduleBoard.vue", import.meta.url), "utf8");
  const dialog = readFileSync(new URL("./ProjectCreateDialog.vue", import.meta.url), "utf8");
  assert.match(shell, /<div class="pd-schedule-product-card"[\s\S]*?<div class="pd-schedule-product-summary"[\s\S]*?<\/div>\s*<div v-if="actionsVisible"[^>]*><slot name="actions"\s*\/><\/div>/);
  assert.doesNotMatch(shell, /aria-expanded|schedule.product.toggle/);
  assert.match(board, /:actions-visible="canManageProjects/);
  assert.match(board, /projectCreationContext\.value = null;\s*newProjectOpen\.value = true;/);
  assert.match(board, /attachRequirementsToProject\(project, context\.requirements, context\.type\)/);
  assert.match(dialog, /initialProjectName: \{ type: String, default: "" \}/);
  assert.match(dialog, /name: props\.initialProjectName \|\| props\.initialProduct\?\.name \|\| ""/);
  assert.match(dialog, /hasPendingChanges: \(\) => saving\.value \|\| projectDraftDirty\.value/);
});
