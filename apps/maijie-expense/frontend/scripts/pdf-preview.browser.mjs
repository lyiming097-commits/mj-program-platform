import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir, readFile } from "node:fs/promises";
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from "../src/data/expenseSeed.js";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.EXPENSE_TEST_ORIGIN || "https://oa.hzmaijie.com:4433";
const assetBase = process.env.EXPENSE_TEST_ASSET_BASE;
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { sessionId: "pdf-preview-fixture", userId: "pdf-user", name: "预览验证员", canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: "pdf-test", name: "验证组" };
const file = { id: 111, name: "多页票据.PDF", type: "application/octet-stream", size: 1024, url: "/api/maijie-expense/attachments/111/download" };
const claim = { id: "pdf-claim", recordId: 111, claimNumber: "PDF-TEST-111", reason: "隔离预览验证", company: INVOICE_TITLES[0].name,
  companyId: INVOICE_TITLES[0].id, applicant: session.name, applicantId: session.userId, department: department.name, bearer: session.name,
  bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId, recipient: session.name, recipientId: session.userId,
  date: "2026-10-12", travelDays: 1, updatedAt: "2026-10-12T00:00:00Z", revision: 1, status: "completed", amount: 106,
  items: [{ id: "pdf-line", category: "办公费", date: "2026-10-12", amount: 106, invoiceNo: "PDF-TEST-111", invoiceType: "增值税电子普通发票",
    receiptFiles: [file, { ...file, id: 112, name: "读取失败.pdf", url: "/api/maijie-expense/attachments/112/download" },
      { ...file, id: 113, name: "损坏票据.pdf", url: "/api/maijie-expense/attachments/113/download" },
      { ...file, id: 114, name: "延迟票据.pdf", url: "/api/maijie-expense/attachments/114/download" },
      { ...file, id: 115, name: "缺失票据.pdf", available: false, url: "" }], supplementFiles: [], routeFiles: [] }] };

// Multi-page PDFs with real colored content make canvas/worker failures visible.
function samplePdf() {
  const streams = ["0 0 1 rg 50 50 740 495 re f", "0 0.6 0 rg 50 50 495 742 re f"];
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 840 595] /Contents 5 0 R >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 6 0 R >>",
    ...streams.map(stream => `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`)];
  let value = "%PDF-1.4\n";
  const offsets = objects.map((object, index) => { const offset = Buffer.byteLength(value); value += `${index + 1} 0 obj\n${object}\nendobj\n`; return offset; });
  const xref = Buffer.byteLength(value);
  value += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map(offset => `${String(offset).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`;
  return Buffer.from(value);
}
const pdf = samplePdf();
const browser = await chromium.launch({ headless: true, args: ["--no-proxy-server"] });
const errors = [];

async function fixture(width, height = 960) {
  const context = await browser.newContext({ viewport: { width, height }, acceptDownloads: true });
  await context.addInitScript(value => sessionStorage.setItem("mj_program_login_session", JSON.stringify(value)), session);
  if (assetBase) await context.route("**/maijie-expense/**", async route => {
    const url = new URL(route.request().url());
    const response = await route.fetch({ url: assetBase + url.pathname + url.search });
    await route.fulfill({ response, headers: { ...response.headers(), "content-security-policy": "default-src 'self'; script-src 'self' https://g.alicdn.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'" } });
  });
  const reads = [], pending = [];
  let failRead = true;
  await context.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (path.includes("/attachments/")) {
      reads.push(path);
      assert.equal(route.request().resourceType(), "fetch", "saved PDFs must use authenticated fetch");
      if (path.endsWith("/112/download") && failRead) {
        failRead = false;
        return route.fulfill({ status: 403, json: { code: "ATTACHMENT_FORBIDDEN", error: "无权访问该附件" } });
      }
      if (path.endsWith("/113/download")) return route.fulfill({ contentType: "application/pdf", body: "%PDF-invalid" });
      if (path.endsWith("/114/download")) { pending.push(route); return; }
      return route.fulfill({ contentType: "application/pdf", body: pdf });
    }
    if (path === "/api/auth/session/validate" || path === "/api/maijie-expense/session/") data = { ok: true, ...session };
    if (path.endsWith("/directory")) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith("/expense-categories")) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith("/invoice-titles")) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path.endsWith("/workflow")) data = { ok: true, data: [], revision: 1 };
    if (path.endsWith("/claims")) data = { ok: true, items: [claim], total: 1, count: 1 };
    if (path.includes("/claims/")) data = { ok: true, item: claim };
    if (path.endsWith("/ocr/recognize")) data = { ok: true, status: "recognized", fields: { invoiceNo: "LOCAL-111", invoiceDate: "2026-10-12", invoiceAmount: 106, buyerName: INVOICE_TITLES[0].name, invoiceType: "增值税电子普通发票", category: "办公费" }, warnings: [], missingFields: [] };
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message => { if (message.type() === "error" && /Content Security Policy|worker/i.test(message.text())) errors.push(message.text()); });
  return { page, context, reads, pending };
}

