<script setup>
import { formatDecimal } from '../../../domain/stock-quantity.js';
import AttachmentUploadButton from '../../procurement/AttachmentUploadButton.vue';
import { sumMoney, moneyInputText } from '../../../domain/money.js';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import { computed, onMounted, onBeforeUnmount, reactive, ref, watch } from 'vue';
import BusinessDialog from '../../procurement/BusinessDialog.vue';
import { UploadCloud, FileText } from '@lucide/vue';
import Control from '../../procurement/ProcurementFilterControl.vue';
import { date, money, label } from '../../../domain/settlement-v3.js';
const invoiceColumnWidths=[220,180,130,100,150,160,120,140,150,90];
const invoiceTableWidth=invoiceColumnWidths.reduce((sum,width)=>sum+width,0);
const props = defineProps({ ws: Object, kind: String, seed: Object, requestLeave: Function, suspended: Boolean });
const emit = defineEmits(['close','saved','dirty-change','busy-change']);
const blank = { ledgerId:props.ws.account === 'all' ? '' : props.ws.account, invoiceNumber:'', invoiceCode:'', invoiceType:'增值税专用发票', issuerName:'', issuerTaxNumber:'', buyerName:'', buyerTaxNumber:'', invoiceDate:date(), purpose:'goods', businessCategory:'purchase', totalAmount:'', baseAmount:null, taxAmount:null, taxRate:null, uppercaseAmount:'', issuerPerson:'', currency:'CNY', faceStatus:'valid', entryMode:'manual', note:'', productLines:[], allocations:[] };
const form = reactive({ ...blank,...invoiceInputValues(props.seed) }), row = ref(null), files=ref([]), error=ref(''), busy=ref(false), baseline=ref(''), saved=ref(null), uploaded=ref(0), recognition=ref(null), jobId=ref('');

