import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4300/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const viewport = {
  width: Number(process.env.PRODUCT_LIBRARY_VIEWPORT_WIDTH || 390),
  height: Number(process.env.PRODUCT_LIBRARY_VIEWPORT_HEIGHT || 844),
};
const screenshotDir = process.env.PRODUCT_LIBRARY_SCREENSHOT_DIR || "";
const catalogPageSize = 12;

const selectedProducts = [
  catalogProduct({
    id: 101,
    kingdeeCode: "KD-INTERNAL-101",
    label: "智慧黑板",
    abbr: "黑板",
    model: "MJ-HB-86",
    categoryA: "显示设备",
    categoryB: "智慧黑板",
    unit: "台",
    unitPrice: "2880.00",
  }),
  catalogProduct({
    id: 102,
    kingdeeCode: "KD-INTERNAL-102",
    label: "智慧讲台",
    abbr: "讲台",
    model: "MJ-JT-01",
    categoryA: "教学设备",
    categoryB: "多媒体讲台",
    unit: "套",
    unitPrice: "1680.00",
  }),
  catalogProduct({
    id: 103,
    kingdeeCode: "KD-INTERNAL-103",
    label: "智慧展台",
    abbr: "展台",
    model: "MJ-ZT-02",
    categoryA: "教学设备",
    categoryB: "视频展台",
    unit: "台",
    unitPrice: "980.00",
  }),
];

