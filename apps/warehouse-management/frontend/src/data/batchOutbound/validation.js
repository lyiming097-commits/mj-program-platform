import {quantityUnits} from '../../utils/quantities.js';
import {OUTBOUND_BATCH_STAGES} from './catalog.js';
import {validateTransferLines} from '../batchEditing.js';

export function outboundBatchErrors(state,type,stage,groups) {
  const errors=[];
  const add=(group,line,field,message)=>errors.push({clientKey:group?.clientKey,lineKey:line?.clientKey,field,message:`${group?.number||'本批'}：${message}`});
  if(!state.meta.companyId||state.meta.companyId==='all')add(null,null,'companyId','请先选择具体公司');
  if(!OUTBOUND_BATCH_STAGES[type]?.some(([value])=>value===stage))add(null,null,'stage','请选择有效的业务类型和办理阶段');
  if(!groups.length||groups.length>200)add(null,null,'items','每批需要 1–200 张单据');
  if(groups.reduce((sum,group)=>sum+group.lines.length,0)>2000)add(null,null,'lines','每批明细合计不能超过 2000 行');
  for(const group of groups) {
    if(!group.confirmed)add(group,null,'confirmed','请逐单核对并勾选确认');
    if(!group.lines.length)add(group,null,'lines','单据至少需要一行明细');
    if(type==='production'&&['create','save'].includes(stage)||type==='other'&&stage==='create') {
      if(!group.warehouseId)add(group,null,'warehouseId','请选择出库仓库');
    }
    if(type==='transfer'&&stage==='create') {
      if(!group.fromWarehouseId||!group.toWarehouseId||group.fromWarehouseId===group.toWarehouseId)add(group,null,'toWarehouseId','请选择不同的调出、调入仓库');
      const reason=validateTransferLines(state,{from:group.fromWarehouseId,to:group.toWarehouseId,toCompanyId:group.toCompanyId,toWarehouseRecord:group.toWarehouseRecord,
        items:group.lines.map(line=>({...line,stockId:line.balanceId,toLocation:line.toLocationId}))});
      if(reason)add(group,null,'lines',reason);
    }
    if(type==='transfer'&&stage!=='create'&&group.snapshot) {
      const company=['arrive','receive'].includes(stage)?group.toCompanyId:group.fromCompanyId;
      if(company!==state.meta.companyId)add(group,null,'companyId','请切换到本阶段的办理公司');
    }
    if(type==='production'&&stage==='post'&&!group.receiverName.trim())add(group,null,'receiverName','请填写实际领料人');
    let issued=0n;
    const feedingTotals=new Map();
    for(const line of group.lines) {
      try {
        if(type==='production'&&['create','save'].includes(stage)) {
          const prepared=quantityUnits(line.preparedQuantity),actual=quantityUnits(line.actualIssuedQuantity);
          if(prepared<actual||prepared>quantityUnits(line.quantity))add(group,line,'preparedQuantity','累计备货须介于累计实领与需求数量之间');
          if(prepared>actual&&!line.balanceId)add(group,line,'balanceId','备货前请选择库存批次');
        } else if(type==='production'&&stage==='post') {
          const actual=quantityUnits(line.actualQuantity);issued+=actual;
          if(actual<0n||actual>quantityUnits(line.preparedQuantity)-quantityUnits(line.actualIssuedQuantity))add(group,line,'actualQuantity','本次实领须介于 0 与尚未实领的备货数量之间');
          const key=line.feedingLineId||line.clientKey;
          const total=feedingTotals.get(key)||{quantity:0n,remaining:quantityUnits(line.remainingQuantity??line.quantity)-(!('remainingQuantity' in line)?quantityUnits(line.actualIssuedQuantity):0n),lines:[]};
          total.quantity+=actual;total.lines.push(line);feedingTotals.set(key,total);
        } else if(stage==='create') {
          if(quantityUnits(line.quantity)<=0n)add(group,line,'quantity','出库数量必须大于零');
          if(!line.balanceId)add(group,line,'balanceId','请选择库存批次');
          if(type==='transfer'&&!line.toLocationId)add(group,line,'toLocationId','请选择调入库位');
        } else if(type==='sales'&&stage==='prepare'&&!line.balanceId)add(group,line,'balanceId','请逐行选择库存位置');
      } catch { add(group,line,'quantity','数量须为最多六位小数的有效数值'); }
    }
    for(const total of feedingTotals.values()) {
      if(total.quantity>total.remaining)add(group,total.lines[0],'actualQuantity','同一需求的合计实领超过剩余需求');
      if(total.quantity<total.remaining&&!total.lines.some(line=>line.unissuedReason.trim()))add(group,total.lines[0],'unissuedReason','未领足需求时请填写未领原因');
    }
    if(type==='production'&&stage==='post'&&issued===0n)add(group,null,'lines','本次实领不能全部为零，请改用转待补领');
  }
  return errors;
}
