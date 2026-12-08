import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { browser, open } from './finance-review-groups.browser.mjs';

const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const results = [];
const widths = (process.env.EXPENSE_TEST_WIDTHS || '1440,1024,390').split(',').map(Number);
const nodes = (process.env.EXPENSE_TEST_NODES || 'department,finance,finance-review,payment').split(',');
let lastPage;
const button = (page, name) => page.getByRole('button', { name, exact: true });
async function checkRequired(label, required) {
  assert.equal(await label.locator('.text-rose-500').count(), Number(required));
  assert.equal(await label.locator('.sr-only').count(), Number(required));
}
async function checkFinanceHeaders(table, invoiceRequired) {
  for (const label of ['费用类型', '消费时间', '报销金额', '费用承担人']) {
    await checkRequired(table.getByRole('columnheader', { name: new RegExp(label) }), true);
  }
  await checkRequired(table.getByRole('columnheader', { name: /发票金额/ }), invoiceRequired);
  for (const label of ['财务核算科目', '不含税价', '抵扣税额', '附件', '备注']) {
    await checkRequired(table.getByRole('columnheader', { name: new RegExp(label) }), false);
  }
}
async function checkInvoiceHeaders(table, invoiceRequired, buyerRequired = false) {
  await checkRequired(table.getByRole('columnheader', { name: /报销金额/ }), true);
  for (const label of ['发票信息', '发票金额']) {
    await checkRequired(table.getByRole('columnheader', { name: new RegExp(label) }), invoiceRequired);
  }
  await checkRequired(table.getByRole('columnheader', { name: /购买方名称/ }), buyerRequired);
  for (const label of ['开票日期', '发票不含税金额', '发票税额', '抵扣税额', '附件', '备注']) {
    await checkRequired(table.getByRole('columnheader', { name: new RegExp(label) }), false);
  }
}
async function checkHeader(table, required) {
  const heading = table.getByRole('columnheader', { name: /电子发票/ });
  await heading.waitFor();
  assert.equal(await heading.locator('.text-rose-500').count(), Number(required));
  assert.equal(await heading.locator('.sr-only').count(), Number(required));
  assert.equal(await table.locator('tbody').getByText('必填', { exact: true }).count(), 0);
  const cell = table.locator('tbody tr').first().getByRole('cell').nth(await heading.evaluate(node => node.cellIndex));
  return cell;
}
async function reopen(page) {
  await page.reload();
  await button(page, '打开RECHECK-TEST审批详情').click();
}
try {
  for (const [width, node, status, label] of [
    [1440, 'department', 'approving', '部门负责人审批'],
    [1440, 'finance', 'finance', '财务初审'],
    [1440, 'finance-review', 'finance', '财务复审'],
    [1440, 'payment', 'payment', '付款确认'],
    [1024, 'department', 'approving', '部门负责人审批'],
    [1024, 'finance-review', 'finance', '财务复审'],
  ]) {
    if (!widths.includes(width) || !nodes.includes(node)) continue;
    const env = await open(width, node, status);
    const { page, stored } = env; lastPage = page;
    const receiptFile = structuredClone(stored.items[0].receiptFiles[0]);
    stored.items = [stored.items[0], stored.items[1], stored.items[24]];
    stored.items.forEach(item => { item.receiptFiles = []; });
    for (const subject of ['cash', 'mj-cmb', 'cash']) {
      stored.cashSubject = subject;
      stored.items.forEach(item => {
        // Cover both historical item accounts and claims with a header account.
        if (node === 'finance') delete item.cashSubject;
        else item.cashSubject = subject;
      });
      await reopen(page);
      const required = subject === 'cash';
      const table = page.getByRole('table', { name: node === 'department' ? '费用与发票明细' : `${label}费用类型汇总`, exact: true });
      const empty = await checkHeader(table, required);
      assert.equal((await empty.innerText()).trim(), '无');
      await empty.scrollIntoViewIfNeeded();
      if (artifacts) await page.screenshot({ path: `${artifacts}/${node}-${width}-${subject}.png` });
      if (node !== 'department') {
        await checkFinanceHeaders(table, true);
        for (const category of ['高铁票', '住宿']) {
          await button(page, `查看${category}费用详情`).click();
          const detail = page.getByRole('table', { name: `${category}发票明细`, exact: true });
          const cell = await checkHeader(detail, required);
          await checkInvoiceHeaders(detail, category === '高铁票');
          const info = page.getByRole('region', { name: category === '高铁票' ? '第1条费用信息' : '第3条费用信息', exact: true });
          for (const label of ['费用说明', '消费时间', '费用归属', '费用承担人']) {
            await checkRequired(info.locator('dt').filter({ hasText: label }), true);
          }
          for (const label of ['事项分组', '财务核算科目', '工程项目', '备注']) {
            await checkRequired(info.locator('dt').filter({ hasText: label }), false);
          }
          assert.equal((await cell.innerText()).trim(), '无');
          await cell.scrollIntoViewIfNeeded();
          if (artifacts && category === '高铁票') await page.screenshot({ path: `${artifacts}/${node}-detail-${width}-${subject}.png` });
          await button(page, '关闭复审费用详情').click();
        }
      }
    }
    if (node !== 'department') {
      stored.cashSubject = 'mj-cmb';
      stored.items.forEach(item => Object.assign(item, { cashSubject: 'mj-cmb', invoiceType: '增值税电子普通发票',
        invoiceNo: '', invoiceAmount: 0, taxAmount: null, amountWithoutTax: null, deductibleTax: 0, approvalAmounts: {} }));
      await reopen(page);
      const summary = page.getByRole('table', { name: `${label}费用类型汇总`, exact: true });
      await checkFinanceHeaders(summary, false);
      await checkHeader(summary, false);
      await button(page, '查看高铁票费用详情').click();
      const detail = page.getByRole('table', { name: '高铁票发票明细', exact: true });
      await checkInvoiceHeaders(detail, false);
      await button(page, '关闭复审费用详情').click();
    }
    stored.items[0].receiptFiles = [receiptFile];
    await reopen(page);
    if (node !== 'department') {
      await checkFinanceHeaders(page.getByRole('table', { name: `${label}费用类型汇总`, exact: true }), true);
      await button(page, '查看高铁票费用详情').click();
      await checkInvoiceHeaders(page.getByRole('table', { name: '高铁票发票明细', exact: true }), true, true);
    }
    await button(page, '查看第1条费用的电子发票，共1份').click();
    await page.getByRole('img', { name: receiptFile.name, exact: true }).waitFor();
    assert.equal(env.writes.length, 0, 'Required indicators and file previews must never write business records');
    assert.deepEqual(env.errors, []);
    results.push({ width, node, cashCmbCash: true, requiredFields: true, optionalFields: true, conditionalInvoiceFields: true, categoryWithoutInvoiceAccounting: true, emptyCellsUnchanged: true, receiptPreview: true });
    await env.context.close();
    console.log(`PASS ${width} ${label}: cash/CMB headers, invoice detail, empty cells and preview`);
  }
  for (const node of ['department', 'finance-review']) {
    if (!widths.includes(390) || !nodes.includes(node)) continue;
    const env = await open(390, node, node === 'department' ? 'approving' : 'finance'); lastPage = env.page;
    assert.equal(await env.page.getByRole('columnheader', { name: /电子发票/ }).count(), 0);
    assert.equal(await button(env.page, '查看第1条费用详情').count(), 0);
    assert.equal(env.writes.length, 0);
    assert.deepEqual(env.errors, []);
    results.push({ width: 390, node, mobileUnchanged: true });
    await env.context.close();
    console.log(`PASS 390 ${node}: existing mobile approval retained`);
  }
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2));
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({ path: `${artifacts}/failure.png` });
  throw error;
} finally { await browser.close(); }
console.log('All APIs mocked; no production records changed.');
