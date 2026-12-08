// Generated initialization; source declaration order is significant.
export function initialize(ctx) {
ctx.closeoutFinanceStorageKey = 'mj-procurement-closeout-finance-v22';
ctx.closeoutFinanceSource = 'integrated-closeout';
ctx.window.mjProcurementCloseoutSnapshot = (orderId, contracts) => {
  const keys = new Set(contracts.map(contract => contract.key)), numbers = new Set(contracts.map(contract => contract.number).filter(Boolean));
  const matches = allocation => allocation.orderId === orderId || numbers.has(allocation.orderId) || keys.has(allocation.sourceKey)
    || allocation.rowKey===`task:${orderId}` || allocation.rowKey?.startsWith('contract:')&&keys.has(allocation.rowKey.slice(9));
  const data = {
    expenses:ctx.purchaseExpenseTasks.filter(ctx.purchaseExpenseTaskInCurrentAccount).filter(record => record.status !== 'void').flatMap(record => {
      const allocations=(record.allocations || []).filter(matches);if(!allocations.length)return [];
      const amount=allocations.reduce((sum,item)=>sum+Number(item.amount || 0),0),first=allocations[0];
      return [{...record,amount,fullAmount:record.amount,allocations,sourceKey:first.sourceKey || (first.rowKey?.startsWith('contract:')?first.rowKey.slice(9):''),
        contractNumber:first.contractNumber || contracts.find(contract=>first.rowKey===`contract:${contract.key}`)?.number,
        number:record.id,date:record.registeredAt || first.time || record.createdAt}];
    }),
    invoices:ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).filter(record => record.status !== 'void').flatMap(record => {
      const allocations=record.links?.map(link=>{const key=link.rowKey?.startsWith('contract:')?link.rowKey.slice(9):'',contract=contracts.find(item=>item.key===key);return {...link,
        orderId:link.rowKey?.startsWith('order:')?link.rowKey.slice(6):'',sourceKey:key,contractNumber:contract?.number,contractVersion:record.contractVersion};}) || record.allocations || [];
      const audit=typeof ctx.fmInvoiceAudit==='function'?ctx.fmInvoiceAudit(record):'',verified=record.status==='verified'||audit==='财务已核对'||(!record.status&&typeof ctx.fmInvoiceAudit!=='function');
      return allocations.filter(matches).map(item=>({...record,files:record.originalFiles || record.files || [],amount:Number(item.amount || 0),sourceKey:item.sourceKey,
        contractNumber:item.contractNumber,contractVersion:item.contractVersion,number:record.invoiceNo,date:record.invoiceDate,verified,status:verified?'verified':record.status || 'pending'}));
    }),
    payments:ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).filter(record => record.sourceType === 'integrated-purchase' && keys.has(record.sourceKey))
      .map(record => ({...record,number:record.voucher || record.id,date:record.paymentDate})),
    requests:ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).filter(record => record.sourceType === 'integrated-purchase' && keys.has(record.sourceKey)),
  };
  const expenseMatches=record=>data.expenses.some(expense=>record.expenseId===expense.id&&expense.allocations.some(link=>link.rowKey===record.expenseRowKey));
  data.expenseRequests=ctx.paymentState.requests.filter(ctx.purchaseRecordInCurrentAccount).filter(expenseMatches);
  data.expensePayments=ctx.paymentState.records.filter(ctx.purchaseRecordInCurrentAccount).filter(expenseMatches).map(record=>({...record,number:record.voucher || record.id,date:record.paymentDate}));
  data.expenseInvoices=ctx.purchaseInvoiceRecords.filter(ctx.purchaseInvoiceRecordInCurrentAccount).filter(record=>record.status!=='void').flatMap(record=>{
    const audit=typeof ctx.fmInvoiceAudit==='function'?ctx.fmInvoiceAudit(record):'',verified=record.status==='verified'||audit==='财务已核对';
    return (record.links || []).filter(link=>link.kind==='expense').flatMap(link=>{
      const expense=data.expenses.find(item=>item.id===link.expenseId);if(!expense)return [];
      const amount=Math.round(Number(link.amount)*expense.amount/Number(expense.fullAmount)*100)/100;
      return [{...record,expenseId:expense.id,files:record.originalFiles || record.files || [],amount,sourceKey:'',contractNumber:expense.contractNumber,
        number:record.invoiceNo,date:record.invoiceDate,verified,status:verified?'verified':record.status || 'pending'}];
    });
  });
  return structuredClone(data);
};
ctx.window.mjProcurementCloseoutFinance = {settings:ctx.closeoutFinanceSettings,expense:ctx.closeoutFinanceExpense,invoice:ctx.closeoutFinanceInvoice,
  review:ctx.closeoutFinanceReview,void:ctx.closeoutFinanceVoid,readFiles:ctx.ppReadAttachments};
