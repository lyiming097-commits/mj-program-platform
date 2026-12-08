import { computed, ref, inject, watch, onBeforeUnmount } from 'vue';
import { apiPost } from '../api.js';
import { API } from '../data/server/common.js';
import { reservationBusyKey } from './reservation-busy.js';

// Preview is read-only. An uncertain command keeps its original form and key.
export function useReservationPreparation(props, {form,draft,busy,error}) {
  const preview=ref(null), uncertain=ref(false);
  const reserving=computed(()=>!form.value?.registrationId&&form.value?.stockPurpose!=='finished-inbound'&&['stock','parts','production'].includes(form.value?.type));
  const globalBusy=inject(reservationBusyKey,ref(false));
  watch(()=>reserving.value&&busy.value||uncertain.value,value=>globalBusy.value=value,{flush:'sync'});
  onBeforeUnmount(()=>{globalBusy.value=false;});
  let generation=0;
  let submitted=null;
  const facts=computed(()=>(props.detail.taskFlow.warehouseReservations||[]).filter(row=>
    row.productId===form.value?.row.product.id&&row.splitKey===(form.value?.row.splitKey||'')));
  const selectionChanged=computed(()=>Boolean(preview.value)&&JSON.stringify([...(draft.value.warehouseIds||[])].sort())!==JSON.stringify([...preview.value.warehouseIds].sort()));
  function reset(){generation++;preview.value=null;uncertain.value=false;submitted=null;}
  function restart(){
    draft.value.operationId=crypto.randomUUID();
    uncertain.value=false;submitted=null;
  }
  async function refresh(){
    if(busy.value||uncertain.value||!form.value||form.value.registrationId)return;
    const current=++generation;
    busy.value=true;error.value='';preview.value=null;
    try{
      const result=await apiPost(`${API}/tasks/${props.task.id}/stock-reservation-preview`,{
        expectedVersion:Number(draft.value.expectedVersion),productId:draft.value.productId,splitKey:draft.value.splitKey,
        warehouseIds:draft.value.warehouseIds||[],
      });
      if(current!==generation)return;
      preview.value=result.item;
      draft.value.warehouseIds=[...result.item.warehouseIds];
    }catch(cause){if(current===generation)error.value=cause.message||'实时库存读取失败，原填写内容保留';}
    finally{if(current===generation)busy.value=false;}
  }
  async function execute(run,input){
    // Once the result is unknown, replay the identical body as well as its key.
    submitted ||= JSON.parse(JSON.stringify(input));
    try{
      const result=await run(submitted);
      if(['cancelled','failed'].includes(result?.reservationStatus)&&result.reservationCommandId===submitted.operationId){
        restart();
        throw Object.assign(new Error(result.reservationError||'此预留请求未完成，未确认成功；请核对后重新办理。'),{code:'RESERVATION_REJECTED'});
      }
      if(result?.reservationStatus&&result.reservationStatus!=='confirmed'){
        uncertain.value=true;
        throw Object.assign(new Error(result.reservationError||'预留仍在处理中，请保留本表单并用原请求重试核对。'),{code:'RESERVATION_PENDING'});
      }
      uncertain.value=false;
      submitted=null;
      return result;
    }catch(cause){
      const outcome=cause.data?.detail;
      if(reserving.value&&outcome?.reservationCommandId){
        // A 4xx may still leave compensation pending. Only the durable terminal
        // outcome of this exact command permits editing and a fresh operation ID.
        if(outcome.reservationCommandId===submitted?.operationId&&outcome.reservationRetryAllowed===true&&['cancelled','failed'].includes(outcome.reservationStatus))restart();
        else uncertain.value=true;
      }
      else if(reserving.value&&(cause.status>=500||cause.status===0||
        (cause.cause||cause).name==='TypeError'||(!cause.status&&cause.message==='请求超时，请稍后重试')||
        ['PREPARATION_RESULT_UNKNOWN','RESERVATION_PENDING','IDEMPOTENCY_CONFLICT','RESERVATION_FACT_MISMATCH','RESERVATION_STATE_CONFLICT','RESERVATION_LEASE_LOST'].includes(cause.code)))uncertain.value=true;
      else {uncertain.value=false;submitted=null;}
      throw cause;
    }
  }
  return {preview,facts,uncertain,selectionChanged,refresh,reset,execute};
}
