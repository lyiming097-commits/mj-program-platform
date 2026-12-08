const labels={draft:'草稿',registered:'已登记',void:'已作废',pending:'待核验',verified:'已核验',rejected:'已退回',pool:'待财务处理',running:'处理中',partial:'部分付款',done:'已付款',completed:'已完成',ordered:'已下单',approved:'已审批',withdrawn:'已撤回',returned:'已退回',cancelled:'已取消'};
const fields=[['section','资料类别'],['number','单据编号'],['related','关联单据'],['party','单位 / 收款方'],['date','日期 / 时间'],['amount','金额'],['paid','实付金额'],['reserved','申请占用'],['available','可申请金额'],['status','状态'],['note','说明'],['files','附件']];
const fileNames=rows=>(rows||[]).map(x=>x.filename).join('、');
const normalize=row=>({...row,status:labels[row.status]||row.status||'',files:Array.isArray(row.files)?fileNames(row.files):row.files||''});
/** Export the same authoritative facts shown in a node, with readable headers. */
export function taskFlowExport(kind,{data,purchases=[],expenses=[],checks=[],archive,archiveFiles=[]}){
 const fees=expenses.map(x=>({section:'采购辅助费用',number:x.number,related:x.related,party:x.payeeName,date:x.registeredDate,amount:x.amount,status:x.status,note:[x.category,x.note].filter(Boolean).join('；'),files:x.files}));
 const invoice=(data.invoices||[]).flatMap(x=>[{section:'收票与核验记录',number:x.invoiceNumber,party:x.issuerName,date:x.invoiceDate,amount:x.totalAmount,status:x.status,note:[x.invoiceType,x.note].filter(Boolean).join('；'),files:x.files},...(x.reviews||[]).map(r=>({section:'发票核验历史',number:x.invoiceNumber,party:r.reviewerName,date:r.reviewedAt,status:r.result,note:r.reason}))]);
 const payments=(data.requests||[]).flatMap(x=>[{section:'付款申请',number:x.number,party:x.payeeName,date:x.expectedPaymentDate,amount:x.amount,paid:x.paid,status:x.status,note:x.note,files:x.files},...(x.transactions||[]).map(t=>({section:'实际付款流水',number:t.number,related:x.number,party:x.payeeName,date:t.paymentDate,amount:t.amount,status:t.status||'已登记',note:[t.bankVoucher,t.paymentMethod,t.note].filter(Boolean).join('；')}))]);
 const invoicesSummary=[...purchases.map(x=>({...x,section:'采购单发票汇总',party:x.supplierName,amount:x.netTotal})),...expenses.filter(x=>x.status!=='void').map(x=>({...x,section:'辅费发票汇总',party:x.issuerName}))].map(x=>({...x,status:x.invoiceStatus,note:`已收票 ${x.receivedInvoice}；未收票 ${x.missingInvoice}；已核验 ${x.verifiedInvoice}`}));
 const paymentSummary=[...purchases.map(x=>({...x,section:'采购货款付款',party:x.supplierName,amount:x.netTotal})),...expenses.filter(x=>x.status!=='void').map(x=>({...x,section:'辅费付款',party:x.payeeName}))].map(x=>({...x,status:x.paymentStatus}));
 const docs=(data.documents||[]).map(x=>({section:x.type,number:x.number,note:x.content,status:x.status,files:x.files,date:x.receipt?.asOf}));
 const metrics=data.metrics||{};
 const totals=Object.entries({purchaseTotal:'采购金额',expenseTotal:'采购辅费',totalCost:'采购合计成本',paid:'实付金额',reserved:'申请占用',unpaid:'未付款金额',invoiceReceived:'已收发票',invoiceMissing:'待收发票',invoiceVerified:'已核验'}).map(([key,label])=>({section:'统计',number:label,amount:metrics[key]??''}));
 const archiveRows=[...checks.map(x=>({section:'归档检查',number:x.label,status:x.done?'已完成':'待处理',note:x.detail})),...docs,...fees,...invoice,...payments,...archiveFiles.map(x=>({section:'补充归档附件',files:[x]})),...(archive?[{section:'归档信息',party:archive.archivedByName||archive.archivedByUserId,date:archive.archivedAt,status:archive.status,note:archive.conclusion}]:[])];
 const rows=kind==='expense'?fees:kind==='invoice'?[...invoicesSummary,...invoice]:kind==='payment'?[...paymentSummary,...payments]:archiveRows;
 return{columns:fields.map(([key,label])=>({key,label})),rows:[...totals,...rows].map(normalize)};
}
