import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:18080/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir = process.env.DELIVERY_LAYOUT_SCREENSHOT_DIR || "";
const viewports = [
  { name: "desktop", width: 1440, height: 900, columns: 2 },
  { name: "mobile", width: 390, height: 844, columns: 1 },
];
const fieldLabels = [
  "交货日期",
  "标准货期",
  "交货时间说明",
  "收货地址和收货人信息",
  "包装要求",
  "运输要求",
];
const removedLabels = [
  "收货地址",
  "物流方式",
  "收货人",
  "收货电话",
  "运费承担",
  "运输费用",
  "卸货要求",
  "上楼要求",
  "安装要求",
];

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
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "networkidle" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("button", { name: "新增", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  const stage = dialog.locator('[data-ai-stage="delivery"]');
  const grid = stage.locator(".contract-delivery-grid");
  await stage.waitFor();
  await stage.scrollIntoViewIfNeeded();

  for (const label of fieldLabels) {
    assert.equal(await stage.getByLabel(label, { exact: true }).count(), 1, `${viewport.name}: ${label}`);
  }
  for (const label of removedLabels) {
    assert.equal(await stage.getByLabel(label, { exact: true }).count(), 0, `${viewport.name}: removed ${label}`);
  }
  assert.equal(await stage.locator("input, textarea, select, [role='combobox']").count(), fieldLabels.length);

  const layout = await grid.evaluate((element) => {
    const columns = getComputedStyle(element).gridTemplateColumns.split(/\s+/).filter(Boolean).length;
    return {
      columns,
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
    };
  });
  assert.equal(layout.columns, viewport.columns, `${viewport.name}: delivery grid column count`);
  assert.ok(layout.scrollWidth <= layout.clientWidth + 1, `${viewport.name}: delivery grid must not overflow horizontally`);
  assert.deepEqual(problems, []);

  if (screenshotDir) {
    await stage.screenshot({ path: `${screenshotDir}/delivery-stage-${viewport.name}.png` });
  }
  await context.close();
  return { viewport: viewport.name, ...layout };
}
