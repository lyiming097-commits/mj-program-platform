/** Each read has an explicit scope. No caller infers completeness from cache IDs. */
export function lazyResources(get, list) {
  const previews = runs => Object.fromEntries([...runs].sort((a,b)=>a.runNo-b.runNo).map(run=>[run.taskProductId,run]));
  async function references() {
    const [people,series,suppliers,profiles]=await Promise.all([
      get('access/people'),list('catalogs/series'),list('catalogs/suppliers'),list('catalogs/supplier-profiles'),
    ]);
    return {people,series,suppliers,profiles};
  }
  async function task(taskId) {
    const [record,purchases,production,runs]=await Promise.all([
      get(`tasks/${taskId}`),list('purchases',{taskId}),list('production-tasks',{taskId}),
      list('bom-runs',{taskId,projection:'workbench'}),
    ]);
    if(record.item?.id!==taskId)throw new Error('任务详情返回不完整，请重试。');
    return {tasks:[record.item],purchases,production,previews:previews(runs)};
  }
  async function purchase(lineId) {
    const purchases=await list('purchases',{lineId});
    if(!purchases.length)throw new Error('采购单不存在或无权查看。');
    return {tasks:[],purchases};
  }
  async function inventory(access) {
    if(!access.roles.some(role=>['admin','supervisor','purchaser'].includes(role)))return {};
    const policies=await list('inventory/policies');
    return {policies};
  }
  return {references,task,purchase,inventory};
}
