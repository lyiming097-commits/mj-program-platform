export function mergeWorkshopExecution(product,targets) {
  if(!targets?.length)return;
  product.execution ||= {targets:[]};
  for(const facts of targets){
    const target=product.execution.targets.find(item=>item.id===facts.id);
    if(!target)continue;
    target.finished=structuredClone(facts.finished);
    target.kit=structuredClone(facts.kit);
  }
}
