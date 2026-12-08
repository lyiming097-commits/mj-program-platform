import { computed, onScopeDispose, ref, toValue, watch } from 'vue';
import { useProcurementBusiness } from './procurement-business.js';

const option=item=>({value:item.id,label:`${item.code || "无编码"} · ${item.name}`,description:[item.model,item.unit,item.brand,...(item.product?.categoryPath||[]).map(c=>c.name),item.product?.lifecycle,item.product?.status].filter(Boolean).join(' · '),searchText:[item.code,item.name,item.model,item.unit,item.brand].filter(Boolean).join(' ')});
export function useRemoteProcurementItems(selectedIds) {
 const business=useProcurementBusiness(),cache=ref(new Map()),error=ref('');
 let disposed=false,sequence=0;
 const fetchKey=computed(()=>`${business.state.value.server?.access?.userId}:${business.state.value.context.account}:${business.state.value.server?.itemsRevision||0}`);
 const fetchItems=params=>business.searchItems(params);
 function remember(items){const next=new Map(cache.value);items.forEach(item=>next.set(item.id,item));cache.value=next;}
 async function search({q='',page=1,pageSize=20}={}){
  const scope=fetchKey.value;
  const result=await fetchItems({q,page,pageSize});
  if(disposed||scope!==fetchKey.value)throw new Error('物料目录上下文已更新，请重试。');
  remember(result.items);
  return {...result,items:result.items.map(option),pagination:{page:result.page,pageSize:result.pageSize,total:result.total}};
 }
 async function refill(){
  const current=++sequence,scope=fetchKey.value,ids=[...new Set((toValue(selectedIds)||[]).filter(Boolean))];
  error.value='';
  try{
   const items=[];
   for(let start=0;start<ids.length;start+=100){const result=await fetchItems({ids:ids.slice(start,start+100).join(','),pageSize:100});items.push(...result.items);}
   if(disposed||current!==sequence||scope!==fetchKey.value)return;
   const selected=new Set(ids),next=new Map([...cache.value].filter(([id])=>!selected.has(id)));
   items.forEach(item=>next.set(item.id,item));cache.value=next;
   return items;
  }catch(reason){if(!disposed&&current===sequence)error.value=reason.message;throw reason;}
 }
 async function exact(line){
  if(!line.itemCode.trim()||!line.itemName.trim()||!line.unit.trim())return [];
  const scope=fetchKey.value;
  const result=await fetchItems({code:line.itemCode.trim(),name:line.itemName.trim(),unit:line.unit.trim(),pageSize:20});
  if(disposed||scope!==fetchKey.value)return [];
  remember(result.items);
  return result.total===1?result.items:[];
 }
 watch([fetchKey,()=>JSON.stringify(toValue(selectedIds)||[])],()=>{void refill().catch(()=>{});},{immediate:true});
 onScopeDispose(()=>{disposed=true;sequence++;});
 return {cache,error,search,fetchKey,refill,exact,options:computed(()=>(toValue(selectedIds)||[]).map(id=>cache.value.get(id)).filter(Boolean).map(option))};
}
