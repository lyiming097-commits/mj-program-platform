import { inject, provide, reactive, readonly } from "vue";
import { apiGet, apiPost, apiPatch, apiDelete } from "@/api.js";
import { createWarehouseApi } from "@/api/warehouseApi.js";
import { createWarehouseGateway, companyWorkspaceDomain } from "./warehouseGateway.js";
import { loadFormWorkspace } from './formWorkspace.js';

const gateway=createWarehouseGateway(createWarehouseApi({apiGet,apiPost,apiPatch,apiDelete}),reactive);
const WORKSPACE=Symbol("warehouse-workspace");
export function useWarehouseStore() { const current=inject(WORKSPACE,gateway); return {state:readonly(current.state),actions:current.actions,queries:current.queries,load:current.load}; }
export function createCompanyWorkspace(parent) {
  const scoped=createWarehouseGateway(createWarehouseApi({apiGet,apiPost,apiPatch,apiDelete}),reactive,(requests,scope)=>parent.load(undefined,requests,scope),()=>parent.state.meta.companyId === "all");
  provide(WORKSPACE,scoped);
  return {state:readonly(scoped.state),actions:scoped.actions,queries:scoped.queries,load:scoped.load,loadDomain:(companyId,props)=>loadFormWorkspace(scoped,companyId,props),clear:scoped.clear};
}
export const loadWarehouseWorkspace=(companyId,page="overview")=>gateway.load(companyId,null,page);
export const clearWarehouseWorkspace=()=>gateway.clear();
