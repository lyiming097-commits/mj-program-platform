import { allocateMoney, moneyUnits, unitsText } from './money.js';
export function splitExpenseAmount(amount, rows, mode='amount') {
 const key=({amount:'total',quantity:'quantity',weight:'weight'})[mode];
 if (!rows.length) throw new Error('先填费用金额并勾选采购单。');
 const weights=rows.map(row=>row[key]);
 if(weights.some(value=>{try{return moneyUnits(value)<=0n;}catch{return true;}})) throw new Error('所选采购单缺少有效数量或重量，请补齐后分摊，或手动填写。');
 return allocateMoney(amount,weights);
}
export function paymentInvoiceOptions(invoices,target){
 return invoices.filter(row=>row.status==='verified'&&(row.allocations||[]).some(allocation=>(target.expense?allocation.expenseId:allocation.purchaseOrderId)===target.id&&moneyUnits(allocation.availableEvidence||'0')>0n));
}
export function paymentEvidence(invoices,target,amount,scenario,options={}){
 if(scenario==='prepay')return [];
 let remaining=moneyUnits(amount);
 const usages=[];
 for(const invoice of paymentInvoiceOptions(invoices,target).filter(row=>!options.ids||options.ids.includes(row.id))){
  for(const allocation of invoice.allocations||[]){
   if((target.expense?allocation.expenseId:allocation.purchaseOrderId)!==target.id)continue;
   const available=moneyUnits(allocation.availableEvidence||'0'); const share=remaining<available?remaining:available;
   if(share>0){usages.push({invoiceAllocationId:allocation.id,requestLineNo:1,amount:unitsText(share)});remaining-=share;}
  }
 }
 if(remaining>0&&!options.allowLater)throw new Error('已核验发票的可用额度不足，请先登记并核验发票后申请付款');
 return usages;
}

export function flowPaymentRequests(body,target,data){
 const make=(values,source)=>{
  if(!['prepay','payable'].includes(values.scenario))throw new Error('请选择应付款或预付款');
  const advance=values.scenario==='prepay';
  return {...Object.fromEntries(['operationId','ledgerId','kind','scenario','purchaseOrderId','expenseId','supplierName','payeeName','bankName','bankAccount','expectedPaymentDate','paymentMethod','settlementText','note'].map(key=>[key,values[key]])),
   invoiceUsages:paymentEvidence(data.invoices||[],source,values.amount,advance?'prepay':values.scenario,{ids:values.invoiceIds,allowLater:values.invoiceRequiredLater}),
   invoiceRequiredLater:values.invoiceRequiredLater||advance,invoiceDueDate:values.invoiceDueDate||null,invoiceOwnerUserId:values.invoiceOwnerUserId||'',monthlyDays:values.monthlyDays?Number(values.monthlyDays):null,resubmissionOf:values.resubmissionOf||null,
   amount:String(values.amount),lines:[source.expense?{expenseId:source.id,amount:String(values.amount)}:{purchaseOrderId:source.id,...(source.contractVersionId?{contractVersionId:source.contractVersionId}:{}),amount:String(values.amount)}]};
 };
 const requests=moneyUnits(body.amount||'0')>0n?[make(body,target)]:[];
 for(const extra of body.additionalExpenses||[]){
  const source=(data.expenses||[]).find(row=>row.id===extra.id);
  if(!source)throw new Error('辅费数据已变化，请重新加载后核对');
  requests.push(make({...body,...extra,kind:'expense',scenario:'payable',purchaseOrderId:null,expenseId:extra.id,supplierName:source.issuerName,invoiceRequiredLater:extra.invoiceRequiredLater,resubmissionOf:null},{...source,expense:true}));
 }
 if(!requests.length)throw new Error('请填写付款金额或选择辅费');
 return requests;
}
