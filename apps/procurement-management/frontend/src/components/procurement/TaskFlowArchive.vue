<script setup>
import { formatMoney } from '../../domain/money.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import {computed,ref,watch} from 'vue';
import DataTable from './DataTable.vue';
import StatusBadge from './StatusBadge.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import BusinessDialog from './BusinessDialog.vue';
const props=defineProps({detail:Object,data:Object,purchases:Array,expenses:Array,checks:Array,editable:Boolean,disabledReason:String,busy:Boolean,suspended:Boolean});
const emit=defineEmits(['purchase','files','covered-change']);
const receipt=ref(null);
watch(()=>Boolean(receipt.value),value=>emit('covered-change',value),{flush:'sync'});
const columns=items=>items.map(([key,label,width=180])=>({key,label,width}));
const documentColumns=columns([['type','资料类型',140],['number','单据编号',210],['content','内容 / 状态',270]]);
const voucherColumns=columns([['type','资料类型',140],['number','单据编号',210],['amount','金额',140],['files','凭证附件',220]]);
const status=value=>({draft:'草稿',registered:'已登记',void:'已作废',pending:'待核验',verified:'已核验',rejected:'已退回',pool:'待财务处理',running:'处理中',partial:'部分付款',done:'已付款',ordered:'已下单',approved:'已审批',completed:'已完成',qualified:'合格'})[value]||value;
const vouchers=computed(()=>[...props.expenses.map(row=>({...row,type:'辅费'})),...(props.data.invoices||[]).map(row=>({...row,type:'进项发票',number:row.invoiceNumber,amount:row.totalAmount})),...(props.data.requests||[]).flatMap(row=>(row.transactions||[]).filter(tx=>!tx.isVoid).map(tx=>({...tx,type:'付款凭证',number:tx.bankVoucher||tx.number,files:row.files||[]})))]);
const archive=computed(()=>props.detail.taskFlow.archive);
const archiveFiles=computed(()=>props.detail.nodes.find(row=>row.id==='archive')?.tables.find(table=>table.id==='archive-files')?.rows.map(row=>({id:row.attachmentId,filename:row.filename}))||[]);
const receiptFields=computed(()=>receipt.value?[['回执编号',receipt.value.number],['状态',status(receipt.value.status)],['到货数量',receipt.value.receipt.receivedQuantity],['已检验数量',receipt.value.receipt.inspectedQuantity],['合格 / 入库数量',receipt.value.receipt.qualifiedQuantity],['异常数量',receipt.value.receipt.abnormalQuantity],['回传时间',receipt.value.receipt.asOf],['物流公司',receipt.value.receipt.sourceSnapshot?.carrier],['物流单号',receipt.value.receipt.sourceSnapshot?.trackingNumber],['仓库说明',receipt.value.receipt.sourceSnapshot?.note]]:[]);
</script>
<template>
 <div class="pm-flow-checks"><div v-for="row in checks" :key="row.key"><div><strong>{{row.label}}</strong><small>{{row.detail}}</small></div><StatusBadge :value="row.done?'已完成':'待处理'"/></div></div>
 <h4>采购与仓库资料</h4>
 <DataTable :rows="data.documents||[]" :columns="documentColumns" label="采购与仓库资料" action-label="操作" simple-empty empty-text="暂无记录"><template #cell="{row,column,value}"><div v-if="column.key==='content'" class="pm-cell-stack"><strong>{{value||'—'}}</strong><small>{{status(row.status)}}</small></div><span v-else>{{value||'—'}}</span></template><template #action="{row}"><button v-if="row.purchaseId" class="pm-link" type="button" @click="emit('purchase',purchases.find(item=>item.id===row.purchaseId))">查看合同</button><button v-if="row.receipt" class="pm-link" type="button" @click="receipt=row">查看回执</button></template></DataTable>
 <div class="pm-section-heading"><h4>辅费、发票与付款凭证</h4><span class="pm-muted">{{vouchers.length}} 份</span></div>
 <DataTable :rows="vouchers" :columns="voucherColumns" label="辅费、发票与付款凭证" simple-empty empty-text="暂无记录"><template #cell="{column,value}"><TaskFlowFiles v-if="column.key==='files'" :files="value"/><span v-else-if="column.key==='amount'">¥ {{formatMoney(value)}}</span><span v-else>{{column.key==='status'?status(value):value||'—'}}</span></template></DataTable>
 <div class="pm-section-heading"><h4>补充归档附件</h4><ProcurementDisabledHint :disabled="!editable||busy" :reason="!editable ? disabledReason : busy ? '正在办理操作，请稍候再试。' : ''"><button class="pm-button" type="button" :disabled="!editable||busy" @click="emit('files')">添加附件</button></ProcurementDisabledHint></div><TaskFlowFiles :files="archiveFiles"/>
 <dl v-if="archive?.status==='completed'" class="pm-fields-grid" aria-label="归档信息"><div><dt>归档人</dt><dd>{{archive.archivedByName||archive.archivedByUserId}}</dd></div><div><dt>归档时间</dt><dd>{{archive.archivedAt}}</dd></div><div><dt>归档说明</dt><dd>{{archive.conclusion||'无'}}</dd></div></dl>
 <BusinessDialog v-if="receipt" open title="仓库回执" :subtitle="receipt.number" wide :suspended="suspended" @close="receipt=null"><div class="pm-dialog-body"><dl class="pm-fields-grid"><div v-for="[label,value] in receiptFields" :key="label"><dt>{{label}}</dt><dd>{{value??'未回传'}}</dd></div></dl></div><footer class="pm-dialog-footer"><button class="pm-button" type="button" @click="receipt=null">关闭</button></footer></BusinessDialog>
</template>
