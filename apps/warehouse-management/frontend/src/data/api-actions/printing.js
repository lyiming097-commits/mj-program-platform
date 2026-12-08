import {wrap,requireRow} from './common.js';
const RESOURCES={inbound:['inbound','inbound'],outbound:['outbound','outbound'],transfer:['transfers','transfers'],requisition:['productionRequisitions','requisitions'],purchaseReturn:['purchaseReturns','purchase-returns']};
export function createPrintingActions(context){
  return {recordDocumentPrint:wrap(context,async(kind,id,key,version)=>{
    const target=RESOURCES[kind];if(!target)throw new Error('不支持此类单据打印');
    const row=requireRow(context.state[target[0]],id,'单据');
    return context.api.create(`operations/${target[1]}/${row.backendId}/record-print`,{companyId:context.state.meta.companyId,version:String(version??(kind==='requisition'?row.revision:row.version)),key});
  },"documentPrint")};
}
