import { beginOperation, refreshOperation } from './operationFeedback.js';

export const quantity = (value) => String(value ?? "0");
export function requireRow(rows,id,label="记录") {
  if(id===undefined || id===null || id==="")throw new Error(`${label}必填`);
  const row=rows.find((entry)=>[entry.id,entry.backendId].some((key)=>key!==undefined && key!==null && String(key)===String(id)));
  if(!row)throw new Error(`${label}不存在或已变化，请重新加载`);
  return row;
}
export const warehouseId = (state,name)=>requireRow(state.warehouses,name,"仓库").backendId;
export const materialId = (state,code)=>requireRow(state.materials,code,"物料").backendId;
export function locationId(state,warehouse,code) {
  const row=state.locations.find((entry)=>String(entry.warehouseId)===String(warehouse) && String(entry.id)===String(code));
  if(!row)throw new Error("请选择所属仓库内有效的库位");
  return row.backendId;
}
export function operationKey(context,name,payload,provided) {
  if(provided)return provided;
  const fingerprint=name+":"+JSON.stringify(payload);
  if(!context.pendingKeys.has(fingerprint))context.pendingKeys.set(fingerprint,globalThis.crypto.randomUUID());
  return context.pendingKeys.get(fingerprint);
}
export function wrap(context,handler,kind,globalOperation = () => false) {
  return async (...args)=>{
    if ((!context.state.meta.companyId || context.state.meta.companyId === "all" || context.businessReadOnly?.()) && !globalOperation(...args)) return {ok:false,code:"COMPANY_REQUIRED",message:"全部公司仅供查看，请先选择具体公司再办理"};
    if(context.state.workingCount>0)return {ok:false,code:'OPERATION_BUSY',message:"正在处理另一项操作，请稍后再试"};
    if(context.state.refreshRequired)return {ok:false,code:'REFRESH_REQUIRED',message:'上次操作已成功，请先重新加载数据'};
    const generation=context.getGeneration?.();
    const active=()=>generation===context.getGeneration?.();
    context.state.workingCount=(context.state.workingCount||0)+1;
    beginOperation(context.state, 'submitting');
    try {
      const response=await handler(...args);
      if(!active())return {ok:false,message:"登录身份已变化，请重新加载",code:"SESSION_CHANGED"};
      try {
        // A form and its parent own independent company snapshots. Refresh both
        // together, and keep the command busy until every refresh has settled.
        const refreshScope={kind,args,response};
        context.state.operation.phase = 'refreshing';
        await refreshOperation(context, refreshScope);
      }
      catch(error) {
        if(!active())return {ok:false,message:"登录身份已变化，请重新加载",code:"SESSION_CHANGED"};
        context.state.refreshRequired = true;
        context.state.refreshError = error.message || '刷新失败';
        context.pendingRefresh = { scope: {kind,args,response}, active };
        return {ok:true,message:"操作已成功，但列表刷新失败，请重新加载："+error.message,record:response?.item || response?.items?.[0] || response?.record,records:response?.items,refreshRequired:true};
      }
      if(!active())return {ok:false,message:"登录身份已变化，请重新加载",code:"SESSION_CHANGED"};
      if(response?._key)for(const [fingerprint,key] of context.pendingKeys)if(key===response._key)context.pendingKeys.delete(fingerprint);
      const raw=response?.item || response?.items?.[0] || response?.record;
      let record=raw;
      if(raw) {
        const id=String(raw.id);
        const recordKind=response?._recordKind || kind;
        const collections={inbound:context.state.inbound,outbound:context.state.outbound,count:context.state.counts,transfer:context.state.transfers,requisition:context.state.productionRequisitions,stock:context.state.stock};
        record=(collections[recordKind]||[]).find((row)=>row.backendId===id)||raw;
      }
      return {ok:true,message:response?.message || "操作已完成",record,records:response?.items};
    } catch(error) { return {ok:false,message:error.message || "操作失败",code:error.data?.code || error.code,...(error.data?.details?{details:error.data.details}:{})}; }
    finally { if(active()) { context.state.workingCount=Math.max(0,context.state.workingCount-1); context.state.operation = null; } }
  };
}
