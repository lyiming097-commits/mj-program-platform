import { SCREENSHOT_FIELDS } from './screenshotFields.js';
// Only visible screenshot fields are ordered here; action/company columns remain available.
const material = ['code','name','spec','unit','quantity'];
const progress = ['receivedQuantity','pendingQuantity','remainingQuantity'];
const audit = ['sourceApprovalFlag','sourceClosedFlag','sourceVoidFlag','sourcePostedFlag','sourceRedBlue'];
const tail = ['warehouse','location','source','owner','createdByName','sourceCreatedByName','note'];
export const SCREENSHOT_COLUMN_ORDER = {
  purchase: ['date','sourceApprovalFlag','sourceClosedFlag','party','number','type','status','actions','code','name','unit','spec','quantity',...progress,'unitPrice','taxInclusiveUnitPrice','priceTaxTotal','sourceUnitPrice','sourceTaxInclusiveUnitPrice','sourcePriceTaxTotal','unitCost','costAmount','sourceCreatedByName','salespersonName','projectName','note','closedByName','departmentName',...tail],
  production: ['number','sourceDocumentStatus','sourceExecutionStatus','sourceRequisitionStatus','party','status','actions',...material,...progress,'sourceCreatedByName','releasedDate','releasedByName','closedDate','closedByName','date',...tail],
  feeding: ['date','sourceApprovalFlag','departmentName','number','type','status','actions',...material,'costObjectName','costObjectCode','productCode','productName','productSpecification','componentType','unitDosage','standardDosage','lossRate',...progress,'scrapQuantity','plannedIssueDate','unitCost','costAmount','issuerName',...tail],
  outsourced: ['date',...audit,'party','number','outsourcedType','status','actions',...material,'unitPrice',...progress,'productCode','productName','productSpecification',...tail],
  sales: ['date','sourceApprovalFlag','salesMethod','party','departmentName','number','type','status','actions',...material,'source','sourceUnitPrice','sourceAmount','unitCost','costAmount','warehouseReviewFlag','warehouseReviewer','warehouseReviewedAt','sourcePrintCount','printCount',...tail],
  transfer: ['date','number','type','status','actions',...material,'auxiliaryAttribute','auxiliaryUnit','conversionRate','auxiliaryQuantity','plannedUnitPrice','plannedAmount','unitCost','costAmount','lineNote',...tail],
  other: ['date','warehouseReviewFlag','stockPosted','party','departmentName','number','documentCategory','type','status','actions',...material,'auxiliaryAttribute','auxiliaryUnit','conversionRate','auxiliaryQuantity','plannedUnitPrice','plannedAmount','unitCost','costAmount','lineNote',...tail],
};

export function orderScreenshotColumns(columns, profile, configuration = []) {
  const keys = SCREENSHOT_COLUMN_ORDER[profile];
  if (!keys) return columns;
  const order = new Map([...new Set(keys)].map((key,index)=>[key,index]));
  const ordered = columns.slice().sort((a,b)=>(order.get(a.valueKey || a.key) ?? 1000) - (order.get(b.valueKey || b.key) ?? 1000));
  if (!configuration.length) return ordered;
  const defaults=['party','warehouse','quantity','status','source','owner','itemCount',...SCREENSHOT_FIELDS.map(row=>row.key)];
  const current=configuration.slice().sort((a,b)=>(a.order ?? a.sortOrder ?? 0)-(b.order ?? b.sortOrder ?? 0)).map(row=>row.key || row.fieldKey);
  if(current.every((key,index)=>key===defaults.filter(key=>current.includes(key))[index]))return ordered;
  const configured = new Map(configuration.map(row=>[row.key || row.fieldKey, row.order ?? row.sortOrder]));
  const rank=row=>configured.get(row.key) ?? configured.get(row.valueKey || row.key);
  // Keep user order among configurable slots, without moving fixed identity/action columns.
  const movable = ordered.filter(row=>rank(row)!==undefined).sort((a,b)=>rank(a) - rank(b));
  return ordered.map(row=>rank(row)!==undefined ? movable.shift() : row);
}
