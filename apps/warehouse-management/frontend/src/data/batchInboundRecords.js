import {batchRecordEligibility,validateBatchSize} from './batchInbound.js';
import {receivingLocations} from './productionReceiving.js';
import {quantityUnits} from '../utils/quantities.js';
import {qualityEligibility,validateQualityLines} from './batchReceiving.js';

export function qualityBatchErrors(state,receipts,draft,{batch=true}={}){
  const errors=[];
  const limit=validateBatchSize(receipts);
  if(limit)errors.push({field:'groups',message:limit});
  for(const receipt of receipts){
    const eligibility=qualityEligibility(state,state.inbound.find(row=>row.id===receipt.id),{batch,version:receipt.version});
    if(!eligibility.canWork)errors.push({id:receipt.id,field:'source',message:`${receipt.number}：${eligibility.disabledReason}`});
    const lines=draft.lines.filter(row=>row.receiptId===receipt.id);
    if(!lines.length)errors.push({id:receipt.id,field:'lines',message:`${receipt.number}：没有可质检明细`});
    for(const line of lines){
      const message=validateQualityLines([line]);
      if(message)errors.push({id:receipt.id,lineId:line.id,field:'quality',message:`${receipt.number} ${message}`});
    }
    if(batch&&!draft.confirmed[receipt.id])errors.push({id:receipt.id,field:'confirmed',message:`${receipt.number}：请逐单确认质检数量和不合格原因`});
  }
  return errors;
}

export const postingQuantity=(record,line)=>record.purchaseOrderId&&record.workflowVersion>=2?line.acceptedQuantity??'0':line.actualQuantity??line.quantity??'0';
export function recordBatchDraft(records,stage){
  return records.map(record=>({id:record.id,number:record.number,version:record.version,confirmed:false,
    assigneeName:record.putawayAssignment?.owner||record.putawayAssignment?.assigneeName||'',note:'',
    lines:record.items.filter(line=>stage!=='putaway'||quantityUnits(postingQuantity(record,line))>0n).map(line=>({
      id:line.id,code:line.code,name:line.name,unit:line.unit,registeredQuantity:line.registeredQuantity??line.quantity,
      actualQuantity:String(line.actualQuantity??line.quantity),quantity:postingQuantity(record,line),
      batchNo:line.batch||line.batchNo||'',locationId:line.locationId||'',originalIssueLineId:line.originalIssueLineId,
    }))}));
}

export function recordBatchErrors(state,type,stage,records,groups){
  const errors=[];
  const add=(group,line,field,message)=>errors.push({id:group?.id,lineId:line?.id,field,message:`${group?.number||''} ${line?.code||''}：${message}`});
  const limit=validateBatchSize(records);
  if(limit)add(null,null,'groups',limit);
  for(const group of groups){
    const record=records.find(row=>row.id===group.id);
    const current=state.inbound.find(row=>row.id===group.id);
    const eligibility=batchRecordEligibility(state,type,stage,current||record);
    if(!eligibility.canWork)add(group,null,'source',eligibility.disabledReason);
    if(current&&current.version!==group.version)add(group,null,'source','单据已变化，请关闭后重新核对');
    if(stage==='putaway'&&!group.assigneeName.trim())add(group,null,'assigneeName','请填写上架人员');
    for(const line of group.lines){
      if(stage==='verify-arrival'){
        try{if(quantityUnits(line.actualQuantity)<0n||(type!=='other'&&quantityUnits(line.actualQuantity)>quantityUnits(line.registeredQuantity)))add(group,line,'actualQuantity','实收数量不能为负或超过登记数量');}
        catch{add(group,line,'actualQuantity','请输入有效数量，最多六位小数');}
        if(!line.batchNo.trim())add(group,line,'batchNo','请填写批次');
        const original=record.items.find(row=>row.id===line.id);
        if(line.originalIssueLineId&&line.batchNo!==(original.batch||original.batchNo))add(group,line,'batchNo','退料必须保留原批次');
      }
      if(stage==='putaway'&&!receivingLocations(state,record.warehouseId).some(row=>row.id===line.locationId))add(group,line,'locationId','请选择本单仓库的有效库位');
    }
    if(!group.confirmed)add(group,null,'confirmed','请逐单核对后确认');
  }
  return errors;
}
