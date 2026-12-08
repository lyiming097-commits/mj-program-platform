import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22004';
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin), 'Use a local preview/build with all APIs mocked');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'independent-fields-isolated', userId: 'tester', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 4, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2, expenseOwnershipEditVersion: 4, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const departments = [{ deptId: 'own', name: '业务部', managerUserIds: ['tester'], pinyin: 'yewubu', pinyinInitials: 'ywb' }, { deptId: 'other', name: '研发部', managerUserIds: ['other-person'], pinyin: 'yanfabu', pinyinInitials: 'yfb' }, { deptId: 'outside', name: '仅用于第三项的部门' }, { deptId: 'empty', name: '空部门' }, { deptId: 'disabled', name: '停用部门', expenseEnabled: false }];
const employees = [{ userId: 'tester', name: session.name, departments: [departments[0]] }, { userId: 'other-person', name: '研发承担人', departments: [departments[1]] }];
const project = { id: 'p1', name: '配置工程项目', bearers: [{ id: 'tester', name: session.name }, { id: 'other-person', name: '研发承担人' }] };
const makeClaim = () => ({ id: 'bulk-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'FIELDS-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: '业务部', departmentId: 'own', bearer: session.name, bearerId: session.userId, bearerDepartment: '业务部', bearerDepartmentId: 'own',
  recipients: [{ id: session.userId, name: session.name }], reason: '费用批量设置隔离验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-24', expenseEndDate: '2026-11-24', travelDays: 1, date: '2026-11-24', amount: 246.9,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [{ id: 'group-old', name: '原事项', color: 'blue' }, { id: 'group-other', name: '已有事项', color: 'teal' }],
  approvalItemEditSupported: true, approvalItemDeleteSupported: true, approvalItemMatterGroupCreateSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 4,
  expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2, expenseOwnershipEditVersion: 4, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, invoiceTaxRulesVersion: 4,
  items: Array.from({ length: 17 }, (_, i) => ({ id: String(i + 1), stableId: 'line-' + (i + 1), category: '办公用品', calculationCategory: '办公用品',
    matterGroupId: 'group-old', description: '原费用说明 ' + (i + 1), date: '2026-11-24', requiresInvoice: false, amount: 123.45, invoiceAmount: 0,
    amountWithoutTax: 123.45, deductibleTax: 0, expenseAttribution: 'department', accountingDepartment: { id: 'own', name: '业务部', managerId: 'tester', managerName: session.name,
      bearers: [{ id: 'tester', name: session.name, amount: 10 }] },
    receiptFiles: [], routeFiles: [], supplementFiles: [{ id: 1000 + i, name: '原附件.png', type: 'image/png' }],
    reviewItemVersion: 'v1-' + i, review: { reviewed: true, version: 1 } })) });

employees.push({ userId: 'colleague', name: '同部门同事', departments: [departments[0]], pinyin: 'tongbumen', pinyinInitials: 'tbm' });
employees.push({ userId: 'inactive', name: '停用部门员工', departments: [departments[4]] });
employees.push({ userId: 'outsider', name: '其他部门人员', departments: [departments[2]] });