ctx.window.mjProcurementPayments.open = key => {
  const row = ctx.ppAllRows().find(item => item.sourceKey === key);
  if (!row) throw new Error('当前帐套中没有该采购单，请核对公司帐套和采购单。');
  ctx.activeModule='payment';ctx.paymentState.tab='order';ctx.ppView.query=row.contractNumber;ctx.render();ctx.openProcurementPaymentApplication(row.rowKey);
};
ctx.window.mjProcurementPayments.history = key => {
  const row=ctx.ppAllRows().find(item => item.sourceKey === key);if(!row)throw new Error('当前帐套中没有该采购单。');
  ctx.activeModule='payment';ctx.paymentState.tab='order';ctx.ppView.query=row.contractNumber;ctx.render();ctx.ppOpenHistory(row.rowKey);
};
ctx.window.mjProcurementPayments.openExpense=(orderId,id)=>{
  const context=ctx.closeoutFinanceContext(orderId,true),expense=ctx.purchaseExpenseTasks.find(item=>item.id===id&&item.status!=='void'&&ctx.purchaseRecordInCurrentAccount(item));
  if(!expense)throw new Error('辅费不存在或不属于当前帐套。');
  const rows=ctx.ppAllRows(),link=expense.allocations.find(link=>rows.some(row=>row.rowKey===link.rowKey&&row.orderId===orderId&&row.canApply)&&ctx.fmExpenseSummary(expense,link.rowKey).available>0);
  if(!link)throw new Error('仅对应采购人员可申请未付辅费，请核对采购单审批及费用分摊。');
  ctx.activeModule='payment';ctx.paymentState.tab='order';ctx.render();ctx.openProcurementPaymentApplication(link.rowKey);
  if(ctx.ppDraft) {
    ctx.ppDraft.amount='0';ctx.ppDraft.expenseDrafts={[id]:{amount:ctx.fmExpenseSummary(expense,link.rowKey).available,account:expense.account,bank:expense.bank,
      settlement:expense.settlement,monthDays:expense.monthDays || 30,paymentMethod:expense.paymentMethod,invoiceIds:ctx.fmInvoicesFor(`expense:${id}`).filter(ctx.fmInvoiceReady).map(invoice=>invoice.id)}};
    ctx.ppRenderApplication();
  }
};
ctx.window.mjProcurementPayments.process = id => {
  if (!['finance','manager'].includes(ctx.selectedRole)) throw new Error('付款由财务人员处理。');
  const request=ctx.paymentState.requests.find(item => item.id===id && ['integrated-purchase','procurement-expense'].includes(item.sourceType) && ctx.purchaseRecordInCurrentAccount(item));
  if(!request)throw new Error('付款申请不存在或不属于当前帐套。');
  ctx.activeModule='payment';ctx.paymentState.tab='order';ctx.ppView.query=request.sourceSnapshot?.contractNumber || '';ctx.render();
  if(request.status==='pool')ctx.startPaymentTasks([id]);
  if(request.status==='running')ctx.openPaymentTaskModal(id);
};
}
