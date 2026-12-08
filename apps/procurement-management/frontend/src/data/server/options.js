import { ROLES,BUYERS,SUPPLIERS } from '../../domain/constants.js';
export function peopleOptions(state,businessOnly=false){
 if(!state?.server)return businessOnly?BUYERS:ROLES.map(r=>r.name);
 return state.server.people.employees.filter(p=>!businessOnly||p.roles.some(value=>['admin','supervisor','purchaser'].includes(value))).map(p=>({value:p.userId,label:p.name,searchText:[p.userId,p.pinyin,p.pinyinInitials].filter(Boolean).join(' ')}));
}
export function supplierOptions(state, profiles = false, ledgerId = state?.context?.account) {
 if (!state?.server) return SUPPLIERS;
 const data = state.server;
 const scoped = data.access?.features?.supplierCompanyDirectory === true;
 const subject = scoped && data.ledgers.find(row => row.id === ledgerId)?.subjectId;
 const suppliers = data.suppliers.filter(row => !scoped || (subject && row.companySubjectId === subject && !row.directoryDisabled));
 if (!profiles) return suppliers.map(row => ({value:row.name,label:row.name,searchText:row.code}));
 const byId = new Map(suppliers.map(row => [row.id, row]));
 return data.profiles.filter(row => row.cooperationStatus === '合作中' && (!scoped || byId.has(row.supplierId)))
  .map(row => ({value:row.id,label:byId.get(row.supplierId)?.name || row.supplierId,searchText:byId.get(row.supplierId)?.code}));
}

// Historical assignees remain displayable; only current approvers are selectable.
export function approverOptions(state, historicalId = '', historicalName = '') {
 const eligible = peopleOptions(state, true).filter(option => {
  if (!state?.server) return ROLES.some(role => role.name === option && ['admin', 'supervisor'].includes(role.value));
  return state.server.people.employees.find(person => person.userId === option.value)?.roles?.some(role => ['admin', 'supervisor'].includes(role));
 });
 if (state?.server && historicalId && !eligible.some(option => option.value === historicalId)) {
  const name = state.server.people.employees.find(person => person.userId === historicalId)?.name || historicalName || historicalId;
  eligible.push({value:historicalId,label:`${name}（历史指定）`,disabled:true});
 }
 return eligible;
}