const pagedProducts = Array.from({ length: catalogPageSize + 1 }, (_, index) => catalogProduct({
  id: 200 + index,
  kingdeeCode: `KD-PAGE-${String(index + 1).padStart(2, "0")}`,
  label: `分页产品 ${index + 1}`,
  abbr: `分页 ${index + 1}`,
  model: `PAGE-${index + 1}`,
  categoryA: "分页分类",
  categoryB: "分页子类",
  unit: "件",
  unitPrice: String(100 + index),
}));

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const problems = [];
  const catalogRequests = [];

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await installProductLibraryMocks(page, catalogRequests);
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "networkidle" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("button", { name: "新增", exact: true }).click();

  const orderDialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  await orderDialog.waitFor();

  const salesRows = orderDialog.locator("[data-ai-row^='external-product-']");
  const salesAddProductButton = orderDialog.getByRole("button", { name: "新增产品", exact: true });
  const salesAddProductHandle = await salesAddProductButton.elementHandle();
  assert.ok(salesAddProductHandle, "the sales product-library opener should be rendered");
  assert.equal(await salesRows.count(), 0, "a new unbound sales order should start without synthetic empty product rows");

  await salesAddProductButton.click();
  let libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  assert.equal(await salesRows.count(), 0, "opening the sales product library must not append an empty row");

  let search = libraryDialog.getByRole("searchbox", { name: "搜索产品库", exact: true });
  const salesSelectionRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "智慧", page: 1 }));
  await search.fill("智慧");
  await libraryDialog.getByRole("button", { name: "查询", exact: true }).click();
  await salesSelectionRequest;
  const salesProduct = selectedProducts[0];
  await libraryDialog.getByRole("checkbox", { name: `选择${salesProduct.label}`, exact: true }).check();
  await libraryDialog.getByRole("spinbutton", { name: `${salesProduct.label}数量`, exact: true }).fill("5");
  await libraryDialog.getByRole("button", { name: "加入（1）", exact: true }).click();
  await libraryDialog.waitFor({ state: "detached" });

  assert.equal(await salesRows.count(), 1, "selecting one catalog product should create exactly one sales order line");
  const salesRow = salesRows.first();
  assert.equal(await salesRow.getByRole("textbox", { name: "第 1 行产品代码", exact: true }).inputValue(), salesProduct.kingdeeCode);
  assert.equal(await salesRow.getByRole("textbox", { name: "第 1 行产品名称", exact: true }).inputValue(), salesProduct.label);
  assert.equal(await salesRow.getByRole("textbox", { name: "第 1 行规格型号", exact: true }).inputValue(), salesProduct.product_model);
  assert.equal(await salesRow.getByRole("textbox", { name: "第 1 行单位", exact: true }).inputValue(), salesProduct.quantity_unit);
  assert.equal(await salesRow.getByRole("spinbutton", { name: "第 1 行数量", exact: true }).inputValue(), "5", "the selected catalog quantity should map to the sales line");
  assert.equal(await orderDialog.locator(".contract-product-extra-list").count(), 0, "the removed product-detail list must not be rendered");
  assert.equal(await orderDialog.locator("[data-ai-component^='contract-product-extra-']").count(), 0, "the removed per-product detail cards must not be rendered");
  const migratedSalesFields = [
    { label: "销售单价", role: "spinbutton" },
    { label: "成本价", role: "spinbutton" },
    { label: "税率", role: "spinbutton" },
    { label: "合同产品类型", role: "combobox" },
    { label: "产品需求说明", role: "textbox" },
    { label: "定制附件", role: null },
    { label: "备注", role: "textbox" },
  ];
  for (const field of migratedSalesFields) {
    const accessibleName = `第 1 行${field.label}`;
    const control = field.role
      ? salesRow.getByRole(field.role, { name: accessibleName, exact: true })
      : salesRow.getByLabel(accessibleName, { exact: true });
    assert.equal(await control.count(), 1, `${field.label} should be rendered inside the first sales-product row`);
  }
  assert.equal(
    Number(await salesRow.getByRole("spinbutton", { name: "第 1 行销售单价", exact: true }).inputValue()),
    Number(salesProduct.unit_price),
    "the catalog unit price should map to the sales-product row",
  );
  await assertExternalProductTableLayout(page, viewport);
  if (screenshotDir) {
    await mkdir(screenshotDir, { recursive: true });
    const salesProductSection = orderDialog.locator("[data-ai-stage='products']");
    const salesProductViewport = salesProductSection.locator(".external-product-subform-viewport");
    await salesProductSection.scrollIntoViewIfNeeded();
    await salesProductViewport.evaluate((element) => { element.scrollLeft = 0; });
    await salesProductSection.screenshot({ path: `${screenshotDir}/sales-product-editor-${viewport.width}x${viewport.height}-left.png` });
    await salesProductViewport.evaluate((element) => { element.scrollLeft = element.scrollWidth; });
    await salesProductSection.screenshot({ path: `${screenshotDir}/sales-product-editor-${viewport.width}x${viewport.height}-right.png` });
  }

  await salesAddProductButton.click();
  libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  search = libraryDialog.getByRole("searchbox", { name: "搜索产品库", exact: true });
  const salesDuplicateRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "智慧", page: 1 }));
  await search.fill("智慧");
  await libraryDialog.getByRole("button", { name: "查询", exact: true }).click();
  await salesDuplicateRequest;
  const salesDuplicateCheckbox = libraryDialog.getByRole("checkbox", { name: `${salesProduct.label}已添加`, exact: true });
  assert.equal(await salesDuplicateCheckbox.isDisabled(), true, "an existing sales product should be disabled when the catalog reopens");
  await page.keyboard.press("Escape");
  await libraryDialog.waitFor({ state: "detached" });
  await page.waitForFunction((element) => document.activeElement === element, salesAddProductHandle);
  assert.equal(await salesRow.getByRole("spinbutton", { name: "第 1 行数量", exact: true }).inputValue(), "5", "closing the catalog must preserve the existing sales quantity");

  const salesDeleteButton = salesRow.getByTitle("删除产品", { exact: true });
  assert.equal(await salesDeleteButton.isEnabled(), true, "an unbound sales order should allow deleting its final product line");
  await salesDeleteButton.click();
  assert.equal(await salesRows.count(), 0, "deleting the final sales product should return to a zero-row state");
  assert.equal(await orderDialog.getByText("暂无产品，请点击“新增产品”。", { exact: true }).count(), 1);

  await orderDialog.getByRole("tab", { name: "内部需求", exact: true }).click();
  await orderDialog.locator("[data-ai-component='internal-order-products']").waitFor();

  const internalRows = orderDialog.locator("[data-ai-row^='internal-product-']");
  const addProductButton = orderDialog.getByRole("button", { name: "新增产品", exact: true });
  const addProductHandle = await addProductButton.elementHandle();
  assert.ok(addProductHandle, "the internal product-library opener should be rendered");
  const initialRowCount = await internalRows.count();
  assert.equal(initialRowCount, 0, "a new internal demand should start without synthetic empty product rows");

  await addProductButton.click();
  libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  assert.equal(await internalRows.count(), initialRowCount, "opening the product library must not append an empty row");

  search = libraryDialog.getByRole("searchbox", { name: "搜索产品库", exact: true });
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "搜索产品库");
  assert.equal(await search.evaluate((element) => document.activeElement === element), true, "product search should receive initial focus");

  await search.fill("关闭前未提交的关键词");
  await libraryDialog.getByRole("button", { name: "关闭产品库", exact: true }).click();
  await libraryDialog.waitFor({ state: "detached" });
  await page.waitForFunction((element) => document.activeElement === element, addProductHandle);
  assert.equal(await internalRows.count(), 0, "closing the product library must not create an empty order line");

  await addProductButton.click();
  libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  search = libraryDialog.getByRole("searchbox", { name: "搜索产品库", exact: true });
  assert.equal(await search.inputValue(), "", "reopening the product library should reset its previous keyword");
  assert.equal(await search.evaluate((element) => document.activeElement === element), true, "focus should re-enter product search after reopening");
  assert.equal(await internalRows.count(), 0, "reopening the product library must still leave the order line list unchanged");

  const firstPageRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "分页", page: 1 }));
  await search.fill("分页");
  await libraryDialog.getByRole("button", { name: "查询", exact: true }).click();
  const firstPageUrl = new URL((await firstPageRequest).url());
  assertCatalogParams(firstPageUrl, { q: "分页", page: "1", pageSize: String(catalogPageSize) });
  await libraryDialog.getByRole("checkbox", { name: `选择${pagedProducts[0].label}`, exact: true }).waitFor();

  const secondPageRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "分页", page: 2 }));
  await libraryDialog.getByRole("button", { name: "下一页", exact: true }).click();
  const secondPageUrl = new URL((await secondPageRequest).url());
  assertCatalogParams(secondPageUrl, { q: "分页", page: "2", pageSize: String(catalogPageSize) });
  await libraryDialog.getByRole("checkbox", { name: `选择${pagedProducts.at(-1).label}`, exact: true }).waitFor();
  assert.equal(await libraryDialog.getByText("2 / 2", { exact: true }).count(), 1, "the product library should expose its current page");

  const selectionRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "智慧", page: 1 }));
  await search.fill("智慧");
  await libraryDialog.getByRole("button", { name: "查询", exact: true }).click();
  await selectionRequest;

  for (const [index, product] of selectedProducts.slice(0, 2).entries()) {
    const checkbox = libraryDialog.getByRole("checkbox", { name: `选择${product.label}`, exact: true });
    await checkbox.check();
    const quantity = libraryDialog.getByRole("spinbutton", { name: `${product.label}数量`, exact: true });
    await quantity.fill(String(index + 2));
  }

  const addSelectedButton = libraryDialog.getByRole("button", { name: "加入（2）", exact: true });
  assert.equal(await addSelectedButton.isEnabled(), true, "the add action should expose the selected product count");
  await addSelectedButton.click();
  await libraryDialog.waitFor({ state: "detached" });

  assert.equal(await internalRows.count(), 2, "two selected products should create exactly two order lines");
  const firstProductRow = await internalRowByCode(orderDialog, selectedProducts[0].kingdeeCode);
  const secondProductRow = await internalRowByCode(orderDialog, selectedProducts[1].kingdeeCode);
  assert.equal(await firstProductRow.locator("[data-ai-field='internal-product-quantity']").inputValue(), "2");
  assert.equal(await secondProductRow.locator("[data-ai-field='internal-product-quantity']").inputValue(), "3");
  assert.equal(
    await internalRowTextField(firstProductRow, "产品名称").inputValue(),
    selectedProducts[0].label,
  );
  assert.equal(
    await internalRowTextField(secondProductRow, "产品名称").inputValue(),
    selectedProducts[1].label,
  );
  const internalTableMetrics = await assertInternalProductTableLayout(page, orderDialog, viewport);
  const internalEditorMetrics = await assertInternalProductRowContract(firstProductRow);
  if (screenshotDir) {
    await mkdir(screenshotDir, { recursive: true });
    const productSection = orderDialog.locator("[data-ai-component='internal-order-products']");
    const productViewport = productSection.locator(".internal-product-subform-viewport");
    await productViewport.evaluate((element) => { element.scrollLeft = 0; });
    await productSection.screenshot({ path: `${screenshotDir}/internal-product-editor-${viewport.width}x${viewport.height}-left.png` });
    await productViewport.evaluate((element) => { element.scrollLeft = element.scrollWidth; });
    await productSection.screenshot({ path: `${screenshotDir}/internal-product-editor-${viewport.width}x${viewport.height}-right.png` });
    await productViewport.evaluate((element) => { element.scrollLeft = 0; });
  }

  await addProductButton.click();
  libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  search = libraryDialog.getByRole("searchbox", { name: "搜索产品库", exact: true });
  const duplicateRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "智慧", page: 1 }));
  await search.fill("智慧");
  await libraryDialog.getByRole("button", { name: "查询", exact: true }).click();
  await duplicateRequest;

  const duplicateCheckbox = libraryDialog.getByRole("checkbox", { name: `${selectedProducts[0].label}已添加`, exact: true });
  assert.equal(await duplicateCheckbox.isDisabled(), true, "an already-added product should be visible but disabled");
  assert.equal(
    await libraryDialog.getByRole("spinbutton", { name: `${selectedProducts[0].label}数量`, exact: true }).count(),
    0,
    "an already-added product should not expose an editable quantity",
  );
  assert.equal(
    await firstProductRow.locator("[data-ai-field='internal-product-quantity']").inputValue(),
    "2",
    "reopening the catalog must not change an existing line quantity",
  );

  const additionalProduct = selectedProducts[2];
  const additionalCheckbox = libraryDialog.getByRole("checkbox", { name: `选择${additionalProduct.label}`, exact: true });
  assert.equal(await additionalCheckbox.isEnabled(), true, "a product not yet on the order should remain selectable");
  await additionalCheckbox.check();
  await libraryDialog.getByRole("spinbutton", { name: `${additionalProduct.label}数量`, exact: true }).fill("4");
  await libraryDialog.getByRole("button", { name: "加入（1）", exact: true }).click();
  await libraryDialog.waitFor({ state: "detached" });

  assert.equal(await internalRows.count(), 3, "adding another catalog product should append exactly one order line");
  assert.equal(
    await firstProductRow.locator("[data-ai-field='internal-product-quantity']").inputValue(),
    "2",
    "the disabled existing product should retain its original quantity",
  );
  const additionalProductRow = await internalRowByCode(orderDialog, additionalProduct.kingdeeCode);
  assert.equal(await additionalProductRow.locator("[data-ai-field='internal-product-quantity']").inputValue(), "4");

  await addProductButton.click();
  libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  const mobileMetrics = await page.evaluate(() => {
    const dialog = document.querySelector("[data-ai-component='internal-product-catalog-dialog'] [role='dialog']");
    const box = dialog?.getBoundingClientRect();
    return {
      documentClientWidth: document.documentElement.clientWidth,
      documentScrollWidth: document.documentElement.scrollWidth,
      dialogLeft: box?.left ?? null,
      dialogRight: box?.right ?? null,
      viewportWidth: window.innerWidth,
    };
  });
  assert.ok(mobileMetrics.documentScrollWidth <= mobileMetrics.documentClientWidth + 1, "the 390px product library must not create page-level horizontal overflow");
  assert.ok(mobileMetrics.dialogLeft !== null && mobileMetrics.dialogLeft >= -1, "the mobile product dialog should stay inside the left viewport edge");
  assert.ok(mobileMetrics.dialogRight !== null && mobileMetrics.dialogRight <= mobileMetrics.viewportWidth + 1, "the mobile product dialog should stay inside the right viewport edge");
  if (screenshotDir) {
    await mkdir(screenshotDir, { recursive: true });
    await page.screenshot({
      path: `${screenshotDir}/product-library-${viewport.width}x${viewport.height}.png`,
      fullPage: true,
    });
  }

  await page.keyboard.press("Escape");
  await libraryDialog.waitFor({ state: "detached" });
  await page.waitForFunction((element) => document.activeElement === element, addProductHandle);
  assert.equal(await orderDialog.count(), 1, "Escape should close only the product library dialog");

  for (let remaining = 3; remaining > 0; remaining -= 1) {
    const deleteButtons = orderDialog.getByTitle("删除产品", { exact: true });
    assert.equal(await deleteButtons.count(), remaining, "every internal order line should expose a delete action");
    await deleteButtons.last().click();
    assert.equal(await internalRows.count(), remaining - 1, "deleting a line should remove exactly that order line");
  }
  assert.equal(await orderDialog.getByText("暂无已选产品", { exact: true }).count(), 1, "deleting the final line should expose the empty state");
  assert.equal(await orderDialog.getByText("0 项", { exact: true }).count(), 1, "the product count should reach zero after deleting the final line");

  await addProductButton.click();
  libraryDialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await libraryDialog.waitFor();
  assert.equal(await internalRows.count(), 0, "opening the catalog after deleting the final line must not recreate a blank row");
  search = libraryDialog.getByRole("searchbox", { name: "搜索产品库", exact: true });
  const reAddRequest = page.waitForRequest((request) => catalogRequestMatches(request, { q: "智慧", page: 1 }));
  await search.fill("智慧");
  await libraryDialog.getByRole("button", { name: "查询", exact: true }).click();
  await reAddRequest;
  const reAddCheckbox = libraryDialog.getByRole("checkbox", { name: `选择${selectedProducts[0].label}`, exact: true });
  assert.equal(await reAddCheckbox.isEnabled(), true, "a deleted product should become selectable again");
  await reAddCheckbox.check();
  await libraryDialog.getByRole("button", { name: "加入（1）", exact: true }).click();
  await libraryDialog.waitFor({ state: "detached" });
  assert.equal(await internalRows.count(), 1, "re-adding after the empty state should create one real product line");
  const reAddedProductRow = await internalRowByCode(orderDialog, selectedProducts[0].kingdeeCode);
  assert.equal(await reAddedProductRow.locator("[data-ai-field='internal-product-quantity']").inputValue(), "1");

  const editedProduct = {
    name: "编辑后的智慧黑板",
    specification: "EDIT-MODEL-86",
    unit: "套",
    factoryPrice: "3210.50",
    quantity: "6",
    costPrice: "1980.25",
    dueDate: "2099-11-30",
  };
  const originalKingdeeCode = await reAddedProductRow.locator("[data-ai-field='internal-product-code']").inputValue();
  await reAddedProductRow.locator("[data-ai-field='internal-product-name']").fill(editedProduct.name);
  await reAddedProductRow.locator("[data-ai-field='internal-product-specification']").fill(editedProduct.specification);
  await reAddedProductRow.locator("[data-ai-field='internal-product-unit']").fill(editedProduct.unit);
  await reAddedProductRow.locator("[data-ai-field='internal-product-factory-price']").fill(editedProduct.factoryPrice);
  await reAddedProductRow.locator("[data-ai-field='internal-product-quantity']").fill(editedProduct.quantity);
  await reAddedProductRow.locator("[data-ai-field='internal-product-cost']").fill(editedProduct.costPrice);
  await reAddedProductRow.locator("[data-ai-field='internal-product-due-date']").fill(editedProduct.dueDate);
  assert.equal(await reAddedProductRow.locator("[data-ai-field='internal-product-code']").inputValue(), originalKingdeeCode, "editing the row must not change its Kingdee code");

  await orderDialog.locator("[data-ai-field='internal-order-title']").fill("可编辑产品字段验收");
  const internalAttribute = orderDialog.getByRole("combobox", { name: "内部订单属性", exact: true });
  await internalAttribute.waitFor();
  await internalAttribute.click();
  await page.getByRole("option", { name: "内部研发", exact: true }).click();
  await orderDialog.getByRole("button", { name: "创建订单", exact: true }).click();
  await orderDialog.waitFor({ state: "detached" });

  assert.equal(telemetry.orderCreates.length, 1, "the edited internal row should submit one order create request");
  const internalPayload = telemetry.orderCreates[0];
  assert.equal(internalPayload.orderType, "internal");
  assert.equal(internalPayload.products?.length, 1);
  assert.equal(internalPayload.products[0].productCode, originalKingdeeCode);
  assert.equal(internalPayload.products[0].name, editedProduct.name);
  assert.equal(internalPayload.products[0].specification, editedProduct.specification);
  assert.equal(internalPayload.products[0].unit, editedProduct.unit);
  assert.equal(Number(internalPayload.products[0].factoryPrice), Number(editedProduct.factoryPrice));
  assert.equal(Number(internalPayload.products[0].unitPrice), Number(editedProduct.factoryPrice));
  assert.equal(Number(internalPayload.products[0].quantity), Number(editedProduct.quantity));
  assert.equal(Number(internalPayload.products[0].costPrice), Number(editedProduct.costPrice));
  assert.equal(internalPayload.products[0].dueDate, editedProduct.dueDate);
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    viewport,
    catalogRequests,
    addedProducts: selectedProducts.length,
    salesCatalogFlow: true,
    salesMappedQuantity: 5,
    duplicateProductDisabled: true,
    preservedQuantity: 2,
    additionalQuantity: 4,
    closeReopenReset: true,
    deleteLastAndReAdd: true,
    editedInternalPayload: internalPayload.products[0],
    internalEditorMetrics,
    internalTableMetrics,
    mobileMetrics,
  }));
  await context.close();
} finally {
  await browser.close();
}

