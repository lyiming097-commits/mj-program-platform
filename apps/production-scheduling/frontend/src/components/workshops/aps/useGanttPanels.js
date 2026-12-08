import {computed,ref,watch,onBeforeUnmount} from 'vue';
import {apiPost} from '../../../api.js';

const root='/api/production-scheduling/workshops/aps';
const explain=error=>error?.status===404?'甘特增强接口尚未发布，请在配套后端更新后重试。':error?.message||'读取失败，请重试。';

// Page changes and panel visibility deliberately do not invalidate shared loads.
export function useGanttPanels({filters,active,plan,sort}){
 const pool=ref({items:[],total:0,page:0,totalPages:1}),capacity=ref({items:[]});
 const poolLoading=ref(false),capacityLoading=ref(false),poolError=ref(''),capacityError=ref('');
 const revision=ref(0);let poolSerial=0,capacitySerial=0;
 const scope=computed(()=>{
  if(!active.value)return null;
  const {page,riskPage,pageSize,focusTaskId,sort:taskSort,group,...query}=filters.value;
  if(query.planId&&plan.value?.id!==query.planId)return null;
  return {...query,version:query.planId?plan.value.version:null,revision:revision.value};
 });
 const poolKey=computed(()=>{if(!scope.value)return '';const {start,end,...key}=scope.value;return JSON.stringify({...key,poolSort:sort.value});});
 const capacityKey=computed(()=>scope.value?JSON.stringify(scope.value):'');
 function query(){const {version,revision,...data}=scope.value;return data;}
 function verify(response,version){if(!Object.hasOwn(response,'planVersion'))throw new Error('甘特增强接口尚未发布，请在配套后端更新后重试。');if(response.planVersion!==version)throw new Error('方案版本已变化，请刷新甘特排程；当前草案已保留。');}
 async function loadPool(append=false){
  if(!scope.value||poolLoading.value&&append)return;
  const current=++poolSerial,key=poolKey.value,version=scope.value.version;
  const page=append?pool.value.page+1:1;
  poolLoading.value=true;poolError.value='';
  try{
   const next=await apiPost(root+'/gantt/pool/query',{...query(),poolSort:sort.value,page,pageSize:20});
   if(current!==poolSerial||key!==poolKey.value)return;
   verify(next,version);
   pool.value={...next,items:append?[...new Map([...pool.value.items,...next.items].map(x=>[x.id,x])).values()]:next.items};
  }catch(error){if(current===poolSerial&&key===poolKey.value)poolError.value=explain(error);}
  finally{if(current===poolSerial)poolLoading.value=false;}
 }
 async function loadCapacity(){
  if(!scope.value)return;
  const current=++capacitySerial,key=capacityKey.value,version=scope.value.version;
  capacityLoading.value=true;capacityError.value='';
  try{
   const next=await apiPost(root+'/capacity/query',query());
   if(current!==capacitySerial||key!==capacityKey.value)return;
   verify(next,version);capacity.value=next;
  }catch(error){if(current===capacitySerial&&key===capacityKey.value)capacityError.value=explain(error);}
  finally{if(current===capacitySerial)capacityLoading.value=false;}
 }
 watch(poolKey,()=>{poolSerial++;poolLoading.value=false;pool.value={items:[],total:0,page:0,totalPages:1};poolError.value='';if(poolKey.value)void loadPool();},{immediate:true});
 watch(capacityKey,()=>{capacitySerial++;capacityLoading.value=false;capacity.value={items:[]};capacityError.value='';if(capacityKey.value)void loadCapacity();},{immediate:true});
 function clear(reason=''){
  poolSerial++;capacitySerial++;poolLoading.value=false;capacityLoading.value=false;
  pool.value={items:[],total:0,page:0,totalPages:1};capacity.value={items:[]};poolError.value=reason;capacityError.value=reason;
 }
 onBeforeUnmount(()=>{poolSerial++;capacitySerial++;});
 return {pool,capacity,poolLoading,capacityLoading,poolError,capacityError,loadPool,loadCapacity,clear,refresh:()=>revision.value++};
}
