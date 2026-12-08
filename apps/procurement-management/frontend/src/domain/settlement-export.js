import { label, materialLabels, purposeLabels } from './settlement-presentation.js';

const columns = headers => headers.map(([key, title]) => ({ key, label: title }));
const links = row => (row.allocations || []).map(link =>
  `${link.purchaseNumber || link.expenseNumber || link.taskNumber}：${link.amount}`).join('；');

export function settlementExport(tab, { purchases = [], invoices = [], expenses = [], people = [] }) {
  if (tab === 'inputInvoice') return {
    name: '迈杰进项发票',
    columns: columns([['issuerName','开票方'],['invoiceNumber','发票号码'],['invoiceDate','开票日期'],
      ['invoiceType','发票类型'],['totalAmount','价税合计'],['purpose','用途'],['links','归属采购订单 / 辅费'],
      ['materialStatus','资料状态'],['status','财务核对'],['originals','原件'],['note','备注']]),
    rows: invoices.map(row => ({...row, purpose:purposeLabels[row.purpose], links:links(row),
      materialStatus:materialLabels[row.materialStatus], status:label(row.status),
      originals:(row.files || []).map(file => file.filename).join('；')})),
  };
  if (tab === 'auxiliaryFees') return {
    name: '迈杰采购辅助费用',
    columns: columns([['number','费用编号'],['category','类别'],['issuerName','服务商 / 开票方'],
      ['payeeName','实际收款方'],['registeredDate','登记日期'],['amount','总额'],['links','关联采购单 / 分摊'],
      ['paid','已付'],['reserved','申请中'],['available','可申请'],['invoiceStatus','发票资料'],['note','备注']]),
    rows: expenses.map(row => ({...row, links:links(row), invoiceStatus:row.invoiceComplete?'发票齐全':'待收票 / 补原件'})),
  };
  return {
    name: '迈杰采购付款台账',
    columns: columns([['sourceOrderNo','订单编号'],['sourceCustomer','客户'],['number','采购单编号'],
      ['content','采购内容'],['supplierName','供应商'],['buyer','采购人员'],['arrivalStatus','到货情况'],
      ['total','采购金额'],['paid','已支付'],['reserved','申请中'],['available','可申请金额'],
      ['paymentStatus','支付状态'],['invoicePending','待补发票'],['sourceOriginType','采购单来源'],
      ['sourceResponsible','需求部门 / 负责人'],['sourceOrderName','来源订单名称']]),
    rows: purchases.map(row => ({...row,
      buyer:people.find(person => person.userId === row.buyerUserId)?.name || row.buyerUserId,
      paymentStatus:Number(row.unpaid)<=0?'已支付':'待支付', invoicePending:Number(row.missingInvoice)>0?'是':'否',
      sourceResponsible:row.sourceDepartment || row.sourceOwner})),
  };
}
