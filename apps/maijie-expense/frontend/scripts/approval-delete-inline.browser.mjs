import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN;
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin || ''), 'Use a local build with mocked APIs');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'amount-columns-isolated', userId: 'tester', name: '隔离核验员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 1, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const department = { deptId: 'test-dept', name: '隔离测试部门' };
const base = { id: 'approval-delete-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'AMOUNT-COLUMNS-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: department.name, departmentId: department.deptId, bearer: session.name, bearerId: session.userId,
  bearerDepartment: department.name, recipients: [{ id: session.userId, name: session.name }],
  reason: '新增金额列隔离验证', cashSubject: 'cash', expenseStartDate: '2026-11-23', expenseEndDate: '2026-11-23', travelDays: 1,
  amount: 80, currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [],
  approvalItemEditSupported: true, approvalFinanceEditVersion: 1, expenseCategoryEditVersion: 1,
  expenseCategoryAmountVersion: 1, expenseAccountingDepartmentVersion: 1, invoiceTaxRulesVersion: 4,
  items: [{ id: '1', stableId: 'amount-columns-item', category: '办公用品', calculationCategory: '办公用品', requiresInvoice: true,
    expenseAttribution: 'department', description: '新增金额列隔离验证明细', date: '2026-11-23', invoiceDate: '2026-11-23',
    amount: 80, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, deductibleTax: 5,
    approvalAmounts: { amountWithoutTax: 104, deductibleTax: 5, invoiceAmount: 110 },
    invoiceNo: 'AMOUNT-COLUMNS-INVOICE', buyerName: INVOICE_TITLES[0].name, invoiceType: '增值税专用发票',
    accountingSubject: '管理费用', receiptFiles: [], routeFiles: [], supplementFiles: [],
    reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }] };
const scenarios = [{width:1920,retry:true},{width:1440},{width:1024},{width:1440,readonly:true},
  {width:1440,unsupported:true},{width:1024,last:true},{width:1024,conflict:true},{width:390}];
