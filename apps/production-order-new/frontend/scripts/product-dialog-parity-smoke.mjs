import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks, selectOrderStage } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  smokeOrders,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir = process.env.PRODUCT_DIALOG_PARITY_SCREENSHOT_DIR || "";
const viewport = { width: 1440, height: 900 };

const parityProduct = Object.freeze({
  id: "CATALOG-PARITY-001",
  productId: "CATALOG-PARITY-001",
  kingdeeCode: "MJ-PARITY-001",
  label: "产品弹窗一致性样品",
  abbr: "一致性样品",
  product_brand: "迈杰",
  product_model: "PARITY-01",
  product_domain: "自制设备",
  category_a: "教学设备",
  category_b: "演示设备",
  lifecycle: "成熟产品",
  quantity_unit: "件",
  unit_price: "120.00",
  product_images: [],
  is_active: true,
});

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const context = await browser.newContext({
    viewport,
    reducedMotion: "reduce",
  });
  const page = await context.newPage();
  const problems = [];

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installParityProductCatalogMock(page);
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });

  const createOrderSnapshot = await captureCreateOrderProductDialog(page);
  const contractSnapshot = await captureContractProductDialog(page);

  assert.deepEqual(
    contractSnapshot.domSignature,
    createOrderSnapshot.domSignature,
    "the create-order and contract product dialogs must expose the same DOM structure and user-facing content",
  );
  assert.deepEqual(
    contractSnapshot.computedStyles,
    createOrderSnapshot.computedStyles,
    "the create-order and contract product dialogs must use the same computed visual styles",
  );
  assertMetricParity(createOrderSnapshot.metrics, contractSnapshot.metrics);

  if (screenshotDir) {
    await mkdir(screenshotDir, { recursive: true });
    await Promise.all([
      writeFile(`${screenshotDir}/create-order-product-dialog-1440x900.png`, createOrderSnapshot.screenshot),
      writeFile(`${screenshotDir}/contract-product-dialog-1440x900.png`, contractSnapshot.screenshot),
    ]);
  }

  const pixelDiff = await comparePngPixels(
    page,
    createOrderSnapshot.screenshot,
    contractSnapshot.screenshot,
  );
  const interiorPixelCount = Math.max(1, (pixelDiff.expectedSize[0] - 4) * (pixelDiff.expectedSize[1] - 4));
  const allowedInteriorPixelDifference = Math.ceil(interiorPixelCount * 0.0002);
  assert.ok(
    pixelDiff.differentPixelsByInset[2] <= allowedInteriorPixelDifference,
    `the create-order and contract product-dialog content may differ by at most 0.02% after the antialiased border is excluded: ${JSON.stringify(pixelDiff)}`,
  );
  assert.deepEqual(problems, [], "the parity flow should not emit browser errors or failed requests");

  console.log(JSON.stringify({
    ok: true,
    viewport,
    sharedComponent: "internal-product-catalog-dialog",
    domElements: createOrderSnapshot.domSignature.length,
    comparedRegions: Object.keys(createOrderSnapshot.metrics),
    pixelDiff,
    allowedInteriorPixelDifference,
    screenshotSha256: sha256(createOrderSnapshot.screenshot),
  }));
} finally {
  await browser.close();
}

async function captureCreateOrderProductDialog(page) {
  await page.getByRole("button", { name: "新增", exact: true }).click();
  const orderDialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  await orderDialog.waitFor();

  await orderDialog.getByRole("button", { name: "新增产品", exact: true }).click();
  const snapshot = await captureProductDialog(page, "create-order");

  await closeProductDialog(page);
  await orderDialog.getByRole("button", { name: "关闭", exact: true }).click();
  await orderDialog.waitFor({ state: "detached" });
  return snapshot;
}

async function captureContractProductDialog(page) {
  await page.getByRole("button", {
    name: `打开 ${smokeOrders.contractOrder.orderNo} 详情`,
    exact: true,
  }).click();

  const drawer = page.locator(".order-detail-drawer");
  await drawer.waitFor();
  await selectOrderStage(drawer, "合同");

  const productsStage = drawer.locator('[data-ai-component="contract-workflow"] [data-ai-stage="products"]');
  await productsStage.waitFor();
  await productsStage.getByRole("button", { name: "新增产品", exact: true }).click();
  const snapshot = await captureProductDialog(page, "contract");

  await closeProductDialog(page);
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).last().click();
  await drawer.waitFor({ state: "detached" });
  return snapshot;
}

