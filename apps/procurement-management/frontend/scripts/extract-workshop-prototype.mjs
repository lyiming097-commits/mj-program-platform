/** Extract final V2.3 workshop behavior into a separate, immutable supplement. */
import {chromium} from 'playwright';
import {readFile,writeFile,mkdtemp,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
const app=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const original=path.resolve(app,'../../迈杰采购订单管理系统-V2.3.html');
const html=await readFile(original,'utf8'),inner=Buffer.from(html.match(/const encoded = "([A-Za-z0-9+/=]+)"/)[1],'base64').toString('utf8');
const temp=await mkdtemp(path.join(tmpdir(),'mj-workshop-'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
try{
 const input=path.join(temp,'prototype.html');await writeFile(input,inner);
 const page=await browser.newPage();await page.addInitScript(()=>{const RealDate=Date;window.Date=class extends RealDate{constructor(...args){super(...(args.length?args:['2026-10-23T04:00:00Z']));}static now(){return new RealDate('2026-10-23T04:00:00Z').valueOf();}};});
 await page.goto(pathToFileURL(input).href);await page.waitForTimeout(300);
 const data=await page.evaluate(()=>{
  selectedRole='manager';
  const clone=x=>x===undefined?null:JSON.parse(JSON.stringify(x,(_k,v)=>typeof v==='string'&&v.startsWith('data:')?'':v));
  const rows=[];
  for(const workshopId of ['sheet','wood','assembly']){
   const scopeMap=new Map();for(const scope of ['current_pending','current_running','current_done','handoff_done'])for(const task of workshopScheduleTasks(workshopId,{scope,limitDemo:false,ignoreQuery:true}))scopeMap.set(task.key,scope);
   for(const task of workshopLookupTasks(workshopId)){
    const part=workshopTaskPartDetail(task),detail=workshopTaskActionDetail(task),status=workshopTaskStatus(task);
    rows.push({key:task.key,workshopId,orderId:task.order.id,productId:task.product.id,productName:task.productName,partCode:task.partCode,partName:task.partName,quantity:task.quantity,unit:task.unit,scope:scopeMap.get(task.key)||'current_pending',status:clone(status),part:clone(part),detail:clone(detail),capacityPlan:clone(workshopScheduleState.capacityPlans?.[task.key]),handoff:clone(workshopTaskHandoffRecord(task)),sheetFlow:workshopId==='sheet'?clone(sheetWorkshopTaskAxisFlowRaw(task)):null});
   }
  }
  return {settings:clone(workshopCapacitySettings),devices:Object.fromEntries(['sheet','wood','assembly'].map(x=>[x,workshopDeviceOptions(x)])),rows};
 });
 const output=path.join(app,'backend/procurement_management_api/prototype_seed/data/v2_3_workshops.json');
 await writeFile(output,JSON.stringify({schemaVersion:1,source:{sha256:createHash('sha256').update(html).digest('hex'),referenceDate:'2026-10-23'},...data})+'\n');
 console.log(JSON.stringify({rows:data.rows.length,output}));
}finally{await browser.close();await rm(temp,{recursive:true,force:true});}