const browser = await chromium.launch({headless:true,args:['--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
let currentPage;
try {
for (const scenario of scenarios.filter(row=>!process.env.EXPENSE_TEST_WIDTH||String(row.width)===process.env.EXPENSE_TEST_WIDTH)) {
  const {width}=scenario;
  let stored={...structuredClone(base),status:'finance',canAmend:!scenario.readonly,canApprove:!scenario.readonly,
    approvalItemDeleteSupported:!scenario.unsupported,submittedAt:'2026-11-18T02:05:00Z',date:'2026-11-12',
    timeline:[{id:'apply',label:'报销申请',state:'done',owner:'申请人'},{id:'finance',label:'财务初审',state:'current',owner:session.name}]};
  if(!scenario.last) for(const [id,amount] of [['2',50],['3',70]]) stored.items.push({...structuredClone(stored.items[0]),id,stableId:'item-'+id,
    description:'保留费用 '+id,amount,invoiceAmount:amount,deductibleTax:0,reviewItemVersion:'version-'+id,review:{reviewed:id==='2',version:1,reviewer:session.name}});
  stored.items[0].review={reviewed:true,version:1,reviewer:session.name};
  stored.amount=stored.items.reduce((sum,item)=>sum+item.amount,0);
  const context=await browser.newContext({viewport:{width,height:width<768?844:960},locale:'zh-CN',reducedMotion:'reduce'});
  await context.addInitScript(value=>sessionStorage.setItem('mj_program_login_session',JSON.stringify(value)),session);
  const writes=[],errors=[]; let release;
  await context.route('**/api/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(path.endsWith('/delete')) {
      const body=request.postDataJSON(); writes.push(body);
      assert.ok(!scenario.readonly&&!scenario.unsupported&&!scenario.last&&width>=768);
      assert.ok(path.endsWith('/items/2/delete'));
      if(scenario.conflict) return route.fulfill({status:409,json:{error:'费用或审批节点已变化，本次未删除'}});
      if(writes.length===1) {
        assert.equal(body.revision,stored.revision); assert.equal(body.itemVersion,'version-2'); assert.equal(body.nodeId,'finance');
        if(scenario.retry) await new Promise(resolve=>{release=resolve;});
        stored={...stored,revision:stored.revision+1,items:stored.items.filter(item=>item.id!=='2')};
        stored.amount=stored.items.reduce((sum,item)=>sum+item.amount,0);
        if(scenario.retry) return route.fulfill({status:503,json:{error:'隔离响应丢失，请重试'}});
      } else assert.deepEqual(body,writes[0]);
      return route.fulfill({json:{ok:true,item:stored}});
    }
    assert.ok(['GET','HEAD'].includes(request.method())||path.includes('/session'),'Unexpected write '+path);
    let data={ok:true,items:[],data:[],count:0};
    if(path.includes('/session')) data={ok:true,...session};
    else if(path.endsWith('/directory')) data={departments:[department],employees:[{userId:session.userId,name:session.name,departments:[department]}],orgRevision:1};
    else if(path.endsWith('/expense-categories')) data={data:EXPENSE_CATEGORY_DEFINITIONS,expenseCategoryCatalogVersion:1};
    else if(path.endsWith('/invoice-titles')) data={data:INVOICE_TITLES};
    else if(path.endsWith('/claims')||path.endsWith('/approvals')||path.endsWith('/claims/991')) data={items:[stored],item:stored,count:1,page:1,pages:1};
    await route.fulfill({json:data});
  });
  const page=await context.newPage();currentPage=page;page.setDefaultTimeout(12000);page.on('pageerror',error=>errors.push(error.message));
  await page.goto(origin+'/maijie-expense/approvals/');
  await page.getByRole('button',{name:'打开AMOUNT-COLUMNS-TEST审批详情',exact:true}).click();
  const summary=page.getByRole('region',{name:'报销概览',exact:true});await summary.waitFor();await page.waitForTimeout(350);
  if(width>=768) {
    for(const label of ['报销总金额','发票总金额','可抵扣税额','提交时间']) {
      const text=summary.getByText(label,{exact:true}),value=text.locator('..').locator('strong');
      const {a,b}=await text.locator('..').evaluate(el=>({a:el.querySelector('span').getBoundingClientRect().toJSON(),b:el.querySelector('strong').getBoundingClientRect().toJSON()}));
      assert.ok(b.x+0.5>=a.x+a.width,label+' follows label '+JSON.stringify({scenario,a,b}));assert.ok(Math.abs(a.y+a.height-b.y-b.height)<6,label+' same line');
    }
    for(const title of ['报销基础信息','费用明细']) {
      const heading=page.getByRole('heading',{name:title,exact:true}),info=heading.locator('..').locator('p');
      const {a,b}=await heading.locator('..').evaluate(el=>({a:el.querySelector('h3').getBoundingClientRect().toJSON(),b:el.querySelector('p').getBoundingClientRect().toJSON()}));
      assert.ok(b.x+0.5>=a.x+a.width,title+' follows heading '+JSON.stringify({scenario,a,b}));assert.ok(Math.abs(a.y-b.y)<8,title+' same line');
    }
    if(artifacts) await page.screenshot({path:`${artifacts}/inline-${width}-${scenarios.indexOf(scenario)}.png`});
    if(scenario.retry) {
      await page.getByRole('button',{name:'标记第3条费用的问题',exact:true}).click();
      const problem=page.getByRole('dialog',{name:'标记费用问题',exact:true});
      await problem.getByRole('textbox',{name:'问题说明',exact:true}).fill('保留第三条问题说明');
      await problem.getByRole('button',{name:'保存问题',exact:true}).click();await problem.waitFor({state:'hidden'});
    }
    await page.getByRole('button',{name:`查看第${scenario.last?1:2}条费用详情`,exact:true}).click();
    const detail=page.getByRole('dialog',{name:'费用明细详情',exact:true,includeHidden:true});await detail.waitFor();
    const remove=detail.getByRole('button',{name:'删除本条费用',exact:true});
    if(scenario.readonly) assert.equal(await remove.count(),0);
    else {
      await remove.waitFor();assert.equal(await remove.innerText(),'删除本条费用');
      assert.equal(await detail.getByRole('textbox',{name:/费用说明/}).count(),0);
      if(artifacts) await detail.screenshot({path:`${artifacts}/delete-${width}-${scenarios.indexOf(scenario)}.png`});
      await remove.click();const confirm=page.getByRole('alertdialog',{name:'删除本条费用？',exact:true});await confirm.waitFor();
      assert.notEqual(await confirm.evaluate(el=>getComputedStyle(el).backgroundColor),'rgba(0, 0, 0, 0)');
      assert.equal(await confirm.evaluate(el=>getComputedStyle(el.parentElement).zIndex),'220');
      if(artifacts) await confirm.screenshot({path:`${artifacts}/confirm-${width}-${scenarios.indexOf(scenario)}.png`});
      await confirm.getByRole('button',{name:'取消',exact:true}).click();await confirm.waitFor({state:'detached'});
      assert.equal(await detail.isVisible(),true);assert.deepEqual(writes,[]);
      assert.equal(await remove.evaluate(el=>el===document.activeElement),true);
      await remove.click();await confirm.getByRole('button',{name:'确认删除',exact:true}).click();
      if(scenario.unsupported||scenario.last) {
        await confirm.getByText(scenario.unsupported?/尚未启用/:/至少需要保留一条/).waitFor();assert.deepEqual(writes,[]);
      } else if(scenario.conflict) {
        await confirm.getByText('费用或审批节点已变化，本次未删除',{exact:true}).waitFor();assert.equal(stored.items.length,3);
      } else {
        if(scenario.retry) {
          await page.waitForFunction(()=>document.querySelector('[role="alertdialog"][aria-busy="true"]'));
          assert.equal(await confirm.getByRole('button',{name:'取消',exact:true}).isDisabled(),true);
          await page.keyboard.press('Escape');assert.equal(await confirm.isVisible(),true);
          while(!release) await page.waitForTimeout(10);
          release();await confirm.getByText('隔离响应丢失，请重试',{exact:true}).waitFor();
          assert.equal(await detail.locator('.expense-item-detail-frame').count(),1);await confirm.getByRole('button',{name:'确认删除',exact:true}).click();
        }
        await confirm.waitFor({state:'detached'});await detail.waitFor({state:'detached'});
        await page.getByText('费用已删除，金额已重新汇总。',{exact:true}).waitFor();
        assert.equal(writes.length,scenario.retry?2:1);assert.equal(stored.items.length,2);
        assert.equal(await summary.getByText('¥150.00',{exact:true}).count(),1);
        assert.equal(await page.getByRole('button',{name:'查看第3条费用详情',exact:true}).count(),0);
        if(scenario.retry) {
          await page.getByRole('button',{name:'修改第2条费用的问题',exact:true}).click();
          const problem=page.getByRole('dialog',{name:'修改费用问题',exact:true});
          assert.equal(await problem.getByRole('textbox',{name:'问题说明',exact:true}).inputValue(),'保留第三条问题说明');
          await problem.getByRole('button',{name:'取消',exact:true}).click();await problem.waitFor({state:'hidden'});
          assert.equal(await page.getByRole('button',{name:'取消第1条费用已阅',exact:true}).getAttribute('aria-pressed'),'true');
        }
        await page.getByRole('button',{name:'查看第2条费用详情',exact:true}).click();await detail.waitFor();
        await detail.getByText('保留费用 3',{exact:true}).waitFor();
      }
    }
  } else {
    assert.equal(await page.getByRole('button',{name:'删除本条费用',exact:true}).count(),0);
    const text=summary.getByText('报销总金额',{exact:true}),a=await text.boundingBox(),b=await text.locator('..').locator('strong').boundingBox();
    assert.ok(b.y>a.y+a.height);
  }
  assert.deepEqual(errors,[]);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await context.close();console.log('PASS',JSON.stringify(scenario));
}
} catch(error) {
  if(artifacts&&currentPage&&!currentPage.isClosed()) await currentPage.screenshot({path:artifacts+'/failure.png',fullPage:true});throw error;
} finally {await browser.close();}
