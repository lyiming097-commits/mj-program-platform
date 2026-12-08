import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir, mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from "../src/data/expenseSeed.js";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.EXPENSE_TEST_ORIGIN || "http://127.0.0.1:17902";
const assetBase = process.env.EXPENSE_TEST_ASSET_BASE;
const entry = process.env.EXPENSE_TEST_ENTRY || "/maijie-expense/release-20261012-upload/";
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const workbookPath = process.env.EXPENSE_TEST_WORKBOOK;
const session = { sessionId: "isolated-capacity-session", userId: "isolated-capacity-user", name: "隔离验证员", canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: "isolated-capacity-dept", name: "隔离验证组" };
const errors = [];
let fixtureDirectory;
const browser = await chromium.launch({ headless: true, args: ["--no-proxy-server"] });

async function fixture(width) {
  const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 } });
  await context.addInitScript(session => {
    sessionStorage.setItem("mj_program_login_session", JSON.stringify(session));
    window.__expenseBatchCaptures = [];
    const fetch = window.fetch.bind(window);
    window.fetch = (input, options) => {
      const url = typeof input === "string" ? input : input.url;
      if (url.includes("/api/maijie-expense/claims/save") && options?.body instanceof FormData) {
        const form = options.body;
        window.__expenseBatchCaptures.push({ payload: JSON.parse(form.get("payload")), attachments: JSON.parse(form.get("attachments")),
          files: [...form.entries()].filter(([, value]) => value instanceof File).map(([field, file]) => ({ field, name: file.name, size: file.size })) });
      }
      return fetch(input, options);
    };
  }, session);
  if (assetBase) await context.route("**/maijie-expense/**", async route => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: assetBase + url.pathname + url.search }) });
  });
  let page, recognized = 0;
  await context.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, page: 1, pages: 1, canView: true, unreadCount: 0 };
    if (["/api/auth/session/validate", "/api/maijie-expense/session/"].includes(path)) data = { ok: true, ...session };
    if (path.endsWith("/directory")) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith("/expense-categories")) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith("/invoice-titles")) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path.endsWith("/reports/claims")) data.allowedScopes = ["personal", "department", "company"];
    if (path.endsWith("/ocr/recognize")) {
      recognized++;
      data = { ok: true, status: "recognized", fields: { invoiceNo: `ISOLATED-OCR-${recognized}`, invoiceDate: "2026-10-12", invoiceAmount: 106,
        amountWithoutTax: 100, taxAmount: 6, taxRate: "6%", buyerName: INVOICE_TITLES[0].name, invoiceType: "增值税电子普通发票", category: "办公费" }, warnings: [], missingFields: [] };
    }
    if (path.endsWith("/claims/save")) {
      const capture = await page.evaluate(() => window.__expenseBatchCaptures.at(-1));
      assert.ok(capture, "capture real browser FormData without decoding huge binary bodies");
      const savedItems = capture.payload.items.map((item, itemIndex) => ({ ...item,
        receiptFiles: capture.attachments.map((attachment, index) => ({ attachment, index }))
          .filter(({ attachment }) => attachment.itemIndex === itemIndex && attachment.kind === "receipt")
          .map(({ attachment, index }) => {
            const file = capture.files.find(file => file.field === attachment.field);
            return { id: index + 1000, name: file.name, size: file.size, type: "application/pdf", available: true,
              url: `/api/maijie-expense/attachments/${index + 1000}/download` };
          }),
      }));
      data = { ok: true, item: { ...capture.payload, recordId: 100, revision: 1, status: "draft", claimNumber: "ISOLATED-CAPACITY",
        items: savedItems, updatedAt: "2026-10-12T01:00:00Z", date: "2026-10-12", currentNode: "申请人填写", nodeHint: "", amount: capture.payload.items.length * 106 } };
    }
    await route.fulfill({ json: data });
  });
  page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(15000);
  await page.goto(origin + entry);
  await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).waitFor();
  await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
  await page.getByRole("textbox", { name: /报销事由/ }).fill("隔离上传容量验证");
  await page.getByRole("spinbutton", { name: /出差天数/ }).fill("1");
  await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).click();
  return { context, page, input: page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]'), recognized: () => recognized };
}

