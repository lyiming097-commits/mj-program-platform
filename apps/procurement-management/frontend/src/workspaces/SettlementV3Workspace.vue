<script setup>
import { Wallet, ReceiptText, Clock3, FileWarning, Link2, RefreshCw, Upload } from '@lucide/vue';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';
import { computed, reactive, ref, watch, onBeforeUnmount, useId } from 'vue';
import { useSettlementV3 } from '../composables/useSettlementV3.js';
import { apiFetchRaw } from '../api.js';
import { API } from '../data/server/common.js';
import { columns, moneyFields, label, money, sourceOriginOptions } from '../domain/settlement-v3.js';
import DataTable from '../components/procurement/DataTable.vue';
import Pagination from '../components/procurement/WorkbenchPagination.vue';
import BusinessDialog from '../components/procurement/BusinessDialog.vue';
import SettlementDialogHost from '../components/settlement/v3/SettlementDialogHost.vue';
import Control from '../components/procurement/ProcurementFilterControl.vue';
const props=defineProps({page:String,requestLeave:Function,suspended:Boolean});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const ws=reactive(useSettlementV3(props,emit)), editor=ref(null), operation=ref(null), cost=ref(null), dirty=ref(false), busy=ref(false), selected=ref([]);
const expenseLedger=ref(''),chooseExpenseLedger=ref(false);
const tabs=[['payment','申请付款'],['auxiliaryFees','辅费登记'],['inputInvoice','发票管理']];
const sections=computed(()=>ws.tab==='payment'?[['sources','待申请'],['requests','申请记录']]:ws.tab==='invoices'?[['invoices','发票台账'],['missing-invoices','待补发票']]:[]);
const headerValues = computed(() => { try { return JSON.parse(ws.params.headerFilters || '{}'); } catch { return {}; } });
const tableColumns=computed(()=>(columns[ws.kind]||[]).map(([key,label,width])=>({key,label,width})));
const selectable=computed(()=>ws.purchaser&&['sources','missing-invoices'].includes(ws.kind));
function changeSection(section,extra={}){leave(()=>ws.location({section,record:'',recordType:'',status:'',queue:'all',headerFilters:'{}',...extra}));}
const exportLabel=computed(()=>({payment:'导出付款台账',expenses:'导出费用',invoices:'导出进项发票'})[ws.tab]);
const countText=(value,unit='笔')=>value==null?'—':`${value} ${unit}`;
const approvalCountId=`pm-payment-approval-count-${useId()}`;
const approvalCountLabel=computed(()=>ws.approval.error?'待审批数量读取失败，请刷新重试':ws.approval.total==null?'正在读取待审批数量':`${ws.approval.total} 张付款申请待审批`);
const headerDefinitions = computed(() => Object.fromEntries(tableColumns.value.map(({key,label:columnLabel}) => {
  if (['employeeName'].includes(key)) return [key,{type:'none'}];
  if (key === 'origin') return [key, { type:'text', ariaLabel:`筛选${columnLabel}`, options:sourceOriginOptions(),
    fetchOptions:({query})=>ws.gateway.sourceOrigins(ws.query(), query),
    fetchKey:JSON.stringify([ws.identity, ws.params.month, ws.params.dateType, ws.params.dateFrom, ws.params.dateTo]) }];
  const values = ({status:ws.current.candidates?.status,businessTypes:['purchase','outsource'],documentType:['payment','prepay'],kind:['goods','expense','non_order','reimbursement'],sourceType:['goods','expense'],fundingMethod:['company','employee'],costStatus:['pending','partial','confirmed','excluded'],businessCategory:['purchase','outsource','expense','other'],currency:['CNY','USD','EUR','HKD','JPY'],originalComplete:[true,false]})[key];
  return [key, {ariaLabel:`筛选${columnLabel}`,...(values ? {type:'select',options:values.map(value=>({value,label:key==='costStatus'?({pending:'待分摊',partial:'部分分摊',confirmed:'已分摊',excluded:'不计入成本'})[value]:key==='originalComplete'?(value?'已附原件':'待补原件'):label(value)}))} : {type:moneyFields.has(key)||key==='remainingAmount'?'number-range':/Date$/.test(key)?'date-range':'text'})}];
})));
const metrics=computed(()=>{
  const s=ws.tab==='payment'?ws.paymentSummary:ws.current.summary||{};
  if(ws.tab==='payment')return [
    ['待申请货款',s.available,false,Wallet,'blue','已扣除付款、垫付及有效申请占用'],
    ['待报销垫付',s.pendingReimbursement,false,ReceiptText,'teal','按垫付人归集，原始费用不重复增加'],
    ['审核 / 财务处理中',countText(s.processingCount??(Number(s.processing)===0?0:null)),true,Clock3,'blue','主管审核及财务处理中的申请'],
    ['退回待补充',countText(s.returnedCount??(Number(s.returned)===0?0:null)),true,FileWarning,'amber','补充材料后重新提交']];
  if(ws.tab==='expenses')return [
    ['费用总额',s.amount,false,Wallet,'blue',`共 ${ws.current.total??'—'} 笔辅费登记`],
    ['已付款 / 垫付',s.paid,false,ReceiptText,'teal','公司实付与员工垫付合计'],
    ['待付款金额',s.unpaid,false,Clock3,'blue','包含已申请、尚未支付金额'],
    ['待分摊金额',s.pendingCost,false,FileWarning,'amber','计入成本且尚未完成分摊的费用']];
  return [
    ['发票总数',countText(s.count??ws.current.total,'张'),true,ReceiptText,'blue','完整筛选结果的发票数量'],
    ['价税合计',s.amount,false,Wallet,'blue','完整筛选结果的价税合计'],
    ['待关联',countText(s.unassociatedCount??(Number(s.count)===0?0:null),'张'),true,Link2,'teal','尚未关联业务来源的发票'],
    ['待补原件',countText(s.missingOriginalCount??(Number(s.count)===0?0:null),'张'),true,FileWarning,'amber','尚未上传完整原件的发票']];
});
const detail=computed(()=>ws.params.record?{id:ws.params.record,kind:ws.params.recordType||ws.kind}:null);
const selectedRows=computed(()=>ws.current.items.filter(x=>selected.value.includes(x.id)));
watch(()=>[ws.identity,ws.kind],()=>{chooseExpenseLedger.value=false;expenseLedger.value='';selected.value=[];editor.value=null;operation.value=null;cost.value=null;dirty.value=false;});
watch(dirty,value=>emit('dirty-change',value),{flush:'sync'});watch(busy,value=>emit('busy-change',value),{flush:'sync'});
function navigateTab(page){const url=new URL(window.location.href);url.pathname=`/procurement-management/settlement/${({inputInvoice:'input-invoice',auxiliaryFees:'auxiliary-fees'})[page]||page}/`;['section','record','recordType','queue','status','category','issuer','page','dateType'].forEach(key=>url.searchParams.delete(key));leave(()=>emit('navigate',url.pathname+url.search));}
function leave(action){if(busy.value)return;if(props.requestLeave)props.requestLeave(action,{dirty:dirty.value,discard:()=>{discard();action();}});else action();}
function discard(){editor.value=null;operation.value=null;cost.value=null;dirty.value=false;busy.value=false;}
function open(row){const recordType=['sources','missing-invoices'].includes(ws.kind)?(row.sourceType==='expense'?'expenses':'sources'):ws.kind;leave(()=>ws.location({record:row.id,recordType},false));}
function closeRecord(){leave(()=>ws.location({record:'',recordType:''},false));}
function newTicket(seed={}){leave(()=>{editor.value={type:'ticket',seed};});}
function createDocument(kind,seed){leave(()=>{if(kind==='expenses'&&!seed?.id){const ledger=seed?.ledgerId||(ws.account==='all'?'':ws.account);if(!ledger){expenseLedger.value='';chooseExpenseLedger.value=true;return;}seed={...seed,ledgerId:ledger};}editor.value={type:kind,seed};});}
function confirmExpenseLedger(){if(!expenseLedger.value)return;chooseExpenseLedger.value=false;editor.value={type:'expenses',seed:{ledgerId:expenseLedger.value}};}
function batchPayment(){if(!selectedRows.value.length)return;const rows=selectedRows.value;if(new Set(rows.map(x=>x.ledgerId)).size!==1){ws.actionError='一次制单只能选择同一公司账套';return;}newTicket({sources:rows,kind:ws.kind==='expenses'?'expense':'goods'});}
function missingUpload(){const rows=selectedRows.value;if(!rows.length)return;if(new Set(rows.map(x=>`${x.ledgerId}:${x.issuerName||x.payeeName}`)).size!==1){ws.actionError='请勾选同账套、同开票方的来源';return;}createDocument('invoices',{ledgerId:rows[0].ledgerId,issuerName:rows[0].issuerName||rows[0].payeeName,allocations:rows.map(x=>({purchaseOrderId:x.sourceType==='goods'?x.id:null,expenseId:x.sourceType==='expense'?x.id:null,amount:x.missingInvoice}))});}
async function invoiceOriginal(row){const popup=window.open('about:blank','_blank');if(!popup){ws.actionError='请允许打开原件窗口';return;}try{const result=await ws.gateway.detail('invoices',row.id);const file=result.item.files?.[0];if(!file)throw new Error('尚未上传发票原件');const response=await apiFetchRaw(`${API}/attachments/${file.id}/download`);if(!response.ok)throw new Error('原件读取失败');const url=URL.createObjectURL(await response.blob());popup.location.href=url;setTimeout(()=>URL.revokeObjectURL(url),60000);}catch(error){popup.close();ws.actionError=error.message;}}
function documentSaved(){const newExpense=editor.value?.type==='expenses'&&!editor.value?.seed?.id;saved();if(newExpense){discard();const url=new URL(window.location.href);url.pathname='/procurement-management/settlement/payment/';['record','recordType','search','headerFilters','page'].forEach(key=>url.searchParams.delete(key));url.searchParams.set('section','sources');emit('navigate',url.pathname+url.search);}}
function saved(){selected.value=[];dirty.value=false;void ws.reload();}
function action(value){if(value.type==='edit')createDocument(value.kind,{...value.row,associationOnly:value.associationOnly,section:value.seedSection});else if(value.type==='ticket')newTicket(value.seed);else if(value.type==='cost')cost.value=value.row;else operation.value=value;}
function cell(row,key){if(moneyFields.has(key))return row[key]==null?'—':`¥${money(row[key])}`;if(key==='businessTypes')return row.businessTypes||'待关联';if(key==='costStatus')return ({pending:'待分摊',partial:'部分分摊',confirmed:'已分摊',excluded:'不计入成本'})[row.costStatus]||'待分摊';if(key==='originalComplete')return !row.originalComplete?'待补原件':Number(row.allocationTotal)>0?'已关联':'待关联';if(/UserId$/.test(key))return row[key.replace(/UserId$/,'Name')]||ws.metadata.people.find(x=>x.userId===row[key])?.name||'—';if(['status','documentType','kind','costStatus','fundingMethod','businessCategory','sourceType','purpose'].includes(key))return label(row[key]);if(key==='originalComplete')return row[key]?'已附原件':'待补原件';return row[key]||'—';}
function filterChange({key,value}){selected.value=[];ws.location({headerFilters:JSON.stringify({...headerValues.value,[key]:value})});}
const spans=computed(()=>{if(ws.kind!=='invoices')return {};const result={};let start=0;const rows=ws.current.items;while(start<rows.length){let end=start+1;while(end<rows.length&&rows[end].issuerName===rows[start].issuerName)end++;for(let i=start;i<end;i++)result[rows[i].id]={issuerName:i===start?end-start:0};start=end;}return result;});
function beforeUnload(event){if(dirty.value||busy.value){event.preventDefault();event.returnValue='';}}
window.addEventListener('beforeunload',beforeUnload);onBeforeUnmount(()=>{window.removeEventListener('beforeunload',beforeUnload);});
defineExpose({discard});
</script>
<template>
  <section class="pm-settlement-v3" aria-label="采购结算">
    <div class="pm-v3-tab-bar">
      <nav class="pm-v3-primary-tabs" aria-label="结算工作区">
        <button v-for="[page,title] in tabs" :key="page" class="pm-v3-tab" :class="{active:ws.tab===({inputInvoice:'invoices',auxiliaryFees:'expenses'}[page]||page)}" type="button" :aria-current="ws.tab===({inputInvoice:'invoices',auxiliaryFees:'expenses'}[page]||page)?'page':undefined" @click="navigateTab(page)">{{title}}</button>
      </nav>
      <div v-if="ws.supported" class="pm-v3-header-actions">
        <button v-if="ws.supervisor&&ws.tab==='payment'" type="button" class="pm-button" aria-label="付款审批" :aria-describedby="approvalCountId" @click="changeSection('requests',{queue:'approval'})">付款审批<span :id="approvalCountId" class="pm-badge pm-v3-approval-count" aria-live="polite" :aria-label="approvalCountLabel" :aria-busy="ws.approval.loading" :title="approvalCountLabel">{{ws.approval.total??'—'}}</span></button>
        <button v-if="ws.purchaser&&ws.tab==='expenses'" type="button" class="pm-button" @click="createDocument('expenses')">新增辅费登记</button>
        <button type="button" class="pm-button secondary" @click="operation={type:'export'}">{{exportLabel}}</button>
        <ProcurementDisabledHint  :disabled="ws.current.loading" reason="正在读取或保存，请稍候再操作。"><button type="button" class="pm-v3-icon-button" aria-label="刷新" :disabled="ws.current.loading" @click="ws.reload()"><RefreshCw :size="16" /></button></ProcurementDisabledHint>
      </div>
    </div>
    <p v-if="!ws.supported" class="pm-inline-info" role="status">结算 V3 需要配套后端能力。请更新配套服务后办理，当前数据及权限不变。</p>
    <template v-else>
      <p v-if="ws.metricsError" class="pm-settlement-error" role="alert">付款指标读取失败：{{ws.metricsError}} <button class="pm-link-button" type="button" @click="ws.reload()">重试</button></p>
      <div class="pm-v3-metrics" aria-label="完整筛选结果指标">
        <article v-for="[title,value,count,icon,tone,hint] in metrics" :key="title" :title="hint"><span class="pm-v3-metric-icon" :class="tone"><component :is="icon" :size="21" :stroke-width="1.7" /></span><div><span>{{title}}</span><strong>{{count?value:value==null?'—':`¥${money(value)}`}}</strong></div></article>
      </div>
      <div v-if="ws.tab==='invoices'" class="pm-v3-subnav pm-v3-invoice-nav">
        <nav class="pm-v3-sections" aria-label="结算列表"><button v-for="[key,title] in sections" :key="key" type="button" class="pm-v3-tab" :class="{active:ws.kind===key}" :aria-current="ws.kind===key?'page':undefined" @click="changeSection(key)">{{title}}</button></nav>
        <button v-if="ws.purchaser" type="button" class="pm-button" @click="createDocument('invoices')"><Upload :size="15" />上传发票</button>
      </div>
      <section class="pm-v3-panel" :aria-label="{sources:'待申请事项',requests:'申请记录',expenses:'辅费台账',invoices:'发票台账','missing-invoices':'待补发票',drafts:'付款草稿',advances:'员工垫付'}[ws.kind]">
        <div v-if="ws.tab==='payment'" class="pm-v3-subnav">
          <nav class="pm-v3-sections" aria-label="结算列表"><button v-for="[key,title] in sections" :key="key" type="button" class="pm-v3-tab" :class="{active:ws.kind===key}" :aria-current="ws.kind===key?'page':undefined" @click="changeSection(key)">{{title}}</button><span v-if="['drafts','advances'].includes(ws.kind)" class="pm-v3-tab active">{{ws.kind==='drafts'?'草稿':'员工垫付'}}</span></nav>
          <div class="pm-v3-payment-tools"><input type="month" :value="ws.params.month" aria-label="统计月份" title="按结算月份筛选，清空可查看全部期间" @change="ws.location({month:$event.target.value})" /><button v-if="ws.purchaser" type="button" class="pm-button" @click="newTicket()">新增申请</button><ProcurementDisabledHint v-if="ws.kind==='sources'&&ws.purchaser" :disabled="!selected.length" reason="请先勾选需要申请的事项。"><button type="button" class="pm-button" :disabled="!selected.length" @click="batchPayment">批量申请付款</button></ProcurementDisabledHint></div>
        </div>
        <p v-if="ws.current.error" class="pm-settlement-error" role="alert">{{ws.current.error}} <button type="button" class="pm-link-button" @click="ws.reload()">重试当前列表</button></p>
        <p v-if="ws.metadata.error||ws.actionError" class="pm-settlement-error" role="alert">{{ws.actionError||ws.metadata.error}}</p>
        <DataTable v-model:selected="selected" class="pm-v3-table" :class="`pm-v3-table-${ws.kind}`" :columns="tableColumns" :rows="ws.current.items" :loading="ws.current.loading&&!ws.current.loaded" :row-spans="spans" :selectable="selectable" select-all-label="选择本页可申请事项" :row-selection-label="row=>`选择${row.number}`" :freeze="ws.kind==='invoices'?0:1" :freeze-action="ws.kind!=='missing-invoices'" filterable :filters="headerValues" :filter-definitions="headerDefinitions" :action-width="ws.kind==='expenses'?225:ws.kind==='invoices'?190:165" row-clickable action-label="办理" label="结算业务列表" @filter="filterChange" @open="open">
          <template #cell="{row,column}">
            <div v-if="column.key==='number'" class="pm-v3-number-cell"><button type="button" class="pm-link-button" :title="row.ledgerName" @click.stop="open(row)">{{row.number}}</button><span v-if="ws.kind==='requests'" class="pm-badge" :class="{'pm-badge-warning':row.documentType==='prepay'}">{{label(row.documentType)}}</span></div>
            <button v-else-if="ws.kind==='invoices'&&column.key==='invoiceNumber'" class="pm-link-button" type="button" :aria-label="`查看发票 ${row.invoiceNumber} 原件`" @click.stop="invoiceOriginal(row)">{{row.invoiceNumber}}</button>
            <span v-else-if="ws.kind==='expenses'&&column.key==='invoiceStatus'" class="pm-v3-expense-invoice-cell">{{({unreceived:'未收票',partial:'部分收票',received:'已收票',unneeded:'无需发票'})[row.invoiceRegistrationStatus]||'未收票'}}<small>{{row.invoiceStatus}}</small></span>
            <div v-else-if="ws.kind==='expenses'&&column.key==='productNames'" class="pm-v3-expense-products-cell"><template v-if="row.businessLinks?.length"><div v-for="link in row.businessLinks" :key="link.key"><strong>{{link.itemName}}</strong><small>{{link.itemCode}} · {{link.taskNumber}}</small></div></template><template v-else>{{row.productNames||'待关联'}}<small>{{row.sourceTaskNumbers}}</small></template></div>
            <span v-else-if="['status','costStatus','originalComplete','invoiceStatus','businessCategory','fundingMethod'].includes(column.key)" class="pm-badge" :class="['done','confirmed','verified'].includes(row[column.key])?'pm-badge-success':['returned','rejected'].includes(row[column.key])?'pm-badge-danger':['pending','待补原件'].includes(row[column.key])?'pm-badge-warning':''">{{cell(row,column.key)}}</span>
            <span v-else :class="{'pm-v3-money':moneyFields.has(column.key)}" :title="String(cell(row,column.key))">{{cell(row,column.key)}}</span>
          </template>
          <template #action="{row}"><div class="pm-supplier-row-actions">
            <template v-if="ws.kind==='sources'&&ws.purchaser"><button type="button" class="pm-link-button" @click="newTicket({sources:[row],kind:row.sourceType||'goods'})">申请付款</button><button type="button" class="pm-link-button" @click="operation={type:'advance',kind:row.sourceType==='expense'?'expenses':'sources',row}">登记垫付</button></template>
            <template v-else-if="ws.kind==='requests'"><button type="button" class="pm-link-button" @click="operation={type:'reminder',kind:'requests',row}">催办</button><button type="button" class="pm-link-button" @click="open(row)">去补发票</button></template>
            <button v-else-if="ws.kind==='expenses'&&ws.purchaser" type="button" class="pm-link-button" @click="cost=row">费用分摊</button>
            <template v-else-if="ws.kind==='invoices'"><button type="button" class="pm-link-button" @click="open(row)">查看关联</button><button v-if="ws.finance" type="button" class="pm-link-button" @click="operation={type:'review-invoice',kind:'invoices',row}">财务核对</button></template>
            <button v-else-if="ws.kind==='missing-invoices'&&ws.purchaser" type="button" class="pm-link-button" @click="selected=[row.id];missingUpload()">登记／关联发票</button>
            <button v-else type="button" class="pm-link-button" @click="open(row)">办理</button>
          </div></template>
        </DataTable>
        <Pagination :result="ws.current" :loading="ws.current.loading" :details="ws.current.loading&&ws.current.loaded?'正在刷新，保留上次结果':''" @change="selected=[];ws.location($event,false)" />
        <div v-if="ws.kind==='missing-invoices'&&selected.length" class="pm-v3-selection"><span>已选 {{selected.length}} 项</span><button type="button" class="pm-button" @click="missingUpload">上传并关联发票</button></div>
      </section>
    </template>
    <SettlementDialogHost :ws="ws" :record="detail" :editor="editor" :operation="operation" :cost="cost" :request-leave="requestLeave" :suspended="suspended" @close-record="closeRecord" @close-editor="discard" @close-operation="operation=null;dirty=false;busy=false" @action="action" @saved="saved" @document-saved="documentSaved" @dirty-change="dirty=$event" @busy-change="busy=$event" />
    <BusinessDialog v-if="chooseExpenseLedger" open title="选择公司账套" panel-class="pm-v3-expense-ledger" :suspended="suspended" @close="chooseExpenseLedger=false"><div class="pm-dialog-body"><label><span>本次费用所属公司账套</span><Control v-model="expenseLedger" type="search-select" :options="(ws.state.server?.ledgers||[]).filter(x=>x.enabled!==false).map(x=>({value:x.id,label:x.name}))" aria-label="登记公司账套" /></label><p class="pm-v3-hint">进入登记后归属不可更改，顶部仍保持全部账套视图。</p></div><footer class="pm-dialog-footer"><button type="button" class="pm-button secondary" @click="chooseExpenseLedger=false">取消</button><ProcurementDisabledHint :disabled="!expenseLedger" reason="请先选择本次登记的公司账套，读取期间请稍候。"><button type="button" class="pm-button" :disabled="!expenseLedger" @click="confirmExpenseLedger">进入登记</button></ProcurementDisabledHint></footer></BusinessDialog>
  </section>
</template>
<style src="../styles/settlement-v3.css"></style>
