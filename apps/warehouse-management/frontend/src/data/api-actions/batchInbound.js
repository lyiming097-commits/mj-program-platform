import {wrap,quantity,warehouseId,locationId} from './common.js';
import {batchType} from '../batchInbound.js';

export function createBatchInboundActions(context) {
  const {api,state}=context;
  return {
    createSourceReceipts:wrap(context,async({sourceType,...input})=>api.create(`operations/${batchType(sourceType).resource}/batch-receive`,{
      companyId:state.meta.companyId,key:input.key,zeroCostConfirmed:input.zeroCostConfirmed,
      orders:input.orders.map(order=>({orderId:order.orderId,key:order.key,revision:String(order.revision),date:input.date,ownerName:input.ownerName,note:input.note||'',
        lines:order.lines.filter(line=>line.selected).map(line=>({lineId:line.lineId,quantity:quantity(line.quantity),unitCost:line.unitCost,
          warehouseId:warehouseId(state,line.warehouse),locationId:locationId(state,line.warehouse,line.location),...(line.batchNo?{batchNo:line.batchNo}:{}),})),})),
    }),'inbound'),
    createInboundBatch:wrap(context,async(input)=>api.create('operations/inbound/batch-create',{...input,companyId:state.meta.companyId}),'inbound'),
    processInboundBatch:wrap(context,async({stage,...input})=>api.create(`operations/inbound/batch-${stage}`,{...input,companyId:state.meta.companyId}),'inbound'),
  };
}
