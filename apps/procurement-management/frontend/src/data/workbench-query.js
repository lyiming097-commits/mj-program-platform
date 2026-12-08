import { tableFields } from '../domain/progress-table.js';

/** Display-only preferences never trigger reads; free-text changes are debounced. */
export function workbenchQueryKeys(request) {
  const table=request.table||{};
  const value={...request,table:{customFields:table.customFields||[],views:(table.views||[]).map(view=>({
    id:view.id,rules:view.rules,match:view.match,columnFilters:view.columnFilters,groups:view.groups,sorts:view.sorts,
  }))}};
  const textFields=new Set(request.mode==='workflow'?['taskId','customer','code','name']:
    tableFields(table).filter(field=>field.type==='text').map(field=>field.key));
  const withoutText=filters=>Object.fromEntries(Object.entries(filters||{}).filter(([key,value])=>!(textFields.has(key)&&typeof value==='string')));
  const onlyText=filters=>Object.fromEntries(Object.entries(filters||{}).filter(([key,value])=>textFields.has(key)&&typeof value==='string'));
  return {query:JSON.stringify(value),text:JSON.stringify([value.q,onlyText(value.filters),value.table.views.map(view=>onlyText(view.columnFilters))]),
    nonText:JSON.stringify({...value,page:1,q:'',filters:withoutText(value.filters),
    table:{...value.table,views:value.table.views.map(view=>({...view,columnFilters:withoutText(view.columnFilters)}))}})};
}