function catalogProduct({ id, kingdeeCode, label, abbr, model, categoryA, categoryB, unit, unitPrice }) {
  return {
    id,
    kingdeeCode,
    label,
    product_brand: "迈杰",
    product_model: model,
    abbr,
    lifecycle: "成熟产品",
    package_info: "纸箱",
    config_info: "标准配置",
    product_domain: "自制设备",
    category_a: categoryA,
    category_b: categoryB,
    product_images: [],
    product_image_previews: [],
    plan_para: "标准参数",
    parameterPreviewRows: [],
    spec_text: model,
    quantity_unit: unit,
    unit_price: unitPrice,
    distributor_price: unitPrice,
    budget_price: unitPrice,
    phase: 2,
    archive_updated_at: "2099-01-01T00:00:00+08:00",
    is_active: true,
    has_image: false,
    commodity: null,
  };
}

function catalogItems(query) {
  if (query === "分页") return pagedProducts;
  if (query === "智慧") return selectedProducts;
  return selectedProducts;
}

async function installProductLibraryMocks(page, catalogRequests) {
  await page.route("**/api/production-order-new/product-catalog**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    if (request.method() !== "GET") return route.fallback();

    if (path === "/api/production-order-new/product-catalog/boms") {
      const ids = String(url.searchParams.get("productIds") || "").split(",").filter(Boolean);
      return fulfill(route, {
        ok: true,
        source: "product-archive",
        items: selectedProducts
          .filter((product) => ids.includes(String(product.id)))
          .map((product) => ({
            product: {
              id: product.id,
              kingdeeCode: product.kingdeeCode,
              name: product.label,
              shortName: product.abbr,
              model: product.product_model,
              unit: product.quantity_unit,
            },
            bom: null,
          })),
        total: ids.length,
      });
    }

    if (path !== "/api/production-order-new/product-catalog") return route.fallback();
    const q = String(url.searchParams.get("q") || "").trim();
    const currentPage = Math.max(1, Number(url.searchParams.get("page") || 1));
    const pageSize = Math.max(1, Number(url.searchParams.get("pageSize") || catalogPageSize));
    catalogRequests.push({
      q,
      page: currentPage,
      pageSize,
      categoryA: url.searchParams.get("categoryA") || "",
      categoryB: url.searchParams.get("categoryB") || "",
      excludeEliminated: url.searchParams.get("excludeEliminated") || "",
    });
    const rows = catalogItems(q);
    const start = (currentPage - 1) * pageSize;
    return fulfill(route, {
      ok: true,
      source: "product-archive",
      items: rows.slice(start, start + pageSize),
      total: rows.length,
      page: currentPage,
      pageSize,
      categoriesA: [...new Set(rows.map((item) => item.category_a))],
      categoriesB: [...new Set(rows.map((item) => item.category_b))],
      categories: [],
    });
  });
}

