import { apiGet, apiPost, apiPut, apiFetchRaw, apiUpload } from '../api.js';
import { API } from './server/common.js';
const uploads=new WeakMap();
const base=`${API}/supplier-relations/return-controls`;
export const returnControlsGateway={
  list:(params,options)=>apiGet(base,params,options).then(r=>r.item),
  detail:(id,options)=>apiGet(`${base}/${id}`,{},options).then(r=>r.item),
  options:(params,options)=>apiGet(`${base}/filter-options`,params,options).then(r=>r.item),
  save:(id,body)=> (id?apiPut(`${base}/${id}`,body):apiPost(base,body)).then(r=>r.item),
  followup:(id,body)=>apiPost(`${base}/${id}/${body.kind==='close'?'close':'followups'}`,body).then(r=>r.item),
  export:(params,options)=>apiFetchRaw(`${base}/export`,{},params,options).then(r=>r.blob()),
  people:options=>apiGet(`${API}/access/people`,{},options),
  upload:(id,file,version)=>{let operationId=uploads.get(file);if(!operationId){operationId=crypto.randomUUID();uploads.set(file,operationId);}const form=new FormData();form.append('operationId',operationId);for(const [key,value] of Object.entries({objectType:'supplier-agreement',objectId:id,expectedVersion:String(version)}))form.append(key,value);form.append('file',file,file.name);return apiUpload(`${API}/attachments/`,form);},
  file:async(id,inline=false)=>{const response=await apiFetchRaw(`${API}/attachments/${id}`,{},{...(inline?{inline:'1'}:{})});return response.blob();},
};