async function captureProductDialog(page, entryName) {
  const component = page.locator('[data-ai-component="internal-product-catalog-dialog"]');
  const dialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await dialog.waitFor();
  assert.equal(await component.count(), 1, `${entryName} should render exactly one shared product-catalog component`);

  await dialog.getByRole("checkbox", { name: `选择${parityProduct.label}`, exact: true }).waitFor();
  await page.waitForFunction(() => {
    const element = document.querySelector('[data-ai-component="internal-product-catalog-dialog"] [role="dialog"]');
    return element && !element.hasAttribute("aria-busy");
  });
  await dialog.focus();
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });

  assert.deepEqual(
    (await dialog.getByRole("columnheader").allTextContents()).slice(0, 9).map(normalizeText),
    ["选择", "图片", "产品名称", "产品型号", "二级分类", "三级分类", "金蝶代码", "生命周期", "数量"],
    `${entryName} should expose the canonical nine-column product table`,
  );

  const [domSignature, computedStyles, metrics, screenshot] = await Promise.all([
    component.evaluate(collectDomSignature),
    component.evaluate(collectComputedStyles),
    component.evaluate(collectMetrics),
    dialog.screenshot({ animations: "disabled", caret: "hide" }),
  ]);

  return { domSignature, computedStyles, metrics, screenshot };
}

async function closeProductDialog(page) {
  const dialog = page.getByRole("dialog", { name: "选择产品", exact: true });
  await dialog.getByRole("button", { name: "关闭产品库", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
}

async function installParityProductCatalogMock(page) {
  await page.route("**/api/production-order-new/product-catalog?**", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    const url = new URL(route.request().url());
    if (url.pathname.replace(/\/+$/, "") !== "/api/production-order-new/product-catalog") return route.fallback();
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        source: "product-archive",
        items: [parityProduct],
        total: 1,
        page: 1,
        pageSize: 12,
        categoriesA: [parityProduct.category_a],
        categoriesB: [parityProduct.category_b],
        productDomains: [parityProduct.product_domain],
      }),
    });
  });
}

function collectDomSignature(root) {
  return [root, ...root.querySelectorAll("*")].map((element) => ({
    tag: element.tagName.toLowerCase(),
    classes: [...element.classList].sort(),
    role: element.getAttribute("role") || "",
    type: element.getAttribute("type") || "",
    scope: element.getAttribute("scope") || "",
    ariaLabel: element.getAttribute("aria-label") || "",
    ariaModal: element.getAttribute("aria-modal") || "",
    ariaPressed: element.getAttribute("aria-pressed") || "",
    ariaDisabled: element.getAttribute("aria-disabled") || "",
    placeholder: element.getAttribute("placeholder") || "",
    disabled: "disabled" in element ? Boolean(element.disabled) : false,
    ownText: [...element.childNodes]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => node.textContent.replace(/\s+/g, " ").trim())
      .filter(Boolean)
      .join(" "),
  }));
}

function collectComputedStyles(root) {
  const selectors = [
    ".internal-product-catalog-dialog",
    ".catalog-header",
    ".catalog-domain-tabs",
    ".catalog-search-bar",
    ".catalog-table-region",
    ".catalog-table",
    ".catalog-footer",
  ];
  const properties = [
    "display",
    "position",
    "width",
    "height",
    "padding",
    "gap",
    "border",
    "border-radius",
    "background-color",
    "box-shadow",
    "color",
    "font-family",
    "font-size",
    "font-weight",
    "line-height",
    "overflow",
  ];

  return Object.fromEntries(selectors.map((selector) => {
    const element = root.querySelector(selector);
    if (!element) return [selector, null];
    const style = getComputedStyle(element);
    return [selector, Object.fromEntries(properties.map((property) => [property, style.getPropertyValue(property)]))];
  }));
}

