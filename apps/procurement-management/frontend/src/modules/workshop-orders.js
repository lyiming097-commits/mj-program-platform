const copy=value=>structuredClone(value);

/** Adapt BOM documents to the same product and part facts used by the prototype. */
export function productionDocuments(task,productId) {
  return (task?.documents||[]).filter(doc=>doc.type==='production'&&!/撤销|作废/.test(doc.status||'')&&
    (!productId||(doc.lines||[]).some(line=>line.productId===productId)));
}

export function addProductionDocumentDetails(task,product,state) {
  const documents=productionDocuments(task,product.id);
  if(!documents.length&&!(!task.prototypeRevision&&task.receivedAt))return;
  const bom=product.bom?.length?product.bom:state.boms?.[product.code]||[];
  if(!product.stockComponentBom)product.stockComponentBom=bom.map(line=>({...copy(line),usage:Number(line.baseQty??line.usage??1)}));
  product.ownProduct ??= product.supply==='make'||product.category==='自制';
  if(!task.prototypeRevision)product.stepIndex=task.receivedAt?Math.max(1,Number(product.stepIndex||0)):0;
  if(!documents.length)return;
  product.stageActionDetails ||= [];
  let detail=product.stageActionDetails.find(detail=>detail.stepId==='purchase'&&detail.action==='车间生产');
  if(!detail){
    detail={stepId:'purchase',action:'车间生产',orderDate:documents[0].createdAt,savedAt:documents[0].createdAt,selectedParts:[]};
    product.stageActionDetails.push(detail);
  }
  detail.selectedParts ||= [];
  for(const doc of documents)for(const line of doc.lines.filter(line=>line.productId===product.id)){
    const existing=detail.selectedParts.find(part=>part.code===line.code&&(!part.unit||part.unit===line.unit));
    if(existing){existing.productionDocumentId=doc.id;continue;}
    detail.selectedParts.push({
      ...copy(bom.find(item=>item.code===line.code)||{}),...copy(line),selected:true,
      demandQty:Number(line.quantity),demandUnit:line.unit,productionDocumentId:doc.id,completedQty:Number(line.completedQty||0),
    });
  }
  const selected=detail.selectedParts.filter(part=>part.selected!==false);
  detail.done=selected.length>0&&selected.every(part=>part.productionDone||part.handoffDone||part.stockCovered);
}

/** Production documents display the same completed and handed-off facts as the workshop. */
export function mergeProductionDocumentExecution(task) {
  for(const doc of productionDocuments(task)){
    for(const line of doc.lines||[]){
      const product=task.products.find(product=>product.id===line.productId);
      const detail=product?.stageActionDetails?.find(detail=>detail.stepId==='purchase'&&detail.action==='车间生产');
      const part=detail?.selectedParts?.find(part=>part.code===line.code&&(!part.unit||part.unit===line.unit)&&
        (!part.productionDocumentId||part.productionDocumentId===doc.id));
      if(!part)continue;
      const done=Boolean(part.productionDone||part.handoffDone||part.handoffAt);
      line.completedQty=Math.max(Number(part.completedQty||0),done?Number(line.quantity):0);
      line.productionDone=done;
      line.handoffDone=Boolean(part.handoffDone||part.handoffAt);
      line.workshopProgress=copy(part.workshopProgress||{});
      if(part.handoffAt)line.handoffAt=part.handoffAt;else delete line.handoffAt;
      const workshops=part.workshops||[];
      if(workshops.length)line.workshop=workshops.join('、');
    }
    if(doc.lines?.length&&doc.lines.every(line=>line.handoffDone))doc.status='已交接';
    else if(doc.lines?.length&&doc.lines.every(line=>line.productionDone))doc.status='生产完成';
    else if(doc.lines?.some(line=>line.completedQty>0||Object.values(line.workshopProgress||{}).some(flow=>flow.records?.length)))doc.status='生产中';
  }
}
