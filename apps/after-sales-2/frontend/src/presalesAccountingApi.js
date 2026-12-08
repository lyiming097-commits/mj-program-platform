import { apiGet, apiPatch, apiPost, apiFetchRaw } from '@/api';
const root='/api/after-sales-2/presales';
export const accountingApi={
  detail:id=>apiGet(`${root}/projects/${encodeURIComponent(id)}/accounting`),
  update:(id,body)=>apiPatch(`${root}/projects/${encodeURIComponent(id)}/accounting`,body),
  confirm:(id,body)=>apiPost(`${root}/projects/${encodeURIComponent(id)}/accounting/confirm`,body),
  revoke:(id,confirmationId,body)=>apiPost(`${root}/projects/${encodeURIComponent(id)}/accounting/${confirmationId}/revoke`,body),
  report:params=>apiGet(`${root}/accounting/report`,params),
  export:params=>apiFetchRaw(`${root}/accounting/export`,{},params),
};
export function wan(value) {
  if(value===null || value===undefined || value==='')return '未填写';
  const raw=String(value),negative=raw.startsWith('-'),unsigned=raw.replace(/^[+-]/,'');
  if(!/^\d+(?:\.\d{1,2})?$/.test(unsigned))return '未填写';
  const [yuan,fraction='']=unsigned.split('.'),digits=(yuan+fraction.padEnd(2,'0')).replace(/^0+(?=\d)/,'').padStart(7,'0');
  const whole=digits.slice(0,-6).replace(/^0+(?=\d)/,''),part=digits.slice(-6).replace(/0+$/,'');
  return (negative&&/[1-9]/.test(digits)?'-':'')+whole.replace(/\B(?=(\d{3})+(?!\d))/g,',')+(part?'.'+part:'');
}
export const accountingUnavailable=error=>Number(error?.status)===404?'金额核算服务尚未接入。':error?.message || '金额核算读取失败，请重试。';
