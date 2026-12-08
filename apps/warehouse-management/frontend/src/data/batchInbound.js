import { sourceCost, costError } from './inventoryCosts.js';
import { receivingEligibility } from './receivingEligibility.js';
import { qualityEligibility } from './batchReceiving.js';
import { receivingWarehouses, receivingLocations } from './productionReceiving.js';
import { productionLineProgress } from './receivingProgress.js';
import { quantityUnits } from '../utils/quantities.js';

export const INBOUND_BATCH_TYPES = Object.freeze([
  {value:'purchase', label:'采购入库', type:'采购入库', collection:'purchaseOrders', resource:'purchase-orders'},
  {value:'production', label:'生产入库', type:'生产完工入库', collection:'productionTasks', resource:'production-tasks'},
  {value:'outsourced', label:'委外入库', type:'委外入库', collection:'outsourcedOrders', resource:'outsourced-orders'},
  {value:'return', label:'退料入库', type:'退料入库'},
  {value:'other', label:'其他入库', type:'其他入库'},
]);
export const BATCH_STAGES = Object.freeze([
  {value:'verify-arrival', label:'到货核验'}, {value:'quality', label:'质检'},
  {value:'putaway', label:'上架分配'}, {value:'post', label:'确认入库'},
]);
export const batchType = value => INBOUND_BATCH_TYPES.find(row=>row.value===value);
export const sourceForBatch = (state, type, id) => (state[batchType(type)?.collection] || []).find(row=>row.id===id);
export const batchWarehouses = (state, type, source) => receivingWarehouses(state).filter(row=>type!=='purchase'||(source?.warehouseIds||[]).includes(row.id));

export function batchSourceEligibility(state, type, row) {
  if (!type) return {canWork:false, disabledReason:'请先选择本批入库类型'};
  if (row.sourceType !== type || !batchType(type)?.collection) return {canWork:false,disabledReason:'同批只能选择同一种入库类型'};
  return receivingEligibility(state,type,row);
}

export function batchRecordEligibility(state, type, stage, row) {
  const deny=disabledReason=>({canWork:false,disabledReason});
  if (!state.meta.companyId || state.meta.companyId==='all') return deny('全部公司仅供查看，请先选择具体公司');
  if (!type) return deny('请先选择本批入库类型');
  if (row.type!==batchType(type)?.type) return deny('同批只能选择同一种入库类型');
  if (row.companyId!==state.meta.companyId) return deny('单据不属于当前公司');
  if (stage==='quality') return qualityEligibility(state,row);
  if (row.stockPosted) return deny('单据已入库，不能重复办理');
  if (!row.availableActions?.includes(stage)) return deny(row.disabledReason || ({'verify-arrival':'当前单据无需到货核验',putaway:'请先完成到货核验或质检',post:'请先完成有效上架分配'}[stage]));
  return {canWork:true,disabledReason:''};
}

export function sourceBatchDraft(state, type, sources) {
  return sources.map(row=>{
    const source=sourceForBatch(state,type,row.id)||row;
    const warehouses=batchWarehouses(state,type,source);
    return {orderId:source.id,number:source.number,supplier:source.supplier||source.workshop,revision:source.revision,confirmed:false,
      lines:(source.lines||source.items||[]).map(line=>{
        const material=state.materials.find(row=>row.id===line.materialId);
        const warehouse=warehouses.find(row=>row.id===material?.defaultWarehouseId)?.id||warehouses[0]?.id||'';
        const remaining=type==='production'?productionLineProgress(state,source,line).remaining:String(line.progress?.remaining??'0');
        return {unitCost:sourceCost(line),lineId:line.id,materialId:line.materialId,code:line.code,name:line.name,spec:line.spec,unit:line.unit,remaining,
          selected:quantityUnits(remaining)>0n,quantity:remaining,warehouse,location:receivingLocations(state,warehouse)[0]?.id||'',batchNo:''};
      })};
  });
}

export function validateBatchSize(groups, lines=groups.reduce((sum,row)=>sum+(row.lines||row.items||[]).length,0)) {
  return !groups.length?'请选择本批单据':groups.length>200?'每批最多 200 个单据组':lines>2000?'每批明细合计不能超过 2000 行':'';
}

export function sourceBatchErrors(state,type,draft) {
  const errors=[];
  const add=(entry,line,field,message)=>errors.push({group:entry?.orderId,lineId:line?.lineId,field,message:`${entry?.number||''} ${line?.code||''}：${message}`});
  const limit=validateBatchSize(draft.orders,draft.orders.reduce((sum,row)=>sum+row.lines.filter(line=>line.selected).length,0));
  if(limit)add(null,null,'groups',limit);
  const targetDocuments=new Set(draft.orders.flatMap(entry=>entry.lines.filter(row=>row.selected).map(line=>JSON.stringify([entry.orderId,line.warehouse,line.location]))));
  if(targetDocuments.size>200)add(null,null,'groups','分单后最多生成 200 张入库单，请缩小本批范围');
  if(!draft.date||!draft.ownerName?.trim())add(null,null,'header','请填写日期和经办人');
  for(const entry of draft.orders){
    const source=sourceForBatch(state,type,entry.orderId);
    const eligibility=receivingEligibility(state,type,source);
    if(!eligibility.canWork){add(entry,null,'source',eligibility.disabledReason);continue;}
    if(String(source.revision)!==String(entry.revision))add(entry,null,'source','来源版本已变化，请重新核对');
    const lines=entry.lines.filter(row=>row.selected);
    if(!lines.length)add(entry,null,'lines','请至少选择一行物料');
    for(const line of lines){
      if(costError(line.unitCost))add(entry,line,'unitCost',costError(line.unitCost));
      const original=source.lines?.find(row=>row.id===line.lineId);
      const material=state.materials.find(row=>row.id===original?.materialId);
      if(!material||material.status!=='启用')add(entry,line,'material','物料不存在或已停用');
      if(!batchWarehouses(state,type,source).some(row=>row.id===line.warehouse))add(entry,line,'warehouse','请选择有效入库仓库');
      if(!receivingLocations(state,line.warehouse).some(row=>row.id===line.location))add(entry,line,'location','请选择所选仓库的有效库位');
      try{
        const remaining=type==='production'?productionLineProgress(state,source,original).remaining:original?.progress?.remaining??'0';
        if(quantityUnits(line.quantity)<=0n||quantityUnits(line.quantity)>quantityUnits(remaining))add(entry,line,'quantity','数量须大于零且不超过剩余额度');
      }catch{add(entry,line,'quantity','请输入有效数量，最多六位小数');}
    }
    if(!entry.confirmed)add(entry,null,'confirmed','请逐单确认数量和位置');
  }
  return errors;
}