function catalogRequestMatches(request, { q, page }) {
  if (request.method() !== "GET") return false;
  const url = new URL(request.url());
  return url.pathname.replace(/\/+$/, "") === "/api/production-order-new/product-catalog"
    && String(url.searchParams.get("q") || "") === q
    && Number(url.searchParams.get("page") || 1) === page;
}

function assertCatalogParams(url, expected) {
  for (const [key, value] of Object.entries(expected)) {
    assert.equal(url.searchParams.get(key), value, `product catalog request should send ${key}=${value}`);
  }
  assert.equal(url.searchParams.get("excludeEliminated"), "1", "internal product selection must exclude eliminated products");
}

async function internalRowByCode(orderDialog, code) {
  const rows = orderDialog.locator("[data-ai-row^='internal-product-']");
  for (let index = 0; index < await rows.count(); index += 1) {
    const row = rows.nth(index);
    const codeInput = row.locator("[data-ai-field='internal-product-code']");
    if (await codeInput.inputValue() === code) return row;
  }
  throw new Error(`internal order row for ${code} was not found`);
}

function internalRowTextField(row, label) {
  return orderRowField(row, label, "textbox");
}

function orderRowField(row, label, role) {
  return row.getByRole("cell").filter({ hasText: label }).getByRole(role);
}

