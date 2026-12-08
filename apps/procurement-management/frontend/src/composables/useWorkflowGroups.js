import { computed, ref, watch } from 'vue';

/** Per-tab browser session preferences. Folding never changes the read query. */
export function useWorkflowGroups({state, tab, enabled, rows, result}) {
  const userId=computed(()=>String(state.value.server?.access?.userId||''));
  const scope=computed(()=>JSON.stringify([userId.value,state.value.context.account,tab.value]));
  const storageKey=()=>`procurement-workflow-groups:${scope.value}`;
  const overrides=ref({});
  watch(scope,()=>{
    try{
      const saved=JSON.parse(sessionStorage.getItem(storageKey())||'{}');
      overrides.value=saved&&typeof saved==='object'&&!Array.isArray(saved)?saved:{};
    }catch{overrides.value={};}
  },{immediate:true,flush:'sync'});
  const groups=computed(()=>{
    if(!enabled.value||result.value?.workflowGrouping!=='owner_product')return null;
    const leaves=new Map();
    for(const row of rows.value){
      if(!leaves.has(row.productGroupKey))leaves.set(row.productGroupKey,[]);
      leaves.get(row.productGroupKey).push(row);
    }
    const items=[],owners=new Set(),meta=result.value.groupMeta||{};
    for(const [key,products] of leaves){
      const owner=products[0].ownerGroupKey;
      if(!owners.has(owner)){items.push({...meta[owner],key:owner,rows:[]});owners.add(owner);}
      items.push({...meta[key],key,rows:products});
    }
    return items;
  });
  const collapsed=computed(()=>groups.value?.filter(group=>overrides.value[group.key]??(group.depth===0&&(!group.buyerUserId||group.buyerUserId!==userId.value))).map(group=>group.key)||[]);
  function updateCollapsed(keys){
    const before=new Set(collapsed.value),after=new Set(keys),next={...overrides.value};
    for(const group of groups.value||[])if(before.has(group.key)!==after.has(group.key))next[group.key]=after.has(group.key);
    overrides.value=next;
    try{sessionStorage.setItem(storageKey(),JSON.stringify(next));}catch{/* Preferences remain usable when browser storage is unavailable. */}
  }
  return {groups,collapsed,updateCollapsed,userId};
}
