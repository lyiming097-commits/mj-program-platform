import { apiGet, apiPost } from '../api.js';
import { API, integrationError } from './server/common.js';

export function createWorkshopGateway(transport={get:apiGet,post:apiPost}) {
  const read=(path,params,options)=>transport.get(`${API}/${path}`,params,options);
  return {
    read,
    async all(path,params={},options={}) {
      const items=[];let page=1,result;
      do {result=await read(path,{...params,page,pageSize:100},options);if(options.signal?.aborted)throw new DOMException('请求已取消','AbortError');items.push(...result.items);page++;} while(page<=result.totalPages);
      return items;
    },
    async send(path,body) {
      try {return (await transport.post(`${API}/${path}`,body)).item;}
      catch(error){throw integrationError(error);}
    },
  };
}

export const workshopLabels={sheet:'钣金车间',wood:'木工车间',assembly:'装配车间'};
export const statusLabels={pending:'待生产',scheduled:'待生产',running:'生产中',done:'完工待交接',handed_off:'交接完毕',draft:'草稿',issued:'已下发',pending_send:'待发送',pending_receipt:'待回传',partial_receipt:'部分回执',received:'已收到回执'};
export const commandId=()=>crypto.randomUUID();
export const localDateTime=(date=new Date())=>new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
