import { computed, inject } from 'vue';
import { procurementBusinessKey } from './procurement-business.js';
export function useTaskOptions(state,mode='contract') {
 const business=inject(procurementBusinessKey,null);
 const fetchKey=computed(()=>`${state().server?.access?.userId}:${state().context.account}:${mode}`);
 async function fetchOptions({q='',page=1}={}){
  const account=state().context.account;
  if(!account||account==='all')return {items:[],pagination:{page:1,pageSize:50,total:0}};
  const started=fetchKey.value;
  const data=await business.taskOptions({ledgerId:state().context.account,mode,q,page,pageSize:50});
  if(started!==fetchKey.value)throw new Error('账套已切换，请重新打开任务选择。');
  return {...data,pagination:{page:data.page,pageSize:data.pageSize,total:data.total}};
 }
 return {business,fetchKey,fetchOptions};
}
