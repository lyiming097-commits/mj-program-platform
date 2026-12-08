import { category } from './common.js';

/** Count each warehouse snapshot once; BOM demand must not duplicate stock. */
export function serverInventoryWorkspace(state,materials){
 const requested=new Set(materials.filter(row=>!row.isParent).map(row=>row.server.itemId));
 const rows=state.server.items.filter(item=>requested.has(item.id)).map(item=>{
  const inventory=state.inventory.filter(row=>row.itemId===item.id),lines=materials.filter(row=>row.server.itemId===item.id&&!row.isParent);
  const sum=key=>inventory.reduce((n,row)=>n+Number(row[key]||0),0),demand=lines.reduce((n,row)=>n+row.demand,0),available=sum('available'),shortage=Math.max(0,demand-available);
  return {id:item.id,code:item.code,name:item.name,unit:item.unit,category:category(item.kind),demand,available,pending:sum('pending'),occupied:sum('occupied'),onHand:sum('onHand'),shortage,suggested:shortage,taskIds:[...new Set(lines.map(row=>row.task.id))]};
 });
 return {title:'合并库存',description:'仓储全部公司共享库存，每种物料只统计一次。',hint:state.server.warehouseSummaryError||'可分配库存 = 启用范围的合格现存 − 仓储锁定 − 全部采购账套有效库存计划；待检不参与抵扣。',rows,columns:[['code','物料编码'],['name','物料名称'],['category','类别'],['demand','需求'],['onHand','合格现存'],['occupied','仓储锁定'],['pending','待检'],['available','可分配库存'],['shortage','缺口'],['taskText','关联任务']].map(([key,label])=>({key,label,width:key==='name'?240:150})),metrics:[['库存物料',rows.length],['缺口物料',rows.filter(r=>r.shortage>0).length]]};
}
