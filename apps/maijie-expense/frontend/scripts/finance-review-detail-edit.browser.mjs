import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {browser,open} from './finance-review-groups.browser.mjs';
const artifacts=process.env.EXPENSE_TEST_ARTIFACT_DIR;
if(artifacts)await mkdir(artifacts,{recursive:true});
let lastPage,seedRows;const results=[];
const summary=page=>page.getByRole('table',{name:'财务复审费用类型汇总',exact:true});
const detail=page=>page.getByRole('dialog',{name:'费用详情 · 高铁票',exact:true});
const info=page=>detail(page).getByRole('region',{name:'第1条费用信息',exact:true});
const field=(page,label)=>page.getByRole('dialog',{name:`修改${label}`,exact:true});
const amendment=async({body,item})=>{
  const key=body.editField==='matterGroup'?'matterGroupId':body.editField;
  assert.ok(['remark','description','date','matterGroupId','accountingSubject'].includes(key));
  assert.deepEqual(Object.keys(body.items[0]),[key]);item[key]=body.items[0][key];item.review={reviewed:false,version:0};
};
const options={amend:amendment,categoryConfig:{expenseAccountingSubjects:[],expenseAccountingSubjectDefaults:{}}};
async function openDetails(page){await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();await detail(page).waitFor();}
async function openSelected(page,label){await info(page).getByRole('button',{name:`修改第1条费用的${label}`,exact:true}).click();await field(page,label).waitFor();return field(page,label);}
async function save(dialog){await dialog.getByRole('button',{name:'保存此项',exact:true}).click();await dialog.waitFor({state:'hidden'});}
try{
 for(const width of [1440,1024]){
  const env=await open(width,'finance-review','finance',true,'standard',options);const {page}=env;lastPage=page;
  const original=structuredClone(env.stored.items);seedRows ||= original;
  const headings=await summary(page).getByRole('columnheader').allTextContents();
  assert.ok(headings.indexOf('备注')===headings.indexOf('附件')+1);
  assert.match(headings[headings.indexOf('备注')+1],/已阅/);
  await openDetails(page);
  assert.equal(await info(page).getByRole('button',{name:'修改第1条费用的工程项目',exact:true}).count(),0);
  for(const label of ['费用说明','消费时间','事项分组','财务核算科目','费用归属','费用承担人','备注']){
    const dialog=await openSelected(page,label);
    await dialog.getByRole('button',{name:'取消',exact:true}).click();await dialog.waitFor({state:'hidden'});
  }
  let dialog=await openSelected(page,'费用说明');await dialog.getByRole('textbox',{name:'费用说明',exact:true}).fill('详情中的独立说明');await save(dialog);
  dialog=await openSelected(page,'消费时间');await dialog.getByLabel('费用发生日期',{exact:true}).fill('2026-11-02');await save(dialog);
  dialog=await openSelected(page,'备注');await dialog.getByRole('textbox',{name:'备注',exact:true}).fill('复审备注\n独立于费用说明');
  await dialog.press('Escape');const confirm=page.getByRole('alertdialog',{name:'是否放弃修改',exact:true});
  await confirm.getByRole('button',{name:'继续编辑',exact:true}).click();
  assert.equal(await dialog.getByRole('textbox',{name:'备注',exact:true}).inputValue(),'复审备注\n独立于费用说明');
  env.failNext();await dialog.getByRole('button',{name:'保存此项',exact:true}).click();await dialog.getByRole('alert').waitFor();
  assert.equal(await dialog.getByRole('textbox').inputValue(),'复审备注\n独立于费用说明');await save(dialog);
  await info(page).getByRole('button',{name:'修改第1条费用的备注',exact:true}).getByText('复审备注',{exact:false}).waitFor();
  assert.equal(env.stored.items[0].description,'详情中的独立说明');assert.equal(env.stored.items[0].remark,'复审备注\n独立于费用说明');
  assert.equal(env.stored.items[0].amount,original[0].amount);assert.equal(env.stored.items[0].invoiceAmount,original[0].invoiceAmount);
  assert.deepEqual(env.stored.items[1],original[1]);
  if(artifacts)await page.screenshot({path:`${artifacts}/detail-${width}.png`});
  await detail(page).getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
  await summary(page).getByRole('button',{name:/修改高铁票的备注：复审备注/}).click();
  const list=page.getByRole('dialog',{name:'高铁票 · 备注',exact:true});
  assert.equal(await list.locator('tbody tr').count(),20);
  await list.getByRole('navigation',{name:'汇总字段明细分页',exact:true}).getByRole('button',{name:'下一页',exact:true}).click();
  await list.getByRole('button',{name:'修改第22条费用的备注',exact:true}).click();dialog=field(page,'备注');
  await dialog.getByRole('textbox').fill('只改第22笔');await save(dialog);assert.equal(env.stored.items[21].remark,'只改第22笔');
  assert.equal(env.stored.items[0].remark,'复审备注\n独立于费用说明');
  await list.getByRole('button',{name:'关闭汇总字段编辑',exact:true}).click();
  await openDetails(page);dialog=await openSelected(page,'备注');await dialog.getByRole('textbox').fill('');await save(dialog);
  assert.equal(env.stored.items[0].remark,'');assert.equal(env.stored.items[21].remark,'只改第22笔');
  await page.reload();await page.getByRole('button',{name:'打开RECHECK-TEST审批详情',exact:true}).click();
  await summary(page).getByText('只改第22笔',{exact:true}).waitFor();
  assert.deepEqual(env.errors,[]);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await summary(page).getByRole('columnheader',{name:'备注',exact:true}).scrollIntoViewIfNeeded();
  if(artifacts)await page.screenshot({path:`${artifacts}/summary-${width}.png`});
  results.push({width,selectedEdits:true,remarkIndependent:true,clearAndReload:true,paginationIdentity:true,dirtyAndFailureProtection:true});await env.context.close();
 }
 {
  const items=structuredClone(seedRows);Object.assign(items[0],{expenseAttribution:'project',projectId:'p1',projectName:'隔离工程项目',projectBearers:[{id:'reviewer',name:'隔离复审员'}]});
  const env=await open(1440,'finance-review','finance',true,'standard',{...options,claim:{items}});const {page}=env;lastPage=page;
  await openDetails(page);assert.equal(await info(page).getByRole('button',{name:'修改第1条费用的费用承担人',exact:true}).count(),0);
  let dialog=await openSelected(page,'工程项目');await dialog.getByRole('button',{name:'取消',exact:true}).click();
  await detail(page).getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
  await page.getByRole('button',{name:'查看住宿费用详情',exact:true}).click();
  const lodging=page.getByRole('dialog',{name:'费用详情 · 住宿',exact:true});
  const invoice=lodging.getByRole('table',{name:'住宿发票明细',exact:true});
  await invoice.getByRole('button',{name:'修改第25条费用的备注',exact:true}).click();dialog=field(page,'备注');
  await dialog.getByRole('textbox').fill('无发票也可备注');await save(dialog);
  assert.equal(env.stored.items[24].remark,'无发票也可备注');assert.equal(env.stored.items[24].amount,20);
  assert.equal(env.stored.items[0].remark,undefined);assert.deepEqual(env.errors,[]);
  results.push({projectEditingRules:true,invoiceTableRemark:true,noInvoiceRemark:true});await env.context.close();
 }
 // Old production APIs must not accept a falsely successful remark save.
 {
  const env=await open(1440,'finance-review','finance',true,'standard',{...options,claim:{expenseItemRemarkVersion:0}});lastPage=env.page;
  await openDetails(env.page);const dialog=await openSelected(env.page,'备注');await dialog.getByRole('textbox').fill('保留待发布备注');
  await dialog.getByText('备注需发布配套后端后保存，当前修改已保留。',{exact:true}).waitFor();
  assert.equal(await dialog.getByRole('button',{name:'保存此项',exact:true}).isDisabled(),true);
  assert.equal(env.writes.length,0);assert.equal(await dialog.getByRole('textbox').inputValue(),'保留待发布备注');
  results.push({legacyBackendGuard:true});assert.deepEqual(env.errors,[]);await env.context.close();
 }
 for(const config of [{width:1440,editable:false},{width:390,editable:true}]){
  const env=await open(config.width,'finance-review','finance',config.editable,'standard',options);lastPage=env.page;
  if(config.width===1440){await openDetails(env.page);assert.equal(await info(env.page).getByRole('button',{name:/^修改第/}).count(),0);}
  else assert.equal(await summary(env.page).count(),0);
  assert.equal(env.writes.length,0);assert.deepEqual(env.errors,[]);results.push({...config,permissionsAndMobile:true});await env.context.close();
 }
 console.log(JSON.stringify(results,null,2));if(artifacts)await writeFile(`${artifacts}/results.json`,JSON.stringify(results,null,2));
}catch(error){if(artifacts&&lastPage&&!lastPage.isClosed()){await lastPage.screenshot({path:`${artifacts}/failure.png`});await writeFile(`${artifacts}/failure.html`,await lastPage.content());}throw error;}finally{await browser.close();}
