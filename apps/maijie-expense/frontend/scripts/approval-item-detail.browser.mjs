import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { userId: 'isolated-reviewer', name: '隔离核对员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: 3, expenseAttributionVersion: 1 };
const department = { deptId: 'isolated-dept', name: '隔离验证组' };
const errors = [];
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1i8AAAAASUVORK5CYII=', 'base64');
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
if (artifacts) await mkdir(artifacts, { recursive: true });
try {
  for (const width of [1440, 1024, 768, 390]) {
    const items = Array.from({ length: 24 }, (_, index) => ({
      id: String(1001 + index), category: index < 20 ? '高铁票' : '飞机', description: `隔离费用 ${index + 1}`,
      date: index === 0 ? '' : `2026-10-${String(24 - index).padStart(2, '0')}`, invoiceDate: '2026-10-30',
      amount: 109, invoiceAmount: 109, taxAmount: null, amountWithoutTax: null,
      invoiceType: index < 20 ? '铁路电子客票' : '航空运输电子客票', invoiceNo: `ISOLATED-${index + 1}`,
      invoiceTaxMeta: { travelDate: '2026-10-12', otherTax: index < 20 ? undefined : { invoiceType: '航空运输电子客票', airTaxableNet: '100', airNonTaxable: '0', airElectronicConfirmed: true, domesticBusinessConfirmed: true } },
      deductibleTax: 1.23, deductionStatusCode: 'pending', deductionStatus: '待补充', deductionReason: '隔离服务端核对结论',
      expenseAttribution: index % 2 ? 'project' : 'department', projectId: index % 2 ? 'project-fixture' : '', projectName: index % 2 ? '隔离项目' : '',
      receiptFiles: [{ id: index + 1, name: `票据-${index + 1}.png`, type: 'image/png', url: `/api/maijie-expense/claims/991/attachments/${index + 1}` }], routeFiles: [], supplementFiles: [],
      reviewItemVersion: 'fixture-version', review: { reviewed: false, version: 0 },
    }));
    items[1] = { ...items[1], category: '自驾油费补贴', requiresInvoice: false, distance: 100, mileageRate: 0.45, amount: 43, origin: '杭州', destination: '嘉兴' };
    items[2] = { ...items[2], taxAmount: 9, amountWithoutTax: 100, deductibleTax: 9,
      invoiceTaxMeta: { taxSource: 'rail_electronic_formula' }, deductionStatus: '可抵扣', deductionStatusCode: 'deductible', deductionReason: '按已保存的铁路票据抵扣条件核对' };
    const claim = { id: 'isolated-item-detail', recordId: 991, revision: 1, claimNumber: 'ISOLATED-DETAIL', status: 'finance',
      reason: '隔离明细查看验证', company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
      applicant: session.name, applicantId: session.userId, department: department.name,
      bearer: session.name, bearerId: session.userId, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
      recipient: session.name, recipientId: session.userId, date: '2026-11-16', amount: 2550, items,
      canApprove: false, currentNode: '财务初审', currentNodeId: 'finance-first', submissionRound: 1, itemReviewSupported: true,
      timeline: [{ id: 'apply', label: '报销申请', state: 'done', owner: session.name }, { id: 'finance-first', label: '财务初审', state: 'current', owner: session.name }], comments: [] };
    const writes = [];
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim], count: 1, total: 1, pendingCount: 1 };
      if (path === '/api/maijie-expense/claims/991') data = { ok: true, item: claim };
      if (path.includes('/attachments/')) return route.fulfill({ contentType: 'image/png', body: png });
      if (path.endsWith('/review')) {
        const body = route.request().postDataJSON(); writes.push({ path, body });
        data = { ok: true, itemId: path.split('/').at(-2), review: { reviewed: body.reviewed, version: 1, reviewer: session.name, reviewedAt: '2026-11-16T08:00:00Z' } };
      } else if (path.startsWith('/api/maijie-expense/') && !['GET', 'HEAD'].includes(route.request().method()) && !path.endsWith('/session/')) {
        writes.push({ path }); return route.fulfill({ status: 500, json: { error: 'Unexpected business write' } });
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'warning' && /readonly|Unhandled/.test(message.text())) errors.push(message.text()); });
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开ISOLATED-DETAIL审批详情', exact: true }).click();
    const table = page.getByRole('table', { name: '费用与发票明细', exact: true });
    const viewer = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    const rows = table.locator('tbody tr');
    const help = page.getByRole('button', { name: '查看第3条费用的税额计算', exact: true });
    const calculation = page.getByRole('dialog', { name: '税额计算', exact: true });
    if (width >= 768) {
      const headings = await table.locator('thead th').allTextContents();
      assert.deepEqual(headings.slice(5, 10), ['报销金额', '发票金额', '可抵扣税额', '发票信息', '对应附件']);
      assert.equal(await rows.nth(2).locator('td').nth(7).innerText(), '¥9.00', 'calculation text is hidden until the question mark is clicked');
      await help.evaluate(el => {
        const viewport = el.closest('.expense-detail-table-viewport');
        viewport.scrollLeft += el.getBoundingClientRect().left - viewport.getBoundingClientRect().left - 60;
      });
      await help.click();
      await calculation.waitFor();
      await calculation.getByText('109.00 ÷ 1.09 × 9% = 9.00 元', { exact: true }).waitFor();
      assert.equal(await viewer.count(), 0, 'question mark does not open the expense detail drawer');
      const box = await calculation.boundingBox();
      assert.ok(box.x >= 0 && box.y >= 0 && box.x + box.width <= width && box.y + box.height <= page.viewportSize().height, 'calculation stays inside the viewport');
      assert.ok(await calculation.getByRole('button', { name: '关闭税额计算' }).evaluate(el => el === document.activeElement));
      if (artifacts) await page.screenshot({ path: `${artifacts}/tax-calculation-${width}.png` });
      await page.keyboard.press('Escape');
      await calculation.waitFor({ state: 'hidden' });
      assert.ok(await help.evaluate(el => el === document.activeElement), 'Escape restores the question button focus');
      await table.waitFor();
      await help.press('Enter');
      await calculation.waitFor();
      await calculation.getByRole('button', { name: '关闭税额计算' }).click();
      await calculation.waitFor({ state: 'hidden' });
      assert.ok(await help.evaluate(el => el === document.activeElement));
      await help.press('Space');
      await calculation.waitFor();
      await table.getByRole('columnheader', { name: '可抵扣税额', exact: true }).click();
      await calculation.waitFor({ state: 'hidden' });
      await help.click();
      await calculation.waitFor();
      await page.locator('.expense-detail-table-viewport').evaluate(el => { el.scrollLeft = 0; });
      if (await help.evaluate(el => el.getBoundingClientRect().left > el.closest('.expense-detail-table-viewport').getBoundingClientRect().right)) {
        await calculation.waitFor({ state: 'hidden' });
      } else {
        await calculation.getByRole('button', { name: '关闭税额计算' }).click();
      }
      assert.equal(writes.length, 0, 'viewing calculation makes no business write');
    } else {
      assert.equal(await help.count(), 0, 'mobile layout retains its original tax cell');
      assert.deepEqual((await table.locator('thead th').allTextContents()).slice(2, 6), ['报销金额', '发票信息', '可抵扣税额', '校验状态']);
    }
    // Compare visible business values through the public DOM so this also runs on production builds.
    const snapshot = () => rows.evaluateAll((elements, width) => JSON.stringify(elements.map(row =>
      [...row.cells].slice(0, width < 768 ? 7 : 9).map(cell => cell.textContent))), width);
    const before = await snapshot();
    const row = n => width < 768
      ? rows.filter({ hasText: `ISOLATED-${n}` }).filter({ has: page.locator(`td small[title="ISOLATED-${n}"]`) })
      : rows.filter({ has: page.getByRole('button', { name: `查看第${n}条费用详情`, exact: true }) });
    const blankClick = async target => {
      await page.locator('.expense-detail-table-viewport').evaluate(el => { el.scrollLeft = 0; });
      const cell = target.locator('td').nth(width < 768 ? 0 : 2);
      await cell.scrollIntoViewIfNeeded();
      const box = await cell.boundingBox();
      await cell.click({ position: { x: 10, y: box.height - 5 } });
    };
    const closeViewer = async () => {
      await viewer.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await viewer.waitFor({ state: 'hidden' });
    };
    const openDetail = target => target.getByRole('button', { name: /^查看第.+条费用详情$/ }).click();
    await blankClick(row(1));
    assert.equal(await viewer.count(), 0, 'blank row space does not open the detail');
    assert.equal(await rows.first().getAttribute('tabindex'), null);
    if (width < 768) {
      assert.equal(await viewer.count(), 0);
      assert.equal(await rows.first().getAttribute('tabindex'), null);
      assert.equal(await table.locator('thead th').count(), 8);
    } else {
      await openDetail(row(1));
      await viewer.waitFor();
      const panel = viewer.locator('.platform-detail-drawer-panel');
      assert.ok(Math.abs((await panel.boundingBox()).width - width / 2) <= 1, 'approval item defaults to half the viewport');
      const resize = viewer.getByRole('separator', { name: '调整费用明细抽屉宽度', exact: true });
      await resize.press('End');
      assert.ok((await panel.boundingBox()).width > width * 0.9);
      await resize.press('Enter');
      assert.ok(Math.abs((await panel.boundingBox()).width - width / 2) <= 1, 'reset restores half width');
      assert.equal(await viewer.getByLabel(/费用发生日期/).inputValue(), '', 'view does not default the missing date');
      assert.equal(await viewer.getByLabel(/^发票税额/).inputValue(), '', 'view does not recalculate saved tax');
      assert.equal(await viewer.getByLabel(/^发票不含税金额/).inputValue(), '');
      assert.equal(await viewer.getByLabel('费用归属', { exact: true }).inputValue(), '部门费用 · 隔离验证组 · 未设置负责人');
      await viewer.getByText('可抵扣税额 1.23 元', { exact: true }).waitFor();
      await viewer.getByText(/隔离服务端核对结论/).waitFor();
      assert.equal(await viewer.locator('input:not([readonly]):not([disabled]), textarea:not([readonly]):not([disabled]), input[type=file]').count(), 0);
      assert.equal(await viewer.getByRole('button', { name: /删除费用|移除：|识别发票/ }).count(), 0);
      const expense = await viewer.getByRole('region', { name: '费用信息', exact: true }).boundingBox();
      const invoice = await viewer.getByRole('region', { name: '发票信息', exact: true }).boundingBox();
      assert.ok(invoice.y >= expense.y + expense.height + 12);
      if (artifacts) await page.screenshot({ path: `${artifacts}/approval-item-${width}.png` });
      // Attachment overlay owns Escape; parent and item stay open.
      await viewer.getByRole('button', { name: '查看大图：票据-1.png', exact: true }).click();
      await page.getByRole('button', { name: '关闭附件预览', exact: true }).waitFor();
      await page.keyboard.press('Escape');
      await page.getByRole('button', { name: '关闭附件预览', exact: true }).waitFor({ state: 'hidden' });
      await viewer.waitFor();
      assert.equal(await viewer.getByRole('button', { name: '查看大图：票据-1.png', exact: true }).evaluate(el => el === document.activeElement), true);
      await page.keyboard.press('Escape');
      await viewer.waitFor({ state: 'hidden' });
      await table.waitFor();
      await page.waitForFunction(() => document.activeElement.matches('.expense-detail-view-button'));
      assert.equal(await snapshot(), before);
      // Mileage must remain at the saved amount, despite its different computed amount.
      await openDetail(row(2));
      assert.equal(await viewer.getByLabel(/报销金额/).inputValue(), '43');
      assert.equal(await viewer.getByLabel('费用归属', { exact: true }).inputValue(), '项目费用 · 隔离项目');
      assert.equal(await viewer.getByLabel('项目名称', { exact: true }).count(), 0);
      await closeViewer();
      // No opening after dragging, including dragging out and returning to the origin.
      const cell = row(1).locator('td').nth(2); await cell.scrollIntoViewIfNeeded();
      const box = await cell.boundingBox();
      await page.mouse.move(box.x + 10, box.y + box.height - 4); await page.mouse.down();
      await page.mouse.move(box.x + 80, box.y + box.height - 4, { steps: 4 });
      await page.mouse.move(box.x + 10, box.y + box.height - 4, { steps: 4 }); await page.mouse.up();
      assert.equal(await viewer.count(), 0);
      await page.evaluate(() => window.getSelection().removeAllRanges());
      // Existing operations stay independent.
      await row(1).getByRole('button', { name: /查看 1 个附件/ }).click();
      assert.equal(await viewer.count(), 0);
      await page.getByRole('button', { name: '关闭附件预览', exact: true }).click();
      await page.getByRole('navigation', { name: '单据费用明细分页', exact: true }).getByRole('button', { name: '下一页', exact: true }).click();
      await openDetail(row(21));
      assert.equal(await viewer.getByLabel(/发票号码/).inputValue(), 'ISOLATED-21');
      for (const checkbox of await viewer.getByRole('checkbox').all()) assert.equal(await checkbox.isDisabled(), true);
      // Crossing the backdrop is not a complete backdrop click.
      await viewer.locator('.platform-detail-drawer-panel').evaluate(() => Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity).map(animation => animation.finished.catch(() => {}))));
      await page.mouse.move(width - 80, 28); await page.mouse.down(); await page.mouse.move(8, 28); await page.mouse.up();
      assert.equal(await viewer.isVisible(), true);
      await page.mouse.click(8, 28); await viewer.waitFor({ state: 'hidden' });
      await page.getByRole('button', { name: /^费用发生日期：/ }).click();
      await page.getByRole('combobox', { name: '筛选费用分类', exact: true }).click();
      await page.getByRole('option', { name: '飞机', exact: true }).click();
      assert.match(await rows.first().innerText(), /ISOLATED-24/);
      const detailTrigger = rows.first().getByRole('button', { name: /^查看第.+条费用详情$/ });
      await detailTrigger.focus(); await page.keyboard.press('Enter');
      assert.equal(await viewer.getByLabel(/发票号码/).inputValue(), 'ISOLATED-24');
      await viewer.getByRole('separator', { name: '调整费用明细抽屉宽度', exact: true }).press('Home');
      assert.equal(await viewer.evaluate(el => [...el.querySelectorAll('.expense-field-section')].some(section => section.scrollWidth > section.clientWidth + 1)), false);
      await closeViewer();
      await page.getByRole('button', { name: '清除费用分类筛选', exact: true }).click();
      await page.getByRole('button', { name: /^费用发生日期：/ }).click();
      await page.getByRole('button', { name: /^费用发生日期：/ }).click();
      assert.equal(await snapshot(), before, 'saved business values unchanged by viewing and sorting');
      await openDetail(row(1));
      assert.equal(await viewer.getByLabel(/费用发生日期/).inputValue(), '');
      assert.equal(await viewer.getByLabel(/^发票税额/).inputValue(), '');
      assert.equal(await viewer.getByLabel(/^发票不含税金额/).inputValue(), '');
      await closeViewer();
      assert.equal(writes.length, 0, 'read-only details never send writes');
    }
    assert.equal(await snapshot(), before);
    assert.ok(await page.locator('.expense-detail-body').evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    if (artifacts && width === 390) await page.screenshot({ path: `${artifacts}/approval-mobile-${width}.png` });
    await context.close();
    console.log(`PASS ${width}: ${width < 768 ? 'mobile unchanged' : 'explicit detail button, blank click ignored, read-only saved values, nested overlays, independent actions, sort/filter/page and focus'}`);
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
