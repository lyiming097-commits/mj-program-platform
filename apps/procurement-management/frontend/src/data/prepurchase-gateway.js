import {apiGet,apiPost,apiFetchRaw} from '../api.js';
import {API} from './server/common.js';
const query=params=>new URLSearchParams(Object.entries(params).filter(([,v])=>v!==''&&v!=null));
export const prePurchaseGateway={
  list:(params,made=false)=>apiGet(`${API}/purchases/${made?'made':'pre-purchases'}?${query(params)}`),
  filterOptions:(params,made=false)=>apiGet(`${API}/purchases/${made?'made':'pre-purchases'}/filter-options?${query(params)}`),
  detail:id=>apiGet(`${API}/purchases/pre-purchases/${id}`),
  transfer:(id,data)=>apiPost(`${API}/purchases/pre-purchases/${id}/transfer`,data),
  adjust:(id,data)=>apiPost(`${API}/purchases/pre-purchases/${id}`,data),
  preview:data=>apiPost(`${API}/purchases/making/preview`,data),
  make:data=>apiPost(`${API}/purchases/making/confirm`,data),
  order:id=>apiGet(`${API}/purchases/${id}`),
  cancelOptions:id=>apiGet(`${API}/purchases/${id}/cancel-made`),
  cancel:(id,data)=>apiPost(`${API}/purchases/${id}/cancel-made`,data),
  async export(params,made=false){const response=await apiFetchRaw(`${API}/purchases/${made?'made':'pre-purchases'}/export?${query(params)}`);return response.blob();},
};
