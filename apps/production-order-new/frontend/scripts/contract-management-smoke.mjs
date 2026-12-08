import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";
import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const base = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4189/production-order-new/";
const artifacts = process.env.ARTIFACT_DIR || "/tmp/mj-contract-management";
await mkdir(artifacts, { recursive: true });
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
const records = [];
let revision = 0, failSave = true, readOnly = false, failOpportunitySearch = true;
const opportunityQueries = [];
const problems = [];
let page;
try {
  page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.on("pageerror", error => problems.push(error.message));
  await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);
  await page.route(/\/api\/production-order-new\/contract-register(?:\/|\?|$)/, async route => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const send = (data, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(data) });
    if (url.pathname.endsWith("/orders")) throw new Error("Contract picker must query CRM opportunities, not sales orders");
    if (url.pathname.endsWith("/opportunities")) {
      const q = url.searchParams.get("q") || "";
      opportunityQueries.push(q);
      if (failOpportunitySearch) { failOpportunitySearch = false; return send({ error: "CRM 商机暂时无法查询" }, 503); }
      return send({ ok: true, items: q === "无匹配商机" ? [] : [{ value: "opportunity-1", label: "测试教学设备商机", description: "测试学校", searchText: "测试学校" }] });
    }
    const id = url.pathname.split("/").at(-1);
    if (method === "GET") {
      if (id !== "contract-register") return send({ ok: true, item: { ...records.find(item => item.id === id), canEdit: !readOnly } });
      const q = url.searchParams.get("q") || "";
      const status = url.searchParams.get("status"), type = url.searchParams.get("type");
      const filtered = records.filter(item => (!q || item.name.includes(q) || item.contractNo.includes(q)) && (!status || item.status === status) && (!type || item.contractType === type));
      const currentPage = Math.min(Number(url.searchParams.get("page") || 1), Math.max(1, Math.ceil(filtered.length / 20)));
      return send({ ok: true, items: filtered.slice((currentPage - 1) * 20, currentPage * 20).map(item => ({ ...item, canEdit: !readOnly })), total: filtered.length, page: currentPage, totalAmount: filtered.reduce((sum, item) => sum + Number(item.amount), 0), canCreate: !readOnly });
    }
    if (method === "DELETE") {
      assert.equal(route.request().postDataJSON().updatedAt, records.find(item => item.id === id).updatedAt);
      records.splice(records.findIndex(item => item.id === id), 1);
      return send({ ok: true });
    }
    if (failSave) { failSave = false; return send({ error: "合同编号已存在", fieldErrors: { contractNo: "合同编号已存在" } }, 400); }
    const data = route.request().postDataJSON();
    const item = { ...data, id: method === "POST" ? "contract-1" : id, ownerName: "自动化验收用户", updatedAt: `revision-${++revision}`, canEdit: true, opportunityName: data.opportunityId ? "测试教学设备商机" : "", opportunityCustomerName: data.opportunityId ? "测试学校" : "" };
    if (method === "POST") records.push(item);
    else records.splice(records.findIndex(row => row.id === id), 1, item);
    return send({ ok: true, item });
  });
  await page.goto(`${base}#/contracts`);
  await page.getByText("暂无合同，录入第一份合同后即可在这里管理。").waitFor();
  assert.equal(await page.getByRole("button", { name: "合同管理", exact: true }).count(), 1);
  await page.getByRole("button", { name: "新增合同", exact: true }).first().click();
  const drawer = page.getByRole("dialog");
  const opportunityPicker = drawer.getByRole("combobox", { name: "关联 CRM 商机", exact: true });
  await drawer.getByRole("alert").filter({ hasText: "CRM 商机暂时无法查询" }).waitFor();
  assert.equal(await drawer.locator("#contract-register-panel-basic > section").first().getAttribute("aria-label"), "关联商机");
  await drawer.getByRole("button", { name: "重试", exact: true }).click();
  await opportunityPicker.click();
  await page.getByRole("option", { name: /测试教学设备商机/ }).waitFor();
  await opportunityPicker.fill("无匹配商机");
  await page.waitForResponse(response => response.url().includes("/contract-register/opportunities?") && new URL(response.url()).searchParams.get("q") === "无匹配商机");
  await page.getByText("没有匹配的 CRM 商机", { exact: true }).waitFor();
  await opportunityPicker.fill("测试学校");
  await page.getByRole("option", { name: /测试教学设备商机/ }).waitFor();
  await opportunityPicker.press("Enter");
  assert.equal(await opportunityPicker.inputValue(), "测试教学设备商机");
  assert.ok(opportunityQueries.includes("测试学校"));
  await drawer.getByRole("button", { name: "清空关联 CRM 商机", exact: true }).click();
  await opportunityPicker.fill("测试");
  await page.getByRole("option", { name: /测试教学设备商机/ }).click();
  await page.screenshot({ path: `${artifacts}/opportunity-top-1440x900.png` });
  await drawer.getByRole("button", { name: "保存合同", exact: true }).click();
  await drawer.getByText("请填写合同名称", { exact: true }).waitFor();
  assert.equal(await page.locator("#contract-name").getAttribute("aria-invalid"), "true");
  const basicTab = drawer.getByRole("tab", { name: "基础信息", exact: true });
  const attachmentsTab = drawer.getByRole("tab", { name: "合同附件", exact: true });
  assert.equal(await basicTab.getAttribute("aria-selected"), "true");
  await page.screenshot({ path: `${artifacts}/create-1440x900.png` });
  const panelBox = await page.locator(".platform-detail-drawer-panel").boundingBox();
  assert.equal(Math.round(panelBox.width), 1180);
  const amountBox = await drawer.getByLabel("合同金额（元）", { exact: false }).boundingBox();
  const signingBox = await drawer.locator('[data-contract-field="signingDate"] .platform-date-field').boundingBox();
  assert.equal(Math.round(amountBox.y), Math.round(signingBox.y));
  assert.ok(signingBox.x > amountBox.x + amountBox.width);
  await drawer.getByLabel("合同名称", { exact: false }).fill("测试教学设备购销合同");
  await drawer.getByLabel("甲方", { exact: false }).fill("测试学校");
  await drawer.getByLabel("乙方", { exact: false }).fill("测试供应商");
  await drawer.getByLabel("合同金额（元）", { exact: false }).fill("128600.50");
  await drawer.getByLabel("签订日期", { exact: true }).fill("2026-10-15");
  await drawer.getByLabel("生效日期", { exact: true }).fill("2026-10-15");
  await drawer.getByLabel("到期日期", { exact: true }).fill("2027-10-15");
  await drawer.getByLabel("付款约定", { exact: true }).fill("测试条款：签订后付 30%，验收后付 70%。");

  // Missing required fields in another tab must reveal and focus that tab.
  await drawer.getByRole("button", { name: "保存合同", exact: true }).click();
  await drawer.getByText("请填写合同编号", { exact: true }).waitFor();
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), "true");
  assert.equal(await page.evaluate(() => document.activeElement.id), "contract-contractNo");
  await drawer.getByLabel("合同编号", { exact: false }).fill("HT-TEST-001");
  await drawer.getByRole("combobox", { name: "合同类型", exact: true }).click();
  await page.getByRole("listbox", { name: "合同类型", exact: true }).getByRole("option", { name: "采购合同", exact: true }).click();
  await attachmentsTab.focus();
  await page.keyboard.press("ArrowLeft");
  assert.equal(await basicTab.getAttribute("aria-selected"), "true");
  assert.equal(await drawer.getByLabel("付款约定", { exact: true }).inputValue(), "测试条款：签订后付 30%，验收后付 70%。");
  // Moving from content to backdrop must not dismiss the draft.
  await page.mouse.move(900, 180);
  await page.mouse.down();
  await page.mouse.move(120, 180);
  await page.mouse.up();
  assert.equal(await page.getByRole("alertdialog").count(), 0);
  await page.locator(".platform-detail-drawer-backdrop").click({ position: { x: 120, y: 200 } });
  await page.getByRole("alertdialog").getByText("是否放弃修改", { exact: true }).waitFor();
  await page.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await drawer.getByLabel("合同名称", { exact: false }).inputValue(), "测试教学设备购销合同");
  await drawer.getByRole("button", { name: "保存合同", exact: true }).click();
  await drawer.getByRole("alert").getByText("合同编号已存在", { exact: true }).waitFor();
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), "true");
  assert.equal(await page.evaluate(() => document.activeElement.id), "contract-contractNo");
  assert.equal(await drawer.getByRole("combobox", { name: "合同类型", exact: true }).inputValue(), "采购合同");
  await basicTab.click();
  assert.equal(await drawer.getByLabel("合同金额（元）", { exact: false }).inputValue(), "128600.50");
  await attachmentsTab.click();
  await drawer.getByLabel("合同编号", { exact: false }).fill("HT-TEST-002");
  await drawer.getByRole("button", { name: "保存合同", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑合同", exact: true }).waitFor();
  assert.equal(records.length, 1);
  assert.equal(records[0].contractType, "purchase");
  assert.equal(records[0].opportunityId, "opportunity-1");
  assert.equal(records[0].orderId, "");
  assert.equal(records[0].amount, "128600.50");
  await attachmentsTab.click();
  await drawer.getByText("暂无合同附件", { exact: true }).waitFor();
  await page.screenshot({ path: `${artifacts}/attachments-1440x900.png` });
  await basicTab.click();
  await page.screenshot({ path: `${artifacts}/detail-1440x900.png` });
  await drawer.getByRole("button", { name: "编辑合同", exact: true }).click();
  // A stored CRM selection remains visible even before a new search finishes.
  await opportunityPicker.press("Escape");
  assert.equal(await opportunityPicker.inputValue(), "测试教学设备商机");
  await drawer.getByRole("combobox", { name: "合同状态", exact: true }).click();
  await page.getByRole("listbox", { name: "合同状态", exact: true }).getByRole("option", { name: "履行中", exact: true }).click();
  await drawer.getByRole("button", { name: "保存合同", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑合同", exact: true }).waitFor();
  await drawer.getByRole("button", { name: "关闭", exact: true }).click();
  await page.reload();
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: `${artifacts}/list-1440x900.png` });
  const tableRegion = page.getByRole("region", { name: "合同列表，可用左右方向键滚动" });
  await tableRegion.focus();
  await page.keyboard.press("ArrowRight");
  assert.ok(await tableRegion.evaluate(element => element.scrollLeft) > 0);
  await page.getByRole("searchbox", { name: "搜索合同", exact: true }).fill("不存在的合同");
  await page.getByText("没有符合筛选条件的合同").waitFor();
  assert.ok(page.url().includes("contract-q="));
  await page.getByRole("button", { name: "清空筛选", exact: true }).click();
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).waitFor();
  await page.getByRole("tab", { name: "已完成", exact: true }).click();
  await page.getByText("没有符合筛选条件的合同").waitFor();
  await page.getByRole("tab", { name: "全部合同", exact: true }).click();
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).waitFor();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出当前页", exact: true }).click();
  assert.equal((await downloadPromise).suggestedFilename(), "合同台账-当前页.csv");
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑合同", exact: true }).click();
  await drawer.getByLabel("合同名称", { exact: false }).fill("尚未保存的名称");
  // Browser navigation is owned by the host; it must suspend the detail drawer.
  await page.evaluate(() => { location.hash = "/orders"; });
  await page.getByRole("alertdialog").getByText("是否放弃修改", { exact: true }).waitFor();
  await page.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await drawer.getByLabel("合同名称", { exact: false }).inputValue(), "尚未保存的名称");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  await page.getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.getByRole("button", { name: "关闭", exact: true }).click();
  readOnly = true;
  await page.reload();
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "新增合同", exact: true }).count(), 0);
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).click();
  assert.equal(await drawer.getByRole("button", { name: "编辑合同", exact: true }).count(), 0);
  readOnly = false;
  await page.reload();
  await page.getByRole("button", { name: "测试教学设备购销合同", exact: true }).click();
  await drawer.getByRole("button", { name: "删除合同", exact: true }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "取消", exact: true }).click();
  assert.equal(records.length, 1);
  await drawer.getByRole("button", { name: "删除合同", exact: true }).click();
  await page.getByRole("button", { name: "确认删除", exact: true }).click();
  await page.getByText("暂无合同，录入第一份合同后即可在这里管理。").waitFor();
  assert.equal(records.length, 0);
  assert.deepEqual(problems, []);
  console.log("Contract management passed: CRUD, validation, failed-save drafts, cross-tab validation/focus, keyboard tabs, draft retention, CRM search/retry/clear/roundtrip, top placement, order-style layout, filters, URL state, export, permissions, drawer/backdrop and host navigation guards.");
} catch (error) {
  if (page) {
    await page.screenshot({ path: `${artifacts}/failure.png` });
    console.error({ alerts: await page.getByRole("alert").allTextContents(), opportunityQueries, problems });
  }
  throw error;
} finally { await browser.close(); }
