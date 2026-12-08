import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  SMOKE_CUSTOMER,
  SMOKE_PRODUCT,
  installProductionOrderMocks,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir = process.env.ORDER_DEMAND_SCREENSHOT_DIR || "";
const browser = await chromium.launch({ headless: true, executablePath });
const DELIVERY_FIELD_LABELS = [
  "交货日期",
  "标准货期",
  "交货时间说明",
  "收货地址和收货人信息",
  "包装要求",
  "运输要求",
];
const REMOVED_DELIVERY_FIELD_LABELS = [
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
const FIXED_FEE_NAMES = ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"];
const SALES_DELIVERY_VALUES = Object.freeze({
  date: "2026-10-31",
  leadTimeText: "预付款到账后 25 日内交货",
  address: "杭州市客户 A 新路 99 号；收货人：客户 A 联系人；电话：0571-81000001",
  packageRequirement: "防潮木箱包装",
  transportRequirement: "整车运输，提前一天联系收货人",
});
const SALES_INTERNAL_VALUES = Object.freeze({
  reviewNote: "交付节点已与客户确认",
  supplierPayment: "其余事项以双方书面确认为准",
});
const CUSTOMER_BUSINESS_FIELDS = [
  { key: "fullName", label: "客户全称", ai: "crm-customer-business-full-name" },
  { key: "taxNumber", label: "税号", ai: "crm-customer-business-tax-number" },
  { key: "bankName", label: "开户行", ai: "crm-customer-business-bank-name" },
  { key: "bankAccount", label: "账号", ai: "crm-customer-business-bank-account" },
  { key: "businessAddress", label: "地址", ai: "crm-customer-business-address" },
  { key: "businessPhone", label: "电话", ai: "crm-customer-business-phone" },
];
const EMPTY_CUSTOMER_BUSINESS = Object.freeze(Object.fromEntries(CUSTOMER_BUSINESS_FIELDS.map((field) => [field.key, ""])));
const DRAFT_CUSTOMER_A = Object.freeze({
  ...SMOKE_CUSTOMER,
  fullName: "自动化 CRM 客户列表摘要",
  taxNumber: "LIST-TAX-A",
  bankName: "列表银行",
  bankAccount: "LIST-ACCOUNT-A",
  contact: "客户 A 联系人",
  contactName: "客户 A 联系人",
  phone: "0571-81000001",
  address: "杭州市客户 A 路 1 号",
  businessAddress: "列表客户 A 地址",
  businessPhone: "0571-81000000",
});
const DRAFT_CUSTOMER_A_DETAIL = Object.freeze({
  ...DRAFT_CUSTOMER_A,
  fullName: "自动化 CRM 客户 A 有限公司",
  taxNumber: "91330100DETAIL0001",
  bankName: "自动化银行客户 A 支行",
  bankAccount: "6222020800000000101",
  businessAddress: "杭州市客户 A 路 1 号",
  businessPhone: "0571-81000001",
  canEdit: true,
});
const EDITED_CUSTOMER_A_BUSINESS = Object.freeze({
  fullName: "自动化 CRM 客户 A 股份有限公司",
  taxNumber: "91330100UPDATED001",
  bankName: "自动化银行客户 A 新支行",
  bankAccount: "6222020800000000199",
  businessAddress: "杭州市客户 A 新路 99 号",
  businessPhone: "0571-81999999",
});
const DRAFT_CUSTOMER_C = Object.freeze({
  id: "CRM-CUSTOMER-SMOKE-003",
  customerId: "CRM-CUSTOMER-SMOKE-003",
  name: "自动化 CRM 客户 C",
  fullName: "自动化 CRM 客户 C 有限公司",
  shortName: "客户C",
  province: "浙江省",
  city: "杭州市",
  owner: "自动化验收用户",
  taxNumber: "91330100DETAIL0003",
  bankName: "自动化银行客户 C 支行",
  bankAccount: "6222020800000000303",
  contact: "客户 C 联系人",
  contactName: "客户 C 联系人",
  phone: "0571-83000003",
  address: "杭州市客户 C 路 3 号",
  businessAddress: "杭州市客户 C 路 3 号",
  businessPhone: "0571-83000003",
  canEdit: true,
});

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  const customerMock = await installDraftCustomerMocks(page);
  await installPlatformApiMocks(page);
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(baseUrl, { waitUntil: "load" });
  await waitUntilReady(page);
  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  await sidebar.getByRole("button", { name: /^订单管理(?:$|\\s)/ }).click();
  await page.waitForFunction(() => window.location.hash === "#/orders");

  // A sales order starts without an opportunity. Operators can temporarily
  // bind one to import CRM context, then return to their unbound sales draft
  // without leaking opportunity-only fields into the submitted payload.
  await page.getByRole("button", { name: "新增", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  await dialog.waitFor();

  const guardProbe = dialog.getByLabel("内部补充说明", { exact: true });
  await guardProbe.fill("新增订单退出保护探针");
  const discardDialog = page.getByRole("alertdialog", { name: "是否放弃新增订单", exact: true });
  const assertDraftPreserved = async (path) => {
    await discardDialog.waitFor();
    await discardDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
    await discardDialog.waitFor({ state: "detached" });
    assert.equal(await guardProbe.inputValue(), "新增订单退出保护探针", `${path} should preserve the current order draft`);
  };

  await dialog.getByRole("button", { name: "关闭", exact: true }).click();
  await assertDraftPreserved("header close");
  await page.keyboard.press("Escape");
  await assertDraftPreserved("Escape");
  await dialog.locator(".create-order-drawer-backdrop").click({ position: { x: 6, y: 6 } });
  await assertDraftPreserved("backdrop close");
  await dialog.locator(".create-order-drawer-footer").getByRole("button", { name: "取消", exact: true }).click();
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
  assert.equal(telemetry.orderCreates.length, 0, "discarding a draft must not create an order");

  await page.getByRole("button", { name: "新增", exact: true }).click();
  await dialog.waitFor();
  const sourceTabs = dialog.getByRole("tablist", { name: "订单类型", exact: true });
  assert.deepEqual(
    (await sourceTabs.getByRole("tab").allTextContents()).map((value) => value.trim()),
    ["销售订单", "内部需求"],
    "order source tabs should expose only sales orders and internal demand",
  );
  assert.equal(await sourceTabs.getByRole("tab", { name: "销售订单", exact: true }).getAttribute("aria-selected"), "true");
  assert.equal(await sourceTabs.getByRole("tab", { name: "手工订单", exact: true }).count(), 0);
  assert.equal(await sourceTabs.getByRole("tab", { name: "CRM订单", exact: true }).count(), 0);
  assert.equal(await dialog.getByLabel("内部补充说明", { exact: true }).count(), 1, "the contract form should expose the renamed internal supplement field");
  assert.equal(await dialog.getByLabel("其他说明", { exact: true }).count(), 1, "the contract form should expose the renamed other-notes field");
  assert.equal(await dialog.getByText("合同审核内部说明", { exact: true }).count(), 0);
  assert.equal(await dialog.getByText("供应商付款安排", { exact: true }).count(), 0);
  assert.equal(await dialog.getByText("内部毛利", { exact: true }).count(), 0, "the removed internal gross-profit field must not appear in the order form");

  const paymentTabs = dialog.getByRole("tablist", { name: "付款方案类型", exact: true });
  assert.deepEqual(
    (await paymentTabs.getByRole("tab").allTextContents()).map((value) => value.trim()),
    ["标准比例", "手工约定"],
    "the payment stage should expose only standard-ratio and manual-agreement tabs",
  );
  assert.equal(
    await paymentTabs.getByRole("tab", { name: "标准比例", exact: true }).getAttribute("aria-selected"),
    "true",
    "standard ratio should be selected by default",
  );
  const manualFeeDescription = "客户指定物流，按实际结算";
  await dialog.getByRole("textbox", { name: "第 1 行费用计算说明和备注", exact: true }).fill(manualFeeDescription);

  const deliveryStage = dialog.locator('[data-ai-stage="delivery"]');
  for (const label of DELIVERY_FIELD_LABELS) {
    assert.equal(
      await deliveryStage.getByLabel(label, { exact: true }).count(),
      1,
      `the delivery stage should expose exactly one ${label} field`,
    );
  }
  assert.equal(
    await deliveryStage.getByLabel("收货地址和收货人信息", { exact: true }).evaluate((element) => element.tagName),
    "TEXTAREA",
    "the combined recipient and address field should use a textarea",
  );
  for (const label of REMOVED_DELIVERY_FIELD_LABELS) {
    assert.equal(
      await deliveryStage.getByLabel(label, { exact: true }).count(),
      0,
      `the delivery stage should not expose the removed ${label} field`,
    );
  }

  const sourceSection = dialog.locator("#create-order-source-panel");
  const contractTypeStage = dialog.locator('[data-ai-stage="type"]');
  const contractTypeBody = contractTypeStage.locator(".contract-stage-body");
  const contractTypeState = contractTypeStage.locator(".contract-stage-state");
  const basicStage = dialog.locator('[data-ai-stage="basic"]');
  const customerBusinessSection = basicStage.locator('[data-ai-component="crm-customer-business-info"]');
  assert.equal(await sourceSection.getByRole("checkbox", { name: "是否绑定商机", exact: true }).count(), 0, "the order-source section should only contain the source tabs");
  const opportunityBinding = contractTypeBody.getByRole("checkbox", { name: "是否绑定商机", exact: true });
  assert.equal(await opportunityBinding.count(), 1, "sales orders should expose one native opportunity-binding checkbox");
  assert.equal(await opportunityBinding.isChecked(), false, "sales orders should not bind an opportunity by default");
  await waitForInputValue(
    page,
    "[data-ai-field='contract-signing-unit']",
    smokeData.crmCompanyEntityB.companyName,
  );
  assert.equal((await contractTypeState.textContent())?.trim(), "已填写", "the first stage should be complete when its default contract fields are valid and binding is disabled");
  assert.equal(await dialog.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true }).count(), 0, "the opportunity picker should stay hidden while binding is disabled");
  assert.equal(await dialog.getByLabel("合同编号", { exact: true }).count(), 0, "the first stage must not expose a contract-number field");
  assert.equal(await basicStage.getByLabel("签订日期", { exact: true }).count(), 1, "the second stage should retain the signing date");
  const signingDateValue = await basicStage.getByLabel("签订日期", { exact: true }).inputValue();
  assert.match(signingDateValue, /^\d{4}-\d{2}-\d{2}$/, "the signing date should default to a valid date");
  assert.equal(await basicStage.getByRole("combobox", { name: "客户名称（CRM）", exact: true }).count(), 1, "the second stage should select manual customers from CRM");
  assert.equal(await basicStage.getByLabel("项目名称", { exact: true }).count(), 1, "the second stage should retain the project name");
  for (const field of CUSTOMER_BUSINESS_FIELDS) {
    assert.equal(
      await customerBusinessSection.getByLabel(field.label, { exact: true }).count(),
      1,
      `the customer business section should expose exactly one ${field.label} field`,
    );
  }
  for (const removedLabel of [
    "合同名称/备注", "关联 CRM 合同", "订单日期", "拟签日期", "业务员", "制单人",
    "订单类型", "联系人", "联系电话", "收货/项目地址", "质保期", "包装方式",
  ]) {
    assert.equal(
      await basicStage.getByLabel(removedLabel, { exact: true }).count(),
      0,
      `the second stage should not expose the removed ${removedLabel} field`,
    );
  }

  const unboundSigningEntity = smokeData.crmCompanyEntityA;
  const manualSigningUnit = dialog.getByRole("combobox", { name: "签约单位", exact: true });
  await selectComboboxOption(page, manualSigningUnit, unboundSigningEntity.companyName);
  assert.equal(
    await manualSigningUnit.inputValue(),
    unboundSigningEntity.companyName,
    "the unbound sales draft should allow choosing a CRM company entity",
  );

  const customerPicker = dialog.getByRole("combobox", { name: "客户名称（CRM）", exact: true });
  await customerPicker.click();
  const customerOption = page.getByRole("option", { name: new RegExp(escapeRegex(DRAFT_CUSTOMER_A.name)) }).first();
  await customerOption.waitFor();
  const manualCustomerDetailRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "GET"
      && url.pathname === `/api/production-order-new/crm-customers/${DRAFT_CUSTOMER_A.id}`;
  });
  await customerOption.click();
  await manualCustomerDetailRequest;
  assert.equal(await dialog.locator("[data-ai-state='crm-customer-selected']").count(), 1, "selected customer should show a CRM binding state");
  await assertCustomerBusinessInfo(customerBusinessSection, DRAFT_CUSTOMER_A_DETAIL);
  assert.deepEqual(customerMock.detailGets, [DRAFT_CUSTOMER_A.id], "manual CRM selection should fetch the full customer detail once");

  await customerBusinessSection.getByRole("button", { name: "编辑客户工商信息", exact: true }).click();
  for (const field of CUSTOMER_BUSINESS_FIELDS) {
    const control = customerBusinessSection.getByLabel(field.label, { exact: true });
    assert.equal(await control.isEditable(), true, `${field.label} should become editable after choosing edit`);
    await control.fill(EDITED_CUSTOMER_A_BUSINESS[field.key]);
  }
  const customerUpdateRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "POST"
      && url.pathname === `/api/production-order-new/crm-customers/${DRAFT_CUSTOMER_A.id}`;
  });
  await customerBusinessSection.getByRole("button", { name: "保存客户工商信息", exact: true }).click();
  await customerUpdateRequest;
  await assertCustomerBusinessInfo(customerBusinessSection, EDITED_CUSTOMER_A_BUSINESS);
  assert.equal(customerMock.updates.length, 1, "saving customer business information should issue exactly one CRM update");
  assert.equal(customerMock.updates[0].customerId, DRAFT_CUSTOMER_A.id);
  assert.equal(customerMock.updates[0].payload.businessInfoOnly, true, "the CRM update must be restricted to business information");
  for (const field of CUSTOMER_BUSINESS_FIELDS) {
    assert.equal(
      customerMock.updates[0].payload[field.key],
      EDITED_CUSTOMER_A_BUSINESS[field.key],
      `the CRM update should submit the edited ${field.label}`,
    );
  }
  assert.equal(
    await customerBusinessSection.getByRole("button", { name: "编辑客户工商信息", exact: true }).count(),
    1,
    "a successful CRM save should leave the business information in read mode",
  );

  const manualRows = dialog.locator("[data-ai-row^='external-product-']");
  assert.equal(await manualRows.count(), 0, "a new unbound sales order should not contain a synthetic product row");
  const addManualProduct = dialog.getByRole("button", { name: "新增产品", exact: true });
  await addManualProduct.click();
  const productLibrary = page.getByRole("dialog", { name: "选择产品", exact: true });
  await productLibrary.waitFor();
  assert.equal(await manualRows.count(), 0, "opening the product library must not append a blank sales product row");
  await productLibrary.getByRole("checkbox", { name: `选择${SMOKE_PRODUCT.label}`, exact: true }).check();
  await productLibrary.getByRole("spinbutton", { name: `${SMOKE_PRODUCT.label}数量`, exact: true }).fill("3");
  await productLibrary.getByRole("button", { name: "加入（1）", exact: true }).click();
  await productLibrary.waitFor({ state: "detached" });
  assert.equal(await manualRows.count(), 1, "one selected catalog product should create exactly one sales product row");

  const row = manualRows.first();
  const kingdeeCode = row.getByRole("textbox", { name: "第 1 行金蝶代码", exact: true });
  assert.equal(await kingdeeCode.inputValue(), SMOKE_PRODUCT.kingdeeCode, "the product library must populate the Kingdee code");
  assert.equal(await kingdeeCode.getAttribute("readonly"), "", "the Kingdee code must be readonly");
  assert.equal(await kingdeeCode.isDisabled(), false, "the readonly Kingdee code must remain copyable and submittable");
  const manualProjectName = "未绑定销售草稿项目";
  const manualProductName = "未绑定销售草稿产品";
  await dialog.getByLabel("项目名称", { exact: true }).fill(manualProjectName);
  await row.getByLabel("第 1 行自制外购", { exact: true }).fill("自制");
  await row.getByRole("textbox", { name: "第 1 行产品名称", exact: true }).fill(manualProductName);
  await row.getByRole("textbox", { name: "第 1 行单位", exact: true }).fill(SMOKE_PRODUCT.unit);
  await row.getByRole("spinbutton", { name: "第 1 行数量", exact: true }).fill("3");
  await row.getByLabel("第 1 行是否定制", { exact: true }).fill("否");

  await opportunityBinding.check();
  assert.equal((await contractTypeState.textContent())?.trim(), "待补充", "enabling binding without selecting an opportunity should make the first stage incomplete");
  const opportunityPicker = contractTypeBody.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true });
  await opportunityPicker.waitFor();
  assert.equal(await dialog.locator("[data-ai-row^='external-product-']").count(), 0, "the first bound draft must not display manual product rows before an opportunity is selected");
  assert.equal(await dialog.getByLabel("项目名称", { exact: true }).inputValue(), "", "the first bound draft must not display the manual project before an opportunity is selected");
  assert.equal(await basicStage.getByLabel("客户名称", { exact: true }).inputValue(), "", "the first bound draft must not display the manual customer before an opportunity is selected");
  await assertCustomerBusinessInfo(customerBusinessSection, EMPTY_CUSTOMER_BUSINESS);
  const crmSearch = "自动化 CRM";
  const searchedOpportunityRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "GET"
      && url.pathname === "/api/production-order-new/crm-project-opportunities"
      && url.searchParams.get("q") === crmSearch;
  });
  await opportunityPicker.fill(crmSearch);
  await searchedOpportunityRequest;
  const opportunityOption = page.getByRole("option", { name: new RegExp(escapeRegex(smokeData.crmProject.name)) }).first();
  await opportunityOption.waitFor();
  const boundCustomerDetailRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "GET"
      && url.pathname === `/api/production-order-new/crm-customers/${SMOKE_CUSTOMER.id}`;
  });
  await opportunityOption.click();
  await boundCustomerDetailRequest;
  const crmCustomerField = basicStage.getByLabel("客户名称", { exact: true });
  await crmCustomerField.waitFor();
  await waitForInputValue(page, "[data-ai-field='crm-customer-bound-name']", SMOKE_CUSTOMER.name);
  assert.equal(await crmCustomerField.inputValue(), SMOKE_CUSTOMER.name, "selecting an opportunity should import its CRM customer");
  await assertCustomerBusinessInfo(customerBusinessSection, EDITED_CUSTOMER_A_BUSINESS);
  assert.deepEqual(
    customerMock.detailGets,
    [DRAFT_CUSTOMER_A.id, SMOKE_CUSTOMER.id],
    "opportunity binding should fetch the bound customer's full CRM detail even when the project contains a customer snapshot",
  );
  const importedRow = dialog.locator("[data-ai-row='external-product-1']");
  await page.waitForFunction(
    (expected) => document.querySelector('[aria-label="第 1 行产品名称"]')?.value === expected,
    SMOKE_PRODUCT.label,
  );
  assert.equal((await contractTypeState.textContent())?.trim(), "已填写", "selecting an opportunity should complete the first stage again");
  assert.equal(await importedRow.getByRole("textbox", { name: "第 1 行产品名称", exact: true }).inputValue(), SMOKE_PRODUCT.label, "selecting an opportunity should import its product lines");
  assert.equal(await dialog.locator(".crm-project-summary").count(), 1, "the selected opportunity should have a visible binding summary");
  const crmSigningUnit = dialog.getByRole("combobox", { name: "签约单位", exact: true });
  await waitForInputValue(page, "[data-ai-field='contract-signing-unit']", smokeData.crmCompanyEntityA.companyName);
  assert.equal(await crmSigningUnit.inputValue(), smokeData.crmCompanyEntityA.companyName, "the opportunity's historical signing category should resolve to CRM company entity A");
  assert.equal(await basicStage.getByRole("combobox", { name: "关联 CRM 合同", exact: true }).count(), 0, "the simplified second stage must not expose CRM contract selection");

  await opportunityBinding.uncheck();
  await opportunityPicker.waitFor({ state: "detached" });
  assert.equal(await dialog.locator(".crm-project-summary").count(), 0, "disabling binding should clear the selected opportunity summary");
  const restoredCustomerPicker = dialog.getByRole("combobox", { name: "客户名称（CRM）", exact: true });
  await restoredCustomerPicker.waitFor();
  assert.equal(await restoredCustomerPicker.inputValue(), DRAFT_CUSTOMER_A.name, "disabling binding should restore the unbound sales customer");
  await assertCustomerBusinessInfo(customerBusinessSection, EDITED_CUSTOMER_A_BUSINESS);
  const restoredSigningUnit = dialog.getByRole("combobox", { name: "签约单位", exact: true });
  assert.equal(
    await restoredSigningUnit.inputValue(),
    unboundSigningEntity.companyName,
    "disabling binding should restore the unbound CRM company entity",
  );
  assert.equal(await restoredSigningUnit.isEnabled(), true, "the restored CRM company-entity control should remain editable");
  assert.equal(await dialog.getByLabel("项目名称", { exact: true }).inputValue(), manualProjectName, "disabling binding should restore manual project fields");
  const restoredRow = dialog.locator("[data-ai-row='external-product-1']");
  assert.equal(await restoredRow.getByRole("textbox", { name: "第 1 行产品名称", exact: true }).inputValue(), manualProductName, "disabling binding should restore manual product fields");
  assert.equal(await restoredRow.getByRole("spinbutton", { name: "第 1 行数量", exact: true }).inputValue(), "3", "disabling binding should restore the manual quantity");

  await deliveryStage.getByLabel("交货日期", { exact: true }).fill(SALES_DELIVERY_VALUES.date);
  await deliveryStage.getByLabel("交货时间说明", { exact: true }).fill(SALES_DELIVERY_VALUES.leadTimeText);
  await deliveryStage.getByLabel("收货地址和收货人信息", { exact: true }).fill(SALES_DELIVERY_VALUES.address);
  await deliveryStage.getByLabel("包装要求", { exact: true }).fill(SALES_DELIVERY_VALUES.packageRequirement);
  await deliveryStage.getByLabel("运输要求", { exact: true }).fill(SALES_DELIVERY_VALUES.transportRequirement);
  const standardLeadDays = Number.parseInt(await deliveryStage.getByLabel("标准货期", { exact: true }).inputValue(), 10);
  assert.ok(standardLeadDays > 0, "the product library must provide a positive standard lead time");
  await dialog.getByLabel("内部补充说明", { exact: true }).fill(SALES_INTERNAL_VALUES.reviewNote);
  await dialog.getByLabel("其他说明", { exact: true }).fill(SALES_INTERNAL_VALUES.supplierPayment);
  const recipientAddress = deliveryStage.getByLabel("收货地址和收货人信息", { exact: true });
  const recipientAddressValue = await recipientAddress.inputValue();
  assert.ok(recipientAddressValue.includes(EDITED_CUSTOMER_A_BUSINESS.businessAddress), "the combined delivery field should follow the edited CRM business address");
  assert.ok(recipientAddressValue.includes(DRAFT_CUSTOMER_A_DETAIL.contact), "the combined delivery field should retain the CRM contact");
  assert.ok(recipientAddressValue.includes(DRAFT_CUSTOMER_A_DETAIL.phone), "the combined delivery field should retain the CRM contact phone");

  const contractAttachmentInput = dialog.getByLabel("合同附件", { exact: true });
  await contractAttachmentInput.setInputFiles([
    { name: "sales-contract.pdf", mimeType: "application/pdf", buffer: Buffer.from("sales contract") },
    { name: "contract-pricing.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("contract pricing") },
  ]);
  assert.equal(await dialog.getByText("已选择 2 个附件", { exact: true }).count(), 1, "choosing two contract files should expose the template attachment count");
  await dialog.getByText("sales-contract.pdf", { exact: true }).waitFor();
  await dialog.getByText("contract-pricing.xlsx", { exact: true }).waitFor();
  await dialog.getByRole("button", { name: "移除附件：contract-pricing.xlsx", exact: true }).click();
  assert.equal(await dialog.getByText("已选择 1 个附件", { exact: true }).count(), 1, "removing a contract file should update its attachment count");
  assert.equal(await dialog.getByText("contract-pricing.xlsx", { exact: true }).count(), 0, "the removed contract file should leave the visible list");

  const orderAttachmentInput = dialog.getByLabel("订单附件", { exact: true });
  await orderAttachmentInput.setInputFiles([
    { name: "order-specification.docx", mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document", buffer: Buffer.from("order specification") },
    { name: "order-layout.png", mimeType: "image/png", buffer: Buffer.from("order layout") },
    { name: "order-notes.txt", mimeType: "text/plain", buffer: Buffer.from("order notes") },
  ]);
  assert.equal(await dialog.getByText("已选择 3 个附件", { exact: true }).count(), 1, "choosing multiple order files should expose their attachment count");
  await dialog.getByText("order-specification.docx", { exact: true }).waitFor();
  await dialog.getByText("order-layout.png", { exact: true }).waitFor();
  await dialog.getByText("order-notes.txt", { exact: true }).waitFor();
  await dialog.getByRole("button", { name: "移除附件：order-notes.txt", exact: true }).click();
  assert.equal(await dialog.getByText("已选择 2 个附件", { exact: true }).count(), 1, "removing an order file should update its attachment count");
  assert.equal(await dialog.getByText("order-notes.txt", { exact: true }).count(), 0, "the removed order file should leave the visible list");
  if (screenshotDir) await dialog.locator('[data-ai-stage="clauses"]').screenshot({ path: `${screenshotDir}/order-demand-attachments.png` });

  await dialog.getByRole("button", { name: "创建订单", exact: true }).click();
  await page.waitForFunction(() => document.querySelectorAll("[role='dialog'][aria-labelledby='create-order-drawer-title']").length === 0);

  assert.equal(telemetry.orderCreates.length, 1, "unbound sales order should issue exactly one create request");
  const salesPayload = telemetry.orderCreates[0];
  assert.equal(salesPayload.orderType, "external");
  assert.equal(salesPayload.customer, DRAFT_CUSTOMER_A.name);
  assert.equal(salesPayload.crmCustomerId, DRAFT_CUSTOMER_A.id);
  assert.equal(salesPayload.crmCustomerSnapshot?.source, "crm");
  assert.equal(salesPayload.crmCustomerSnapshot?.id, DRAFT_CUSTOMER_A.id);
  for (const field of CUSTOMER_BUSINESS_FIELDS) {
    assert.equal(
      salesPayload.crmCustomerSnapshot?.[field.key],
      EDITED_CUSTOMER_A_BUSINESS[field.key],
      `the final order customer snapshot should use the saved ${field.label}`,
    );
    assert.equal(
      salesPayload.contractDraft?.crmCustomerSnapshot?.[field.key],
      EDITED_CUSTOMER_A_BUSINESS[field.key],
      `the final contract customer snapshot should use the saved ${field.label}`,
    );
  }
  assert.equal(salesPayload.contractDraft?.contractNo, "", "a hidden contract number should submit blank so the backend can generate it");
  assert.equal(salesPayload.contractDraft?.proposedSignDate, signingDateValue, "the visible signing date should map to the contract proposed-sign date");
  assert.equal(salesPayload.shippingRequirements?.date, SALES_DELIVERY_VALUES.date);
  assert.equal(salesPayload.shippingRequirements?.standardLeadDays, standardLeadDays);
  assert.equal(salesPayload.shippingRequirements?.leadTimeText, SALES_DELIVERY_VALUES.leadTimeText);
  assert.equal(salesPayload.shippingRequirements?.address, SALES_DELIVERY_VALUES.address);
  assert.equal(salesPayload.shippingRequirements?.packageRequirement, SALES_DELIVERY_VALUES.packageRequirement);
  assert.equal(salesPayload.shippingRequirements?.transportRequirement, SALES_DELIVERY_VALUES.transportRequirement);
  assert.equal(salesPayload.contractDraft?.deliveryInfo?.date, SALES_DELIVERY_VALUES.date);
  assert.equal(salesPayload.contractDraft?.deliveryInfo?.standardLeadDays, standardLeadDays);
  assert.equal(salesPayload.contractDraft?.deliveryInfo?.leadTimeText, SALES_DELIVERY_VALUES.leadTimeText);
  assert.equal(salesPayload.contractDraft?.deliveryInfo?.address, SALES_DELIVERY_VALUES.address);
  assert.equal(salesPayload.contractDraft?.deliveryInfo?.packageRequirement, SALES_DELIVERY_VALUES.packageRequirement);
  assert.equal(salesPayload.contractDraft?.deliveryInfo?.transportRequirement, SALES_DELIVERY_VALUES.transportRequirement);
  assert.ok(salesPayload.shippingRequirements?.address.includes(EDITED_CUSTOMER_A_BUSINESS.businessAddress));
  assert.ok(salesPayload.shippingRequirements?.address.includes(DRAFT_CUSTOMER_A_DETAIL.contact));
  assert.ok(salesPayload.shippingRequirements?.address.includes(DRAFT_CUSTOMER_A_DETAIL.phone));
  assert.equal(salesPayload.shippingRequirements?.consignee, DRAFT_CUSTOMER_A_DETAIL.contact);
  assert.equal(salesPayload.shippingRequirements?.phone, DRAFT_CUSTOMER_A_DETAIL.phone);
  assert.equal(salesPayload.products?.length, 1);
  assert.equal(salesPayload.products[0].name, manualProductName);
  assert.equal(salesPayload.products[0].productCode, SMOKE_PRODUCT.kingdeeCode, "the readonly Kingdee code must be submitted with the order product");
  assert.equal(salesPayload.contractDraft?.lines?.[0]?.productCode, SMOKE_PRODUCT.kingdeeCode, "the readonly Kingdee code must be submitted with the contract product");
  assert.equal(Number(salesPayload.products[0].quantity), 3);
  assert.equal(salesPayload.contractDraft?.internalData?.reviewNote, SALES_INTERNAL_VALUES.reviewNote);
  assert.equal(salesPayload.contractDraft?.internalData?.supplierPayment, SALES_INTERNAL_VALUES.supplierPayment);
  assert.equal(
    salesPayload.contractDraft?.paymentPlan?.mode,
    "standard",
    "the default standard-ratio selection should submit a standard payment plan",
  );
  assert.deepEqual(
    salesPayload.contractDraft?.fees?.map((fee) => fee.name),
    FIXED_FEE_NAMES,
    "the unbound contract draft should submit exactly the five fixed auxiliary fees in order",
  );
  assert.equal(salesPayload.contractDraft?.fees?.[0]?.note, manualFeeDescription, "the merged fee description should submit as the fee note");
  assert.deepEqual(salesPayload.contractDraft?.attachments, ["sales-contract.pdf"], "the contract draft should submit only retained contract attachments");
  assert.deepEqual(salesPayload.attachments, ["order-specification.docx", "order-layout.png"], "the order should submit only retained order attachments");
  assert.equal(
    salesPayload.contractDraft?.signingUnit,
    unboundSigningEntity.companyName,
    "the unbound payload should preserve the restored CRM company entity",
  );
  assert.equal(
    salesPayload.contractDraft?.crmCompanyEntityId,
    String(unboundSigningEntity.id),
    "an unbound sales order should submit its selected CRM company entity id",
  );
  assert.equal(
    salesPayload.contractDraft?.signingUnitProfile?.source,
    "crm",
    "the unbound signing-unit snapshot should identify CRM as its source",
  );
  assert.equal(salesPayload.contractDraft?.signingUnitProfile?.fullName, unboundSigningEntity.companyName);
  assert.equal(salesPayload.contractDraft?.signingUnitProfile?.crmCompanyEntityId, String(unboundSigningEntity.id));
  assert.equal(salesPayload.orderSource, undefined, "an unbound sales order must not claim a CRM opportunity source");
  assert.equal(salesPayload.crmOpportunityId, undefined);
  assert.equal(salesPayload.crmProjectSnapshot, undefined);
  assert.equal(salesPayload.crmContractSnapshot, undefined);
  assert.equal(salesPayload.extra?.crmProject, undefined);
  assert.equal(salesPayload.contractDraft?.crmProjectSnapshot, undefined);
  assert.equal(salesPayload.products[0].crmSolutionProductItemId, undefined);
  assert.equal(salesPayload.products[0].crmSolutionProductSnapshot, undefined);
  assert.equal(salesPayload.products[0].customRequirements?.crmSolutionProduct, undefined);
  assert.equal(salesPayload.bindOpportunity, undefined, "the UI-only binding flag must not enter the API payload");
  const unboundPayloadJson = JSON.stringify(salesPayload);
  assert.equal(unboundPayloadJson.includes(smokeData.crmProject.id), false, "the unbound payload must not retain the selected opportunity id");
  assert.equal(unboundPayloadJson.includes(smokeData.crmSolutionProduct.id), false, "the unbound payload must not retain a solution product id");

  // A freshly opened sales order again starts unbound. Enabling binding and
  // submitting preserves the existing strict CRM opportunity payload contract.
  await page.getByRole("button", { name: "新增", exact: true }).click();
  const crmDialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  await crmDialog.waitFor();
  const reboundOpportunityBinding = crmDialog.getByRole("checkbox", { name: "是否绑定商机", exact: true });
  assert.equal(await reboundOpportunityBinding.isChecked(), false, "each new sales order should start with opportunity binding disabled");
  await reboundOpportunityBinding.check();
  const reboundOpportunityPicker = crmDialog.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true });
  await reboundOpportunityPicker.click();
  const reboundOpportunityOption = page.getByRole("option", { name: new RegExp(escapeRegex(smokeData.crmProject.name)) }).first();
  await reboundOpportunityOption.waitFor();
  const reboundCustomerDetailRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "GET"
      && url.pathname === `/api/production-order-new/crm-customers/${SMOKE_CUSTOMER.id}`;
  });
  await reboundOpportunityOption.click();
  await reboundCustomerDetailRequest;
  await crmDialog.locator("[data-ai-row='external-product-1']").waitFor();
  const reboundBasicStage = crmDialog.locator('[data-ai-stage="basic"]');
  const reboundBusinessSection = reboundBasicStage.locator('[data-ai-component="crm-customer-business-info"]');
  await reboundBasicStage.getByLabel("客户名称", { exact: true }).waitFor();
  assert.equal(await reboundBasicStage.getByLabel("客户名称", { exact: true }).inputValue(), SMOKE_CUSTOMER.name);
  await assertCustomerBusinessInfo(reboundBusinessSection, EDITED_CUSTOMER_A_BUSINESS);
  assert.equal(await crmDialog.locator("[data-ai-row^='external-product-']").count(), 1, "CRM opportunity products should populate the order lines");
  const crmRow = crmDialog.locator("[data-ai-row='external-product-1']");
  assert.equal(await crmRow.getByRole("textbox", { name: "第 1 行产品名称", exact: true }).inputValue(), SMOKE_PRODUCT.label);
  assert.equal(await crmRow.getByRole("spinbutton", { name: "第 1 行数量", exact: true }).inputValue(), "2");
  const reboundSigningUnit = crmDialog.getByRole("combobox", { name: "签约单位", exact: true });
  await waitForInputValue(page, "[data-ai-field='contract-signing-unit']", smokeData.crmCompanyEntityA.companyName);
  assert.equal(await reboundSigningUnit.inputValue(), smokeData.crmCompanyEntityA.companyName, "a fresh CRM-bound draft should resolve the opportunity signing unit to entity A");
  assert.equal(await reboundBasicStage.getByRole("combobox", { name: "关联 CRM 合同", exact: true }).count(), 0, "a fresh CRM-bound draft must also omit contract selection");
  const manualPaymentTerm = "到货验收合格后 10 个工作日内付清";
  const crmPaymentTabs = crmDialog.getByRole("tablist", { name: "付款方案类型", exact: true });
  await crmPaymentTabs.getByRole("tab", { name: "手工约定", exact: true }).click();
  await crmDialog.getByLabel("手工付款约定", { exact: true }).fill(manualPaymentTerm);
  await crmDialog.getByRole("button", { name: "创建订单", exact: true }).click();
  await page.waitForFunction(() => document.querySelectorAll("[role='dialog'][aria-labelledby='create-order-drawer-title']").length === 0);

  assert.equal(telemetry.orderCreates.length, 2, "CRM order should issue exactly one create request");
  const crmPayload = telemetry.orderCreates[1];
  assert.equal(crmPayload.orderSource, "crm_project");
  assert.equal(crmPayload.crmOpportunityId, smokeData.crmProject.id);
  assert.equal(crmPayload.crmCustomerId, SMOKE_CUSTOMER.id);
  assert.equal(crmPayload.crmCustomerSnapshot?.source, "crm");
  assert.equal(crmPayload.crmProjectSnapshot?.opportunityId, smokeData.crmProject.id);
  assert.equal(crmPayload.crmProjectSnapshot?.customerId, SMOKE_CUSTOMER.id);
  assert.equal(crmPayload.extra?.crmProject?.opportunityId, smokeData.crmProject.id);
  assert.equal(crmPayload.contractDraft?.crmProjectSnapshot?.opportunityId, smokeData.crmProject.id);
  assert.equal(crmPayload.crmContractSnapshot, undefined, "the simplified CRM-bound flow should not attach a hidden CRM contract");
  assert.equal(crmPayload.extra?.crmContract, undefined, "the simplified CRM-bound flow should not retain hidden CRM contract metadata");
  for (const field of CUSTOMER_BUSINESS_FIELDS) {
    assert.equal(
      crmPayload.crmCustomerSnapshot?.[field.key],
      EDITED_CUSTOMER_A_BUSINESS[field.key],
      `the CRM-bound order snapshot should use the detailed ${field.label}`,
    );
    assert.equal(
      crmPayload.contractDraft?.crmCustomerSnapshot?.[field.key],
      EDITED_CUSTOMER_A_BUSINESS[field.key],
      `the CRM-bound contract snapshot should use the detailed ${field.label}`,
    );
  }
  assert.equal(crmPayload.products?.[0]?.crmSolutionProductItemId, smokeData.crmSolutionProduct.id);
  assert.equal(crmPayload.products?.[0]?.crmSolutionProductSnapshot?.source, "crm");
  assert.equal(crmPayload.products?.[0]?.crmSolutionProductSnapshot?.opportunityId, smokeData.crmProject.id);
  assert.equal(crmPayload.contractDraft?.signingUnit, smokeData.crmCompanyEntityA.companyName);
  assert.equal(crmPayload.contractDraft?.crmCompanyEntityId, String(smokeData.crmCompanyEntityA.id));
  assert.equal(crmPayload.contractDraft?.signingUnitProfile?.fullName, smokeData.crmCompanyEntityA.companyName);
  assert.equal(crmPayload.contractDraft?.signingUnitProfile?.crmCompanyEntityId, String(smokeData.crmCompanyEntityA.id));
  assert.equal(crmPayload.contractDraft?.signingUnitProfile?.taxNo, smokeData.crmCompanyEntityA.taxNumber);
  assert.equal(crmPayload.contractDraft?.signingUnitProfile?.bank, smokeData.crmCompanyEntityA.bankName);
  assert.equal(crmPayload.contractDraft?.signingUnitProfile?.account, smokeData.crmCompanyEntityA.bankAccount);
  assert.deepEqual(
    crmPayload.contractDraft?.paymentPlan,
    { mode: "manual", manualTerm: manualPaymentTerm },
    "manual agreement should submit only its mode and entered term",
  );
  assert.equal(
    Object.hasOwn(crmPayload.contractDraft?.paymentPlan || {}, "presetTerm"),
    false,
    "manual payment payload must not retain the removed preset term",
  );
  assert.deepEqual(
    crmPayload.contractDraft?.fees?.map((fee) => fee.name),
    FIXED_FEE_NAMES,
    "the CRM-bound contract draft should also submit exactly the five fixed auxiliary fees",
  );
  assert.equal(crmPayload.bindOpportunity, undefined, "the UI-only binding flag must not enter the CRM payload");

  if (screenshotDir) await page.screenshot({ path: `${screenshotDir}/order-demand-created.png` });
  assert.deepEqual(problems, []);
  assert.equal(telemetry.workspacePuts.length, 0, "creating through the API must not write a legacy workspace blob");
  console.log(JSON.stringify({ ok: true, sales: { crmCustomerId: salesPayload.crmCustomerId, productCount: salesPayload.products.length }, boundSales: { opportunityId: crmPayload.crmOpportunityId, productCount: crmPayload.products.length }, workspacePuts: telemetry.workspacePuts.length }));
} finally {
  await browser.close();
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

async function assertCustomerBusinessInfo(section, expected) {
  for (const field of CUSTOMER_BUSINESS_FIELDS) {
    const control = section.locator(`[data-ai-field="${field.ai}"]`);
    await control.waitFor();
    const actual = await control.evaluate((element, expectedValue) => new Promise((resolve) => {
      const read = () => String("value" in element ? element.value : element.textContent || "").trim();
      const deadline = Date.now() + 5000;
      const poll = () => {
        const value = read();
        if (value === String(expectedValue || "") || Date.now() >= deadline) {
          resolve(value);
          return;
        }
        window.setTimeout(poll, 20);
      };
      poll();
    }), expected?.[field.key]);
    assert.equal(actual, String(expected?.[field.key] || ""), `${field.label} should match the CRM customer detail`);
  }
}

async function selectComboboxOption(page, control, label) {
  await control.click();
  const option = page.getByRole("option", { name: label, exact: true }).last();
  await option.waitFor();
  await option.click();
}

async function waitForInputValue(page, selector, expected) {
  await page.waitForFunction(
    ({ selector: target, expected: value }) => document.querySelector(target)?.value === value,
    { selector, expected },
  );
}

async function installDraftCustomerMocks(page) {
  const customers = [DRAFT_CUSTOMER_A, DRAFT_CUSTOMER_C];
  const customerDetails = new Map([
    [DRAFT_CUSTOMER_A.id, structuredClone(DRAFT_CUSTOMER_A_DETAIL)],
    [DRAFT_CUSTOMER_C.id, structuredClone(DRAFT_CUSTOMER_C)],
  ]);
  const detailGets = [];
  const updates = [];
  await page.route(/\/api\/production-order-new\/crm-customers(?:\/[^/?]+)?(?:\?.*)?$/, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    const listPath = "/api/production-order-new/crm-customers";
    if (path === listPath && request.method() === "GET") {
      const query = String(url.searchParams.get("q") || "").trim().toLocaleLowerCase("zh-CN");
      const items = customers.filter((customer) => !query || [customer.id, customer.name, customer.fullName, customer.shortName]
        .some((value) => String(value || "").toLocaleLowerCase("zh-CN").includes(query)));
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, items, total: items.length, page: 1, pageSize: 30 }) });
    }
    const customerId = decodeURIComponent(path.slice(`${listPath}/`.length));
    const customer = customerDetails.get(customerId);
    if (!customer) return route.fallback();
    if (request.method() === "GET") {
      detailGets.push(customerId);
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, item: customer, contacts: [], visits: [], opportunities: [], wonOpportunities: [] }) });
    }
    if (request.method() === "POST") {
      const payload = request.postDataJSON() || {};
      const updated = {
        ...customer,
        ...payload,
        id: customer.id,
        customerId: customer.id,
        businessAddress: String(payload.businessAddress ?? payload.address ?? customer.businessAddress ?? ""),
        businessPhone: String(payload.businessPhone ?? payload.phone ?? customer.businessPhone ?? ""),
        canEdit: true,
      };
      customerDetails.set(customerId, updated);
      updates.push({ customerId, payload: structuredClone(payload), item: structuredClone(updated) });
      return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ok: true, item: updated }) });
    }
    return route.fallback();
  });
  return {
    detailGets,
    updates,
    customer: (customerId) => structuredClone(customerDetails.get(customerId)),
  };
}
