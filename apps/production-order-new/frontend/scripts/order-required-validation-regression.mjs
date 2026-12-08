import assert from "node:assert/strict";

import { chromium } from "playwright";

import {
  installPlatformApiMocks,
  TEST_PLATFORM_SESSION,
} from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_CUSTOMER,
  SMOKE_PRODUCT,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const viewport = { width: 1440, height: 900 };
const validationScreenshotPath = process.env.VALIDATION_SCREENSHOT_PATH || "";
const fulfillmentScreenshotPath = process.env.FULFILLMENT_SCREENSHOT_PATH || "";
const validationSummarySelector = "[data-ai-status='sales-order.validation-summary']";
const contractListPath = "/api/production-order-new/crm-parity/contracts";
const editContractId = "VALIDATION-CONTRACT-001";

const validContract = {
  id: editContractId,
  contractId: editContractId,
  opportunityId: "",
  opportunityName: "",
  name: "必填定位回归订单",
  projectName: "必填定位回归订单",
  customerId: SMOKE_CUSTOMER.id,
  customerName: SMOKE_CUSTOMER.name,
  customerFullName: SMOKE_CUSTOMER.fullName,
  customerBusinessInfo: {
    fullName: SMOKE_CUSTOMER.fullName,
    taxNumber: SMOKE_CUSTOMER.taxNumber,
    bankName: SMOKE_CUSTOMER.bankName,
    bankAccount: SMOKE_CUSTOMER.bankAccount,
  },
  buyerName: SMOKE_CUSTOMER.fullName,
  ownerUserId: TEST_PLATFORM_SESSION.actorUserId,
  owner: TEST_PLATFORM_SESSION.actorName,
  businessUserId: "alternate-smoke-user",
  businessUserName: "另一位验收用户",
  contractNo: "MJ-VALIDATION-001",
  contractType: "标准合同",
  signingDate: "2099-06-18",
  contractAmount: 240,
  sellerName: smokeData.crmCompanyEntityA.companyName,
  signingCompany: smokeData.crmCompanyEntityA.companyName,
  companyEntityId: String(smokeData.crmCompanyEntityA.id),
  companyBusinessInfo: {
    fullName: smokeData.crmCompanyEntityA.companyName,
    taxNumber: smokeData.crmCompanyEntityA.taxNumber,
    bankName: smokeData.crmCompanyEntityA.bankName,
    bankAccount: smokeData.crmCompanyEntityA.bankAccount,
  },
  productCount: 1,
  totalProductQuantity: 2,
  shippedProductQuantity: 0,
  remainingProductQuantity: 2,
  invoiceCompletedAmount: 0,
  paymentCompletedAmount: 0,
  expenseCompletedAmount: 0,
  contractLocked: false,
  splitLocked: false,
  archived: false,
  canEdit: true,
  canArchive: true,
  canUnarchive: false,
  updatedAt: "2099-06-18T09:00:00+08:00",
  productLines: [{
    id: "validation-line-1",
    productId: SMOKE_PRODUCT.id,
    kingdeeCode: SMOKE_PRODUCT.kingdeeCode,
    productName: SMOKE_PRODUCT.name,
    specModel: SMOKE_PRODUCT.specification,
    brandModel: SMOKE_PRODUCT.brand,
    unit: SMOKE_PRODUCT.unit,
    salePrice: 120,
    quantity: 2,
    taxRate: 13,
    remark: "",
  }],
  contractAttachment: [{
    id: "validation-attachment-1",
    name: "双方盖章版合同.pdf",
    size: 1024,
    uploadedAt: "2099-06-18T09:00:00+08:00",
  }],
  auxiliaryExpenses: [],
  splitProductLines: [],
  contractDetails: {
    projectInfo: { ...smokeData.crmProject, version: 1 },
    contractNo: "MJ-VALIDATION-001",
    buyerType: "终端用户",
    buyerSourceId: SMOKE_CUSTOMER.id,
    buyerName: SMOKE_CUSTOMER.fullName,
    buyerBusinessInfo: {
      fullName: SMOKE_CUSTOMER.fullName,
      taxNumber: SMOKE_CUSTOMER.taxNumber,
      bankName: SMOKE_CUSTOMER.bankName,
      bankAccount: SMOKE_CUSTOMER.bankAccount,
    },
    sellerBusinessInfo: {
      fullName: smokeData.crmCompanyEntityA.companyName,
      taxNumber: smokeData.crmCompanyEntityA.taxNumber,
      bankName: smokeData.crmCompanyEntityA.bankName,
      bankAccount: smokeData.crmCompanyEntityA.bankAccount,
    },
    warrantyStatus: "无",
    warrantyYears: "",
    productLines: [{
      id: "validation-line-1",
      productId: SMOKE_PRODUCT.id,
      kingdeeCode: SMOKE_PRODUCT.kingdeeCode,
      productName: SMOKE_PRODUCT.name,
      specModel: SMOKE_PRODUCT.specification,
      brandModel: SMOKE_PRODUCT.brand,
      unit: SMOKE_PRODUCT.unit,
      salePrice: 120,
      quantity: 2,
      taxRate: 13,
      remark: "",
    }],
    attachments: [{
      id: "validation-attachment-1",
      name: "双方盖章版合同.pdf",
      size: 1024,
      uploadedAt: "2099-06-18T09:00:00+08:00",
    }],
    payment: { mode: "standard", advancePercent: 30, manualTerm: "" },
    delivery: {
      date: "2099-07-18",
      standardLeadDays: 25,
      leadTimeText: "预付款到账后25天左右。",
      address: "杭州市自动化验收路 1 号，验收联系人，0571-88000000",
      packageRequirement: "标准包装",
      transportRequirement: "物流运输",
    },
    internal: { reviewNote: "", otherNote: "" },
  },
};

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const confirmationResult = await verifyIncompleteApplicationConfirmation();
  const editResult = await verifyEditValidation();
  const amountResult = await verifyManualAmount();
  const oldApiResult = await verifyOldAmountApi();
  const fulfillmentResult = await verifyFulfillmentText();
  const deliveryDefaultResult = await verifyOpportunityDeliveryDefault();
  const contractPreviewResult = await verifyContractPreviewRequirements();
  const lockedNumberResult = await verifyLockedNumberRequired();
  console.log(JSON.stringify({ ok: true, confirmationResult, editResult, amountResult, oldApiResult, fulfillmentResult, deliveryDefaultResult, contractPreviewResult, lockedNumberResult }));
} finally {
  await browser.close();
}

