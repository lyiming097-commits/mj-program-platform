import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { browser, open } from './finance-review-groups.browser.mjs';

const artifacts=process.env.EXPENSE_TEST_ARTIFACT_DIR;
if(artifacts)await mkdir(artifacts,{recursive:true});
const results=[];let lastPage;
const classificationOnly=process.env.EXPENSE_TEST_SCENARIO==='classification';
const summary=page=>page.getByRole('table',{name:'财务复审费用类型汇总',exact:true});
const chooser=(page,label)=>page.getByRole('dialog',{name:`高铁票 · ${label}`,exact:true});
async function openField(page,label){await summary(page).getByRole('button',{name:`修改高铁票的${label}`,exact:true}).click();await chooser(page,label).waitFor();return chooser(page,label);}
async function closeField(page,label){const dialog=chooser(page,label);await dialog.getByRole('button',{name:'关闭汇总字段编辑',exact:true}).click();await dialog.waitFor({state:'hidden'});}
async function focused(page,locator){await page.waitForFunction(el=>document.activeElement===el,await locator.elementHandle());}
async function amend({body,item}){
  const keys={amount:'amount',date:'date',category:'category',accountingSubject:'accountingSubject',tax:'deductibleTax',originalInvoiceAmount:'invoiceAmount'};
  const key=keys[body.editField];assert.ok(key,`Unexpected edit field ${body.editField}`);
  assert.deepEqual(Object.keys(body.items[0]),[key]);
  if(body.editField==='tax')item.approvalAmounts={...item.approvalAmounts,deductibleTax:Number(body.items[0][key])};
  else item[key]=body.items[0][key];
  item.review={reviewed:false,version:0};
}
try {
  for(const width of classificationOnly ? [] : [1440,1024]){
    const env=await open(width,'finance-review','finance',true,'standard',{amend,categoryConfig:{expenseAccountingSubjects:[],expenseAccountingSubjectDefaults:{}}});
    const {page}=env;lastPage=page;
    const baseline=structuredClone(env.stored.items);
    // Summary entry, pagination and real original item identity after matter-group ordering.
    let dialog=await openField(page,'报销金额');
    assert.equal(await dialog.locator('tbody tr').count(),20);
    await dialog.getByRole('navigation',{name:'汇总字段明细分页',exact:true}).getByRole('button',{name:'下一页',exact:true}).click();
    await dialog.getByRole('button',{name:'修改第22条费用的报销金额',exact:true}).click();
    let field=page.getByRole('dialog',{name:'修改报销金额',exact:true});
    await field.getByRole('spinbutton',{name:'报销金额',exact:true}).fill('81');
    env.failNext();await field.getByRole('button',{name:'保存此项',exact:true}).click();await field.getByText(/隔离保存失败/).waitFor();
    assert.equal(await field.getByRole('spinbutton').inputValue(),'81');
    const release=env.holdNextWrite();await field.getByRole('button',{name:'保存此项',exact:true}).click();
    assert.equal(await field.getByRole('button',{name:'保存中…',exact:true}).isDisabled(),true);
    await field.press('Escape');assert.equal(await field.isVisible(),true);release();await field.waitFor({state:'hidden'});
    assert.equal(env.stored.items[21].amount,81);assert.equal(env.stored.items[0].amount,100);
    assert.match(await dialog.locator('header').innerText(),/¥2,381.00/);
    await closeField(page,'报销金额');
    await focused(page,summary(page).getByRole('button',{name:'修改高铁票的报销金额',exact:true}));
    // Net stays derived; underlying amount and deductible tax are independently editable.
    dialog=await openField(page,'不含税价');await dialog.getByText('不含税价＝报销金额－抵扣税额，修改对应金额后自动计算。',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('button',{name:/修改第\d+条费用的不含税价/}).count(),0);
    await dialog.getByRole('button',{name:'修改第1条费用的抵扣税额',exact:true}).click();
    field=page.getByRole('dialog',{name:'修改抵扣税额',exact:true});await field.getByRole('spinbutton').fill('7');
    await field.getByRole('button',{name:'保存此项',exact:true}).click();await field.waitFor({state:'hidden'});
    const row=dialog.getByRole('row',{name:'第1条费用',exact:true});assert.match(await row.innerText(),/¥100.00[\s\S]*¥93.00[\s\S]*¥7.00/);
    assert.equal(env.stored.items[0].amountWithoutTax,100);assert.equal(env.stored.items[0].invoiceAmount,110);
    if(artifacts)await page.screenshot({path:`${artifacts}/net-${width}.png`});
    await closeField(page,'不含税价');
    // The detail header uses the same group editor, nested focus and Escape return.
    await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
    const detail=page.getByRole('dialog',{name:'费用详情 · 高铁票',exact:true});await detail.waitFor();
    const headerAmount=detail.getByRole('button',{name:'修改高铁票的发票金额合计',exact:true});await headerAmount.click();
    dialog=chooser(page,'发票金额');await dialog.getByRole('button',{name:'修改第1条费用的发票金额',exact:true}).click();
    field=page.getByRole('dialog',{name:'修改发票金额',exact:true});await field.getByRole('spinbutton').fill('120');
    await field.getByRole('button',{name:'保存此项',exact:true}).click();await field.waitFor({state:'hidden'});
    await closeField(page,'发票金额');await focused(page,headerAmount);
    assert.equal(env.stored.items[0].invoiceAmount,120);assert.equal(env.stored.items[0].amount,100);
    for(const label of ['费用类型','消费时间','报销金额合计','不含税价合计','抵扣税额合计']){
      await detail.getByRole('button',{name:`修改高铁票的${label}`,exact:true}).click();
      const title=label.replace('合计','');await chooser(page,title).waitFor();await closeField(page,title);
    }
    if(artifacts)await page.screenshot({path:`${artifacts}/detail-${width}.png`});
    await detail.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
    // Date is scoped; dirty Escape retains the draft until explicitly discarded.
    dialog=await openField(page,'消费时间');await dialog.getByRole('button',{name:'修改第1条费用的消费时间',exact:true}).click();
    field=page.getByRole('dialog',{name:'修改消费时间',exact:true});
    await field.getByLabel('费用发生日期',{exact:true}).fill('2026-10-30');await field.press('Escape');
    const discard=page.getByRole('alertdialog',{name:'是否放弃修改',exact:true});await discard.getByRole('button',{name:'继续编辑',exact:true}).click();
    assert.equal(await field.getByLabel('费用发生日期',{exact:true}).inputValue(),'2026-10-30');
    await field.getByRole('button',{name:'保存此项',exact:true}).click();await field.waitFor({state:'hidden'});await closeField(page,'消费时间');
    assert.match(await summary(page).getByRole('button',{name:'修改高铁票的消费时间',exact:true}).innerText(),/2026-10-30/);
    // Summary file cells only preview; editing remains in the existing single-item detail.
    for(const label of ['电子发票','附件']) assert.equal(await summary(page).getByRole('button',{name:`修改高铁票的${label}`,exact:true}).count(),0);
    await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
    await detail.getByRole('button',{name:'查看第1条费用详情',exact:true}).click();
    const single=page.getByRole('dialog',{name:'费用明细详情',exact:true});await single.waitFor();
    await single.getByRole('button',{name:'关闭费用明细详情',exact:true}).click();await single.waitFor({state:'hidden'});
    await detail.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
    // Review progress opens the real controls; problem drafts disable conflicting reviewed marks.
    await summary(page).getByRole('button',{name:'高铁票已阅0/24',exact:true}).click();dialog=chooser(page,'已阅');
    await dialog.getByRole('button',{name:'标记第1条费用已阅',exact:true}).click();await dialog.getByRole('button',{name:'取消第1条费用已阅',exact:true}).waitFor();
    await dialog.getByRole('button',{name:'标记第3条费用的问题',exact:true}).click();
    const problem=page.getByRole('dialog',{name:'标记费用问题',exact:true});await problem.getByRole('textbox',{name:'问题说明',exact:true}).fill('请核对票面金额');
    await problem.getByRole('button',{name:'保存问题',exact:true}).click();await problem.waitFor({state:'hidden'});
    assert.equal(await dialog.getByRole('button',{name:'标记第3条费用已阅',exact:true}).isDisabled(),true);await closeField(page,'已阅');
    assert.equal(env.stored.items[1].amount,baseline[1].amount);
    assert.deepEqual(env.errors,[]);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    results.push({width,summaryEdits:true,detailEdits:true,paginationIdentity:true,retryAndBusy:true,netFormula:true,dateScope:true,files:true,reviewAndProblem:true,focusAndDirtyProtection:true});
    await env.context.close();
  }
  {
    const env=await open(1440,'finance-review','finance',true,'standard',{amend,categoryConfig:{expenseAccountingSubjects:[],expenseAccountingSubjectDefaults:{}}});
    const {page}=env;lastPage=page;
    // Editing the filter's own field must keep the captured invoice identities available.
    await page.getByRole('combobox',{name:'筛选财务核算科目',exact:true}).click();
    await page.getByRole('option',{name:'差旅费-跨区交通费',exact:true}).click();
    await summary(page).getByRole('button',{name:'修改高铁票的财务核算科目：差旅费-跨区交通费',exact:true}).click();
    let dialog=chooser(page,'财务核算科目');await dialog.getByRole('button',{name:'修改第1条费用的财务核算科目',exact:true}).click();
    let field=page.getByRole('dialog',{name:'修改财务核算科目',exact:true});
    await field.getByRole('button',{name:'财务核算科目',exact:true}).click();
    await page.getByRole('dialog',{name:'财务核算科目选择',exact:true}).getByRole('button',{name:'清除所选科目',exact:true}).click();await field.getByRole('button',{name:'保存此项',exact:true}).click();await field.waitFor({state:'hidden'});
    assert.equal(env.stored.items[0].category,'高铁票');assert.equal(env.stored.items[0].accountingSubject,'');
    await dialog.getByRole('button',{name:'修改第1条费用的财务核算科目',exact:true}).waitFor();
    assert.equal(await dialog.locator('tbody tr').count(),20);await closeField(page,'财务核算科目');
    await summary(page).getByRole('row',{name:'高铁票汇总，23笔费用',exact:true}).waitFor();
    await page.getByRole('button',{name:'清除财务核算科目筛选',exact:true}).click();
    // Category change regrouping cannot redirect subsequent edits to another invoice.
    dialog=await openField(page,'费用类型');await dialog.getByRole('button',{name:'修改第1条费用的费用类型',exact:true}).click();
    field=page.getByRole('dialog',{name:'修改费用类型',exact:true});await field.getByRole('button',{name:'费用类型',exact:true}).click();
    await page.getByRole('option',{name:'住宿',exact:true}).click();await field.getByRole('button',{name:'保存此项',exact:true}).click();await field.waitFor({state:'hidden'});
    assert.equal(env.stored.items[0].category,'住宿');assert.equal(env.stored.items[2].category,'高铁票');
    assert.match(await dialog.getByRole('row',{name:'第1条费用',exact:true}).innerText(),/住宿/);
    assert.equal(await dialog.locator('tbody tr').count(),20);await closeField(page,'费用类型');
    await summary(page).getByRole('row',{name:'高铁票汇总，23笔费用',exact:true}).waitFor();
    await summary(page).getByRole('row',{name:'住宿汇总，2笔费用',exact:true}).waitFor();
    assert.deepEqual(env.errors,[]);results.push({subjectIndependent:true,filteredOutEntryRetained:true,categoryRegroup:true});await env.context.close();
  }
  // Read-only and phone layouts never gain amendment entry points.
  for(const config of classificationOnly ? [] : [{width:1440,editable:false},{width:390,editable:true}]){
    const env=await open(config.width,'finance-review','finance',config.editable);lastPage=env.page;
    assert.equal(await env.page.getByRole('button',{name:/^修改高铁票的/}).count(),0);
    assert.deepEqual(env.errors,[]);results.push({...config,permissionsAndMobile:true});await env.context.close();
  }
  if(artifacts)await writeFile(`${artifacts}/results.json`,JSON.stringify(results,null,2));
  console.log(JSON.stringify(results,null,2));
}catch(error){
  if(artifacts&&lastPage&&!lastPage.isClosed()){
    await lastPage.screenshot({path:`${artifacts}/failure.png`});await writeFile(`${artifacts}/failure.html`,await lastPage.content());
  }
  throw error;
}finally{await browser.close();}
