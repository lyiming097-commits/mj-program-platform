import { formatDecimal } from './stock-quantity.js';
import { sumMoney, moneyInputText } from './money.js';
const common=()=>({operationId:crypto.randomUUID(),note:''});
export function settlementDraft(type,target={},row=null,settings={}) {
  const draft = draftValues(type,target,row,settings);
  for (const key of ['amount','totalAmount','baseAmount','taxAmount']) {
    if (draft[key] != null) draft[key] = moneyInputText(draft[key]);
  }
  if (draft.taxRate != null) draft.taxRate = formatDecimal(draft.taxRate, String(draft.taxRate));
  return draft;
}
function draftValues(type,target,row,settings) {
  const base=common(), method=settings.paymentMethods?.[0]||'';
  if(type==='invoice')return {...base,invoiceNumber:'',invoiceCode:'',issuerTaxNumber:'',issuerSupplierId:'',issuerName:target.issuerName||target.supplierName||'',invoiceDate:'',invoiceType:settings.invoiceTypes?.[0]||'',purpose:target.expense?'expense':'goods',entryMode:target.entryMode||'manual',totalAmount:'',taxRate:'0',baseAmount:'0.000000',taxAmount:'0.000000',...(row||{}),invoiceLinks:(row?.allocations||[]).map(link=>({key:`${link.expenseId?'expense':'order'}:${link.expenseId||link.purchaseOrderId}`,purchaseOrderId:link.purchaseOrderId||null,expenseId:link.expenseId||null,amount:moneyInputText(link.amount),auto:false}))};
  if(type==='expense')return {...base,category:settings.purchaseExpenseCategories?.[0]||'',issuerName:'',payeeName:'',amount:'',registeredDate:'',bankName:'',bankAccount:'',settlementText:'现付',monthlyDays:'',paymentMethod:method,invoiceLater:false,invoiceLaterReason:'',invoiceDueDate:'',invoiceOwnerUserId:'',...(row||{}),allocations:(row?.allocations||[]).map(link=>({purchaseOrderId:link.purchaseOrderId||null,taskId:link.taskId||null,amount:moneyInputText(link.amount),auto:false}))};
  if(type==='payment')return {...base,additionalExpenses:[],invoiceIds:row?.invoiceIds||[],invoiceRequiredLater:false,invoiceDueDate:target.invoiceDueDate||'',invoiceOwnerUserId:target.invoiceOwnerUserId||'',settlementText:target.settlementText||'现付',monthlyDays:target.monthlyDays||'',kind:target.expense?'expense':'goods',purchaseOrderId:target.expense?null:target.id,expenseId:target.expense?target.id:null,supplierName:target.supplierName||target.issuerName||'',payeeName:target.payeeName||target.supplierName||'',bankName:target.bankName||'',bankAccount:target.bankAccount||'',amount:target.available||'',expectedPaymentDate:'',paymentMethod:target.paymentMethod||method,...(row?Object.fromEntries(['payeeName','bankName','bankAccount','amount','expectedPaymentDate','paymentMethod','settlementText','monthlyDays','note','invoiceRequiredLater','invoiceDueDate','invoiceOwnerUserId'].map(key=>[key,row[key]])):{}),scenario:row?.scenario==='staged'?'':row?.scenario||'payable',resubmissionOf:row?.id||null};
  if(type==='independent')return {...base,supplierName:'',payeeName:'',bankName:'',bankAccount:'',amount:'',expectedPaymentDate:'',paymentMethod:method,settlementText:'现付',monthlyDays:'',subject:'',invoiceRequiredLater:false,invoiceDueDate:'',invoiceOwnerUserId:'',...(row||{}),subject:row?.linesSnapshot?.[0]?.subject||''};
  if(type==='independentResubmit')return {...settlementDraft('independent',target,row,settings),operationId:base.operationId,lines:row.lines.map(line=>({subject:line.nonOrderSubject,amount:moneyInputText(line.amount)})),resubmissionOf:row.id};
  if(type==='policy')return {...base,...target.policy,retentionReleaseDate:target.policy?.retentionReleaseDate||'',contractDueDate:target.policy?.contractDueDate||'',monthlyDays:target.policy?.monthlyDays||''};
  if(type==='adjustment')return {...base,kind:'return_deduction',amount:'',returnRequestId:'',agreementReceiptId:'',reference:'',reason:'',redInvoiceDueDate:''};
  if(type==='refund')return {...base,amount:target.refund,receivedDate:'',bankReference:''};
  if(type==='red')return {...base,reference:row.redInvoiceReference||''};
  if(type==='pay'||type==='correct')return {...base,amount:type==='correct'?row.amount:row.remainingAmount,paymentDate:type==='correct'?row.paymentDate:'',paymentMethod:row.paymentMethod||method,bankVoucher:type==='correct'?row.bankVoucher:'',correctionReason:''};
  if(type==='review')return {...base,result:'verified',reason:''};
  if(type==='provide')return {...base,invoiceIds:[]};
  if(type==='expenseInvoices')return {...base,items:(target.invoices||[]).map(invoice=>{
    const source=target.invoiceCandidates.find(row=>row.id===invoice.id);
    return {invoiceId:invoice.id,expectedVersion:Number(source.version),amount:sumMoney((source.allocations||[]).filter(link=>link.expenseId===target.id).map(link=>link.amount))};
  })};
  return {...base,reason:''};
}
export const editorTitles={invoice:'登记进项发票',expense:'登记采购辅助费用',expenseInvoices:'关联辅费发票',payment:'申请付款',independent:'独立款项草稿',independentResubmit:'修改重提独立款项',policy:'结算约定',adjustment:'登记应付扣减',refund:'登记退款到账',red:'补充红字 / 折让凭据',pay:'登记实际付款',correct:'更正付款流水',review:'财务核验发票',accept:'核对 / 受理付款申请',withdraw:'撤回付款申请',return:'退回付款申请',provide:'提供 / 补发票',cancelDraft:'取消独立款项草稿',submitDraft:'提交独立款项'};
export function pick(source, keys) {return Object.fromEntries(keys.map(key=>[key,source[key]]));}
