import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks, selectOrderStage } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  smokeOrders,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir = process.env.CONTRACT_STAGE_SCREENSHOT_DIR || "";
const viewport = { width: 1440, height: 900 };

const stages = [
  { id: "type", number: "1", title: "合同类型和签约单位" },
  { id: "basic", number: "2", title: "合同基础信息" },
  { id: "products", number: "3", title: "产品明细" },
  { id: "fees", number: "4", title: "订单辅助费用" },
  { id: "payment", number: "5", title: "付款方式" },
  { id: "delivery", number: "6", title: "发货信息" },
  { id: "clauses", number: "7", title: "格式条款与归档" },
];

const customerBusinessLabels = ["客户全称", "税号", "开户行", "账号", "地址", "电话"];
const fixedFeeNames = ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"];
const deliveryLabels = [
  "交货日期",
  "标准货期",
  "交货时间说明",
  "收货地址和收货人信息",
  "包装要求",
  "运输要求",
];

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const problems = [];

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });

  await page.getByRole("button", {
    name: `打开 ${smokeOrders.contractOrder.orderNo} 详情`,
    exact: true,
  }).click();

  const drawer = page.locator(".order-detail-drawer");
  await drawer.waitFor();
  await selectOrderStage(drawer, "合同");

  const panel = drawer.locator('[data-ai-component="contract-workflow"]');
  await panel.waitFor();

  assert.equal(
    await panel.locator(".contract-stage-card[data-ai-stage]").count(),
    stages.length,
    "the contract editor should use the same seven stage cards as order creation",
  );

  for (const expected of stages) {
    const stage = panel.locator(`[data-ai-stage="${expected.id}"]`);
    assert.equal(await stage.count(), 1, `contract stage ${expected.id} should be rendered exactly once`);
    assert.equal(
      (await stage.locator(".contract-stage-number").textContent())?.trim(),
      expected.number,
      `${expected.title} should expose stage number ${expected.number}`,
    );
    const header = stage.getByRole("button", { name: new RegExp(expected.title) }).first();
    assert.equal(await header.getAttribute("aria-expanded"), "true", `${expected.title} should be expanded by default`);
    assert.equal(await stage.locator(".contract-stage-body").isVisible(), true, `${expected.title} body should be visible by default`);
  }

  const typeStage = panel.locator('[data-ai-stage="type"]');
  assert.equal(await typeStage.getByLabel("合同编号", { exact: true }).count(), 0, "the first stage must not restore the removed contract number field");
  await assertCustomCombobox(typeStage, "合同类型");
  await assertCustomCombobox(typeStage, "签约单位");

  const basicStage = panel.locator('[data-ai-stage="basic"]');
  assert.equal(await basicStage.getByLabel("签订日期", { exact: true }).count(), 1, "the second stage should retain the signing date");
  const crmCustomerPicker = basicStage.locator('[data-ai-component="crm-customer-picker"]');
  await crmCustomerPicker.waitFor();
  assert.equal(await crmCustomerPicker.count(), 1, "the second stage should retain the CRM customer picker");
  assert.equal(
    await crmCustomerPicker.getByRole("combobox", { name: "客户名称（CRM）", exact: true }).count(),
    1,
    "the CRM customer picker should expose its customer search input",
  );
  assert.equal(await basicStage.getByLabel("项目名称", { exact: true }).count(), 1, "the second stage should retain the project name");
  const customerBusiness = basicStage.locator('[data-ai-component="crm-customer-business-info"]');
  assert.equal(await customerBusiness.count(), 1, "the second stage should follow the CRM customer with its business information");
  for (const label of customerBusinessLabels) {
    assert.equal(
      await customerBusiness.getByLabel(label, { exact: true }).count(),
      1,
      `the CRM business information should expose ${label}`,
    );
  }
  for (const removedLabel of ["合同名称/备注", "订单日期", "拟签日期", "业务员", "制单人", "订单类型", "联系人", "联系电话", "收货/项目地址", "质保期", "包装方式"]) {
    assert.equal(
      await basicStage.getByLabel(removedLabel, { exact: true }).count(),
      0,
      `the simplified second stage should not expose ${removedLabel}`,
    );
  }

  const productsStage = panel.locator('[data-ai-stage="products"]');
  const productTable = productsStage.getByRole("table", { name: "产品明细子表单", exact: true });
  assert.equal(await productTable.count(), 1, "the contract product editor should reuse the order product subform");
  assert.equal(await productTable.locator(".order-product-subform-row").count(), 1, "the existing order product should remain in the contract editor");
  for (const label of ["第 1 行产品名称", "第 1 行规格型号", "第 1 行单位", "第 1 行数量", "第 1 行销售单价", "第 1 行成本价", "第 1 行税率", "第 1 行产品需求说明", "第 1 行备注"]) {
    const control = productTable.getByLabel(label, { exact: true });
    assert.equal(await control.count(), 1, `the product subform should expose ${label}`);
    assert.equal(await control.isEditable(), true, `${label} should remain directly editable`);
  }
  for (const label of ["第 1 行自制外购", "第 1 行是否定制", "第 1 行合同产品类型"]) {
    await assertCustomCombobox(productTable, label);
  }
  const addProductButton = productsStage.getByRole("button", { name: "新增产品", exact: true });
  assert.equal(await addProductButton.count(), 1, "the product library entry should remain available");
  assert.equal(await productsStage.getByRole("button", { name: "临时外采", exact: true }).count(), 0, "the removed temporary-purchase shortcut must not return");

  const addProductHandle = await addProductButton.elementHandle();
  await addProductButton.click();
  const productDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await productDialog.waitFor();
  assert.equal(
    await page.locator('[data-ai-component="internal-product-catalog-dialog"]').count(),
    1,
    "contract selection should render the shared order product-library component",
  );
  const catalogTable = productDialog.getByRole("table", { name: "产品库", exact: true });
  assert.deepEqual(
    (await catalogTable.getByRole("columnheader").allTextContents()).slice(0, 9).map((value) => value.trim()),
    ["选择", "图片", "产品名称", "产品型号", "二级分类", "三级分类", "金蝶代码", "生命周期", "数量"],
    "the contract product library should expose the same columns as order creation",
  );
  const productDialogBox = await productDialog.boundingBox();
  assert.ok(productDialogBox?.width >= 1200 && productDialogBox.width <= 1241, "the shared desktop product library should keep its 1240px frame");
  if (screenshotDir) {
    await mkdir(screenshotDir, { recursive: true });
    await page.screenshot({ path: `${screenshotDir}/contract-product-library-1440x900.png` });
  }
  await productDialog.getByRole("button", { name: "关闭产品库", exact: true }).click();
  await productDialog.waitFor({ state: "detached" });
  await page.waitForFunction((element) => document.activeElement === element, addProductHandle);

  const feesStage = panel.locator('[data-ai-stage="fees"]');
  const feeTable = feesStage.getByRole("table", { name: "订单辅助费用", exact: true });
  assert.equal(await feeTable.count(), 1, "the fourth stage should reuse the fixed auxiliary-fee table");
  assert.equal(await feeTable.getByRole("row").count(), 6, "the fee table should contain one header and five fixed rows");
  for (const [index, name] of fixedFeeNames.entries()) {
    assert.equal(await feeTable.getByText(name, { exact: true }).count(), 1, `${name} should be rendered once as immutable text`);
    await assertCustomCombobox(feeTable, `第 ${index + 1} 行费用承担方`);
    assert.equal(
      await feeTable.getByRole("button", { name: `计算${name}预算`, exact: true }).count(),
      1,
      `${name} should keep its budget calculator beside the amount field`,
    );
  }
  assert.equal(await feesStage.getByRole("button", { name: /新增费用|删除费用/ }).count(), 0, "fixed fee rows should not expose add or delete actions");

  const paymentStage = panel.locator('[data-ai-stage="payment"]');
  const paymentTabs = paymentStage.getByRole("tablist", { name: "付款方案类型", exact: true });
  assert.deepEqual(
    (await paymentTabs.getByRole("tab").allTextContents()).map((value) => value.trim()),
    ["标准比例", "手工约定"],
    "the fifth stage should expose only the two current payment modes",
  );
  assert.equal(await paymentStage.getByText("设置预设", { exact: true }).count(), 0, "the removed preset payment mode must not return");
  assert.equal(await paymentStage.getByText("预设付款方式", { exact: true }).count(), 0, "the removed preset payment field must not return");

  const deliveryStage = panel.locator('[data-ai-stage="delivery"]');
  for (const label of deliveryLabels) {
    assert.equal(await deliveryStage.getByLabel(label, { exact: true }).count(), 1, `the sixth stage should expose ${label}`);
  }
  for (const removedLabel of ["收货地址", "物流方式", "收货人", "收货电话", "运费承担", "运输费用", "卸货要求", "上楼要求", "安装要求"]) {
    assert.equal(await deliveryStage.getByLabel(removedLabel, { exact: true }).count(), 0, `the sixth stage should not expose legacy field ${removedLabel}`);
  }

  const clausesStage = panel.locator('[data-ai-stage="clauses"]');
  for (const label of ["合同附件", "订单附件", "内部补充说明", "其他说明"]) {
    assert.equal(await clausesStage.getByLabel(label, { exact: true }).count(), 1, `the seventh stage should expose ${label}`);
  }
  assert.equal(await clausesStage.getByText("内部毛利", { exact: true }).count(), 0, "the removed internal gross-profit field must not return");

  for (const action of ["申请预订单先行执行", "保存草稿", "提交合同审批"]) {
    assert.equal(await panel.getByRole("button", { name: action, exact: true }).count(), 1, `${action} should remain available for a draft contract`);
  }

  const layout = await page.evaluate(() => {
    const drawerElement = document.querySelector(".order-detail-drawer");
    const bodyElement = document.querySelector(".detail-order-body");
    const drawerRect = drawerElement?.getBoundingClientRect();
    return {
      viewportWidth: window.innerWidth,
      documentScrollWidth: document.documentElement.scrollWidth,
      drawerLeft: drawerRect?.left ?? -1,
      drawerRight: drawerRect?.right ?? -1,
      bodyClientWidth: bodyElement?.clientWidth ?? 0,
      bodyScrollWidth: bodyElement?.scrollWidth ?? 0,
    };
  });
  assert.equal(layout.viewportWidth, viewport.width);
  assert.equal(layout.documentScrollWidth, viewport.width, "the contract drawer must not create document-level horizontal overflow");
  assert.ok(layout.drawerLeft >= 0 && layout.drawerRight <= viewport.width, "the contract drawer should stay inside the desktop viewport");
  assert.ok(layout.bodyClientWidth > 0 && layout.bodyScrollWidth <= layout.bodyClientWidth + 1, "the drawer body should not gain unintended horizontal overflow");

  if (screenshotDir) {
    await mkdir(screenshotDir, { recursive: true });
    await drawer.screenshot({ path: `${screenshotDir}/contract-stage-layout-1440x900.png` });
    for (const stageId of ["products", "fees", "payment", "delivery", "clauses"]) {
      const stage = panel.locator(`[data-ai-stage="${stageId}"]`);
      await stage.evaluate((element) => {
        const scroller = element.closest(".detail-scroll");
        if (!scroller) return;
        const stageRect = element.getBoundingClientRect();
        const scrollerRect = scroller.getBoundingClientRect();
        scroller.scrollTop += stageRect.top - scrollerRect.top - 8;
      });
      await page.waitForTimeout(50);
      await drawer.screenshot({ path: `${screenshotDir}/contract-stage-${stageId}-1440x900.png` });
    }
  }

  assert.deepEqual(problems, [], "the contract-stage flow should not emit browser errors or failed requests");
  console.log(JSON.stringify({
    ok: true,
    viewport,
    stages: stages.length,
    products: await productTable.locator(".order-product-subform-row").count(),
    fees: fixedFeeNames.length,
    actions: 3,
  }));
} finally {
  await browser.close();
}

async function assertCustomCombobox(scope, name) {
  const control = scope.getByRole("combobox", { name, exact: true });
  assert.equal(await control.count(), 1, `${name} should expose one accessible combobox`);
  assert.equal(
    await control.evaluate((element) => element.tagName),
    "INPUT",
    `${name} should reuse the scaffold custom selector instead of a native select`,
  );
}
