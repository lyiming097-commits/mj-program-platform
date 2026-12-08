import {sourceProgressStatus, movementColumns, movementColumnValue} from "./movementColumns.js";
import { movementMatchesFilters } from "./movementSelectors.js";
import {sortMovements} from "./movementSorting.js";
import {receivingEligibility} from "./receivingEligibility.js";
import {activeProductionRequisition, productionFeedingEligibility} from "./productionFeedingEligibility.js";
import {productionReceiptStatus} from "./receivingProgress.js";
import {sourceVisible, salesEligibility} from './sourceAdmission.js';
import { screenshotExportColumns, screenshotValue } from './finance/screenshotFields.js';
import {withTransferExport} from './transferExport.js';
import {transferNextAction} from './operationFlow.js';

export const SOURCE_TABS = Object.freeze({
  inbound: [{id:"all",label:"全部来源"},{id:"purchase",label:"采购订单"},{id:"outsourced",label:"委外订单"},{id:"production",label:"生产任务单"},{id:"other",label:"其他入库"}],
  outbound: [{id:"all",label:"全部来源"},{id:"sales",label:"销售订单"},{id:"production",label:"生产任务单"},{id:"transfer",label:"调拨单"},{id:"other",label:"其他出库"}],
});
export const SOURCE_ACTIONS = Object.freeze({inbound:{purchase:"purchase",outsourced:"outsourced-inbound",production:"production-inbound",other:"other-inbound"},outbound:{sales:"sales-outbound",production:"production-outbound",transfer:"transfer",other:"other-outbound"}});

export function movementSources(state, kind, tab="all", filters=null, sort="date-desc") {
  const normalize=(rows,sourceType,type,items,party,status)=>rows.filter(row=>
    ['other','transfer'].includes(sourceType)||sourceVisible(state,sourceType,row,kind)).map(row=>({...row,
    sourceType, sourceKey:`${sourceType}:${row.id}`, type, source:row.number,
    party:party(row),target:party(row),status:status(row),items:items(row),
    quantity:items(row).reduce((n,line)=>n+Number(line.quantity||0),0),
    ...(kind==='inbound'&&['purchase','outsourced','production'].includes(sourceType)
      ? receivingEligibility(state,sourceType,row)
      : kind==='outbound'&&sourceType==='production'
        ? productionFeedingEligibility(state,row,{requisition:activeProductionRequisition(state,row.id)})
        : sourceType==='sales' ? salesEligibility(state,row)
        : sourceType==='transfer' ? {canWork:Boolean(transferNextAction(row)),disabledReason:row.disabledReason||(!transferNextAction(row)?'当前调拨已无可办理步骤':'')}
        : {canWork:row.sourceValid!==false&&!row.closedDate&&!row.sourceClosedFlag&&(sourceType==='sales'?(row.deliveryPushes||[]).some(push=>push.sourceValid&&!['已出库','已完成'].includes(push.status)):sourceType==='other'||sourceType==='transfer'||items(row).some(line=>Number(line.progress?.remaining??line.quantity)>0))}),
  }));
  const sources=kind==="inbound" ? [
    ...normalize(state.purchaseOrders||[],"purchase","采购入库",r=>r.lines||[],r=>r.supplier,sourceProgressStatus),
    ...normalize(state.outsourcedOrders||[],"outsourced","委外入库",r=>r.lines||[],r=>r.supplier,sourceProgressStatus),
    ...normalize(state.productionTasks||[],"production","生产完工入库",r=>r.lines||[],r=>r.workshop,r=>productionReceiptStatus(state,r)),
    ...normalize((state.inbound||[]).filter(r=>!r.purchaseOrderId&&!r.productionTaskId&&!r.outsourcedOrderId),"other","其他入库",r=>r.items||[],r=>r.party,r=>r.status),
  ] : [
    ...normalize(state.salesRequests||[],"sales","销售出库",r=>r.lines||[],r=>r.customer,r=>r.warehouseStatus),
    ...normalize(state.productionTasks||[],"production","生产领料",r=>r.feedingLines||[],r=>r.workshop,r=>state.productionRequisitions?.find(doc=>doc.taskId===r.id&&doc.status!=='已出库')?.status||r.sourceRequisitionStatus||"待领料"),
    ...normalize(state.transfers||[],"transfer","仓间调拨出库",r=>r.items||[],r=>r.to,r=>r.status),
    ...normalize((state.outbound||[]).filter(r=>!r.salesRequestId&&!r.productionTaskId&&!r.transferOrderId),"other","其他出库",r=>r.items||[],r=>r.target,r=>r.status),
  ];
  return sortMovements(sources.filter(r=>(tab==="all"?r.sourceType!=="other":r.sourceType===tab)&&(!filters||movementMatchesFilters(kind,r,{...filters,warehouse:""}))&&(!filters?.warehouse||r.warehouseId===filters.warehouse||(r.warehouseIds||[]).includes(filters.warehouse)||r.items.some(line=>state.materials?.find(material=>material.id===line.materialId)?.defaultWarehouseId===filters.warehouse))),sort);
}

