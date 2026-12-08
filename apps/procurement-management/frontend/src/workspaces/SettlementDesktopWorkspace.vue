<script setup>
import ProcurementFilterControl from '../components/procurement/ProcurementFilterControl.vue';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { useSettlementWorkspace } from '../composables/useSettlementWorkspace.js';
import { useSettlementEditor } from '../composables/useSettlementEditor.js';
import { downloadCsv } from '../domain/progress-table.js';
import { settlementExport } from '../domain/settlement-export.js';
import { canUseBusiness, canApprove } from '../domain/access.js';
import { money,sum,searchRows,searchDocuments,label,materialLabels } from '../domain/settlement-presentation.js';
import SettlementPaymentTables from '../components/settlement/SettlementPaymentTables.vue';
import SettlementDocumentTables from '../components/settlement/SettlementDocumentTables.vue';
import SettlementDetail from '../components/settlement/SettlementDetail.vue';
import SettlementEditor from '../components/settlement/SettlementEditor.vue';

const props=defineProps({page:String,requestLeave:Function,suspended:Boolean});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const tab=computed(()=>props.page==='inputInvoice'?'inputInvoice':props.page==='auxiliaryFees'?'auxiliaryFees':'payment');
const queue=ref(new URLSearchParams(window.location.search).get('queue')||'mine');
const section=ref(''),query=ref(''),issuer=ref(''),material=ref(''),expenseInvoice=ref('');
const ws=useSettlementWorkspace(tab,queue),view=reactive(ws);
const approval=computed(()=>canApprove(ws.state.value));
const finance=computed(()=>canUseBusiness(ws.state.value));
const manager=computed(()=>canUseBusiness(ws.state.value));
const userId=computed(()=>ws.state.value.context.userId);
const sectionValue=computed(()=>section.value||(finance.value?'requests':'orders'));
const detail=ref(null),detailLoading=ref(false),detailError=ref('');
let detailGeneration=0;
const editorRaw=useSettlementEditor(ws,{requestLeave:props.requestLeave,onSaved:()=>{if(detail.value)void loadDetail(detail.value.kind,detail.value.row);}});
const editor=reactive(editorRaw);
watch(editorRaw.dirty,value=>emit('dirty-change',value),{immediate:true,flush:'sync'});
watch(editorRaw.busy,value=>emit('busy-change',value),{flush:'sync'});
const summary=computed(()=>ws.overview.value.summary||{});
const metrics=computed(()=>tab.value==='payment'?[
 ['未付货款',money(summary.value.unpaid),'含尚未到付款节点的金额'],['当前可申请',money(summary.value.available),'已扣除申请占用、退货和质保金'],
 ['待财务处理',`${summary.value.pendingCount||0} 笔`,'受理后可分次登记实际付款'],['退款待到账',money(summary.value.refund),'退货扣减与实际到账分别跟进'],
]:tab.value==='inputInvoice'?[
 ['发票总数',`${ws.invoices.value.filter(row=>row.status!=='void').length} 张`,''],['价税合计',money(sum(ws.invoices.value.filter(row=>row.status!=='void'),'totalAmount')),''],
 ['待关联',`${ws.invoices.value.filter(row=>row.status!=='void'&&Number(row.allocationTotal)<=0).length} 张`,''],['待补原件',`${ws.invoices.value.filter(row=>row.status!=='void'&&!row.files?.length).length} 张`,''],
]:[
 ['辅费总额',money(sum(ws.expenses.value.filter(row=>row.status!=='void'),'amount')),''],['已支付',money(sum(ws.expenses.value.filter(row=>row.status!=='void'),'paid')),''],
 ['申请中',money(sum(ws.expenses.value.filter(row=>row.status!=='void'),'reserved')),''],['待收票',`${ws.expenses.value.filter(row=>row.status!=='void'&&!row.invoiceComplete).length} 笔`,''],
]);
const purchases=computed(()=>searchRows(ws.purchases.value,query.value,['number','sourceOrderNo','supplierName','content']));
const requests=computed(()=>searchRows(ws.requests.value,query.value,['number','purchaseNumber','expenseNumber','payeeName','supplierName','requesterUserId']));
const invoices=computed(()=>searchDocuments(ws.invoices.value,query.value,ws.purchases.value).filter(row=>row.status!=='void'&&(!issuer.value||row.issuerName===issuer.value)&&(!material.value||row.materialStatus===material.value)).sort((a,b)=>a.issuerName.localeCompare(b.issuerName,'zh-CN')||String(b.createdAt).localeCompare(String(a.createdAt))));
const expenses=computed(()=>searchDocuments(ws.expenses.value,query.value,ws.purchases.value).filter(row=>row.status!=='void'&&(!expenseInvoice.value||(expenseInvoice.value==='complete'?row.invoiceComplete:!row.invoiceComplete))));
const exportTitle=computed(()=>({payment:'导出付款台账',inputInvoice:'导出进项发票',auxiliaryFees:'导出费用'})[tab.value]);
function exportRecords(){
 const result=settlementExport(tab.value,{purchases:purchases.value,invoices:invoices.value,expenses:expenses.value,people:ws.people.value});
 downloadCsv(result.columns,result.rows,result.name);
}
const queues=computed(()=>[['mine',finance.value?'待核对':'我的待处理'],['due','近期到期'],['overdue','逾期未付'],['invoice','逾期待补票'],['returned','退回申请'],['all','全部申请']]);
function navigate(path){if(props.requestLeave)props.requestLeave(()=>emit('navigate',path));else emit('navigate',path);}
function tabPath(value){const url=new URL(window.location.href);url.pathname=`/procurement-management/settlement/${value}/`;['section','queue','record','recordType'].forEach(key=>url.searchParams.delete(key));return url.pathname+url.search;}
function updateUrl(values){const url=new URL(window.location.href);Object.entries(values).forEach(([key,value])=>value?url.searchParams.set(key,value):url.searchParams.delete(key));emit('navigate',url.pathname+url.search);}
function switchSection(value){section.value=value;updateUrl({section:value});}
function switchQueue(value){queue.value=value;updateUrl({queue:value});}
async function loadDetail(kind,row) {
 const generation=++detailGeneration,account=ws.account.value;
 detail.value={kind,row,data:{}};detailLoading.value=true;detailError.value='';
 try{const result=await ({purchase:ws.gateway.purchaseDetail,request:ws.gateway.requestDetail,invoice:ws.gateway.invoiceDetail,expense:ws.gateway.expenseDetail}[kind])(row.id||row.purchaseOrderId);if(generation!==detailGeneration||account!==ws.account.value)return;const data=result.item;detail.value={kind,row:kind==='purchase'?data.summary:data,data};}
 catch(error){if(generation===detailGeneration)detailError.value=error.message||'结算详情加载失败';}
 finally{if(generation===detailGeneration)detailLoading.value=false;}
}
function showDetail(kind,row){void loadDetail(kind,row);updateUrl({record:row.id||row.purchaseOrderId,recordType:kind});}
function closeDetail(){detailGeneration++;detail.value=null;detailError.value='';updateUrl({record:'',recordType:''});}
async function edit(type,target={},row=null){
 if(type==='resubmit'){
  if(row.kind==='non_order'){await editor.open('independentResubmit',{},row);return;}
  const source=row.kind==='expense'?ws.expenses.value.find(item=>item.id===row.expenseId):ws.purchases.value.find(item=>item.id===row.purchaseOrderId);
  if(!source){detailError.value='来源单据不存在，请刷新核对。';return;}
  await editor.open('payment',{...source,expense:row.kind==='expense'},row);return;
 }
 await editor.open(type==='payment'&&!target.id?'selectPayment':type,target,row);
}
function readUrl(){const params=new URLSearchParams(window.location.search);section.value=['orders','requests','independent'].includes(params.get('section'))?params.get('section'):'';queue.value=params.get('queue')||'mine';const id=params.get('record'),kind=params.get('recordType');if(id&&['purchase','request','invoice','expense'].includes(kind)){if(detail.value?.row.id!==id)void loadDetail(kind,{id});}else{detailGeneration++;detail.value=null;}}
watch(()=>ws.account.value,()=>{detailGeneration++;detail.value=null;editor.discard();});
watch(()=>ws.loading.value,value=>{if(!value&&!editor.form)readUrl();});
onMounted(()=>{readUrl();window.addEventListener('popstate',readUrl);});
onBeforeUnmount(()=>{detailGeneration++;window.removeEventListener('popstate',readUrl);});
defineExpose({discard:editor.discard});
</script>
<template><section class="pm-workspace pm-settlement-workspace pm-settlement-desktop">
  <header class="pm-page-header"><div><h1>采购结算</h1><p class="pm-inline-info">按采购单跟进货款、发票和辅费，处理记录统一留存。</p></div><div class="pm-heading-actions"><ProcurementDisabledHint :disabled="view.loading||Boolean(view.error)" reason="结算数据正在加载或读取失败，请刷新后导出。"><button class="pm-button secondary" :disabled="view.loading||Boolean(view.error)" @click="exportRecords">{{exportTitle}}</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="view.loading||editor.busy" reason="正在办理或加载数据，请完成后再操作。"><button class="pm-button secondary" :disabled="view.loading||editor.busy" @click="view.reload">{{view.loading?'正在刷新…':'刷新'}}</button></ProcurementDisabledHint></div></header>
  <nav class="pm-home-tabs" aria-label="采购结算页签"><button v-for="[value,title] in [['payment','付款'],['input-invoice','进项发票'],['auxiliary-fees','采购辅助费用']]" :key="value" :class="{active:tab===(value==='input-invoice'?'inputInvoice':value==='auxiliary-fees'?'auxiliaryFees':value)}" @click="navigate(tabPath(value))">{{title}}</button></nav>
  <p v-if="view.error" class="pm-error" role="alert">{{view.error}}</p>
  <div class="pm-metric-strip" aria-label="结算统计"><div v-for="[title,value,hint] in metrics" :key="title"><span>{{title}}</span><strong>{{view.loading?'—':value}}</strong><small v-if="hint">{{hint}}</small></div></div>
  <section class="pm-card pm-settlement-board" :aria-busy="view.loading">
   <div class="pm-settlement-toolbar">
    <nav v-if="tab==='payment'" class="pm-settlement-switch" aria-label="付款工作区"><button :class="{active:sectionValue==='orders'}" @click="switchSection('orders')">采购单台账</button><button :class="{active:sectionValue==='requests'}" @click="switchSection('requests')">申请与待办</button><button v-if="sectionValue==='independent'" class="active">独立款项</button></nav>
    <ProcurementFilterControl inline v-validation-field="{ key: 'query', value: query }" v-model="query" type="search" aria-label="搜索结算记录" :placeholder="tab==='payment'?'搜索采购单、供应商、申请编号':tab==='inputInvoice'?'搜索发票号、开票方、采购单或辅费':'搜索辅费、收款方或采购单'"/>
    <template v-if="tab==='payment'"><ProcurementDisabledHint  :disabled="editor.busy" reason="正在办理或加载数据，请完成后再操作。"><button class="pm-button secondary" :disabled="editor.busy" @click="switchSection('independent')">独立款项</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-button" :disabled="!view.writable" @click="edit('payment')">申请付款</button></ProcurementDisabledHint></template>
    <template v-else-if="tab==='inputInvoice'"><ProcurementFilterControl type="select" v-model="issuer" :options="[...new Set(view.invoices.map(row=>row.issuerName))].map(value=>({value,label:value}))" placeholder="全部供应商 / 服务商" aria-label="筛选开票方" /><ProcurementFilterControl type="select" v-model="material" :options="Object.entries(materialLabels).map(([value,label])=>({value,label}))" placeholder="全部资料状态" aria-label="筛选资料状态" /><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-button secondary" :disabled="!view.writable" @click="edit('invoice',{entryMode:'upload'})">上传发票</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-button" :disabled="!view.writable" @click="edit('invoice')">手动添加</button></ProcurementDisabledHint></template>
    <template v-else><ProcurementFilterControl type="select" v-model="expenseInvoice" :options="[{value:'complete',label:'发票齐全'},{value:'missing',label:'待收票 / 补原件'}]" placeholder="全部发票状态" aria-label="筛选辅费发票状态" /><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-button" :disabled="!view.writable" @click="edit('expense')">登记辅费</button></ProcurementDisabledHint></template>
   </div>
   <nav v-if="tab==='payment'&&sectionValue==='requests'" class="pm-settlement-queues" aria-label="付款队列"><button v-for="[value,title] in queues" :key="value" :class="{active:(queue||'mine')===value}" @click="switchQueue(value)">{{title}}</button></nav>
   <template v-if="tab==='payment'&&sectionValue==='independent'">
    <div class="pm-card-heading"><h2>独立款项草稿</h2><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-button" :disabled="!view.writable" @click="edit('independent')">新建独立款项</button></ProcurementDisabledHint></div>
    <div class="pm-table-scroll"><table class="pm-table" aria-label="独立款项草稿"><thead><tr><th>草稿编号 / 用途</th><th>收款方</th><th>金额</th><th>期望付款</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="row in (view.loading ? [] : view.drafts)" :key="row.id"><td>{{row.number}}<small>{{row.linesSnapshot?.[0]?.subject}}</small></td><td>{{row.payeeName}}</td><td>{{money(row.amount)}}</td><td>{{row.expectedPaymentDate}}</td><td>{{label(row.status)}}</td><td><div v-if="row.status==='draft'" class="pm-settlement-actions"><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-link-button" :disabled="!view.writable" @click="edit('independent',{},row)">编辑草稿</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-link-button" :disabled="!view.writable" @click="edit('submitDraft',{},row)">提交待办</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="!view.writable" reason="当前账套只读、数据正在加载或单据已锁定，请选择具体账套并核对状态。"><button class="pm-link-button danger" :disabled="!view.writable" @click="edit('cancelDraft',{},row)">取消</button></ProcurementDisabledHint></div></td></tr><tr v-if="view.loading || !view.drafts.length"><td colspan="6" class="pm-empty"><span :role="view.loading ? 'status' : undefined">{{view.loading ? '正在加载当前列表…' : '暂无独立款项草稿'}}</span></td></tr></tbody></table></div>
   </template>
   <SettlementPaymentTables v-else-if="tab==='payment'" :section="sectionValue" :purchases="purchases" :requests="requests" :finance="finance" :can-approve="approval" :manager="manager" :writable="view.writable" :user-id="userId" :people="view.people" :loading="view.loading" @detail="showDetail" @edit="edit"/>
   <template v-else><p class="pm-settlement-caption">{{tab==='inputInvoice'?'按实际开票方归档，可先保存再关联；同一张发票支持分摊至多个采购单或辅费。':'辅费归入关联采购单，按实际服务商收款；可分摊至多个订单，付款申请时一并勾选。'}}</p><SettlementDocumentTables :tab="tab" :invoices="invoices" :expenses="expenses" :finance="finance" :can-approve="approval" :writable="view.writable" :loading="view.loading" @detail="showDetail" @edit="edit"/></template>
  </section>
  <SettlementDetail v-if="detail" :detail="detail" :loading="detailLoading" :error="detailError" :finance="finance" :can-approve="approval" :manager="manager" :user-id="userId" :expenses="view.expenses" :writable="view.writable" :people="view.people" :suspended="Boolean(editor.form)||suspended" @close="closeDetail" @detail="showDetail" @edit="edit"/>
  <SettlementEditor v-if="editor.form" :editor="editor" :ws="view" :suspended="suspended"/>
 </section></template>
