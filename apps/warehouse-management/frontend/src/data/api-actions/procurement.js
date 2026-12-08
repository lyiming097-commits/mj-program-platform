import { wrap } from './common.js';

export function createProcurementActions(context){
 const {state,api}=context;
 return {
  saveProcurementConnection:wrap(context,input=>api.create('integrations/procurement/',{...input,enabled:true,companyId:state.meta.companyId}),'procurement'),
  retryProcurement:wrap(context,()=>api.create('integrations/procurement/retry',{companyId:state.meta.companyId}),'procurement'),
 };
}