async function assertInternalProductRowContract(row) {
  const fields = [
    {
      label: "金蝶代码",
      control: row.locator("[data-ai-field='internal-product-code']"),
      editable: false,
    },
    { label: "产品名称", control: orderRowField(row, "产品名称", "textbox"), editable: true },
    { label: "规格型号", control: orderRowField(row, "规格型号", "textbox"), editable: true },
    { label: "单位", control: orderRowField(row, "单位", "textbox"), editable: true },
    {
      label: "出厂价",
      control: row.locator("[data-ai-field='internal-product-factory-price']"),
      editable: true,
    },
    {
      label: "数量",
      control: row.locator("[data-ai-field='internal-product-quantity']"),
      editable: true,
    },
    {
      label: "成本",
      control: row.locator("[data-ai-field='internal-product-cost']"),
      editable: true,
    },
    {
      label: "交期",
      control: row.locator("[data-ai-field='internal-product-due-date']"),
      editable: true,
    },
  ];
  const metrics = {};
  for (const field of fields) {
    await field.control.waitFor();
    assert.equal(await field.control.isEnabled(), true, `${field.label} control should remain enabled`);
    const fill = await field.control.evaluate((element) => {
      const cell = element.closest("[role='cell']");
      const inputBox = element.getBoundingClientRect();
      const cellBox = cell?.getBoundingClientRect();
      const style = cell ? getComputedStyle(cell) : null;
      const horizontalPadding = Number.parseFloat(style?.paddingLeft || "0")
        + Number.parseFloat(style?.paddingRight || "0");
      const verticalPadding = Number.parseFloat(style?.paddingTop || "0")
        + Number.parseFloat(style?.paddingBottom || "0");
      const availableWidth = Math.max(0, (cell?.clientWidth || 0) - horizontalPadding);
      const availableHeight = Math.max(0, (cell?.clientHeight || 0) - verticalPadding);
      return {
        inputWidth: inputBox.width,
        inputHeight: inputBox.height,
        availableWidth,
        availableHeight,
        widthGap: Math.abs(inputBox.width - availableWidth),
        heightGap: Math.abs(inputBox.height - availableHeight),
        contained: Boolean(cellBox)
          && inputBox.left >= cellBox.left - 1
          && inputBox.right <= cellBox.right + 1
          && inputBox.top >= cellBox.top - 1
          && inputBox.bottom <= cellBox.bottom + 1,
      };
    });
    assert.equal(fill.contained, true, `${field.label} input should stay inside its table cell`);
    assert.ok(fill.widthGap <= 1.5, `${field.label} input should fill its cell width: ${JSON.stringify(fill)}`);
    assert.ok(fill.heightGap <= 1.5, `${field.label} input should fill its cell height: ${JSON.stringify(fill)}`);
    metrics[field.label] = fill;
  }

  assert.equal(await fields[0].control.isEditable(), false, "the Kingdee product code should remain read-only after catalog selection");
  assert.equal(await fields[0].control.getAttribute("readonly"), "", "the Kingdee product code should expose its readonly state");
  for (const field of fields.slice(1)) {
    assert.equal(await field.control.isEditable(), true, `${field.label} should be editable after catalog selection`);
    assert.equal(await field.control.getAttribute("readonly"), null, `${field.label} should not retain a readonly attribute`);
  }
  return metrics;
}

