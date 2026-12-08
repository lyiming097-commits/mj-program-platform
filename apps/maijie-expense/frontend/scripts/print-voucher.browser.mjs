import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import { EXPENSE_PRINT_OPTIONS } from '../src/utils/expensePrint.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin || ''), 'Use a local build with all APIs mocked');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
assert.ok(artifacts, 'PDF evidence directory is required');
await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'isolated-print', userId: 'print-tester', name: '打印核验员', canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: 'print-dept', name: '业务组' };
const comments = [
  { action: 'submit', type: '提交', author: session.name, role: '申请人', time: '2026-09-06T01:46:00Z' },
  { action: 'edit_item', type: '修改费用', text: '修改隐藏标记-费用', author: session.name, role: '部门审批', time: '2026-09-06T02:00:00Z' },
  { action: 'approve', type: '通过', text: '同意', author: '部门核验员', role: '部门审批', time: '2026-09-09T02:46:00Z' },
  { action: 'edit_basic', type: '修改基本信息', text: '修改隐藏标记-基本', author: session.name, role: '财务初审', time: '2026-09-18T01:01:00Z' },
  { action: 'approve', type: '通过', text: '修改后符合要求，同意', author: '财务核验员', role: '财务初审', time: '2026-09-18T01:02:00Z' },
  { type: '修改费用', text: '修改隐藏标记-旧记录', author: session.name, time: '2026-09-18T01:03:00Z' },
  { action: 'approve', type: '通过', text: '同意', author: '复核核验员', role: '财务复核', time: '2026-09-18T06:12:00Z' },
  { action: 'approve', type: '通过', text: '已付款', author: '出纳核验员', role: '付款确认', time: '2026-10-09T00:35:00Z' },
];
const base = { id: 'print-claim', recordId: 991, claimNumber: 'PRINT-TEST-20261124', revision: 1, updatedAt: 'v1',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: department.name, bearer: '基础信息旧承担人', bearerDepartment: '基础信息旧承担部门', recipients: [{ id: 'recipient-tester', name: '收款核验员' }],
  reason: '出差报销打印核验', note: '备注位置核验', status: 'paid', canEdit: false, canApprove: false, canAmend: false,
  amount: 2400.76, deductibleTax: 52.85, documentType: '普通报销单', submittedAt: '2026-09-06T01:46:00Z', submissionRound: 1,
  comments, timeline: [], matterGroups: [{ id: 'hidden-matter', name: '事项隐藏标记' }], payment: { amount: 2400.76, actor: '出纳核验员' },
  items: [
    { id: '1', category: '住宿', amount: 1618, invoiceAmount: 1618, date: '2026-08-26', invoiceDate: '2026-08-30', origin: '成都市', destination: '', deductibleTax: 0 },
    { id: '2', category: '飞机', amount: 688, invoiceAmount: 688, date: '2026-09-03', invoiceDate: '2026-09-03', origin: '成都市', destination: '杭州市', deductibleTax: 52.85 },
    { id: '3', category: '住宿', amount: 94.76, invoiceAmount: 94.76, date: '2026-09-06', invoiceDate: '2026-09-06', origin: '杭州市', destination: '', deductibleTax: 0 },
  ].map((item, index) => ({ ...item, matterGroupId: 'hidden-matter', stableId: `print-item-${item.id}`, requiresInvoice: true, description: `打印费用${index + 1}`,
    expenseAttribution: 'department', accountingDepartment: { id: index === 1 ? 'd2' : 'd1', name: index === 1 ? '项目支持组' : '业务组',
      managerName: '部门负责人不应作为承担人', bearers: [{ id: index === 1 ? 'bearer-2' : 'bearer-1', name: index === 1 ? '费用承担乙' : '费用承担甲' }] },
    receiptFiles: [], routeFiles: [], supplementFiles: [] })) };