async function verifyIncompleteApplicationConfirmation() {
  const { page, context, writes, problems } = await createScenarioPage({
    record: { name: "未完善订单申请", projectName: "", bindOpportunity: null, ownerUserId: "", owner: "", businessUserId: "", businessUserName: "", buyerName: "", customerId: "", customerName: "", customerFullName: "", customerBusinessInfo: {}, productLines: [], application: { applicantUserId: TEST_PLATFORM_SESSION.userId, status: "submitted", draft: { bindOpportunity: null } } },
    details: { projectInfo: { ...validContract.contractDetails.projectInfo, customerId: "", customerName: "" }, buyerType: "", buyerSourceId: "", buyerName: "", buyerBusinessInfo: {}, productLines: [], delivery: { leadTimeText: "发货日期：客户进行预付款后25天内完成发货。", address: "" } },
  });
  try {
    await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
    await waitUntilReady(page);
    await page.getByRole("row", { name: "打开订单 未完善订单申请 详情", exact: true }).click();
    const drawer = orderDrawer(page);
    await drawer.waitFor();
    await drawer.getByRole("button", { name: "编辑", exact: true }).click();
    await drawer.locator('[data-field="name"] input').fill("");

    const bindingChoice = drawer.getByRole("radiogroup", { name: "是否绑定商机", exact: true });
    const bindYes = bindingChoice.getByRole("radio", { name: "是", exact: true });
    const bindNo = bindingChoice.getByRole("radio", { name: "否", exact: true });
    await bindingChoice.waitFor();
    assert.equal(await bindingChoice.getAttribute("aria-required"), "true");
    assert.equal(await bindYes.isChecked(), false, "incomplete applications must not assume yes");
    assert.equal(await bindNo.isChecked(), false, "incomplete applications must not assume no");
    await waitForSigningCompany(drawer);
    const saveButton = drawer.getByRole("button", { name: "保存", exact: true });
    assert.equal(await saveButton.isEnabled(), true, "Save must stay available so the missing bound opportunity can be explained inline");
    await saveButton.click();

    const boundSummary = drawer.locator(validationSummarySelector);
    await boundSummary.waitFor();
    await assertValidationSummary(boundSummary, drawer, ["是否绑定商机"]);
    assert.equal(await bindingChoice.getAttribute("aria-invalid"), "true");
    await assertFocusedAndCentered(page, "bindOpportunity");
    assert.equal(writes.length, 0, "an unanswered binding choice must block saving");
    if (validationScreenshotPath) await page.screenshot({ path: `${validationScreenshotPath}.choice.png` });
    await bindYes.press("Space");
    assert.equal(await bindYes.isChecked(), true);
    assert.notEqual(await bindingChoice.getAttribute("aria-invalid"), "true");
    await saveButton.click();
    await assertValidationSummary(boundSummary, drawer, ["绑定商机"]);
    const opportunityField = drawer.locator('[data-field="opportunityId"]');
    const opportunityCombobox = opportunityField.getByRole("combobox", { name: "绑定商机", exact: true });
    await assertInvalidCompositeField(
      opportunityField,
      opportunityCombobox,
      opportunityField.locator("[data-platform-picker-frame]"),
      "bound opportunity",
    );
    const boundPosition = await assertFocusedAndCentered(page, "opportunityId");
    assert.equal(writes.length, 0, "a missing bound opportunity must block confirmation saving");
    if (validationScreenshotPath) {
      await page.screenshot({ path: validationScreenshotPath, fullPage: false });
    }

    await bindYes.focus();
    await bindYes.press("ArrowRight");
    assert.equal(await bindNo.isChecked(), true, "keyboard selection must allow an explicit no");
    assert.equal(await bindYes.isChecked(), false, "the choices must be mutually exclusive");
    await opportunityField.waitFor({ state: "detached" });
    await boundSummary.evaluate(async (element) => {
      for (let frame = 0; frame < 60 && element.textContent?.includes("绑定商机"); frame += 1) {
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
    });
    assert.doesNotMatch(normalizedText(await boundSummary.textContent()), /绑定商机/, "disabling opportunity binding must remove only its resolved error from the remaining summary");

    const deliveryText = drawer.getByRole("textbox", { name: "发货日期", exact: true });
    assert.equal(await deliveryText.inputValue(), "发货日期：客户进行预付款后25天内完成发货。");
    await deliveryText.fill("");
    const first = await submitFromAttachmentTabAndAssertFirstError(page, drawer, {
      expectedSummaryLabels: [
        "项目名称",
        "业务员",
        "商务",
        "签订单位",
        "签订单位工商信息全称",
        "合同产品",
        "发货日期",
        "收货地址和收货人信息",
      ],
      assertCompleteForm: true,
    });
    assert.equal(writes.length, 0, "an incomplete application must not save confirmation details");

    const nameInput = drawer.locator('[data-field="name"] input');
    await nameInput.fill("已填写首个必填项");
    await assertFieldErrorCleared(nameInput, "the corrected project name");

    const second = await submitFromAttachmentTabAndAssertOwnerError(page, drawer);
    assert.equal(writes.length, 0, "advancing to the next missing field must still block confirmation saving");

    assert.deepEqual(problems, []);
    return {
      boundField: "opportunityId",
      boundPosition,
      firstField: first.fieldKey,
      firstPosition: first.position,
      secondField: second.fieldKey,
      secondPosition: second.position,
      writeRequests: writes.length,
    };
  } finally {
    await context.close();
  }
}

async function verifyEditValidation() {
  const { page, context, writes, problems } = await createScenarioPage();
  try {
    await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
    const ordersPage = await waitUntilReady(page);
    const row = ordersPage.getByRole("row", { name: `打开订单 ${validContract.name} 详情`, exact: true });
    await row.waitFor();
    await row.press("Enter");

    const drawer = orderDrawer(page);
    await drawer.waitFor();
    await drawer.getByRole("button", { name: "编辑", exact: true }).click();
    const bindingChoice = drawer.getByRole("radiogroup", { name: "是否绑定商机", exact: true });
    assert.equal(await bindingChoice.getByRole("radio", { name: validContract.opportunityId ? "是" : "否", exact: true }).isChecked(), true, "existing orders must retain their binding choice");
    const nameInput = drawer.locator('[data-field="name"] input');
    await nameInput.waitFor();
    const fulfillmentText = await assertFulfillmentTextFields(drawer);
    await nameInput.fill("");
    await drawer.getByRole("button", { name: "清除业务员", exact: true }).click();

    const first = await submitFromAttachmentTabAndAssertFirstError(page, drawer, {
      expectedSummaryLabels: ["项目名称", "业务员"],
      exactSummary: "还有必填项未填：项目名称、业务员",
    });
    assert.equal(writes.length, 0, "an invalid edited order must not issue a contract update request");

    await nameInput.fill("编辑订单首错已修复");
    await assertFieldErrorCleared(nameInput, "the corrected edited project name");
    const second = await submitFromAttachmentTabAndAssertOwnerError(page, drawer);
    assert.equal(writes.length, 0, "the remaining salesperson error must continue to block the update request");

    assert.deepEqual(problems, []);
    return {
      firstField: first.fieldKey,
      firstPosition: first.position,
      secondField: second.fieldKey,
      secondPosition: second.position,
      fulfillmentText,
      writeRequests: writes.length,
    };
  } finally {
    await context.close();
  }
}

async function openAmountEditor(page, stage = "订单确认") {
  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  const ordersPage = await waitUntilReady(page);
  await ordersPage.getByRole("row", { name: `打开订单 ${validContract.name} 详情`, exact: true }).press("Enter");
  const drawer = orderDrawer(page);
  await drawer.waitFor();
  assert.equal(await drawer.getByRole("textbox", { name: "合同金额", exact: true }).count(), 0, "read-only details must not expose an editable amount");
  if (stage !== "订单确认") await drawer.getByRole("tab", { name: stage, exact: true }).click();
  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  return { drawer, amount: drawer.getByRole("textbox", { name: "合同金额", exact: true }) };
}

async function verifyManualAmount() {
  let releaseWrite;
  const writeGate = new Promise((resolve) => { releaseWrite = resolve; });
  const { page, context, writes, problems } = await createScenarioPage({ manualAmounts: true, persistWrites: true, beforeWrite: () => writeGate });
  try {
    const { drawer, amount } = await openAmountEditor(page);
    assert.equal(await amount.inputValue(), "240.00");
    const quantity = drawer.getByLabel("第 1 行数量", { exact: true });
    await quantity.fill("3");
    assert.equal(await amount.inputValue(), "360.00", "unedited amount follows the product sum");
    for (const invalid of ["", "-1", "1.234", "abc", "1e6", "100000000000000"]) {
      await amount.fill(invalid);
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      await drawer.locator(validationSummarySelector).waitFor();
      assert.equal(await amount.getAttribute("aria-invalid"), "true");
      assert.equal(writes.length, 0, "invalid amounts must never reach the API");
      assert.equal(await amount.evaluate((element) => element === document.activeElement), true);
    }
    await amount.fill("315.50");
    await quantity.fill("4");
    assert.equal(await amount.inputValue(), "315.50", "product edits must retain the manual amount");
    await drawer.getByText("叁佰壹拾伍元伍角", { exact: true }).waitFor();
    const payment = drawer.getByRole("textbox", { name: "付款约定", exact: true });
    assert.match(await payment.inputValue(), /94.65.*220.85/);
    await payment.fill("签约后付20%，到货付50%，验收付25%，一年后付5%。");
    const quality = drawer.getByRole("textbox", { name: "质量与质保约定", exact: true });
    await quality.fill("按双方确认的参数验收。质保18个月，起算日为验收日。手工修改不得覆盖。");
    const productSum = drawer.getByText("产品合计（￥）：", { exact: true }).locator("..");
    assert.match(await productSum.textContent(), /480.00/);
    await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
    await page.getByRole("dialog", { name: "是否放弃修改", exact: true }).getByRole("button", { name: "继续编辑", exact: true }).click();
    assert.equal(await amount.inputValue(), "315.50");
    await amount.scrollIntoViewIfNeeded();
    if (process.env.AMOUNT_SCREENSHOT_PATH) await page.screenshot({ path: process.env.AMOUNT_SCREENSHOT_PATH });
    const saveRequest = page.waitForRequest((request) => request.method() === "PUT" && request.url().includes(editContractId));
    await drawer.getByRole("button", { name: "保存", exact: true }).click();
    await saveRequest;
    assert.equal(await amount.isDisabled(), true, "saving must disable amount edits");
    assert.equal(await payment.isDisabled(), true);
    assert.equal(await quality.isDisabled(), true);
    assert.equal(await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).isDisabled(), true);
    releaseWrite();
    await amount.waitFor({ state: "detached" });
    assert.equal(writes.length, 1);
    assert.equal(writes[0].payload.contractAmount, 315.5);
    assert.equal(writes[0].payload.contractDetails.contractAmountOverride, "315.50");
    assert.equal(writes[0].payload.contractDetails.amountUppercase, "叁佰壹拾伍元伍角");
    assert.equal(writes[0].payload.productLines[0].quantity, 4);
    assert.equal(writes[0].payload.contractDetails.payment.mode, "manual");
    assert.equal(writes[0].payload.contractDetails.payment.manualTerm, "签约后付20%，到货付50%，验收付25%，一年后付5%。");
    assert.match(writes[0].payload.contractDetails.sectionOverrides.section2, /质保18个月/);
    await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
    await page.reload({ waitUntil: "load" });
    await openAmountEditor(page);
    assert.equal(await amount.inputValue(), "315.50", "manual amount must survive a fresh detail load");
    await quantity.fill("5");
    assert.equal(await amount.inputValue(), "315.50");
    assert.equal(await payment.inputValue(), "签约后付20%，到货付50%，验收付25%，一年后付5%。");
    assert.match(await quality.inputValue(), /质保18个月/);
    assert.deepEqual(problems, []);
    return { savedAmount: 315.5, productSum: 480, reloadedAmount: await amount.inputValue() };
  } finally {
    releaseWrite();
    await context.close();
  }
}