export function actualMovementRecords(state, kind, tab="all", filters=null, sort="date-desc") {
  const inScope=id=>!id||!state.meta?.companyId||state.meta.companyId==='all'||String(id)===state.meta.companyId;
  const transfers = kind === "outbound" ? (state.transfers || []).filter(row => (row.transferDispatched || row.dispatched)&&inScope(row.companyId)).map(row => ({
    ...row, kind:"transfer", recordKey:`transfer:${row.id}`, transferOrderId:row.id,
    transferStatus:row.status, status:"已出库", type:"仓间调拨出库", stockPosted:true,
    warehouseId:row.fromWarehouseId, warehouse:row.from, source:row.number, target:row.to, party:row.to,
    items:(row.items || []).map(line => ({...line,warehouseId:row.fromWarehouseId,warehouseName:row.from,location:line.fromLocation})),
  })) : (state.transfers||[]).filter(row=>row.crossCompany&&(row.transferReceived||row.received)&&inScope(row.toCompanyId)).map(row=>({
    ...row,kind:'transfer',recordKey:`transfer-in:${row.id}`,transferOrderId:row.id,transferStatus:row.status,
    status:'已完成',type:'调拨入库',stockPosted:true,movementDirection:'inbound',
    companyId:row.toCompanyId,companyCode:row.toCompanyCode,companyName:row.toCompanyName,
    warehouseId:row.toWarehouseId,warehouse:row.to,source:row.number,party:row.from,
    items:(row.items||[]).map(line=>({...line,materialId:line.toMaterialId,code:line.toMaterialCode,name:line.toMaterialName,
      spec:line.toSpecification,unit:line.toUnit,lotId:line.toLotId,batch:line.toBatchNo,
      warehouseId:row.toWarehouseId,warehouseName:row.to,location:line.toLocation})),
  }));
  const transferIds = new Set((state.transfers||[]).map(row => String(row.id)));
  const records = (state[kind] || []).filter(row => !row.transferOrderId || !transferIds.has(String(row.transferOrderId)))
    .map(row => ({...row,kind,recordKey:`${kind}:${row.id}`}));
  return sortMovements([...records,...transfers].filter(row => (
    tab === "all" || tab === "purchase" && row.purchaseOrderId || tab === "production" && row.productionTaskId
    || tab === "sales" && row.salesRequestId || tab === "outsourced" && row.outsourcedOrderId
    || tab === "transfer" && row.transferOrderId
    || tab === "other" && !row.purchaseOrderId && !row.productionTaskId && !row.salesRequestId && !row.transferOrderId && !row.outsourcedOrderId
  ) && (!filters || movementMatchesFilters(kind,row,filters))),sort);
}

export function sourceRecords(state,kind,source) {
  if(!source)return [];
  const field={purchase:"purchaseOrderId",production:"productionTaskId",sales:"salesRequestId",outsourced:"outsourcedOrderId",transfer:"transferOrderId"}[source.sourceType];
  return actualMovementRecords(state,kind).filter(row=>field?String(row[field])===String(source.id):String(row.id)===String(source.id));
}

export function productionReturnIssues(state, source) {
  return (state.outbound || []).filter(row => {
    if (row.type !== "生产领料" || !row.stockPosted) return false;
    if (!source) return true;
    if (source.sourceType === "production") return row.productionTaskId === source.id;
    if (source.kind === "outbound") return row.id === source.id;
    return false;
  });
}

function configuredExport(rows,kind,options,actual) {
  const columns=movementColumns(options.fields,kind,{sourceType:options.sourceType,actual,expanded:true,configuration:options.configuration}).filter(row=>row.key!=='actions');
  return withTransferExport({headers:['公司编码','公司名称',...columns.map(row=>row.label)],rows:rows.flatMap(row=>(row.items?.length?row.items:[{}]).map(line=>[
    row.companyCode,row.companyName,...columns.map(column=>column.key==='number'?row.number:movementColumnValue(kind,row,line,column.valueKey||column.key)),
  ]))},rows);
}

export function sourceExport(rows, kind, options=null) {
  if(options?.fields)return configuredExport(rows,kind,options,false);
  const extra = screenshotExportColumns(rows, kind);
  const partyLabel = kind === 'outbound' ? '去向' : '往来方';
  return withTransferExport({headers:["公司编码","公司名称","来源单号","业务类型","日期",partyLabel,"状态","物料编码","物料名称","规格","单位","需求数量","累计已办","剩余数量",...extra.map(field=>field.label)],rows:rows.flatMap(row=>((row.items||[]).length?row.items:[{}]).map(line=>[
    row.companyCode,row.companyName,row.number,row.type,row.date,row.party||row.target,row.status,line.code,line.name,line.spec,line.unit,line.quantity,
    line.progress?.received??line.progress?.issued??"未提供",line.progress?.remaining??"未提供",...extra.map(field=>screenshotValue(row,line,field.key)),
  ]))},rows);
}

export function movementExport(rows, kind, options=null) {
  if(options?.fields)return configuredExport(rows,kind,options,true);
  const extra = screenshotExportColumns(rows, kind, true);
  const partyLabel = kind === 'outbound' ? '去向' : '往来方';
  return withTransferExport({headers:["公司编码","公司名称","单据号","来源单据","业务类型","业务日期",partyLabel,"状态","仓库","物料编码","物料名称","规格","单位","登记数量","实收数量","合格数量","不合格数量","库位","批次",...extra.map(field=>field.label)],rows:rows.flatMap(row=>(row.items?.length?row.items:[{}]).map(line=>[
    row.companyCode,row.companyName,row.number,row.source,row.type,row.date,row.party||row.target,row.status,line.warehouseName||row.warehouse,line.code,line.name,line.spec,line.unit,line.registeredQuantity??line.quantity,line.actualQuantity??line.quantity,line.acceptedQuantity??"未提供",line.rejectedQuantity??"未提供",line.location,line.batch,...extra.map(field=>screenshotValue(row,line,field.key)),
  ]))},rows);
}
