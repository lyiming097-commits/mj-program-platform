import assert from 'node:assert/strict';

export async function checkListParity(page, { select, year, requests, failExport }) {
  const rows = page.locator('.opportunity-list tbody tr');
  const multi = async (label, values) => {
    await page.getByRole('button', { name: label, exact: true }).click();
    const panel = page.getByRole('dialog', { name: label, exact: true });
    for (const value of values) await panel.getByRole('checkbox', { name: value, exact: true }).check();
    await page.keyboard.press('Escape');
  };
  assert.equal(await page.getByRole('button', { name: '项目月份', exact: true }).isDisabled(), true);
  await multi('列表阶段', ['方案渗透', '挂网投标']);
  assert.equal(await rows.count(), 4);
  await select('年份', year);
  await multi('项目月份', ['10月', '11月']);
  await select('列表主被动', '主动项目');
  await select('集成工作', '工程+设备');
  assert.equal(await rows.count(), 1);
  assert.match(await rows.innerText(), /建设项目3/);
  await page.getByRole('searchbox', { name: '搜索商机名称', exact: true }).fill('智慧教室');
  await page.getByRole('searchbox', { name: '搜索客户名称', exact: true }).fill('测试学校3');
  await page.reload();
  await page.getByRole('button', { name: '导出', exact: true }).waitFor();
  assert.equal(await rows.count(), 1, '所有列表筛选在刷新后恢复');
  assert.equal(await page.getByRole('combobox', { name: '列表主被动', exact: true }).inputValue(), '主动项目');
  failExport(true);
  await page.getByRole('button', { name: '导出', exact: true }).click();
  await page.getByRole('alert').filter({ hasText: '导出暂不可用' }).waitFor();
  assert.equal(await rows.count(), 1, '导出失败保留筛选和列表');
  failExport(false);
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: '重试导出', exact: true }).click();
  await downloaded;
  const query = new URLSearchParams(requests.findLast(request => request.path.endsWith('/opportunities/export')).search);
  for (const [key, value] of Object.entries({ stages: '方案渗透,挂网投标', months: '10,11', year, projectSituations: '主动项目', integrationWorkPreset: '工程,设备', name: '智慧教室', customerName: '测试学校3' })) assert.equal(query.get(key), value, `导出参数 ${key}`);
  await page.getByRole('tab', { name: '商机看板', exact: true }).click();
  await page.locator('[data-opportunity-id="opp-0-0"]').waitFor();
  assert.ok(await page.locator('[data-opportunity-id]').count() > 4, '列表专用筛选不暗中裁剪看板');
  await page.getByRole('button', { name: /^清除 / }).click();
  const missing = page.locator('[data-opportunity-id="opp-1-1"]');
  await missing.waitFor();
  const metric = label => missing.locator('.opportunity-card__amounts > div').filter({ has: page.locator('dt', { hasText: label }) }).locator('dd');
  assert.equal(await metric('我方金额').innerText(), '—');
  assert.equal(await metric('权重金额').innerText(), '—');
  assert.equal(await metric('成功率').innerText(), '—');
  const amount = page.getByRole('button', { name: '方案渗透金额合计', exact: true });
  await amount.focus();
  const tooltip = page.getByRole('tooltip', { name: '方案渗透金额分布', exact: true });
  await tooltip.waitFor({ state: 'visible' });
  assert.match(await tooltip.innerText(), /主动加权 ¥7\.7万/);
  assert.match(await tooltip.innerText(), /被动加权 ¥12\.5万/);
  await page.getByRole('tab', { name: '商机列表', exact: true }).click();
  await rows.first().waitFor();
  const scroller = page.locator('.opportunity-list__scroll');
  const titleCell = rows.first().locator('td').nth(1);
  const before = await titleCell.boundingBox();
  const headerTop = (await page.locator('.opportunity-list thead').boundingBox()).y;
  await scroller.evaluate(el => { el.scrollLeft = 300; el.scrollTop = 200; });
  assert.equal(Math.round((await titleCell.boundingBox()).x), Math.round(before.x), '横向浏览保持商机名称列固定');
  assert.equal(Math.round((await page.locator('.opportunity-list thead').boundingBox()).y), Math.round(headerTop), '纵向浏览保持两行表头固定');
  await scroller.evaluate(el => { el.scrollLeft = 0; el.scrollTop = 0; });
}

export async function checkDetailParity(page, drawer) {
  await drawer.getByRole('table', { name: '竞争对手情况', exact: true }).getByText('真实字段厂商', { exact: true }).waitFor();
  assert.match(await drawer.getByRole('table', { name: '竞争对手情况' }).innerText(), /竞争产品与价格说明/);
  assert.match(await drawer.getByRole('table', { name: '经销商情况' }).innerText(), /较强/);
  await drawer.getByRole('table', { name: '终端用户联系人' }).getByText('测试联系人', { exact: true }).waitFor();
  for (const value of ['我方智慧教室设备', '土建由总包负责', '控制程度测试', '评分标准测试', '320']) await drawer.getByText(value, { exact: true }).waitFor();
  assert.equal(await drawer.locator('strong').filter({ hasText: '中标正文' }).count(), 1, '中标记录保留富文本而非显示 HTML 源码');
  assert.equal(await drawer.locator('script,iframe,[onerror]').count(), 0);
  assert.equal(await page.evaluate(() => window.__richInjected), undefined);
  const download = page.waitForEvent('download');
  await drawer.getByRole('button', { name: '测试合同.pdf', exact: true }).click();
  assert.equal((await download).suggestedFilename(), '测试合同.pdf');
}
