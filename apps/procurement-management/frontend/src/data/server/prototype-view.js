/** Historical display facts supplied explicitly by the backend seed importer. */
export function prototypeTaskView(task,raw){
 const original=raw.prototypeView;
 if(!original)return task;
 const source=structuredClone(original.source);
 source.items=(source.items||[]).map(item=>({...item,id:task.products[original.products.findIndex(p=>p.id===item.id)]?.id||item.id}));
 const {buyer: _legacyBuyer, owner: _legacyOwner, ...historical}=structuredClone(original);
 return {...historical,...task,prototypeId:original.id,
  source:{...task.source,...source,purchaseRequest:task.source.purchaseRequest},
  sourceType:original.sourceType,date:original.date,receivedAt:raw.receivedAt,
  sales:original.sales||original.source.sales||'',
  products:task.products.map((product,index)=>{
   const sample=original.products[index];
   return {...structuredClone(sample),...product,prototypeId:sample.id,
    category:sample.category,purchaser:raw.assignments.find(a=>a.taskProductId===product.id)?.purchaserName||product.purchaser||'',
    bom:structuredClone(sample.bom||[])};
  }),
 };
}

export function prototypePurchaseView(purchase,order){
 const original=order.prototypeView;
 if(!original)return purchase;
 return {...structuredClone(original),...purchase,buyer:original.buyer,
  category:original.category,taskLabel:original.taskLabel||original.task||'',
  actualDate:purchase.collaboration?purchase.actualDate:original.actualDate||'',
  inspection:purchase.collaboration?purchase.inspection:original.inspection,
 };
}
