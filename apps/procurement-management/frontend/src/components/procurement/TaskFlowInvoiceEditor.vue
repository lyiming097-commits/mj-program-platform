<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { invoiceAmounts, sumMoney, subtractMoney, minMoney, positiveMoney, compareMoney, absoluteMoney } from '../../domain/money.js';
import { formatMoney } from '../../domain/money.js';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import {computed,ref,watch} from 'vue';
import TaskFlowInvoicePreview from './TaskFlowInvoicePreview.vue';
import {searchRows} from '../../domain/settlement-presentation.js';
const props=defineProps({form:Object,draft:Object,settings:Object});
const emit=defineEmits(['files','inspect']);
const search=ref(''),files=ref([]);
const today=new Date().toLocaleDateString('sv-SE');
function selectFiles(event){files.value=[...event.target.files];emit('files',files.value);}
const money = value => value == null ? '—' : `¥ ${formatMoney(value)}`;
const targets=computed(()=>[
 ...(props.draft.purpose==='expense'?[]:props.form.purchases.map(row=>({...row,key:`order:${row.id}`,issuer:row.supplierName}))),
 ...(props.draft.purpose==='goods'?[]:props.form.expenses.filter(row=>row.status!=='void').map(row=>({...row,key:`expense:${row.id}`,issuer:row.issuerName,expense:true}))),
].filter(row=>row.issuer===props.draft.issuerName));
const matches=row=>compareMoney(props.draft.totalAmount||'0','0')>0&&compareMoney(row.missingInvoice||'0',props.draft.totalAmount)===0;
const visible=computed(()=>{
 const rows=searchRows(targets.value,search.value,['number','issuer','content','sourceOrderNo','category','buyerName','buyerUserId']);
 return props.form.allowCandidateDetails?rows.sort((a,b)=>Number(matches(b))-Number(matches(a))):rows;
});
const link=row=>props.draft.invoiceLinks.find(item=>item.key===row.key);
const linked=computed(()=>sumMoney(props.draft.invoiceLinks.map(row=>row.amount)));
const tax=computed(()=>{try{return invoiceAmounts(props.draft.totalAmount,props.draft.taxRate);}catch{return {base:'0.000000',amount:'0.000000'};}});
watch(tax,value=>{props.draft.baseAmount=value.base;props.draft.taxAmount=value.amount;},{immediate:true});
watch(()=>props.draft.totalAmount,value=>{if(props.draft.invoiceLinks.length===1&&props.draft.invoiceLinks[0].auto){const selected=props.draft.invoiceLinks[0],target=targets.value.find(row=>row.key===selected.key);selected.amount=minMoney(target?.missingInvoice,value);}});
function toggle(row,checked){if(checked)props.draft.invoiceLinks.push({key:row.key,purchaseOrderId:row.expense?null:row.id,expenseId:row.expense?row.id:null,amount:minMoney(row.missingInvoice,positiveMoney(subtractMoney(props.draft.totalAmount,linked.value))),operationId:crypto.randomUUID(),auto:Number(props.draft.totalAmount)<=0});else props.draft.invoiceLinks.splice(props.draft.invoiceLinks.indexOf(link(row)),1);}
function resetScope(){props.draft.invoiceLinks=[];}
defineExpose({ reveal(key) { if (key.startsWith('allocations.')) search.value=''; } });
const selection = useListRangeSelection(() => visible.value, {
  key: row => row.key,
  selected: row => Boolean(link(row)),
  eligible: row => Boolean(link(row)) || Number(row.missingInvoice) > 0,
  update: toggle,
  scope: () => [props.draft, search.value],
});
</script>
<template>
 <label class="pm-field">录入方式<select v-validation-field="{ key: 'entryMode', value: draft.entryMode }" v-model="draft.entryMode" aria-label="录入方式"><option value="upload">上传发票文件</option><option value="manual">手动添加信息</option></select></label>
 <label class="pm-field">用途<select v-validation-field="{ key: 'purpose', value: draft.purpose }" v-model="draft.purpose" @change="resetScope" aria-label="用途"><option value="goods">货款发票</option><option value="expense">辅费发票</option><option value="mixed">货款与辅费</option></select></label>
 <label class="pm-field">实际开票方<input v-validation-field="{ key: 'issuerName', value: draft.issuerName }" v-model="draft.issuerName" aria-label="实际开票方" required @change="resetScope"/><small>填写供应商或运输、卸货等服务商的完整名称。</small></label>
 <label class="pm-field">发票号码<input v-validation-field="{ key: 'invoiceNumber', value: draft.invoiceNumber }" v-model="draft.invoiceNumber" required/></label>
 <label class="pm-field">开票日期<input v-validation-field="{ key: 'invoiceDate', value: draft.invoiceDate }" v-model="draft.invoiceDate" type="date" :max="today" required/></label>
 <label class="pm-field">价税合计<input data-money="true" v-validation-field="{ key: 'totalAmount', value: draft.totalAmount }" v-model="draft.totalAmount" type="text" inputmode="decimal" min="0.000001" step="0.000001" required/></label>
 <label class="pm-field">发票类型<select v-validation-field="{ key: 'invoiceType', value: draft.invoiceType }" v-model="draft.invoiceType" required aria-label="发票类型"><option v-for="value in settings.invoiceTypes" :key="value">{{value}}</option></select></label>
 <label class="pm-field">发票原件<AttachmentUploadButton><input v-validation-field="{ key: 'files', value: files, required: draft.entryMode === 'upload' && !form.row?.files?.length, label: '发票原件' }" aria-label="发票原件" type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp" @change="selectFiles"/></AttachmentUploadButton><small>手动添加可暂缺原件；提供给财务前须补齐。</small></label>
 <label class="pm-field pm-field-wide">备注<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="2"/></label>
 <TaskFlowInvoicePreview :files="files"/>
 <label class="pm-field">税率<select v-validation-field="{ key: 'taxRate', value: draft.taxRate }" v-model="draft.taxRate" aria-label="税率"><option v-for="value in [0,1,3,6,9,13]" :key="value" :value="String(value)">{{value}}%</option></select><small>不含税 {{money(tax.base)}} · 税额 {{money(tax.amount)}}</small></label>
 <section class="pm-info-section pm-field-wide">
  <h4>关联采购订单</h4><p>先确认票面销售方，再选择对应采购单。请核对采购内容，金额一致仅作为参考。勾选后填入本票剩余金额，可修改；一票多单请分别填写归属金额。</p>
  <p role="status">已选 {{draft.invoiceLinks.length}} 项 · 本票金额 {{money(draft.totalAmount)}} · 已关联 {{money(linked)}} · {{compareMoney(linked,draft.totalAmount||'0')>0?'超出':'待关联'}} {{money(absoluteMoney(subtractMoney(draft.totalAmount,linked)))}}</p>
  <ProcurementFilterControl inline v-validation-field="{ key: 'search', value: search }" v-model="search" type="search" aria-label="搜索可关联采购单" placeholder="搜索采购单号、采购内容、采购员或辅费"/>
  <div v-for="row in visible" :key="row.key" class="pm-flow-allocation"><label><ProcurementDisabledHint :disabled="!link(row)&&Number(row.missingInvoice)<=0" reason="该单据已足额收票，不能继续分摊发票。"><input type="checkbox" :checked="Boolean(link(row))" :disabled="!link(row)&&Number(row.missingInvoice)<=0" :aria-label="`关联${row.number}`" v-bind="selection.bind(row)"/></ProcurementDisabledHint>{{row.number}} · {{row.issuer}}<small v-if="form.allowCandidateDetails">{{row.content||row.category}} · {{row.sourceOrderNo||'独立采购'}} · {{row.buyerName||row.buyerUserId||'—'}}</small><small>剩余可关联 {{money(row.missingInvoice)}}</small><small v-if="form.allowCandidateDetails&&matches(row)">剩余可关联金额与本票一致，请核对采购内容</small></label><button v-if="form.allowCandidateDetails&&!row.expense" class="pm-link-button" type="button" @click="emit('inspect',row)">查看采购单 / 物料</button><input data-money="true" v-validation-field="{ key: ['allocations',draft.invoiceLinks.indexOf(link(row)),'amount'].join('.'), value: link(row).amount, identity: link(row) }" v-if="link(row)" v-model="link(row).amount" aria-label="分摊金额" type="text" inputmode="decimal" min="0.000001" :max="row.missingInvoice" step="0.000001" required @input="link(row).auto=false"/></div>
  <p v-if="!targets.length" class="pm-muted">该开票方暂无可关联记录。请核对名称；辅费发票须先登记运输、卸货费用。也可先保存为待关联。</p>
 </section>
</template>
