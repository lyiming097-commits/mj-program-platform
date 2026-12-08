import { computed, onBeforeUnmount, provide, ref, watch } from "vue";
import { createCompanyWorkspace, useWarehouseStore } from "@/data/warehouseStore.js";
import { provideSearchSelectScope } from './useSearchSelectScope.js';

export const COMPANY_FORM_SCOPE = Symbol("warehouse-company-form-scope");

// Forms load their own company snapshot without replacing the aggregate behind them.
export function useCompanyWorkspace(props, emit) {
  const parent=useWarehouseStore();
  if (props.action==="scan" || ['company','material','materialCategory'].includes(props.type)) return {...parent,bindGuard:()=>{}};
  const workspace=createCompanyWorkspace(parent);
  provideSearchSelectScope(()=>[workspace.state.meta.companyId]);
  const selected=ref("");
  const loading=ref(false);
  const error=ref("");
  const confirmOpen=ref(false);
  let pending="",request=0,guard={};
  const guardRevision = ref(0);
  watch(() => [loading.value, workspace.state.workingCount, guardRevision.value, Boolean(guard.busy?.value)],
    () => emit('busy-change', loading.value || workspace.state.workingCount > 0 || Boolean(guard.busy?.value)), { flush: 'sync' });
  const companyFromRecord=()=>props.record?.companyId || parent.state.stock.find(row=>row.id===props.preset?.stockId)?.companyId;
  const locked=computed(()=>Boolean(companyFromRecord()));
  async function apply(companyId) {
    const sequence=++request;
    selected.value=companyId;loading.value=true;error.value="";
    emit("busy-change",true);
    try { await workspace.loadDomain(companyId, props); }
    catch(reason) { if(sequence===request)error.value=reason.message || "公司资料加载失败"; }
    finally { if(sequence===request){loading.value=false;emit("busy-change",false);} }
  }
  function select(input) {
    const value=String(input?.target?.value ?? input ?? "");
    if(loading.value || guard.busy?.value || locked.value || value===selected.value)return;
    if(guard.dirty?.value){pending=value;confirmOpen.value=true;return;}
    apply(value);
  }
  function confirm() {
    confirmOpen.value=false;guard.reset?.();apply(pending);pending="";
  }
  const scope={selected,loading,error,confirmOpen,locked,companies:computed(()=>parent.state.companies),ready:computed(()=>Boolean(selected.value) && workspace.state.meta.loaded && !loading.value && !error.value),select,confirm,cancel:()=>{confirmOpen.value=false;pending="";},retry:()=>apply(selected.value)};
  provide(COMPANY_FORM_SCOPE,scope);
  watch(()=>props.open,open=>{
    if(!open)return;
    const value=companyFromRecord() || parent.state.meta.companyId;
    if(value && value!=="all")apply(String(value));
    else { selected.value=""; workspace.clear(); }
  },{immediate:true});
  onBeforeUnmount(()=>{request+=1;workspace.clear();});
  return {...workspace,companyScope:scope,bindGuard:(next)=>{guard=next;guardRevision.value++;}};
}
