import {describeQuantities} from '../quantities.js';
import { screenshotFields, screenshotProfile, screenshotValue } from '../../data/finance/screenshotFields.js';
const TITLES = {inbound:'入库单', outbound:'出库单', transfer:'调拨单', requisition:'生产领料单', purchaseReturn:'采购退货单'};
const SIGNATURES = {inbound:['送货人','收货人','质检人','仓库保管'], outbound:['仓库审核','备货人','发货人','领货人'], transfer:['调出经办','运输交接','调入接收','复核'], requisition:['备货人','领料人','发料人','复核'], purchaseReturn:['退货经办','仓库交接','采购接收','供应商签收']};
export function documentPrintData(record, kind) {
  const items = record.items || record.lines || [];
  const headers = ['物料代码','物料名称','规格','单位',kind === 'requisition' ? '需求数量' : '登记数量','实际记账数量','仓库','库位','批次'];
  const posted = line => kind === 'requisition' ? line.actualIssuedQuantity
    : kind === 'purchaseReturn' ? (record.returnType === '入库后退货' && record.status === '已退回' ? line.quantity : 0)
    : kind === 'transfer' ? (record.transferDispatched || record.dispatched ? line.quantity : 0)
    : record.stockPosted ? (kind === 'inbound' && record.purchaseOrderId && record.workflowVersion >= 2 ? line.acceptedQuantity : line.quantity) : 0;
  if (kind === 'transfer') headers.push('调入物料编码','调入物料名称','调入批次','调入仓库','调入库位','实际接收数量');
  const fields = screenshotFields(screenshotProfile(record, kind === 'inbound' ? 'inbound' : 'outbound'), {actual:true});
  const hasSnapshots = fields.some(field=>field.scope==='line' ? items.some(line=>screenshotValue(record,line,field.key)!=='未提供') : screenshotValue(record,null,field.key)!=='未提供');
  return {
    snapshots: hasSnapshots ? { fields, items, values: (line,key) => screenshotValue(record,line,key) } : null,
    title:TITLES[kind], orientation:kind === 'transfer' ? 'landscape' : 'portrait', headers,
    widths:kind === 'transfer' ? [7,9,6,4,6,6,7,6,8,7,8,8,6,6,6] : [10,15,12,5,11,12,12,9,14],
    rows:items.map(line => [line.code || line.materialCode, line.name || line.materialName, line.spec || line.specification, line.unit,
      line.registeredQuantity ?? line.quantity, posted(line), line.warehouseName || record.warehouse || record.from,
      line.location || line.fromLocation || record.location, line.batch || line.batchNo, ...(kind === 'transfer' ? [line.toMaterialCode||line.code||line.materialCode,line.toMaterialName||line.name||line.materialName,line.toBatchNo||'',record.to, line.toLocation||line.toLocationCode,(record.transferReceived||record.received)?line.quantity:'0'] : [])]),
    registered:describeQuantities(items.map(line => ({...line,quantity:line.registeredQuantity ?? line.quantity}))),
    posted:describeQuantities(items.map(line => ({...line,quantity:posted(line)}))), signatures:SIGNATURES[kind],
  };
}