async function verifyFulfillmentText() {
  const scenarios = [
    {},
    { sectionOverrides: { section2: "原质量保证：质保五年，年度巡检一次。", section3: "原第三条：验收后全额支付，单独约定开票时间。", section4: "原第四条：分两批发货，地址以书面通知为准。", section5: "原第五条特别责任。" } },
  ];
  for (const details of scenarios) {
    const { page, context, writes, problems } = await createScenarioPage({ manualAmounts: true, persistWrites: true, details });
    try {
      const { drawer } = await openAmountEditor(page);
      const quality = drawer.getByRole("textbox", { name: "质量与质保约定", exact: true });
      const payment = drawer.getByRole("textbox", { name: "付款约定", exact: true });
      const full = Boolean(details.sectionOverrides);
      if (full) {
        assert.equal(await quality.inputValue(), details.sectionOverrides.section2);
        assert.equal(await payment.inputValue(), details.sectionOverrides.section3);
        assert.equal(await drawer.getByRole("textbox", { name: "交货与验收约定", exact: true }).inputValue(), details.sectionOverrides.section4);
        assert.equal(await drawer.getByRole("textbox", { name: "发货日期", exact: true }).count(), 0);
      }
      await quality.fill("");
      await payment.fill("");
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      assert.match(await drawer.locator(validationSummarySelector).textContent(), /质量与质保约定.*付款约定/);
      assert.equal(await quality.getAttribute("aria-invalid"), "true");
      assert.equal(await payment.getAttribute("aria-invalid"), "true");
      assert.equal(writes.length, 0);
      await quality.fill("质量和服务按签署的参数执行。保修期限18个月，按验收日计算。");
      await payment.fill("不分预付款和尾款，验收合格后一次结清。");
      const qualityText = await quality.inputValue();
      const paymentText = await payment.inputValue();
      if (fulfillmentScreenshotPath && !full) await page.screenshot({ path: fulfillmentScreenshotPath });
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      await quality.waitFor({ state: "detached" });
      assert.equal(writes.length, 1);
      await drawer.getByRole("tab", { name: "合同录入", exact: true }).click();
      const pdfs = [];
      await page.route(/\/pdf-preview$/, async route => {
        pdfs.push(route.request().postDataJSON());
        return fulfillJson(route, { previewUrl: "/mock-contract.pdf", filename: "合同.pdf" });
      });
      await page.route("**/mock-contract.pdf", route => route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4\n%%EOF" }));
      await drawer.getByRole("button", { name: "合同预览", exact: true }).click();
      const preview = page.getByRole("dialog", { name: "合同.pdf", exact: true });
      await preview.waitFor();
      assert.equal(pdfs.length, 1);
      assert.equal(pdfs[0].contractDetails.sectionOverrides.section2, qualityText);
      assert.equal(full ? pdfs[0].contractDetails.sectionOverrides.section3 : pdfs[0].contractDetails.payment.manualTerm, paymentText);
      await preview.getByRole("button", { name: "关闭预览", exact: true }).click();
      assert.deepEqual(writes[0].payload.contractDetails.sectionOverrides, pdfs[0].contractDetails.sectionOverrides);
      if (full) {
        assert.equal(writes[0].payload.contractDetails.sectionOverrides.section4, details.sectionOverrides.section4);
        assert.equal(writes[0].payload.contractDetails.sectionOverrides.section5, details.sectionOverrides.section5);
      }
      assert.deepEqual(problems, []);
    } finally { await context.close(); }
  }
  return { plainText: true, legacyTextRetained: true, emptyTextRejected: true, previewMatchesSave: true };
}

async function verifyContractPreviewRequirements() {
  const { page, context, writes, problems } = await createScenarioPage({
    persistWrites: true, details: { attachments: [] }, record: { contractAttachment: [], orderReviewVerified: true, contractLocked: true, canEditOrderContracts: true },
  });
  try {
    const { drawer } = await openAmountEditor(page, "合同录入");
    const section = drawer.getByRole("region", { name: "合同信息", exact: true });
    const number = section.getByRole("textbox", { name: "合同编号", exact: true });
    const preview = section.getByRole("button", { name: "合同预览", exact: true });
    const exported = section.getByRole("button", { name: "导出合同", exact: true });
    await preview.waitFor();
    assert.equal(await preview.isEnabled(), true, "signed attachments must not be required to preview");
    assert.equal(await number.getAttribute("aria-required"), "true");
    assert.equal(await section.getByText("暂无合同附件", { exact: true }).count(), 1);
    const order = await section.evaluate(element => {
      const bounds = key => element.querySelector(`[data-field="${key}"]`).getBoundingClientRect();
      return { number: bounds("contractNo").bottom, type: bounds("contractType").top,
        typeBottom: bounds("contractType").bottom, attachments: bounds("attachments").top };
    });
    assert.ok(order.number <= order.type && order.typeBottom <= order.attachments,
      "one contract section must put number above type and attachments");
    await number.fill("   ");
    await preview.waitFor({ state: "detached" });
    assert.equal(await exported.count(), 0);
    await drawer.getByRole("button", { name: "保存", exact: true }).click();
    await assertValidationSummary(drawer.locator(validationSummarySelector), drawer, ["合同编号"], "还有必填项未填：合同编号");
    assert.equal(await number.getAttribute("aria-invalid"), "true");
    await assertFocusedAndCentered(page, "contractNo");
    assert.equal(writes.length, 0);
    if (process.env.CONTRACT_SECTION_SCREENSHOT) await page.screenshot({ path: `${process.env.CONTRACT_SECTION_SCREENSHOT}-incomplete.png` });
    await number.fill("MJ-READY-002");
    await preview.waitFor();
    assert.notEqual(await number.getAttribute("aria-invalid"), "true");
    assert.equal(await drawer.locator('[data-ai-contract-workspace-panel="basic"]').count(), 0, "contract entry must not duplicate order fields");
    await section.getByRole("button", { name: "非标合同", exact: true }).click();
    await preview.waitFor({ state: "detached" });
    await section.getByRole("button", { name: "标准合同", exact: true }).click();
    await preview.waitFor();
    const pdfs = [];
    await page.route(/\/pdf-preview$/, async route => {
      pdfs.push(route.request().postDataJSON());
      return fulfillJson(route, { previewUrl: "/mock-contract.pdf", filename: "编号必填验收.pdf" });
    });
    await page.route("**/mock-contract.pdf", route => route.fulfill({ contentType: "application/pdf", body: "%PDF-1.4\n%%EOF" }));
    await preview.click();
    const dialog = page.getByRole("dialog", { name: "编号必填验收.pdf", exact: true });
    await dialog.waitFor();
    assert.equal(pdfs.length, 1);
    assert.equal(pdfs[0].contractDetails.contractNo, "MJ-READY-002");
    await dialog.getByRole("button", { name: "关闭预览", exact: true }).click();
    if (process.env.CONTRACT_SECTION_SCREENSHOT) {
      await section.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${process.env.CONTRACT_SECTION_SCREENSHOT}-ready.png` });
      await page.setViewportSize({ width: 1024, height: 768 });
      await section.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${process.env.CONTRACT_SECTION_SCREENSHOT}-1024.png` });
      await page.setViewportSize(viewport);
    }
    await drawer.getByRole("button", { name: "保存", exact: true }).click();
    await drawer.getByRole("button", { name: "保存", exact: true }).waitFor({ state: "detached" });
    await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();
    assert.equal(await number.inputValue(), "MJ-READY-002", "the saved contract number must be reflected in the inline editor");
    assert.equal(await section.getByRole("button", { name: "保存合同编号", exact: true }).isDisabled(), true, "the inline contract number must have no unsaved change after saving");
    assert.equal(writes.length, 1);
    assert.equal(writes[0].payload.contractNo, "MJ-READY-002");
    assert.equal(writes[0].payload.action, "save_contract_info");
    assert.equal(Object.hasOwn(writes[0].payload, "productLines"), false);
    await preview.waitFor();
    if (process.env.CONTRACT_SECTION_SCREENSHOT) {
      await section.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${process.env.CONTRACT_SECTION_SCREENSHOT}-view.png` });
    }
    assert.deepEqual(problems, []);
    return { merged: true, numberRequired: true, incompletePreviewHidden: true, pdfUsesCurrentNumber: true, attachmentsOptional: true };
  } finally { await context.close(); }
}

async function verifyLockedNumberRequired() {
  const { page, context, writes, problems } = await createScenarioPage({ record: { contractLocked: true } });
  try {
    await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
    const ordersPage = await waitUntilReady(page);
    await ordersPage.getByRole("row", { name: `打开订单 ${validContract.name} 详情`, exact: true }).press("Enter");
    const drawer = orderDrawer(page);
    await drawer.getByRole("tab", { name: "合同录入", exact: true }).click();
    const number = drawer.getByRole("textbox", { name: "合同编号", exact: true });
    const preview = drawer.getByRole("button", { name: "合同预览", exact: true });
    await number.fill("");
    await preview.waitFor({ state: "detached" });
    await drawer.getByRole("button", { name: "保存合同编号", exact: true }).click();
    assert.equal(writes.length, 0);
    assert.equal(await number.getAttribute("aria-invalid"), "true");
    assert.equal(await number.evaluate(element => element === document.activeElement), true);
    await drawer.getByRole("alert").filter({ hasText: "请填写合同编号" }).waitFor();
    await number.press("Escape");
    assert.equal(await number.inputValue(), validContract.contractNo);
    assert.notEqual(await number.getAttribute("aria-invalid"), "true");
    await preview.waitFor();
    assert.deepEqual(problems, []);
    return { emptyInlineSaveRejected: true, escapeRestoresNumberAndPreview: true };
  } finally { await context.close(); }
}

async function verifyOpportunityDeliveryDefault() {
  const defaultText = "发货日期：客户进行预付款后25天内完成发货。";
  for (const sourceText of ["", null, "双方确认后分两批发货。 "]) {
    const { page, context, writes, problems } = await createScenarioPage({ manualAmounts: true, persistWrites: true });
    try {
      const opportunity = {
        ...structuredClone(validContract),
        id: "DELIVERY-DEFAULT-OPPORTUNITY", name: "商机发货默认值验收", ourAmount: 240,
        projectTime: "2099-06", orderType: "产品销售",
      };
      opportunity.contractDetails.delivery = {
        ...opportunity.contractDetails.delivery, date: "", standardLeadDays: "", leadTimeText: sourceText,
      };
      await page.route(/\/api\/production-order-new\/crm-parity\/opportunities(?:[/?]|$)/, route => {
        const path = new URL(route.request().url()).pathname;
        return fulfillJson(route, path.endsWith("/solution-products") ? { products: [] }
          : path.endsWith("/opportunities") ? { items: [opportunity] } : { item: opportunity });
      });
      await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
      await waitUntilReady(page);
      await page.getByRole("button", { name: "订单申请", exact: true }).click();
      const drawer = orderDrawer(page);
      await drawer.getByRole("radio", { name: "是", exact: true }).check();
      await drawer.getByRole("combobox", { name: "绑定商机", exact: true }).click();
      await page.getByRole("option", { name: new RegExp(opportunity.name) }).click();
      await page.waitForFunction(name => document.querySelector('[data-field="name"] input')?.value === name, opportunity.name);
      const delivery = drawer.getByRole("textbox", { name: "发货日期", exact: true });
      const expected = sourceText || defaultText;
      assert.equal(await delivery.inputValue(), expected);
      assert.equal(await drawer.getByRole("textbox", { name: "合同编号", exact: true }).count(), 0);
      assert.equal(await drawer.getByText("对应合同第二条，可直接填写不质保、质保期限及具体服务约定。", { exact: true }).count(), 0);
      assert.equal(await drawer.getByText(/对应合同第三条的付款方式/).count(), 0);
      await drawer.getByRole("textbox", { name: "合同金额", exact: true }).fill("240.00");
      assert.equal(await delivery.inputValue(), expected, "unrelated updates retain the initialized text");
      if (process.env.DELIVERY_DEFAULT_SCREENSHOT && sourceText === "") {
        await drawer.locator('.fulfillment-section').evaluate(element => element.scrollIntoView({ block: "start", behavior: "instant" }));
        await page.screenshot({ path: process.env.DELIVERY_DEFAULT_SCREENSHOT });
      }
      await delivery.fill("");
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      await delivery.waitFor({ state: "detached" });
      assert.equal(writes.length, 1);
      assert.equal(writes[0].path, "/api/production-order-new/order-applications");
      assert.equal(writes[0].payload.contractDetails.delivery.leadTimeText, "", "an application may preserve intentionally cleared fulfillment text");
      await drawer.getByRole("button", { name: "编辑", exact: true }).click();
      assert.equal(await delivery.inputValue(), "");
      const edited = "客户书面确认后40天内分批发货。";
      await delivery.fill(edited);
      await drawer.getByRole("textbox", { name: "内部补充说明", exact: true }).fill("修改发货文字后继续填写");
      assert.equal(await delivery.inputValue(), edited);
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      await delivery.waitFor({ state: "detached" });
      assert.equal(writes.length, 2);
      assert.equal(writes[1].payload.contractDetails.delivery.leadTimeText, edited);
      assert.deepEqual(problems, []);
    } finally { await context.close(); }
  }
  return { emptySourceDefaulted: true, existingTextRetained: true, manualEditSaved: true, clearedApplicationTextPreserved: true };
}

async function verifyOldAmountApi() {
  const { page, context, writes, problems } = await createScenarioPage();
  try {
    const { drawer, amount } = await openAmountEditor(page);
    await amount.fill("315.50");
    await drawer.getByRole("button", { name: "保存", exact: true }).click();
    await drawer.getByText(/手动合同金额功能尚未发布/).waitFor();
    assert.equal(writes.length, 0, "an older API must not silently overwrite the manual amount");
    assert.equal(await amount.inputValue(), "315.50", "the draft remains available after the compatibility error");
    assert.equal(await amount.isDisabled(), false);
    assert.deepEqual(problems, []);
    return { writes: writes.length, draftPreserved: true };
  } finally {
    await context.close();
  }
}

async function assertFulfillmentTextFields(drawer) {
  const payment = drawer.getByRole("textbox", { name: "付款约定", exact: true });
  const quality = drawer.getByRole("textbox", { name: "质量与质保约定", exact: true });
  await payment.scrollIntoViewIfNeeded();
  assert.match(await payment.inputValue(), /30%.*70%/);
  assert.ok(await quality.inputValue());
  assert.equal(await drawer.getByRole("spinbutton", { name: "预付款比例", exact: true }).count(), 0);
  assert.equal(await drawer.getByRole("button", { name: "修改合同", exact: true }).count(), 0);
  if (fulfillmentScreenshotPath) await drawer.page().screenshot({ path: fulfillmentScreenshotPath });
  return { payment: await payment.inputValue(), quality: await quality.inputValue() };
}

async function submitFromAttachmentTabAndAssertFirstError(page, drawer, {
  expectedSummaryLabels,
  exactSummary = "",
  assertCompleteForm = false,
}) {
  await moveAwayFromBasicInformation(drawer);
  await drawer.getByRole("button", { name: "保存", exact: true }).click();

  const summary = drawer.locator(validationSummarySelector);
  await summary.waitFor();
  await assertValidationSummary(summary, drawer, expectedSummaryLabels, exactSummary);
  await assertCombinedFormVisible(drawer);

  const nameField = drawer.locator('[data-field="name"]');
  const nameInput = nameField.locator("input");
  const ownerField = drawer.locator('[data-field="ownerUserId"]');
  await assertInvalidField(nameField, nameInput, "project name");
  await assertInvalidCompositeField(ownerField, ownerField.getByRole("combobox", { name: "业务员", exact: true }), ownerField.locator("[data-platform-picker-frame]"), "salesperson");
  if (assertCompleteForm) await assertCompleteCreateFormErrorState(drawer);
  const position = await assertFocusedAndCentered(page, "name");

  return { fieldKey: "name", position };
}

async function submitFromAttachmentTabAndAssertOwnerError(page, drawer) {
  await moveAwayFromBasicInformation(drawer);
  await drawer.getByRole("button", { name: "保存", exact: true }).click();

  const summary = drawer.locator(validationSummarySelector);
  await summary.waitFor();
  const text = normalizedText(await summary.textContent());
  assert.match(text, /^还有必填项未填：/);
  assert.match(text, /业务员/, "the next summary must retain the unresolved salesperson error");
  assert.doesNotMatch(text, /项目名称/, "the corrected project name must leave the validation summary");
  await assertCombinedFormVisible(drawer);

  const nameInput = drawer.locator('[data-field="name"] input');
  const ownerField = drawer.locator('[data-field="ownerUserId"]');
  await assertFieldErrorCleared(nameInput, "the project name after the next validation attempt");
  await assertInvalidCompositeField(ownerField, ownerField.getByRole("combobox", { name: "业务员", exact: true }), ownerField.locator("[data-platform-picker-frame]"), "salesperson");
  const position = await assertFocusedAndCentered(page, "ownerUserId");

  return { fieldKey: "ownerUserId", position };
}

async function moveAwayFromBasicInformation(drawer) {
  await drawer.locator('[data-ai-contract-workspace-panel="basic"]').scrollIntoViewIfNeeded();
  const body = drawer.locator('[data-ai-component="sales-order-detail-stage-body"]');
  await body.evaluate((element) => element.scrollTo({ top: element.scrollHeight, behavior: "auto" }));
}

async function assertValidationSummary(summary, drawer, expectedLabels, exactSummary) {
  assert.equal(await summary.getAttribute("role"), "alert", "the validation summary must be announced as an alert");
  const summaryText = normalizedText(await summary.textContent());
  assert.match(summaryText, /^还有必填项未填：/, "the top error box must identify the complete required-field summary");
  if (exactSummary) assert.equal(summaryText, exactSummary, "the summary must list every and only unresolved field");
  for (const label of expectedLabels) {
    assert.ok(summaryText.includes(label), `the validation summary must include ${label}`);
  }

  const visual = await summary.evaluate((element) => {
    const rgb = (color) => {
      const canvas = document.createElement("canvas");
      canvas.width = 1;
      canvas.height = 1;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.fillStyle = color;
      context.fillRect(0, 0, 1, 1);
      return [...context.getImageData(0, 0, 1, 1).data.slice(0, 3)];
    };
    const style = getComputedStyle(element);
    const box = element.getBoundingClientRect();
    const body = element.parentElement?.querySelector('[data-ai-component="sales-order-detail-stage-body"]')?.getBoundingClientRect();
    return {
      backgroundColor: style.backgroundColor,
      backgroundRgb: rgb(style.backgroundColor),
      borderColor: style.borderTopColor,
      borderRgb: rgb(style.borderTopColor),
      color: style.color,
      textRgb: rgb(style.color),
      bottom: box.bottom,
      bodyTop: body?.top ?? Number.NaN,
    };
  });
  assert.ok(isRedTint(visual.backgroundColor) || isRedTint(visual.backgroundRgb), `the validation summary needs a red-tinted background, got ${visual.backgroundColor}`);
  assert.ok(isRedTint(visual.borderColor) || isRedTint(visual.borderRgb), `the validation summary needs a red border, got ${visual.borderColor}`);
  assert.ok(isRedTint(visual.color) || isRedTint(visual.textRgb), `the validation summary needs red text, got ${visual.color}`);
  assert.ok(visual.bottom <= visual.bodyTop + 2, "the validation summary must stay above the scrollable form body");
  assert.equal(await summary.isVisible(), true, "the top validation summary must remain visible");
  assert.equal(await drawer.locator(validationSummarySelector).count(), 1, "the drawer must expose one unambiguous validation summary");
}

async function assertCombinedFormVisible(drawer) {
  assert.equal(await drawer.getByRole("tablist", { name: "合同信息页签", exact: true }).count(), 0);
  for (const section of ['basic']) {
    assert.equal(await drawer.locator(`[data-ai-contract-workspace-panel="${section}"]`).isVisible(), true,
      "validation keeps order information visible");
  }
  assert.equal(await drawer.locator('[data-ai-contract-workspace-panel="attachments"]').count(), 0);
}

async function assertInvalidField(field, control, label) {
  await control.waitFor();
  assert.equal(await control.getAttribute("aria-invalid"), "true", `${label} must expose its invalid state programmatically`);
  await assertRedSurface(control, label);
  assert.equal(await field.isVisible(), true, `${label} error field must be visible`);
}

async function assertInvalidCompositeField(field, control, visualSurface, label) {
  await control.waitFor();
  assert.equal(await control.getAttribute("aria-invalid"), "true", `${label} combobox must expose its invalid state programmatically`);
  await assertRedSurface(visualSurface, label);
  assert.equal(await field.isVisible(), true, `${label} composite field must be visible`);
}

async function assertRedSurface(surface, label) {
  await surface.waitFor();
  const visual = await surface.evaluate((element) => {
    const canvas = document.createElement("canvas");
    canvas.width = 1;
    canvas.height = 1;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    const style = getComputedStyle(element);
    context.fillStyle = style.borderTopColor;
    context.fillRect(0, 0, 1, 1);
    return {
      borderColor: style.borderTopColor,
      borderRgb: [...context.getImageData(0, 0, 1, 1).data.slice(0, 3)],
      boxShadow: style.boxShadow,
    };
  });
  assert.ok(
    isRedTint(visual.borderColor) || isRedTint(visual.borderRgb),
    `${label} must have a visible red error treatment, got border ${visual.borderColor} (${visual.borderRgb.join(",")}) and shadow ${visual.boxShadow}`,
  );
}

async function assertCompleteCreateFormErrorState(drawer) {
  const ownerField = drawer.locator('[data-field="ownerUserId"]');
  await assertInvalidCompositeField(
    ownerField,
    ownerField.getByRole("combobox", { name: "业务员", exact: true }),
    ownerField.locator("[data-platform-picker-frame]"),
    "salesperson",
  );

  const businessField = drawer.locator('[data-field="businessUserId"]');
  await assertInvalidCompositeField(
    businessField,
    businessField.getByRole("combobox", { name: "商务", exact: true }),
    businessField.locator("[data-platform-picker-frame]"),
    "business owner",
  );

  const buyerField = drawer.locator('[data-field="buyerName"]');
  const buyerCombobox = buyerField.getByRole("combobox", { name: "签订单位", exact: true });
  await assertInvalidCompositeField(buyerField, buyerCombobox, buyerField.locator("[data-platform-picker-frame]"), "buyer picker");

  const productsField = drawer.locator('[data-field="productLines"]');
  assert.equal(await productsField.getByText(/暂无合同产品/).count(), 1, "the red product section must represent an empty product list");
  await assertRedSurface(productsField, "empty contract product section");

  const leadTimeField = drawer.locator('[data-field="delivery.leadTimeText"]');
  await assertInvalidField(
    leadTimeField,
    leadTimeField.getByRole("textbox", { name: "发货日期", exact: true }),
    "standard lead time",
  );

  const deliveryAddressField = drawer.locator('[data-field="delivery.address"]');
  await assertInvalidField(
    deliveryAddressField,
    deliveryAddressField.getByRole("textbox", { name: "收货地址和收货人信息", exact: true }),
    "delivery address and recipient",
  );
}

async function assertFieldErrorCleared(control, label) {
  await control.evaluate(async (element) => {
    for (let frame = 0; frame < 30 && element.getAttribute("aria-invalid") === "true"; frame += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.notEqual(await control.getAttribute("aria-invalid"), "true", `${label} must clear its stale invalid state as soon as it is corrected`);
}

async function assertFocusedAndCentered(page, fieldKey) {
  await page.waitForFunction((key) => {
    const field = document.querySelector(`aside[role="dialog"] [data-field="${key}"]`);
    const body = document.querySelector('aside[role="dialog"] [data-ai-component="sales-order-detail-stage-body"]');
    if (!field || !body || !field.contains(document.activeElement)) return false;
    const fieldRect = field.getBoundingClientRect();
    const bodyRect = body.getBoundingClientRect();
    const relativeCenter = (fieldRect.top + fieldRect.height / 2 - bodyRect.top) / bodyRect.height;
    return fieldRect.top >= bodyRect.top - 1
      && fieldRect.bottom <= bodyRect.bottom + 1
      && (relativeCenter >= 0.18 || body.scrollTop <= 1)
      && relativeCenter <= 0.72;
  }, fieldKey);

  const metrics = await page.locator(`aside[role="dialog"] [data-field="${fieldKey}"]`).evaluate((field) => {
    const body = field.closest('aside[role="dialog"]')?.querySelector('[data-ai-component="sales-order-detail-stage-body"]');
    const fieldRect = field.getBoundingClientRect();
    const bodyRect = body.getBoundingClientRect();
    return {
      focused: field.contains(document.activeElement),
      visible: fieldRect.top >= bodyRect.top - 1 && fieldRect.bottom <= bodyRect.bottom + 1,
      relativeCenter: Number(((fieldRect.top + fieldRect.height / 2 - bodyRect.top) / bodyRect.height).toFixed(3)),
      scrollTop: Math.round(body.scrollTop),
    };
  });
  assert.equal(metrics.focused, true, `${fieldKey} must receive focus after validation`);
  assert.equal(metrics.visible, true, `${fieldKey} must be fully visible in the drawer body`);
  assert.ok(
    (metrics.relativeCenter >= 0.18 || metrics.scrollTop <= 1) && metrics.relativeCenter <= 0.72,
    `${fieldKey} should be positioned in the drawer's central viewing band, got ${metrics.relativeCenter}`,
  );
  return metrics;
}

