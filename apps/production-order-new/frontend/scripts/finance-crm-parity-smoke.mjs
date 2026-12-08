import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { dirname } from "node:path";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_CUSTOMER,
  smokeData,
  smokeOrder,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const outputPath = process.env.FINANCE_SCREENSHOT_PATH || "/tmp/production-order-finance-crm.png";
const directInvoiceOutputPath = process.env.FINANCE_DIRECT_INVOICE_SCREENSHOT_PATH || "/tmp/production-order-finance-direct-invoice.png";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });
const problems = [];

async function assertFinanceDrawerFooterDocked(drawer, label) {
  const layout = await drawer.evaluate((element) => {
    const body = element.querySelector('[data-ai-component="finance-drawer-scroll-body"]');
    const footer = element.querySelector('[data-ai-component="finance-drawer-footer"]');
    if (!body || !footer) return null;
    const drawerBox = element.getBoundingClientRect();
    const bodyBox = body.getBoundingClientRect();
    const footerBox = footer.getBoundingClientRect();
    const footerBeforeScroll = { top: footerBox.top, bottom: footerBox.bottom };
    const pageScrollTop = window.scrollY;
    const bodyScrollTopBefore = body.scrollTop;
    body.scrollTop = body.scrollHeight;
    return new Promise((resolve) => {
      requestAnimationFrame(() => requestAnimationFrame(() => {
        const scrolledFooterBox = footer.getBoundingClientRect();
        const result = {
          drawerBottom: drawerBox.bottom,
          drawerScrollTop: element.scrollTop,
          drawerOverflowY: getComputedStyle(element).overflowY,
          bodyBottom: bodyBox.bottom,
          footerTop: footerBeforeScroll.top,
          footerBottom: footerBeforeScroll.bottom,
          scrolledFooterTop: scrolledFooterBox.top,
          scrolledFooterBottom: scrolledFooterBox.bottom,
          bodyClientHeight: body.clientHeight,
          bodyScrollHeight: body.scrollHeight,
          bodyScrollTop: body.scrollTop,
          bodyOverflowY: getComputedStyle(body).overflowY,
          pageScrollTop,
          pageScrollTopAfter: window.scrollY,
          viewportHeight: window.innerHeight,
        };
        body.scrollTop = bodyScrollTopBefore;
        resolve(result);
      }));
    });
  });

  assert.ok(layout, `${label}必须包含可滚动正文和底部操作栏`);
  assert.equal(layout.drawerScrollTop, 0, `${label}抽屉外壳不能被控件聚焦带动滚动`);
  assert.equal(layout.drawerOverflowY, 'clip', `${label}抽屉外壳必须裁切溢出并只允许正文滚动`);
  assert.ok(Math.abs(layout.footerBottom - layout.drawerBottom) <= 1.5, `${label}操作栏必须贴住抽屉底边`);
  assert.ok(Math.abs(layout.footerTop - layout.bodyBottom) <= 1.5, `${label}正文与操作栏之间不能留空或重叠`);
  assert.ok(layout.footerTop >= -1.5 && layout.footerBottom <= layout.viewportHeight + 1.5, `${label}操作栏必须完整显示在视口内`);
  assert.ok(['auto', 'scroll'].includes(layout.bodyOverflowY), `${label}正文必须独立滚动`);
  assert.ok(layout.bodyScrollHeight > layout.bodyClientHeight + 1, `${label}测试内容必须产生正文滚动`);
  assert.ok(layout.bodyScrollTop > 0, `${label}正文必须可以滚动到底部`);
  assert.ok(Math.abs(layout.scrolledFooterTop - layout.footerTop) <= 1.5, `${label}正文滚动后操作栏顶部不能移动`);
  assert.ok(Math.abs(layout.scrolledFooterBottom - layout.footerBottom) <= 1.5, `${label}正文滚动后操作栏底部不能移动`);
  assert.equal(layout.pageScrollTopAfter, layout.pageScrollTop, `${label}正文滚动不能带动页面滚动`);
}

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  const clone = (value) => structuredClone(value);
  const orderRows = Array.from({ length: 101 }, (_, index) => {
    const sequence = String(index + 1).padStart(3, "0");
    const orderNo = `SMOKE-ORDER-${sequence}`;
    return {
      ...clone(smokeOrder),
      orderNo,
      title: `自动化 CRM 订单 ${sequence}`,
      projectName: `自动化 CRM 项目 ${sequence}`,
      products: smokeOrder.products.map((product, productIndex) => ({
        ...clone(product),
        productNo: index === 0 ? product.productNo : `${orderNo}-P${productIndex + 1}`,
      })),
    };
  });
  const invoiceRows = [
    { ...clone(smokeData.financeTask), updatedAt: "2099-01-01T09:00:00+08:00" },
    {
      ...clone(smokeData.financeTask),
      taskNo: "SMOKE-PREFIX-INVOICE-001",
      customer: "订单范围外客户",
      crmCustomerId: "crm-customer-outside-order-scope",
      amount: 10,
      items: [{
        ...clone(smokeData.financeTask.items[0]),
        orderNo: "SMOKE-ORDER-010",
        productNo: "SMOKE-ORDER-010-P1",
        amount: 10,
      }],
      updatedAt: "2099-01-01T08:00:00+08:00",
    },
    ...Array.from({ length: 100 }, (_, index) => ({
      ...clone(smokeData.financeTask),
      taskNo: `SMOKE-CANCELLED-INVOICE-${String(index + 1).padStart(3, "0")}`,
      status: "cancelled",
      statusLabel: "已作废",
      amount: 0,
      items: [],
    })),
  ];
  const paymentRows = [
    {
      receiptNo: "SMOKE-RECEIPT-001",
      customer: SMOKE_CUSTOMER.name,
      crmCustomerId: SMOKE_CUSTOMER.id,
      crmCustomerSnapshot: { source: "crm", ...clone(SMOKE_CUSTOMER) },
      companyEntityId: "101",
      companyEntitySnapshot: clone(smokeData.crmCompanyEntityA),
      companyName: smokeData.crmCompanyEntityA.companyName,
      amount: 100,
      allocatedAmount: 100,
      remainingAmount: 0,
      receivedAt: "2099-01-01T09:00:00+08:00",
      paymentMethod: "银行转账",
      bankReference: "SMOKE-BANK-001",
      status: "claimed",
      statusLabel: "已收款",
      createdBy: "自动化验收用户",
      createdAt: "2099-01-01T09:00:00+08:00",
      updatedAt: "2099-01-01T09:00:00+08:00",
      note: "自动化收款登记",
      attachments: [],
      allocations: [{
        id: 1,
        orderNo: smokeOrder.orderNo,
        productNo: smokeOrder.products[0].productNo,
        amount: 100,
        refundedAmount: 0,
      }],
    },
    {
      receiptNo: "SMOKE-PREFIX-RECEIPT-001",
      customer: "订单范围外客户",
      crmCustomerId: "crm-customer-outside-order-scope",
      companyEntityId: "101",
      companyEntitySnapshot: clone(smokeData.crmCompanyEntityA),
      companyName: smokeData.crmCompanyEntityA.companyName,
      amount: 10,
      allocatedAmount: 10,
      remainingAmount: 0,
      receivedAt: "2099-01-01T08:00:00+08:00",
      paymentMethod: "银行转账",
      bankReference: "SMOKE-PREFIX-BANK-001",
      status: "claimed",
      statusLabel: "已收款",
      createdBy: "自动化验收用户",
      createdAt: "2099-01-01T08:00:00+08:00",
      updatedAt: "2099-01-01T08:00:00+08:00",
      note: "订单范围外收款登记",
      attachments: [],
      allocations: [{
        id: 2,
        orderNo: "SMOKE-ORDER-010",
        productNo: "SMOKE-ORDER-010-P1",
        amount: 10,
        refundedAmount: 0,
      }],
    },
    ...Array.from({ length: 100 }, (_, index) => ({
      receiptNo: `SMOKE-VOID-RECEIPT-${String(index + 1).padStart(3, "0")}`,
      customer: SMOKE_CUSTOMER.name,
      crmCustomerId: SMOKE_CUSTOMER.id,
      crmCustomerSnapshot: { source: "crm", ...clone(SMOKE_CUSTOMER) },
      amount: 1,
      allocatedAmount: 0,
      remainingAmount: 1,
      receivedAt: "2099-01-01T09:00:00+08:00",
      paymentMethod: "银行转账",
      status: "void",
      statusLabel: "已作废",
      allocations: [],
      attachments: [],
    })),
  ];
  const contractRows = orderRows.map((order) => ({
    id: order.orderNo,
    contractNo: order.orderNo,
    name: order.title,
    opportunityName: order.projectName,
    customerId: order.crmCustomerId,
    customerName: order.customerName,
    customerFullName: order.crmCustomerSnapshot?.fullName || order.customerName,
    customerBusinessInfo: {
      fullName: order.crmCustomerSnapshot?.fullName || "",
      taxNumber: order.crmCustomerSnapshot?.taxNumber || "",
      bankName: order.crmCustomerSnapshot?.bankName || "",
      bankAccount: order.crmCustomerSnapshot?.bankAccount || "",
      address: order.crmCustomerSnapshot?.businessAddress || "",
      phone: order.crmCustomerSnapshot?.businessPhone || "",
    },
    companyEntityId: "101",
    signingCompany: smokeData.crmCompanyEntityA.companyName,
    sellerName: smokeData.crmCompanyEntityA.companyName,
    signingDate: "2099-01-01",
    contractAmount: Number(order.totalAmount || 240),
    owner: order.sales,
    businessUserName: order.owner,
    status: "已签订",
  }));
  const crmInvoiceRows = invoiceRows.map((item) => ({
    id: item.taskNo,
    customerId: item.crmCustomerId,
    customerName: item.customer,
    customerBusinessInfo: clone(item.crmCustomerSnapshot || {}),
    companyEntityId: String(item.companyEntityId || "101"),
    companyName: item.companyName,
    contractItems: (item.items || []).map((line) => ({
      contractId: line.orderNo,
      contractNo: line.orderNo,
      contractName: orderRows.find((order) => order.orderNo === line.orderNo)?.title || line.orderNo,
      amount: Number(line.amount || 0),
    })),
    nonContractAmount: Number(item.nonOrderAmount || 0),
    totalAmount: Number(item.amount || 0),
    invoiceType: item.invoiceType || "电子发票",
    invoiceNumber: item.items?.[0]?.orderNo || item.detail?.invoiceNo || "",
    invoiceDate: String(item.detail?.invoiceDate || item.requestedAt || item.updatedAt || "").slice(0, 10),
    status: item.status === "completed" ? "已开票" : item.status === "cancelled" ? "已作废" : "申请开票",
    canEdit: true,
    note: item.note || "",
    attachment: item.attachments?.[0] || null,
    createdAt: item.requestedAt || item.updatedAt,
    updatedAt: item.updatedAt,
  }));
  const crmPaymentRows = paymentRows.map((item) => ({
    id: item.receiptNo,
    customerId: item.crmCustomerId,
    customerName: item.customer,
    customerBusinessInfo: clone(item.crmCustomerSnapshot || {}),
    companyEntityId: String(item.companyEntityId || "101"),
    companyName: item.companyName,
    contractItems: (item.allocations || []).map((line) => ({
      contractId: line.orderNo,
      contractNo: line.orderNo,
      contractName: orderRows.find((order) => order.orderNo === line.orderNo)?.title || line.orderNo,
      amount: Number(line.amount || 0),
    })),
    nonContractAmount: Number(item.remainingAmount || 0),
    totalAmount: Number(item.amount || 0),
    paymentMethod: item.paymentMethod || "银行转账",
    paymentNumber: item.allocations?.[0]?.orderNo || item.bankReference || "",
    paymentDate: String(item.receivedAt || "").slice(0, 10),
    status: item.status === "void" ? "已作废" : "已收款",
    canEdit: true,
    note: item.note || "",
    attachment: item.attachments?.[0] || null,
    createdAt: item.createdAt || item.receivedAt,
    updatedAt: item.updatedAt,
  }));
  const apiTrace = {
    orderPages: [],
    invoicePages: [],
    receiptPages: [],
    invoiceOrderNos: [],
    paymentTaskOrderNos: [],
    receiptOrderNos: [],
    invoiceCreates: [],
    invoiceUpdates: [],
    invoiceIssues: [],
    receiptCreates: [],
    attachmentUploads: 0,
  };
  function responseGate() {
    let markStarted;
    let release;
    return {
      started: new Promise((resolve) => { markStarted = resolve; }),
      response: new Promise((resolve) => { release = resolve; }),
      markStarted: () => markStarted(),
      release: () => release(),
    };
  }
  const invoiceCreateGate = responseGate();
  const invoiceIssueGate = responseGate();
  const receiptCreateGate = responseGate();

  function pagedResponse(url, rows) {
    const pageNumber = Math.max(1, Number(url.searchParams.get("page")) || 1);
    const pageSize = Math.max(1, Number(url.searchParams.get("pageSize")) || 100);
    const start = (pageNumber - 1) * pageSize;
    return {
      ok: true,
      items: clone(rows.slice(start, start + pageSize)),
      total: rows.length,
      page: pageNumber,
      pageSize,
      totalPages: Math.max(1, Math.ceil(rows.length / pageSize)),
    };
  }

  await page.route("**/api/production-order-new/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    const method = request.method();
    const pageNumber = Math.max(1, Number(url.searchParams.get("page")) || 1);
    const fulfill = (payload, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(payload),
    });

    const crmParityPrefix = "/api/production-order-new/crm-parity/";
    if (path.startsWith(crmParityPrefix)) {
      const resource = path.slice(crmParityPrefix.length);
      if (resource === "contracts" && method === "GET") {
        apiTrace.orderPages.push(pageNumber);
        return fulfill(pagedResponse(url, contractRows));
      }
      if (resource === "invoice-applications" && method === "GET") {
        apiTrace.invoicePages.push(pageNumber);
        return fulfill(pagedResponse(url, crmInvoiceRows));
      }
      if (resource === "payment-records" && method === "GET") {
        apiTrace.receiptPages.push(pageNumber);
        return fulfill(pagedResponse(url, crmPaymentRows));
      }
      if (resource === "invoice-applications" && method === "POST") {
        const payload = request.postDataJSON() || {};
        apiTrace.invoiceCreates.push(clone(payload));
        const item = {
          id: `SMOKE-CREATED-INVOICE-${apiTrace.invoiceCreates.length}`,
          ...clone(payload),
          status: "申请开票",
          createdAt: "2099-01-02T09:00:00+08:00",
          updatedAt: "2099-01-02T09:00:00+08:00",
        };
        crmInvoiceRows.unshift(item);
        invoiceCreateGate.markStarted();
        await invoiceCreateGate.response;
        return fulfill({ ok: true, item: clone(item) }, 201);
      }
      if (resource === "payment-records" && method === "POST") {
        const payload = request.postDataJSON() || {};
        apiTrace.receiptCreates.push(clone(payload));
        const item = {
          id: `SMOKE-CREATED-RECEIPT-${apiTrace.receiptCreates.length}`,
          ...clone(payload),
          status: "已收款",
          createdAt: "2099-01-02T09:00:00+08:00",
          updatedAt: "2099-01-02T09:00:00+08:00",
        };
        crmPaymentRows.unshift(item);
        receiptCreateGate.markStarted();
        await receiptCreateGate.response;
        return fulfill({ ok: true, item: clone(item) }, 201);
      }
      const invoiceUpdate = resource.match(/^invoice-applications\/([^/]+)$/);
      if (invoiceUpdate && method === "PUT") {
        const id = decodeURIComponent(invoiceUpdate[1]);
        const payload = request.postDataJSON() || {};
        apiTrace.invoiceUpdates.push({ taskNo: id, payload: clone(payload) });
        const index = crmInvoiceRows.findIndex((item) => String(item.id) === id);
        crmInvoiceRows[index] = { ...crmInvoiceRows[index], ...payload, updatedAt: "2099-01-03T09:00:00+08:00" };
        return fulfill({ ok: true, item: clone(crmInvoiceRows[index]) });
      }
      const paymentUpdate = resource.match(/^payment-records\/([^/]+)$/);
      if (paymentUpdate && method === "PUT") {
        const id = decodeURIComponent(paymentUpdate[1]);
        const payload = request.postDataJSON() || {};
        const index = crmPaymentRows.findIndex((item) => String(item.id) === id);
        crmPaymentRows[index] = { ...crmPaymentRows[index], ...payload, updatedAt: "2099-01-03T09:00:00+08:00" };
        return fulfill({ ok: true, item: clone(crmPaymentRows[index]) });
      }
      const invoiceAttachment = resource.match(/^invoice-applications\/([^/]+)\/attachment$/);
      if (invoiceAttachment && method === "POST") {
        apiTrace.attachmentUploads += 1;
        const id = decodeURIComponent(invoiceAttachment[1]);
        const index = crmInvoiceRows.findIndex((item) => String(item.id) === id);
        const isIssue = String(request.postData() || "").includes('name="action"\r\n\r\nissue');
        const attachment = { id: apiTrace.attachmentUploads, name: `附件-${apiTrace.attachmentUploads}.pdf` };
        if (isIssue) {
          apiTrace.invoiceIssues.push({ taskNo: id, payload: { invoiceNo: "", invoiceDate: "" } });
          crmInvoiceRows[index] = { ...crmInvoiceRows[index], status: "已开票", attachment, updatedAt: "2099-01-04T09:00:00+08:00" };
          invoiceIssueGate.markStarted();
          await invoiceIssueGate.response;
          return fulfill({ ok: true, item: clone(crmInvoiceRows[index]) });
        }
        return fulfill({ ok: true, attachment });
      }
      const paymentAttachment = resource.match(/^payment-records\/([^/]+)\/attachment$/);
      if (paymentAttachment && method === "POST") {
        apiTrace.attachmentUploads += 1;
        return fulfill({ ok: true, attachment: { id: apiTrace.attachmentUploads, name: `附件-${apiTrace.attachmentUploads}.pdf` } });
      }
    }

    if (path === "/api/production-order-new/orders" && method === "GET") {
      apiTrace.orderPages.push(pageNumber);
      return fulfill(pagedResponse(url, orderRows));
    }
    if (path.startsWith("/api/production-order-new/orders/") && method === "GET") {
      const orderNo = decodeURIComponent(path.split("/").at(-1));
      return fulfill({ ok: true, item: clone(orderRows.find((item) => item.orderNo === orderNo)) });
    }
    if (path === "/api/production-order-new/finance/invoice/tasks" && method === "GET") {
      apiTrace.invoicePages.push(pageNumber);
      apiTrace.invoiceOrderNos.push(url.searchParams.get("orderNo") || "");
      return fulfill({
        ...pagedResponse(url, invoiceRows),
        statistics: { byCustomer: [], taskCount: invoiceRows.length },
      });
    }
    if (path === "/api/production-order-new/finance/payment/tasks" && method === "GET") {
      apiTrace.paymentTaskOrderNos.push(url.searchParams.get("orderNo") || "");
      return route.fallback();
    }
    if (path === "/api/production-order-new/finance/invoice/tasks" && method === "POST") {
      const payload = request.postDataJSON() || {};
      apiTrace.invoiceCreates.push(clone(payload));
      const item = {
        ...clone(smokeData.financeTask),
        ...payload,
        taskNo: `SMOKE-CREATED-INVOICE-${apiTrace.invoiceCreates.length}`,
        phase: "application",
        status: "pending",
        statusLabel: "待开票",
        nonOrderAmount: Number(payload.nonOrderAmount || 0),
        detail: { nonOrder: payload.nonOrder === true },
        attachments: [],
        updatedAt: "2099-01-02T09:00:00+08:00",
      };
      invoiceRows.unshift(item);
      invoiceCreateGate.markStarted();
      await invoiceCreateGate.response;
      return fulfill({ ok: true, created: true, item: clone(item) }, 201);
    }
    const financeDetailMatch = path.match(/^\/api\/production-order-new\/finance\/tasks\/([^/]+)$/);
    if (financeDetailMatch && method === "PATCH") {
      const taskNo = decodeURIComponent(financeDetailMatch[1]);
      const payload = request.postDataJSON() || {};
      apiTrace.invoiceUpdates.push({ taskNo, payload: clone(payload) });
      const index = invoiceRows.findIndex((item) => item.taskNo === taskNo);
      invoiceRows[index] = { ...invoiceRows[index], ...payload, updatedAt: "2099-01-03T09:00:00+08:00" };
      return fulfill({ ok: true, item: clone(invoiceRows[index]) });
    }
    if (financeDetailMatch && method === "DELETE") {
      const taskNo = decodeURIComponent(financeDetailMatch[1]);
      const item = invoiceRows.find((row) => row.taskNo === taskNo);
      if (item) item.status = "cancelled";
      return fulfill({ ok: true, deleted: true, item: clone(item) });
    }
    const issueMatch = path.match(/^\/api\/production-order-new\/finance\/tasks\/([^/]+)\/issue$/);
    if (issueMatch && method === "POST") {
      const taskNo = decodeURIComponent(issueMatch[1]);
      const payload = request.postDataJSON() || {};
      apiTrace.invoiceIssues.push({ taskNo, payload: clone(payload) });
      const item = invoiceRows.find((row) => row.taskNo === taskNo);
      Object.assign(item, {
        status: "completed",
        statusLabel: "已开票",
        invoiceType: payload.invoiceType || item.invoiceType,
        invoiceAttribute: payload.invoiceAttribute || item.invoiceAttribute,
        detail: { ...(item.detail || {}), invoiceNo: payload.invoiceNo || "", invoiceDate: payload.invoiceDate || "" },
        updatedAt: "2099-01-04T09:00:00+08:00",
      });
      invoiceIssueGate.markStarted();
      await invoiceIssueGate.response;
      return fulfill({ ok: true, item: clone(item) });
    }
    if (path === "/api/production-order-new/payment-receipts" && method === "GET") {
      apiTrace.receiptPages.push(pageNumber);
      apiTrace.receiptOrderNos.push(url.searchParams.get("orderNo") || "");
      return fulfill(pagedResponse(url, paymentRows));
    }
    if (path === "/api/production-order-new/payment-receipts" && method === "POST") {
      const payload = request.postDataJSON() || {};
      apiTrace.receiptCreates.push(clone(payload));
      const item = {
        ...payload,
        receiptNo: payload.receiptNo || `SMOKE-CREATED-RECEIPT-${apiTrace.receiptCreates.length}`,
        allocatedAmount: (payload.allocations || []).reduce((sum, row) => sum + Number(row.amount || 0), 0),
        remainingAmount: Number(payload.nonOrderAmount || 0),
        status: "claimed",
        statusLabel: "已收款",
        attachments: [],
        createdBy: "自动化验收用户",
        createdAt: "2099-01-02T09:00:00+08:00",
        updatedAt: "2099-01-02T09:00:00+08:00",
      };
      paymentRows.unshift(item);
      receiptCreateGate.markStarted();
      await receiptCreateGate.response;
      return fulfill({ ok: true, created: true, item: clone(item) }, 201);
    }
    if (path === "/api/production-order-new/finance-attachments" && method === "POST") {
      apiTrace.attachmentUploads += 1;
      return fulfill({ ok: true, created: true, item: { id: apiTrace.attachmentUploads, name: `附件-${apiTrace.attachmentUploads}.pdf` } }, 201);
    }
    return route.fallback();
  });
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  const scopedOrderNo = smokeOrder.orderNo;
  const similarlyPrefixedOrderNo = "SMOKE-ORDER-010";

  await page.goto(
    `${baseUrl}?invoice-contract=${encodeURIComponent(scopedOrderNo)}#/invoice`,
    { waitUntil: "load" },
  );
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  let scopedViews = page.getByRole("tablist", { name: "开票管理视图", exact: true });
  await scopedViews.waitFor();
  const scopedInvoiceTable = page.getByRole("table", { name: "待开票列表", exact: true });
  await scopedInvoiceTable.waitFor();
  const scopedInvoiceRow = scopedInvoiceTable.locator("tbody tr").filter({ hasText: scopedOrderNo });
  await scopedInvoiceRow.waitFor();
  assert.equal(
    await scopedInvoiceRow.count(),
    1,
    `scoped invoice table did not contain ${scopedOrderNo}: ${await scopedInvoiceTable.innerText()}`,
  );
  assert.equal(await scopedInvoiceTable.locator("tbody tr").filter({ hasText: similarlyPrefixedOrderNo }).count(), 0);
  assert.equal(
    await page.evaluate(() => new URL(window.location.href).searchParams.get("invoice-contract")),
    scopedOrderNo,
    "invoice handoff must migrate to the contract workspace filter",
  );
  await scopedViews.getByRole("tab", { name: "开票流水" }).click();
  const scopedInvoiceLedger = page.getByRole("table", { name: "开票流水列表", exact: true });
  await scopedInvoiceLedger.waitFor();
  assert.equal(await scopedInvoiceLedger.locator("tbody tr").count(), 1);
  assert.equal(await scopedInvoiceLedger.getByText("订单范围外客户", { exact: true }).count(), 0);
  const resetInvoiceScope = page.getByRole("button", { name: "重置", exact: true });
  await resetInvoiceScope.click();
  await resetInvoiceScope.waitFor({ state: "detached" });
  await scopedInvoiceLedger.getByText("订单范围外客户", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.has("invoice-order-no")), false);
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.has("invoice-q")), false);
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.has("invoice-contract")), false);

  await page.goto(
    `${baseUrl}?payment-contract=${encodeURIComponent(scopedOrderNo)}#/payment`,
    { waitUntil: "load" },
  );
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  scopedViews = page.getByRole("tablist", { name: "收款管理视图", exact: true });
  await scopedViews.waitFor();
  const scopedPaymentTable = page.getByRole("table", { name: "待收款列表", exact: true });
  await scopedPaymentTable.waitFor();
  const scopedPaymentRow = scopedPaymentTable.locator("tbody tr").filter({ hasText: scopedOrderNo });
  await scopedPaymentRow.waitFor();
  assert.equal(await scopedPaymentRow.count(), 1);
  assert.equal(await scopedPaymentTable.locator("tbody tr").filter({ hasText: similarlyPrefixedOrderNo }).count(), 0);
  assert.equal(
    await page.evaluate(() => new URL(window.location.href).searchParams.get("payment-contract")),
    scopedOrderNo,
    "payment handoff must migrate to the contract workspace filter",
  );
  await scopedViews.getByRole("tab", { name: "收款流水" }).click();
  const scopedPaymentLedger = page.getByRole("table", { name: "收款流水列表", exact: true });
  await scopedPaymentLedger.waitFor();
  assert.equal(await scopedPaymentLedger.locator("tbody tr").count(), 1);
  assert.equal(await scopedPaymentLedger.getByText("订单范围外客户", { exact: true }).count(), 0);
  const resetPaymentScope = page.getByRole("button", { name: "重置", exact: true });
  await resetPaymentScope.click();
  await resetPaymentScope.waitFor({ state: "detached" });
  await scopedPaymentLedger.getByText("订单范围外客户", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.has("payment-order-no")), false);
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.has("payment-q")), false);
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.has("payment-contract")), false);

  await page.goto(baseUrl, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("button", { name: /^开票(?:$|\s)/ }).click();
  await page.waitForFunction(() => window.location.hash === "#/invoice");

  let invoiceViews = page.getByRole("tablist", { name: "开票管理视图", exact: true });
  await invoiceViews.waitFor();
  const pendingInvoiceTab = invoiceViews.getByRole("tab", { name: "待开票" });
  const completedInvoiceTab = invoiceViews.getByRole("tab", { name: "已开票" });
  const invoiceLedgerTab = invoiceViews.getByRole("tab", { name: "开票流水" });
  assert.equal(await pendingInvoiceTab.count(), 1);
  assert.equal(await completedInvoiceTab.count(), 1);
  assert.equal(await invoiceLedgerTab.count(), 1);
  assert.equal(await pendingInvoiceTab.getAttribute("aria-selected"), "true");
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.get("invoice-view")), null);
  assert.ok(apiTrace.invoicePages.includes(2), "invoice records must load page 2 sequentially");
  assert.ok(apiTrace.orderPages.includes(2), "order picker source must load page 2 sequentially");

  const pendingInvoiceOrders = page.getByRole("table", { name: "待开票列表", exact: true });
  await pendingInvoiceOrders.waitFor();
  await pendingInvoiceOrders.locator('[data-ai-action="invoice.record.create"][data-contract-id="SMOKE-ORDER-002"]').click();
  let drawer = page.getByRole("dialog", { name: /新增开票/ });
  await drawer.waitFor();
  await drawer.getByText("SMOKE-ORDER-002", { exact: true }).first().waitFor();
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  await drawer.waitFor({ state: "detached" });

  await completedInvoiceTab.click();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("invoice-view") === "completed");
  await page.getByRole("table", { name: "已开票列表", exact: true }).waitFor();
  await page.reload({ waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  invoiceViews = page.getByRole("tablist", { name: "开票管理视图", exact: true });
  await invoiceViews.waitFor();
  assert.equal(
    await invoiceViews.getByRole("tab", { name: "已开票" }).getAttribute("aria-selected"),
    "true",
  );
  await page.getByRole("table", { name: "已开票列表", exact: true }).waitFor();
  await invoiceViews.getByRole("tab", { name: "开票流水" }).click();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("invoice-view") === "ledger");

  const invoiceTable = page.getByRole("table", { name: "开票流水列表", exact: true });
  await invoiceTable.waitFor();
  const invoiceReferenceFilter = page.getByLabel("搜索发票号或申请时间", { exact: true });
  await invoiceReferenceFilter.fill("没有匹配的发票");
  await invoiceTable.getByText("暂无开票流水", { exact: true }).waitFor();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("invoice-contract") === "没有匹配的发票");
  await page.getByRole("button", { name: "清除发票号或申请时间筛选", exact: true }).click();

  const listScroll = page.locator(".crm-invoice-list-scroll");
  await listScroll.evaluate((element) => { element.scrollLeft = 180; });
  const listScrollBefore = await listScroll.evaluate((element) => element.scrollLeft);
  await invoiceTable.getByRole("row", { name: "查看开票流水 自动化 CRM 客户", exact: true }).first().click();
  drawer = page.getByRole("dialog", { name: /自动化 CRM 客户 · 开票详情/ });
  await drawer.waitFor();
  assert.equal(
    await drawer.locator("form").evaluate((element) => element.inert),
    false,
    "saved finance details must remain available to assistive technology",
  );
  await drawer.getByRole("heading", { name: "记录信息", exact: true }).waitFor();
  assert.equal(await drawer.getByLabel("说明", { exact: true }).isEditable(), false);
  assert.equal(await drawer.locator("form select").isDisabled(), true);
  await page.waitForFunction(
    (element) => element.getBoundingClientRect().right <= window.innerWidth + 1,
    await drawer.elementHandle(),
  );
  const drawerBox = await drawer.boundingBox();
  assert.ok(
    drawerBox && drawerBox.x >= 0 && drawerBox.x + drawerBox.width <= 1441,
    `invoice drawer must fit the desktop viewport: ${JSON.stringify(drawerBox)}`,
  );
  assert.equal(await drawer.getByText(scopedOrderNo, { exact: true }).count(), 1);
  assert.equal(await drawer.getByRole("button", { name: "去开票", exact: true }).count(), 1);

  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  const companySearchbox = drawer.getByRole("combobox", { name: "我方主体", exact: true });
  assert.equal(await companySearchbox.count(), 1);
  await companySearchbox.click();
  const companyListbox = page.getByRole("listbox", { name: "我方主体", exact: true });
  await companyListbox.waitFor();
  await companySearchbox.press("Escape");
  await companyListbox.waitFor({ state: "detached" });
  await drawer.waitFor();
  assert.equal(
    await page.getByRole("alertdialog", { name: "是否放弃修改", exact: true }).count(),
    0,
    "closing a searchable select with Escape must not close the finance drawer",
  );
  assert.equal(await drawer.getByRole("button", { name: /绑定合同/ }).count(), 1);
  assert.equal(await drawer.getByRole("spinbutton", { name: /本次开票金额/ }).count(), 1);
  assert.equal(await drawer.getByRole("spinbutton", { name: "无合同开票金额", exact: true }).count(), 1);
  await drawer.getByLabel("说明", { exact: true }).fill("自动化编辑后保存");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  let discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(apiTrace.invoiceUpdates.length, 1);
  await invoiceTable.getByRole("row", { name: "查看开票流水 自动化 CRM 客户", exact: true }).first().click();
  drawer = page.getByRole("dialog", { name: /自动化 CRM 客户 · 开票详情/ });
  await drawer.waitFor();

  await drawer.getByRole("button", { name: "去开票", exact: true }).click();
  const issueDialog = page.getByRole("dialog", { name: "开票登记", exact: true });
  await issueDialog.waitFor();
  await issueDialog.getByLabel("发票号（选填）", { exact: true }).fill("");
  const issueButton = issueDialog.getByRole("button", { name: "确认开票", exact: true });
  await issueButton.click();
  await issueDialog.getByRole("alert").getByText("请选择要上传的开票附件", { exact: true }).waitFor();
  await issueDialog.locator('input[type="file"]').setInputFiles({
    name: "issue-proof.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 issue evidence"),
  });
  await issueButton.evaluate((element) => {
    element.click();
    element.click();
  });
  await invoiceIssueGate.started;
  await issueDialog.getByRole("button", { name: "登记中...", exact: true }).waitFor();
  assert.equal(apiTrace.invoiceIssues.length, 1, "repeated issue clicks must send one invoice write request");
  invoiceIssueGate.release();
  drawer = page.getByRole("dialog", { name: /自动化 CRM 客户 · 开票详情/ });
  await drawer.waitFor();
  assert.equal(apiTrace.invoiceIssues[0].payload.invoiceNo, "");
  assert.equal(apiTrace.invoiceIssues[0].payload.invoiceDate, "");
  await mkdir(dirname(outputPath), { recursive: true });
  await page.screenshot({ path: outputPath, fullPage: false });
  await drawer.getByRole("button", { name: "关闭", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(await listScroll.evaluate((element) => element.scrollLeft), listScrollBefore, "opening and closing a detail must preserve horizontal list position");

  await invoiceViews.getByRole("tab", { name: "待开票" }).click();
  const createInvoiceTable = page.getByRole("table", { name: "待开票列表", exact: true });
  const createInvoiceButton = createInvoiceTable.locator('[data-ai-action="invoice.record.create"][data-contract-id="SMOKE-ORDER-002"]');
  await createInvoiceButton.click();
  drawer = page.getByRole("dialog", { name: /新增开票/ });
  await drawer.waitFor();
  const directInvoiceNo = drawer.getByRole("radio", { name: "否", exact: true });
  const directInvoiceYes = drawer.getByRole("radio", { name: "是", exact: true });
  const directInvoiceChoice = drawer.getByRole("group", { name: "是否直接开票", exact: true });
  assert.equal(await directInvoiceNo.isChecked(), true);
  await assertFinanceDrawerFooterDocked(drawer, "直接开票为否时");
  await directInvoiceChoice.getByText("是", { exact: true }).click();
  await drawer.getByRole("button", { name: "保存并开票", exact: true }).waitFor();
  await drawer.getByRole("heading", { name: "上传开票", exact: true }).waitFor();
  await assertFinanceDrawerFooterDocked(drawer, "直接开票为是时");
  await mkdir(dirname(directInvoiceOutputPath), { recursive: true });
  await page.screenshot({ path: directInvoiceOutputPath, fullPage: false });
  await directInvoiceChoice.getByText("否", { exact: true }).click();
  await drawer.getByRole("button", { name: "保存开票申请", exact: true }).waitFor();
  await assertFinanceDrawerFooterDocked(drawer, "直接开票切回否时");
  await drawer.getByRole("spinbutton", { name: /自动化 CRM 订单 002本次开票金额/ }).fill("20");
  const pageScrollBefore = await page.evaluate(() => window.scrollY);
  const saveInvoice = drawer.getByRole("button", { name: "保存开票申请", exact: true });
  await saveInvoice.evaluate((element) => {
    element.click();
    element.click();
  });
  await invoiceCreateGate.started;
  await drawer.getByRole("button", { name: "保存中...", exact: true }).waitFor();
  assert.equal(apiTrace.invoiceCreates.length, 1, "repeated save clicks must create one invoice application");
  invoiceCreateGate.release();
  await drawer.waitFor({ state: "detached" });
  assert.equal(await page.evaluate(() => window.scrollY), pageScrollBefore, "drawer actions must not pull the page to the top");
  const createdInvoicePayload = apiTrace.invoiceCreates.at(-1);
  assert.equal(createdInvoicePayload.contractItems.length, 1);
  assert.equal(createdInvoicePayload.contractItems[0].contractId, "SMOKE-ORDER-002");
  assert.equal(Number(createdInvoicePayload.contractItems[0].amount), 20);
  assert.ok(apiTrace.attachmentUploads >= 1, "issue flow must upload a real multipart attachment");

  await page.getByRole("button", { name: /^收款(?:$|\s)/ }).click();
  await page.waitForFunction(() => window.location.hash === "#/payment");
  let paymentViews = page.getByRole("tablist", { name: "收款管理视图", exact: true });
  await paymentViews.waitFor();
  const pendingPaymentTab = paymentViews.getByRole("tab", { name: "待收款" });
  const completedPaymentTab = paymentViews.getByRole("tab", { name: "已收款" });
  const paymentLedgerTab = paymentViews.getByRole("tab", { name: "收款流水" });
  assert.equal(await pendingPaymentTab.count(), 1);
  assert.equal(await completedPaymentTab.count(), 1);
  assert.equal(await paymentLedgerTab.count(), 1);
  assert.equal(await pendingPaymentTab.getAttribute("aria-selected"), "true");
  assert.equal(await page.evaluate(() => new URL(window.location.href).searchParams.get("payment-view")), null);

  const pendingPaymentOrders = page.getByRole("table", { name: "待收款列表", exact: true });
  await pendingPaymentOrders.waitFor();
  await pendingPaymentOrders.locator('[data-ai-action="payment.record.create"][data-contract-id="SMOKE-ORDER-002"]').click();
  drawer = page.getByRole("dialog", { name: /新增收款/ });
  await drawer.waitFor();
  await drawer.getByText("SMOKE-ORDER-002", { exact: true }).first().waitFor();
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  await drawer.waitFor({ state: "detached" });

  await completedPaymentTab.click();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("payment-view") === "completed");
  await page.getByRole("table", { name: "已收款列表", exact: true }).waitFor();
  await page.reload({ waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  paymentViews = page.getByRole("tablist", { name: "收款管理视图", exact: true });
  await paymentViews.waitFor();
  assert.equal(
    await paymentViews.getByRole("tab", { name: "已收款" }).getAttribute("aria-selected"),
    "true",
  );
  await page.getByRole("table", { name: "已收款列表", exact: true }).waitFor();
  await paymentViews.getByRole("tab", { name: "收款流水" }).click();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("payment-view") === "ledger");

  const paymentTable = page.getByRole("table", { name: "收款流水列表", exact: true });
  await paymentTable.waitFor();
  assert.ok(apiTrace.receiptPages.includes(2), "payment records must load page 2 sequentially");
  const receiptReferenceFilter = page.getByLabel("搜索收款凭证号或登记时间", { exact: true });
  await receiptReferenceFilter.fill("没有匹配的收款");
  await paymentTable.getByText("暂无收款流水", { exact: true }).waitFor();
  await page.getByRole("button", { name: "清除收款凭证号或登记时间筛选", exact: true }).click();
  await paymentTable.getByRole("row", { name: "查看收款流水 自动化 CRM 客户", exact: true }).first().click();
  drawer = page.getByRole("dialog", { name: /自动化 CRM 客户 · 收款详情/ });
  await drawer.waitFor();
  await drawer.getByRole("button", { name: "作废", exact: true }).click();
  const voidDialog = page.getByRole("alertdialog", { name: /确认作废这条收款记录/ });
  await voidDialog.waitFor();
  await voidDialog.getByRole("button", { name: "取消", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  await drawer.getByLabel("说明", { exact: true }).fill("未保存的收款说明");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();
  await drawer.getByRole("button", { name: "关闭", exact: true }).click();
  await drawer.waitFor({ state: "detached" });

  await paymentViews.getByRole("tab", { name: "待收款" }).click();
  const createPaymentTable = page.getByRole("table", { name: "待收款列表", exact: true });
  await createPaymentTable.locator('[data-ai-action="payment.record.create"][data-contract-id="SMOKE-ORDER-002"]').click();
  drawer = page.getByRole("dialog", { name: /新增收款/ });
  await drawer.waitFor();
  await drawer.getByRole("spinbutton", { name: /自动化 CRM 订单 002本次收款金额/ }).fill("5");
  await drawer.locator('input[type="file"]').setInputFiles({
    name: "payment-proof.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 payment evidence"),
  });
  const saveReceipt = drawer.getByRole("button", { name: "保存收款", exact: true });
  await saveReceipt.evaluate((element) => {
    element.click();
    element.click();
  });
  await receiptCreateGate.started;
  await drawer.getByRole("button", { name: "保存中...", exact: true }).waitFor();
  assert.equal(apiTrace.receiptCreates.length, 1, "repeated save clicks must create one receipt");
  receiptCreateGate.release();
  await drawer.waitFor({ state: "detached" });
  assert.equal(apiTrace.receiptCreates.length, 1);
  assert.equal(apiTrace.receiptCreates[0].contractItems.length, 1);
  assert.equal(apiTrace.receiptCreates[0].contractItems[0].contractId, "SMOKE-ORDER-002");
  assert.equal(Number(apiTrace.receiptCreates[0].contractItems[0].amount), 5);
  assert.ok(apiTrace.attachmentUploads >= 2);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), true, "desktop page must not overflow the viewport");

  assert.deepEqual(problems, []);
  console.log(JSON.stringify({
    ok: true,
    screenshot: outputPath,
    directInvoiceScreenshot: directInvoiceOutputPath,
    pages: {
      orders: [...new Set(apiTrace.orderPages)],
      invoices: [...new Set(apiTrace.invoicePages)],
      receipts: [...new Set(apiTrace.receiptPages)],
    },
    attachmentUploads: apiTrace.attachmentUploads,
  }, null, 2));
} finally {
  await browser.close();
}