function pdfs(count, size = 128) {
  const buffer = Buffer.alloc(size); buffer.write("%PDF-1.4\n");
  return Array.from({ length: count }, (_, index) => ({ name: `isolated-${index}.pdf`, mimeType: "application/pdf", buffer }));
}

async function complete(page, count) {
  await page.getByText(`共 ${count} 条费用`, { exact: true }).waitFor({ timeout: 30000 });
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some(button => button.textContent.trim() === "保存草稿" && !button.disabled), null, { timeout: 30000 });
  assert.equal(await page.getByText(/每单最多 100|上传总大小不超过 60/).count(), 0);
}

async function saveAndAssert(page, itemCount, fileCount, totalSize) {
  await page.getByRole("button", { name: "保存草稿", exact: true }).click();
  await page.waitForFunction(() => window.__expenseBatchCaptures.length > 0);
  const capture = await page.evaluate(() => window.__expenseBatchCaptures.at(-1));
  assert.equal(capture.payload.items.length, itemCount);
  assert.equal(capture.files.length, fileCount);
  assert.equal(capture.attachments.length, fileCount);
  if (totalSize !== undefined) assert.equal(capture.files.reduce((total, file) => total + file.size, 0), totalSize);
  await page.getByText("草稿已保存", { exact: true }).first().waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "page remains within its viewport");
}

try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const width of [1440, 1024, 390]) {
    const { context, page, input, recognized } = await fixture(width);
    const initial = width === 1440 ? 121 : width === 1024 ? 101 : 2;
    await input.setInputFiles(pdfs(initial));
    await complete(page, initial);
    assert.equal(recognized(), initial);
    let count = initial, files = initial;
    if (width === 1440 && workbookPath) {
      await input.setInputFiles({ name: "隔离121条费用.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: await readFile(workbookPath) });
      count += 121;
      await complete(page, count);
      await input.setInputFiles(pdfs(1)); count++; files++;
      await complete(page, count);
      const pagination = page.getByRole("navigation", { name: "申请费用明细分页", exact: true });
      await pagination.getByRole("button", { name: `第 ${Math.ceil(count / 20)} 页`, exact: true }).click();
      await page.getByRole("table", { name: "费用明细列表", exact: true }).getByText(`ISOLATED-OCR-${files}`, { exact: true }).waitFor();
    }
    await saveAndAssert(page, count, files);
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `batch-${width}.png`) });
    console.log(`PASS ${width}px: ${count} expense lines, ${files} attachments${width === 1440 && workbookPath ? ", Excel rows beyond 100 retained and subsequent upload accepted" : ""}; saved FormData contains the full batch.`);
    await context.close();
  }
  {
    const { context, page, input, recognized } = await fixture(1440);
    await input.setInputFiles(pdfs(1, 20 * 1024 * 1024 + 1));
    await page.getByText("单个文件不超过 20MB。", { exact: true }).first().waitFor();
    assert.equal(recognized(), 0);
    // Playwright caps inline buffers at 50 MiB; use real temporary fixture files
    // so this regression exercises an actual larger file selection.
    fixtureDirectory = await mkdtemp(join(tmpdir(), "expense-upload-capacity-"));
    const paths = await Promise.all(pdfs(5, 13 * 1024 * 1024).map(async file => {
      const path = join(fixtureDirectory, file.name);
      await writeFile(path, file.buffer);
      return path;
    }));
    await input.setInputFiles(paths);
    await complete(page, 5);
    assert.equal(recognized(), 5);
    await saveAndAssert(page, 5, 5, 65 * 1024 * 1024);
    if (artifacts) await page.screenshot({ path: resolve(artifacts, "65-mib-batch.png") });
    console.log("PASS 65 MiB batch: all files recognized and retained in save FormData; per-file 20 MiB check still works.");
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log("All session, OCR and save APIs mocked; no production data read or written. No browser runtime errors.");
} finally {
  await browser.close();
  if (fixtureDirectory) await rm(fixtureDirectory, { recursive: true, force: true });
}