const browser = await chromium.launch({headless:true,args:['--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
const results=[];let lastPage;
const all=[26,25.44,24.57,1.43],groupA=[21,22.26,19.75,1.25],three=[3,3.18,2.82,.18],zero=[0,0,0,0];
try{
for(const width of [1440,1024].filter(w=>!process.env.EXPENSE_TEST_WIDTH||w===Number(process.env.EXPENSE_TEST_WIDTH)))for(const mode of ['approval','readonly']){
  let stored=makeClaim();const base=stored.items[0],editable=mode==='approval';
  stored.items=Array.from({length:25},(_,i)=>({...structuredClone(base),id:String(i+1),stableId:'line-'+(i+1),reviewItemVersion:'v1-'+i,
    matterGroupId:i<21?'group-old':'group-other',category:i<21?'办公用品':'交通费',calculationCategory:i<21?'办公用品':'交通费',
    accountingSubject:i<18?'科目 A':'科目 B',requiresInvoice:true,amount:1,invoiceAmount:1.06,amountWithoutTax:1,taxAmount:.06,deductibleTax:.06,
    receiptFiles:[],supplementFiles:[],accountingDepartment:{departments:[{id:'own',name:'业务部'}],bearers:[{id:'tester',name:session.name,departmentId:'own',departmentName:'业务部',amount:1}]}}));
  stored.items[0].approvalAmounts={amountWithoutTax:1.01,deductibleTax:.05,invoiceAmount:1.06};
  stored.items[0].accountingDepartment={departments:[{id:'own',name:'业务部'},{id:'other',name:'研发部'}],
    bearers:[{id:'tester',name:session.name,departmentId:'own',departmentName:'业务部',amount:.5},
      {id:'other-person',name:'研发承担人',departmentId:'other',departmentName:'研发部',amount:.5}]};
  Object.assign(stored.items[24],{requiresInvoice:false,amount:2,invoiceAmount:999,amountWithoutTax:999,deductibleTax:99});
  stored.amount=26;
  const claim=()=>({...stored,status:'finance',canEdit:false,canAmend:editable,canApprove:editable});
  const writes=[],errors=[];
  const context=await browser.newContext({viewport:{width,height:960},locale:'zh-CN',reducedMotion:'reduce'});
  await context.routeWebSocket('**',socket=>socket.send(JSON.stringify({type:'connected'})));
  await context.addInitScript(value=>sessionStorage.setItem('mj_program_login_session',JSON.stringify(value)),session);
  await context.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(!['GET','HEAD'].includes(req.method())&&!path.includes('/session')){
      assert.match(path,/items\/1\/amend$/);
      const form=await new Response(req.postDataBuffer(),{headers:{'content-type':req.headers()['content-type']}}).formData();
      const body=JSON.parse(form.get('payload'));writes.push(body);
      assert.equal(body.editField,'tax');assert.equal(body.items[0].deductibleTax,.11);
      stored.items[0].approvalAmounts.deductibleTax=.11;stored.items[0].deductibleTax=.11;stored.revision++;stored.items[0].reviewItemVersion='v'+stored.revision;
      return route.fulfill({json:{ok:true,item:claim()}});
    }
    let data={ok:true,items:[],data:[],count:0,total:0};
    if(path.includes('/session'))data={ok:true,...session};
    else if(path.endsWith('/directory'))data={departments,employees,orgRevision:1};
    else if(path.endsWith('/expense-categories'))data={data:EXPENSE_CATEGORY_DEFINITIONS,expenseCategoryCatalogVersion:1};
    else if(path.endsWith('/projects'))data={items:[project],total:1,hasNext:false};
    else if(path.endsWith('/invoice-titles'))data={data:INVOICE_TITLES};
    else if(path.endsWith('/claims')||path.endsWith('/approvals')||path.endsWith('/claims/991'))data={items:[claim()],item:claim(),count:1,page:1,pages:1};
    return route.fulfill({json:data});
  });
  const page=await context.newPage();page.on('pageerror',e=>console.error(e.message));page.on('requestfailed',r=>console.error(r.url(),r.failure()?.errorText));lastPage=page;page.setDefaultTimeout(12000);page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin+'/maijie-expense/approvals/');
  await page.getByRole('button',{name:'打开FIELDS-TEST审批详情',exact:true}).click();
  const table=page.getByRole('table',{name:'费用与发票明细',exact:true,includeHidden:true}),heading=table.locator('thead');
  const top=page.getByRole('region',{name:'报销概览',exact:true});
  const topValues=await top.locator('strong').allTextContents();
  assert.ok(topValues.includes('¥24.57'));assert.ok(topValues.includes('¥1.43'));
  assert.equal(await page.getByRole('button',{name:'修改第1条费用的不含税价',exact:true}).count(),0);
  async function totals(expected,count,filtered=false){
    await heading.waitFor();
    const actual=await heading.locator('output').allTextContents();
    assert.deepEqual(actual.map(t=>Number(t.replace(/[^\d.-]/g,''))),expected);
    assert.equal(await heading.locator('output').first().getAttribute('title'),(filtered?'筛选合计':'合计')+'（'+count+' 笔）');
    assert.equal(await table.locator('tfoot').count(),0);
    const positions=await heading.locator('output').evaluateAll(outputs=>outputs.map(el=>{
      const cell=el.closest('th').getBoundingClientRect(),label=el.previousElementSibling.getBoundingClientRect(),r=el.getBoundingClientRect();
      return {top:r.top,bottom:r.bottom,labelBottom:label.bottom,left:r.left,right:r.right,cellLeft:cell.left,cellRight:cell.right,cellBottom:cell.bottom,clientWidth:el.clientWidth,scrollWidth:el.scrollWidth};
    }));
    assert.equal(positions.length,4);
    assert.ok(positions.every(p=>p.top>=p.labelBottom&&p.bottom<=p.cellBottom&&p.left>=p.cellLeft&&p.right<=p.cellRight&&p.scrollWidth<=p.clientWidth+1),'Each total fits directly below its column label');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  }
  async function filter(label,value){
    await page.getByRole('combobox',{name:label,exact:true}).click();
    await page.getByRole('option',{name:value,exact:true}).click();
  }
  async function clear(name){await page.getByRole('button',{name,exact:true}).click();}
  await totals(all,25);
  const pagination=page.getByRole('navigation',{name:'单据费用明细分页',exact:true});
  await pagination.getByRole('button',{name:'第 2 页',exact:true}).click();await totals(all,25);
  assert.equal(await table.locator('tbody tr').count(),5);
  await filter('筛选事项分组','原事项');await totals(groupA,21,true);
  assert.equal(await pagination.getByRole('button',{name:'第 1 页',exact:true}).getAttribute('aria-current'),'page');
  await pagination.getByRole('button',{name:'第 2 页',exact:true}).click();await totals(groupA,21,true);
  assert.equal(await table.locator('tbody tr').count(),1);
  await clear('清除事项分组筛选');await totals(all,25);
  await filter('筛选费用分类','办公用品');await totals(groupA,21,true);
  await filter('筛选财务核算科目','科目 B');await totals(three,3,true);
  await filter('筛选事项分组','已有事项');await totals(zero,0,true);
  await page.getByRole('status').filter({hasText:'没有符合筛选条件的费用'}).waitFor();
  await clear('清除事项分组筛选');await totals(three,3,true);
  await heading.scrollIntoViewIfNeeded();
  await heading.locator('output').first().scrollIntoViewIfNeeded();
  if(artifacts)await page.screenshot({path:artifacts+'/'+mode+'-filtered-'+width+'.png'});
  await clear('清除财务核算科目筛选');await clear('清除费用分类筛选');await totals(all,25);
  await page.getByRole('button',{name:'费用发生日期：按升序排列',exact:true}).click();await totals(all,25);
  assert.deepEqual(await top.locator('strong').allTextContents(),topValues);
  if(editable){
    await page.getByRole('button',{name:'批量操作',exact:true}).click();await totals(all,25);
    await page.getByRole('button',{name:'结束批量操作',exact:true}).click();
    const editor=page.getByRole('dialog',{name:'修改抵扣税额',exact:true});
    await page.getByRole('button',{name:'修改第1条费用的抵扣税额',exact:true}).click();await editor.waitFor();
    await editor.getByRole('spinbutton',{name:'抵扣税额',exact:true}).fill('1.01');
    await editor.getByRole('button',{name:'保存此项',exact:true}).click();
    await editor.getByText('抵扣税额不能超过报销金额。',{exact:true}).waitFor();
    assert.equal(writes.length,0);
    await editor.getByRole('spinbutton',{name:'抵扣税额',exact:true}).fill('0.11');
    await totals([26,25.44,24.51,1.49],25);
    await editor.getByRole('button',{name:'不保存',exact:true}).click();await editor.waitFor({state:'hidden'});await totals(all,25);
    await page.getByRole('button',{name:'修改第1条费用的抵扣税额',exact:true}).click();
    await editor.getByRole('spinbutton',{name:'抵扣税额',exact:true}).fill('0.11');
    await editor.getByRole('button',{name:'保存此项',exact:true}).click();await editor.waitFor({state:'hidden'});
    await totals([26,25.44,24.51,1.49],25);assert.equal(writes.length,1);assert.ok((await top.locator('strong').allTextContents()).includes('¥24.51'));
  }else assert.equal(writes.length,0);
  assert.deepEqual(errors,[]);
  results.push({width,mode,allPages:true,filters:['matterGroup','category','accountingSubject','combined','empty','cleared'],
    belowHeaderLabels:true,bulkColumns:editable,editingAndSave:editable,noOverflow:true,productionWrites:false});
  if(artifacts)await writeFile(artifacts+'/results.json',JSON.stringify(results,null,2));
  await context.close();
}
console.log(JSON.stringify(results));
}catch(e){
  if(artifacts&&lastPage&&!lastPage.isClosed()){await lastPage.screenshot({path:artifacts+'/failure.png'});await writeFile(artifacts+'/failure.html',await lastPage.content());}
  throw e;
}finally{await browser.close();}