const originalUrl=ref(''),originalName=ref(''),originalType=ref('');
function selectFiles(event){files.value=[...event.target.files];const file=files.value[0];if(originalUrl.value)URL.revokeObjectURL(originalUrl.value);originalUrl.value=file?URL.createObjectURL(file):'';originalName.value=file?.name||'';originalType.value=file?.type||'';}
const sourceKind=ref('goods'), sourceId=ref(''), suggestions=ref([]), sourceRows=ref(new Map()),duplicates=ref([]),duplicateAcknowledged=ref(false);
const ledgers=computed(()=>(props.ws.state.server?.ledgers||[]).map(x=>({value:x.id,label:x.name})));
const people=computed(()=>props.ws.metadata.people.map(x=>({value:x.userId,label:x.name})));
const identity=props.ws.identity;
const current=()=>!disposed&&identity===props.ws.identity;
let timer=null, disposed=false, recognitionBaseline={};const recognitionSkipped=ref([]);
const dirty=computed(()=>JSON.stringify(form)!==baseline.value||files.value.length>0||Boolean(saved.value));
watch(dirty,value=>emit('dirty-change',value),{immediate:true});watch(busy,value=>emit('busy-change',value),{flush:'sync'});
const locked=computed(()=>Boolean(saved.value||row.value?.usedForPayment||props.seed?.associationOnly));
const associationLocked=computed(()=>Boolean(saved.value));
const stagedJobIds=ref([]);const stagingIds=new Map();let lastSignature='',operationId=crypto.randomUUID();
const fieldLabels={invoiceNumber:'发票号码',invoiceCode:'发票代码',invoiceDate:'开票日期',issuerName:'销售方',issuerTaxNumber:'销售方税号',buyerName:'购买方',buyerTaxNumber:'购买方税号',baseAmount:'净额',taxAmount:'税额',totalAmount:'价税合计',uppercaseAmount:'金额大写',issuerPerson:'开票人',currency:'币种'};
async function stageOriginals(){recognitionBaseline=JSON.parse(JSON.stringify(form));if(!form.ledgerId||!files.value.length)return;busy.value=true;error.value='';try{for(const file of [...files.value]){const key=`${file.name}:${file.size}:${file.lastModified}`;if(!stagingIds.has(key))stagingIds.set(key,crypto.randomUUID());const result=(await props.ws.gateway.stage(file,form.ledgerId,stagingIds.get(key))).item;stagedJobIds.value.push(result.id);jobId.value=result.id;files.value=files.value.filter(x=>x!==file);void poll();}}catch(cause){error.value=cause.message;}finally{busy.value=false;}}
function close(){if(busy.value)return;const action=()=>emit('close');if(props.requestLeave)props.requestLeave(action,{dirty:dirty.value,discard:action});else action();}
async function initialize(){
  busy.value=true;
  try{if(props.seed?.id){const result=await props.ws.gateway.detail(props.kind,props.seed.id);if(!current())return;row.value=result.item;Object.assign(form,invoiceInputValues(row.value));}
  baseline.value=JSON.stringify(form);}catch(cause){error.value=cause.message;}finally{busy.value=false;}
}
function invoiceInputValue(key, value) {
  if (value == null) return value;
  if (['totalAmount','baseAmount','netAmount','taxAmount','unitPrice','amount'].includes(key)) return moneyInputText(value);
  if (['quantity','taxRate'].includes(key)) return formatDecimal(value, String(value));
  if (['productLines','allocations'].includes(key) && Array.isArray(value)) return value.map(line => Object.fromEntries(
    Object.entries(line).map(([field, raw]) => [field, invoiceInputValue(field,raw)])));
  return value;
}
function invoiceInputValues(source = {}) {
  return Object.fromEntries(Object.entries(source || {}).filter(([key]) => Object.hasOwn(blank,key))
    .map(([key,value]) => [key,invoiceInputValue(key,value)]));
}
function addTaxLine(){form.productLines.push({name:'',specification:'',unit:'',quantity:null,unitPrice:null,taxRate:'13',netAmount:'',taxAmount:'',totalAmount:''});}
function lineChanged(line){
  try {
    if(line.netAmount!==''&&line.taxAmount!=='')line.totalAmount=sumMoney([line.netAmount,line.taxAmount]);
    form.baseAmount=sumMoney(form.productLines.map(x=>x.netAmount));
    form.taxAmount=sumMoney(form.productLines.map(x=>x.taxAmount));
    form.totalAmount=sumMoney([form.baseAmount,form.taxAmount]);
  } catch(cause) { error.value=cause.message; }
}

async function candidates({q:search='',page=1,pageSize=50}={}){
  if(!form.ledgerId)return [];
  const result=await props.ws.gateway.page(sourceKind.value==='expense'?'expenses':'sources',{ledgerId:form.ledgerId,search,page,pageSize,showAll:'1',invoiceCandidates:'1',sourceType:sourceKind.value});
  result.items.forEach(x=>sourceRows.value.set(x.id,x));return {...result,items:result.items.map(x=>({value:x.id,label:`${x.number} · ${x.supplierName||x.issuerName||x.payeeName}`}))};
}
function addAssociation(id=sourceId.value,type=sourceKind.value){if(!id)return;if(form.allocations.some(x=>x.purchaseOrderId===id||x.expenseId===id))return;
  const target=sourceRows.value.get(id);form.allocations.push({purchaseOrderId:type==='goods'?id:null,expenseId:type==='expense'?id:null,amount:target?.missingInvoice||'',number:target?.number||id});sourceId.value='';}
