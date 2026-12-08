import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
import {installPlatformApiMocks,TEST_PLATFORM_SESSION} from './browser-test-helpers.mjs';
import {installProductionOrderMocks,smokeData} from './production-order-smoke-mocks.mjs';
const output=process.env.ARTIFACT_DIR || '/usr/local/mj_program_platform/.codex-artifacts/commerce-procurement-v1-20261130-084041/browser';
const baseUrl=process.env.BROWSER_BASE_URL || 'http://127.0.0.1:22004/production-order-new/';
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[],writes=[];
page.setDefaultTimeout(10000);
page.on('pageerror',e=>{if(e.message!=='WebSocket closed without opened.')errors.push(e.message);});
const json=(route,body,status=200)=>route.fulfill({json:body,status});
const record={...structuredClone(smokeData.crmContract),canEdit:true,canEnterOrder:true,orderReviewVerified:true,contractLocked:true,splitLocked:true,updatedAt:'v1',capabilities:{orderStageRestart:true},stageWorkflow:{mode:'independent',stages:{procurement:{label:'采购备料',state:'pending',confirmed:false,canManage:true,canRecord:true,canConfirm:false,canRestart:false,disposition:''}}}};
const bridge={sourceOrderId:record.id,updatedAt:'v1',canPublish:true,preparation:null,defaults:{companySubjectId:'1',companyName:'测试公司',documentDate:'2026-11-30',requesterUserId:'sales'},sourceLines:[{sourceLineId:'line-1',itemCode:'A',itemName:'产品甲',quantity:'20.000001',unit:'台',isCustom:false}],availableAttachments:[],latestRelease:null,receipt:null,intake:null,progress:null,currentReturn:null};
const prefix='/api/production-order-new/crm-parity/contracts';
try{
 await mkdir(output,{recursive:true});
 await page.route(url=>url.pathname.startsWith('/api/'),route=>json(route,{error:'unmocked API'},501));
 await installProductionOrderMocks(page,{includeWorkspace:false});await installPlatformApiMocks(page);
 const session={ok:true,...TEST_PLATFORM_SESSION,userId:'handler',actorUserId:'handler',canManageApp:false,businessRoles:['handler']};
 await page.addInitScript(value=>sessionStorage.setItem('mj_program_login_session',JSON.stringify(value)),session);
 await page.route(/\/api\/auth\/session\/validate/,route=>json(route,session));
 await page.route(/\/api\/production-order-new\/session/,route=>json(route,{...session,ok:true}));
 await page.route('**/api/production-order-new/crm-parity/permissions/current',route=>json(route,{ok:true,canAccessCrm:true,canManageCrm:false,permission:'user'}));
 await page.route(url=>url.pathname===prefix || url.pathname.startsWith(prefix+'/'),async route=>{
  if(route.request().method()==='GET')return json(route,new URL(route.request().url()).pathname===prefix?{items:[record],total:1,totalPages:1}:{item:record});
  const body=route.request().postDataJSON();writes.push(body);
  assert.equal(body.updatedAt,record.updatedAt,'local disposition must use the revision returned after preparation save');
  const stage=record.stageWorkflow.stages.procurement;
  if(body.action==='record_stage_disposition')Object.assign(stage,{state:'current',disposition:body.disposition,canConfirm:true});
  else if(body.action==='confirm_stage')Object.assign(stage,{state:'completed',confirmed:true,canRestart:true,canConfirm:false,canRecord:false});
  else if(body.action==='restart_stage')Object.assign(stage,{state:'current',confirmed:false,restarted:true,canRestart:false,canConfirm:true,canRecord:true});
  else throw Error('unexpected workflow write');
  record.updatedAt='workflow-'+writes.length;bridge.updatedAt=record.updatedAt;return json(route,{item:record});
 });
 await page.route('**/api/production-order-new/sales-orders/*/procurement-*',route=>{
  if(new URL(route.request().url()).pathname.endsWith('returns'))return json(route,{items:[],totalPages:0});
  if(route.request().method()==='GET')return json(route,{item:bridge});
  const body=route.request().postDataJSON();writes.push(body);
  assert.equal(body.expectedUpdatedAt,record.updatedAt,'later preparation save follows local disposition revision');
  bridge.preparation=body.preparation;record.updatedAt=bridge.updatedAt='preparation-'+writes.length;
  record.stageWorkflow.stages.procurement.state='current';return json(route,{item:bridge});
 });
 await page.goto(baseUrl+'#/orders');
 await page.getByRole('row',{name:`打开订单 ${record.name} 详情`,exact:true}).click();
 const drawer=page.getByRole('dialog',{name:record.name,exact:true});
 const stage=drawer.getByRole('tab',{name:'采购备料',exact:true});await stage.click();
 const save=drawer.locator('[data-stage-save]'),complete=drawer.locator('[data-stage-complete]');
 await drawer.getByLabel('采购说明',{exact:true}).fill('和办理情况一起保存');
 await drawer.getByRole('combobox',{name:'办理情况',exact:true}).click();
 await page.getByRole('option',{name:'已办理',exact:true}).click();
 assert.equal(await complete.isDisabled(),true,'unsaved procurement fields block confirmation');
 await save.click();
 await page.waitForFunction(()=>document.querySelector('[data-stage-complete]')?.disabled===false);
 assert.deepEqual(writes.map(row=>row.action || 'preparation'),['preparation','record_stage_disposition']);
 assert.equal(record.stageWorkflow.stages.procurement.confirmed,false);
 await drawer.getByLabel('采购说明',{exact:true}).fill('办理后继续修改采购说明');await save.click();
 await page.waitForFunction(()=>document.querySelector('[data-stage-save]')?.disabled===true);
 assert.equal(writes.length,3);
 await complete.click();
 await page.getByRole('alertdialog',{name:'完成确认',exact:true}).locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
 await page.getByRole('alertdialog',{name:'完成确认',exact:true}).waitFor({state:'hidden'});
 assert.equal(record.stageWorkflow.stages.procurement.confirmed,true);
 assert.equal(bridge.progress,null,'local confirmation does not invent procurement completion');
 await drawer.getByRole('button',{name:'重启',exact:true}).click();
 await page.getByRole('alertdialog',{name:'重启阶段',exact:true}).locator('[data-ai-action="sales-order.stage.action.confirm"]').click();
 await page.getByRole('alertdialog',{name:'重启阶段',exact:true}).waitFor({state:'hidden'});
 assert.equal(bridge.preparation.note,'办理后继续修改采购说明');
 assert.equal(record.stageWorkflow.stages.procurement.confirmed,false);
 assert.deepEqual(errors,[]);
 await page.screenshot({path:output+'/order-stage-procurement-1440.png'});
 record.splitLocked=false;
 record.canManageSplit=true;
 record.contractDetails={productLines:[{id:'parent',productName:'产品甲',quantity:20,unit:'台'}]};
 record.stageWorkflow.stages.split={state:'current',canConfirm:false,canRestart:false};
 bridge.features={automaticProcurementRelease:true};
 bridge.automaticRelease={state:'not_confirmed',issues:[],canRetry:false};
 let dateIssues=[{sourceLineId:'line-1',lineNumber:1,itemName:'产品甲',itemCode:'A',message:'请补充要求交期'}];
 let failDateCheck=false, failReturnConfirmation=false, confirmationCount=0;
 await page.route('**/api/production-order-new/sales-orders/*/procurement-preparation',async route=>{
  if(route.request().method()==='GET')return json(route,{item:bridge});
  const body=route.request().postDataJSON();
  assert.equal(body.preparation.lines[0].requestedDueDate,'2026-12-25');
  bridge.preparation=body.preparation;
  dateIssues=[];
  record.updatedAt=bridge.updatedAt='preparation-complete';
  return json(route,{item:bridge});
 });
 await page.route(url=>url.pathname===`${prefix}/${record.id}`,route=>{
  if(new URL(route.request().url()).searchParams.get('checkSplitProcurementDates')==='1'){
   if(failDateCheck){failDateCheck=false;return json(route,{error:'要求交期暂时读取失败'},503);}
   return json(route,{splitConfirmationIssues:dateIssues,splitProcurementReturn:record.splitProcurementReturn || null});
  }
  if(route.request().method()==='GET')return json(route,{item:record});
  const body=route.request().postDataJSON();
  if(record.splitProcurementReturn){
   if(body.action==='save_split_products'){
    assert.equal(body.updatedAt,'returned-v2');
    assert.equal(body.splitProductLines[0].remark,'已复核部件');
    record.splitProductLines=body.splitProductLines;
    record.updatedAt='returned-v2-edited';
    return json(route,{item:record});
   }
   assert.equal(body.action,'lock_split_products');
   assert.equal(body.updatedAt,'returned-v2-edited');
   assert.deepEqual(body.returnResolution,{returnId:'return-1',expectedReturnVersion:'2',resolutionNote:'已按退回意见核对'});
   if(failReturnConfirmation){
    failReturnConfirmation=false;
    return json(route,{error:'暂时无法完成确认'},503);
   }
   record.splitProcurementReturn.needsConfirmation=false;
  }else{
   assert.equal(body.action,'lock_split_products');
   assert.equal(body.updatedAt,'preparation-complete');
  }
  confirmationCount++;
  record.splitLocked=true;
  record.stageWorkflow.stages.split={state:'completed',confirmed:true,canConfirm:false,canRestart:true};
  return json(route,{item:record});
 });
 await page.reload();
 await page.getByRole('tab',{name:'拆单',exact:true}).click();
 failDateCheck=true;
 await complete.click();
 const confirmDialog=page.getByRole('alertdialog',{name:'完成确认',exact:true});
 const confirmButton=confirmDialog.getByRole('button',{name:'完成确认',exact:true});
 await confirmDialog.getByRole('alert').filter({hasText:'要求交期暂时读取失败'}).waitFor();
 assert.equal(await confirmButton.isDisabled(),true);
 await confirmDialog.getByRole('button',{name:'重试核对'}).click();
 await confirmDialog.getByRole('list',{name:'待补交期的产品'}).getByText('第1行 产品甲：请补充要求交期').waitFor();
 assert.equal(await confirmButton.isDisabled(),true);
 assert.equal(confirmationCount,0);
 await page.screenshot({path:output+'/split-date-required-1440.png'});
 await confirmDialog.getByRole('button',{name:'填写要求交期'}).click();
 const dueDate=drawer.getByLabel('第1行要求交期',{exact:true});
 await dueDate.waitFor();
 await page.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='第1行要求交期');
 assert.equal(await dueDate.getAttribute('aria-invalid'),'true');
 await dueDate.fill('2026-12-25');
 await save.click();
 await page.waitForFunction(()=>document.querySelector('[data-stage-save]')?.disabled===true);
 await drawer.getByRole('tab',{name:'拆单',exact:true}).click();
 await complete.click();
 await confirmButton.click();
 await confirmDialog.waitFor({state:'hidden'});
 assert.equal(confirmationCount,1);

 record.canManageSplit=false;
 record.stageWorkflow.stages.split={state:'current',restarted:true,canConfirm:true,canRestart:false};
 dateIssues=[{sourceLineId:'line-1',lineNumber:1,itemName:'产品甲',message:'请补充要求交期'}];
 await page.reload();
 await complete.click();
 await confirmDialog.getByRole('list',{name:'待补交期的产品'}).waitFor();
 assert.equal(await confirmDialog.getByRole('button',{name:'完成确认',exact:true}).isDisabled(),true);
 await page.keyboard.press('Escape');
 await confirmDialog.waitFor({state:'hidden'});
 assert.equal(confirmationCount,1);
 dateIssues=[];
 record.canManageSplit=true;
 record.updatedAt='returned-v2';
 record.splitProductLines=[{id:'split-1',sourceContractLineId:'parent',productName:'部件甲',quantity:20,perUnitQuantity:1,unit:'台',remark:''}];
 record.splitProcurementReturn={
  returnId:'return-1',returnVersion:'2',needsConfirmation:true,
  reason:'请核对拆单数量',issues:[{itemName:'产品甲',message:'确认实际数量'}],
 };
 await page.reload();
 await drawer.getByRole('heading',{name:'采购退回，待重新确认拆单'}).waitFor();
 await drawer.getByText('产品甲：确认实际数量').waitFor();
 await drawer.getByRole('textbox',{name:'部件甲备注',exact:true}).fill('已复核部件');
 assert.equal(await complete.isDisabled(),true);
 await save.click();
 await complete.click();
 const note=confirmDialog.getByRole('textbox',{name:'采购退回处理说明'});
 await note.waitFor();
 assert.equal(await confirmButton.isDisabled(),true);
 await note.fill('   ');
 assert.equal(await confirmButton.isDisabled(),true);
 await note.fill('已按退回意见核对');
 await page.screenshot({path:output+'/split-return-confirmation-1440.png'});
 failReturnConfirmation=true;
 await confirmButton.click();
 await confirmDialog.getByRole('alert').filter({hasText:'暂时无法完成确认'}).waitFor();
 assert.equal(await note.inputValue(),'已按退回意见核对');
 await confirmButton.click();
 await confirmDialog.waitFor({state:'hidden'});
 assert.equal(confirmationCount,2);
 assert.deepEqual(errors,[]);
 await writeFile(output+'/stage-save-result.json',JSON.stringify({ok:true,checks:['combined footer save uses latest revision','later edits use updated version','save does not confirm','manual confirmation independent of procurement status','restart retains procurement data','date validation retry','missing dates block both split confirmation dialogs','edit link focuses the missing date','saved date allows split confirmation','return reason and line issue','return note required and preserved on failure','reconfirmation sends bound return version'],writes:writes.length},null,2));
 console.log('full order procurement stage checks passed');
}catch(e){await page.screenshot({path:output+'/stage-save-failure.png'});console.error({errors,url:page.url(),body:(await page.locator('body').innerText()).slice(0,1500)});throw e;}finally{await browser.close();}
