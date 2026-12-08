import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin=process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22961';
assert.match(origin,/^http:\/\/127\.0\.0\.1:\d+$/);
const artifacts=process.env.EXPENSE_TEST_ARTIFACT_DIR;
if(artifacts) await mkdir(artifacts,{recursive:true});
const session={sessionId:'finance-recheck-isolated',userId:'reviewer',name:'隔离复审员',canUseSystemAdmin:true,canManageApp:true};
const makeClaim=(node='finance-review',status='finance',editable=true)=>({id:'recheck-fixture',recordId:991,revision:1,claimNumber:'RECHECK-TEST',
  company:INVOICE_TITLES[0].name,companyId:String(INVOICE_TITLES[0].id),applicant:session.name,applicantId:session.userId,
  department:'产品部',departmentId:'d1',recipients:[{id:session.userId,name:session.name}],reason:'财务复审合并隔离验证',
  expenseStartDate:'2026-11-01',expenseEndDate:'2026-11-27',date:'2026-11-27',amount:2420,cashSubject:'cash',
  currentNode:({finance:'财务初审','finance-review':'财务复审',payment:'付款确认',department:'部门负责人审批'})[node] || node,currentNodeId:node,submissionRound:1,status,
  canAmend:editable,canApprove:editable,itemReviewSupported:true,itemReviewBatchSupported:true,
  approvalItemEditSupported:true,expenseItemRemarkVersion:1,expenseItemFieldEditVersion:2,expenseOwnershipEditVersion:5,approvalFinanceEditVersion:1,
  expenseCategoryEditVersion:1,expenseCategoryAmountVersion:1,expenseAccountingDepartmentVersion:4,
  comments:[],timeline:[{id:node,type:'approval',label:({finance:'财务初审','finance-review':'财务复审',payment:'付款确认',department:'部门负责人审批'})[node] || node,
    state:'current',owner:session.name}],matterGroups:[{id:'m1',name:'甲项目',color:'blue'},{id:'m2',name:'乙项目',color:'teal'}],
  items:Array.from({length:25},(_,index)=>({id:String(1001+index),stableId:'stable-'+index,category:index===24?'住宿':'高铁票',calculationCategory:'高铁票',
    matterGroupId:index%2?'m2':'m1',description:'第'+(index+1)+'笔说明',date:'2026-11-'+String(index+1).padStart(2,'0'),
    expenseAttribution:'department',accountingDepartment:{departments:[{id:'d1',name:'产品部'}],bearers:[{id:'reviewer',name:session.name,departmentId:'d1',departmentName:'产品部',amount:100}]},
    accountingSubject:'差旅费-跨区交通费',amount:index===24?20:100,invoiceAmount:index===24?999:110,
    amountWithoutTax:index===24?999:100,taxAmount:index===24?999:10,deductibleTax:index===24?99:5,requiresInvoice:index!==24,
    invoiceType:'电子发票（铁路电子客票）',invoiceNo:'263391662790022732'+String(index),invoiceDate:'2026-11-26',buyerName:'票面购买方',
    receiptFiles:index===0?[{id:'file1',name:'隔离发票.png',type:'image/png',url:'/api/maijie-expense/test-image'}]:[],supplementFiles:[],routeFiles:[],
    reviewItemVersion:'v1-'+index,review:{version:0,reviewed:false},
  }))});
