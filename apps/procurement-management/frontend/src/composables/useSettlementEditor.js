import { sumMoney, subtractMoney, moneyUnits, unitsText } from '../domain/money.js';
import { recordLedger, requireOperationLedger, singleLedger } from '../domain/operation-ledger.js';
import { createValidationGate } from '../validation/validation-gate.js';
import { serverFieldErrors } from '../domain/form-validation.js';
import { computed, nextTick, ref } from 'vue';
import { settlementDraft, editorTitles, pick } from '../domain/settlement-editor.js';
import { flowPaymentRequests, paymentEvidence } from '../domain/task-flow-settlement.js';
import { useProcurementToast } from './useProcurementToast.js';
import { canUseBusiness, canApprove } from '../domain/access.js';

export function useSettlementEditor(ws,{requestLeave,onSaved}={}) {
  const feedback=useProcurementToast();
  const validation = createValidationGate();
  const form=ref(null),draft=ref({}),files=ref([]),error=ref(''),fieldErrors=ref({}),busy=ref(false),locked=ref(false),baseline=ref('');
  let saved=null,uploaded=0,openGeneration=0;
  const ledgerId=computed(()=>form.value?.ownerLedger||draft.value.ledgerId||'');
  const ledgerLinked=computed(()=>Boolean(draft.value.invoiceLinks?.length||draft.value.allocations?.length||draft.value.additionalExpenses?.length||draft.value.items?.length));
  function clearLedgerLinks(){for(const key of ['invoiceLinks','allocations','additionalExpenses','items','invoiceIds'])if(key in draft.value)draft.value[key]=[];}
  function candidates(){
    if(!form.value)return;
    for(const key of ['purchases','expenses','invoices'])form.value[key]=ws[key].value.filter(row=>recordLedger(row)===ledgerId.value);
  }
  function changeLedger(value){if(busy.value||locked.value||form.value?.ownerLedger)return;draft.value.ledgerId=value;draft.value.operationId=crypto.randomUUID();candidates();}
  async function original(type,target,row){
    const g=ws.gateway;
    if(target.id){
      const extra={expense:target.expense,entryMode:target.entryMode};
      const detail=(await (target.expense||type==='expenseInvoices'?g.expenseDetail(target.id):g.purchaseDetail(target.id))).item;
      target={...(detail.summary||detail),policy:detail.policy||detail.summary?.policy||detail.policy,creditCandidates:detail.creditCandidates||target.creditCandidates,...extra};
      if(type==='red'){row=detail.adjustments?.find(item=>item.id===row.id);if(!row)throw new Error('扣减记录已变化，请重新打开');return {target,row};}
    }
    if(row){
      if(type==='correct'){
        const parent=(await g.requestDetail(row.requestId)).item;
        row=parent.transactions?.find(item=>item.id===row.id);
        if(!row)throw new Error('付款流水已变化，请重新打开');
      }else{
        const read=type==='invoice'||type==='review'?g.invoiceDetail:type==='expense'||type==='expenseApproval'?g.expenseDetail:['independent','submitDraft','cancelDraft'].includes(type)?g.draftDetail:g.requestDetail;
        row=(await read(row.id)).item;
      }
    }
    return {target,row};
  }
  async function uploadSavedFiles(kind,records){
    const jobs=records.flatMap(record=>files.value.map((file,index)=>({record,file,version:Number(record.version||1)+index})));
    for(const job of jobs.slice(uploaded)){await ws.gateway.uploadOriginal(kind,job.record.id,job.file,job.version);uploaded++;}
  }
  const dirty=computed(()=>Boolean(form.value&&(JSON.stringify(draft.value)!==baseline.value||files.value.length||locked.value)));
  function discard(){if(busy.value)return;openGeneration++;form.value=null;files.value=[];error.value='';fieldErrors.value={};saved=null;uploaded=0;locked.value=false;}
  function close(){if(busy.value)return;if(requestLeave)requestLeave(discard,{dirty:dirty.value,discard});else discard();}
  const approvalTypes = new Set(['review', 'expenseApproval', 'accept', 'return']);
  function approvalAllowed(type) {
    if (!approvalTypes.has(type) || canApprove(ws.state.value)) return true;
    error.value='需要应用管理员或采购主管审批权限';
    feedback.error(error.value);
    return false;
  }
  async function open(type,target={},row=null) {
    if(busy.value)return;
    const begin=async()=>{
      if(!approvalAllowed(type))return;
      const current=++openGeneration,scope=ws.account.value;
      try{{({target,row}=await original(type,target,row));if(current!==openGeneration||scope!==ws.account.value)return;}}
      catch(cause){feedback.error(cause.message||'无法确认单据归属，请重试');return;}
      const ownerLedger=(recordLedger(row)||recordLedger(target));
      saved=null;uploaded=0;files.value=[];error.value='';fieldErrors.value={};locked.value=false;
      form.value={type,target,row,ownerLedger,allowCandidateDetails:true,evidenceLocked:type==='invoice'&&Boolean(row?.usedForPayment),canConfirmContract:canUseBusiness(ws.state.value),paymentLocked:Boolean(row?.paymentLocked),identityLocked:Boolean(row?.identityLocked),title:editorTitles[type]||({selectPayment:'申请付款',expenseApproval:'审批先付后票'})[type],purchases:ws.purchases.value,expenses:ws.expenses.value,invoices:ws.invoices.value};
      draft.value=settlementDraft(type,type==='expenseInvoices'?{...target,invoiceCandidates:ws.invoices.value}:target,row,ws.settings.value);
      draft.value.ledgerId=ownerLedger||(ws.account.value==='all'?'':ws.account.value);
      candidates();
      if(type==='invoice'&&row){
        const restore=(items,key)=>items.map(item=>({...item,missingInvoice:sumMoney([item.missingInvoice,...(row.allocations||[]).filter(link=>link[key]===item.id).map(link=>link.amount)])}));
        form.value.purchases=restore(ws.purchases.value.filter(item=>!ownerLedger||recordLedger(item)===ownerLedger),'purchaseOrderId');
        form.value.expenses=restore(ws.expenses.value.filter(item=>!ownerLedger||recordLedger(item)===ownerLedger),'expenseId');
      }
      if(type==='invoice'&&target.id&&!row){draft.value.invoiceLinks=[{key:`${target.expense?'expense':'order'}:${target.id}`,expenseId:target.expense?target.id:null,purchaseOrderId:target.expense?null:target.id,amount:target.missingInvoice||'',auto:true}];}
      if(type==='invoice'&&row)form.value.title=row.usedForPayment?'查看 / 补充发票原件':'查看 / 编辑发票关联';
      if(type==='expense'&&row)form.value.title='查看 / 编辑采购辅助费用';
      await nextTick();baseline.value=JSON.stringify(draft.value);
    };
    if(form.value&&dirty.value&&requestLeave)requestLeave(()=>void begin(),{dirty:true,discard});else await begin();
  }
  async function submit() {
    if (!validation.validate()) return;
    if(busy.value||!form.value||!ws.writable.value||!approvalAllowed(form.value.type))return;
    busy.value=true;error.value='';fieldErrors.value={};
    const {type,target,row}=form.value,body={...draft.value,ledgerId:(ledgerId.value)};
    if('amount' in body)body.amount=String(body.amount);
    try{
      {
        requireOperationLedger(ws.state.value,body.ledgerId);
        const records=[target,row].filter(record=>recordLedger(record));
        for(const link of [...(body.invoiceLinks||[]),...(body.allocations||[])]){
          const id=link.purchaseOrderId||link.expenseId;
          if(id){const record=(link.expenseId?ws.expenses.value:ws.purchases.value).find(item=>item.id===id);if(!record)throw new Error('关联明细已变化，请重新选择');records.push(record);}
        }
        for(const id of body.additionalExpenses||[]){const record=ws.expenses.value.find(item=>item.id===(id.id||id));if(!record)throw new Error('辅费明细已变化，请重新选择');records.push(record);}
        if(records.length&&singleLedger(records)!==body.ledgerId)throw new Error('本次操作仅允许同一公司账套。');
      }
      const g=ws.gateway;
      if(type==='invoice'||type==='expense'){
        if(type==='invoice'&&body.entryMode==='upload'&&!files.value.length&&!row?.files?.length)throw new Error('请选择发票文件，或切换为手动添加。');
        if(!saved&&form.value.evidenceLocked){
          if(!files.value.length)throw new Error('请选择需要补充的发票原件。');
          saved={id:row.id,version:row.version};locked.value=true;
        }
        if(!saved){
          const input=type==='invoice'?{
            ...pick(body,['operationId','ledgerId','invoiceNumber','invoiceCode','issuerName','issuerTaxNumber','invoiceDate','invoiceType','purpose','entryMode','note']),
            totalAmount:String(body.totalAmount),taxRate:body.taxRate===''?null:String(body.taxRate),baseAmount:body.baseAmount||null,taxAmount:body.taxAmount||null,
            issuerSupplierId:body.issuerSupplierId||(ws.suppliers.value.find(item=>item.name===body.issuerName)?.id)||null,
            allocations:body.invoiceLinks.map(link=>({purchaseOrderId:link.purchaseOrderId,expenseId:link.expenseId,amount:String(link.amount)})),
          }:{...pick(body,['operationId','ledgerId','category','issuerName','payeeName','registeredDate','bankName','bankAccount','settlementText','paymentMethod','invoiceLater','invoiceLaterReason','invoiceOwnerUserId','note']),amount:String(body.amount),invoiceDueDate:body.invoiceDueDate||null,monthlyDays:body.monthlyDays?Number(body.monthlyDays):null,allocations:body.allocations.map(link=>({purchaseOrderId:link.purchaseOrderId||null,taskId:link.taskId||null,amount:String(link.amount)}))};
          const result=await (type==='invoice'?(row?g.updateInvoice(row.id,input,row.version):g.createInvoice(input)):(row?g.updateExpense(row.id,input,row.version):g.createExpense(input)));
          saved=result.item;locked.value=true;
        }
        await uploadSavedFiles(type,[saved]);
      }else if(type==='expenseInvoices'){
        const items=body.items.map(item=>({...item,amount:String(item.amount)}));
        for(const invoice of form.value.invoices.filter(invoice=>invoice.allocations?.some(link=>link.expenseId===target.id))){if(!items.some(item=>item.invoiceId===invoice.id))items.push({invoiceId:invoice.id,expectedVersion:Number(invoice.version),amount:'0.000000'});}
        await g.associateExpenseInvoices(target.id,{operationId:body.operationId,items},target.version);
      }else if(type==='payment'){
        if(!saved){
          const requests=flowPaymentRequests(body,target,{invoices:form.value.invoices,expenses:form.value.expenses});
          saved=(requests.length>1?await g.createRequestBatch({operationId:body.operationId,ledgerId:body.ledgerId,requests}):await g.createRequest(requests[0])).item;
          locked.value=true;
        }
        await uploadSavedFiles('payment',saved.requests||[saved]);
      }else if(type==='independent'||type==='independentResubmit'){
        const input={...pick(body,['operationId','ledgerId','supplierName','payeeName','bankName','bankAccount','amount','expectedPaymentDate','paymentMethod','settlementText','note','invoiceRequiredLater','invoiceOwnerUserId']),supplierId:'',monthlyDays:body.monthlyDays?Number(body.monthlyDays):null,invoiceDueDate:body.invoiceDueDate||null,lines:[{subject:body.subject,amount:String(body.amount)}]};
        if(type==='independentResubmit')await g.createRequest({...input,kind:'non_order',scenario:null,resubmissionOf:row.id,amount:sumMoney(body.lines.map(line=>line.amount)),lines:body.lines.map(line=>({...line,amount:String(line.amount)}))});
        else if(row)await g.updateDraft(row.id,input,row.version);else await g.createDraft(input);
      }else if(type==='policy')await g.savePolicy(target.id,{...pick(body,['operationId','prepayPercent','retentionPercent','maturityBasis','note']),purchaseOrderId:target.id,retentionReleaseDate:body.retentionReleaseDate||null,contractDueDate:body.contractDueDate||null,settlementText:body.settlementText||'',monthlyDays:body.monthlyDays?Number(body.monthlyDays):null},target.policy.version);
      else if(type==='adjustment')await g.addAdjustment({...pick(body,['operationId','kind','amount','reference','reason','agreementReceiptId']),purchaseOrderId:target.id,expectedVersion:Number(target.version),returnRequestId:body.returnRequestId||null,redInvoiceDueDate:body.redInvoiceDueDate||null});
      else if(type==='refund')await g.receiveRefund({...pick(body,['operationId','amount','receivedDate','bankReference','note']),purchaseOrderId:target.id,expectedVersion:Number(target.version)});
      else if(type==='red')await g.recordRedInvoice(row.id,{operationId:body.operationId,reference:body.reference},row.version);
      else if(type==='review')await g.reviewInvoice(row.id,{operationId:body.operationId,result:body.result,reason:body.reason},row.version);
      else if(type==='pay')await g.registerTransaction(row.id,{...pick(body,['operationId','amount','paymentDate','paymentMethod','bankVoucher','note'])},row.version);
      else if(type==='correct')await g.correctTransaction(row.id,{...pick(body,['operationId','amount','paymentDate','paymentMethod','bankVoucher','correctionReason']),replacesTransactionId:row.id},row.version);
      else if(type==='expenseApproval')await g.reviewExpenseInvoiceLater(row.id,{operationId:body.operationId,approved:true,reason:body.reason},row.version);
      else if(type==='submitDraft'||type==='cancelDraft')await g.draftAction(row.id,type==='submitDraft'?'submit':'cancel',body.reason,row.version);
      else if(type==='provide'){
        const usages=[];
        for(const line of row.lines){const source={id:line.expenseId||line.purchaseOrderId,expense:Boolean(line.expenseId)};const covered=moneyUnits(sumMoney((row.invoiceUsages||[]).filter(usage=>usage.requestLineId===line.id).map(usage=>usage.amount)));const needed=moneyUnits(line.amount)-covered;if(needed>0)usages.push(...paymentEvidence(ws.invoices.value,source,unitsText(needed),'payable',{ids:body.invoiceIds}).map(usage=>({...usage,requestLineNo:line.lineNo})));}
        await g.provideInvoices(row.id,{operationId:body.operationId,invoiceUsages:usages},row.version);
      }else await g.transitionRequest(row.id,type,body.reason,row.version,body.operationId);
      busy.value=false;discard();
      await ws.reload();onSaved?.();
      if(ws.error.value)feedback.warning('已保存，列表刷新失败，请重新加载。');else feedback.success('已保存至服务器');
    }catch(cause){fieldErrors.value=serverFieldErrors(cause);error.value=cause.message||'保存失败，已填写内容已保留';}
    finally{busy.value=false;}
  }
  return{ledgerId,ledgerLinked,clearLedgerLinks,changeLedger,validation, fieldErrors,form,draft,files,error,busy,dirty,locked,open,close,discard,submit};
}
