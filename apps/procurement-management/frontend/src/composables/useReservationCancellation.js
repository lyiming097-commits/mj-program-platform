import { createValidationGate } from '../validation/validation-gate.js';
import { serverFieldErrors } from '../domain/form-validation.js';
import {computed, inject, ref, watch, onBeforeUnmount} from 'vue';
import {apiPost} from '../api.js';
import {API} from '../data/server/common.js';
import {reservationBusyKey} from './reservation-busy.js';

// Keep a fixed cancellation body after the first send, including its UUID.
export function useReservationCancellation(props, emit) {
  const validation = createValidationGate();
  const fieldErrors = ref({});
  const target=ref(null), reason=ref(''), busy=ref(false), uncertain=ref(false), error=ref('');
  const dirty=computed(()=>Boolean(target.value));
  const globalBusy=inject(reservationBusyKey, ref(false));
  let submitted=null;
  watch(()=>busy.value||uncertain.value,value=>{globalBusy.value=value;},{flush:'sync'});
  onBeforeUnmount(()=>{globalBusy.value=false;});
  function discard(){
    if(busy.value||uncertain.value)return;
    target.value=null;reason.value='';error.value='';submitted=null;
  }
  function open(fact){
    if(!props.writable||busy.value||uncertain.value)return;
    const action=()=>{target.value=fact;reason.value='';error.value='';submitted=null;};
    if(props.requestLeave)props.requestLeave(action);else action();
  }
  function close(){
    if(busy.value||uncertain.value)return;
    if(props.requestLeave)props.requestLeave(discard);else discard();
  }
  async function submit(){
    if (!validation.validate()) return;
    if(busy.value||!target.value||!props.writable||(!submitted&&!reason.value.trim()))return;
    submitted ||= {
      operationId:crypto.randomUUID(),expectedVersion:props.detail.taskFlow.taskVersion,
      ledgerId:target.value.ledgerId,companyId:target.value.companyId,
      owners:[{ownerKey:target.value.ownerKey,version:target.value.version}],reason:reason.value.trim(),
    };
    busy.value=true;error.value='';
    try{
      const {item}=await apiPost(`${API}/tasks/${props.task.id}/stock-reservations/cancel`,submitted);
      if(['failed','cancelled'].includes(item.reservationStatus)){
        uncertain.value=false;submitted=null;error.value=item.reservationError||'取消未完成，原预留保持，请重新核对。';return;
      }
      if(item.reservationStatus!=='confirmed'){
        uncertain.value=true;error.value=item.reservationError||'取消结果尚未确认，请使用原请求核对，后台会继续恢复。';return;
      }
      uncertain.value=false;submitted=null;target.value=null;reason.value='';emit('reload');
    }catch(cause){fieldErrors.value=serverFieldErrors(cause);
      uncertain.value=cause.status>=500||cause.status===0||cause.name==='TypeError'||cause.code==='IDEMPOTENCY_CONFLICT';
      if(!uncertain.value)submitted=null;
      error.value=cause.message||'取消失败，已保留原因与原请求。';
    }finally{busy.value=false;}
  }
  return {validation,fieldErrors,target,reason,busy,uncertain,error,dirty,open,close,discard,submit};
}
