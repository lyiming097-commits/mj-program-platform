import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4300/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const stageIds = ["type", "basic", "products", "fees", "payment", "delivery", "clauses"];
const initiallyExpandedStageIds = new Set(stageIds);

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const results = [];
  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ]) {
    results.push(await inspectViewport(viewport));
  }
  console.log(JSON.stringify({ ok: true, results }));
} finally {
  await browser.close();
}

async function inspectViewport(viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const problems = [];
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "networkidle" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("button", { name: "新增", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  const scrollBody = dialog.locator(".create-order-drawer-body");
  await scrollBody.waitFor();
  assert.equal(await dialog.locator(".contract-stage-nav").count(), 0, "stage shortcut navigation should be removed");
  assert.equal(await dialog.locator("[data-contract-stage-nav]").count(), 0, "stage shortcut buttons should be removed");
  assert.equal(await dialog.locator("[data-ai-stage]").count(), stageIds.length, "all seven contract stages should remain");
  assert.equal(await dialog.locator(".contract-stage-header-copy small").count(), 0, "stage headers should not render descriptive hint text");
  assert.equal(await dialog.locator("#create-order-opportunity-binding-hint").count(), 0, "opportunity binding should not render helper text");
  assert.equal(await dialog.locator(".stage-inline-note").count(), 0, "stage bodies should not render inline description notes");
  assert.equal(await dialog.locator(".contract-workflow .form-hint").count(), 0, "contract workflow should not render static form hints");
  const sourceSection = dialog.locator("#create-order-source-panel");
  const typeStage = dialog.locator('[data-ai-stage="type"]');
  const typeHeader = typeStage.locator(".contract-stage-header");
  const typeBody = typeStage.locator(".contract-stage-body");
  const opportunityRow = typeBody.locator(":scope > .stage-opportunity-row");
  const opportunityBinding = typeBody.locator("[data-ai-field='order.bind-opportunity']");
  assert.equal(await sourceSection.locator(".stage-opportunity-row").count(), 0, "the order-source section must not contain opportunity binding controls");
  assert.equal(await sourceSection.getByRole("checkbox", { name: "是否绑定商机", exact: true }).count(), 0, "the order-source section should only expose source selection");
  assert.equal(await opportunityBinding.count(), 1, "the sales opportunity checkbox should live in the first-stage body");
  assert.equal(await typeBody.getByRole("checkbox", { name: "是否绑定商机", exact: true }).count(), 1, "the expanded first-stage checkbox should expose its visible accessible name");
  assert.equal(await opportunityRow.count(), 1, "the opportunity binding row should be a direct child of the first-stage body");
  assert.equal(await typeBody.evaluate((body) => {
    const bindingRow = body.querySelector(":scope > .stage-opportunity-row");
    const contractGrid = body.querySelector(":scope > .form-grid");
    return body.firstElementChild === bindingRow
      && Boolean(bindingRow?.compareDocumentPosition(contractGrid) & Node.DOCUMENT_POSITION_FOLLOWING);
  }), true, "opportunity binding should be the first body row and contract fields should follow it");
  assert.equal(await opportunityBinding.isChecked(), false, "opportunity binding should start disabled");
  assert.equal(await typeBody.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true }).count(), 0, "the opportunity picker should stay hidden while binding is disabled");
  const baseline = await page.evaluate(() => ({
    windowScrollY: window.scrollY,
    htmlOverflow: getComputedStyle(document.documentElement).overflow,
    bodyOverflow: getComputedStyle(document.body).overflow,
  }));

  await opportunityBinding.check();
  const opportunityPicker = typeBody.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true });
  await opportunityPicker.waitFor();
  const opportunityLayout = await typeBody.evaluate((body) => {
    const rect = (selector) => {
      const box = body.querySelector(selector)?.getBoundingClientRect();
      return box ? { top: box.top, right: box.right, bottom: box.bottom, left: box.left } : null;
    };
    const bodyBox = body.getBoundingClientRect();
    return {
      body: { top: bodyBox.top, right: bodyBox.right, bottom: bodyBox.bottom, left: bodyBox.left },
      binding: rect(".opportunity-binding-field"),
      picker: rect(".crm-opportunity-picker-field"),
      contractFields: rect(":scope > .form-grid"),
    };
  });
  assert.ok(opportunityLayout.body && opportunityLayout.binding && opportunityLayout.picker && opportunityLayout.contractFields, "the first-stage binding and contract rows should all be measurable");
  assert.ok(opportunityLayout.binding.left >= opportunityLayout.body.left - 1, "the binding switch should stay inside the first-stage body");
  assert.ok(opportunityLayout.binding.left < opportunityLayout.picker.left || viewport.width <= 640, "desktop layout should place the binding switch to the left of the opportunity picker");
  if (viewport.width <= 640) {
    assert.ok(opportunityLayout.binding.bottom <= opportunityLayout.picker.top + 1, "mobile layout should place the binding switch above the opportunity picker");
  } else {
    assert.ok(Math.abs(opportunityLayout.binding.top - opportunityLayout.picker.top) <= 1, "desktop layout should align the binding switch and opportunity picker on the same first row");
    assert.ok(opportunityLayout.binding.right <= opportunityLayout.picker.left + 1, "desktop layout should keep the binding switch left of the opportunity picker");
  }
  assert.ok(opportunityLayout.contractFields.top >= Math.max(opportunityLayout.binding.bottom, opportunityLayout.picker.bottom) - 1, "contract fields should render after the complete opportunity-binding row");

  await opportunityPicker.click();
  const opportunityOptions = page.locator("#crm-project-options");
  await opportunityOptions.waitFor();
  await typeHeader.click();
  assert.equal(await typeHeader.getAttribute("aria-expanded"), "false", "the first stage should collapse while binding is enabled");
  await opportunityOptions.waitFor({ state: "detached" });
  assert.equal(await opportunityBinding.isChecked(), true, "collapsing the first stage must preserve the binding choice");
  await typeHeader.click();
  assert.equal(await typeHeader.getAttribute("aria-expanded"), "true", "the first stage should reopen");
  assert.equal(await opportunityBinding.isChecked(), true, "reopening the first stage must preserve the binding choice");

  await typeHeader.click();
  await dialog.getByRole("button", { name: "创建订单", exact: true }).click();
  await page.waitForFunction(() => document.querySelector('[data-ai-stage="type"] .contract-stage-header')?.getAttribute("aria-expanded") === "true");
  await page.waitForFunction(() => document.activeElement?.matches('[data-ai-field="order.crm-opportunity"]'));
  assert.equal(await page.evaluate(() => window.scrollY), baseline.windowScrollY, "opportunity validation must not scroll the page");
  assert.equal(await opportunityBinding.isChecked(), true, "validation-driven stage expansion must preserve the binding choice");
  await typeBody.getByRole("button", { name: "收起商机列表", exact: true }).click();
  await opportunityOptions.waitFor({ state: "detached" });
  await opportunityBinding.uncheck();

  const initialMetrics = await scrollBody.evaluate((element) => ({
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
    overflowY: getComputedStyle(element).overflowY,
  }));
  assert.ok(initialMetrics.scrollHeight > initialMetrics.clientHeight, "drawer body should have an internal scroll range");
  assert.equal(initialMetrics.overflowY, "auto");
  assert.equal(baseline.htmlOverflow, "hidden");
  assert.equal(baseline.bodyOverflow, "hidden");

  await scrollBody.evaluate((element) => element.scrollTo({ top: element.scrollHeight, behavior: "auto" }));
  const scrollTopBeforeValidation = await scrollBody.evaluate((element) => element.scrollTop);
  await dialog.getByRole("button", { name: "创建订单", exact: true }).click();
  const crmCustomerInput = dialog.getByRole("combobox", { name: "客户名称（CRM）", exact: true });
  await page.waitForFunction(() => document.activeElement?.matches("[data-ai-field='crm-customer-search']"));
  const validationMetrics = await crmCustomerInput.evaluate((target) => {
    const body = target.closest(".create-order-drawer")?.querySelector(".create-order-drawer-body");
    const targetBox = target.getBoundingClientRect();
    const bodyBox = body.getBoundingClientRect();
    return {
      bodyTop: bodyBox.top,
      bodyBottom: bodyBox.bottom,
      targetTop: targetBox.top,
      targetBottom: targetBox.bottom,
      scrollTop: body.scrollTop,
    };
  });
  assert.ok(validationMetrics.scrollTop < scrollTopBeforeValidation, "validation should scroll the drawer back to the first invalid field");
  assert.ok(validationMetrics.targetTop >= validationMetrics.bodyTop - 1 && validationMetrics.targetBottom <= validationMetrics.bodyBottom + 1, "the focused validation target should be visible inside the drawer body");
  assert.equal(await page.evaluate(() => window.scrollY), baseline.windowScrollY, "validation should move only the drawer scroll position");

  const customerOptions = page.getByRole("listbox", { name: "客户名称 CRM 客户选项", exact: true });
  await customerOptions.waitFor();
  await crmCustomerInput.press("Escape");
  await customerOptions.waitFor({ state: "detached" });
  assert.equal(await page.getByRole("alertdialog", { name: "是否放弃新增订单", exact: true }).count(), 0, "the first Escape should close only the CRM customer picker");
  await crmCustomerInput.press("Escape");
  const discardDialog = page.getByRole("alertdialog", { name: "是否放弃新增订单", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  assert.equal(await crmCustomerInput.evaluate((element) => document.activeElement === element), true, "continuing should restore focus to the field that requested close");
  await customerOptions.waitFor();
  await crmCustomerInput.press("Escape");
  await customerOptions.waitFor({ state: "detached" });

  await scrollBody.evaluate((element) => element.scrollTo({ top: element.scrollHeight, behavior: "auto" }));
  const footerAtBottom = await dialog.locator(".create-order-drawer-footer").evaluate((element) => {
    const box = element.getBoundingClientRect();
    return { top: box.top, bottom: box.bottom, viewportHeight: window.innerHeight };
  });
  assert.ok(footerAtBottom.top >= -1 && footerAtBottom.bottom <= footerAtBottom.viewportHeight + 1, "footer must stay in viewport");
  assert.equal(await page.evaluate(() => window.scrollY), baseline.windowScrollY, "page scroll must not move when drawer body scrolls");

  for (const stageId of stageIds) {
    const stage = dialog.locator(`[data-ai-stage="${stageId}"]`);
    const header = stage.locator(".contract-stage-header");
    const initiallyExpanded = initiallyExpandedStageIds.has(stageId);
    assert.equal(await stage.count(), 1, `${stageId} stage should be present`);
    assert.equal(await header.getAttribute("aria-expanded"), String(initiallyExpanded), `${stageId} should keep its initial expanded state`);

    const controlledBodyId = await header.getAttribute("aria-controls");
    assert.ok(controlledBodyId, `${stageId} header should identify its form body`);
    assert.equal(await stage.locator(`#${controlledBodyId}`).count(), 1, `${stageId} form body should remain associated with its header`);

    await header.click();
    assert.equal(await header.getAttribute("aria-expanded"), String(!initiallyExpanded), `${stageId} header should toggle its form body`);
    await header.click();
    assert.equal(await header.getAttribute("aria-expanded"), String(initiallyExpanded), `${stageId} header should restore its initial state`);
    assert.equal(await page.evaluate(() => window.scrollY), baseline.windowScrollY, `${stageId} toggles must not scroll the page`);
    assert.equal(await dialog.evaluate((element) => element.contains(document.activeElement)), true, `${stageId} toggle should keep focus in the dialog`);
  }

  const clauses = dialog.locator('[data-ai-stage="clauses"]');
  const clausesHeader = clauses.locator(".contract-stage-header");
  if (await clausesHeader.getAttribute("aria-expanded") !== "true") await clausesHeader.click();
  assert.equal(await clausesHeader.getAttribute("aria-expanded"), "true");
  const clauseInput = clauses.locator("textarea").first();
  await clauseInput.click();
  await clauseInput.fill("滚动回归条款");
  assert.equal(await clauseInput.inputValue(), "滚动回归条款");
  assert.equal(await page.evaluate(() => window.scrollY), baseline.windowScrollY);
  const cancelButton = dialog.getByRole("button", { name: "取消", exact: true });
  await cancelButton.click();
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  assert.equal(await cancelButton.evaluate((element) => document.activeElement === element), true, "discard cancellation should restore focus to the drawer cancel button");
  await dialog.locator(".create-order-drawer-backdrop").evaluate((element) => element.click());
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
  assert.equal(await page.locator("[data-ai-action='orders.create']").evaluate((element) => document.activeElement === element), true, "closing the drawer should restore focus to the New Order button");
  const restored = await page.evaluate(() => ({
    htmlOverflow: document.documentElement.style.overflow,
    bodyOverflow: document.body.style.overflow,
    bodyPaddingRight: document.body.style.paddingRight,
  }));
  assert.equal(restored.htmlOverflow, "");
  assert.equal(restored.bodyOverflow, "");
  assert.equal(restored.bodyPaddingRight, "");
  assert.deepEqual(problems, []);
  await context.close();
  return { viewport, opportunityLayout, initialMetrics, footerAtBottom, validationMetrics, baseline };
}