async function waitForSigningCompany(drawer) {
  const signingCompany = drawer.getByRole("combobox", { name: "我方公司", exact: true });
  await signingCompany.waitFor();
  await signingCompany.evaluate(async (element) => {
    for (let frame = 0; frame < 180 && !String(element.value || "").trim(); frame += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.ok(String(await signingCompany.inputValue()).trim(), "the default company entity must settle before testing user-entered required fields");
}

async function createScenarioPage({ manualAmounts = false, persistWrites = false, beforeWrite = async () => {}, details = {}, record = {} } = {}) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const problems = [];
  const writes = [];
  let storedContract = { ...structuredClone(validContract), ...record };
  Object.assign(storedContract.contractDetails, details);

  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route(url => url.pathname.startsWith('/api/production-order-new/order-applications'), async route => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path === '/api/production-order-new/order-applications/directory') return route.fallback();
    if (request.method() === 'GET') return fulfillJson(route, { canApply: true, canEnter: true, handlers: [], capabilities: { applicationFullDraft: true } });
    const payload = request.postDataJSON();
    writes.push({ method: request.method(), path, payload });
    storedContract = { ...storedContract, ...payload, name: payload.projectName || '', projectName: payload.projectName || '', canEditApplication: true, canEnterOrder: true, contractDetails: { ...payload.contractDetails, productLines: payload.productLines }, application: { applicantUserId: TEST_PLATFORM_SESSION.userId, status: 'submitted', draft: structuredClone(payload) } };
    return fulfillJson(route, { ok: true, item: structuredClone(storedContract) }, request.method() === 'POST' ? 201 : 200);
  });
  await page.route(/\/api\/production-order-new\/crm-parity\/contracts(?:\/[^/?]+)?(?:\?.*)?$/, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    if (request.method() === "GET" && path === contractListPath) {
      return fulfillJson(route, { ok: true, items: [structuredClone(storedContract)], total: 1, page: 1, pageSize: 20, totalPages: 1, capabilities: { manualContractAmount: manualAmounts, orderProjectInfo: true } });
    }
    if (request.method() === "GET" && path === `${contractListPath}/${editContractId}`) {
      return fulfillJson(route, { ok: true, item: structuredClone(storedContract) });
    }
    if (request.method() !== "GET") {
      const payload = request.postDataJSON();
      writes.push({ method: request.method(), path, payload });
      await beforeWrite();
      if (persistWrites) storedContract = {
        ...storedContract, ...payload,
        contractDetails: { ...storedContract.contractDetails, ...payload.contractDetails, productLines: payload.productLines ?? storedContract.contractDetails.productLines, contractNo: payload.contractNo ?? storedContract.contractNo },
      };
      return fulfillJson(route, { ok: true, item: structuredClone(storedContract) });
    }
    return route.fallback();
  });

  await page.route("**/api/production-order-new/sales-orders/*/execution", route => fulfillJson(route, { item: { contracts: [], canManage: false, history: [], completionBlockers: [] } }));
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => {
    // Closing the embedded PDF cancels its in-flight document request.
    if (request.url().endsWith('/mock-contract.pdf') && request.failure()?.errorText === 'net::ERR_ABORTED') return;
    problems.push(`requestfailed: ${request.method()} ${request.url()} ${request.failure()?.errorText}`);
  });

  return { page, context, writes, problems };
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const ordersPage = page.locator('[data-crm-parity-page="orders"]');
  await ordersPage.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  await ordersPage.locator(".order-list-table").waitFor();
  return ordersPage;
}

function orderDrawer(page) {
  return page.locator("aside[role='dialog'][aria-labelledby='order-drawer-title']");
}

function normalizedText(value) {
  return String(value || "").replace(/\s+/g, " ").trim();
}

function isRedTint(color) {
  const serialized = String(color || "").trim();
  const oklch = serialized.match(/^oklch\(\s*[\d.]+(?:%?)\s+([\d.]+)\s+([\d.]+)/i);
  if (oklch) {
    const chroma = Number(oklch[1]);
    const hue = Number(oklch[2]) % 360;
    return chroma >= 0.005 && (hue <= 45 || hue >= 330);
  }
  const channels = Array.isArray(color)
    ? color
    : serialized.match(/[\d.]+/g)?.slice(0, 3).map(Number) || [];
  return channels.length === 3 && channels[0] >= channels[1] + 5 && channels[0] >= channels[2] + 5;
}

async function fulfillJson(route, body, status = 200) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}
