import { createEmptyState } from '../procurement-state.js';
import { projectTasks } from './tasks.js';
import { projectPurchases } from './purchases.js';
import { projectInventory } from './inventory.js';
import { serverTableConfig } from './table.js';
import { resolveLedgerScope } from '../../domain/ledger-context.js';

export function serverState(data,previous,urlAccount){
 const state=createEmptyState();
 const preference=data.preferences.find(p=>p.workspace==='purchase-tasks');
 const roles=data.access.roles;
 state.server={...data,preference};
 const preferenceAccount=preference?.configuration?.ledgerId===null
  ? 'all'
  : preference?.configuration?.ledgerId;
 const account=resolveLedgerScope(data.ledgers,urlAccount,preferenceAccount);
 state.context={account,roles,userId:data.access.userId,userName:data.people.employees.find(p=>p.userId===data.access.userId)?.name||data.access.userId};
 state.tasks=projectTasks(data);state.purchases=projectPurchases(data);state.inventory=projectInventory(data,state.context.account);
 for(const task of state.tasks){
  const orders=data.production.filter(o=>o.taskId===task.id);
  task.documents=orders.map(o=>({id:o.id,type:'production',status:o.status,lines:o.lines.map(l=>({...l,id:l.id,code:l.itemCode,name:l.itemName,quantity:l.quantity,unit:l.unit,stored:l.qualifiedQuantity,completedQty:l.completedQuantity}))}));
  if(task.sourceType==='备库需求')state.stockDemands.push({id:task.server.demand.id,taskId:task.id,accountId:task.accountId,status:task.server.demand.status});
 }
 state.table=serverTableConfig(preference?.configuration.table);
 return state;
}

/** Intake commands return the complete updated task, including its sources. */
export function replaceServerTask(state,task){
 if(!task||!['sources','products','assignments','reviews'].every(key=>Array.isArray(task[key])))return null;
 // Source returns may invalidate sibling tasks. Refresh their server signatures
 // and statuses through the normal reload when a source is shared.
 if(!task.sources.every(source=>source.taskIds?.length===1&&source.taskIds[0]===task.id))return null;
 const sources=new Map(task.sources.map(source=>[source.id,source]));
 const server={...state.server,
  tasks:state.server.tasks.map(row=>row.id===task.id?task:row),
  demands:state.server.demands.map(row=>sources.get(row.id)||row),
 };
 const affected=server.tasks.filter(row=>row.id===task.id||row.sources.some(source=>sources.has(source.id)));
 const projected=new Map(projectTasks({...server,tasks:affected}).map(row=>[row.id,row]));
 return {...state,server,tasks:state.tasks.map(row=>projected.has(row.id)?{...projected.get(row.id),documents:row.documents}:row),
  stockDemands:state.stockDemands.map(row=>sources.has(row.id)?{...row,status:sources.get(row.id).status}:row),
 };
}

/** A pending reassignment can remove the last product in a user's read scope. */
export function removeServerTask(state,taskId){
 const exclusiveSources=new Set((state.server.tasks.find(row=>row.id===taskId)?.sources||[])
  .filter(source=>source.taskIds?.length===1&&source.taskIds[0]===taskId).map(source=>source.id));
 const server={...state.server,tasks:state.server.tasks.filter(row=>row.id!==taskId),
  demands:state.server.demands.filter(row=>!exclusiveSources.has(row.id))};
 return {...state,server,tasks:state.tasks.filter(row=>row.id!==taskId),stockDemands:state.stockDemands.filter(row=>row.taskId!==taskId)};
}

/** Technical flags change the task version but not its source or BOM facts. */
export function updateServerTaskVersion(state,taskId,version){
 if(version==null||!state.server?.tasks.some(task=>task.id===taskId))return null;
 const nextVersion=String(version);
 const previous=String(state.server.tasks.find(task=>task.id===taskId).version);
 if(/^\d+$/.test(previous)&&/^\d+$/.test(nextVersion)&&BigInt(nextVersion)<BigInt(previous))return null;
 return {...state,
  server:{...state.server,tasks:state.server.tasks.map(task=>task.id===taskId?{...task,version:nextVersion}:task)},
  tasks:state.tasks.map(task=>task.id===taskId?{...task,server:{...task.server,version:nextVersion}}:task),
 };
}

/** Contract autosave already receives the committed order; no workbench reload. */
export function replaceServerPurchase(state,purchase){
 if(!purchase?.id||!Array.isArray(purchase.lines))throw new Error('合同保存响应不完整，请重新加载并核对。');
 const existing=state.server.purchases.some(row=>row.id===purchase.id);
 const server={...state.server,purchases:existing?state.server.purchases.map(row=>row.id===purchase.id?purchase:row):[purchase,...state.server.purchases]};
 const projected=projectPurchases({...server,purchases:[purchase]});
 const index=state.purchases.findIndex(row=>row.server?.id===purchase.id);
 const purchases=state.purchases.filter(row=>row.server?.id!==purchase.id);
 purchases.splice(Math.max(index,0),0,...projected);
 return {...state,server,purchases};
}
