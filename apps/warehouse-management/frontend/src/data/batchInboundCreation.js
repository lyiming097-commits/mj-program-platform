import {costError} from './inventoryCosts.js';
import {validateBatchSize} from './batchInbound.js';
import {receivingWarehouses,receivingLocations} from './productionReceiving.js';
import {quantityUnits} from '../utils/quantities.js';
import {descriptionPayload} from './finance/descriptions.js';

export function creationBatchErrors(state,type,groups){
  const errors=[];
  const add=(group,line,field,message)=>{
    const document=group?(type==='other'?`第 ${groups.indexOf(group)+1} 张入库单`:group.number):'本批';
    const code=line?.code||state.materials.find(row=>row.id===line?.materialId)?.code||'';
    const detail=line?`第 ${group.lines.indexOf(line)+1} 行${code?` · ${code}`:''}`:'';
    errors.push({id:group?.id,lineId:line?.id,field,message:`${document} ${detail}：${message}`});
  };
  const limit=validateBatchSize(groups);
  if(limit)add(null,null,'groups',limit);
  if(type==='return'&&new Set(groups.flatMap(group=>group.lines.map(line=>JSON.stringify([group.id,line.warehouseId,line.locationId])))).size>200)add(null,null,'groups','分单后最多生成 200 张入库单，请缩小本批范围');
  if(!state.meta.companyId||state.meta.companyId==='all')add(null,null,'company','请先选择具体公司');
  for(const group of groups){
    if(!group.date||!group.ownerName.trim())add(group,null,'header','请填写日期和经办人');
    if(!group.lines.length)add(group,null,'lines','请添加明细');
    for(const line of group.lines){
      const warehouse=type==='return'?line.warehouseId:group.warehouseId;
      if(!receivingWarehouses(state).some(row=>row.id===warehouse))add(group,line,'warehouseId','请选择当前公司有效仓库');
      if(!receivingLocations(state,warehouse).some(row=>row.id===line.locationId))add(group,line,'locationId','请选择所属仓库的有效库位');
      const material=state.materials.find(row=>row.id===line.materialId);
      if(!material||material.status!=='启用')add(group,line,'materialId','请选择有效物料');
      try{
        if(quantityUnits(line.quantity)<=0n)add(group,line,'quantity','数量必须大于零');
        if(type==='return'&&quantityUnits(line.quantity)>quantityUnits(line.availableReturnQuantity??'0'))add(group,line,'quantity','本次退料不能超过剩余可退量（包含待上架占用）');
      }catch{add(group,line,'quantity','请输入有效数量，最多六位小数');}
      if(type==='other'&&costError(line.unitCost))add(group,line,'unitCost',costError(line.unitCost));
    }
    if(!group.confirmed)add(group,null,'confirmed','请逐单确认数量与位置');
  }
  return errors;
}

export function creationBatchPayload(type,groups){
  return {key:crypto.randomUUID(),inboundType:type==='return'?'退料入库':'其他入库',documents:groups.map(group=>({
    key:crypto.randomUUID(),warehouseId:group.warehouseId,date:group.date,ownerName:group.ownerName,note:group.note||'',
    ...(type==='other'?{partyName:group.partyName||'',sourceDisplay:group.sourceDisplay||'',...descriptionPayload(group)}:{}),
    lines:group.lines.map(line=>type==='return'?{originalIssueLineId:line.originalIssueLineId,quantity:line.quantity,warehouseId:line.warehouseId,locationId:line.locationId}
      :{materialId:line.materialId,quantity:line.quantity,locationId:line.locationId,unitCost:line.unitCost,...descriptionPayload(line,true),...(line.batchNo?{batchNo:line.batchNo}:{})}),
  }))};
}
