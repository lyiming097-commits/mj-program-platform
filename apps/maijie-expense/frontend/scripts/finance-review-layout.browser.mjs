import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { browser, open } from './finance-review-groups.browser.mjs';

const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const expected = ['*费用类型（必填）','财务核算科目','*消费时间（必填）','*报销金额（必填）','不含税价','抵扣税额','*发票金额（必填）','*费用承担人（必填）','*电子发票（必填）','附件','备注','已阅','详情'];
const results = []; let lastPage;
async function nativeDrag(page, region) {
  await region.evaluate(el => { el.scrollLeft = 0; el.scrollIntoView({ block: 'end' }); });
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const point = await region.evaluate(el => {
    const box = el.getBoundingClientRect(), style = getComputedStyle(el, '::-webkit-scrollbar');
    return { x: box.x + el.clientWidth * el.clientWidth / el.scrollWidth / 2,
      y: box.bottom - parseFloat(style.height) / 2, lane: el.offsetHeight - el.clientHeight };
  });
  assert.ok(point.lane > 0, 'The native scrollbar is visible');
  await page.mouse.move(point.x, point.y); await page.mouse.down();
  await page.mouse.move(point.x + 160, point.y, { steps: 12 }); await page.mouse.up();
  await page.waitForFunction(el => el.scrollLeft > 50, await region.elementHandle());
}
try {
  const seed = await open(1440); const original = structuredClone(seed.stored.items); await seed.context.close();
  const source = '/api/maijie-expense/test-image';
  const file = (id, name) => ({ id, name, type: 'image/png', url: source + '?file=' + id });
  const items = [...original.slice(0,24), ...['住宿','打车','过路费','餐费','网络费+通讯费用'].map((category,index) => ({
    ...original[24], id:String(1100+index), stableId:`summary-${index}`, category,
  }))];
  items[0].receiptFiles = [file('a','电子发票甲.png')];
  items[23].receiptFiles = [file('b','电子发票乙.png')];
  items[0].supplementFiles = [file('c','附件甲.png')];
  items[23].routeFiles = [file('d','行程证明乙.png')];
  items[22].date = ''; // Missing consumption dates must not be replaced by invoice dates.
  for (const width of [1732,1440,1024]) {
    const env = await open(width,'finance-review','finance',true,'standard',{claim:{items}});
    const { page } = env; lastPage = page;
    const before = structuredClone(env.stored);
    const summary = page.getByRole('table',{name:'财务复审费用类型汇总',exact:true}); await summary.waitFor();
    const headings = await summary.locator(':scope > thead > tr > th').evaluateAll(cells => cells.map(cell => {
      const copy = cell.cloneNode(true); copy.querySelectorAll('output,[role="combobox"],[aria-label="全部已阅"]').forEach(el => el.remove());
      return copy.textContent.replace(/\s+/g,'');
    }));
    assert.deepEqual(headings,expected);
    assert.equal(await page.getByRole('combobox',{name:'筛选事项分组',exact:true}).count(),0);
    assert.equal(await summary.locator(':scope > tbody > .expense-review-category-row').count(),6);
    const rail = summary.getByRole('row',{name:'高铁票汇总，24笔费用',exact:true});
    assert.match(await rail.locator('[data-field="date"]').innerText(),/2026-11-01\s*～ 2026-11-24\s+1 笔未填写/);
    assert.equal(await summary.getByRole('row',{name:'住宿汇总，1笔费用',exact:true}).locator('[data-field="date"]').innerText(),'2026-11-25');
    for (const [field,value] of Object.entries({amount:'¥2,400.00',net:'¥2,280.00',tax:'¥120.00',originalInvoiceAmount:'¥2,640.00'})) {
      const cell = rail.locator(`[data-field="${field}"]`); assert.equal(await cell.innerText(),value);
      assert.ok(await cell.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
    }
    assert.match(await rail.locator('[data-field="accountingSubject"]').innerText(),/差旅费/);
    assert.equal(await rail.locator('[data-field="accountingBearers"] .expense-review-bearer').count(), 1);
    assert.match(await rail.locator('[data-field="accountingBearers"]').innerText(), /产品部 · 隔离复审员\s+¥2,400.00/);
    assert.equal(await rail.locator('[data-field="review"]').innerText(),'未阅\n0/24');
    await summary.locator('th[data-field="review"]').getByRole('button',{name:'全部已阅',exact:true}).waitFor();
    assert.equal(await page.getByRole('combobox',{name:'筛选财务核算科目',exact:true}).count(),1);
    assert.ok((await rail.boundingBox()).height <= 100,'Each category stays one compact row');
    const pager = page.getByRole('navigation',{name:'费用类型分页',exact:true});
    assert.match(await pager.locator('..').innerText(),/共 6 类 · 29 笔费用 · 每页 20 类/);
    assert.ok(await pager.getByRole('button',{name:'下一页',exact:true}).isDisabled());
    await rail.scrollIntoViewIfNeeded();
    assert.ok((await rail.getByRole('button',{name:'查看高铁票费用详情',exact:true}).boundingBox()).height < 35);
    if (artifacts) await page.screenshot({path:`${artifacts}/summary-${width}.png`});
    const viewport = page.getByRole('region',{name:'费用类型汇总横向浏览',exact:true});
    if (width === 1024) {
      await nativeDrag(page,viewport);
      assert.equal(await page.getByRole('dialog',{name:'费用明细详情',exact:true}).count(),0);
      await viewport.focus(); const prior=await viewport.evaluate(el=>el.scrollLeft);await viewport.press('ArrowLeft');
      assert.ok(await viewport.evaluate((el,prior)=>el.scrollLeft<prior,prior));
      if (artifacts) await page.screenshot({path:`${artifacts}/summary-right-${width}.png`});
    }
    for (const [kind,names] of [['电子发票',['电子发票甲.png','电子发票乙.png']],['附件',['附件甲.png','行程证明乙.png']]]) {
      const link=rail.getByRole('button',{name:`查看高铁票的${kind}，共2份`,exact:true});await link.click();
      const dialog=page.getByRole('dialog',{name:`高铁票 · ${kind}`,exact:true});await dialog.waitFor();
      for(const name of names)assert.match(await dialog.innerText(),new RegExp(name.replace('.','\\.')));
      await dialog.getByRole('button',{name:'关闭附件预览',exact:true}).click();await dialog.waitFor({state:'hidden'});
      assert.ok(await link.evaluate(el=>el===document.activeElement));
    }
    await page.getByRole('button',{name:'消费时间：按升序排列',exact:true}).click();
    assert.equal(await summary.locator('th[data-field="date"]').getAttribute('aria-sort'),'ascending');
    await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
    const invoice=page.getByRole('table',{name:'高铁票发票明细',exact:true});await invoice.waitFor();
    assert.equal(await invoice.locator('tbody tr').count(),20);
    const innerPager=page.getByRole('navigation',{name:'高铁票发票明细分页',exact:true});
    await innerPager.getByRole('button',{name:'下一页',exact:true}).click();assert.equal(await invoice.locator('tbody tr').count(),4);
    await innerPager.getByRole('button',{name:'上一页',exact:true}).click();assert.equal(await invoice.locator('tbody tr').count(),20);
    await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
    await page.setViewportSize({width:1024,height:768});
    await viewport.evaluate(el=>{el.scrollLeft=el.scrollWidth;});
    const cells=await rail.getByRole('cell').evaluateAll(cells=>cells.map(el=>({left:el.getBoundingClientRect().left,right:el.getBoundingClientRect().right})));
    for(let i=1;i<cells.length;i++)assert.ok(cells[i].left>=cells[i-1].right-1);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(env.errors,[]);assert.equal(env.writes.length,0);assert.deepEqual(env.stored,before);
    results.push({width,summaryColumns:true,consumptionRange:true,missingDates:true,fourAmounts:true,groupFilePreview:true,compactRows:true,pagination:true,nativeDrag:width===1024,resize:true,noMutation:true});
    await env.context.close();
  }
  const mixedItems = structuredClone(original.slice(0, 5));
  mixedItems[0].accountingDepartment = { departments: [{id:'d1',name:'产品部'},{id:'d2',name:'售后部'}],
    bearers: [{id:'a',name:'刘甲',departmentId:'d1',departmentName:'产品部',amount:30},
      {id:'b',name:'陈乙',departmentId:'d2',departmentName:'售后部',amount:70}] };
  mixedItems[1].accountingDepartment = { departments: [{id:'d1',name:'产品部'}],
    bearers: [{id:'a',name:'刘甲',departmentId:'d1',departmentName:'产品部',amount:100}] };
  for (const index of [2,3,4]) Object.assign(mixedItems[index], {expenseAttribution:'project',accountingDepartment:null,
    projectId:index === 4 ? 'p2' : 'p1',projectName:index === 4 ? '安装项目' : '海安项目',
    projectBearers:index === 2 ? [{id:'a',name:'刘甲'},{id:'b',name:'陈乙'}] : [{id:'a',name:'刘甲'}]});
  for (const width of [1440,1024]) {
    const env = await open(width,'finance-review','finance',true,'standard',{claim:{items:mixedItems}});
    const { page } = env; lastPage = page;
    const before = structuredClone(env.stored);
    const row = page.getByRole('row',{name:'高铁票汇总，5笔费用',exact:true});
    const cell = row.locator('[data-field="accountingBearers"]'); await cell.waitFor();
    const values = await cell.locator('.expense-review-bearer').evaluateAll(rows => rows.map(row => [...row.children].map(el => el.textContent)));
    assert.deepEqual(values, [['产品部 · 刘甲','¥130.00'],['售后部 · 陈乙','¥70.00'],
      ['海安项目 · 刘甲','¥150.00'],['海安项目 · 陈乙','¥50.00'],['安装项目 · 刘甲','¥100.00']]);
    const boxes = await cell.locator('.expense-review-bearer').evaluateAll(rows => rows.map(row => ({top:row.getBoundingClientRect().top,
      bottom:row.getBoundingClientRect().bottom, width:row.clientWidth, scroll:row.scrollWidth})));
    for (let index=0; index<boxes.length; index++) {
      assert.ok(boxes[index].scroll <= boxes[index].width + 1);
      if(index) assert.ok(boxes[index].top >= boxes[index-1].bottom);
    }
    await cell.evaluate(el=>el.scrollIntoView({block:'center',inline:'center'}));
    if(artifacts)await page.screenshot({path:`${artifacts}/bearers-${width}.png`});
    assert.deepEqual(env.errors,[]);assert.equal(env.writes.length,0);assert.deepEqual(env.stored,before);
    results.push({width,mergedDepartmentAndProjectBearers:true,separatePeopleRows:true,noMutation:true});
    await env.context.close();
  }
  if(artifacts)await writeFile(`${artifacts}/results.json`,JSON.stringify(results,null,2));
  console.log(JSON.stringify(results));
}catch(error){
  if(artifacts&&lastPage&&!lastPage.isClosed()){
    await lastPage.screenshot({path:`${artifacts}/failure.png`});await writeFile(`${artifacts}/failure.html`,await lastPage.content());
  }
  throw error;
}finally{await browser.close();}