export const browser=await chromium.launch({headless:true,ignoreDefaultArgs:['--hide-scrollbars'],args:['--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
const results=[];let lastPage;
export async function open(width,node='finance-review',status='finance',editable=true,scenario='standard',overrides={}){
  let stored={...makeClaim(node,status,editable),...overrides.claim},fail=false,heldWrite=null;
  const identity={...session,...overrides.session};
  if(scenario==='many-categories')stored.items.forEach((item,index)=>{item.category=`隔离分类${index+1}`;});
  if(scenario==='empty')stored.items=[];
  const writes=[],errors=[];
  const context=await browser.newContext({viewport:{width,height:width===390?844:width===1024?768:960},locale:'zh-CN',reducedMotion:'reduce'});
  await context.routeWebSocket('**',socket=>socket.send(JSON.stringify({type:'connected'})));
  await context.addInitScript(session=>sessionStorage.setItem('mj_program_login_session',JSON.stringify(session)),identity);
  await context.route('**/api/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    let data={ok:true,items:[],data:[],total:0,count:0};
    if(path.endsWith('/test-image'))return route.fulfill({contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jF9kAAAAASUVORK5CYII=','base64')});
    if(!['GET','HEAD'].includes(request.method())&&!path.includes('/session')){
      let body;
      if(request.headers()['content-type']?.includes('multipart')){
        const form=await new Response(request.postDataBuffer(),{headers:{'content-type':request.headers()['content-type']}}).formData();body=JSON.parse(form.get('payload'));
      }else body=request.postDataJSON();
      writes.push({path,body});assert.equal(body.nodeId,stored.currentNodeId);assert.equal(body.revision,stored.revision);
      if(heldWrite){const pending=heldWrite;heldWrite=null;await pending;}
      if(fail){fail=false;return route.fulfill({status:409,json:{error:'隔离保存失败，草稿已保留'}});}
      if(path.endsWith('/amend')){
        const item=stored.items.find(row=>path.includes('/items/'+row.id+'/'));assert.equal(body.itemVersion,item.reviewItemVersion);
        if(overrides.amend)await overrides.amend({body,item,stored});
        else {assert.equal(body.editField,'amount');assert.deepEqual(Object.keys(body.items[0]),['amount']);item.amount=Number(body.items[0].amount);}
        item.reviewItemVersion='v'+(stored.revision+1);stored.revision++;data={ok:true,item:stored};
      }else if(path.endsWith('/review-batch')){
        assert.equal(body.reviewed,true);assert.equal(new Set(body.items.map(row=>row.itemId)).size,body.items.length);
        const rows=body.items.map(row=>{
          const item=stored.items.find(item=>String(item.id)===String(row.itemId));assert.ok(item);
          assert.equal(row.itemVersion,item.reviewItemVersion);assert.equal(row.reviewVersion,item.review.version);
          item.review={reviewed:true,version:item.review.version+1,reviewer:session.name,reviewedAt:'2026-11-27T01:00:00Z',nodeName:stored.currentNode};
          return {itemId:item.id,review:item.review};
        });
        data={ok:true,items:rows};
      }else if(path.endsWith('/review')){
        const item=stored.items.find(row=>path.includes('/items/'+row.id+'/'));assert.equal(body.itemVersion,item.reviewItemVersion);
        item.review={reviewed:body.reviewed,version:item.review.version+1,reviewer:session.name,reviewedAt:'2026-11-27T01:00:00Z',nodeName:stored.currentNode};
        data={ok:true,itemId:item.id,review:item.review};
      }else throw new Error('Unexpected write '+path);
    }else if(path.includes('/session'))data={ok:true,...identity};
    else if(path.endsWith('/directory'))data={employees:[{userId:'reviewer',name:session.name,departments:[{deptId:'d1',name:'产品部'}]}],departments:[{deptId:'d1',name:'产品部'}],orgRevision:1,...overrides.directory};
    else if(path.endsWith('/expense-categories'))data={data:EXPENSE_CATEGORY_DEFINITIONS,expenseCategoryCatalogVersion:1,expenseCategorySubjectVersion:1,...overrides.categoryConfig};
    else if(path.endsWith('/invoice-titles'))data={data:INVOICE_TITLES};
    else if(path.endsWith('/claims')||path.endsWith('/approvals'))data={items:[stored],count:1,total:1,pendingCount:1};
    else if(path.endsWith('/claims/991'))data={item:stored};
    return route.fulfill({json:data});
  });
  const page=await context.newPage();lastPage=page;page.setDefaultTimeout(15000);page.on('pageerror',error=>errors.push(error.message));
  const loadErrors=[];page.on('requestfailed',request=>loadErrors.push({url:request.url(),error:request.failure()}));
  page.on('console',message=>{if(message.type()==='error')loadErrors.push({console:message.text()});});
  await page.goto(origin+'/maijie-expense/approvals/');
  try {
    await page.getByRole('button',{name:'打开RECHECK-TEST审批详情',exact:true}).click();
  } catch(error) {
    if(artifacts) {
      await page.screenshot({path:`${artifacts}/open-failure-${width}-${node}.png`});
      await writeFile(`${artifacts}/open-failure-${width}-${node}.html`,await page.content());
      await writeFile(`${artifacts}/open-failure-${width}-${node}.json`,JSON.stringify({width,node,status,errors,loadErrors,url:page.url()},null,2));
    }
    error.message += `\nFixture: ${JSON.stringify({width,node,status,identity,errors,url:page.url(),body:(await page.locator('body').innerText()).slice(0,2000)})}`;
    throw error;
  }
  return {page,context,writes,errors,get stored(){return stored;},failNext(){fail=true;},holdNextWrite(){let release;heldWrite=new Promise(resolve=>{release=resolve;});return release;}};
}
if(import.meta.url===pathToFileURL(process.argv[1]).href)try{
 for(const [width,node,status,label] of [[1440,'finance-review','finance','财务复审'],[1024,'finance-review','finance','财务复审'],[1440,'finance','finance','财务初审'],[1440,'payment','payment','付款确认']]){
  const env=await open(width,node,status),{page}=env;
  const summary=page.getByRole('table',{name:`${label}费用类型汇总`,exact:true});await summary.waitFor();
  assert.equal(await page.getByRole('group',{name:'费用明细批量操作',exact:true}).count(),0);
  assert.equal(await summary.getByRole('checkbox').count(),0);
  assert.equal(await summary.locator(':scope > tbody > tr.expense-review-category-row').count(),2);
  const rail=summary.getByRole('row',{name:'高铁票汇总，24笔费用',exact:true});
  assert.equal(await rail.locator('[data-field="accountingBearers"] li').count(),1);
  assert.match(await rail.locator('[data-field="accountingBearers"]').innerText(),/产品部 · 隔离复审员\s+¥2,400.00/);
  for(const label of ['电子发票','附件'])assert.equal(await summary.getByRole('button',{name:`修改高铁票的${label}`,exact:true}).count(),0);
  if(node==='payment'){
    await page.getByRole('spinbutton',{name:'付款金额 *',exact:true}).waitFor();
    for(const name of ['付款日期 *','付款流水号 *','付款凭证 *'])await page.getByLabel(name,{exact:true}).waitFor();
    await page.getByRole('button',{name:'付款结算方式',exact:true}).waitFor();
  }
  for (const [field, value] of Object.entries({ amount:'¥2,400.00', originalInvoiceAmount:'¥2,640.00', net:'¥2,280.00', tax:'¥120.00' })) {
    assert.equal(await rail.locator(`[data-field="${field}"]`).innerText(), value);
  }
  assert.equal(await page.getByRole('table',{name:'高铁票发票明细',exact:true}).count(),0);
  if(artifacts)await page.screenshot({path:`${artifacts}/summary-${node}-${width}.png`});
  await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
  const invoices=page.getByRole('table',{name:'高铁票发票明细',exact:true});await invoices.waitFor();
  assert.equal(await invoices.getByRole('checkbox').count(),0);
  assert.equal(await invoices.locator('tbody tr').count(),20);
  for(const field of ['发票信息','开票日期','报销金额','发票金额','发票不含税金额','发票税额','抵扣税额','购买方名称','电子发票','附件'])await invoices.getByRole('columnheader',{name:field === '电子发票' ? /电子发票.*必填/ : field,exact:true}).waitFor();
  const first=invoices.getByRole('row',{name:'第1条费用：高铁票',exact:true});
  assert.match(await first.innerText(),/2633916627900227320/);assert.match(await first.innerText(),/¥110.00[\s\S]*¥100.00[\s\S]*¥10.00[\s\S]*¥5.00/);
  if(artifacts)await page.screenshot({path:`${artifacts}/invoices-${node}-${width}.png`});
  const scroll=page.getByRole('region',{name:'高铁票发票明细横向浏览',exact:true});
  await scroll.focus();await scroll.press('ArrowRight');assert.ok(await scroll.evaluate(el=>el.scrollLeft>=120));
  await scroll.evaluate(el=>{el.scrollLeft=0;});
  await first.getByRole('cell').nth(1).evaluate(el => el.scrollIntoView({ block: 'center' }));
  const cell=await first.getByRole('cell').nth(1).boundingBox();
  await page.mouse.move(cell.x+160,cell.y+20);await page.mouse.down();await page.mouse.move(cell.x+40,cell.y+20,{steps:8});await page.mouse.up();
  assert.ok(await scroll.evaluate(el=>el.scrollLeft>=100));
  assert.equal(await first.getAttribute('aria-selected'),'true','Dragging does not change the selected invoice');
  assert.equal(await page.getByRole('dialog',{name:'费用明细详情',exact:true}).count(),0);
  await scroll.evaluate(el=>{el.scrollLeft=0;});
  await page.mouse.move(cell.x+160,cell.y+20);await page.mouse.down();await page.mouse.move(10,cell.y+20,{steps:8});await page.mouse.up();
  await invoices.waitFor();assert.equal(await page.getByRole('dialog',{name:'费用明细详情',exact:true}).count(),0);
  const receipt=first.getByRole('button',{name:'查看第1条费用的电子发票，共1份',exact:true});await receipt.click();
  await page.getByRole('img',{name:'隔离发票.png',exact:true}).waitFor();
  const expand=page.getByRole('button',{name:'打开原件大图预览',exact:true});await expand.click();
  const preview=page.getByRole('dialog',{name:'高铁票 · 电子发票',exact:true});await preview.waitFor();
  await page.waitForFunction(()=>{const img=document.querySelector('[aria-label="高铁票 · 电子发票"] img');return img?.complete&&img.naturalWidth>0;});
  await preview.getByRole('button',{name:'关闭附件预览',exact:true}).click();await preview.waitFor({state:'hidden'});
  assert.equal(await expand.evaluate(el=>document.activeElement===el),true);
  const pager=page.getByRole('navigation',{name:'高铁票发票明细分页',exact:true});await pager.getByRole('button',{name:'下一页',exact:true}).click();
  assert.equal(await invoices.locator('tbody tr').count(),4);
  // Existing matter-group ordering preserves original indices across the category's pages.
  await invoices.getByRole('button',{name:'标记第18条费用已阅',exact:true}).click();
  await invoices.getByRole('button',{name:'取消第18条费用已阅',exact:true}).waitFor();
  assert.match(env.writes.at(-1).path,/items\/1018\/review$/);
  await invoices.getByRole('button',{name:'标记第22条费用的问题',exact:true}).click();
  const problem=page.getByRole('dialog',{name:'标记费用问题',exact:true});await problem.getByRole('textbox',{name:'问题说明',exact:true}).fill('复审核对问题');
  await problem.getByRole('button',{name:'保存问题',exact:true}).click();await problem.waitFor({state:'hidden'});
  assert.ok(await invoices.getByRole('button',{name:'标记第22条费用已阅',exact:true}).isDisabled());
  await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
  await rail.getByLabel('高铁票已阅1/24',{exact:true}).waitFor();await rail.getByText('1 笔有问题',{exact:true}).waitFor();
  await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
  await invoices.getByText('问题：复审核对问题',{exact:true}).waitFor();
  await pager.getByRole('button',{name:'上一页',exact:true}).click();
  await invoices.getByRole('button',{name:'查看第1条费用详情',exact:true}).click();
  const detail=page.getByRole('dialog',{name:'费用明细详情',exact:true});await detail.waitFor();
  await detail.getByRole('button',{name:'关闭费用明细详情',exact:true}).click();await detail.waitFor({state:'hidden'});
  await invoices.getByRole('button',{name:'修改第1条费用的报销金额',exact:true}).click();
  const edit=page.getByRole('dialog',{name:'修改报销金额',exact:true});await edit.getByRole('spinbutton',{name:'报销金额',exact:true}).fill('90');
  env.failNext();await edit.getByRole('button',{name:'保存此项',exact:true}).click();await edit.getByText(/隔离保存失败/).waitFor();
  assert.equal(await edit.getByRole('spinbutton',{name:'报销金额',exact:true}).inputValue(),'90');
  await edit.getByRole('button',{name:'保存此项',exact:true}).click();await edit.waitFor({state:'hidden'});
  assert.equal(env.stored.items[0].amount,90);assert.equal(env.stored.items[20].amount,100);
  await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
  assert.match(await rail.innerText(),/¥2,390.00/);
  assert.match(await rail.locator('[data-field="accountingBearers"]').innerText(),/¥2,390.00/);
  await page.getByRole('button',{name:'查看住宿费用详情',exact:true}).click();
  const lodging=page.getByRole('table',{name:'住宿发票明细',exact:true});await lodging.getByText('无需发票',{exact:true}).waitFor();
  assert.doesNotMatch(await lodging.innerText(),/¥999/);
  await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
  assert.equal(await page.getByRole('combobox',{name:'筛选事项分组',exact:true}).count(),0);
  const filter=page.getByRole('combobox',{name:'筛选费用分类',exact:true});await filter.click();await page.getByRole('option',{name:'住宿',exact:true}).click();
  await summary.getByRole('row',{name:'住宿汇总，1笔费用',exact:true}).waitFor();
  assert.equal(await summary.locator(':scope > tbody > tr.expense-review-category-row').count(),1);
  await page.getByRole('button',{name:'清除费用分类筛选',exact:true}).click();
  await summary.getByRole('row',{name:'高铁票汇总，24笔费用',exact:true}).waitFor();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));assert.deepEqual(env.errors,[]);
  results.push({width,node,summaryFilePreviewOnly:true,grouping:true,crossPageTotals:true,invoiceFields:true,horizontalDragAndKeyboard:true,receiptPreviewAndFocus:true,reviewOriginalId:true,problemOriginalIndex:true,amountEditFailureRetry:true,noBulkEditControls:true,filters:true});
  await env.context.close();
 }
 for(const config of [{width:1440,node:'department',status:'approving'},
  {width:390,node:'finance',status:'finance'}, {width:390,node:'payment',status:'payment'}, {width:390,node:'finance-review',status:'finance'}]){
  const env=await open(config.width,config.node,config.status);
  await env.page.getByRole('table',{name:'费用与发票明细',exact:true}).waitFor();
  assert.equal(await env.page.getByRole('table',{name:/费用类型汇总$/}).count(),0);
  const bulk=env.page.getByRole('button',{name:'批量操作',exact:true});
  if(config.node==='department'){
    await bulk.click();
    await env.page.getByRole('checkbox',{name:'选择本页费用',exact:true}).waitFor();
    await env.page.getByRole('button',{name:'结束批量操作',exact:true}).click();
  }else assert.equal(await bulk.count(),0);
  assert.deepEqual(env.errors,[]);assert.equal(env.writes.length,0);
  results.push({...config,unchanged:true});await env.context.close();
 }
 const readonly=await open(1440,'finance-review','finance',false);
 await readonly.page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
 const table=readonly.page.getByRole('table',{name:'高铁票发票明细',exact:true});
 assert.equal(await table.getByRole('button',{name:/修改.*金额|标记.*已阅|标记.*问题/}).count(),0);assert.equal(readonly.writes.length,0);assert.deepEqual(readonly.errors,[]);
 results.push({readonly:true});await readonly.context.close();
 const many=await open(1024,'finance-review','finance',true,'many-categories');
 const summary=many.page.getByRole('table',{name:'财务复审费用类型汇总',exact:true});
 await summary.waitFor();assert.equal(await summary.locator(':scope > tbody > tr.expense-review-category-row').count(),20);
 const categories=many.page.getByRole('navigation',{name:'费用类型分页',exact:true});
 await categories.getByRole('button',{name:'下一页',exact:true}).click();assert.equal(await summary.locator(':scope > tbody > tr.expense-review-category-row').count(),5);
 await many.page.getByRole('combobox',{name:'筛选费用分类',exact:true}).click();await many.page.getByRole('option',{name:'隔离分类1',exact:true}).click();
 assert.equal(await summary.locator(':scope > tbody > tr.expense-review-category-row').count(),1);
 assert.equal(await categories.getByRole('button',{name:'下一页',exact:true}).isDisabled(),true);
 assert.deepEqual(many.errors,[]);assert.equal(many.writes.length,0);results.push({categoryPagination:true,filterResetsPage:true});await many.context.close();
 const empty=await open(1440,'finance-review','finance',true,'empty');
 await empty.page.getByRole('status').filter({hasText:'没有符合筛选条件的费用'}).waitFor();
 assert.deepEqual(empty.errors,[]);results.push({empty:true});await empty.context.close();
 const mixedItems=makeClaim().items;
 mixedItems[0].accountingSubject='办公费-办公用品';mixedItems[2].accountingSubject='业务招待费-招待餐费';mixedItems[3].accountingSubject='';
 mixedItems[0].review={reviewed:true,version:1};mixedItems[24].review={reviewed:true,version:1};
 const mixed=await open(1440,'finance-review','finance',true,'standard',{claim:{items:mixedItems}}),page=mixed.page;
 const mixedTable=page.getByRole('table',{name:'财务复审费用类型汇总',exact:true});await mixedTable.waitFor();
 const mixedRail=mixedTable.getByRole('row',{name:'高铁票汇总，24笔费用',exact:true});
 const subjects=mixedRail.locator('[data-field="accountingSubject"]');
 await subjects.getByRole('button',{name:'展开高铁票的全部财务核算科目',exact:true}).click();
 for(const name of ['办公费-办公用品','业务招待费-招待餐费','差旅费-跨区交通费','未填写'])assert.equal(await subjects.getByText(name,{exact:true}).count(),1);
 assert.equal(await mixedRail.locator('[data-field="review"]').innerText(),'部分已阅\n1/24');
 assert.equal(await mixedTable.getByRole('row',{name:'住宿汇总，1笔费用',exact:true}).locator('[data-field="review"]').innerText(),'已阅\n1/1');
 await mixedTable.getByRole('combobox',{name:'筛选财务核算科目',exact:true}).click();
 await page.getByRole('option',{name:'差旅费-跨区交通费',exact:true}).click();
 await mixedTable.getByRole('row',{name:'高铁票汇总，21笔费用',exact:true}).waitFor();
 await page.getByRole('button',{name:'清除财务核算科目筛选',exact:true}).click();await mixedRail.waitFor();
 const all=mixedTable.locator('th[data-field="review"]').getByRole('button',{name:'全部已阅',exact:true});
 mixed.failNext();await all.click();await page.getByRole('alert',{name:'全部已阅结果',exact:true}).waitFor();
 assert.equal(await mixedRail.locator('[data-field="review"]').innerText(),'部分已阅\n1/24');
 await all.click();await mixedRail.getByLabel('高铁票已阅24/24',{exact:true}).waitFor();
 assert.equal(await mixedRail.locator('[data-field="review"]').innerText(),'已阅\n24/24');assert.ok(await all.isDisabled());
 assert.equal(mixed.writes.length,2);assert.equal(mixed.writes[0].body.operationKey,mixed.writes[1].body.operationKey);
 assert.equal(mixed.writes[1].body.items.length,23);assert.ok(mixed.writes[1].body.items.every(row=>!['1001','1025'].includes(row.itemId)));
 assert.deepEqual(mixed.errors,[]);results.push({subjectDeduplication:true,missingSubject:true,subjectFilter:true,reviewColumnProgress:true,headerReviewAll:true,reviewFailureRetry:true});await mixed.context.close();
 if(artifacts)await writeFile(`${artifacts}/results.json`,JSON.stringify(results,null,2));console.log(JSON.stringify(results));
}catch(error){if(artifacts&&lastPage&&!lastPage.isClosed()){await lastPage.screenshot({path:`${artifacts}/failure.png`});await writeFile(`${artifacts}/failure.html`,await lastPage.content());}throw error;
}finally{await browser.close();}
