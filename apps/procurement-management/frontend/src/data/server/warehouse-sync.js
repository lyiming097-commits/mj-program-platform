/** Explicit user refresh. Identity/account changes cancel polling and subsequent reload. */
export async function synchronizeWarehouse(get,post,ledgerId,{isCurrent=()=>true,wait=ms=>new Promise(resolve=>setTimeout(resolve,ms))}={}){
 const response=await post('warehouse-sync',{ledgerId});
 let run=response?.item;
 if(!run?.id)throw new Error('仓储同步接口返回格式不正确');
 for(let attempt=0;['queued','running','retry_wait'].includes(run.status);attempt++){
  if(!isCurrent())return null;
  if(attempt>=120)throw new Error('仓储同步仍在后台运行，请稍后刷新；当前显示上次成功读取的数据。');
  await wait(1000);
  if(!isCurrent())return null;
  run=(await get(`warehouse-sync/${run.id}`)).item;
  if(!run?.id)throw new Error('仓储同步状态返回格式不正确');
 }
 if(!isCurrent())return null;
 if(run.status==='failed')throw new Error('仓储同步失败，当前保留上次成功读取的数据。');
 if(!['succeeded','partial'].includes(run.status))throw new Error('仓储同步状态无效');
 return run;
}

export function warehouseSyncWarning(state){
 const account=state.context.account;
 const rows=(state.server?.warehouseSync||[]).filter(row=>(account==='all'||row.ledgerId===account)&&!(row.errors?.length&&row.errors.every(error=>error.code==='BINDING_REQUIRED')));
 if(rows.some(row=>row.status==='failed'||row.status==='retry_wait'&&row.errors?.length))return '仓储业务同步失败，未成功记录保留原事实；库存列表独立更新。';
 const partial=rows.filter(row=>row.status==='partial');
 const failures=partial.reduce((sum,row)=>sum+Number(row.failureCount||0),0);
 const completed=partial.some(row=>Number(row.successCount||0)+Number(row.unchangedCount||0)>0);
 return failures?`仓储业务同步${completed?'部分完成':'未完成'}，${failures} 条记录同步失败，请核对物料关联或同步报告；未成功记录保留原事实。库存列表独立更新。`:'';
}
