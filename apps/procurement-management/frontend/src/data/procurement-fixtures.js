import { migrateState } from './migrate-state.js';
import { prototypeTasks,prototypeInventory,prototypePurchases,prototypeBoms,procurementHistory } from './prototype-data.js';
import { sourcingTasks,sourcingBoms,materialInventory } from './sourcing-data.js';
import { libraryProducts } from '../domain/product-series.js';
export { createEmptyState } from './procurement-state.js';
// Prototype acceptance fixtures only; never imported by the runtime entrypoint.
export const prototypeAccounts = [
 {value:'mj',label:'杭州迈杰教育科技有限公司',short:'迈杰教育'},
 {value:'bn',label:'杭州宝诺智能科技有限公司',short:'宝诺智能'},
 {value:'zhixue',label:'杭州智学未来科技有限公司',short:'智学未来'},
 {value:'youxue',label:'浙江优学时代教育装备有限公司',short:'优学时代'},
 {value:'dechang',label:'杭州德昌视讯科技有限公司',short:'德昌视讯'},
 {value:'defeng',label:'杭州德峰智能科技有限公司',short:'德峰智能'},
];
export function createProcurementState(){
 const tasks=[...prototypeTasks(),...sourcingTasks()];
 const state=migrateState({version:5,context:{account:'mj',role:'admin'},tasks,inventory:prototypeInventory(),purchases:prototypePurchases(),boms:{...prototypeBoms(tasks),...sourcingBoms()},materialInventory,stockDemands:[],table:null,sequence:1});
 state.supplierHistory=structuredClone(procurementHistory);
 return state;
}
export const productCatalog=[...new Map([...libraryProducts,...prototypeTasks().flatMap(t=>t.products.map(p=>({code:p.code,name:p.name,model:p.model,unit:p.unit,price:p.price,category:p.category,custom:p.custom,productSeries:p.productSeries,ownProduct:p.ownProduct})))].filter(p=>p.code).map(p=>[p.code,p])).values()];
