import { contractGroups } from './contracts.js';

/** Required markers describe a completed contract; drafts may still be incomplete. */
export function contractRequiredErrors(draft, { server = false, participants = false } = {}) {
  const external=draft.server?.contractSource==='supplier_upload';
  const fields = contractGroups(draft).flatMap(([, rows]) => rows.filter(([key, , required]) => required && (!external || ['supplier','code','name','unit','quantity','price','due'].includes(key))));
  if (!external && draft.purpose === '任务采购') fields.push(['taskId', '关联采购任务']);
  if (participants) fields.push(['buyer', '采购负责人'], ['approver', '审批人']);
  const result = Object.fromEntries(fields
    .filter(([key]) => !(server && key === 'number') && !String(draft[key] ?? '').trim())
    .map(([key, label]) => [key, `请填写${label}`]));
  const lineErrors = {};
  for (const line of draft.contractLines || []) {
    if(line.id === draft.server?.lineId)continue;
    const errors = Object.fromEntries(fields.filter(([key])=>['code','name','unit','quantity','price','due'].includes(key)&&!String(line[key]??'').trim()).map(([key,label])=>[key,`请填写${label}`]));
    if(Object.keys(errors).length)lineErrors[line.id]=errors;
  }
  if(Object.keys(lineErrors).length)result.lineErrors=lineErrors;
  return result;
}

