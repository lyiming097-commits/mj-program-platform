import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks } from './browser-test-helpers.mjs';
const origin=process.env.BROWSER_ORIGIN || 'http://127.0.0.1:22482',base='/production-order-new/';
const output=process.env.ARTIFACT_DIR || '/usr/local/mj_program_platform/.codex-artifacts/commerce-auto-20261202/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
const page=await browser.newPage({viewport:{width:1440,height:960}}),errors=[],writes=[];
page.on('pageerror',e=>{if(!/WebSocket closed without opened/.test(e.message))errors.push(e.stack || e.message);});
let failSave=true,failRetry=true;
const state={sourceOrderId:'order-test',updatedAt:'v1',features:{automaticProcurementRelease:true},automaticRelease:{state:'waiting_data',issues:[{field:'requestedDueDate',sourceLineId:'line-1',message:'请补充要求交期'}],canRetry:true,updatedAt:'2026-12-02T00:00:00Z'},canPublish:true,preparation:null,defaults:{companySubjectId:'1',companyName:'测试公司',documentDate:'2026-12-02',requesterUserId:'sales'},sourceLines:[{sourceLineId:'line-1',sourceContractLineId:'parent',itemCode:'A',itemName:'产品甲',quantity:'20.000001',unit:'台',isCustom:false}],availableAttachments:[],latestRelease:null,receipt:null,intake:null,progress:null,currentReturn:null};
try {
 await installPlatformApiMocks(page);
 await page.route('**/api/**',route=>route.fulfill({status:501,json:{error:'未声明的测试接口'}}));
 await page.route('**/api/production-order-new/crm-company-entities',route=>route.fulfill({json:{items:[{id:1,companyName:'测试公司'}]}}));
 await page.route('**/api/production-order-new/sales-orders/order-test/procurement-*',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;
  if(path.endsWith('returns'))return route.fulfill({json:{items:[],page:1,totalPages:0}});
  if(path.endsWith('products'))return route.fulfill({json:{items:[{productArchiveId:'123',productArchiveRevision:'r1',itemCode:'A',itemName:'产品甲',unit:'台'}]}});
  if(req.method()==='GET')return route.fulfill({json:{item:state}});
  const body=req.postDataJSON();writes.push(body);
  if(req.method()==='PUT'){
   if(failSave){failSave=false;return route.fulfill({status:409,json:{error:'订单已变化，输入保留'}});}
   state.preparation=body.preparation;state.updatedAt='v2';return route.fulfill({json:{item:state}});
  }
  if(failRetry){failRetry=false;return route.fulfill({status:503,json:{error:'任务服务暂不可用，请重试'}});}
  state.automaticRelease={state:'pending',issues:[],canRetry:false};return route.fulfill({json:{item:state}});
 });
 await page.route('**/__commerce-harness',route=>route.fulfill({contentType:'text/html',body:`<html><head><meta charset="UTF-8"/></head><body><div id="app"></div><script type="module">
import {createApp,ref,h} from '${base}node_modules/.vite/deps/vue.js';
import Panel from '${base}src/components/orders/OrderProcurementBridge.vue';import '${base}src/styles.css';
createApp({setup(){const panel=ref(null);return ()=>h('main',{style:'padding:24px'},[h(Panel,{ref:panel,order:{id:'order-test'}}),h('button',{onClick:()=>panel.value.save(),disabled:!panel.value?.canSave},'保存')])}}).mount('#app');
</script></body></html>`}));
 await page.goto(origin+'/__commerce-harness');
 await page.getByRole('heading',{name:'采购对接',exact:true}).waitFor();
 await page.getByRole('region',{name:'自动下发状态'}).getByText('产品甲：请补充要求交期',{exact:true}).waitFor();
 assert.equal(await page.getByRole('button',{name:'发布采购需求',exact:true}).count(),0);
 await page.getByRole('button',{name:'选择产品档案',exact:true}).click();
 await page.getByRole('dialog',{name:'选择采购产品档案'}).getByRole('button',{name:'选择',exact:true}).click();
 await page.getByLabel('第1行要求交期',{exact:true}).fill('2026-12-25');
 await page.getByLabel('采购说明',{exact:true}).fill('保留的采购说明');
 assert.equal(await page.getByRole('button',{name:'重试自动下发'}).isDisabled(),true);
 await page.getByRole('button',{name:'保存',exact:true}).click();
 await page.getByRole('alert').filter({hasText:'订单已变化'}).waitFor();
 assert.equal(await page.getByLabel('采购说明',{exact:true}).inputValue(),'保留的采购说明');
 await page.getByRole('button',{name:'保存',exact:true}).click();
 await page.getByRole('button',{name:'重试自动下发'}).click();
 await page.getByRole('alert').filter({hasText:'任务服务暂不可用'}).waitFor();
 const operation=writes.at(-1).operationId;
 await page.getByRole('button',{name:'重试自动下发'}).click();
 await page.getByRole('region',{name:'自动下发状态'}).getByText('自动下发：等待发布',{exact:false}).waitFor();
 assert.equal(writes.at(-1).operationId,operation);
 assert.equal(writes.filter(row=>row.preparation).at(-1).allowIncomplete,true);
 state.latestRelease={sourceRevision:'1',releaseId:'release-1',action:'upsert'};
 state.automaticRelease={state:'published',issues:[],canRetry:false};
 await page.getByRole('button',{name:'刷新状态'}).click();
 await page.getByRole('region',{name:'自动下发状态'}).getByText('自动下发：已发布待接入').waitFor();
 state.receipt={status:'applied',releaseId:'release-1'};state.automaticRelease.state='integrated';
 await page.getByRole('button',{name:'刷新状态'}).click();
 await page.getByRole('region',{name:'自动下发状态'}).getByText('自动下发：已接入').waitFor();
 for(const width of [1440,1024,768]){
  await page.setViewportSize({width,height:960});
  await page.screenshot({path:`${output}/automatic-${width}.png`,fullPage:true});
 }
 state.currentReturn={returnId:'return-1',returnVersion:'1'};state.automaticRelease.state='waiting_return';
 await page.getByRole('button',{name:'刷新状态'}).click();
 await page.getByRole('button',{name:'处理后重新提交'}).click();
 await page.getByRole('button',{name:'确认提交',exact:true}).click();
 await page.getByRole('dialog').getByRole('alert').filter({hasText:'请填写撤回原因或退回处理说明'}).waitFor();
 await page.getByRole('button',{name:'取消',exact:true}).click();
 state.features={};await page.getByRole('button',{name:'刷新状态'}).click();
 await page.getByText('自动下发能力尚未上线，请配套更新商务后端。拆单确认及资料保存仍可办理。',{exact:true}).waitFor();
 assert.deepEqual(errors,[]);
 await writeFile(output+'/result.json',JSON.stringify({ok:true,checks:['missing fields','no manual first publish','partial save','409 preserves draft','stable retry operation','published vs intake','return resolution required','backend capability pending','1440/1024/768 layouts'],writes:writes.length},null,2));
 console.log('automatic procurement browser checks passed');
} catch(e) {console.error(errors);await page.screenshot({path:output+'/failure.png',fullPage:true});throw e;} finally {await browser.close();}