function collectMetrics(root) {
  const round = (value) => Math.round(value * 100) / 100;
  const selectors = {
    dialog: ".internal-product-catalog-dialog",
    header: ".catalog-header",
    domains: ".catalog-domain-tabs",
    search: ".catalog-search-bar",
    tableRegion: ".catalog-table-region",
    table: ".catalog-table",
    footer: ".catalog-footer",
  };
  return Object.fromEntries(Object.entries(selectors).map(([name, selector]) => {
    const box = root.querySelector(selector)?.getBoundingClientRect();
    return [name, box ? {
      x: round(box.x),
      y: round(box.y),
      width: round(box.width),
      height: round(box.height),
    } : null];
  }));
}

function assertMetricParity(expected, actual) {
  assert.deepEqual(Object.keys(actual), Object.keys(expected), "both dialogs should expose the same measured regions");
  for (const [region, expectedBox] of Object.entries(expected)) {
    const actualBox = actual[region];
    assert.ok(expectedBox && actualBox, `${region} should be measurable in both dialogs`);
    for (const field of ["x", "y", "width", "height"]) {
      assert.ok(
        Math.abs(actualBox[field] - expectedBox[field]) <= 0.5,
        `${region}.${field} should match within 0.5px (create-order=${expectedBox[field]}, contract=${actualBox[field]})`,
      );
    }
  }
}

async function comparePngPixels(page, expected, actual) {
  // The deployed gateway applies a strict CSP to the application page. Decode
  // screenshots in a blank page so the visual assertion also runs in CI and
  // against production without weakening the application's policy.
  const comparisonPage = await page.context().newPage();
  try {
    return await comparisonPage.evaluate(async ({ expectedBase64, actualBase64 }) => {
    async function decode(base64) {
      const response = await fetch(`data:image/png;base64,${base64}`);
      const bitmap = await createImageBitmap(await response.blob());
      const canvas = document.createElement("canvas");
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(bitmap, 0, 0);
      const pixels = context.getImageData(0, 0, bitmap.width, bitmap.height).data;
      bitmap.close();
      return { width: canvas.width, height: canvas.height, pixels };
    }

    const expectedImage = await decode(expectedBase64);
    const actualImage = await decode(actualBase64);
    if (expectedImage.width !== actualImage.width || expectedImage.height !== actualImage.height) {
      return {
        expectedSize: [expectedImage.width, expectedImage.height],
        actualSize: [actualImage.width, actualImage.height],
        differentPixels: -1,
        maxChannelDelta: 255,
      };
    }

    let differentPixels = 0;
    let maxChannelDelta = 0;
    let minX = expectedImage.width;
    let minY = expectedImage.height;
    let maxX = -1;
    let maxY = -1;
    const insets = [0, 1, 2, 3, 4];
    const differentPixelsByInset = Object.fromEntries(insets.map((inset) => [inset, 0]));
    for (let offset = 0; offset < expectedImage.pixels.length; offset += 4) {
      let pixelDiffers = false;
      for (let channel = 0; channel < 4; channel += 1) {
        const delta = Math.abs(expectedImage.pixels[offset + channel] - actualImage.pixels[offset + channel]);
        maxChannelDelta = Math.max(maxChannelDelta, delta);
        pixelDiffers ||= delta > 0;
      }
      if (!pixelDiffers) continue;
      differentPixels += 1;
      const pixelIndex = offset / 4;
      const x = pixelIndex % expectedImage.width;
      const y = Math.floor(pixelIndex / expectedImage.width);
      for (const inset of insets) {
        if (
          x >= inset
          && y >= inset
          && x < expectedImage.width - inset
          && y < expectedImage.height - inset
        ) {
          differentPixelsByInset[inset] += 1;
        }
      }
      minX = Math.min(minX, x);
      minY = Math.min(minY, y);
      maxX = Math.max(maxX, x);
      maxY = Math.max(maxY, y);
    }

    return {
      expectedSize: [expectedImage.width, expectedImage.height],
      actualSize: [actualImage.width, actualImage.height],
      differentPixels,
      differentPixelsByInset,
      maxChannelDelta,
      diffBounds: differentPixels ? { minX, minY, maxX, maxY } : null,
    };
    }, {
      expectedBase64: expected.toString("base64"),
      actualBase64: actual.toString("base64"),
    });
  } finally {
    await comparisonPage.close();
  }
}

function normalizeText(value) {
  return String(value || "").replace(/\s+/g, " ").trim();
}

function sha256(value) {
  return createHash("sha256").update(value).digest("hex");
}
