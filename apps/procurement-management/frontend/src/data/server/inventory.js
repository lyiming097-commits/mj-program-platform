import { category,itemFields } from './common.js';
import { isDirectPurchase } from '../../domain/direct-purchase.js';
import { warehouseSum,warehouseDifference } from './warehouse-decimals.js';
import { projectGlobalInventory } from './global-inventory.js';

export function projectInventory(data, account='all'){
 if(Array.isArray(data.warehouseSummary))return projectGlobalInventory(data,account);
 return data.ledgers.flatMap(ledger=>data.items.filter(item=>
  item.createdByUserId!=='prototype-seed:v2.3'||
  data.policies.some(p=>p.itemId===item.id&&p.ledgerId===ledger.id)||
  data.snapshots.some(s=>s.isCurrent&&s.itemId===item.id&&s.ledgerId===ledger.id&&s.warehouseExternalId!=='prototype-material-stock')
 ).map(item=>{
  const policy=data.policies.find(p=>p.itemId===item.id&&p.ledgerId===ledger.id),snapshots=data.snapshots.filter(s=>s.isCurrent&&s.itemId===item.id&&s.ledgerId===ledger.id);
  const sum=key=>snapshots.reduce((n,s)=>n+Number(s[key]||0),0),onHand=sum('qualifiedOnHand'),occupied=sum('reservedQuantity'),available=Number(policy?.availableQuantity??Math.max(0,onHand-occupied)),projected=Number(policy?.projectedQuantity??available),safety=Number(policy?.safetyQuantity||0),target=Number(policy?.targetQuantity??safety);
  const exactOnHand=warehouseSum(snapshots.map(s=>s.qualifiedOnHand)),exactOccupied=warehouseSum(snapshots.map(s=>s.reservedQuantity));
  const warehouseExact={onHand:exactOnHand,qualified:exactOnHand,occupied:exactOccupied,pending:warehouseSum(snapshots.map(s=>s.pendingInspectionQuantity)),available:warehouseDifference(exactOnHand,exactOccupied)};
  return {...itemFields(item),id:`${ledger.id}:${item.id}`,itemId:item.id,accountId:ledger.id,category:category(item.kind),stock:{[ledger.id]:onHand},onHand,qualified:onHand,occupied,pending:sum('pendingInspectionQuantity'),available,safety,target,hasTarget:policy?.targetQuantity!=null,cycle:Number(policy?.replenishmentDays||0),daily:Number(policy?.dailyConsumption||0),supply:policy?.defaultSupply||item.defaultSupply,projected,gap:Math.max(0,safety-projected),suggested:Number(policy?.suggestedQuantity||0),inTransit:Number(policy?.purchaseIncoming||0),productionIncoming:Number(policy?.productionIncoming||0),incoming:Number(policy?.purchaseIncoming||0)+Number(policy?.productionIncoming||0),low:available<safety,risk:projected<safety,high:target>0&&available>target,status:available<safety?'低于安全线':projected<safety?'周期内有缺口':'库存正常',warehouseExact,warehouseAsOf:snapshots.map(s=>s.asOf).filter(Boolean).sort().at(-1)||'',server:policy||null};
 }));
}

export const actionLabels={reserve:'库存占用',transfer:'跨帐套调拨',purchase:'制作采购合同',production:'下发生产任务单',outsource:'制作委外合同',hold:'暂缓处理',exception:'异常待确认'};
export function serverMaterialRows(state,taskId=''){
 return state.tasks.filter(t=>!isDirectPurchase(t)&&(!taskId||t.id===taskId)&&(state.context.account==='all'||t.accountId===state.context.account)).flatMap(task=>task.products.filter(product=>!isDirectPurchase(product)).flatMap(product=>{
  const previewState=state.server.previewStates?.[product.id];
  if(previewState&&previewState!=='ready')return [];
  const run=state.server.previews[product.id];
  if(!run)return [];
  return run.lines.map(line=>({...itemFields(line),id:`${product.id}:${line.lineNo}`,task,product,isParent:!!(line.id||line.bomLineId)&&run.lines.some(child=>child!==line&&(child.parentLineId||child.parentBomLineId)===(line.id||line.bomLineId)),demand:Number(line.quantity),stockA:Number(line.availableOwnQuantity),stockB:Number(line.availableOtherQuantity),occupied:0,pending:Number(line.pendingInspectionQuantity),localAvailable:Number(line.availableOwnQuantity),available:Number(line.availableOwnQuantity)+Number(line.availableOtherQuantity),shortage:Number(line.shortageQuantity),handling:actionLabels[line.suggestedAction],suggested:actionLabels[line.suggestedAction],attribute:({make:'内产',production:'内产',outsource:'委外'})[line.sourceType]||'外采',bomPending:run.missingBom,server:line}));
 }));
}
