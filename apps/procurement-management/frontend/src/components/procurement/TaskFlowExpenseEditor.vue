<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import ProcurementFilterControl from './ProcurementFilterControl.vue';
import {computed,ref,watch} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import {splitExpenseAmount} from '../../domain/task-flow-settlement.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props=defineProps({form:Object,draft:Object,settings:Object,people:Array});
const search=ref(''),mode=ref('amount'),error=ref('');
const paymentReason='辅费已申请付款，类别、收款方、付款资料和分摊已锁定；费用说明仍可补充。';
const identityReason='辅费已关联发票或付款，金额和开票方已锁定。';
const peopleOptions=computed(()=>(props.people||[]).map(row=>({value:row.userId,label:row.name,searchText:[row.userId,row.pinyin,row.pinyinInitials].filter(Boolean).join(' ')})));
const targets=computed(()=>props.form.purchases.length?props.form.purchases.map(row=>({...row,id:row.id||row.purchaseOrderId})):props.form.taskId?[{id:props.form.taskId,number:'整单费用',supplierName:'当前采购任务',task:true}]:[]);
const visible=computed(()=>targets.value.filter(row=>`${row.number} ${row.supplierName}`.includes(search.value.trim())));
const selected=row=>props.draft.allocations.find(item=>(row.task?item.taskId:item.purchaseOrderId)===row.id);
function toggle(row,checked){if(props.form.paymentLocked)return;if(checked)props.draft.allocations.push({purchaseOrderId:row.task?null:row.id,taskId:row.task?row.id:null,amount:'',auto:true});else props.draft.allocations.splice(props.draft.allocations.indexOf(selected(row)),1);}
watch(()=>props.draft.amount,value=>{if(!props.form.paymentLocked&&props.draft.allocations.length===1&&props.draft.allocations[0].auto)props.draft.allocations[0].amount=String(value);});
function distribute(){if(props.form.paymentLocked)return;try{const chosen=targets.value.filter(selected);const amounts=splitExpenseAmount(props.draft.amount,chosen,mode.value);chosen.forEach((row,index)=>Object.assign(selected(row),{amount:amounts[index],auto:false}));error.value='';}catch(cause){error.value=cause.message;}}
const selection = useListRangeSelection(() => visible.value, {
  selected: row => Boolean(selected(row)),
  eligible: () => !props.form.paymentLocked,
  update: toggle,
  scope: () => [props.draft, search.value],
});
</script>
<template>
 <label class="pm-field">费用类别<ProcurementDisabledHint :disabled="form.paymentLocked" :reason="paymentReason"><select v-validation-field="{ key: 'category', value: draft.category }" v-model="draft.category" :disabled="form.paymentLocked" required aria-label="费用类别"><option v-for="value in settings.purchaseExpenseCategories" :key="value">{{value}}</option></select></ProcurementDisabledHint></label>
 <label class="pm-field">辅费金额<ProcurementDisabledHint :disabled="form.identityLocked" :reason="identityReason"><input data-money="true" v-validation-field="{ key: 'amount', value: draft.amount }" v-model="draft.amount" :readonly="form.identityLocked" type="text" inputmode="decimal" min="0.000001" step="0.000001" required/></ProcurementDisabledHint></label>
 <label class="pm-field">服务商 / 开票方<ProcurementDisabledHint :disabled="form.identityLocked" :reason="identityReason"><input v-validation-field="{ key: 'issuerName', value: draft.issuerName }" v-model="draft.issuerName" :readonly="form.identityLocked" aria-label="服务商 / 开票方" required/></ProcurementDisabledHint><small>例如运输公司、卸货服务商。</small></label>
 <label class="pm-field">收款账户<input v-validation-field="{ key: 'bankAccount', value: draft.bankAccount }" v-model="draft.bankAccount"/></label>
 <label class="pm-field">开户银行<input v-validation-field="{ key: 'bankName', value: draft.bankName }" v-model="draft.bankName"/></label>
 <label class="pm-field">结算约定<select v-validation-field="{ key: 'settlementText', value: draft.settlementText }" v-model="draft.settlementText" aria-label="结算约定"><option>现付</option><option>月结</option><option>承兑</option></select></label>
 <label class="pm-field">月结账期（天）<input v-validation-field="{ key: 'monthlyDays', value: draft.monthlyDays }" v-model="draft.monthlyDays" type="number" min="1" max="365" :required="draft.settlementText==='月结'"/></label>
 <label class="pm-field">支付方式<select v-validation-field="{ key: 'paymentMethod', value: draft.paymentMethod }" v-model="draft.paymentMethod" aria-label="支付方式"><option v-for="value in settings.paymentMethods" :key="value">{{value}}</option></select></label>
 <label class="pm-field pm-field-wide">费用说明<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="2"/></label>
 <label class="pm-field">实际收款方<ProcurementDisabledHint :disabled="form.paymentLocked" :reason="paymentReason"><input v-validation-field="{ key: 'payeeName', value: draft.payeeName }" v-model="draft.payeeName" :readonly="form.paymentLocked" aria-label="实际收款方" required/></ProcurementDisabledHint><small>员工垫付时填写员工姓名，发票仍归服务商。</small></label>
 <label class="pm-field">补票责任人<PlatformSearchSelect v-validation-field="{ key: 'invoiceOwnerUserId', value: draft.invoiceOwnerUserId }" v-model="draft.invoiceOwnerUserId" :options="peopleOptions" aria-label="补票责任人" :required="draft.invoiceLater" :menu-z-index="180"/></label>
 <label class="pm-field">预计补票日期<input v-validation-field="{ key: 'invoiceDueDate', value: draft.invoiceDueDate }" v-model="draft.invoiceDueDate" type="date" :required="draft.invoiceLater"/></label>
 <label class="pm-field">付款资料<ProcurementDisabledHint :disabled="form.paymentLocked" :reason="paymentReason"><select v-validation-field="{ key: 'invoiceLater', value: draft.invoiceLater }" v-model="draft.invoiceLater" :disabled="form.paymentLocked" aria-label="付款资料"><option :value="false">先票后付</option><option :value="true">申请先付后票（财务确认）</option></select></ProcurementDisabledHint></label>
 <label class="pm-field pm-field-wide">先付后票原因<textarea v-validation-field="{ key: 'invoiceLaterReason', value: draft.invoiceLaterReason }" v-model="draft.invoiceLaterReason" :required="draft.invoiceLater" rows="2"/></label>
 <section class="pm-field-wide pm-info-section">
  <h4>采购单分摊</h4><p>一笔费用可分摊到多个采购单，合计不得超过费用金额。</p>
  <div class="pm-toolbar"><ProcurementDisabledHint :disabled="form.paymentLocked" :reason="paymentReason"><select v-validation-field="{ key: 'mode', value: mode }" v-model="mode" :disabled="form.paymentLocked" aria-label="辅费分摊方式"><option value="amount">按采购金额</option><option value="quantity">按采购数量</option><option value="weight">按重量</option></select></ProcurementDisabledHint><ProcurementDisabledHint :disabled="form.paymentLocked" :reason="paymentReason"><button class="pm-button" type="button" :disabled="form.paymentLocked" @click="distribute">分摊到已选采购单</button></ProcurementDisabledHint><small>可逐单修改，尾差自动归到最后一单。</small></div>
  <ProcurementFilterControl inline v-validation-field="{ key: 'search', value: search }" v-model="search" type="search" aria-label="搜索采购单、供应商" placeholder="搜索采购单、供应商"/>
  <div v-for="row in visible" :key="row.id" class="pm-flow-allocation"><label><ProcurementDisabledHint :disabled="form.paymentLocked" :reason="paymentReason"><input type="checkbox" :disabled="form.paymentLocked" :checked="Boolean(selected(row))" :aria-label="`分摊至${row.number}`" v-bind="selection.bind(row)"/></ProcurementDisabledHint>{{row.number}} · {{row.supplierName}}</label><ProcurementDisabledHint v-if="selected(row)" :disabled="form.paymentLocked" :reason="paymentReason"><input data-money="true" v-validation-field="{ key: ['allocations',draft.allocations.indexOf(selected(row)),'amount'].join('.'), value: selected(row).amount, identity: selected(row) }" v-model="selected(row).amount" :readonly="form.paymentLocked" aria-label="辅费分摊金额" type="text" inputmode="decimal" min="0.000001" step="0.000001" required @input="selected(row).auto=false"/></ProcurementDisabledHint></div>
  <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
 </section>
</template>
