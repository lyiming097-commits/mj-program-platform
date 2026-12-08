import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  SMOKE_PRODUCT,
  installProductionOrderMocks,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4300/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir = process.env.CREATE_ORDER_DROPDOWN_SCREENSHOT_DIR || "";
const viewports = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "mobile", width: 390, height: 844 },
];
const fixedFeeNames = ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"];
const feeOwnerDropdowns = fixedFeeNames.map((_name, index) => `第 ${index + 1} 行费用承担方`);

const salesDropdowns = [
  "合同类型",
  "签约单位",
  "第 1 行合同产品类型",
  ...feeOwnerDropdowns,
];
const productChoiceDropdowns = ["第 1 行自制外购", "第 1 行是否定制"];
const internalDropdowns = ["内部订单属性", "申请人"];

if (screenshotDir) await mkdir(screenshotDir, { recursive: true });

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const results = [];
  for (const viewport of viewports) results.push(await inspectViewport(viewport));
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
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "networkidle" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const crmCompanyEntitiesResponse = page.waitForResponse((response) => {
    const request = response.request();
    const url = new URL(response.url());
    return request.method() === "GET"
      && url.pathname.replace(/\/+$/, "") === "/api/production-order-new/crm-company-entities";
  }, { timeout: 5000 }).catch(() => null);
  await page.getByRole("button", { name: "新增", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  const drawer = dialog.locator(".create-order-drawer");
  const scrollBody = dialog.locator(".create-order-drawer-body");
  await dialog.waitFor();
  assert.equal(await page.getByRole("listbox").count(), 0, "opening the drawer should not automatically open a dropdown");

  const bindOpportunity = dialog.getByRole("checkbox", { name: "是否绑定商机", exact: true });
  assert.equal(await bindOpportunity.isChecked(), false, "a new sales order should start with opportunity binding disabled");
  const crmCompanyResponse = await crmCompanyEntitiesResponse;
  assert.ok(crmCompanyResponse, "an unbound sales order should load signing units from GET crm-company-entities");
  assert.equal(crmCompanyResponse.ok(), true, "the CRM company-entity response should succeed");
  assert.equal(
    telemetry.requests.filter(({ method, path }) => method === "GET" && path === "/api/production-order-new/crm-company-entities").length,
    1,
    "opening an unbound sales order should request CRM company entities exactly once",
  );
  const signingUnit = await customCombobox(dialog, "签约单位");
  assert.equal(await signingUnit.isDisabled(), false, "the CRM signing-unit selector should remain enabled when opportunity binding is disabled");
  assert.equal(
    await controlValue(signingUnit),
    smokeData.crmCompanyEntityB.companyName,
    "the first CRM company entity should be the default unbound signing unit",
  );
  const signingUnitPopup = await openDropdown(page, signingUnit);
  const signingUnitOptions = (await signingUnitPopup.getByRole("option").allTextContents()).map((value) => value.trim());
  assert.deepEqual(
    signingUnitOptions,
    [smokeData.crmCompanyEntityB.companyName, smokeData.crmCompanyEntityA.companyName],
    "the unbound signing-unit selector should expose CRM company entities instead of business-setting labels",
  );
  await signingUnitPopup.getByRole("option", { name: smokeData.crmCompanyEntityA.companyName, exact: true }).click();
  await signingUnitPopup.waitFor({ state: "detached" });
  assert.equal(
    await controlValue(signingUnit),
    smokeData.crmCompanyEntityA.companyName,
    "choosing a non-default CRM company entity should write its company name back to the unbound order",
  );
  if (screenshotDir) {
    await page.screenshot({ path: `${screenshotDir}/create-order-unbound-signing-unit-${viewport.name}.png` });
  }

  const salesRows = dialog.locator("[data-ai-row^='external-product-']");
  assert.equal(await salesRows.count(), 0, "a new sales order should start without a synthetic product row");
  await dialog.getByRole("button", { name: "新增产品", exact: true }).click();
  const productLibrary = page.getByRole("dialog", { name: "选择产品", exact: true });
  await productLibrary.waitFor();
  assert.equal(await salesRows.count(), 0, "opening the product library must not append a blank product row");
  await productLibrary.getByRole("checkbox", { name: `选择${SMOKE_PRODUCT.label}`, exact: true }).check();
  await productLibrary.getByRole("button", { name: "加入（1）", exact: true }).click();
  await productLibrary.waitFor({ state: "detached" });
  assert.equal(await salesRows.count(), 1, "one selected catalog product should create exactly one sales row");

  await assertNoNativeSelects(dialog, "sales order defaults");
  await assertComboboxes(dialog, salesDropdowns);
  for (const label of productChoiceDropdowns) await assertCustomDropdown(dialog, label);
  await assertFixedFeeTable(dialog);
  if (screenshotDir) {
    const feeStage = dialog.locator('[data-ai-stage="fees"]');
    await feeStage.scrollIntoViewIfNeeded();
    await feeStage.screenshot({ path: `${screenshotDir}/create-order-fees-${viewport.name}.png` });
  }

  const paymentTabs = dialog.getByRole("tablist", { name: "付款方案类型", exact: true });
  assert.deepEqual(
    (await paymentTabs.getByRole("tab").allTextContents()).map((value) => value.trim()),
    ["标准比例", "手工约定"],
    "payment mode should expose only standard-ratio and manual-agreement tabs",
  );
  const standardPaymentTab = paymentTabs.getByRole("tab", { name: "标准比例", exact: true });
  const manualPaymentTab = paymentTabs.getByRole("tab", { name: "手工约定", exact: true });
  assert.equal(await standardPaymentTab.getAttribute("aria-selected"), "true", "standard ratio should be selected by default");
  assert.equal(await manualPaymentTab.getAttribute("aria-selected"), "false", "manual agreement should be inactive by default");
  assert.equal(await paymentTabs.getByRole("tab", { name: "设置预设", exact: true }).count(), 0, "the removed preset tab must not appear");
  assert.equal(await dialog.getByRole("combobox", { name: "付款方式预设", exact: true }).count(), 0, "the removed preset control must not appear");

  await standardPaymentTab.focus();
  await standardPaymentTab.press("ArrowRight");
  assert.equal(await manualPaymentTab.getAttribute("aria-selected"), "true", "ArrowRight should select manual agreement");
  assert.equal(await manualPaymentTab.evaluate((element) => document.activeElement === element), true, "keyboard switching should move focus to manual agreement");
  await manualPaymentTab.press("ArrowLeft");
  assert.equal(await standardPaymentTab.getAttribute("aria-selected"), "true", "ArrowLeft should return to standard ratio");
  assert.equal(await standardPaymentTab.evaluate((element) => document.activeElement === element), true, "keyboard switching should restore focus to standard ratio");
  if (screenshotDir) {
    const paymentStage = dialog.locator('[data-ai-stage="payment"]');
    await paymentStage.scrollIntoViewIfNeeded();
    await paymentStage.screenshot({ path: `${screenshotDir}/create-order-payment-${viewport.name}.png` });
  }

  await dialog.getByRole("button", { name: "导出草稿", exact: true }).click();
  const exportDialog = page.getByRole("dialog", { name: "合同草稿导出", exact: true });
  await exportDialog.waitFor();
  await assertNoNativeSelects(exportDialog, "contract export dialog");
  const exportFormat = await customCombobox(exportDialog, "合同导出格式");
  const exportPopup = await openDropdown(page, exportFormat);
  await exportFormat.press("ArrowDown");
  await exportFormat.press("Enter");
  await exportPopup.waitFor({ state: "detached" });
  assert.match(await controlValue(exportFormat), /Word \/ WPS/, "the export format should support keyboard selection");
  await exportDialog.getByRole("button", { name: "取消", exact: true }).click();
  await exportDialog.waitFor({ state: "detached" });
  assert.equal(await dialog.count(), 1, "closing contract export should return to the create-order drawer");

  const outsideControl = await customCombobox(dialog, "合同类型");
  const outsidePopup = await openDropdown(page, outsideControl);
  await dialog.locator(".create-order-drawer-kicker").click();
  await outsidePopup.waitFor({ state: "detached" });
  assert.equal(await dialog.count(), 1, "clicking outside a dropdown should not close the order drawer");

  const positionedControl = await customCombobox(dialog, "第 1 行费用承担方");
  await positionedControl.scrollIntoViewIfNeeded();
  const positionedPopup = await openDropdown(page, positionedControl);
  const beforeScroll = await overlayMetrics(positionedControl, positionedPopup, viewport);
  assertOverlayAttached(beforeScroll, "before drawer scrolling");
  const scrollChange = await scrollBody.evaluate((element) => {
    const before = element.scrollTop;
    const forward = Math.min(element.scrollHeight - element.clientHeight, before + 72);
    const target = Math.abs(forward - before) >= 24 ? forward : Math.max(0, before - 72);
    element.scrollTop = target;
    return { before, target };
  });
  assert.ok(Math.abs(scrollChange.target - scrollChange.before) >= 24, "the drawer should have enough scroll range to exercise dropdown repositioning");
  await page.waitForTimeout(100);
  const afterScroll = await overlayMetrics(positionedControl, positionedPopup, viewport);
  assertOverlayAttached(afterScroll, "after drawer scrolling");
  assert.ok(Math.abs(afterScroll.anchor.y - beforeScroll.anchor.y) >= 20, "the dropdown anchor should move when the drawer scrolls");
  assert.ok(Math.abs(afterScroll.popup.y - beforeScroll.popup.y) >= 20, "the teleported dropdown should follow its anchor while the drawer scrolls");
  assert.ok(Math.abs(
    (afterScroll.popup.y - beforeScroll.popup.y) - (afterScroll.anchor.y - beforeScroll.anchor.y),
  ) <= 3, "the dropdown and its anchor should move by the same amount");

  if (screenshotDir) {
    await page.screenshot({ path: `${screenshotDir}/create-order-dropdowns-${viewport.name}.png` });
  }
  await positionedControl.press("Escape");
  await positionedPopup.waitFor({ state: "detached" });

  await bindOpportunity.check();
  const opportunity = dialog.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true });
  await opportunity.click();
  await page.getByRole("option", { name: new RegExp(escapeRegex(smokeData.crmProject.name)) }).first().click();
  await dialog.locator(".order-product-subform-row").first().waitFor();
  await assertComboboxes(dialog, salesDropdowns);
  assert.equal(
    await dialog.getByRole("combobox", { name: "关联 CRM 合同", exact: true }).count(),
    0,
    "CRM opportunity binding must not restore the removed CRM-contract control",
  );
  await assertFixedFeeTable(dialog);
  assert.equal(await paymentTabs.getByRole("tab", { name: "设置预设", exact: true }).count(), 0, "CRM binding must not restore the removed preset tab");
  assert.equal(await dialog.getByRole("combobox", { name: "付款方式预设", exact: true }).count(), 0, "CRM binding must not restore the removed preset control");
  for (const label of productChoiceDropdowns) await assertCustomDropdown(dialog, label);
  await assertNoNativeSelects(dialog, "CRM-bound sales order");

  await dialog.getByRole("tab", { name: "内部需求", exact: true }).click();
  await assertComboboxes(dialog, internalDropdowns);
  for (const label of internalDropdowns) {
    const control = await customCombobox(dialog, label);
    assert.equal(await control.isDisabled(), false, `${label} should be enabled after internal resources load`);
  }
  const applicantControl = await customCombobox(dialog, "申请人");
  assert.equal(
    await controlValue(applicantControl),
    "自动化验收用户 · 业务部",
    "the internal-demand applicant should default to the current acting user",
  );
  assert.equal(
    await dialog.getByText("人员目录暂不可用，可先填写姓名", { exact: true }).count(),
    0,
    "the obsolete directory fallback description should not be rendered",
  );
  if (screenshotDir) {
    await page.screenshot({ path: `${screenshotDir}/create-order-internal-applicant-${viewport.name}.png` });
  }
  const applicantPopup = await openDropdown(page, applicantControl);
  await applicantPopup.getByRole("option", { name: "另一位验收用户 · 生产部", exact: true }).click();
  await applicantPopup.waitFor({ state: "detached" });
  assert.equal(
    await controlValue(applicantControl),
    "另一位验收用户 · 生产部",
    "choosing another applicant should replace the default without being overwritten",
  );
  await assertNoNativeSelects(dialog, "internal demand");

  const drawerMetrics = await drawer.evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
    left: element.getBoundingClientRect().left,
    right: element.getBoundingClientRect().right,
  }));
  assert.ok(drawerMetrics.scrollWidth <= drawerMetrics.clientWidth + 1, "custom dropdown controls must not create drawer-level horizontal overflow");
  assert.ok(drawerMetrics.left >= -1 && drawerMetrics.right <= viewport.width + 1, "the order drawer should stay within the viewport");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1), true, "dropdowns must not create page-level horizontal overflow");

  const escapeControl = await customCombobox(dialog, "内部订单属性");
  const valueBeforeEscape = await controlValue(escapeControl);
  const escapePopup = await openDropdown(page, escapeControl);
  await escapeControl.press("ArrowDown");
  await escapeControl.press("Escape");
  await escapePopup.waitFor({ state: "detached" });
  assert.equal(await dialog.count(), 1, "the first Escape should close only the open dropdown");
  assert.equal(await controlValue(escapeControl), valueBeforeEscape, "Escape should not commit the highlighted option");
  assert.equal(await escapeControl.evaluate((element) => document.activeElement === element), true, "Escape should restore focus to the dropdown trigger");
  await escapeControl.press("Escape");
  const discardDialog = page.getByRole("alertdialog", { name: "是否放弃新增订单", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  assert.equal(await dialog.count(), 1, "rejecting the discard confirmation should keep the order drawer open");
  assert.equal(await controlValue(applicantControl), "另一位验收用户 · 生产部", "rejecting the discard confirmation should preserve the selected applicant");
  await dialog.getByRole("button", { name: "关闭", exact: true }).click();
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await dialog.waitFor({ state: "detached" });

  assert.deepEqual(problems, []);
  await context.close();
  return {
    viewport,
    unboundCrmSigningUnit: smokeData.crmCompanyEntityA.companyName,
    salesDropdownCount: salesDropdowns.length + productChoiceDropdowns.length,
    boundSalesDropdownCount: salesDropdowns.length + productChoiceDropdowns.length,
    internalDropdownCount: internalDropdowns.length,
    beforeScroll,
    afterScroll,
  };
}

async function assertNoNativeSelects(dialog, state) {
  assert.equal(await dialog.locator("select").count(), 0, `${state} must not render browser-native select elements`);
}

async function assertComboboxes(dialog, labels) {
  for (const label of labels) {
    const control = await customCombobox(dialog, label);
    assert.equal(await control.getAttribute("role"), "combobox", `${label} should expose combobox semantics`);
    assert.equal(await control.getAttribute("aria-haspopup"), "listbox", `${label} should identify its listbox popup`);
    assert.ok(await control.getAttribute("aria-controls"), `${label} should identify its popup with aria-controls`);
    const box = await control.boundingBox();
    assert.ok(box && box.width >= 80 && box.height >= 30, `${label} should render as a stable visible control`);
  }
}

async function assertFixedFeeTable(dialog) {
  const table = dialog.getByRole("table", { name: "订单辅助费用", exact: true });
  assert.deepEqual(
    (await table.getByRole("columnheader").allTextContents()).map((text) => text.trim()),
    ["费用项目", "承担方", "预算金额", "计算说明和备注"],
    "the auxiliary-fee table should expose the requested four columns",
  );
  const rows = table.getByRole("row");
  assert.equal(await rows.count(), fixedFeeNames.length + 1, "the auxiliary-fee table should contain one header and five fixed rows");
  for (const [index, feeName] of fixedFeeNames.entries()) {
    const rowNumber = index + 1;
    const cells = rows.nth(rowNumber).getByRole("cell");
    assert.equal(await cells.count(), 4, `${feeName} should use the four-column fee layout`);
    assert.equal((await cells.nth(0).textContent())?.trim(), feeName, `${feeName} should keep its fixed row position`);
    assert.equal(await cells.nth(0).locator("input, textarea, [contenteditable='true']").count(), 0, `${feeName} should be read-only text`);
    assert.equal(await cells.nth(1).getByRole("combobox", { name: `第 ${rowNumber} 行费用承担方`, exact: true }).count(), 1);
    const budgetCell = cells.nth(2);
    assert.equal(await budgetCell.getByRole("spinbutton", { name: `第 ${rowNumber} 行费用预算金额`, exact: true }).count(), 1);
    assert.equal(await budgetCell.getByRole("button", { name: `计算${feeName}预算`, exact: true }).count(), 1, `${feeName} calculator should sit inside its budget cell`);
    assert.equal(await cells.nth(3).getByRole("textbox", { name: `第 ${rowNumber} 行费用计算说明和备注`, exact: true }).count(), 1);
  }
  assert.equal(await dialog.getByRole("button", { name: "新增费用", exact: true }).count(), 0, "the fixed fee table must not expose an add action");
  assert.equal(await table.getByRole("button", { name: /删除.*费用/ }).count(), 0, "the fixed fee rows must not expose delete actions");
}

async function assertCustomDropdown(dialog, label) {
  const control = dialog.locator(`[aria-label=${JSON.stringify(label)}][aria-controls]`);
  await control.waitFor();
  assert.equal(await control.count(), 1, `${label} should have one named custom dropdown trigger`);
  assert.notEqual(await control.evaluate((element) => element.tagName), "SELECT", `${label} must not use a native select`);
  assert.ok(["false", "true"].includes(await control.getAttribute("aria-expanded")), `${label} should expose its expanded state`);
  assert.ok(await control.getAttribute("aria-controls"), `${label} should identify its custom popup`);
  return control;
}

async function customCombobox(dialog, label) {
  const control = dialog.getByRole("combobox", { name: label, exact: true });
  await control.waitFor();
  assert.equal(await control.count(), 1, `${label} should have one named combobox`);
  assert.notEqual(await control.evaluate((element) => element.tagName), "SELECT", `${label} must not use a native select`);
  return control;
}

async function openDropdown(page, control) {
  const popupId = await control.getAttribute("aria-controls");
  assert.ok(popupId, "a custom dropdown trigger should identify its popup");
  const popup = page.locator(`[id=${JSON.stringify(popupId)}]`);
  await control.focus();
  if (await control.getAttribute("aria-expanded") !== "true") await control.press("ArrowDown");
  await popup.waitFor();
  assert.equal(await control.getAttribute("aria-expanded"), "true");
  assert.equal(await popup.getAttribute("role"), "listbox");
  return popup;
}

async function controlValue(control) {
  return control.evaluate((element) => (
    "value" in element ? String(element.value || "") : String(element.textContent || "").trim()
  ));
}

async function overlayMetrics(control, popup, viewport) {
  const [anchor, popupBox] = await Promise.all([control.boundingBox(), popup.boundingBox()]);
  assert.ok(anchor && popupBox, "an open dropdown and its anchor should both have layout boxes");
  const topmost = await popup.evaluate((element) => {
    const box = element.getBoundingClientRect();
    const target = document.elementFromPoint(
      box.left + Math.min(box.width / 2, Math.max(1, box.width - 2)),
      box.top + Math.min(12, Math.max(1, box.height - 2)),
    );
    return target === element || element.contains(target);
  });
  const gap = popupBox.y >= anchor.y + anchor.height
    ? popupBox.y - (anchor.y + anchor.height)
    : anchor.y - (popupBox.y + popupBox.height);
  return {
    anchor,
    popup: popupBox,
    gap,
    topmost,
    withinViewport: popupBox.x >= 7
      && popupBox.y >= 7
      && popupBox.x + popupBox.width <= viewport.width - 7
      && popupBox.y + popupBox.height <= viewport.height - 7,
  };
}

function assertOverlayAttached(metrics, state) {
  assert.ok(metrics.gap >= 0 && metrics.gap <= 8, `the dropdown should stay attached to its trigger ${state}`);
  assert.equal(metrics.withinViewport, true, `the dropdown should stay inside the viewport ${state}`);
  assert.equal(metrics.topmost, true, `the dropdown should render above the order drawer ${state}`);
  assert.ok(metrics.popup.width >= Math.min(80, metrics.anchor.width), `the dropdown should retain a usable width ${state}`);
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
