import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17912';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { sessionId: 'isolated-item-review', userId: 'isolated-reviewer', name: '核对员', canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: 'isolated-dept', name: '隔离测试部门' };
const errors = [];
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
if (artifacts) await mkdir(artifacts, { recursive: true });
try {
  for (const width of (process.env.EXPENSE_TEST_WIDTHS ? process.env.EXPENSE_TEST_WIDTHS.split(',').map(Number) : [2560, 1920, 1536, 1440, 1366, 1024, 390])) {
    const items = Array.from({ length: 24 }, (_, i) => ({
      id: String(1001 + i), category: i < 20 ? '交通费' : '住宿费', description: i % 3 === 0 ? '办公系统订阅与客户现场技术服务费用' : `费用 ${i + 1}`, expenseAttribution: 'department',
      date: `2026-10-${String(24 - i).padStart(2, '0')}`, invoiceDate: '2026-10-30',
      amount: 100, invoiceAmount: 100, deductibleTax: 0, invoiceType: '增值税电子普通发票', invoiceNo: `2633200000086762${String(i + 1).padStart(4, '0')}`,
      receiptFiles: [], reviewItemVersion: '2026-11-13T00:00:00+00:00', review: { version: 0, reviewed: false },
    }));
    const claim = {
      id: 'isolated-review-claim', recordId: 991, revision: 1, claimNumber: 'ISOLATED-REVIEW', status: 'finance',
      reason: '隔离费用核对验证', company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id),
      applicant: session.name, applicantId: session.userId, bearer: session.name, bearerId: session.userId,
      department: department.name, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
      recipient: session.name, recipientId: session.userId, date: '2026-11-13', amount: 2400, items, deductibleTax: 0,
      canApprove: true, currentNode: '财务初审', currentNodeId: 'finance-first', submissionRound: 1, itemReviewSupported: true, itemReviewBatchSupported: true,
      timeline: [{ id: 'apply', label: '报销申请', state: 'done', owner: session.name },
        { id: 'finance-first', label: '财务初审', state: 'current', owner: session.name },
        { id: 'finance-second', label: '财务复审', state: 'waiting', owner: '复审员' }], comments: [],
    };
    const writes = [];
    let failure = 0, holdNext = false, releaseWrite, version = 0;
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim], count: 1, total: 1, pendingCount: 1 };
      if (path === '/api/maijie-expense/claims/991') data = { ok: true, item: claim };
      if (/\/items\/\d+\/review$/.test(path)) {
        const body = route.request().postDataJSON();
        const id = path.split('/').at(-2);
        writes.push({ id, ...body });
        if (holdNext) { holdNext = false; await new Promise(resolve => { releaseWrite = resolve; }); }
        if (failure) return route.fulfill({ status: failure, json: { error: `隔离保存失败 ${failure}`, code: 'ITEM_REVIEW_TEST_FAILURE' } });
        const item = items.find(item => item.id === id);
        assert.equal(body.revision, claim.revision);
        assert.equal(body.nodeId, claim.currentNodeId);
        assert.equal(body.submissionRound, claim.submissionRound);
        assert.equal(body.reviewVersion, item.review.version);
        assert.equal(body.itemVersion, item.reviewItemVersion);
        assert.ok(body.operationKey);
        item.review = { version: ++version, reviewed: body.reviewed, reviewer: session.name, reviewedAt: '2026-11-13T02:00:00Z', nodeName: claim.currentNode };
        data = { ok: true, itemId: id, review: item.review };
      } else if (path.endsWith('/items/review-batch')) {
        const body = route.request().postDataJSON();
        writes.push({ batch: true, ...body });
        if (holdNext) { holdNext = false; await new Promise(resolve => { releaseWrite = resolve; }); }
        if (failure) return route.fulfill({ status: failure, json: { error: `隔离批量失败 ${failure}，本批次未保存` } });
        assert.equal(body.revision, claim.revision);
        assert.equal(body.nodeId, claim.currentNodeId);
        assert.equal(body.submissionRound, claim.submissionRound);
        assert.equal(body.reviewed, true);
        assert.ok(body.operationKey);
        for (const row of body.items) {
          const item = items.find(item => item.id === row.itemId);
          assert.equal(row.itemVersion, item.reviewItemVersion);
          assert.equal(row.reviewVersion, item.review.version);
        }
        data = { ok: true, items: body.items.map(row => {
          const item = items.find(item => item.id === row.itemId);
          item.review = { version: ++version, reviewed: true, reviewer: session.name, reviewedAt: '2026-11-13T02:00:00Z', nodeName: claim.currentNode };
          return { itemId: item.id, review: item.review };
        }) };
      } else if (path.startsWith('/api/maijie-expense/') && !['GET', 'HEAD'].includes(route.request().method()) && !path.endsWith('/session/')) {
        throw new Error(`Unexpected business mutation: ${path}`);
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    page.on('pageerror', error => errors.push(error.message));
    const table = page.getByRole('table', { name: '费用与发票明细', exact: true });
    const review = (index, checked = false) => page.getByRole('button', { name: `${checked ? '取消' : '标记'}第${index}条费用已阅`, exact: true });
    const checkPinnedColumns = async () => {
      await page.evaluate(() => Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity).map(animation => animation.finished.catch(() => {}))));
      const viewport = page.locator('.expense-detail-table-viewport');
      const track = page.locator('.expense-detail-horizontal-scroll');
      for (const progress of [0, 0.5, 1]) {
        await viewport.evaluate((el, progress) => { el.scrollLeft = (el.scrollWidth - el.clientWidth) * progress; }, progress);
        await page.waitForFunction(() => Math.abs(document.querySelector('.expense-detail-table-viewport').scrollLeft - document.querySelector('.expense-detail-horizontal-scroll').scrollLeft) < 2);
        const bounds = await viewport.boundingBox();
        for (const row of [table.locator('thead tr'), table.locator('tbody tr').first()]) {
          const reviewed = await row.locator('.expense-detail-item-review').boundingBox();
          const actions = await row.locator('.expense-detail-item-actions').boundingBox();
          assert.ok(reviewed.x >= bounds.x && reviewed.x + reviewed.width <= actions.x + 1, `review cell is visible beside actions at ${width}px, scroll ${progress}: ${JSON.stringify({ bounds, reviewed, actions })}`);
          assert.ok(actions.x + actions.width <= bounds.x + bounds.width + 1, 'actions stay inside the table viewport');
          assert.ok(Math.abs(reviewed.width - 96) <= 1 && Math.abs(actions.width - 84) <= 1, 'fixed column widths do not stretch when the description grows');
        }
        const button = table.locator('tbody tr').first().locator('.expense-detail-item-review button');
        assert.ok(await button.evaluate(el => {
          const button = el.getBoundingClientRect(), cell = el.closest('td').getBoundingClientRect();
          return button.left >= cell.left && button.right <= cell.right && el.scrollWidth <= el.clientWidth + 1;
        }), 'entire review button fits in its visible cell');
      }
      // The bottom scrollbar and native viewport must stay in sync in both directions.
      await track.evaluate(el => { el.scrollLeft = 0; });
      await page.waitForFunction(() => document.querySelector('.expense-detail-table-viewport').scrollLeft === 0);
      await viewport.focus();
      await page.keyboard.press('ArrowRight');
      if (await viewport.evaluate(el => el.scrollWidth > el.clientWidth)) {
        await page.waitForFunction(() => document.querySelector('.expense-detail-table-viewport').scrollLeft > 0);
      }
      await viewport.evaluate(el => { el.scrollLeft = 0; });
    };
    const open = async () => {
      await page.getByRole('button', { name: '打开ISOLATED-REVIEW审批详情', exact: true }).click();
      await table.waitFor();
    };
    const close = async () => {
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
      await table.waitFor({ state: 'hidden' });
    };
    const start = async () => {
      await page.goto(origin + '/maijie-expense/');
      await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).waitFor({ timeout: 30000 });
      if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
      await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^待我审批/ }).filter({ visible: true }).click();
      await open();
    };
    await start();
    if (width >= 1920) {
      assert.ok(await page.locator('.expense-detail-table-viewport').evaluate(el => el.scrollWidth <= el.clientWidth + 1), `all expense columns fit without horizontal scrolling at ${width}px`);
      assert.ok(await table.locator('tbody tr').first().evaluate(row => [...row.cells].every(cell => cell.scrollWidth <= cell.clientWidth + 1)), 'long invoice numbers and descriptions stay within their columns');
      if (artifacts) await page.screenshot({ animations: 'disabled', path: resolve(artifacts, `compact-detail-${width}.png`) });
    }
    assert.equal(await table.locator('thead th').count(), width < 768 ? 8 : 12);
    if (width < 768) {
      assert.equal(await table.getByRole('columnheader', { name: '已阅', exact: true }).count(), 0);
      assert.equal(await review(1).count(), 0);
      assert.equal(writes.length, 0);
      assert.ok(await page.locator('.expense-detail-body').evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    } else {
      assert.deepEqual((await table.locator('thead th').allTextContents()).slice(-3).map(text => text.replace('全部已阅', '').trim()), ['对应附件', '已阅', '详情']);
      assert.equal(await table.getByRole('columnheader', { name: '校验状态', exact: true }).count(), 0);
      await checkPinnedColumns();
      if (width === 1920) {
        const resize = page.getByRole('separator', { name: '调整详情宽度', exact: true });
        await resize.press('Home');
        await checkPinnedColumns();
        await resize.press('End');
        await checkPinnedColumns();
      }
      // Do not turn green optimistically; block repeated clicks and closing while saving.
      holdNext = true;
      await review(1).click();
      await table.getByRole('button', { name: '标记第1条费用已阅' }).getByText('保存中…').waitFor();
      assert.equal(await review(1).getAttribute('aria-pressed'), 'false');
      assert.equal(await review(1).isDisabled(), true);
      assert.equal(await review(2).isDisabled(), true);
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
      assert.equal(await table.isVisible(), true);
      assert.equal(writes.length, 1);
      releaseWrite();
      await review(1, true).waitFor();
      assert.equal(await review(1, true).getAttribute('aria-pressed'), 'true');
      assert.match(await table.locator('tbody tr').first().locator('.expense-detail-item-review').innerText(), /核对员/);
      assert.match(await table.locator('tbody tr').first().locator('.expense-detail-item-review').innerText(), /10:00/);
      await close();
      await open();
      await review(1, true).waitFor();
      await start();
      await review(1, true).waitFor();
      await checkPinnedColumns();
      if (width === 1440) {
        const pagination = page.getByRole('navigation', { name: '单据费用明细分页', exact: true });
        await pagination.getByRole('button', { name: '下一页', exact: true }).click();
        await review(21).click();
        await review(21, true).waitFor();
        assert.equal(writes.at(-1).id, '1021');
        await page.getByRole('button', { name: /^费用发生日期：/ }).click();
        await review(24).click();
        await review(24, true).waitFor();
        assert.equal(writes.at(-1).id, '1024');
        await page.getByRole('combobox', { name: '筛选费用分类', exact: true }).click();
        await page.getByRole('option', { name: '住宿费', exact: true }).click();
        await review(23).click();
        await review(23, true).waitFor();
        assert.equal(writes.at(-1).id, '1023');
        await close();
        await open();
        // Failed saves keep the row unread and retain the user's approval opinion.
        await page.getByRole('textbox', { name: '审批意见', exact: true }).fill('保留正在填写的意见');
        for (const status of [403, 409, 503]) {
          failure = status;
          await review(2).click();
          await table.getByRole('alert').filter({ hasText: `隔离保存失败 ${status}` }).waitFor();
          assert.equal(await review(2).getAttribute('aria-pressed'), 'false');
          assert.equal(await page.getByRole('textbox', { name: '审批意见', exact: true }).inputValue(), '保留正在填写的意见');
        }
        failure = 0;
        await page.getByRole('textbox', { name: '审批意见', exact: true }).fill('');
        // Marking a problem revokes OK first; a failed revoke must retain the modal and text.
        await page.getByRole('button', { name: '标记第1条费用的问题', exact: true }).click();
        const problem = page.getByRole('dialog', { name: '标记费用问题', exact: true });
        await problem.getByRole('textbox', { name: '问题说明', exact: true }).fill('请核对发票金额');
        failure = 503;
        await problem.getByRole('button', { name: '保存问题', exact: true }).click();
        await problem.getByRole('alert').waitFor();
        assert.equal(await problem.getByRole('textbox', { name: '问题说明', exact: true }).inputValue(), '请核对发票金额');
        assert.equal(await review(1, true).count(), 1);
        failure = 0;
        await problem.getByRole('button', { name: '保存问题', exact: true }).click();
        await problem.waitFor({ state: 'hidden' });
        assert.equal(await review(1).isDisabled(), true);
        assert.equal(writes.at(-1).reviewed, false);
        await page.getByRole('button', { name: '修改第1条费用的问题', exact: true }).click();
        await page.getByRole('dialog', { name: '修改费用问题', exact: true }).getByRole('button', { name: '取消标记', exact: true }).click();
        await review(1).click();
        await review(1, true).waitFor();
        await review(1, true).click();
        await review(1).waitFor();
        await review(1).click();
        await review(1, true).waitFor();
        // Bulk review makes one atomic request across pages and filters; failure changes no rows.
        await page.getByRole('button', { name: '标记第2条费用的问题', exact: true }).click();
        await problem.getByRole('textbox', { name: '问题说明', exact: true }).fill('此条需补充票据');
        await problem.getByRole('button', { name: '保存问题', exact: true }).click();
        await problem.waitFor({ state: 'hidden' });
        await page.getByRole('combobox', { name: '筛选费用分类', exact: true }).click();
        await page.getByRole('option', { name: '住宿费', exact: true }).click();
        const bulk = table.getByRole('button', { name: '全部已阅', exact: true });
        const previousWrites = writes.length;
        failure = 409; holdNext = true;
        await bulk.click();
        await page.getByRole('status', { name: '全部已阅结果', exact: true }).getByText(/正在批量保存/).waitFor();
        assert.equal(await bulk.isDisabled(), true);
        assert.equal(writes.length, previousWrites + 1);
        assert.equal(writes.at(-1).batch, true);
        assert.ok(writes.at(-1).items.some(row => row.itemId === '1003'), 'batch includes rows outside the active filter');
        assert.ok(writes.at(-1).items.some(row => row.itemId === '1022'), 'batch includes other pages');
        assert.equal(writes.at(-1).items.some(row => ['1001', '1002'].includes(row.itemId)), false, 'reviewed and problem rows skipped');
        await page.getByRole('button', { name: '关闭详情', exact: true }).click();
        assert.equal(await table.isVisible(), true, 'closing is blocked throughout the batch');
        releaseWrite();
        await page.getByRole('alert', { name: '全部已阅结果', exact: true }).getByText(/隔离批量失败 409，本批次未保存/).waitFor();
        assert.equal(writes.length, previousWrites + 1, 'only one batch request is sent');
        assert.equal(items[2].review.reviewed, false);
        assert.equal(items[3].review.reviewed, false);
        assert.equal(items[1].review.reviewed, false, 'marked issue cannot become OK');
        failure = 0;
        const retryStart = writes.length;
        await bulk.click();
        await page.getByRole('status', { name: '全部已阅结果', exact: true }).getByText(/已跳过 1 条标记问题/).waitFor();
        assert.ok(items.every((item, index) => item.review.reviewed === (index !== 1)));
        assert.equal(writes.length, retryStart + 1, 'retry sends one batch, no per-row requests');
        assert.equal(writes.at(-1).operationKey, writes[previousWrites].operationKey, 'unchanged retry retains its operation key');
        assert.equal(await bulk.isDisabled(), true, 'nothing eligible remains');
        await page.getByRole('combobox', { name: '筛选费用分类', exact: true }).click();
        await page.getByRole('option', { name: '交通费', exact: true }).click();
        await page.getByRole('button', { name: '修改第2条费用的问题', exact: true }).click();
        await page.getByRole('dialog', { name: '修改费用问题', exact: true }).getByRole('button', { name: '取消标记', exact: true }).click();
        await bulk.click();
        await page.getByRole('status', { name: '全部已阅结果', exact: true }).getByText(/本单全部费用已阅/).waitFor();
        assert.ok(items.every(item => item.review.reviewed));
      }
      await page.locator('.expense-detail-table-viewport').evaluate(el => { el.scrollLeft = el.scrollWidth; });
      await page.locator('.expense-detail-horizontal-scroll').evaluate(el => { el.scrollLeft = el.scrollWidth; });
      await review(1, true).scrollIntoViewIfNeeded();
      assert.ok(await page.locator('.expense-detail-body').evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    }
    if (artifacts) await page.screenshot({ animations: 'disabled', path: resolve(artifacts, `item-review-${width}.png`) });
    if (width === 1440) {
      await close();
      claim.canApprove = false;
      await open();
      assert.equal(await table.getByRole('button', { name: /费用已阅$/ }).count(), 0);
      assert.equal(await table.getByRole('button', { name: '全部已阅', exact: true }).count(), 0);
      assert.equal(await table.getByText('已阅', { exact: true }).count() > 1, true);
      await close();
      claim.canApprove = true;
      claim.currentNodeId = 'finance-second'; claim.currentNode = '财务复审'; claim.revision += 1;
      for (const item of items) item.review = { reviewed: false, version: 0 };
      await open();
      assert.equal(await review(1).getAttribute('aria-pressed'), 'false');
      await review(1).click();
      await review(1, true).waitFor();
      assert.equal(writes.at(-1).nodeId, 'finance-second');
      await close();
      claim.itemReviewSupported = false; claim.itemReviewBatchSupported = false;
      const previousWrites = writes.length;
      await open();
      await review(2).click();
      await table.getByRole('alert').filter({ hasText: '已阅功能预览中，正式启用后可保存。' }).waitFor();
      await table.getByRole('button', { name: '全部已阅', exact: true }).click();
      await page.getByRole('alert', { name: '全部已阅结果', exact: true }).getByText('批量已阅需发布配套后端后启用。', { exact: true }).waitFor();
      assert.equal(writes.length, previousWrites, 'old backend does not receive an unsupported request');
      assert.equal(await review(2).getAttribute('aria-pressed'), 'false');
    }
    await context.close();
    console.log(`PASS ${width}: ${width < 768 ? 'mobile preserved' : 'review persistence, column position and layout'}; ${writes.length} isolated writes.`);
  }
  assert.deepEqual(errors, []);
  console.log('PASS: review failures, permissions, issue revocation, reload, paging/filter/sort, node separation and old-backend guard. All APIs mocked.');
} finally {
  await browser.close();
}