async function rendered(page, pageNumber = 1, name = file.name) {
  await page.getByRole("img", { name: `${name} 第 ${pageNumber} 页`, exact: true }).waitFor();
  await page.waitForFunction(({ pageNumber }) => {
    const canvas = document.querySelector(".pdf-page canvas");
    if (!canvas?.width) return false;
    const data = canvas.getContext("2d").getImageData(Math.floor(canvas.width / 2), Math.floor(canvas.height / 2), 1, 1).data;
    return pageNumber === 1 ? data[2] > 240 && data[0] < 10 : data[1] > 100 && data[1] < 200 && data[0] < 10;
  }, { pageNumber });
  const geometry = await page.locator(".pdf-page").evaluate(pane => {
    const canvas = pane.querySelector("canvas"), sheet = canvas.getBoundingClientRect(), frame = pane.getBoundingClientRect();
    return { density: canvas.width / sheet.width, fits: sheet.left >= frame.left && sheet.right <= frame.right + 1 && sheet.top >= frame.top && sheet.bottom <= frame.bottom + 1,
      scroll: [pane.scrollWidth, pane.clientWidth, pane.scrollHeight, pane.clientHeight], ratio: sheet.width / sheet.height };
  });
  assert.ok(geometry.fits, JSON.stringify(geometry));
  assert.ok(geometry.density >= 1.99, JSON.stringify(geometry));
  assert.ok(Math.abs(geometry.ratio - (pageNumber === 1 ? 840 / 595 : 595 / 842)) < .01);
  assert.ok(geometry.scroll[0] <= geometry.scroll[1] && geometry.scroll[2] <= geometry.scroll[3]);
}

async function openSaved(page) {
  await page.goto(`${origin}/maijie-expense/documents/`);
  await page.getByRole("button", { name: /打开PDF-TEST-111.*详情/ }).click();
  const trigger = page.getByRole("button", { name: "查看 5 个附件", exact: true });
  await trigger.click();
  return trigger;
}

