import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:18080/";
const outputDir = process.env.BROWSER_OUTPUT_DIR || "/tmp/production-order-product-picker";
const executablePath = process.env.CHROMIUM_PATH || undefined;

function json(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function verticalGap(anchor, picker) {
  if (picker.y >= anchor.y + anchor.height) return picker.y - (anchor.y + anchor.height);
  return anchor.y - (picker.y + picker.height);
}

await mkdir(outputDir, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const context = await browser.newContext({ viewport: { width: 1615, height: 829 } });
  const page = await context.newPage();
  const consoleErrors = [];
  const requestFailures = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("pageerror", (error) => consoleErrors.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => requestFailures.push(`${request.method()} ${request.url()}`));

  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (url.pathname === "/api/auth/session/validate") {
      return json(route, { userId: "picker-user", name: "产品选择验收员", canUseSystemAdmin: true });
    }
    if (url.pathname === "/api/production-order-new/session/") {
      return json(route, { ok: true, userId: "picker-user", name: "产品选择验收员", canManageApp: true });
    }
    if (url.pathname === "/api/production-order-new/product-catalog") {
      await new Promise((resolve) => setTimeout(resolve, 650));
      const query = url.searchParams.get("q") || "";
      const items = Array.from({ length: 20 }, (_, index) => ({
        id: index + 1,
        kingdeeCode: query || `KD-2026-${String(index + 1).padStart(3, "0")}`,
        label: index === 0 ? "智慧助教无尘白板" : `产品库测试产品 ${index + 1}`,
        product_model: index === 0 ? "MJ-WB-86" : `MODEL-${index + 1}`,
        product_brand: index === 0 ? "迈杰" : "测试品牌",
        quantity_unit: index === 0 ? "套" : "件",
        unit_price: index === 0 ? 2880 : 100 + index,
      }));
      return json(route, { ok: true, items, total: 43, page: 1, pageSize: 20 });
    }
    if (url.pathname === "/api/production-order-new/dashboard") {
      return json(route, { ok: true, totalOrders: 0, stageCounts: {}, stepCounts: {}, filters: {} });
    }
    if (url.pathname === "/api/production-order-new/orders") {
      return json(route, { ok: true, items: [], total: 0, page: 1, pageSize: 20 });
    }
    return json(route, { ok: true, items: [], values: {}, total: 0 });
  });
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl.replace(/#.*$/, "")}#/orders`, { waitUntil: "networkidle" });
  await page.waitForTimeout(1000);
  if (!await page.locator(".production-order-shell").count()) {
    throw new Error(`application did not mount: ${JSON.stringify({ url: page.url(), consoleErrors, requestFailures, html: (await page.locator("body").innerHTML()).slice(0, 500) })}`);
  }
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const createButton = page.getByRole("button", { name: "新增", exact: true });
  if (!await createButton.count()) {
    throw new Error(`order create action is unavailable: ${(await page.locator("body").innerText()).slice(0, 500)}`);
  }
  await createButton.click();
  const createDialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  const salesRows = createDialog.locator("[data-ai-row^='external-product-']");
  if (await salesRows.count()) throw new Error("new sales drafts must not contain a synthetic product row");
  await createDialog.getByRole("button", { name: "新增产品", exact: true }).click();
  const library = page.getByRole("dialog", { name: "选择产品", exact: true });
  await library.waitFor();
  if (await salesRows.count()) throw new Error("opening the product library must not append a blank row");
  await library.getByRole("checkbox", { name: "选择智慧助教无尘白板", exact: true }).check();
  await library.getByRole("button", { name: "加入（1）", exact: true }).click();
  await library.waitFor({ state: "detached" });
  if (await salesRows.count() !== 1) throw new Error("one selected product must create exactly one sales row");
  const input = page.getByRole("textbox", { name: "第 1 行产品代码" });
  await input.focus();
  const picker = page.locator(".product-code-picker");
  await picker.waitFor();

  const loadingAnchorBox = await input.boundingBox();
  const loadingPickerBox = await picker.boundingBox();
  const loadingGap = verticalGap(loadingAnchorBox, loadingPickerBox);

  await picker.locator(".product-code-picker-row").first().waitFor();
  const resultAnchorBox = await input.boundingBox();
  const resultPickerBox = await picker.boundingBox();
  const resultGap = verticalGap(resultAnchorBox, resultPickerBox);
  await page.screenshot({ path: `${outputDir}/product-code-picker-position.png`, fullPage: true });

  await picker.locator(".product-code-picker-row").first().click();
  const row = createDialog.locator("[data-ai-row='external-product-1']");
  const selectedProduct = {
    productCode: await row.getByRole("textbox", { name: "第 1 行产品代码", exact: true }).inputValue(),
    name: await row.getByRole("textbox", { name: "第 1 行产品名称", exact: true }).inputValue(),
    specification: await row.getByRole("textbox", { name: "第 1 行规格型号", exact: true }).inputValue(),
    unit: await row.getByRole("textbox", { name: "第 1 行单位", exact: true }).inputValue(),
  };
  const result = {
    loadingGap,
    resultGap,
    attachedDuringLoading: loadingGap >= 0 && loadingGap <= 6,
    attachedWithResults: resultGap >= 0 && resultGap <= 6,
    selectedProduct,
    consoleErrors,
    requestFailures,
  };
  console.log(JSON.stringify(result, null, 2));
  if (!result.attachedDuringLoading || !result.attachedWithResults) process.exitCode = 1;
  if (
    selectedProduct.productCode !== "KD-2026-001"
    || selectedProduct.name !== "智慧助教无尘白板"
    || selectedProduct.specification !== "MJ-WB-86"
    || selectedProduct.unit !== "套"
  ) process.exitCode = 1;
  if (consoleErrors.length || requestFailures.length) process.exitCode = 1;
  await context.close();
} finally {
  await browser.close();
}