async function assertInternalProductTableLayout(page, orderDialog, viewport) {
  const metrics = await page.evaluate(() => {
    const tableViewport = document.querySelector(".internal-product-subform-viewport");
    const table = tableViewport?.querySelector(".internal-product-subform");
    const drawer = document.querySelector(".create-order-drawer");
    const viewportBox = tableViewport?.getBoundingClientRect();
    const drawerBox = drawer?.getBoundingClientRect();
    return {
      documentClientWidth: document.documentElement.clientWidth,
      documentScrollWidth: document.documentElement.scrollWidth,
      drawerClientWidth: drawer?.clientWidth ?? null,
      drawerScrollWidth: drawer?.scrollWidth ?? null,
      tableViewportClientWidth: tableViewport?.clientWidth ?? null,
      tableViewportScrollWidth: tableViewport?.scrollWidth ?? null,
      tableScrollWidth: table?.scrollWidth ?? null,
      overflowX: tableViewport ? getComputedStyle(tableViewport).overflowX : "",
      viewportLeft: viewportBox?.left ?? null,
      viewportRight: viewportBox?.right ?? null,
      drawerLeft: drawerBox?.left ?? null,
      drawerRight: drawerBox?.right ?? null,
    };
  });
  const detail = JSON.stringify(metrics);
  assert.ok(metrics.tableViewportClientWidth > 0, `the internal product table viewport should have a stable width: ${detail}`);
  assert.ok(metrics.tableViewportScrollWidth >= metrics.tableViewportClientWidth, `the internal table viewport should own its horizontal scroll range: ${detail}`);
  assert.ok(metrics.tableScrollWidth >= metrics.tableViewportClientWidth, `the internal product table should retain its fixed column geometry: ${detail}`);
  assert.ok(["auto", "scroll"].includes(metrics.overflowX), `the internal table viewport should contain horizontal overflow: ${detail}`);
  assert.ok(metrics.drawerScrollWidth <= metrics.drawerClientWidth + 1, `the internal product table must not create drawer-level horizontal overflow: ${detail}`);
  assert.ok(metrics.documentScrollWidth <= metrics.documentClientWidth + 1, `the internal product table must not create page-level horizontal overflow: ${detail}`);
  assert.ok(metrics.viewportLeft >= metrics.drawerLeft - 1, `the internal product viewport should stay inside the drawer's left edge: ${detail}`);
  assert.ok(metrics.viewportRight <= metrics.drawerRight + 1, `the internal product viewport should stay inside the drawer's right edge: ${detail}`);
  assert.ok(metrics.drawerLeft >= -1 && metrics.drawerRight <= viewport.width + 1, `the order drawer should stay inside the viewport: ${detail}`);
  return metrics;
}