// A real one-page PDF exercises the same worker/rendering path as saved invoices.
function samplePdf(pageCount = 1) {
  const stream = '0.9 0.95 1 rg 20 20 555 300 re f 0 0 0 RG 20 20 555 300 re S';
  const objects = ['<< /Type /Catalog /Pages 2 0 R >>',
    `<< /Type /Pages /Kids [${Array.from({ length: pageCount }, (_, index) => `${3 + 2 * index} 0 R`).join(' ')}] /Count ${pageCount} >>`];
  for (let index = 0; index < pageCount; index++) objects.push(
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 340] /Contents ${4 + 2 * index} 0 R >>`,
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  let data = '%PDF-1.4\n';
  const offsets = objects.map((object, index) => { const offset = Buffer.byteLength(data); data += `${index + 1} 0 obj\n${object}\nendobj\n`; return offset; });
  const xref = Buffer.byteLength(data);
  return Buffer.from(data + `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map(offset => `${String(offset).padStart(10, '0')} 00000 n \n`).join('')}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`);
}
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_EXECUTABLE_PATH || undefined, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = [];
let currentPage;
try {
  const invoicePage = await browser.newPage();
  await invoicePage.setContent('<canvas width="1200" height="720"></canvas>');
  const image = Buffer.from(await invoicePage.evaluate(() => {
    const canvas = document.querySelector('canvas'), context = canvas.getContext('2d');
    context.fillStyle = 'white'; context.fillRect(0, 0, 1200, 720);
    context.fillStyle = '#a32a2a'; context.font = '32px sans-serif'; context.textAlign = 'center'; context.fillText('电子票证（隔离打印核验）', 600, 90);
    context.strokeStyle = '#a32a2a'; context.strokeRect(50, 160, 1100, 480);
    for (const y of [240, 400, 540]) { context.beginPath(); context.moveTo(50, y); context.lineTo(1150, y); context.stroke(); }
    context.font = '24px sans-serif'; context.textAlign = 'left'; context.fillText('此票证仅用于打印布局验证', 90, 205);
    context.fillText('金额：688.00', 90, 590);
    return canvas.toDataURL('image/png').split(',')[1];
  }), 'base64');
  await invoicePage.close();

  for (const scenario of [{ name: 'reference', width: 1440 }, { name: 'document', width: 1440, scope: 'document' },
    { name: 'invoices', width: 1440, scope: 'invoices' },
    { name: 'approval', width: 1024, approval: true },
    { name: 'approval-document', width: 1024, approval: true, scope: 'document' },
    { name: 'approval-invoices', width: 1024, approval: true, scope: 'invoices' },
    { name: 'item-ownership', width: 1440, scope: 'document', ownership: true },
    { name: 'approval-item-ownership', width: 1024, approval: true, scope: 'document', ownership: true },
    { name: 'mobile-item-ownership', width: 390, ownership: true },
    { name: 'approval-loading', width: 1440, approval: true, loading: true },
    { name: 'detail-retry', width: 1024, retry: true },
    { name: 'allocation-retry', width: 1440, scope: 'document', invalidAllocation: true },
    { name: 'grouped', width: 1440, grouped: true },
    { name: 'approval-grouped-invoices', width: 1024, approval: true, scope: 'invoices', grouped: true },
    { name: 'grouped-document', width: 1440, scope: 'document', grouped: true },
    { name: 'grouped-missing', width: 1440, grouped: true, missingTax: true },
    { name: 'mobile', width: 390 },
    { name: 'long', width: 1440, long: true }, { name: 'missing', width: 1440, missing: true }, { name: 'empty', width: 1440, empty: true }]
    .filter(scenario => !process.env.EXPENSE_PRINT_SCENARIO || process.env.EXPENSE_PRINT_SCENARIO.split(',').includes(scenario.name))) {
    const claim = structuredClone(base);
    if (scenario.ownership) {
      const people = [
        { id: 'xie', name: '谢佳文', departmentName: '产品部' },
        { id: 'xiao', name: '肖春蕾', departmentName: '业务一组' },
        { id: 'zhang', name: '张策', departmentName: '业务二组' },
        { id: 'wang', name: '王磊', departmentName: '工程服务事业部' },
        { id: 'zhang-new', name: '张新楠', departmentName: '业务一组' },
      ];
      const details = [
        ...[891.04, 105.80, 88.53, 1138.69, 281.30].map((amount, index) => ({ amount, bearers: [people[index]] })),
        { amount: 269.73, bearers: people.slice(0, 3) },
        { amount: 303.73, bearers: [{ ...people[0], amount: 150 }, { ...people[3], amount: 153.73 }] },
      ];
      claim.items = details.map((detail, index) => ({ ...structuredClone(base.items[0]), amount: detail.amount,
        expenseAttribution: 'department', accountingDepartment: { bearers: detail.bearers }, invoiceAmount: detail.amount,
        id: String(index + 1), stableId: `ownership-${index + 1}`, description: `费用归属核验${index + 1}` }));
      claim.amount = 3078.82;
      claim.deductibleTax = 0;
      claim.payment.amount = claim.amount;
    }
    if (scenario.long) {
      claim.items = Array.from({ length: 65 }, (_, i) => ({ ...structuredClone(base.items[2]), id: String(i + 1), stableId: `long-${i}`, category: `费用类型${i + 1}`, amount: 10, invoiceAmount: 10 }));
      claim.amount = 650; claim.deductibleTax = 0;
    } else if (scenario.empty) Object.assign(claim, { status: 'draft', amount: 0, items: [], comments: [], payment: null });
    else if (scenario.missing) claim.items[0].receiptFiles = [
      { id: 11, name: '缺失附件.pdf', available: false }, { id: 12, name: '不支持的文件.xlsx' },
      { id: 13, name: '读取失败.pdf', url: '/api/maijie-expense/attachments/fail' }];
    else {
      claim.items[0].receiptFiles = [
        { id: 1, name: '票证.pdf', url: '/api/maijie-expense/attachments/print.pdf' },
        { id: 2, name: '票证.png', url: '/api/maijie-expense/attachments/print.png' }];
      claim.items[0].supplementFiles = [{ id: 3, name: '上传证明.png', url: '/api/maijie-expense/attachments/support.png' }];
      claim.items[0].routeFiles = [{ id: 4, name: '历史路线.pdf', url: '/api/maijie-expense/attachments/route.pdf' }];
      if (!scenario.ownership) claim.items[1].receiptFiles = [
        { id: 5, name: '抵扣票据.pdf', url: '/api/maijie-expense/attachments/tax.pdf' },
        { id: 6, name: '抵扣票据.png', url: '/api/maijie-expense/attachments/tax.png' },
      ];
    }
    if (scenario.grouped) {
      const cases = [
        { category: '住宿', tax: 1, name: '住宿甲.png', path: 'a1.png' },
        { category: '飞机', tax: 2, name: '飞机甲.png', path: 'b1.png' },
        { category: '住宿', tax: 3, name: '住宿乙.pdf', path: 'a2.pdf' },
        { category: '飞机', tax: 0, name: '飞机乙.png', path: 'b2.png' },
        { category: '', tax: 1, name: '未分类.png', path: 'empty.png' },
        ...(scenario.missingTax ? [{ category: '飞机', tax: 1 }] : []),
      ];
      claim.items = cases.map((entry, index) => ({ ...structuredClone(base.items[0]), id: String(index + 1), stableId: `grouped-${index}`,
        category: entry.category, amount: 10, invoiceAmount: 10, deductibleTax: entry.tax,
        receiptFiles: entry.name ? [{ id: index + 20, name: entry.name, url: `/api/maijie-expense/attachments/${entry.path}` }] : [],
        supplementFiles: index ? [] : [{ id: 30, name: '住宿证明.png', url: '/api/maijie-expense/attachments/grouped-support.png' }],
      }));
      claim.amount = claim.items.length * 10;
      claim.deductibleTax = cases.reduce((total, entry) => total + entry.tax, 0);
      claim.payment.amount = claim.amount;
    }
    const savedItems = structuredClone(claim.items);
    const context = await browser.newContext({ viewport: { width: scenario.width, height: 960 }, locale: 'zh-CN' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => {
      sessionStorage.setItem('mj_program_login_session', JSON.stringify(value));
      window.print = () => {
        window.__printCalls = (window.__printCalls || 0) + 1;
        window.__printImagesLoaded = [...document.querySelectorAll('.expense-claim-print-output img')].every(image => image.complete && image.naturalWidth > 0);
      };
    }, session);
    const reads = [], writes = [];
    let releaseDetail, detailReads = 0, failDetail = false;
    const detailGate = new Promise(resolve => { releaseDetail = resolve; });
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (path.includes('/attachments/')) {
        reads.push(path);
        assert.equal(request.resourceType(), 'fetch');
        if (path.endsWith('/fail')) return route.fulfill({ status: 403, json: { error: '无权读取' } });
        return route.fulfill({ contentType: path.endsWith('.png') ? 'image/png' : 'application/pdf', body: path.endsWith('.png') ? image : samplePdf(path.endsWith('/a2.pdf') ? 3 : path.endsWith('/tax.pdf') ? 2 : 1) });
      }
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) writes.push(path);
      let data = { ok: true, items: [], data: [], count: 0 };
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments: [department], employees: [{ userId: session.userId, name: session.name, departments: [department] }], orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims/991')) {
        detailReads++;
        if (scenario.loading) await detailGate;
        if (failDetail) return route.fulfill({ status: 503, json: { error: '详情暂时不可用' } });
        data = { item: claim };
      } else if (path.endsWith('/claims') || path.endsWith('/approvals')) {
        // Production lists omit attachment details; only the detail endpoint includes originals.
        const listed = { ...claim, items: claim.items.map(item => ({ ...item, receiptFiles: [], routeFiles: [], supplementFiles: [] })) };
        data = { items: [listed], count: 1, page: 1, pages: 1 };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page; page.setDefaultTimeout(15000);
    const errors = []; page.on('pageerror', error => { errors.push(error.message); console.error('Browser page error:', error.message); });
    page.on('requestfailed', request => console.error('Browser request failed:', request.url(), request.failure()?.errorText));
    await page.goto(`${origin}/maijie-expense/${scenario.approval ? 'approvals' : 'documents'}/`);
    await page.getByRole('button', { name: `打开${claim.claimNumber}${scenario.approval ? '审批' : ''}详情`, exact: true }).click();
    const originalTitle = await page.title();
    const printButton = page.getByRole('button', { name: '打印 / PDF', exact: true });
    const scope = scenario.scope || 'all';
    async function startPrint() {
      await printButton.click();
      if (scenario.width >= 768) {
        const menu = page.getByRole('menu', { name: '选择打印范围' });
        await menu.waitFor();
        assert.deepEqual(await menu.getByRole('menuitem').evaluateAll(items => items.map(item => item.getAttribute('aria-label'))),
          EXPENSE_PRINT_OPTIONS.map(option => option.label));
        await menu.getByRole('menuitem', { name: EXPENSE_PRINT_OPTIONS.find(option => option.value === scope).label, exact: true }).click();
      } else assert.equal(await page.getByRole('menuitem').count(), 0, 'Mobile retains its existing direct print action');
    }
    if (scenario.name === 'reference') {
      // The print menu supports keyboard selection, light dismissal and focus return.
      await printButton.focus(); await printButton.press('ArrowDown');
      const menu = page.getByRole('menu', { name: '选择打印范围' });
      await menu.waitFor();
      await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '打印单据');
      await page.keyboard.press('End');
      assert.equal(await page.evaluate(() => document.activeElement.getAttribute('aria-label')), '打印单据附加发票及附件');
      await page.keyboard.press('ArrowDown');
      assert.equal(await page.evaluate(() => document.activeElement.getAttribute('aria-label')), '打印单据');
      await page.keyboard.press('ArrowUp'); await page.keyboard.press('Home'); await page.keyboard.press('Escape');
      await menu.waitFor({ state: 'hidden' });
      assert.equal(await printButton.evaluate(el => el === document.activeElement), true);
      assert.equal(await page.getByRole('dialog', { name: claim.reason, exact: true }).count(), 1, 'Escape closes only the menu');
      await printButton.press('ArrowUp');
      await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '打印单据附加发票及附件');
      const bounds = await menu.boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= scenario.width);
      await page.screenshot({ path: `${artifacts}/print-menu.png` });
      await page.getByRole('heading', { name: claim.reason, exact: true }).click();
      await menu.waitFor({ state: 'hidden' });
      assert.equal(await page.evaluate(() => window.__printCalls || 0), 0);
    }
    if (scenario.retry) {
      failDetail = true;
      await startPrint();
      await page.getByRole('alert').filter({ hasText: '打印准备失败' }).waitFor();
      assert.equal(await page.evaluate(() => window.__printCalls || 0), 0, 'Never print an incomplete document when its detail request fails');
      failDetail = false;
    }
    if (scenario.invalidAllocation) {
      const original = claim.items[0].accountingDepartment;
      claim.items[0].accountingDepartment = { bearers: [
        { id: 'too-much-1', name: '承担甲', amount: 1600 }, { id: 'too-much-2', name: '承担乙', amount: 1600 },
      ] };
      await startPrint();
      await page.getByRole('alert').filter({ hasText: '承担金额合计超过报销金额' }).waitFor();
      assert.equal(await page.evaluate(() => window.__printCalls || 0), 0);
      assert.equal(await page.locator('.expense-claim-print-output').count(), 0);
      assert.equal(await page.title(), originalTitle);
      claim.items[0].accountingDepartment = original;
    }
    await startPrint();
    if (scenario.loading) {
      await page.waitForTimeout(150);
      assert.equal(await page.evaluate(() => window.__printCalls || 0), 0, 'Printing must wait for complete invoice attachment details');
      assert.equal(reads.length, 0);
      releaseDetail();
    }
    await page.waitForFunction(() => window.__printCalls === 1);
    assert.equal(await page.evaluate(() => window.__printImagesLoaded), true, 'Invoice images are loaded when the native print dialog opens');
    await page.emulateMedia({ media: 'print' });
    const output = page.getByRole('region', { name: '报销单打印内容', exact: true });
    await output.waitFor();
    const text = await output.innerText();
    assert.ok(!text.includes('修改隐藏标记') && !text.includes('事项隐藏标记'));
    assert.ok(!text.includes('审批流') && !text.includes('消费日期') && !text.includes('开票日期') && !text.includes('事项：'));
    assert.ok(!text.includes('修改后符合要求，同意'));
    assert.equal(await output.getByRole('table', { name: '打印审批流', exact: true }).count(), 0);
    assert.deepEqual(await output.locator('.expense-claim-print-summary > table').evaluateAll(tables => tables.map(table => table.getAttribute('aria-label'))),
      ['报销基本信息', '报销金额汇总', '报销费用明细']);
    const basicRows = output.getByRole('table', { name: '报销基本信息', exact: true }).locator('tbody tr');
    assert.equal(await basicRows.count(), 3);
    assert.equal(await basicRows.nth(0).locator('td').first().innerText(), `提单人${claim.applicant}`);
    assert.equal(await basicRows.nth(1).locator('td').first().innerText(), '费用归属（按费用明细汇总）');
    assert.equal(await basicRows.nth(2).locator('td').first().innerText(), `报销人&收款人${claim.recipients.map(person => person.name).join('、')}`);
    assert.ok(!text.includes(claim.note) && !text.includes('备注') && !text.includes('详见下表'));
    assert.equal(await output.getByRole('table', { name: '费用承担明细', exact: true }).count(), 0);
    assert.ok(!text.includes('承担对象') && !text.includes('承担金额') && !text.includes('承担人：'));
    assert.deepEqual(await output.locator('.expense-claim-print-items thead th').allTextContents(), ['费用类型', '单据数', '金额', '抵扣税额']);
    assert.ok(!text.includes('基础信息旧承担') && !text.includes('部门负责人不应作为承担人'));
    const typeRows = output.locator('.expense-claim-print-items tbody tr');
    assert.equal(await typeRows.count(), scenario.ownership || scenario.empty ? 1 : scenario.long ? 65 : scenario.grouped ? 3 : 2);
    if (scenario.ownership) assert.deepEqual(await typeRows.first().locator('td').allTextContents(), ['住宿', '7', '¥3,078.82', '¥0.00']);
    else if (!scenario.long && !scenario.empty && !scenario.grouped) assert.deepEqual(await typeRows.first().locator('td').allTextContents(), ['住宿', '2', '¥1,712.76', '¥0.00']);
    const taxPages = output.getByRole('article', { name: '抵扣税额票据附加打印', exact: true });
    const regularPages = output.getByRole('article', { name: '报销票据及附件', exact: true });
    const hasTaxCopies = scope !== 'document' && !scenario.ownership && !scenario.long && !scenario.empty;
    assert.equal(await taxPages.count(), hasTaxCopies ? scenario.grouped ? scenario.missingTax ? 4 : 3 : scenario.missing ? 1 : 2 : 0);
    assert.equal(await regularPages.count(), scope === 'document' || scenario.long || scenario.empty ? 0 : scenario.grouped ? 4 : scenario.missing || scenario.ownership ? 2 : scope === 'all' ? 4 : 3);
    if (hasTaxCopies) assert.equal(await output.locator('article').last().getAttribute('aria-label'), '抵扣税额票据附加打印');
    if (!scenario.long && !scenario.empty && !scenario.missing && !scenario.grouped) {
      const plainNames = scope === 'document' ? [] : scope === 'invoices' ? ['票证.pdf', '票证.png'] : ['票证.pdf', '票证.png', '上传证明.png', '历史路线.pdf'];
      const taxNames = ['抵扣票据.pdf（1/2）', '抵扣票据.pdf（2/2）', '抵扣票据.png'];
      const expectedNames = [...plainNames, ...(hasTaxCopies ? [...taxNames, ...taxNames] : [])];
      assert.deepEqual(await output.locator('img').evaluateAll(images => images.map(image => image.alt)), expectedNames);
      assert.equal(reads.length, plainNames.length + (hasTaxCopies ? 2 : 0), 'Repeated tax copies reuse the fetched original without additional requests');
      if (scope !== 'all') assert.ok(reads.every(path => !path.includes('support') && !path.includes('route')), 'Excluded supporting files are never fetched');
      if (hasTaxCopies) assert.deepEqual(await taxPages.locator('img').evaluateAll(images => images.map(image => image.alt)), taxNames);
    }
    if (scenario.grouped) {
      const hotelPdf = ['住宿乙.pdf（1/3）', '住宿乙.pdf（2/3）', '住宿乙.pdf（3/3）'];
      const regularGroups = [
        ['住宿', ['住宿甲.png', ...(scope === 'all' ? ['住宿证明.png'] : []), ...hotelPdf]],
        ['飞机', ['飞机甲.png', '飞机乙.png']], ['未填写费用类型', ['未分类.png']],
      ];
      const taxGroups = [['住宿', ['住宿甲.png', ...hotelPdf]],
        ['飞机', ['飞机甲.png', ...(scenario.missingTax ? ['第 6 条费用的抵扣票据'] : [])]], ['未填写费用类型', ['未分类.png']]];
      const expectedSheets = [];
      if (scope !== 'document') for (const [groups, taxCopy] of [[regularGroups, false], [taxGroups, true]]) {
        const files = groups.flatMap(([category, names]) => names.map(name => ({ category, name })));
        for (let index = 0; index < files.length; index += 2) {
          expectedSheets.push({ title: taxCopy ? '抵扣税额票据（附加打印）' : '普通报销单', files: files.slice(index, index + 2) });
        }
      }
      const actualSheets = await output.locator('.expense-claim-print-attachment').evaluateAll(sheets => sheets.map(sheet => ({
        title: sheet.querySelector('h2').textContent,
        files: [...sheet.querySelectorAll('.expense-claim-print-file')].map(file => ({
          category: file.querySelector('.expense-claim-print-file-category').textContent,
          name: file.querySelector('img')?.alt || file.querySelector('strong').textContent,
        })),
      })));
      assert.deepEqual(actualSheets, expectedSheets, 'Types share pages in order, each slot names its type, and only the tax appendix starts a separate section');
      assert.equal(reads.length, scope === 'document' ? 0 : scope === 'all' ? 6 : 5, 'Tax copies reuse originals and never duplicate supporting attachments');
      assert.deepEqual(await typeRows.locator('td:first-child').allTextContents(), ['住宿', '飞机', '未填写费用类型']);
      assert.deepEqual(claim.items, savedItems, 'Grouping never changes the saved expense order or data');
      scenario.expectedSheets = expectedSheets;
    }
    if (scenario.missing) for (const reason of ['附件原件缺失', '请随报销单另附该格式原件', '附件未能显示']) assert.ok(text.includes(reason));
    const width = await output.evaluate(el => el.getBoundingClientRect().width);
    assert.ok(width > 0);
    await output.screenshot({ path: `${artifacts}/${scenario.name}.png` });
    await page.pdf({ path: `${artifacts}/${scenario.name}.pdf`, preferCSSPageSize: true, printBackground: true, displayHeaderFooter: false });
    assert.ok(detailReads >= (scenario.retry ? 3 : 2), 'Printing revalidates full detail rather than using list data');
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')));
    assert.equal(await page.locator('.expense-claim-print-output').count(), 0);
    assert.equal(await page.title(), originalTitle);
    assert.equal(await page.locator('body').evaluate(el => el.classList.contains('expense-printing-claim')), false);
    await page.emulateMedia({ media: 'screen' });
    assert.deepEqual(writes, []); assert.deepEqual(errors, []);
    results.push({ ...scenario, scope, passed: true, itemCount: claim.items.length, attachmentReads: reads });
    console.log(`PASS ${scenario.name}: PDF layout, applicant/recipient identities, hidden note/allocations, grouped counts, tax copies, attachments and cleanup`);
    await context.close();
  }
  await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2) + '\n');
} catch (error) {
  if (currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: `${artifacts}/failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
