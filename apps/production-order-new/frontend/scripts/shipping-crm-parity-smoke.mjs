import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { dirname } from "node:path";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_CUSTOMER,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const outputPath = process.env.SHIPPING_SCREENSHOT_PATH || `/tmp/production-order-shipping-crm-${process.pid}.png`;
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });
const problems = [];

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  const clone = (value) => structuredClone(value);
  const existingAttachmentId = "11111111-1111-4111-8111-111111111111";
  const uploadedAttachmentId = "22222222-2222-4222-8222-222222222222";
  const contractlessShipmentId = "SHIP-RECORD-CONTRACTLESS";
  const contractlessProduct = {
    productId: "CATALOG-CONTRACTLESS-001",
    kingdeeCode: "KD-CONTRACTLESS-001",
    productName: "无合同发货验收产品",
    specModel: "CONTRACTLESS-SPEC",
    brandModel: "无合同品牌",
    unit: "套",
    quantity: 2.125,
  };

  function makeOrder(index) {
    const sequence = String(index).padStart(3, "0");
    const orderNo = `SHIP-ORDER-${sequence}`;
    const completed = index === 2;
    const contractQuantity = completed ? 4 : 10;
    const shippedQuantity = completed ? contractQuantity : 2;
    const remainingQuantity = contractQuantity - shippedQuantity;
    return {
      id: orderNo,
      orderNo,
      contractNo: orderNo,
      name: `发货 CRM 对齐项目 ${sequence}`,
      projectName: `发货 CRM 对齐项目 ${sequence}`,
      customer: `发货 CRM 客户 ${sequence}`,
      customerName: `发货 CRM 客户 ${sequence}`,
      crmCustomerId: `CRM-SHIP-${sequence}`,
      companyEntityId: String(smokeData.crmCompanyEntityA.id),
      sellerName: smokeData.crmCompanyEntityA.companyName,
      signingCompany: smokeData.crmCompanyEntityA.companyName,
      companyBusinessInfo: clone(smokeData.crmCompanyEntityA),
      owner: "自动化销售",
      sales: "自动化销售",
      businessUserName: "自动化商务",
      signingDate: "2099-01-01",
      shipmentStatus: completed ? "已发完" : "部分发货",
      fullyShipped: completed,
      canShip: !completed,
      totalProductQuantity: contractQuantity,
      shippedProductQuantity: shippedQuantity,
      remainingProductQuantity: remainingQuantity,
      lastShipmentDate: "2099-01-02",
      shipmentCount: 1,
      contractDetails: { delivery: { address: `发货验收地址 ${sequence}` } },
      shipmentProducts: [{
        productLineId: `${orderNo}-LINE-1`,
        productNo: `${orderNo}-LINE-1`,
        productName: `发货验收产品 ${sequence}`,
        kingdeeCode: `KD-SHIP-${sequence}`,
        specModel: "CRM-PARITY",
        brandModel: "自动化品牌",
        unit: "台",
        contractQuantity,
        shippedQuantity,
        remainingQuantity,
      }],
    };
  }

  const orderRows = Array.from({ length: 101 }, (_, index) => makeOrder(index + 1));
  const scopedOrderNo = orderRows[0].orderNo;
  const similarOrderNo = `${scopedOrderNo}-A`;
  Object.assign(orderRows[2], {
    id: similarOrderNo,
    orderNo: similarOrderNo,
    contractNo: similarOrderNo,
    name: "发货相似后缀订单",
    projectName: "发货相似后缀订单",
    customer: orderRows[0].customer,
    customerName: orderRows[0].customerName,
    crmCustomerId: orderRows[0].crmCustomerId,
  });
  Object.assign(orderRows[2].shipmentProducts[0], {
    productLineId: `${similarOrderNo}-LINE-1`,
    productNo: `${similarOrderNo}-LINE-1`,
    productName: "发货相似后缀产品",
  });

  function makeShipment(index) {
    const sequence = String(index).padStart(3, "0");
    const order = orderRows[index === 1 ? 0 : Math.min(index, orderRows.length - 1)];
    const shipmentNo = `SHIP-RECORD-${sequence}`;
    return {
      id: shipmentNo,
      shipmentNo,
      kind: "order",
      kindLabel: "订单发货",
      orderNo: order.orderNo,
      contractId: order.orderNo,
      contractNo: order.contractNo,
      projectName: order.projectName,
      customer: order.customerName,
      customerName: order.customerName,
      crmCustomerId: order.crmCustomerId,
      shipmentDate: "2099-01-02",
      shippedAt: "2099-01-02T09:00:00+08:00",
      logisticsCompany: "发货验收物流",
      carrier: "发货验收物流",
      trackingNo: `TRACK-${sequence}`,
      deliveryAddress: `发货验收地址 ${sequence}`,
      shippingAddress: `发货验收地址 ${sequence}`,
      note: "发货 CRM 对齐验收",
      totalQuantity: 2,
      status: "有效",
      statusLabel: "有效",
      recordStatus: "有效",
      canEdit: index === 1,
      createdBy: "自动化验收用户",
      createdByName: "自动化验收用户",
      createdAt: "2099-01-02T09:00:00+08:00",
      updatedAt: "2099-01-02T09:00:00+08:00",
      attachments: index === 1 ? [{
        id: existingAttachmentId,
        attachmentId: existingAttachmentId,
        name: "已有发货凭证.pdf",
        size: 128,
        contentType: "application/pdf",
        url: `/api/production-order-new/crm-parity/shipments/${shipmentNo}/attachments/${existingAttachmentId}`,
      }] : [],
      items: [{
        productLineId: order.shipmentProducts[0].productLineId,
        productNo: order.shipmentProducts[0].productLineId,
        productName: order.shipmentProducts[0].productName,
        kingdeeCode: order.shipmentProducts[0].kingdeeCode,
        specModel: order.shipmentProducts[0].specModel,
        unit: "台",
        contractQuantity: 10,
        shippedQuantity: 2,
        quantity: 2,
      }],
    };
  }

  const shipmentRows = Array.from({ length: 101 }, (_, index) => makeShipment(index + 1));
  const apiTrace = {
    shipmentOrderPages: [],
    shipmentPages: [],
    shipmentOrderScopes: [],
    shipmentScopes: [],
    details: [],
    creates: [],
    updates: [],
    attachmentUploads: [],
    attachmentDeletes: [],
    voids: [],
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
  const createGate = responseGate();
  const updateGate = responseGate();
  const voidGate = responseGate();
  const raceScopedOrderNos = new Set();
  let delayedLoadScope = "";
  let delayedLoadRequestCount = 0;
  let resolveDelayedLoadStarted;
  let releaseDelayedLoad;
  const delayedLoadStarted = new Promise((resolve) => { resolveDelayedLoadStarted = resolve; });
  const delayedLoadRelease = new Promise((resolve) => { releaseDelayedLoad = resolve; });
  let failNextShipmentOrderLoad = false;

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

    if (path === "/api/production-order-new/crm-parity/shipment-contracts" && method === "GET") {
      const requestedOrderNo = url.searchParams.get("orderNo") || "";
      apiTrace.shipmentOrderPages.push(pageNumber);
      apiTrace.shipmentOrderScopes.push({
        orderNo: requestedOrderNo,
        crmCustomerId: url.searchParams.get("crmCustomerId") || "",
      });
      if (delayedLoadScope && requestedOrderNo === delayedLoadScope) {
        delayedLoadRequestCount += 1;
        if (delayedLoadRequestCount >= 2) resolveDelayedLoadStarted();
        await delayedLoadRelease;
        return fulfill({ detail: "过期发货范围加载失败" }, 503);
      }
      if (failNextShipmentOrderLoad) {
        failNextShipmentOrderLoad = false;
        return fulfill({ detail: "发货订单加载失败，请重试" }, 503);
      }
      const responseRows = raceScopedOrderNos.has(requestedOrderNo)
        ? orderRows.filter(row => row.orderNo === requestedOrderNo)
        : orderRows;
      return fulfill(pagedResponse(url, responseRows));
    }
    if (path === "/api/production-order-new/crm-parity/shipments" && method === "GET") {
      const requestedOrderNo = url.searchParams.get("orderNo") || "";
      const requestedContractId = url.searchParams.get("contractId") || "";
      apiTrace.shipmentPages.push(pageNumber);
      apiTrace.shipmentScopes.push({
        orderNo: requestedOrderNo,
        contractId: requestedContractId,
        crmCustomerId: url.searchParams.get("crmCustomerId") || "",
      });
      if (delayedLoadScope && requestedOrderNo === delayedLoadScope) {
        delayedLoadRequestCount += 1;
        if (delayedLoadRequestCount >= 2) resolveDelayedLoadStarted();
        await delayedLoadRelease;
      }
      const responseRows = requestedContractId
        ? shipmentRows.filter(row => row.contractId === requestedContractId)
        : raceScopedOrderNos.has(requestedOrderNo)
          ? shipmentRows.filter(row => row.orderNo === requestedOrderNo)
          : shipmentRows;
      return fulfill({
        ...pagedResponse(url, responseRows),
        statistics: { byCustomer: [], totalFreight: 0 },
      });
    }
    if (path === "/api/production-order-new/crm-parity/shipments" && method === "POST") {
      const payload = request.postDataJSON() || {};
      apiTrace.creates.push(clone(payload));
      const orderNo = payload.orderNo || payload.contractId;
      const order = orderRows.find((row) => row.orderNo === orderNo);
      const hasContract = Boolean(orderNo);
      const shipmentId = hasContract ? "SHIP-RECORD-CREATED" : contractlessShipmentId;
      const item = {
        ...makeShipment(shipmentRows.length + 1),
        id: shipmentId,
        shipmentNo: shipmentId,
        hasContract,
        orderNo: orderNo || "",
        contractId: orderNo || "",
        contractNo: order?.contractNo || orderNo || "",
        projectName: order?.projectName || "",
        customerId: payload.customerId || order?.crmCustomerId || "",
        crmCustomerId: payload.customerId || order?.crmCustomerId || "",
        customer: payload.customerName || order?.customerName || "",
        customerName: payload.customerName || order?.customerName || "",
        customerBusinessInfo: clone(payload.customerBusinessInfo || {}),
        companyEntityId: payload.companyEntityId || "",
        companyName: payload.companyName || "",
        companyBusinessInfo: clone(payload.companyBusinessInfo || {}),
        shipmentDate: payload.shipmentDate,
        logisticsCompany: payload.logisticsCompany,
        carrier: payload.logisticsCompany,
        trackingNo: payload.trackingNo,
        deliveryAddress: payload.deliveryAddress,
        shippingAddress: payload.deliveryAddress,
        note: payload.note,
        totalQuantity: (payload.items || []).reduce((sum, row) => sum + Number(row.quantity || 0), 0),
        updatedAt: "2099-01-02T11:00:00+08:00",
        canEdit: true,
        recordStatus: "有效",
        attachments: [],
        items: (payload.items || []).map((row, index) => ({
          ...order?.shipmentProducts?.find((product) => product.productLineId === row.productLineId),
          ...row,
          id: row.id || `${shipmentId}-ITEM-${index + 1}`,
          productNo: row.productLineId || `${shipmentId}-ITEM-${index + 1}`,
          productLineId: row.productLineId || `${shipmentId}-ITEM-${index + 1}`,
          splitProductLineId: row.productLineId || `${shipmentId}-ITEM-${index + 1}`,
          sourceGroup: hasContract ? "contract" : "other",
          contractQuantity: hasContract ? Number(
            order?.shipmentProducts?.find((product) => product.productLineId === row.productLineId)?.contractQuantity || 0,
          ) : 0,
          splitQuantity: hasContract ? Number(
            order?.shipmentProducts?.find((product) => product.productLineId === row.productLineId)?.contractQuantity || 0,
          ) : 0,
          shippedQuantity: Number(row.quantity || 0),
        })),
      };
      shipmentRows.unshift(item);
      if (hasContract) {
        createGate.markStarted();
        await createGate.response;
      }
      return fulfill({ ok: true, created: true, item: clone(item) }, 201);
    }

    const attachmentMatch = path.match(/^\/api\/production-order-new\/crm-parity\/shipments\/([^/]+)\/attachments\/([^/]+)$/);
    if (attachmentMatch && method === "DELETE") {
      const shipmentNo = decodeURIComponent(attachmentMatch[1]);
      const attachmentId = decodeURIComponent(attachmentMatch[2]);
      apiTrace.attachmentDeletes.push({ shipmentNo, attachmentId });
      const shipment = shipmentRows.find((row) => row.shipmentNo === shipmentNo);
      if (shipment) shipment.attachments = shipment.attachments.filter((item) => item.id !== attachmentId);
      return fulfill({ ok: true, deleted: true });
    }

    const attachmentCollectionMatch = path.match(/^\/api\/production-order-new\/crm-parity\/shipments\/([^/]+)\/attachments$/);
    if (attachmentCollectionMatch && method === "POST") {
      const shipmentNo = decodeURIComponent(attachmentCollectionMatch[1]);
      const contentType = request.headers()["content-type"] || "";
      const body = request.postDataBuffer();
      apiTrace.attachmentUploads.push({
        shipmentNo,
        contentType,
        body: body?.toString("latin1") || "",
      });
      const shipment = shipmentRows.find((row) => row.shipmentNo === shipmentNo);
      const uploaded = {
        id: uploadedAttachmentId,
        attachmentId: uploadedAttachmentId,
        name: "新增发货凭证.pdf",
        size: 30,
        contentType: "application/pdf",
        url: `/api/production-order-new/crm-parity/shipments/${shipmentNo}/attachments/${uploadedAttachmentId}`,
      };
      if (shipment) shipment.attachments.push(uploaded);
      return fulfill({ ok: true, attachments: clone(shipment?.attachments || [uploaded]) }, 201);
    }

    const shipmentMatch = path.match(/^\/api\/production-order-new\/crm-parity\/shipments\/([^/]+)$/);
    if (shipmentMatch && method === "GET") {
      const shipmentNo = decodeURIComponent(shipmentMatch[1]);
      apiTrace.details.push(shipmentNo);
      const shipment = shipmentRows.find((row) => row.shipmentNo === shipmentNo);
      return fulfill({ ok: true, item: clone(shipment) });
    }
    if (shipmentMatch && method === "PUT") {
      const shipmentNo = decodeURIComponent(shipmentMatch[1]);
      const payload = request.postDataJSON() || {};
      apiTrace.updates.push({ shipmentNo, payload: clone(payload) });
      const shipment = shipmentRows.find((row) => row.shipmentNo === shipmentNo);
      const existingItems = shipment?.items || [];
      const items = (payload.items || []).map((item) => ({
        ...(existingItems.find((row) => (
          (item.productLineId && row.productLineId === item.productLineId)
          || (item.id && row.id === item.id)
          || (!item.productLineId && row.productName === item.productName)
        )) || {}),
        ...item,
        shippedQuantity: Number(item.quantity || 0),
      }));
      Object.assign(shipment, {
        ...payload,
        shipmentNo,
        items,
        totalQuantity: items.reduce((sum, item) => sum + Number(item.quantity || 0), 0),
        updatedAt: "2099-01-03T10:00:00+08:00",
        canEdit: true,
        recordStatus: "有效",
      });
      if (shipmentNo !== contractlessShipmentId) {
        updateGate.markStarted();
        await updateGate.response;
      }
      return fulfill({ ok: true, item: clone(shipment) });
    }
    if (shipmentMatch && method === "DELETE") {
      const shipmentNo = decodeURIComponent(shipmentMatch[1]);
      apiTrace.voids.push(shipmentNo);
      const shipment = shipmentRows.find((row) => row.shipmentNo === shipmentNo);
      Object.assign(shipment, {
        status: "已作废",
        statusLabel: "已作废",
        recordStatus: "已作废",
        canEdit: false,
        updatedAt: "2099-01-04T10:00:00+08:00",
      });
      if (shipmentNo !== contractlessShipmentId) {
        voidGate.markStarted();
        await voidGate.response;
      }
      return fulfill({ ok: true, deleted: true, item: clone(shipment) });
    }
    return route.fallback();
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  async function waitForApplication() {
    await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
    await page.getByRole("tablist", { name: "发货管理视图", exact: true }).waitFor();
  }

  async function currentShippingView() {
    return page.evaluate(() => new URL(window.location.href).searchParams.get("shipping-view"));
  }

  async function assertVerticalRegions(header, body, footer, label) {
    const [headerBox, bodyBox, footerBox] = await Promise.all([
      header.boundingBox(),
      body.boundingBox(),
      footer.boundingBox(),
    ]);
    assert.ok(headerBox && bodyBox && footerBox, `${label} regions must be measurable`);
    assert.ok(headerBox.y + headerBox.height <= bodyBox.y + 1, `${label} header must not overlap body`);
    assert.ok(bodyBox.y + bodyBox.height <= footerBox.y + 1, `${label} body must not overlap footer`);
    assert.ok(footerBox.y + footerBox.height <= 901, `${label} footer must remain inside the viewport`);
  }

  const tabsHost = page.locator("#production-order-tabs-host");
  const shippingSurface = page.locator('[data-crm-parity-page="shipping"]');
  const scopedUrl = new URL(baseUrl);
  scopedUrl.searchParams.set("shipping-order", scopedOrderNo);
  scopedUrl.searchParams.set("shipping-crm-customer", orderRows[0].crmCustomerId);
  scopedUrl.searchParams.set("shipping-q", "不应继承的旧搜索");
  scopedUrl.searchParams.set("shipping-page", "4");
  scopedUrl.hash = "/shipping";
  await page.goto(scopedUrl.href, { waitUntil: "load" });
  await waitForApplication();
  try {
    await page.waitForFunction((orderNo) => (
      new URL(window.location.href).searchParams.get("shipping-order-no") === orderNo
      && !new URL(window.location.href).searchParams.has("shipping-order")
    ), scopedOrderNo);
  } catch (error) {
    throw new Error(`shipping order scope URL was not normalized; actual URL: ${page.url()}`, { cause: error });
  }
  assert.equal(new URL(page.url()).searchParams.get("shipping-page"), null, "an order handoff must always start on page 1");

  let scopedTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  const scopedPendingTable = page.getByRole("table", { name: "待发货合同列表", exact: true });
  await scopedPendingTable.waitFor();
  assert.equal(await page.getByRole("searchbox", { name: "搜索发货数据", exact: true }).inputValue(), "", "order handoff must remain independent from free search");
  assert.equal(await scopedPendingTable.getByText(scopedOrderNo, { exact: true }).count(), 1, "scoped order must be visible");
  assert.equal(await scopedPendingTable.getByText(similarOrderNo, { exact: true }).count(), 0, "similar order number must not leak into pending shipments");
  assert.ok(
    apiTrace.shipmentOrderScopes.slice(0, 2).every((scope) => (
      scope.orderNo === scopedOrderNo && scope.crmCustomerId === orderRows[0].crmCustomerId
    )),
    "shipment order requests must carry exact orderNo and CRM customer id",
  );
  assert.ok(
    apiTrace.shipmentScopes.slice(0, 2).every((scope) => (
      scope.orderNo === scopedOrderNo && scope.crmCustomerId === orderRows[0].crmCustomerId
    )),
    "shipment ledger requests must carry exact orderNo and CRM customer id",
  );

  await scopedTabs.getByRole("tab", { name: "发货流水", exact: true }).click();
  const scopedLedgerTable = page.getByRole("table", { name: "发货流水列表", exact: true });
  await scopedLedgerTable.waitFor();
  assert.equal(await scopedLedgerTable.getByText(scopedOrderNo, { exact: true }).count(), 1, "scoped shipment ledger must include the source order");
  assert.equal(await scopedLedgerTable.getByText(similarOrderNo, { exact: true }).count(), 0, "similar order number must not leak into shipment ledger");

  const exitOrderScope = page.getByRole("button", { name: `退出订单 ${scopedOrderNo} 上下文`, exact: true });
  await exitOrderScope.waitFor();
  const unscopedOrderRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === "/api/production-order-new/crm-parity/shipment-contracts" && !url.searchParams.has("orderNo");
  });
  const unscopedShipmentRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return url.pathname === "/api/production-order-new/crm-parity/shipments" && !url.searchParams.has("orderNo");
  });
  await exitOrderScope.click();
  await Promise.all([unscopedOrderRequest, unscopedShipmentRequest]);
  await exitOrderScope.waitFor({ state: "detached" });
  await scopedLedgerTable.getByRole("row", { name: "查看发货流水 2099-01-02 发货相似后缀订单", exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("shipping-order-no"), null, "leaving order scope must clear its URL key");
  assert.equal(new URL(page.url()).searchParams.get("shipping-crm-customer"), null, "leaving order scope must clear the paired CRM customer key");

  const staleOrder = orderRows[3];
  const latestOrder = orderRows[4];
  raceScopedOrderNos.add(staleOrder.orderNo);
  raceScopedOrderNos.add(latestOrder.orderNo);
  delayedLoadScope = staleOrder.orderNo;
  await page.evaluate(({ orderNo, customerId }) => {
    const url = new URL(window.location.href);
    url.searchParams.set("shipping-view", "pending");
    url.searchParams.set("shipping-order-no", orderNo);
    url.searchParams.set("shipping-crm-customer", customerId);
    url.searchParams.set("shipping-page", "6");
    window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, { orderNo: staleOrder.orderNo, customerId: staleOrder.crmCustomerId });
  await delayedLoadStarted;

  await page.evaluate(({ orderNo, customerId }) => {
    const url = new URL(window.location.href);
    url.searchParams.set("shipping-order-no", orderNo);
    url.searchParams.set("shipping-crm-customer", customerId);
    url.searchParams.set("shipping-order", "STALE-LEGACY-ORDER");
    url.searchParams.set("orderNo", "STALE-GENERIC-ORDER");
    url.searchParams.set("crmCustomerId", "STALE-GENERIC-CUSTOMER");
    url.searchParams.set("shipping-page", "7");
    window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, { orderNo: latestOrder.orderNo, customerId: latestOrder.crmCustomerId });
  const racePendingTable = page.getByRole("table", { name: "待发货合同列表", exact: true });
  const latestScopeExit = page.getByRole("button", { name: `退出订单 ${latestOrder.orderNo} 上下文`, exact: true });
  await latestScopeExit.waitFor();
  await racePendingTable.getByText(latestOrder.orderNo, { exact: true }).waitFor();
  assert.equal(await racePendingTable.getByText(staleOrder.orderNo, { exact: true }).count(), 0, "the previous scope must not leak into the latest handoff");
  assert.equal(new URL(page.url()).searchParams.get("shipping-order-no"), latestOrder.orderNo, "the canonical order scope must win over legacy aliases");
  assert.equal(new URL(page.url()).searchParams.get("shipping-crm-customer"), latestOrder.crmCustomerId, "the customer scope must come from the same canonical source");
  assert.equal(new URL(page.url()).searchParams.get("shipping-order"), null);
  assert.equal(new URL(page.url()).searchParams.get("orderNo"), null);
  assert.equal(new URL(page.url()).searchParams.get("crmCustomerId"), null);
  assert.equal(new URL(page.url()).searchParams.get("shipping-page"), null, "a popstate handoff must also normalize to page 1");
  releaseDelayedLoad();
  await page.waitForTimeout(120);
  assert.equal(await racePendingTable.getByText(latestOrder.orderNo, { exact: true }).count(), 1, "a stale response must not overwrite the latest scope");
  assert.equal(await racePendingTable.getByText(staleOrder.orderNo, { exact: true }).count(), 0);
  assert.equal(await page.locator("#shipment-view-panel [role='alert']").count(), 0, "a stale failure must not replace the latest successful state");
  assert.equal(await page.getByRole("button", { name: "刷新发货数据", exact: true }).isDisabled(), false, "a stale request must not leave the latest view loading");
  const expectedStaleLoadFailure = problems.findIndex(problem => problem.includes("status of 503"));
  if (expectedStaleLoadFailure >= 0) problems.splice(expectedStaleLoadFailure, 1);
  await latestScopeExit.click();
  await latestScopeExit.waitFor({ state: "detached" });

  const customerOnly = orderRows[5];
  await page.evaluate((customerId) => {
    const url = new URL(window.location.href);
    url.searchParams.set("shipping-crm-customer", customerId);
    window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, customerOnly.crmCustomerId);
  const customerScopeExit = page.getByRole("button", { name: `退出客户 ${customerOnly.crmCustomerId} 上下文`, exact: true });
  await customerScopeExit.waitFor();
  await racePendingTable.getByText(customerOnly.orderNo, { exact: true }).waitFor();
  await customerScopeExit.click();
  await customerScopeExit.waitFor({ state: "detached" });

  await page.goto(`${baseUrl}#/shipping`, { waitUntil: "load" });
  await waitForApplication();

  let viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  assert.match(await viewTabs.locator("..").getAttribute("class"), /border-b/, "shipping views must retain the embedded CRM tab rail");
  assert.equal(await tabsHost.getByRole("tablist", { name: "发货管理视图", exact: true }).count(), 0);
  assert.equal(await page.locator(".module-content").getByRole("tablist", { name: "发货管理视图", exact: true }).count(), 1);
  const pendingTab = viewTabs.getByRole("tab", { name: "待发货合同", exact: true });
  const completedTab = viewTabs.getByRole("tab", { name: "已发货合同", exact: true });
  const ledgerTab = viewTabs.getByRole("tab", { name: "发货流水", exact: true });
  assert.equal(await pendingTab.count(), 1);
  assert.equal(await completedTab.count(), 1);
  assert.equal(await ledgerTab.count(), 1);
  assert.equal(await pendingTab.getAttribute("aria-selected"), "true");
  assert.equal(await currentShippingView(), null);
  assert.deepEqual(apiTrace.shipmentOrderPages.slice(0, 2), [1, 2]);
  assert.deepEqual(apiTrace.shipmentPages.slice(0, 2), [1, 2]);

  await completedTab.click();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("shipping-view") === "completed");
  await page.getByRole("table", { name: "已发货合同列表", exact: true }).waitFor();
  await page.reload({ waitUntil: "load" });
  await waitForApplication();
  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  assert.equal(
    await viewTabs.getByRole("tab", { name: "已发货合同", exact: true }).getAttribute("aria-selected"),
    "true",
  );

  await viewTabs.getByRole("tab", { name: "发货流水", exact: true }).click();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("shipping-view") === "ledger");
  await page.getByRole("table", { name: "发货流水列表", exact: true }).waitFor();
  await page.reload({ waitUntil: "load" });
  await waitForApplication();
  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  assert.equal(
    await viewTabs.getByRole("tab", { name: "发货流水", exact: true }).getAttribute("aria-selected"),
    "true",
  );

  await page.evaluate(() => {
    const url = new URL(window.location.href);
    url.searchParams.set("shipping-view", "ledger");
    url.searchParams.set("shipping-q", "发货");
    url.searchParams.set("shipping-page", "3");
    window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("shipping-page") === "3");
  await page.getByText("3 / 6", { exact: true }).waitFor();

  await page.goto(`${baseUrl}#/shipping`, { waitUntil: "load" });
  await waitForApplication();
  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });

  await viewTabs.getByRole("tab", { name: "待发货合同", exact: true }).click();
  await page.waitForFunction(() => !new URL(window.location.href).searchParams.has("shipping-view"));
  const pendingTable = page.getByRole("table", { name: "待发货合同列表", exact: true });
  await pendingTable.waitFor();

  const shippingSearch = page.getByRole("searchbox", { name: "搜索发货数据", exact: true });
  await shippingSearch.fill("不存在的发货订单空态");
  await pendingTable.getByText("暂无待发货合同", { exact: true }).waitFor();
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("shipping-q") === "不存在的发货订单空态");
  await page.getByRole("button", { name: "清除发货搜索", exact: true }).click();
  await pendingTable.getByRole("row", { name: "查看合同详情：发货 CRM 对齐项目 001", exact: true }).waitFor();

  failNextShipmentOrderLoad = true;
  await page.getByRole("button", { name: "刷新发货数据", exact: true }).click();
  const loadAlert = page.locator("#shipment-view-panel [role='alert']");
  await loadAlert.waitFor();
  assert.match(await loadAlert.innerText(), /重试/, "shipping load errors must remain readable until retried");
  assert.equal(await loadAlert.getByRole("button", { name: "重试", exact: true }).count(), 1, "shipping load errors must expose a persistent retry action");
  await loadAlert.getByRole("button", { name: "重试", exact: true }).click();
  await loadAlert.waitFor({ state: "detached" });
  await pendingTable.getByRole("row", { name: "查看合同详情：发货 CRM 对齐项目 001", exact: true }).waitFor();
  const expectedLoadFailure = problems.findIndex((problem) => problem.includes("status of 503"));
  if (expectedLoadFailure >= 0) problems.splice(expectedLoadFailure, 1);

  const globalCreateTrigger = shippingSurface.locator('[data-ai-action="shipment.record.create-global"]');
  await globalCreateTrigger.click();
  await page.getByRole("dialog", { name: "新增发货", exact: true }).waitFor();
  let contractlessDrawer = page.getByRole("dialog").filter({
    has: page.locator("#shipment-drawer-title"),
  });
  const optionalContract = contractlessDrawer.getByRole("combobox", { name: "绑定合同（选填）", exact: true });
  assert.equal(await optionalContract.inputValue(), "", "global shipment creation must default to contractless mode");

  const customerPicker = contractlessDrawer.getByLabel("选择发货客户", { exact: true });
  await customerPicker.fill(SMOKE_CUSTOMER.name);
  const customerOption = contractlessDrawer.getByRole("option").filter({ hasText: SMOKE_CUSTOMER.name }).first();
  await customerOption.waitFor();
  await customerOption.click();
  assert.equal(await customerPicker.inputValue(), SMOKE_CUSTOMER.shortName, "the CRM customer short name must remain selected");

  const companyPicker = contractlessDrawer.getByRole("combobox", { name: "我方主体", exact: true });
  await companyPicker.click();
  await page.getByRole("option", { name: smokeData.crmCompanyEntityA.companyName, exact: true }).click();
  assert.equal(await companyPicker.inputValue(), smokeData.crmCompanyEntityA.companyName);

  await contractlessDrawer.getByLabel("第1行产品名称", { exact: true }).fill(contractlessProduct.productName);
  await contractlessDrawer.getByLabel("第1行产品ID", { exact: true }).fill(contractlessProduct.productId);
  await contractlessDrawer.getByLabel("第1行金蝶代码", { exact: true }).fill(contractlessProduct.kingdeeCode);
  await contractlessDrawer.getByLabel("第1行规格型号", { exact: true }).fill(contractlessProduct.specModel);
  await contractlessDrawer.getByLabel("第1行品牌型号", { exact: true }).fill(contractlessProduct.brandModel);
  await contractlessDrawer.getByLabel("第1行单位", { exact: true }).fill(contractlessProduct.unit);
  await contractlessDrawer.getByLabel("第1行发货数量", { exact: true }).fill(String(contractlessProduct.quantity));
  await contractlessDrawer.getByRole("button", { name: "新增无合同发货产品", exact: true }).click();
  await contractlessDrawer.getByLabel("第2行产品名称", { exact: true }).fill("无合同发货赠品");
  await contractlessDrawer.getByLabel("第2行单位", { exact: true }).fill("件");
  await contractlessDrawer.getByLabel("第2行发货数量", { exact: true }).fill("0.375");
  await contractlessDrawer.getByLabel("物流公司", { exact: true }).fill("无合同验收物流");
  await contractlessDrawer.getByLabel("物流单号", { exact: true }).fill("TRACK-CONTRACTLESS-CREATED");
  await contractlessDrawer.getByLabel("实际运费", { exact: true }).fill("26.80");
  await contractlessDrawer.locator('input[type="file"]').setInputFiles({
    name: "无合同发货凭证.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 contractless shipping evidence"),
  });
  await contractlessDrawer.getByText("待上传", { exact: true }).waitFor();

  const contractlessCreateRequest = page.waitForRequest((request) => (
    request.method() === "POST"
    && new URL(request.url()).pathname === "/api/production-order-new/crm-parity/shipments"
  ));
  await contractlessDrawer.locator('[data-ai-action="shipment.record.save"]').click();
  await contractlessCreateRequest;
  await contractlessDrawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).waitFor();
  const contractlessUploads = apiTrace.attachmentUploads.filter((entry) => entry.shipmentNo === contractlessShipmentId);
  assert.equal(contractlessUploads.length, 1, "a contractless shipment must upload its own pending attachment");
  assert.match(contractlessUploads[0].contentType, /^multipart\/form-data;\s*boundary=/i);
  await contractlessDrawer.getByText("新增发货凭证.pdf", { exact: true }).waitFor();

  const contractlessCreate = apiTrace.creates.find((payload) => !payload.contractId);
  assert.ok(contractlessCreate, "global shipment creation must send a contractless request");
  assert.equal(contractlessCreate.customerId, SMOKE_CUSTOMER.id);
  assert.equal(contractlessCreate.customerName, SMOKE_CUSTOMER.shortName);
  assert.equal(contractlessCreate.customerBusinessInfo.fullName, SMOKE_CUSTOMER.fullName);
  assert.equal(contractlessCreate.companyEntityId, String(smokeData.crmCompanyEntityA.id));
  assert.equal(contractlessCreate.companyName, smokeData.crmCompanyEntityA.companyName);
  assert.equal(contractlessCreate.companyBusinessInfo.taxNumber, smokeData.crmCompanyEntityA.taxNumber);
  assert.deepEqual(contractlessCreate.items, [
    { ...contractlessProduct, productLineId: "" },
    {
      productLineId: "",
      productId: "",
      kingdeeCode: "",
      productName: "无合同发货赠品",
      specModel: "",
      brandModel: "",
      unit: "件",
      quantity: 0.375,
    },
  ]);

  await contractlessDrawer.getByRole("button", { name: "关闭发货详情", exact: true }).click();
  await contractlessDrawer.waitFor({ state: "detached" });
  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  await viewTabs.getByRole("tab", { name: "发货流水", exact: true }).click();
  let contractlessLedger = page.getByRole("table", { name: "发货流水列表", exact: true });
  let contractlessRow = contractlessLedger.locator("tbody tr").filter({ hasText: "TRACK-CONTRACTLESS-CREATED" });
  await contractlessRow.waitFor();
  assert.equal(await contractlessRow.getByText(SMOKE_CUSTOMER.shortName, { exact: true }).count(), 1);
  assert.equal(await contractlessRow.getByText(contractlessProduct.productName, { exact: false }).count(), 1);
  const contractScopedShipments = await page.evaluate(async (contractId) => {
    const response = await fetch(`/api/production-order-new/crm-parity/shipments?contractId=${encodeURIComponent(contractId)}&page=1&pageSize=100`);
    return response.json();
  }, scopedOrderNo);
  assert.ok(contractScopedShipments.items.length > 0, "the contract scope fixture must include its linked shipment");
  assert.equal(
    contractScopedShipments.items.some((item) => item.id === contractlessShipmentId),
    false,
    "contractId filtering must never mix contractless shipments into an order ledger",
  );
  assert.equal(
    contractScopedShipments.items.every((item) => item.contractId === scopedOrderNo),
    true,
    "contractId filtering must only return shipments linked to that exact order",
  );

  await contractlessRow.click();
  contractlessDrawer = page.getByRole("dialog").filter({
    has: page.locator("#shipment-drawer-title"),
  });
  await contractlessDrawer.waitFor();
  assert.equal(
    await contractlessDrawer.getByLabel("物流单号", { exact: true }).inputValue(),
    "TRACK-CONTRACTLESS-CREATED",
    "reopening a contractless shipment must preserve its tracking number",
  );
  await contractlessDrawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).click();
  assert.equal(await contractlessDrawer.getByRole("combobox", { name: "绑定合同（选填）", exact: true }).isDisabled(), true, "editing must not switch a saved contractless shipment into contract mode");
  assert.equal(await contractlessDrawer.getByLabel("选择发货客户", { exact: true }).inputValue(), SMOKE_CUSTOMER.shortName);
  assert.equal(await contractlessDrawer.getByRole("combobox", { name: "我方主体", exact: true }).inputValue(), smokeData.crmCompanyEntityA.companyName);
  assert.equal(await contractlessDrawer.getByLabel("第1行产品名称", { exact: true }).inputValue(), contractlessProduct.productName);
  assert.equal(await contractlessDrawer.getByLabel("第1行发货数量", { exact: true }).inputValue(), String(contractlessProduct.quantity));
  await contractlessDrawer.getByLabel("物流单号", { exact: true }).fill("TRACK-CONTRACTLESS-EDITED");
  await contractlessDrawer.getByLabel("第1行发货数量", { exact: true }).fill("1.625");

  const contractlessUpdateRequest = page.waitForRequest((request) => (
    request.method() === "PUT"
    && new URL(request.url()).pathname.endsWith(`/crm-parity/shipments/${contractlessShipmentId}`)
  ));
  await contractlessDrawer.locator('[data-ai-action="shipment.record.save"]').click();
  await contractlessUpdateRequest;
  await contractlessDrawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).waitFor();
  const contractlessUpdate = apiTrace.updates.find((entry) => entry.shipmentNo === contractlessShipmentId);
  assert.ok(contractlessUpdate, "a reopened contractless shipment must remain editable");
  assert.equal(contractlessUpdate.payload.contractId, "");
  assert.equal(contractlessUpdate.payload.trackingNo, "TRACK-CONTRACTLESS-EDITED");
  assert.equal(contractlessUpdate.payload.items[0].productName, contractlessProduct.productName);
  assert.equal(Number(contractlessUpdate.payload.items[0].quantity), 1.625);

  await contractlessDrawer.getByRole("button", { name: "作废", exact: true }).click();
  const contractlessVoidDialog = page.getByRole("alertdialog", { name: "确认作废发货记录？", exact: true });
  await contractlessVoidDialog.waitFor();
  await contractlessVoidDialog.getByRole("button", { name: "确认作废", exact: true }).click();
  await contractlessVoidDialog.waitFor({ state: "detached" });
  assert.equal(apiTrace.voids.filter((shipmentNo) => shipmentNo === contractlessShipmentId).length, 1, "contractless shipment voiding must send exactly one request");
  await contractlessDrawer.locator("header p").filter({ hasText: "无合同发货 · 已作废" }).waitFor();
  await contractlessDrawer.getByRole("button", { name: "关闭发货详情", exact: true }).click();
  await contractlessDrawer.waitFor({ state: "detached" });
  contractlessLedger = page.getByRole("table", { name: "发货流水列表", exact: true });
  contractlessRow = contractlessLedger.locator("tbody tr").filter({ hasText: "TRACK-CONTRACTLESS-EDITED" });
  await contractlessRow.waitFor();
  await contractlessRow.getByText("已作废", { exact: true }).waitFor();

  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  await viewTabs.getByRole("tab", { name: "待发货合同", exact: true }).click();
  await pendingTable.waitFor();

  const listSurface = page.locator("#shipment-view-panel > section");
  await assertVerticalRegions(
    listSurface.locator(":scope > header"),
    listSurface.locator(":scope > .crm-shipment-table-scroll"),
    listSurface.locator(":scope > footer"),
    "shipping list",
  );

  const tableScroll = page.locator(".crm-shipment-table-scroll");
  const pendingRow = pendingTable.getByRole("row", { name: "查看合同详情：发货 CRM 对齐项目 001", exact: true });
  const pendingRowBox = await pendingRow.boundingBox();
  assert.ok(pendingRowBox, "pending shipment row must be measurable");
  const startX = pendingRowBox.x + Math.min(700, pendingRowBox.width - 40);
  const dragY = pendingRowBox.y + pendingRowBox.height / 2;
  await page.mouse.move(startX, dragY);
  await page.mouse.down();
  await page.mouse.move(startX - 140, dragY, { steps: 8 });
  await page.mouse.up();
  await page.waitForTimeout(120);
  assert.ok(await tableScroll.evaluate((element) => element.scrollLeft) > 0, "table must scroll horizontally when dragged");
  const listScrollBefore = await tableScroll.evaluate((element) => element.scrollLeft);
  assert.equal(await page.getByRole("dialog").count(), 0, "dragging a table row must not open the shipment drawer");

  await pendingRow.click();
  const contractDrawer = page.getByRole("dialog", { name: "发货 CRM 对齐项目 001", exact: true });
  await contractDrawer.waitFor();
  await contractDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await contractDrawer.waitFor({ state: "detached" });
  await pendingRow.getByRole("button", { name: "登记发货：发货 CRM 对齐项目 001", exact: true }).click();
  let drawer = page.getByRole("dialog").filter({
    has: page.locator("#shipment-drawer-title"),
  });
  await drawer.waitFor();
  const orderPicker = drawer.getByRole("combobox", { name: "绑定合同（选填）", exact: true });
  assert.match(await orderPicker.inputValue(), /SHIP-ORDER-001/);
  assert.equal(await drawer.getByRole("button", { name: "保存", exact: true }).count(), 1);
  await drawer.getByRole("checkbox", { name: "选择发货验收产品 001发货", exact: true }).check();
  await drawer.getByRole("button", { name: "保存", exact: true }).evaluate((element) => {
    element.click();
    element.click();
  });
  await createGate.started;
  await drawer.getByRole("button", { name: "保存中...", exact: true }).waitFor();
  assert.equal(apiTrace.creates.filter((payload) => payload.contractId === "SHIP-ORDER-001").length, 1, "repeated shipment save clicks must send one create request");
  assert.equal(await drawer.getByRole("button", { name: "发货处理中，请稍候", exact: true }).isDisabled(), true, "shipment drawer close must be disabled while saving");
  assert.equal(await drawer.getByRole("button", { name: "取消", exact: true }).isDisabled(), true, "shipment cancel must be disabled while saving");
  await page.keyboard.press("Escape");
  await page.mouse.click(12, 450);
  assert.equal(await drawer.isVisible(), true, "Escape and backdrop clicks must not close an in-flight shipment save");
  createGate.release();
  await drawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).waitFor();
  const linkedCreate = apiTrace.creates.find((payload) => payload.contractId === "SHIP-ORDER-001");
  assert.ok(linkedCreate);
  assert.equal(linkedCreate.updatedAt, "");
  assert.equal(linkedCreate.items.length, 1);
  assert.equal(linkedCreate.items[0].productLineId, "SHIP-ORDER-001-LINE-1");
  assert.equal(linkedCreate.items[0].quantity, 8);
  await drawer.getByRole("button", { name: "关闭发货详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(await tableScroll.evaluate((element) => element.scrollLeft), listScrollBefore, "closing a shipment drawer must preserve horizontal list position");

  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  await viewTabs.getByRole("tab", { name: "已发货合同", exact: true }).click();
  const completedTable = page.getByRole("table", { name: "已发货合同列表", exact: true });
  await completedTable.waitFor();
  const completedRow = completedTable.getByRole("row", { name: "查看合同详情：发货 CRM 对齐项目 002", exact: true });
  const completedCreate = completedRow.getByRole("button", { name: "登记发货：发货 CRM 对齐项目 002", exact: true });
  assert.equal(await completedCreate.isDisabled(), true, "a fully shipped contract must keep registration unavailable in the frozen operation column");
  await completedRow.click();
  const completedContractDrawer = page.getByRole("dialog", { name: "发货 CRM 对齐项目 002", exact: true });
  await completedContractDrawer.waitFor();
  await completedContractDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await completedContractDrawer.waitFor({ state: "detached" });

  viewTabs = shippingSurface.getByRole("tablist", { name: "发货管理视图", exact: true });
  await viewTabs.getByRole("tab", { name: "发货流水", exact: true }).click();
  const ledgerTable = page.getByRole("table", { name: "发货流水列表", exact: true });
  await ledgerTable.waitFor();
  await ledgerTable.getByRole("row", { name: "查看发货流水 2099-01-02 发货 CRM 对齐项目 001", exact: true }).click();
  drawer = page.getByRole("dialog").filter({
    has: page.locator("#shipment-drawer-title"),
  });
  await drawer.waitFor();
  await drawer.evaluate((element) => {
    for (const animation of element.getAnimations({ subtree: true })) animation.finish();
  });

  const existingShipmentProductRow = drawer
    .getByRole("table", { name: "合同产品发货数量", exact: true })
    .getByRole("row")
    .filter({ hasText: "发货验收产品 001" });
  const existingShipmentProductCells = await existingShipmentProductRow.locator("td").allTextContents();
  assert.equal(existingShipmentProductCells[4].trim(), "10", "contract quantity must remain 10");
  assert.equal(existingShipmentProductCells[5].trim(), "2", "shipped quantity must remain 2");
  assert.equal(existingShipmentProductCells[6].trim(), "8", "pending quantity must show the true remaining 8");
  assert.equal(existingShipmentProductCells[7].trim(), "2", "the current shipment must remain 2");

  await assertVerticalRegions(
    drawer.locator(":scope > header"),
    drawer.locator(':scope > [data-ai-component="shipment-drawer-scroll-body"]'),
    drawer.locator(":scope > footer"),
    "shipment drawer",
  );
  const shipmentDrawerBox = await drawer.boundingBox();
  const shipmentDrawerBody = drawer.locator(':scope > [data-ai-component="shipment-drawer-scroll-body"]');
  assert.ok(shipmentDrawerBox, "shipment drawer must be measurable");
  assert.ok(
    shipmentDrawerBox.x >= -1 && shipmentDrawerBox.x + shipmentDrawerBox.width <= 1441,
    `shipment drawer must remain inside the desktop viewport: ${JSON.stringify(shipmentDrawerBox)}`,
  );
  assert.equal(
    await shipmentDrawerBody.evaluate((element) => element.scrollWidth <= element.clientWidth + 1),
    true,
    "shipment drawer body must not horizontally clip its form sections",
  );
  await mkdir(dirname(outputPath), { recursive: true });
  await page.screenshot({ path: outputPath, fullPage: false });

  await drawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).click();
  assert.equal(
    await drawer.getByLabel("发货验收产品 001本次发货数量", { exact: true }).getAttribute("max"),
    "10",
    "editing may reuse the current shipment quantity in addition to the true remaining quantity",
  );
  await drawer.getByLabel("物流单号", { exact: true }).fill("TRACK-EDITED-001");
  await drawer.getByRole("button", { name: "移除已有发货凭证.pdf", exact: true }).click();
  let attachmentDeleteDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDeleteDialog.waitFor();
  const attachmentDeleteCancel = attachmentDeleteDialog.getByRole("button", { name: "取消", exact: true });
  assert.equal(await attachmentDeleteCancel.evaluate(element => element === document.activeElement), true, "attachment delete confirmation must focus its cancel action");
  assert.equal(await drawer.getAttribute("inert"), "", "the shipment drawer must be inert while attachment confirmation is open");
  await page.keyboard.press("Escape");
  await attachmentDeleteDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getByText("已有发货凭证.pdf", { exact: true }).count(), 1, "Escape must keep an existing attachment");
  await drawer.getByRole("button", { name: "移除已有发货凭证.pdf", exact: true }).click();
  attachmentDeleteDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDeleteDialog.getByRole("button", { name: "确认删除", exact: true }).click();
  await attachmentDeleteDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getByText("已有发货凭证.pdf", { exact: true }).count(), 0);
  assert.equal(apiTrace.attachmentDeletes.length, 0, "confirming attachment removal must remain local until the shipment is saved");
  await drawer.locator('input[type="file"]').setInputFiles({
    name: "新增发货凭证.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 shipping multipart evidence"),
  });
  await drawer.getByText("待上传", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "移除新增发货凭证.pdf", exact: true }).click();
  attachmentDeleteDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDeleteDialog.waitFor();
  assert.equal(await attachmentDeleteDialog.getByRole("button", { name: "取消", exact: true }).evaluate(element => element === document.activeElement), true);
  await attachmentDeleteDialog.getByRole("button", { name: "取消", exact: true }).click();
  await attachmentDeleteDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getByText("新增发货凭证.pdf", { exact: true }).count(), 1, "cancelling must keep a pending attachment");
  await drawer.getByRole("button", { name: "移除新增发货凭证.pdf", exact: true }).click();
  attachmentDeleteDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDeleteDialog.getByRole("button", { name: "确认删除", exact: true }).click();
  await attachmentDeleteDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getByText("新增发货凭证.pdf", { exact: true }).count(), 0);
  assert.equal(
    apiTrace.attachmentUploads.filter((entry) => entry.shipmentNo === "SHIP-RECORD-001").length,
    0,
    "confirming removal of a pending file must not upload it for the edited contract shipment",
  );
  await drawer.locator('input[type="file"]').setInputFiles({
    name: "新增发货凭证.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 shipping multipart evidence"),
  });
  await drawer.getByText("待上传", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  let discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  assert.equal(await drawer.getAttribute("inert"), "", "the shipment drawer must be inert while discard confirmation is open");
  const continueEditingButton = discardDialog.getByRole("button", { name: "继续编辑", exact: true });
  assert.equal(await continueEditingButton.evaluate((element) => element === document.activeElement), true);
  await page.keyboard.press("Escape");
  await discardDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getAttribute("inert"), null);
  assert.equal(await drawer.count(), 1, "Escape on discard confirmation must keep the shipment drawer open");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  await drawer.getByRole("button", { name: "保存", exact: true }).evaluate((element) => {
    element.click();
    element.click();
  });
  await updateGate.started;
  await drawer.getByRole("button", { name: "保存中...", exact: true }).waitFor();
  assert.equal(apiTrace.updates.filter((entry) => entry.shipmentNo === "SHIP-RECORD-001").length, 1, "repeated shipment update clicks must send one update request");
  updateGate.release();
  await drawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).waitFor();

  const linkedUpdate = apiTrace.updates.find((entry) => entry.shipmentNo === "SHIP-RECORD-001");
  assert.ok(linkedUpdate);
  assert.equal(linkedUpdate.payload.trackingNo, "TRACK-EDITED-001");
  assert.equal(linkedUpdate.payload.updatedAt, "2099-01-02T09:00:00+08:00");
  assert.deepEqual(apiTrace.attachmentDeletes, [{
    shipmentNo: "SHIP-RECORD-001",
    attachmentId: existingAttachmentId,
  }]);
  const linkedUploads = apiTrace.attachmentUploads.filter((entry) => entry.shipmentNo === "SHIP-RECORD-001");
  assert.equal(linkedUploads.length, 1);
  assert.match(linkedUploads[0].contentType, /^multipart\/form-data;\s*boundary=/i);
  assert.match(linkedUploads[0].body, /name="files"/);
  assert.match(linkedUploads[0].body, /filename="(?:新增发货凭证\.pdf|[^"\r\n]*\.pdf)"/);
  assert.match(linkedUploads[0].body, /%PDF-1\.4 shipping multipart evidence/);
  assert.equal(await drawer.getByText("已有发货凭证.pdf", { exact: true }).count(), 0);
  assert.equal(await drawer.getByText("新增发货凭证.pdf", { exact: true }).count(), 1);

  await drawer.getByRole("button", { name: "作废", exact: true }).click();
  const voidDialog = page.getByRole("alertdialog", { name: "确认作废发货记录？", exact: true });
  await voidDialog.waitFor();
  assert.equal(await drawer.getAttribute("inert"), "", "the shipment drawer must be inert while void confirmation is open");
  assert.equal(
    await voidDialog.getByRole("button", { name: "取消", exact: true }).evaluate((element) => element === document.activeElement),
    true,
  );
  await voidDialog.getByText("绑定合同的相应数量会恢复为待发", { exact: false }).waitFor();
  await voidDialog.getByRole("button", { name: "确认作废", exact: true }).evaluate((element) => {
    element.click();
    element.click();
  });
  await voidGate.started;
  assert.equal(apiTrace.voids.filter((shipmentNo) => shipmentNo === "SHIP-RECORD-001").length, 1, "repeated void clicks must send one request");
  const voidCancel = voidDialog.getByRole("button", { name: "取消", exact: true });
  assert.equal(await voidCancel.isDisabled(), true, "void confirmation cannot close while the request is pending");
  await page.keyboard.press("Escape");
  assert.equal(await voidDialog.isVisible(), true, "Escape must not close an in-flight void confirmation");
  voidGate.release();
  await voidDialog.waitFor({ state: "detached" });
  assert.equal(apiTrace.voids.filter((shipmentNo) => shipmentNo === "SHIP-RECORD-001").length, 1);
  await drawer.getByText(/已作废/, { exact: false }).first().waitFor();
  assert.equal(await drawer.locator(":scope > footer").getByRole("button", { name: "编辑", exact: true }).count(), 0);
  assert.equal(await drawer.getByRole("button", { name: "作废", exact: true }).count(), 0);

  assert.equal(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    true,
    "shipping desktop page must not overflow the viewport",
  );
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    screenshot: outputPath,
    pages: {
      shipmentOrders: [...new Set(apiTrace.shipmentOrderPages)],
      shipments: [...new Set(apiTrace.shipmentPages)],
    },
    creates: apiTrace.creates.length,
    updates: apiTrace.updates.length,
    multipartUploads: apiTrace.attachmentUploads.length,
    attachmentDeletes: apiTrace.attachmentDeletes.length,
    voids: apiTrace.voids.length,
  }, null, 2));
} finally {
  await browser.close();
}
