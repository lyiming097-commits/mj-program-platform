// A form owns an entity cache; candidate pages never become a complete collection.
export async function loadFormWorkspace(workspace, companyId, props) {
  const {state,load,queries}=workspace;
  state.meta.loaded=false;
  await load(companyId,null,['companies','warehouses'],{ready:false});
  if(companyId && companyId!=='all')await load(companyId,null,['materialCompanyProfiles'],{ready:false});
  const kind=props.sourceKind || ({purchase:'purchase','production-inbound':'production','production-outbound':'production',
    'sales-outbound':'sales','outsourced-inbound':'outsourced'}[props.action]);
  const resources={purchase:'source-documents/purchase-orders',production:'source-documents/production-tasks',
    sales:'source-documents/sales-requests',outsourced:'source-documents/outsourced-orders'};
  let record;
  if(kind && resources[kind]) {
    if(props.record?.id)record=await queries.ensureRecord(kind,props.record.id);
    // Standalone source pickers own a searchable page instead of a snapshot.
  }
  const stockId=props.preset?.stockId || (props.action==='adjust' ? props.record?.id : '');
  if(stockId)await queries.ensureRecord('stock',stockId);
  const materialIds=[...new Set([...(record?.lines || []),...(record?.feedingLines || []),...(props.record?.items || [])].map(row=>row.materialId).filter(Boolean))];
  for(let index=0;index<materialIds.length;index+=200)await queries.candidates('master-data/materials',{ids:materialIds.slice(index,index+200).join(','),pageSize:200});
  if(!materialIds.length && (props.action==='other-inbound' || props.action==='inbound'))await queries.candidates('master-data/materials');
  // Only seed the destinations this draft will use. Other warehouses are
  // searched by their location controls when the user chooses them.
  const allowed=state.warehouses.filter(row=>row.status==='在用' &&
    (!record?.warehouseIds?.length || record.warehouseIds.includes(row.id)));
  const defaults=materialIds.map(id=>state.materials.find(row=>row.id===id)?.defaultWarehouseId);
  const positions=new Set([props.record?.warehouseId,props.preset?.from,props.preset?.to,
    ...defaults.filter(id=>allowed.some(row=>row.id===id))].filter(Boolean));
  if(!positions.size && allowed[0])positions.add(allowed[0].id);
  if(props.action==='transfer') {
    const target=allowed.find(row=>row.id!==[...positions][0]);
    if(target)positions.add(target.id);
  }
  if(!['count','adjust'].includes(props.action) && !props.type)
    await loadDefaultLocations(workspace,[...positions]);
  if(['production-outbound','sales-outbound','other-outbound','outbound','transfer','adjust'].includes(props.action)) {
    if(materialIds.length)await Promise.all(materialIds.map(materialId=>queries.candidates('inventory/balances',{materialId,pageSize:50})));
    else await queries.candidates('inventory/balances',{warehouseId:props.preset?.from || state.warehouses.find(row=>row.status==='在用')?.id,pageSize:50});
  }
  if(props.action==='production-outbound' && props.record?.id)
    await queries.candidates('operations/requisitions',{productionTaskId:props.record.id,pageSize:50});
  const config={movementField:['movementListFields'],parameter:['parameters'],barcodeRule:['barcodeRules']};
  if(config[props.type])await load(companyId,null,config[props.type],{ready:false});
  const master={material:'materials',warehouse:'warehouses',location:'locations',barcodeRule:'barcode-rules'}[props.type];
  if(master && props.record?.id)await queries.candidates('master-data/'+master,{ids:String(props.record.id)});
  if(props.action==='arrival' || props.action==='putaway')await queries.ensureRecord('inbound',props.record.id);
  state.meta.loaded=true;
}

export async function loadDefaultLocations(workspace,warehouseIds) {
  await Promise.all([...new Set(warehouseIds)].filter(Boolean).map(async warehouseId=>{
    const warehouse=workspace.state.warehouses.find(row=>row.id===warehouseId);
    const statuses=['在用','预警',...(['封存库','隔离库'].includes(warehouse?.type)?['锁定']:[])];
    for(const status of statuses) {
      const response=await workspace.queries.candidates('master-data/locations',{warehouseId,status,pageSize:1});
      if(response.items.length)break;
    }
  }));
}
