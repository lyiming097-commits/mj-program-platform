import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';
import { installPlatformApiMocks } from './browser-test-helpers.mjs';
const origin=process.env.BROWSER_ORIGIN || 'http://127.0.0.1:22482',base='/production-order-new/';
const output=process.env.ARTIFACT_DIR || '/usr/local/mj_program_platform/.codex-artifacts/commerce-procurement-v1-20261130-084041/browser';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
const page=await browser.newPage({viewport:{width:1440,height:960}}), errors=[],writes=[];
page.on('pageerror',e=>{if(!/WebSocket closed without opened/.test(e.message))errors.push(e.stack || e.message);});
let missing=false,failSave=false,failPublish=true;
const state={sourceOrderId:'order-test',updatedAt:'v1',canPublish:true,preparation:null,defaults:{companySubjectId:'1',companyName:'测试公司',documentDate:'2026-11-30',requesterUserId:'sales'},sourceLines:[{sourceLineId:'line-1',sourceContractLineId:'parent',itemCode:'A',itemName:'产品甲',quantity:'20.000001',unit:'台',isCustom:false}],availableAttachments:[],latestRelease:null,receipt:null,intake:null,progress:null,currentReturn:{returnId:"return-test",returnVersion:"1"}};
try{
 await installPlatformApiMocks(page);
 await page.route('**/api/**',route=>route.fulfill({status:501,json:{error:'未声明的测试接口'}}));
 await page.route('**/api/production-order-new/crm-company-entities',route=>route.fulfill({json:{items:[{id:1,companyName:'测试公司'}]}}));
 await page.route('**/api/production-order-new/sales-orders/order-test/procurement-*',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;
  if(missing)return route.fulfill({status:404,json:{error:'not found'}});
  if(path.endsWith('returns'))return route.fulfill({json:{items:[],page:1,totalPages:0}});
  if(path.endsWith('products'))return route.fulfill({json:{items:[{productArchiveId:'123',productArchiveRevision:'r1',itemCode:'A',itemName:'产品甲',unit:'台'}]}});
  if(req.method()==='GET')return route.fulfill({json:{item:state}});
  const body=req.postDataJSON();writes.push(body);
  if(req.method()==='PUT'){
   if(failSave){failSave=false;return route.fulfill({status:409,json:{error:'订单已变化，输入保留'}});}
   state.preparation=body.preparation;state.updatedAt='v2';return route.fulfill({json:{item:state}});
  }
  if(failPublish){failPublish=false;return route.fulfill({status:503,json:{error:'暂时无法确认发布结果，请重试'}});}
  state.latestRelease={sourceRevision:'1',action:'upsert'};return route.fulfill({json:{item:state.latestRelease}});
 });
 await page.route('**/__commerce-harness',route=>route.fulfill({contentType:'text/html',body:`<html><head><meta charset="UTF-8"/></head><body><div id="app"></div><script type="module">
import {createApp,ref,h} from '${base}node_modules/.vite/deps/vue.js';
import Panel from '${base}src/components/orders/OrderProcurementBridge.vue';
import '${base}src/styles.css';
createApp({setup(){const panel=ref(null);const blocked=ref(false);return ()=>h('main',{style:'padding:24px'},[h(Panel,{ref:panel,order:{id:'order-test'},onBlocked:value=>blocked.value=value}),h('button',{onClick:()=>panel.value.save(),disabled:!panel.value?.canSave},'保存'),h('output',blocked.value?'离开需确认':'可离开')])}}).mount('#app');
</script></body></html>`}));
 await page.goto(origin+'/__commerce-harness');
 await page.getByRole('heading',{name:'采购对接',exact:true}).waitFor();
 await page.getByRole('button',{name:'选择产品档案',exact:true}).click();
 await page.getByRole('dialog',{name:'选择采购产品档案'}).getByRole('button',{name:'选择',exact:true}).click();
 await page.getByLabel('第1行要求交期',{exact:true}).fill('2026-12-25');
 await page.getByLabel('采购说明',{exact:true}).fill('需要保留的采购说明');
 assert.equal(await page.getByRole('button',{name:'处理后重新提交',exact:true}).isDisabled(),true);
 failSave=true;await page.getByRole('button',{name:'保存',exact:true}).click();
 await page.getByRole('alert').getByText('订单已变化，输入保留').waitFor();
 assert.equal(await page.getByLabel('采购说明',{exact:true}).inputValue(),'需要保留的采购说明');
 await page.getByRole('button',{name:'保存',exact:true}).click();
 await page.getByRole('button',{name:'处理后重新提交',exact:true}).click();
 await page.getByRole('dialog').getByLabel('处理说明',{exact:true}).fill('按采购退回要求补齐资料');
 await page.getByRole('button',{name:'确认提交',exact:true}).click();
 await page.getByRole('dialog').getByRole('alert').waitFor();
 const first=writes.at(-1).operationId;
 await page.getByRole('button',{name:'确认提交',exact:true}).click();
 await page.getByRole('dialog').waitFor({state:'hidden'});
 assert.equal(writes.at(-1).operationId,first,'retry uses the original operation ID');
 assert.equal(state.preparation.lines[0].productArchiveId,'123');
 assert.equal(state.sourceLines[0].quantity,'20.000001');
 await page.screenshot({path:output+'/order-procurement-1440.png',fullPage:true});
 missing=true;await page.getByRole('button',{name:'刷新状态'}).click();
 await page.getByRole('alert').filter({hasText:'尚未发布'}).waitFor();
 assert.deepEqual(errors,[]);
 await writeFile(output+'/result.json',JSON.stringify({ok:true,checks:['field editing','409 preserves input','explicit publication','retry idempotency','decimal strings','missing backend'],writes:writes.length},null,2));
 console.log('commerce procurement browser checks passed');
}catch(e){console.error(errors);await page.screenshot({path:output+'/failure.png',fullPage:true});throw e;}finally{await browser.close();}
