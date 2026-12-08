<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { sumMoney } from '../../domain/money.js';
import {computed} from 'vue';


const sectionOrder=computed(()=>(['settlement','finance','agreements','recent-orders','import-summary']));
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import DataTable from '../procurement/DataTable.vue';
import {money, purchaseStatus, agreementStatus, agreementType} from '../../domain/supplier-relations.js';

const props = defineProps({overview:Object, orders:{type:Array,default:()=>[]}, canWrite:Boolean, writeReason:String, rangeText:String});
const emit = defineEmits(['tab','settlement','new-agreement','agreement','order','history']);
const finance = computed(() => props.overview?.financialSummary || {});
const stats = computed(() => props.overview?.statistics || {});
const settlement = computed(() => props.overview?.settlementDefault || {});
const effective = computed(() => settlement.value.effective || {});
const history = computed(() => props.overview?.importSummary);
const agreements = computed(() => [...(props.overview?.agreements || [])].sort((a,b) => {
  const rank = {eligible:0, requested:1, partial:2, tracking:3, future:4, expired:5, completed:6, closed:7};
  return (rank[a.summaryStatus] ?? 3) - (rank[b.summaryStatus] ?? 3);
}));
const active = computed(() => agreements.value.filter(row => !['completed','closed'].includes(row.summaryStatus)));
const previews = computed(() => active.value.length ? active.value.slice(0,2) : agreements.value.slice(0,1));
const ready = computed(() => agreements.value.filter(row => !row.returnCategory && row.achieved && !['completed','closed'].includes(row.summaryStatus) && Number(row.remainingAmount)>0));
const remaining = computed(() => sumMoney(ready.value.map(row=>row.remainingAmount)));
const recent = computed(() => [...props.orders].sort((a,b) => String(b.orderDate).localeCompare(String(a.orderDate)) || String(b.createdAt || '').localeCompare(String(a.createdAt || ''))).slice(0,4));
const metrics = computed(() => [
  ['purchaseTotal','采购订单总额',`${stats.value.orderCount || 0} 张采购订单`],
  ['paidAmount','已付货款','所选订单累计已支付'],['unpaidAmount','未付货款','所选订单尚未支付'],['unbilledAmount','未开票金额','所选订单尚未关联发票'],
]);
const progress = computed(() => [
  ['到货','arrivalAmount','arrivalDueAmount','已到货','未到货','unreceivedAmount'],
  ['开票','invoiceIssuedAmount','invoiceDueAmount','已开票','未开票','invoiceUnissuedAmount'],
  ['付款','paidAmount','payableAmount','已付款','未付款','unpaidAmount'],
]);
const fullMetrics = [
  ['采购订单金额',[['orderAmount','采购订单金额']]],
  ['到货情况',[['arrivalDueAmount','采购应到货金额'],['arrivalAmount','采购到货金额'],['returnAmount','采购退货金额'],['unreceivedAmount','采购未到货金额']]],
  ['开票情况',[['invoiceDueAmount','采购应开票金额'],['invoiceIssuedAmount','采购已开票金额'],['invoiceUnissuedAmount','采购未开票金额']]],
  ['付款情况',[['payableAmount','采购应付金额'],['paidAmount','采购已付款金额'],['unpaidAmount','采购未付款金额']]],
];

function condition(row) {if(row.returnCategory)return `${row.itemName}${row.itemCode ? ' · '+row.itemCode : ''} · ${row.quantityLimit != null ? '累计采购满 '+formatDecimal(row.quantityLimit)+' '+row.unit : row.conditionText}`;return `${row.itemName || '本供应商全部商品'}${row.itemCode ? ` · ${row.itemCode}` : ''}${row.model ? `（${row.model}）` : ''} · 累计采购满 ${row.metric === 'amount' ? money(row.thresholdAmount) : `${formatDecimal(row.thresholdQuantity)} ${row.unit}`}`;}
</script>