async function assertExternalProductTableLayout(page, viewport) {
  const metrics = await page.evaluate(() => {
    const tableViewport = document.querySelector(".external-product-subform-viewport");
    const table = tableViewport?.querySelector(".external-product-subform");
    const header = table?.querySelector(".order-product-subform-head");
    const row = table?.querySelector("[data-ai-row='external-product-1']");
    const drawer = document.querySelector(".create-order-drawer");
    const viewportBox = tableViewport?.getBoundingClientRect();
    const drawerBox = drawer?.getBoundingClientRect();
    const headers = Array.from(header?.children || []);
    const cells = Array.from(row?.children || []);
    const alignmentGaps = headers.map((heading, index) => {
      const headingBox = heading.getBoundingClientRect();
      const cellBox = cells[index]?.getBoundingClientRect();
      return cellBox
        ? Math.max(Math.abs(headingBox.left - cellBox.left), Math.abs(headingBox.width - cellBox.width))
        : Number.POSITIVE_INFINITY;
    });
    const controlFillGaps = cells.slice(0, -1).map((cell) => {
      const control = cell.querySelector(":scope > input:not([type='file']), :scope > select, :scope > textarea, :scope > .example-filter, :scope > .order-form-select, :scope > .product-tax-input, :scope > .product-attachment-control");
      if (!control) return Number.POSITIVE_INFINITY;
      const controlBox = control.getBoundingClientRect();
      const style = getComputedStyle(cell);
      const availableWidth = cell.clientWidth
        - Number.parseFloat(style.paddingLeft || "0")
        - Number.parseFloat(style.paddingRight || "0");
      return Math.abs(controlBox.width - availableWidth);
    });
    return {
      documentClientWidth: document.documentElement.clientWidth,
      documentScrollWidth: document.documentElement.scrollWidth,
      drawerClientWidth: drawer?.clientWidth ?? null,
      drawerScrollWidth: drawer?.scrollWidth ?? null,
      drawerLeft: drawerBox?.left ?? null,
      drawerRight: drawerBox?.right ?? null,
      tableViewportClientWidth: tableViewport?.clientWidth ?? null,
      tableViewportScrollWidth: tableViewport?.scrollWidth ?? null,
      tableScrollWidth: table?.scrollWidth ?? null,
      overflowX: tableViewport ? getComputedStyle(tableViewport).overflowX : "",
      viewportLeft: viewportBox?.left ?? null,
      viewportRight: viewportBox?.right ?? null,
      headerCount: headers.length,
      cellCount: cells.length,
      maxAlignmentGap: alignmentGaps.length ? Math.max(...alignmentGaps) : null,
      maxControlFillGap: controlFillGaps.length ? Math.max(...controlFillGaps) : null,
    };
  });
  const detail = JSON.stringify(metrics);
  assert.equal(metrics.headerCount, 20, `the sales product table should expose all 20 columns: ${detail}`);
  assert.equal(metrics.cellCount, 20, `the sales product row should align with all 20 columns: ${detail}`);
  assert.ok(metrics.maxAlignmentGap <= 1, `sales product headers and cells should align: ${detail}`);
  assert.ok(metrics.maxControlFillGap <= 1.5, `sales product controls should fill their cells: ${detail}`);
  assert.ok(metrics.tableViewportScrollWidth > metrics.tableViewportClientWidth, `the sales product viewport should own a horizontal scroll range: ${detail}`);
  assert.ok(metrics.tableScrollWidth >= 2715, `the sales product table should retain its fixed column geometry: ${detail}`);
  assert.ok(["auto", "scroll"].includes(metrics.overflowX), `the sales product viewport should contain horizontal overflow: ${detail}`);
  assert.ok(metrics.drawerScrollWidth <= metrics.drawerClientWidth + 1, `the sales product table must not create drawer-level horizontal overflow: ${detail}`);
  assert.ok(metrics.documentScrollWidth <= metrics.documentClientWidth + 1, `the sales product table must not create page-level horizontal overflow: ${detail}`);
  assert.ok(metrics.viewportLeft >= metrics.drawerLeft - 1, `the sales product viewport should stay inside the drawer's left edge: ${detail}`);
  assert.ok(metrics.viewportRight <= metrics.drawerRight + 1, `the sales product viewport should stay inside the drawer's right edge: ${detail}`);
  assert.ok(metrics.drawerLeft >= -1 && metrics.drawerRight <= viewport.width + 1, `the order drawer should stay inside the viewport: ${detail}`);
  return metrics;
}

function fulfill(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}
