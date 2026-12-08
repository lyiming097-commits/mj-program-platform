/** Reproducible procurement-only fixture/reference extraction. Never loads this HTML in the app. */
import { chromium } from 'playwright';
import { readFile, writeFile, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
import { prototypeTasks, prototypeInventory, prototypePurchases } from '../src/data/prototype-data.js';
import { sourcingTasks, sourcingBoms } from '../src/data/sourcing-data.js';
const frontend=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const backendMode=process.argv.includes('--backend');
const original=path.resolve(frontend,'../../../迈杰采购订单管理系统-V2.3.html');
const html=await readFile(original,'utf8');
const encoded=html.match(/const encoded = "([A-Za-z0-9+/=]+)"/);
if(!encoded)throw new Error('Missing integrated prototype');
const temp=await mkdtemp(path.join(tmpdir(),'mj-procurement-'));
const input=path.join(temp,'prototype.html');await writeFile(input,Buffer.from(encoded[1],'base64').toString('utf8').replace('const canEdit = () => false;', 'window.__extractProgressRows = rowsFromOrders; const canEdit = () => false;').replace('window.mjProcurementPlan={', 'window.__extractPurchaseRows=rows; window.mjProcurementPlan={'));
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
try{
 const page=await browser.newPage();
 await page.addInitScript(()=>{const RealDate=Date;class ReferenceDate extends RealDate{constructor(...args){super(...(args.length?args:['2026-10-23T04:00:00Z']));}static now(){return new RealDate('2026-10-23T04:00:00Z').valueOf();}}window.Date=ReferenceDate;});
 await page.goto(pathToFileURL(input).href);await page.waitForTimeout(300);
 const productCatalog=await page.evaluate(()=>JSON.parse(JSON.stringify({items:splitCatalog,categories:splitLibraryCategories})));
 const fixture=await page.evaluate(()=>{
  window.mjProcurementPlan.sync(true);
  const clone=value=>JSON.parse(JSON.stringify(value,(_key,v)=>typeof v==='string'&&v.startsWith('data:')?'':v));
  const stepId=id=>({purchase_invoice:'invoice',purchase_payment:'payment'})[id]||id;
  const targetFacts=(order,product,split)=>{
   const finished=window.mjFlexibleWorkflow.finishedOf(order,product,split);
   const materials=procurementProductMaterials(order,product).filter(item=>(item.splitItem?.id||'')===(split?.id||'')&&item.code!=='FINISHED').map(item=>{
    const {product:_,order:__,splitItem:___,...rest}=item;return clone(rest);
   });
   return {id:split?.id||'',name:taskTargetName(product,split),code:split?.code||purchaseProductCode(product),unit:taskTargetQuantityUnit(product,split),total:taskTargetTotalQuantity(product,split),own:purchaseTargetIsOwn(product,split),
    requiredActions:stageRequiredActionsForTarget(product,'purchase',split),
    actions:actionDetailsForTarget(product,split).map(clone),materials,
    finished:clone(finished),kit:clone(window.mjFlexibleWorkflow.kitOf(order,product,split)),
    productionParts:actionDetailsForTarget(product,split).filter(d=>d.stepId==='purchase'&&d.action==='车间生产').flatMap(d=>(d.selectedParts||[]).map(part=>({...clone(part),outsourceProgress:part.outsourced?clone(window.mjOutsourcingContracts.progress(order,product,split,part.code,Number(part.demandQty)||0)):null})))
   };
  };
  return {referenceDate:'2026-10-23',history:clone(procurementHistory),urges:clone(urgeTickets),tasks:orders.map(order=>({order:clone(order),source:clone(procurementTaskSource(order)),
   closeout:clone(procurementCloseoutSnapshot(order)),
   workflow:{progress:clone(orderExecutionProgressInfo(order)),activeNodes:orderActiveStepIds(order).map(id=>({id:stepId(id),...clone(nodeTimeState(order,id))})),current:productsOf(order).map(product=>({id:product.id,index:fullStepIndexForProduct(order,product),delivery:procurementProductDeliveryStatus(order,product)}))},
   nodes:procurementExecutionSteps.map(({step,index})=>({id:stepId(step.id),percent:orderStepCompletionPercent(order,index),status:orderOverallStepState(order,index),schedule:clone(orderStageScheduleWindow(order,index)),actual:actualCompletionDateForStep(order,index)})),
   matches:Object.fromEntries(runningOrderTabs.map(tab=>[stepId(tab.id),runningOrderMatchesTab(order,tab.id)])),
   products:productsOf(order).map(product=>({id:product.id,shipped:productShippedQuantity(product),total:productTotalQuantity(product),
    shippingRecords:shipmentRecordsOfProduct(product).map(record=>{const ticket=logisticsTickets.find(ticket=>ticket.id===record.ticketId||record.trackingNo&&ticket.trackingNo===record.trackingNo);return {...clone(record),quantity:shipmentRecordQuantity(record,product),carrier:record.carrier||ticket?.carrier||'',status:record.status==='closed'||ticket?.status==='closed'?'closed':record.status};}),
    own:productIsOwnProduct(product),purchaseIdentity:{code:purchaseProductCode(product),brand:purchaseProductBrand(product),unit:purchaseProductUnit(product)},bom:clone(procurementBomForStock(product)),
    targets:(splitItemsOf(product).length?splitItemsOf(product):[null]).map(split=>targetFacts(order,product,split)),
    visibility:clone((({materials,...rest})=>rest)(procurementProductVisibility(order,product))),
    ratios:Object.fromEntries(procurementExecutionSteps.map(({step})=>[stepId(step.id),window.mjFlexibleWorkflow.productRatio(order,product,step.id)]))
   }))})),progress:window.__extractProgressRows().map(row=>({taskId:row.order.id,productId:row.product.id,data:clone(row.data)})),purchases:window.__extractPurchaseRows().map(row=>{const {order,product,splitItem,...rest}=row;return {...clone(rest),taskId:order?.id||'',productId:product?.id||'',splitId:splitItem?.id||''};}),inventory:clone(window.mjStockView.inventoryRows()),inventoryItems:clone(inventoryItems),inventoryMovements:clone(inventoryMovements)};
 });
 const outer=await browser.newPage();await outer.addInitScript(()=>{const RealDate=Date;class ReferenceDate extends RealDate{constructor(...args){super(...(args.length?args:['2026-10-23T04:00:00Z']));}static now(){return new RealDate('2026-10-23T04:00:00Z').valueOf();}}window.Date=ReferenceDate;});await outer.goto(pathToFileURL(original).href);await outer.waitForTimeout(500);
 fixture.sourcing=await outer.evaluate(()=>{
  selectedAccountSet='all';
  const clone=value=>JSON.parse(JSON.stringify(value,(_key,v)=>v instanceof Set?[...v]:typeof v==='string'&&v.startsWith('data:')?'':v));
  return {accounts:clone(accountSets),settings:clone(appSettings),productLibrary:clone(window.mjProductLibrarySeed),expenses:clone(purchaseExpenseTasks),invoices:clone(purchaseInvoiceRecords),orders:orders.map(order=>({order:clone(order),lines:order.lines.map((line,index)=>clone(normalizePurchaseOrderLine(order,line,index))),target:clone(purchaseTargetDateInfo(order)),plan:clone(orderMaterialPlan(order)),summary:clone(orderFulfillmentSummary(order)),technical:clone(techReviewRows().find(r=>r.order.id===order.id)||null),production:clone(productionTaskRows().filter(r=>r.order.id===order.id))})),catalog:clone(materialInventoryCatalog),bom:clone(bomManageProducts()),inventory:clone(inventoryRows())};
 });
 if(backendMode){
  const output=path.resolve(frontend,'../backend/procurement_management_api/prototype_seed/data/v2_3.json');
  const payload={schemaVersion:1,source:{file:path.basename(original),sha256:createHash('sha256').update(html).digest('hex'),referenceDate:fixture.referenceDate},
   records:{tasks:[...prototypeTasks(fixture),...sourcingTasks(fixture)],purchases:prototypePurchases(fixture),inventory:prototypeInventory(fixture),boms:sourcingBoms(fixture)},prototype:fixture,productCatalog};
  await writeFile(output,JSON.stringify(payload)+'\n');
  console.log(JSON.stringify({output,tasks:payload.records.tasks.length,products:payload.records.tasks.reduce((n,t)=>n+t.products.length,0),sha256:payload.source.sha256}));
  process.exitCode=0;
 }else{
 await writeFile(path.join(frontend,'src/data/prototype-runtime.json'),JSON.stringify(fixture,null,2)+'\n');
 const seed={...fixture,tasks:fixture.tasks.map(({matches,workflow,...task})=>({...task,products:task.products.map(({ratios,...product})=>product)})),sourcing:{...fixture.sourcing,orders:fixture.sourcing.orders.map(({summary,...order})=>order)}};
 await writeFile(path.join(frontend,'src/data/prototype-seed.json'),JSON.stringify(seed)+'\n');
 console.log(JSON.stringify({tasks:fixture.tasks.length,products:fixture.tasks.reduce((n,t)=>n+t.products.length,0),inventory:fixture.inventory.length,bytes:JSON.stringify(fixture).length}));
 }
}finally{await browser.close();await rm(temp,{recursive:true,force:true});}
