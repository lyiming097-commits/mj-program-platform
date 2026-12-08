import { formatMoney, sumMoney } from './money.js';
export const statusLabels = {
  pool:'待财务核对', running:'财务已受理', partial:'部分付款', done:'已付清',
  withdrawn:'已撤回', returned:'财务退回', cancelled:'已取消', draft:'草稿', submitted:'已提交',
  pending:'待核验', verified:'已核验', rejected:'退回补充', registered:'已登记', void:'已作废',
};
export const materialLabels = {unconfirmed:'待确认信息',missing_original:'待补原件',unlinked:'待关联',partial:'部分关联',linked:'已关联',void:'已作废'};
export const purposeLabels = {goods:'货款',expense:'辅费',mixed:'货款与辅费',non_order:'独立款项'};
export const adjustmentLabels = {return_deduction:'退货扣减',price_discount:'价格折让',agreement_credit:'货款抵扣'};
export const money = value => `¥${formatMoney(value || '0')}`;
export const sum = (rows,key) => sumMoney(rows.map(row => row[key]));
export const label = value => statusLabels[value] || value || '—';
export const purchaseColumns = [
  {key:'number',label:'来源订单 / 采购单',width:185}, {key:'content',label:'采购内容 / 供应商',width:230},
  {key:'arrivalStatus',label:'到货状态',width:140}, {key:'total',label:'合同金额',width:130},
  {key:'paid',label:'已付 / 申请中',width:130}, {key:'unpaid',label:'未付货款',width:120},
  {key:'available',label:'当前可申请',width:130}, {key:'settlementText',label:'结算 / 异常',width:170},
];
export const requestColumns = [
  {key:'number',label:'申请 / 来源采购单',width:195}, {key:'payeeName',label:'收款方 / 申请人',width:190},
  {key:'amount',label:'申请金额',width:125}, {key:'paid',label:'已付 / 剩余',width:135},
  {key:'expectedPaymentDate',label:'期望付款 / 补票',width:180}, {key:'status',label:'申请状态',width:165},
];
export const invoiceColumns = [
  {key:'issuerName',label:'开票方 / 发票号码',width:240}, {key:'invoiceDate',label:'日期 / 类型',width:175},
  {key:'totalAmount',label:'价税合计',width:145}, {key:'purpose',label:'用途',width:100},
  {key:'allocations',label:'归属采购订单 / 辅费',width:240}, {key:'materialStatus',label:'资料状态',width:125},
  {key:'status',label:'财务核对',width:135},
];
export const expenseColumns = [
  {key:'number',label:'辅费编号 / 类别',width:205}, {key:'payeeName',label:'实际收款方',width:220},
  {key:'allocations',label:'关联采购单 / 分摊',width:240}, {key:'amount',label:'总额',width:120},
  {key:'paid',label:'已付 / 申请中',width:140}, {key:'available',label:'可申请',width:120},
  {key:'invoices',label:'发票 / 财务核对',width:230},
];
export function searchRows(rows, query, fields) {
  const words=query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  return rows.filter(row=>words.every(word=>fields.map(key=>String(row[key]||'')).join(' ').toLocaleLowerCase().includes(word)));
}
export function searchDocuments(rows, query, purchases) {
  const orders=new Map(purchases.map(row=>[row.id,row]));
  const enriched=rows.map(row=>({...row,relatedSearch:(row.allocations||[]).map(link=>{
    const order=orders.get(link.purchaseOrderId);
    return [link.purchaseNumber,link.expenseNumber,link.taskNumber,order?.sourceOrderNo,order?.content,order?.supplierName].filter(Boolean).join(' ');
  }).join(' ')}));
  return searchRows(enriched,query,['invoiceNumber','invoiceCode','number','category','issuerName','payeeName','note','relatedSearch']);
}