<template>
  <div class="pm-supplier-overview" :class="{'pm-supplier-large-metrics':(metrics.some(([key])=>money(stats[key]).length>16))}">
    <div class="pm-metric-strip" aria-label="供应商往来统计">
      <div v-for="[key,label,hint] in metrics" :key="key" class="pm-supplier-metric" :data-supplier-metric="key"><span>{{label}}</span><strong>{{money(stats[key])}}</strong><small>{{hint}}</small></div>
    </div>
    
    <template v-for="section in sectionOrder" :key="section">
    <component :is="('details')" v-if="section==='import-summary' && history" class="pm-card pm-supplier-history" data-supplier-section="import-summary">
      <summary >导入资料与历史往来 · {{history.recordCount}} 条</summary><div class="pm-card-heading"><h3>导入资料与历史往来</h3><button type="button" class="pm-link-button" @click="emit('history')">查看历史明细 {{history.recordCount}} 条 →</button></div>
      <dl v-for="profile in history.profiles" :key="profile.id" class="pm-supplier-rule-fields"><template v-for="[key,label] in [['contact','联系人'],['phone','联系电话'],['settlement','结算方式'],['accountPeriod','账期'],['paymentMethod','支付方式'],['note','备注']]" :key="key"><template v-if="profile[key]"><dt>{{label}}</dt><dd>{{profile[key]}}</dd></template></template></dl>
      <div class="pm-supplier-history-totals"><div v-for="[kind,label] in [['采购订单','历史采购'],['付款','历史付款'],['进项发票','历史发票'],['退货','历史退货']]" :key="kind"><span>{{label}}</span><strong>{{money(history.totals[kind])}}</strong></div></div>
      <p class="pm-inline-info">历史金额按所选日期展示，供对账参考；采购、付款与开票执行汇总按系统单据计算。</p>
    </component>
    <section v-if="section==='settlement'" class="pm-card" data-supplier-section="settlement">
      <div class="pm-card-heading"><h3>{{('结算规则')}}</h3><span>{{effective.sourceLabel || '暂无结算约定'}}</span><ProcurementDisabledHint  :disabled="!canWrite" :reason="writeReason || '当前身份不能维护结算规则。'"><button type="button" class="pm-link-button" :disabled="!canWrite" @click="emit('settlement')">{{('编辑结算规则')}}</button></ProcurementDisabledHint></div>
      <strong class="pm-supplier-settlement-main">{{effective.settlementMethod || effective.settlementTerms || '未记录'}}</strong>
      <dl class="pm-supplier-rule-fields"><dt>账期</dt><dd>{{effective.settlementTerms || '未记录'}}</dd><dt>支付方式</dt><dd>{{effective.paymentMethod || '未记录'}}</dd></dl>
      <p v-if="settlement.mixed" class="pm-inline-info">存在不同订单或账套约定，具体以各采购订单为准。</p>
      <p v-if="effective.note" class="pm-supplier-note">{{effective.note}}</p>
      <details v-if="settlement.sources?.length" class="pm-supplier-rule-sources"><summary>规则来源 {{settlement.sources.length}} 项</summary><div v-for="(row,index) in settlement.sources" :key="index" class="pm-source-list"><div><b>{{row.sourceLabel}}</b><span>{{row.settlementMethod || row.settlementTerms || '未记录'}} · {{row.paymentMethod || '未记录支付方式'}}</span></div></div><p class="pm-inline-info">人工默认值仅作用于后续单据，不覆盖历史快照。</p></details>
    </section>
    <section v-if="section==='agreements'" class="pm-card" data-supplier-section="agreements">
      <div class="pm-card-heading"><h3>{{('待跟进商务约定')}} <span v-if="ready.length" class="pm-supplier-ready">{{ready.length}} 项已达标</span></h3><button class="pm-link-button" type="button" @click="emit('tab','agreements')">查看全部 {{agreements.length}} 项 →</button></div>
      <p v-if="ready.length" class="pm-supplier-agreement-alert">可跟进退款／抵扣 {{money(remaining)}}，已达标约定尚未全部兑现。</p>
      
      <template ><article v-for="row in previews" :key="row.id" class="pm-supplier-agreement-preview pm-supplier-agreement-compact"><strong>{{row.title || row.itemName || agreementType(row.agreementType)}}</strong><button type="button" class="pm-link-button" @click="emit('agreement',row)">查看／跟进</button><p>{{agreementStatus(row.summaryStatus)}} · {{condition(row)}}</p><p>已累计 {{row.metric==='amount'?money(row.progress):`${row.progress ?? (row.returnCategory ? (row.calculationStatus==='unlinked'?'待关联':'待核对') : '—')} ${row.unit}`}} · 负责人 {{row.ownerName || '未记录'}}</p></article></template>
      <div v-if="!previews.length" class="pm-empty"><strong>暂无合作约定</strong><p>例如：累计采购满100件，供应商退还打样费500元。</p><button v-if="canWrite && false" type="button" class="pm-button pm-button-secondary" @click="emit('new-agreement')">新建合作约定</button></div>
      <p v-if="active.length>2" class="pm-inline-info">还有 {{active.length-2}} 项待跟进约定，可在商务合作约定中查看。</p>
    </section>
    <section v-if="section==='finance'" class="pm-card" data-supplier-section="finance">
      <div class="pm-card-heading"><h3>往来汇总</h3><span>所选订单的累计执行情况</span></div>
      <div v-for="[label,done,total,doneLabel,pendingLabel,pending] in progress" :key="label" class="pm-supplier-progress"><strong>{{label}}</strong><div><div><span>{{doneLabel}} {{money(finance[done])}}</span><span>{{pendingLabel}} {{money(finance[pending])}}</span></div><progress v-if="finance[done]!=null" :max="Number(finance[total]) || 1" :value="Math.min(Number(finance[done]),Number(finance[total]))" :aria-label="`${label}金额进度`"/><span v-else class="pm-inline-info">尚有 {{finance.missingReceiptLines}} 项明细缺少仓储回执</span></div></div>
      <details class="pm-supplier-full-finance"><summary>完整金额汇总 · 含退货</summary><section v-for="[title,fields] in fullMetrics" :key="title"><h4>{{title}}</h4><dl class="pm-supplier-rule-fields"><template v-for="[key,label] in fields" :key="key"><dt>{{label}}</dt><dd>{{money(finance[key])}}</dd></template></dl></section><p class="pm-inline-info">到货与退货取仓储当前累计回执，未同步的明细显示待同步；历史导入不计入执行金额。</p></details>
    </section>
    <section v-if="section==='recent-orders'" class="pm-card" data-supplier-section="recent-orders">
      <div class="pm-card-heading"><h3>最近采购订单 <span>{{orders.length}} 张</span></h3><div  class="pm-supplier-list-actions"><slot name="list-actions"/><button type="button" class="pm-link-button" @click="emit('tab','orders')">查看全部 →</button></div></div>
      <DataTable :rows="recent" :columns="[{key:'number',label:'采购订单／内容',width:190},{key:'orderDate',label:'订单日期',width:110},{key:'totalAmount',label:'订单金额',width:110},{key:'unpaidAmount',label:'未付货款',width:110},{key:'status',label:'状态',width:100}]" label="最近采购订单" empty-text="当前日期范围内暂无采购订单" action-label="详情"><template #cell="{row,column,value}"><template v-if="column.key==='number'"><strong>{{value}}</strong><small class="pm-supplier-order-content">{{row.content || '未记录内容'}}</small></template><span v-else-if="column.key==='status'">{{purchaseStatus(value)}}</span><span v-else-if="['totalAmount','unpaidAmount'].includes(column.key)" class="pm-supplier-money">{{money(value)}}</span><span v-else>{{value || '未记录'}}</span></template><template #action="{row}"><button type="button" class="pm-link-button" @click="emit('order',row)">查看明细</button></template></DataTable>
    </section>
    </template>
  </div>
</template>
