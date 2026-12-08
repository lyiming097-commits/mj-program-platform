import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { browser, open } from './finance-review-groups.browser.mjs';

const artifacts=process.env.EXPENSE_TEST_ARTIFACT_DIR;
if(artifacts)await mkdir(artifacts,{recursive:true});
const labels={department:'部门负责人审批',finance:'财务初审','finance-review':'财务复审',payment:'付款确认',end:'完成'};
const workflow=[{id:'apply',name:'报销申请',type:'start'},
  ...Object.entries(labels).map(([id,name])=>({id,name,type:id==='end'?'end':'approval'}))];
function viewClaim(node,status,admin=true){
  const index=workflow.findIndex(row=>row.id===node);
  return {currentNode:labels[node],canManageWorkflow:admin,workflowSnapshot:workflow,workflowIndex:index,
    timeline:workflow.map((row,i)=>({id:row.id,type:row.type,label:row.name,owner:'隔离验证人员',
      state:['paid','completed'].includes(status)||i<index?'done':i===index?'current':'waiting'}))};
}
async function fixture(width=1440,node='finance',status='finance',admin=true,session={}){
  return open(width,node,status,!['paid','completed'].includes(status),'standard',
    {claim:viewClaim(node,status,admin),session});
}
const nodeButton=(page,id,includeHidden=false)=>page.getByRole('button',{name:`查看${labels[id]}审核界面`,exact:true,includeHidden});
const summary=(page,node='finance-review')=>page.getByRole('table',{name:`${labels[node]}费用类型汇总`,exact:true});
const original=page=>page.getByRole('table',{name:'费用与发票明细',exact:true});
const banner=page=>page.getByRole('status',{name:'审核界面查看状态',exact:true});
async function headings(table) {
  return table.locator(':scope > thead > tr > th').evaluateAll(cells => cells.map(cell => {
    const copy=cell.cloneNode(true);
    copy.querySelectorAll('output, [role="combobox"], [aria-label="全部已阅"]').forEach(el=>el.remove());
    return copy.textContent.replace(/\s+/g,'');
  }));
}
async function noSigning(page){
  assert.equal(await page.getByRole('button',{name:/^标记第\d+条费用已阅$|^标记第\d+条费用的问题$/}).count(),0);
  for(const name of ['通过','退回','全部已阅','新增审批人','改派当前处理人'])assert.equal(await page.getByRole('button',{name,exact:true}).count(),0);
  const summary=page.getByRole('table',{name:/费用类型汇总$/});
  if(await summary.count())assert.equal(await page.getByRole('button',{name:'批量操作',exact:true}).count(),0);
}
async function editAmount(env, value){
  const {page}=env;
  const fromSummary=await page.getByRole('table',{name:/费用类型汇总$/}).count()>0;
  if(fromSummary)await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
  await page.getByRole('button',{name:'修改第1条费用的报销金额',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'修改报销金额',exact:true});
  await dialog.getByRole('spinbutton',{name:'报销金额',exact:true}).fill(String(value));
  await dialog.getByRole('button',{name:'保存此项',exact:true}).click();await dialog.waitFor({state:'hidden'});
  assert.equal(env.stored.items[0].amount,value);assert.equal(env.writes.at(-1).body.nodeId,'finance');
  assert.equal(env.stored.currentNodeId,'finance');
  if(fromSummary)await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
}
async function readonly(page){
  assert.equal(await page.getByRole('button',{name:/^修改第\d+条费用的|^修改高铁票的|^标记第\d+条费用已阅$|^标记第\d+条费用的问题$/}).count(),0);
  for(const name of ['通过','退回','批量操作','全部已阅','新增审批人','改派当前处理人'])assert.equal(await page.getByRole('button',{name,exact:true}).count(),0);
}
const results=[];let lastPage;
try{
  for(const width of [1440,1024]){
    const env=await fixture(width),{page}=env;lastPage=page;
    await summary(page,'finance').waitFor();assert.equal(await nodeButton(page,'finance').getAttribute('aria-pressed'),'true');
    assert.equal(await page.getByRole('button',{name:/查看报销申请审核界面|查看完成审核界面/}).count(),0);
    const before=structuredClone(env.stored);
    await nodeButton(page,'department').click();await original(page).waitFor();
    const originalHeadings=await headings(original(page));
    await page.getByRole('combobox',{name:'筛选事项分组',exact:true}).click();await page.getByRole('option',{name:'甲项目',exact:true}).click();
    await page.getByRole('button',{name:'清除事项分组筛选',exact:true}).waitFor();
    await nodeButton(page,'finance-review').focus();await nodeButton(page,'finance-review').press('Enter');
    await summary(page).waitFor();assert.equal(await nodeButton(page,'finance-review').getAttribute('aria-pressed'),'true');
    const reviewHeadings=await headings(summary(page));
    assert.equal(await page.getByRole('combobox',{name:'筛选事项分组',exact:true}).count(),0);
    await summary(page).getByRole('row',{name:'高铁票汇总，24笔费用',exact:true}).waitFor();
    assert.match(await banner(page).innerText(),/财务复审（可编辑）.*实际节点：财务初审/);
    assert.equal(await page.locator('article[data-node-id="finance"][aria-current="step"]').count(),1);
    assert.equal(await page.locator('article[data-node-id="finance-review"][aria-current="step"]').count(),0);
    await noSigning(page);
    if(artifacts)await page.screenshot({path:`${artifacts}/finance-review-view-${width}.png`});
    await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
    await page.getByRole('table',{name:'高铁票发票明细',exact:true}).waitFor();await noSigning(page);
    await editAmount(env,97);
    await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
    await nodeButton(page,'department').click();await original(page).waitFor();await noSigning(page);await editAmount(env,96);
    assert.deepEqual(reviewHeadings,['费用类型','财务核算科目','消费时间','报销金额','不含税价','抵扣税额','发票金额','电子发票','附件','备注','已阅','详情']);
    assert.deepEqual(await headings(original(page)),originalHeadings);
    await page.getByRole('button',{name:'清除事项分组筛选',exact:true}).click();
    assert.match(await banner(page).innerText(),/部门负责人审批（可编辑）/);
    await nodeButton(page,'payment').click();await summary(page,'payment').waitFor();await noSigning(page);await editAmount(env,95);
    assert.deepEqual(await headings(summary(page,'payment')),reviewHeadings);
    assert.match(await banner(page).innerText(),/付款确认（可编辑）/);
    assert.equal(env.writes.length,3);
    for(const key of ['workflowSnapshot','workflowIndex','currentNodeId','status','submissionRound'])assert.deepEqual(env.stored[key],before[key]);
    await page.getByRole('button',{name:'返回当前节点',exact:true}).click();await banner(page).waitFor({state:'hidden'});
    await summary(page,'finance').waitFor();assert.equal(await nodeButton(page,'finance').getAttribute('aria-pressed'),'true');
    const opinion=page.getByRole('textbox',{name:'审批意见',exact:true});await opinion.fill('切换前需要保留的意见');
    await nodeButton(page,'finance').click();assert.equal(await page.getByRole('alertdialog',{name:'是否放弃修改',exact:true}).count(),0);
    assert.equal(await opinion.inputValue(),'切换前需要保留的意见');
    await nodeButton(page,'finance-review').click();
    const confirm=page.getByRole('alertdialog',{name:'是否放弃修改',exact:true});await confirm.waitFor();
    await confirm.getByRole('button',{name:'继续编辑',exact:true}).click();await confirm.waitFor({state:'hidden'});
    assert.equal(await opinion.inputValue(),'切换前需要保留的意见');
    assert.equal(await nodeButton(page,'finance-review').evaluate(el=>el===document.activeElement),true);
    await nodeButton(page,'finance-review').click();await confirm.getByRole('button',{name:'确认放弃',exact:true}).click();await confirm.waitFor({state:'hidden'});
    await summary(page).waitFor();await noSigning(page);
    await page.getByRole('button',{name:'返回当前节点',exact:true}).click();assert.equal(await opinion.inputValue(),'');
    await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
    const invoices=page.getByRole('table',{name:'高铁票发票明细',exact:true});
    const release=env.holdNextWrite();
    await invoices.getByRole('button',{name:'标记第1条费用已阅',exact:true}).click();
    assert.equal(await nodeButton(page,'finance-review',true).isDisabled(),true);
    release();await invoices.getByRole('button',{name:'取消第1条费用已阅',exact:true}).waitFor();
    assert.equal(await nodeButton(page,'finance-review',true).isEnabled(),true);assert.equal(env.writes.at(-1).body.nodeId,'finance');
    await invoices.getByRole('button',{name:'修改第1条费用的报销金额',exact:true}).click();
    const edit=page.getByRole('dialog',{name:'修改报销金额',exact:true});await edit.getByRole('spinbutton',{name:'报销金额',exact:true}).fill('90');
    await edit.getByRole('button',{name:'保存此项',exact:true}).click();await edit.waitFor({state:'hidden'});
    assert.equal(env.writes.at(-1).body.nodeId,'finance');assert.equal(env.stored.currentNodeId,'finance');assert.equal(env.stored.status,'finance');
    assert.equal(env.stored.items[0].amount,90);assert.deepEqual(env.errors,[]);
    await page.getByRole('button',{name:'关闭复审费用详情',exact:true}).click();
    await nodeButton(page,'finance-review').click();await summary(page).waitFor();
    await page.getByRole('button',{name:'关闭详情',exact:true}).click();
    await page.getByRole('button',{name:'打开RECHECK-TEST审批详情',exact:true}).click();await summary(page,'finance').waitFor();
    assert.equal(await banner(page).count(),0);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    results.push({width,adminNodeSwitch:true,reviewSummaryColumns:true,departmentColumnsPreserved:true,actualContextUnchanged:true,otherNodeEditable:true,keyboardAndFocus:true,dirtyCancelAndDiscard:true,busyBlocked:true,currentNodeWrites:true,reopenReset:true});
    await env.context.close();
  }
  for(const [node,status] of [['end','paid'],['finance-review','completed']]){
    const env=await fixture(1440,node,status),{page}=env;lastPage=page;
    await nodeButton(page,'finance-review').click();await summary(page).waitFor();await readonly(page);
    assert.equal(env.writes.length,0);assert.deepEqual(env.errors,[]);results.push({node,status,completedNodePreview:true});await env.context.close();
  }
  for(const config of [{width:1440,node:'finance',admin:false,session:{canUseSystemAdmin:false,canManageApp:false}},
    {width:1440,node:'finance-review',admin:false,session:{canUseSystemAdmin:false,canManageApp:false}},
    {width:1440,node:'finance',admin:false,session:{isProxying:true,actorUserId:'admin-actor',canUseSystemAdmin:false,canManageApp:false}},
    {width:390,node:'finance',admin:true,session:{}}]){
    const env=await fixture(config.width,config.node,'finance',config.admin,config.session),{page}=env;lastPage=page;
    await (config.width===390?original(page):summary(page,config.node)).waitFor();
    assert.equal(await page.getByRole('button',{name:/^查看.*审核界面$/}).count(),0);assert.equal(env.writes.length,0);assert.deepEqual(env.errors,[]);
    results.push({...config,unchanged:true});await env.context.close();
  }
  for(const config of [
    {name:'submitted-applicant',admin:false,canAmend:false,canApprove:false,canWithdraw:true},
    {name:'approved-reviewer',admin:false,canAmend:false,canApprove:false,alreadyHandledByMe:true},
    {name:'admin-without-edit-capability',admin:true,canAmend:false,canApprove:false},
    {name:'legacy-api-without-edit-capability',admin:true,canAmend:undefined,canApprove:true},
    {name:'signed-admin',admin:true,canAmend:true,canApprove:false,alreadyHandledByMe:true},
  ]){
    const env=await open(1440,'finance','finance',true,'standard',{claim:{...viewClaim('finance','finance',config.admin),...config},session:{canUseSystemAdmin:config.admin,canManageApp:config.admin}});
    const {page}=env;lastPage=page;
    if(config.admin){
      await nodeButton(page,'finance-review').click();await summary(page).waitFor();
      await page.getByRole('button',{name:'查看高铁票费用详情',exact:true}).click();
      await page.getByRole('table',{name:'高铁票发票明细',exact:true}).waitFor();
    }else await summary(page,'finance').waitFor();
    if(config.name==='signed-admin'){
      await editAmount(env,89);await noSigning(page);assert.equal(env.writes.length,1);
    }else {await readonly(page);assert.equal(env.writes.length,0);}
    assert.deepEqual(env.errors,[]);results.push({scenario:config.name,passed:true});await env.context.close();
  }
  if(artifacts)await writeFile(`${artifacts}/results.json`,JSON.stringify(results,null,2));console.log(JSON.stringify(results));
}catch(error){
  if(artifacts&&lastPage&&!lastPage.isClosed()){await lastPage.screenshot({path:`${artifacts}/failure.png`});await writeFile(`${artifacts}/failure.html`,await lastPage.content());}
  throw error;
}finally{await browser.close();}
