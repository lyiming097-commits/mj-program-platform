import { formatMoney, sumMoney } from './money.js';
export const settlementLabels = {
  supervisor: '待主管审核', pool: '待财务核对', running: '财务已受理', partial: '部分付款', done: '已付清', returned: '已退回', withdrawn: '已撤回', cancelled: '已取消',
  pending: '待核验', verified: '已核验', rejected: '已退回', draft: '草稿', submitted: '已提交', registered: '已登记', company:'公司支付',employee:'员工垫付',purchase:'采购',outsource:'委外',other:'其他进项',void: '已作废',
  payment: '付款单', prepay: '预付单', goods: '货款', expense: '辅费', non_order: '独立款项', reimbursement: '垫付报销',
  pendingCost: '待分摊', confirmed: '已分摊', excluded: '不计入成本', queued: '等待处理', failed: '处理失败',
};
export const label = value => settlementLabels[value] || value || '—';
export function sourceOriginOptions(categories = [], search = '') {
  const values = [...new Set(['采购合同', '委外合同', '辅费登记', ...categories.filter(value => typeof value === 'string' && value)])];
  const keyword = search.trim().toLowerCase();
  return values.filter(value => value.toLowerCase().includes(keyword)).map(value => ({ value, label: value }));
}
export function settlementSourceQuery(kind, params) {
  if (kind !== 'sources') return params;
  let headers;
  try { headers = JSON.parse(params.headerFilters || '{}'); } catch { return params; }
  // The source column displays individual expense categories. Its aggregate
  // choice uses the existing source-type filter for both reads and exports.
  if (headers?.origin !== '辅费登记') return params;
  const { origin, ...remaining } = headers;
  return { ...params, sourceType: 'expense', headerFilters: JSON.stringify(remaining) };
}
export const money = value => value == null ? '—' : formatMoney(value);
export const allocationMethods = [['amount', '金额'], ['quantity', '数量'], ['weight', '重量'], ['volume', '体积'], ['price', '价格'], ['manual', '手动'], ['equal', '平均']].map(([value, label]) => ({ value, label }));
export const date = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
export function settlementCommand(body = {}, version) {
  return { ...body, flowVersion: 3, operationId: body.operationId || crypto.randomUUID(), ...(version == null ? {} : { expectedVersion: Number(version) }) };
}
export function readSettlementLocation(search = '') {
  const url = new URLSearchParams(search), number = key => Math.max(1, Number(url.get(key)) || 1);
  return { section: url.get('section') || 'sources', queue: url.get('queue') || 'all', search: url.get('search') || '', month: url.get('month') === 'all' ? '' : url.get('month') || date().slice(0,7),
    headerFilters: url.get('headerFilters') || '{}', status: url.get('status') || '', issuer: url.get('issuer') || '', category: url.get('category') || '', payee: url.get('payee') || '',
    page: number('page'), pageSize: [20, 50, 100].includes(Number(url.get('pageSize'))) ? Number(url.get('pageSize')) : 20,
    dateType: url.get('dateType') || '', dateFrom: url.get('dateFrom') || '', dateTo: url.get('dateTo') || '',
    record: url.get('record') || '', recordType: url.get('recordType') || '' };
}
export function paymentSeed(ledgerId = '') {
  return { ledgerId, flowVersion: 3, paymentFormVersion: 1, suggestedCashAccountId: null, submissionMaterials: { evidenceTypes: [], warehouseNo: '', acceptanceInfo: '', attachmentIds: [] }, attachmentDraftId: null, kind: 'non_order', scenario: 'payable', documentType: 'payment', documentDate: date(), accountingUnit: '', accountingSubject: '2241', project: '', purpose: '',
    supplierName: '', payeeName: '', bankName: '', bankAccount: '', amount: '0.000000', expectedPaymentDate: date(), paymentMethod: '银行转账', settlementText: '',
    supervisorUserId: '', currency: 'CNY', exchangeRate: '1', exchangeType:'fixed', invoiceRequiredLater: false, invoiceLaterReason: '', invoiceOwnerUserId: '', invoiceDueDate: null,
    note: '', lines: [], invoiceUsages: [], operationId: crypto.randomUUID() };
}
export const sumAmounts = lines => sumMoney(lines.map(row => row.amount));

export const columns = {
  sources: [['number','单据编号',225],['origin','来源单据',115],['supplierName','收款对象',270],['buyerUserId','经办人',104],['netTotal','单据金额',115],['reserved','已申请金额',115],['available','待申请金额',115],['terms','结算约定',245],['invoiceStatus','发票状态',104]],
  requests: [['number','单据编号',300],['kind','来源单据',110],['payeeName','收款对象',235],['purpose','付款摘要',260],['note','项目用途',140],['requesterUserId','申请人',100],['amount','申请金额',130],['paid','已支付',130],['remainingAmount','待支付',130],['expectedPaymentDate','预计付款日期',140],['status','申请状态',190],['invoiceStatus','发票状态',210],['project','所属项目',190]],
  expenses: [['number','辅费单号',200],['payeeName','收款对象',200],['ownerUserId','负责人',110],['category','辅费类型',130],['registeredDate','登记日期',130],['amount','费用总额',140],['businessTypes','关联业务',110],['sourceNumbers','订单编号',220],['productNames','关联产品',280],['fundingMethod','付款方式',120],['settlementText','结算约定',160],['invoiceStatus','发票状态',140],['costStatus','分摊状态',140]],
  invoices: [['issuerName','开票方',330],['buyerName','受票方',190],['invoiceNumber','发票号码',210],['invoiceType','发票类型',210],['baseAmount','发票全额',145],['taxAmount','税额',135],['totalAmount','价税合计',145],['invoiceDate','开票日期',150],['purpose','项目用途',175],['businessCategory','归属业务',165],['sourceNumbers','来源单据编号',230],['originalComplete','发票状态',155],['status','财务核对',180]],
  drafts: [['number','草稿编号',220],['ledgerName','公司账套',160],['kind','业务类型',110],['payeeName','收款方',180],['amount','金额',130],['expectedPaymentDate','期望付款',130],['status','状态',110]],
  'missing-invoices': [['number','订单编号',255],['issuerName','开票方',250],['amount','业务金额',150],['missingInvoice','待补票金额',150],['buyerUserId','责任人／预计补票',230],['sourceType','归属业务',160]],
  advances: [['number','垫付编号',200],['ledgerName','公司账套',160],['employeeName','垫付人',130],['supplierName','供应商',170],['paidDate','垫付日期',130],['amount','垫付金额',130],['paid','已报销',130],['reserved','申请占用',130],['available','待报销余额',130]],
};
export const moneyFields = new Set(['netTotal','amount','available','reserved','businessBalance','paid','baseAmount','taxAmount','totalAmount','allocationTotal','missingInvoice','remainingAmount']);

export const exportDateOptions = view => ({
  sources: [['created_at','来源创建／登记日期']],
  'missing-invoices': [['created_at','来源创建／登记日期']],
  requests: [['document_date','单据日期'],['requested_date','申请日期'],['expected_payment_date','期望付款日期']],
  expenses: [['registered_date','登记日期'],['occurred_date','发生日期'],['planned_date','计划付款日期']],
  invoices: [['invoice_date','开票日期'],['created_at','登记日期']],
  drafts: [['created_at','创建日期'],['expected_payment_date','期望付款日期']],
  advances: [['paid_date','垫付日期'],['created_at','登记日期']],
  'cost-history': [['created_at','分摊记录日期']],
}[view] || []).map(([value,label]) => ({value,label}));