async function recommend(){if(!row.value)return;try{suggestions.value=(await props.ws.gateway.get(`invoices/${row.value.id}/candidates`)).items||[];suggestions.value.forEach(x=>sourceRows.value.set(x.purchaseOrderId||x.expenseId,{...x,missingInvoice:x.total}));}catch(cause){error.value=cause.message;}}
async function recognizeOriginal(attachmentId){
  recognitionBaseline=JSON.parse(JSON.stringify(form));
  busy.value=true;error.value='';
  try{const result=await props.ws.gateway.post(`invoices/${row.value.id}/recognition`,{attachmentId},row.value.version);jobId.value=result.item.id;poll();}catch(cause){error.value=cause.message;}finally{busy.value=false;}
}
async function poll(){
  if(disposed||!jobId.value||props.ws.identity!==identity)return;
  try{const result=(await props.ws.gateway.get(`jobs/${jobId.value}`)).item;
    if(result.status==='done'){recognition.value=result.result;return;}if(result.status==='failed'){error.value=`识别失败：${result.error}。原件已保留，可手工填写。`;return;}
    timer=setTimeout(poll,1500);
  }catch(cause){error.value=cause.message;}
}
function applyRecognition(){if(!recognition.value||locked.value)return;recognitionSkipped.value=[];for(const [key,value] of Object.entries(recognition.value.fields||{})){if(!Object.hasOwn(form,key)||key==='ledgerId')continue;if(JSON.stringify(form[key])!==JSON.stringify(recognitionBaseline[key])){recognitionSkipped.value.push(fieldLabels[key]||'票面明细');continue;}form[key]=invoiceInputValue(key,value);}recognition.value=null;}
const uploadIds=new Map();function uploadCommand(file){const key=`${file.name}:${file.size}:${file.lastModified}`;if(!uploadIds.has(key))uploadIds.set(key,crypto.randomUUID());return uploadIds.get(key);}
async function submit(){if(busy.value||!current())return;busy.value=true;error.value='';
  try{let result=saved.value;
    if(props.ws.fixedLedgerId&&form.ledgerId!==props.ws.fixedLedgerId)throw new Error('节点办理必须使用当前任务的公司账套');
    if(!result&&!duplicateAcknowledged.value){const found=await props.ws.gateway.page('invoices',{issuer:form.issuerName,dateFrom:form.invoiceDate,dateTo:form.invoiceDate,pageSize:20,headerFilters:JSON.stringify({totalAmount:{min:form.totalAmount,max:form.totalAmount}})});duplicates.value=found.items.filter(x=>x.id!==row.value?.id);if(duplicates.value.length)throw new Error('存在同销售方、日期和金额的发票，请核对原件及票号后确认继续。');}
    if(!result){const body={...form,stagedJobIds:stagedJobIds.value};const signature=JSON.stringify(body);if(lastSignature&&lastSignature!==signature)operationId=crypto.randomUUID();lastSignature=signature;body.operationId=operationId;{body.productLines=form.productLines.map(x=>Object.fromEntries(['name','specification','unit','quantity','unitPrice','taxRate','netAmount','taxAmount','totalAmount'].filter(key=>x[key]!=null).map(key=>[key,x[key]])));}body.allocations=form.allocations.map(x=>({purchaseOrderId:x.purchaseOrderId||null,expenseId:x.expenseId||null,amount:x.amount}));
      if(row.value&&(props.seed?.associationOnly||row.value.usedForPayment)){result=(await props.ws.gateway.put(`invoices/${row.value.id}/associations`,{items:body.allocations,operationId},row.value.version)).item;}else result=(await (row.value?props.ws.gateway.put(`${props.kind}/${row.value.id}`,body,row.value.version):props.ws.gateway.post(props.kind,body))).item;saved.value=result;}
    if(!current())return;
    for(const file of files.value.slice(uploaded.value)){await props.ws.gateway.upload('invoice',result.id,file,Number(result.version)+uploaded.value,uploadCommand(file));if(!current())return;uploaded.value++;}
    emit('saved',result);emit('close');
  }catch(cause){error.value=(saved.value?'业务记录已保存；关联或附件尚未全部完成，重试继续办理，不重复登记。':'')+(cause.message||'保存失败，输入已保留');}
  finally{busy.value=false;}
}
watch(()=>[form.issuerName,form.invoiceDate,form.totalAmount],()=>{duplicates.value=[];duplicateAcknowledged.value=false;});
onMounted(initialize);onBeforeUnmount(()=>{disposed=true;clearTimeout(timer);if(originalUrl.value)URL.revokeObjectURL(originalUrl.value);});
</script>
<template>
  <BusinessDialog open :title="'登记发票'" :subtitle="row?.number||row?.invoiceNumber" :busy="busy" :suspended="suspended" :panel-class="'pm-v3-document-dialog pm-v3-invoice-editor'" @close="close">
    <div class="pm-dialog-body">
      <form id="settlement-v3-document" class="pm-v3-document-form pm-v3-invoice-grid" @submit.prevent="submit">

        <section class="pm-v3-editor-section pm-v3-originals pm-v3-invoice-originals">
          <h3>{{'01　上传原始发票'}}</h3>
          <div class="pm-v3-upload-zone"><UploadCloud :size="25" /><div><strong>{{'选择电子发票'}}</strong><span>支持 PDF、XML 及发票图片，容量沿用当前附件限制</span></div><ProcurementDisabledHint  :disabled="busy||Boolean(saved)" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><AttachmentUploadButton><input type="file" multiple :aria-label="'发票原件'" :disabled="busy||Boolean(saved)" @change="selectFiles" /></AttachmentUploadButton></ProcurementDisabledHint></div>
          <p v-for="file in files" :key="file.name" class="pm-v3-file-name">{{file.name}}</p>
          <ProcurementDisabledHint v-if="!row&&files.length" :disabled="busy||!form.ledgerId" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button  type="button" class="pm-button secondary" :disabled="busy||!form.ledgerId" @click="stageOriginals">上传原件并后台识别</button></ProcurementDisabledHint>
          <p v-if="stagedJobIds.length" role="status" class="pm-v3-hint">已保存 {{stagedJobIds.length}} 份原件，登记时关联到本发票。</p>
          <p v-for="file in row?.files" :key="file.id">{{file.filename}} <ProcurementDisabledHint  :disabled="busy" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-link-button" type="button" :disabled="busy" @click="recognizeOriginal(file.id)">识别该原件</button></ProcurementDisabledHint></p><p v-if="jobId&&!recognition" role="status">识别任务已提交；完成后供人工核对。</p><div v-if="recognition"><p>识别结果须人工核对。</p><dl><div v-for="(value,key) in recognition.fields" :key="key"><dt>{{fieldLabels[key]||'识别建议'}}</dt><dd>{{value}}</dd></div></dl><ProcurementDisabledHint  :disabled="locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-button secondary" type="button" :disabled="locked" @click="applyRecognition">采用识别建议并继续核对</button></ProcurementDisabledHint></div><p v-if="recognitionSkipped.length" role="status">保留了识别期间的人工修改：{{recognitionSkipped.join('、')}}。</p>
        </section>
        <section class="pm-v3-editor-section pm-v3-editor-fields"><h3>{{'02　发票票面信息'}}</h3>
          <div class="pm-form-grid">
            <label class="pm-full-field"><span>公司账套 <span class="pm-required" aria-hidden="true">*</span></span><Control v-model="form.ledgerId" type="search-select" :options="ledgers" aria-label="公司账套" :disabled="busy||Boolean(ws.fixedLedgerId)||Boolean(row)||locked||Boolean(form.allocations?.length)" /></label>


              <label><span>发票类别 <span class="pm-required" aria-hidden="true">*</span></span><Control v-model="form.businessCategory" type="select" :clearable="false" :options="[{value:'purchase',label:'采购发票'},{value:'outsource',label:'委外发票'},{value:'expense',label:'辅费发票'},{value:'other',label:'其他进项发票'}]" aria-label="发票业务类别" :disabled="busy||locked" /></label>
              <label><span>发票类型 <span class="pm-required" aria-hidden="true">*</span></span><Control v-model="form.invoiceType" type="search-select" :options="['增值税专用发票','增值税普通发票','电子发票'].map(value=>({value,label:value}))" aria-label="发票类型" :disabled="busy||locked" /></label>
              <label><span>发票号码</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.invoiceNumber" required :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>发票代码</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.invoiceCode" :disabled="busy||locked" /></ProcurementDisabledHint></label>
              <label><span>开票日期</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.invoiceDate" type="date" :max="date()" required :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>币种 <span class="pm-required" aria-hidden="true">*</span></span><Control v-model="form.currency" type="select" :options="['CNY','USD','EUR','HKD','JPY'].map(value=>({value,label:value}))" :clearable="false" aria-label="发票币种" :disabled="busy||locked" /></label>
              <label><span>净额</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input data-money="true" v-model="form.baseAmount" inputmode="decimal" :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>税额</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input data-money="true" v-model="form.taxAmount" inputmode="decimal" :disabled="busy||locked" /></ProcurementDisabledHint></label>
              <label><span>价税合计</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input data-money="true" v-model="form.totalAmount" inputmode="decimal" required :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>票据状态 <span class="pm-required" aria-hidden="true">*</span></span><Control v-model="form.faceStatus" type="select" :options="[{value:'valid',label:'有效'},{value:'void',label:'作废'},{value:'abnormal',label:'异常'}]" :clearable="false" aria-label="票面状态" :disabled="busy||locked" /></label>
              <label><span>销售方</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.issuerName" required :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>开票方税号</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.issuerTaxNumber" :disabled="busy||locked" /></ProcurementDisabledHint></label>
              <label><span>购买方</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.buyerName" :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>受票方税号</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.buyerTaxNumber" :disabled="busy||locked" /></ProcurementDisabledHint></label>
              <label><span>价税合计（大写）</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.uppercaseAmount" :disabled="busy||locked" /></ProcurementDisabledHint></label><label><span>开票人</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="form.issuerPerson" :disabled="busy||locked" /></ProcurementDisabledHint></label>
              <label><span>业务用途</span><Control v-model="form.purpose" type="select" :options="[{value:'goods',label:'货款'},{value:'expense',label:'辅费'},{value:'mixed',label:'混合'}]" :clearable="false" aria-label="发票用途" :disabled="busy||locked" /></label>

          </div><p v-if="form.currency!=='CNY'" class="pm-inline-info">外币发票仅留档，本轮不参与有效结算。</p>
        </section>

        <section  class="pm-v3-editor-section pm-v3-invoice-products"><div class="pm-card-heading"><h3>产品 / 服务明细</h3><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-button secondary" type="button" :disabled="busy||locked" @click="addTaxLine">增加票面明细</button></ProcurementDisabledHint></div><div class="pm-table-scroll pm-settlement-detail-table" :style="{'--pm-settlement-table-width':`${invoiceTableWidth}px`}" tabindex="0" role="region" aria-label="发票产品明细"><table class="pm-table" aria-label="发票产品明细"><colgroup><col v-for="(width,index) in invoiceColumnWidths" :key="index" :style="{width:`${width}px`}" /></colgroup><thead class="pm-table-head"><tr><th>产品 / 服务名称</th><th>规格型号</th><th>数量</th><th>单位</th><th>不含税单价</th><th>金额（不含税）</th><th>税率 %</th><th>税额</th><th>价税合计</th><th>操作</th></tr></thead><tbody><tr v-for="(line,index) in form.productLines" :key="index"><td v-for="field in ['name','specification','quantity','unit','unitPrice','netAmount','taxRate','taxAmount']" :key="field"><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input v-model="line[field]" :aria-label="`第${index+1}行${{name:'产品名称',specification:'规格',unit:'单位',quantity:'数量',unitPrice:'单价',taxRate:'税率',netAmount:'净额',taxAmount:'税额'}[field]}`" :disabled="busy||locked" @change="lineChanged(line)" /></ProcurementDisabledHint></td><td>{{money(line.totalAmount)}}</td><td><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-link-button danger" type="button" :disabled="busy||locked" @click="form.productLines.splice(index,1)">移除</button></ProcurementDisabledHint></td></tr><tr v-if="!form.productLines.length"><td colspan="10" class="pm-empty">未识别到产品明细，可手动增加并核对。</td></tr></tbody></table></div></section>
        <section class="pm-v3-editor-section pm-v3-editor-note"><label><span>备注</span><ProcurementDisabledHint  :disabled="busy||locked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><textarea v-model="form.note" :disabled="busy||locked" maxlength="4000" rows="2" /></ProcurementDisabledHint></label></section>

        <section v-if="duplicates.length" class="pm-v3-editor-section" aria-label="相似发票核对"><p>同销售方、日期及金额已登记：{{duplicates.map(x=>x.invoiceNumber).join('、')}}。</p><label class="pm-inline-check"><input v-model="duplicateAcknowledged" type="checkbox" />已核对原件与票号，确认是不同发票</label></section>
        <section  class="pm-v3-editor-section pm-v3-invoice-associations"><h3>03　关联业务单据</h3><p class="pm-v3-hint">根据开票方、产品、单价和金额推荐同一公司主体下的业务；已申请或已支付的归属继续保护。</p><div class="pm-v3-toolbar"><Control v-model="sourceKind" type="select" aria-label="关联来源类型" :options="[{value:'goods',label:'采购／委外'},{value:'expense',label:'辅费'}]" :clearable="false" :disabled="busy||associationLocked" /><Control v-model="sourceId" type="search-select" aria-label="搜索可关联单据" :fetch-options="candidates" :fetch-key="`${form.ledgerId}:${sourceKind}`" :disabled="busy||associationLocked||!form.ledgerId" /><ProcurementDisabledHint  :disabled="!sourceId||busy||associationLocked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-button secondary" type="button" :disabled="!sourceId||busy||associationLocked" @click="addAssociation()">添加关联</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="row" :disabled="busy" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button  class="pm-button secondary" type="button" :disabled="busy" @click="recommend">推荐匹配</button></ProcurementDisabledHint></div>
          <p v-for="(item,index) in form.allocations" :key="index" class="pm-v3-association"><span>{{item.number||item.purchaseOrderId||item.expenseId}}</span><ProcurementDisabledHint  :disabled="busy||associationLocked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><input data-money="true" v-model="item.amount" inputmode="decimal" :aria-label="`第${index+1}项关联金额`" :disabled="busy||associationLocked" /></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="busy||associationLocked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-link-button danger" type="button" :disabled="busy||associationLocked" @click="form.allocations.splice(index,1)">移除</button></ProcurementDisabledHint></p><p v-for="candidate in suggestions" :key="candidate.purchaseOrderId||candidate.expenseId">{{candidate.number}} · 匹配 {{candidate.score}} 分 · {{candidate.reason}} <ProcurementDisabledHint  :disabled="busy||associationLocked" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-link-button" type="button" :disabled="busy||associationLocked" @click="addAssociation(candidate.purchaseOrderId||candidate.expenseId,candidate.purchaseOrderId?'goods':'expense')">确认关联</button></ProcurementDisabledHint></p><p v-if="!form.allocations.length" class="pm-v3-hint">尚未选择业务，可以先保存为待关联发票。</p>
        </section>
        <aside  class="pm-v3-invoice-preview" aria-label="发票原件预览"><h3>发票原件预览</h3><div class="pm-v3-original-preview"><img v-if="originalUrl&&originalType.startsWith('image/')" :src="originalUrl" :alt="originalName" /><iframe v-else-if="originalUrl&&originalType==='application/pdf'" :src="originalUrl" title="发票PDF原件预览" /><div v-else class="pm-v3-preview-empty"><FileText :size="36" /><p>{{originalName||'上传电子发票后，在这里预览并核对票面'}}</p></div></div><p class="pm-v3-hint">保存后进入发票台账，可继续查看、编辑和关联。</p></aside>
      </form>
    </div>
    <p v-if="error" class="pm-settlement-error" role="alert">{{error}}</p>
    <footer class="pm-dialog-footer"><ProcurementDisabledHint  :disabled="busy" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-button secondary" type="button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint  :disabled="busy" :reason="busy?'正在读取或保存，请稍候。':locked?'此记录已保存或已用于付款，受保护字段不能修改。':'请先选择公司账套并完成关联信息，或等待候选读取完成。'"><button class="pm-button" form="settlement-v3-document" type="submit" :disabled="busy">{{busy?'正在保存…':saved?'继续完成登记':'保存到发票台账'}}</button></ProcurementDisabledHint></footer>
  </BusinessDialog>
</template>
