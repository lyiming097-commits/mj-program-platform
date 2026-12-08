import runtime from './prototype-seed.json' with {type:'json'};
import { sourceSignature } from '../domain/task-status.js';
const clone=value=>structuredClone(value);
const number=value=>Number.parseFloat(String(value||'').replace(/[¥￥,]/g,''))||0;
/** The outer prototype's sourcing requests are separate from the sales execution ledger. */
export function sourcingTasks(input=runtime){
 return input.sourcing.orders.map(({order,lines,plan,target,technical,production})=>{
  const products=lines.map((line,index)=>{
   const related=plan.filter((row,planIndex)=>row.sourceProductCode?row.sourceProductCode===line.productCode:planIndex===index);
   const quantity=number(line.quantity);
   return {id:`${order.id}-line-${index+1}`,code:line.productCode||related[0]?.code||'',name:line.name,model:line.model||'',quantity,unit:line.unit||related[0]?.unit||'件',price:number(line.unitPrice),due:line.arrivalDate||target.targetDate,category:line.materialAttribute||related[0]?.attribute||'外采',custom:false,
    bom:related.map(row=>({...clone(row),baseQty:quantity?row.demandQty/quantity:1,bomPending:row.bomVersion==='BOM待确认',stockProfile:{mj:row.stockA,bn:row.stockB,occupied:row.occupied,pending:row.pendingInspection}}))};
  });
  const task={...clone(order),sourcingOnly:true,prototypeRevision:1,prototypeStage:order.stage,accountId:order.accountSetId==='baonuo'?'bn':order.accountSetId||'mj',customer:order.customerName||target.sourceName||'',sourceType:target.sourceType,source:{type:'purchase',title:target.sourceType,number:target.sourceNo,project:target.sourceName,customer:order.customerName||'',sales:order.requester,maker:order.requester,date:order.date||'',items:[]},targetInfo:clone(target),due:target.targetDate,date:order.date||'',confirmedDate:order.confirmedDate||'',department:order.requestDepartment,requester:order.requester,buyer:order.buyer||'',products,
   stage:order.stage==='done'?'completed':'purchase',receivedAt:order.taskPool?'':order.date||'已接收',review:{status:'approved',note:''},splitActions:{},documents:[],activity:(order.activity||order.logs||[]).map(([time,by,text])=>({time,by,text})),technicalReview:technical?{status:technical.status,owner:order.requester,materialCodes:technical.reviewLines.map(l=>l.code)}:null,
   productionFeedback:production.map(row=>({id:row.taskNo,code:row.line.code,name:row.line.name,quantity:row.line.demandQty,unit:row.line.unit,workshop:row.workshop,warehouse:row.semiWarehouse,status:row.status,next:row.workshop==='装配车间'?'成品组装/成品入库':'流转装配车间'}))};
  task.review.signature=sourceSignature(task);return task;
 });
}
export function sourcingBoms(input=runtime){return Object.fromEntries(input.sourcing.bom.map(bom=>[bom.productCode,bom.materials.map(([level,code,name,model,attribute,unit,baseQty])=>({level,code,name,model,unit,baseQty,attribute:/委外/.test(attribute)?'委外':/自制|内产/.test(attribute)?'内产':'外采',bomVersion:bom.version}))]));}
export const materialInventory=structuredClone(runtime.sourcing.catalog);