try {
  for (const width of [1440, 1024]) {
    const { page, context } = await fixture(width, width === 1024 ? 768 : 960);
    const trigger = await openSaved(page);
    const dialog = page.locator(".expense-attachment-preview");
    await rendered(page);
    assert.ok(await dialog.getByRole("button", { name: "上一页", exact: true }).isDisabled());
    await dialog.getByRole("button", { name: "下一页", exact: true }).click();
    await rendered(page, 2);
    assert.ok(await dialog.getByRole("button", { name: "下一页", exact: true }).isDisabled());
    await dialog.getByRole("button", { name: "上一页", exact: true }).click();
    await rendered(page);
    const download = page.waitForEvent("download");
    await dialog.getByRole("button", { name: "下载当前附件", exact: true }).click();
    assert.equal((await download).suggestedFilename(), file.name);
    if (artifacts) { await mkdir(artifacts, { recursive: true }); await page.screenshot({ path: `${artifacts}/saved-pdf-${width}.png` }); }
    // Focus stays in the preview; a drag out of its contents does not close it.
    const close = dialog.getByRole("button", { name: "关闭附件预览", exact: true });
    await close.focus(); await page.keyboard.press("Shift+Tab");
    assert.ok(await dialog.evaluate(element => element.contains(document.activeElement)));
    const box = await dialog.boundingBox();
    await page.mouse.move(box.x + 30, box.y + 20); await page.mouse.down(); await page.mouse.move(2, 2); await page.mouse.up();
    assert.ok(await dialog.isVisible());
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "hidden" });
    assert.ok(await trigger.evaluate(element => element === document.activeElement));
    assert.ok(await page.locator(".expense-detail-drawer").isVisible());
    await context.close();
    console.log(`PASS ${width}: saved PDF, worker, page fit, high-resolution canvas, download, focus and nested dismissal.`);
  }
  {
    const { page, context, pending } = await fixture(1440);
    await openSaved(page);
    const dialog = page.locator(".expense-attachment-preview");
    await rendered(page);
    await dialog.getByRole("button", { name: /读取失败.pdf/ }).click();
    await dialog.getByRole("alert").getByText("无权访问该附件", { exact: true }).waitFor();
    await dialog.getByRole("button", { name: "重新加载", exact: true }).click();
    await rendered(page, 1, "读取失败.pdf");
    await dialog.getByRole("button", { name: /损坏票据.pdf/ }).click();
    await dialog.locator(".pdf-page").getByRole("alert").waitFor();
    await dialog.getByRole("button", { name: /缺失票据.pdf/ }).click();
    await dialog.getByText("文件缺失，请重新上传", { exact: true }).waitFor();
    assert.equal(await dialog.locator("canvas").count(), 0);
    await dialog.getByRole("button", { name: /延迟票据.pdf/ }).click();
    await dialog.getByRole("status").waitFor();
    const deadline = Date.now() + 5000;
    while (!pending.length && Date.now() < deadline) await page.waitForTimeout(25);
    assert.ok(pending.length, "expected a delayed attachment read");
    await dialog.getByRole("button", { name: /多页票据.PDF/ }).click();
    await rendered(page);
    await pending.shift().fulfill({ contentType: "application/pdf", body: pdf });
    await rendered(page);
    await page.mouse.click(2, 2);
    await dialog.waitFor({ state: "hidden" });
    await context.close();
    console.log("PASS failure handling: protected read rejection, retry, corrupt/missing PDFs, stale response and complete backdrop click.");
  }
  for (const width of [1440, 1024, 390]) {
    const { page, context, reads } = await fixture(width, width === 390 ? 844 : width === 1024 ? 768 : 960);
    await page.goto(`${origin}/maijie-expense/`);
    await page.getByRole("textbox", { name: /报销事由/ }).fill("本地附件预览验证");
    await page.getByRole("spinbutton", { name: /出差天数/ }).fill("1");
    await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
    await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).click();
    const localName = "dzfp_26332000006617904196_隔离验证公司_电子发票.PDF";
    await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles({ name: localName, mimeType: "application/octet-stream", buffer: pdf });
    await page.getByRole("cell", { name: "LOCAL-111", exact: false }).click();
    const preview = page.getByRole("button", { name: `预览附件：${localName}`, exact: true });
    const filenamePreview = page.getByRole("button", { name: `预览 PDF：${localName}`, exact: true });
    const description = await page.getByRole("textbox", { name: /费用说明/ }).inputValue();
    if (width === 390) {
      assert.equal(await preview.isVisible(), false, "mobile attachment entry keeps its existing presentation");
      assert.equal(await filenamePreview.isVisible(), false);
      assert.equal(await page.locator(".pdf-viewer").count(), 0);
    } else {
      assert.ok(await preview.isVisible(), "PDF attachments need an explicit visible preview action");
      assert.equal((await preview.innerText()).trim(), "", "preview action shows only its eye icon");
      assert.equal(await preview.getAttribute("title"), "预览");
      assert.equal(await preview.locator("svg").count(), 1);
      await preview.scrollIntoViewIfNeeded();
      const entryGeometry = await preview.evaluate(button => {
        const row = button.closest("li"), action = button.getBoundingClientRect(), bounds = row.getBoundingClientRect();
        return { overflow: row.scrollWidth > row.clientWidth, fits: action.left >= bounds.left && action.right <= bounds.right,
          inViewport: action.top >= 0 && action.bottom <= window.innerHeight && action.left >= 0 && action.right <= window.innerWidth, width: row.clientWidth };
      });
      assert.equal(entryGeometry.overflow, false, JSON.stringify(entryGeometry));
      assert.equal(entryGeometry.fits, true, JSON.stringify(entryGeometry));
      assert.equal(entryGeometry.inViewport, true, JSON.stringify(entryGeometry));
      if (artifacts) await page.screenshot({ path: `${artifacts}/pdf-attachment-entry-${width}.png` });
      await preview.click(); await rendered(page, 1, localName);
      assert.deepEqual(reads, [], "unsaved local PDFs must not be fetched from the server");
      await page.keyboard.press("Escape");
      assert.ok(await preview.evaluate(element => element === document.activeElement));
      assert.equal(await page.getByRole("textbox", { name: /费用说明/ }).inputValue(), description);
      await filenamePreview.click(); await rendered(page, 1, localName);
      await page.keyboard.press("Escape");
      const itemDialog = page.getByRole("dialog", { name: "费用明细详情", exact: true });
      await itemDialog.locator('input[type="file"]').nth(1).setInputFiles({ name: "补充凭证.pdf", mimeType: "application/pdf", buffer: pdf });
      await page.getByRole("button", { name: "预览附件：补充凭证.pdf", exact: true }).click();
      await rendered(page, 1, "补充凭证.pdf");
      await page.keyboard.press("Escape");
      assert.deepEqual(reads, [], "original and supplementary unsaved PDFs stay local");
      if (process.env.EXPENSE_TEST_INVOICE_PDF) {
        const fontWarnings = [];
        page.on("console", message => { if (/CMap|font.*failed|font.*loading/i.test(message.text())) fontWarnings.push(message.text()); });
        await page.getByRole("dialog", { name: "费用明细详情", exact: true }).locator('input[type="file"]').first().setInputFiles({
          name: "中文票据.pdf", mimeType: "application/pdf", buffer: await readFile(process.env.EXPENSE_TEST_INVOICE_PDF),
        });
        await page.getByRole("button", { name: "预览 PDF：中文票据.pdf", exact: true }).click();
        await page.getByRole("img", { name: "中文票据.pdf 第 1 页", exact: true }).waitFor();
        await page.waitForFunction(() => {
          const canvas = document.querySelector(".pdf-page canvas");
          if (!canvas?.width) return false;
          const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
          let black = 0;
          for (let index = 0; index < pixels.length; index += 4) if (pixels[index] < 100 && pixels[index + 1] < 100 && pixels[index + 2] < 100 && pixels[index + 3]) black++;
          return black > 1000;
        });
        if (artifacts) await page.screenshot({ path: `${artifacts}/chinese-invoice.pdf.png` });
        assert.deepEqual(fontWarnings, [], "Chinese PDF text must load its fonts and CMaps");
        await page.keyboard.press("Escape");
      }
    }
    assert.equal(context.pages().length, 1);
    await context.close();
    console.log(`PASS ${width}: local upload ${width === 390 ? 'retains mobile layout' : 'previews without saving or extra server requests'}.`);
  }
  assert.deepEqual(errors, []);
  console.log("All APIs mocked in isolated browser sessions; no production business data read or written.");
} finally { await browser.close(); }
