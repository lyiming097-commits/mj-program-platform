<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import OperationLedgerField from './OperationLedgerField.vue';
import { operationState, recordLedger, singleLedger, requireOperationLedger } from '../../domain/operation-ledger.js';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { createValidationGate } from '../../validation/validation-gate.js';
const validation = createValidationGate();
import { serverFieldErrors } from '../../domain/form-validation.js';
import { procurementRules } from '../../validation/procurement-rules.js';
import { procurementFieldErrors } from '../../validation/procurement-errors.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, defineComponent, h, nextTick, ref, watch } from "vue";
import BusinessDialog from "./BusinessDialog.vue";
// The same form can belong to an existing document window without a second modal.
const FormSurface = defineComponent({
  inheritAttrs: false,
  props: { embedded: Boolean },
  setup(surface, { attrs, slots }) {
    return () => surface.embedded
      ? h('div', { class: 'pm-inline-purchase-form' }, slots.default?.())
      : h(BusinessDialog, attrs, slots);
  },
});
import UrgeEditor from './UrgeEditor.vue';
import ServerReminderEditor from './ServerReminderEditor.vue';
import WorkshopNodeEditor from './WorkshopNodeEditor.vue';
import ProductFieldEditor from './ProductFieldEditor.vue';
import { productFieldLabels } from '../../domain/product-details.js';
import PreparationEditor from './PreparationEditor.vue';
import InventoryCallEditor from './InventoryCallEditor.vue';
import IntakeEditor from "./IntakeEditor.vue";
import IntakeDialog from "./IntakeDialog.vue";
import PurchaseActionEditor from "./PurchaseActionEditor.vue";
import StockParameterEditor from "./StockParameterEditor.vue";
import DemandEditor from "./DemandEditor.vue";
import PurchaseDemandEditor from './PurchaseDemandEditor.vue';
import { isContractCurrent } from "../../domain/contracts.js";
import PurchasePlanEditor from "./PurchasePlanEditor.vue";
import PurchaseEditor from "./PurchaseEditor.vue";
import PurchaseDocumentEditor from './PurchaseDocumentEditor.vue';
import PurchaseContractEditorActions from './PurchaseContractEditorActions.vue';
import PurchaseReviewActions from './PurchaseReviewActions.vue';
import WarehouseDispatchConfirmation from './WarehouseDispatchConfirmation.vue';
import ContractOriginalDrawer from './ContractOriginalDrawer.vue';
import StatusBadge from './StatusBadge.vue';
import { PURCHASE_LABELS } from '../../domain/constants.js';
import { canApprove, canEditPurchase } from '../../domain/access.js';

import { useContractValidation } from '../../composables/useContractValidation.js';
import { useContractActions } from '../../composables/useContractActions.js';
import { useContractPrefill } from '../../composables/useContractPrefill.js';
import '../../styles/purchase-editor.css';
import ProcurementLoadingState from "../common/ProcurementLoadingState.vue";
import {
  formDraft,
  FORM_TITLES,
  FORM_COMMANDS,
} from "../../domain/form-drafts.js";
const props = defineProps({
  form: Object,
  state: Object,
  suspended: Boolean,
  command: Function,
  contractWindow: Boolean,
  embedded: Boolean,
  writable: { type: Boolean, default: true },
});
const emit = defineEmits(["close", "saved", "dirty-change", "busy-change", "action"]);
const previewImage = ref("");
const orderEditor = ref(null);
const urgeTab = ref('new');
const draft = ref(null),
  errors = ref({}),
  error = ref(""),
  snapshot = ref(""),
  busy = ref(false),
  contractSaving = ref(false),
  contractBusyAction = ref("");

const business=useProcurementBusiness();
const operationStock=ref(null),ledgerLoading=ref(false),ledgerFailure=ref('');
const inheritedLedger=computed(()=>{
 const ids=props.form?.purchaseIds;
 if(ids?.length)return singleLedger(ids.map(id=>props.state.purchases.find(row=>row.id===id)));
 const task=props.state.tasks.find(row=>row.id===props.form?.taskId);
 const purchase=props.state.purchases.find(row=>row.id===(props.form?.purchaseId||draft.value?.id));
 return recordLedger(task||purchase||props.form?.reminder)||draft.value?.server?.ledgerId||'';
});
const ledgerId=computed(()=>inheritedLedger.value||draft.value?.ledgerId||'');
const ledgerLocked=computed(()=>Boolean(inheritedLedger.value));
const ledgerLinked=computed(()=>Boolean(draft.value?.allocations?.length||draft.value?.relatedOrderId||draft.value?.taskId||draft.value?.documentId||draft.value?.documentLineId));
const formState=computed(()=>{
 const scoped=(operationState(props.state,ledgerId.value));
 return operationStock.value?{...scoped,inventory:[...scoped.inventory.filter(row=>row.id!==operationStock.value.id),operationStock.value]}:scoped;
});
const scopedProps=new Proxy(props,{get(target,key){return key==='state'?formState.value:target[key];}});
function clearLedgerLinks(){if(draft.value){draft.value.allocations=[];for(const key of ['relatedOrderId','taskId','productId','splitId','documentId','documentLineId'])if(key in draft.value)draft.value[key]='';if(props.form?.kind==='purchase')draft.value.purpose='独立采购';}}
let ledgerRequest=0;
async function changeLedger(value){
 if(!draft.value)return;
 draft.value.ledgerId=value;operationStock.value=null;ledgerFailure.value='';
 draft.value.buyerCompany=props.state.server?.ledgers.find(row=>row.id===value)?.name||'';
 const request=++ledgerRequest,form=props.form;
 if(!form?.stockId||!value)return;
 ledgerLoading.value=true;
 try{
  const result=await business.stockDetail(form.stockId,value);
  if(request!==ledgerRequest||form!==props.form||draft.value?.ledgerId!==value)return;
  operationStock.value=result.item;
  if(form.kind==='stockSettings')draft.value={...result.item,ledgerId:value,expectedVersion:result.item.server?.version};
  else if(form.kind==='demand'){
   const fresh=formDraft({...form,suggested:result.item.suggested},formState.value);
   draft.value.products=fresh.products;
  }
 }catch(cause){if(request===ledgerRequest){ledgerFailure.value=cause.message;error.value=cause.message;}}
 finally{if(request===ledgerRequest)ledgerLoading.value=false;}
}
const contractValidation = useContractValidation({ draft, errors, error,
  enabled: () => props.form?.kind === 'purchase',
  server: () => Boolean(props.state.server),
});
const { formElement } = contractValidation;
watch(() => props.embedded && props.form, async form => {
  if (!form) return;
  await nextTick();
  const root = formElement.value?.$el || formElement.value;
  // Focusing a combobox opens its menu; an inline edit starts on the existing dialog.
  root?.closest('[role="dialog"]')?.focus({ preventScroll: true });
}, { immediate: true, flush: 'post' });
const active = computed(() => Boolean(props.form));
const approvalAllowed = computed(() => canApprove(props.state));
const task = computed(() =>
  props.state.tasks.find((t) => t.id === props.form?.taskId),
);
const purchase = computed(() =>
  props.state.purchases.find((p) => p.id === props.form?.purchaseId),
);
const dispatchItems = computed(() => {
  const ids = props.form?.purchaseIds?.length
    ? props.form.purchaseIds
    : props.form?.purchaseId ? [props.form.purchaseId] : [];
  return [...new Set(ids)].map(id => props.state.purchases.find(row => row.id === id)).filter(Boolean);
});
const contractPurchase = computed(() => props.state.purchases.find(p => p.id === (props.form?.purchaseId || draft.value?.id)));
const contractReadonly = computed(() => ['purchase','purchaseOrder'].includes(props.form?.kind) && (props.contractWindow || (contractPurchase.value)) && (
  (!props.writable && !contractSaving.value && !busy.value) || !canEditPurchase(props.state, contractPurchase.value)
  || !['draft', 'returned'].includes(contractPurchase.value?.status)
  || contractPurchase.value?.contractKind==='outsourcing' && props.state.server?.access?.features?.separateOutsourceDocumentEditing!==true
));
const prefill = useContractPrefill({ props: scopedProps, draft, readonly: contractReadonly, business });
const contract = useContractActions({ props:scopedProps, draft, snapshot, busy, saving: contractSaving, busyAction: contractBusyAction, readonly: contractReadonly, validation: contractValidation, previewImage, errors, error, emit, prefill });
const { autosave, documentAction: contractAction, command: contractCommand } = contract;
watch([busy, contractSaving], ([acting, saving]) => emit('busy-change', acting || saving), { flush: 'sync' });
const submitLabel = computed(
  () =>
    ({
      productField:['delivery','remark'].includes(draft.value?.field)?'保存备注':'保存退出',workshopNode:"保存完成登记",quantityRevision:"确认调整并重新制作",warehouseDispatch:"确认下推",urge:"发出催办",completeUrge:"确认办结",preparation:"保存执行登记",inventoryCall:"保存登记",requestSourceChange: "确认退回", linkPurchase: "保存关联",
      demand: draft.value?.id ? "保存并重新提交" : draft.value?.kind === 'stock' ? '提交备库申请' : draft.value?.kind === 'purchase' ? '保存采购需求' : "保存需求",
      review: draft.value?.decision === "return" ? "退回修改" : "审批通过",
      receive: "确认接收",
      purchase: "保存合同草稿", purchaseOrder: draft.value?.contractKind==='outsourcing'?'保存委外单':'保存采购单',
      outsourcingStatus:purchase.value?.status==='approved'?'确认已下发':'确认加工完成',
      purchasePlan: "保存采购计划",
      purchaseReview:
        draft.value?.decision === "return" ? "退回修改" : "审批通过",
      follow: "保存跟进",
      return: "提交退货申请",
      returnUpdate: draft.value?.action === "cancel" ? "确认撤销" : draft.value?.action === "ship" ? "保存物流" : draft.value?.close ? "关闭退货跟进" : "保存处理中",
      stockSettings: "保存参数",
      cancelStock: "确认撤销",
    })[props.form?.kind],
);
watch(
  () => props.form,
  (form) => {
    if (!form) {
      draft.value = null;
      emit("dirty-change", false);
      return;
    }
    ledgerRequest++;operationStock.value=null;ledgerLoading.value=false;ledgerFailure.value='';
    const owner=recordLedger(props.state.tasks.find(row=>row.id===form.taskId)||props.state.purchases.find(row=>row.id===form.purchaseId)||form.reminder);
    const selected=owner||(props.state.context.account==='all'?'':props.state.context.account);
    draft.value = {...formDraft(form, (operationState(props.state,selected))),ledgerId:selected};
    if((form.stockId)&&selected)void changeLedger(selected);
    urgeTab.value = form.kind === 'myUrges' ? form.tab || 'sent' : 'new';
    snapshot.value = JSON.stringify(draft.value);
    errors.value = {};
    previewImage.value = "";
    error.value = "";
    void prefill.start();
  },
  { immediate: true },
);
watch(contractReadonly, () => { if (props.form?.kind === 'purchase') void prefill.start(); });
watch(
  [draft, snapshot],
  ([value]) =>
    emit(
      "dirty-change",
      active.value && (JSON.stringify(value) !== snapshot.value),
    ),
  { deep: true },
);
function clearSupplyFailure() {
  if (props.form?.kind !== 'purchaseOrder' || !errors.value.supplier) return;
  if (error.value === errors.value.supplier) error.value = '';
  delete errors.value.supplier;
}
watch(() => props.form?.kind === 'purchaseOrder' && draft.value?.supplier, clearSupplyFailure);
async function preparationAction(kind,payload){
 if(busy.value)return;
 error.value='';errors.value={};
 try{
  if(JSON.stringify(draft.value)!==snapshot.value){if(!validation.validate())return;await props.command('savePreparation',JSON.parse(JSON.stringify(draft.value)));snapshot.value=JSON.stringify(draft.value);emit('dirty-change',false);await nextTick();}
  emit('action',kind,payload);
 }catch(reason){errors.value=serverFieldErrors(reason);error.value=reason.message;}
}
async function remindInventory(){
 if(busy.value)return;
 try{
  await props.command('remindInventoryWarehouse',{taskId:draft.value.taskId,productId:draft.value.productId,splitId:draft.value.splitId});
  await nextTick();
  const updated=formDraft(props.form,props.state);
  draft.value.handoff=updated.handoff;
  const saved=JSON.parse(snapshot.value);saved.handoff=updated.handoff;snapshot.value=JSON.stringify(saved);
  error.value='';
 }catch(reason){error.value=reason.message;}
}
async function focusInvalidField() {
  if ((props.form?.kind === 'purchase')) return contractValidation.focusInvalidField();
  const root = formElement.value?.$el || formElement.value;
  const invalid = root?.querySelector('[aria-invalid="true"]');
  invalid?.closest('details')?.setAttribute('open', '');
  await nextTick();
  invalid?.focus();
}
async function submit(decision) {
  {try{requireOperationLedger(props.state,ledgerId.value);if(ledgerLoading.value)throw new Error('正在读取所选账套数据，请稍候。');if(ledgerFailure.value)throw new Error(ledgerFailure.value);}catch(cause){error.value=cause.message;return;}}
  if ((props.form?.kind === 'purchase')) return contract.retrySave();
  if (busy.value || ['purchase','purchaseOrder'].includes(props.form.kind) && contractReadonly.value) return;
  if (['review', 'purchaseReview'].includes(props.form.kind) && !approvalAllowed.value) {
    error.value = '需要应用管理员或采购主管审批权限。';
    return;
  }
  if (['approve', 'return'].includes(decision)) draft.value.decision = decision;
  if (props.form.kind !== 'purchase' && !validation.validate({ action: draft.value.decision })) return;
  if ((props.form.kind === 'review' || (props.form.kind === 'purchaseReview')) && draft.value.decision === 'return' && !draft.value.note.trim()) {
    errors.value = { note: '请填写退回原因' }; error.value = '请填写退回原因';
    await nextTick();
    if (props.form.kind === 'review') document.querySelector('.pm-intake-dialog textarea')?.focus();
    else await focusInvalidField();
    return;
  }
  busy.value = true;

  error.value = "";
  errors.value = {};
  let result,
    success = false;
  try {
    if (props.form.kind === 'purchaseOrder') await orderEditor.value?.validateSupply();
    if(props.state.server&&props.form.kind==='purchase'&&draft.value.server?.lineId&&JSON.stringify(draft.value)===snapshot.value){
      result={purchaseId:draft.value.server.lineId};
    }else result = await props.command(
      props.form.kind==='outsourcingStatus'?(purchase.value?.status==='approved'?'orderPurchase':'completeOutsourcing'):FORM_COMMANDS[props.form.kind],
      props.state.server&&['urge','completeUrge'].includes(props.form.kind)?draft.value:JSON.parse(JSON.stringify(draft.value)),
    );
    snapshot.value = JSON.stringify(draft.value);
    emit("dirty-change", false);
    success = true;
  } catch (reason) {
    errors.value = reason.code === 'SUPPLIER_ITEM_UNAVAILABLE'
      ? {supplier: reason.message}
      : procurementFieldErrors(props.form.kind,contractValidation.fieldErrors(reason));
    error.value = reason.message || "操作失败，请重试。";
  } finally {
    busy.value = false;

    if (!success) {
      await nextTick();
      await focusInvalidField();
    }
  }
  if (success && props.form.kind === 'urge' && !props.state.server) urgeTab.value = 'current';
  else if (success) emit("saved", result);
}
</script>
<template>
  <IntakeDialog :validation-gate="validation" v-if="form && task && draft && ['review', 'receive'].includes(form.kind)" :form="form" :task="task" :state="formState" :draft="draft" :errors="errors" :error="error" :busy="busy" :suspended="contract.original.preview.value || suspended" @close="!busy && emit('close')" @submit="submit" />
  <FormSurface
    v-else-if="!['review', 'receive'].includes(form?.kind)"
    :embedded="embedded"
    :open="active"
    :title="
      form?.kind === 'productField' ? productFieldLabels[draft?.field] : form?.kind === 'demand' && draft?.id
        ? '修改来源需求'
        : form?.kind === 'demand' && draft?.kind === 'purchase' ? '新增采购需求'
        : form?.kind === 'preparation' ? (draft?.action==='车间生产'?'车间生产登记':`${draft?.action}登记`)
        : form?.kind === 'outsourcingStatus' ? (purchase?.status==='approved'?'确认已下发？':'确认加工完成？')
        : form?.kind === 'purchase' && contractReadonly ? (draft?.contractKind === 'outsourcing' ? '委外加工合同' : '采购合同')
        : form?.kind === 'purchase' && draft?.contractKind==='outsourcing' ? '委外合同制作 · 加工合同'
        : form?.kind === 'purchaseOrder' && draft?.contractKind==='outsourcing' ? '编辑委外单' : FORM_TITLES[form?.kind]
    "
    :panel-class="(form?.kind === 'warehouseDispatch') ? 'pm-warehouse-dispatch-dialog' : (['purchase','purchaseOrder'].includes(form?.kind)) ? `pm-purchase-editor-dialog${previewImage ? ' pm-contract-preview-dialog' : ''}` : ''"
    :subtitle="
      (form?.kind === 'warehouseDispatch') ? `本次下推 ${dispatchItems.length} 条采购明细` : ['purchase','purchaseOrder'].includes(form?.kind) ? [draft?.number || purchase?.number, draft?.name || purchase?.name].filter(Boolean).join(' · ') : task
        ? `${task.id} · ${task.customer}`
        : purchase
          ? `${purchase.id} · ${purchase.name}`
          : ''
    "
    :suspended="contract.original.preview.value || suspended"
    :busy="busy || contractSaving"
    :wide="['demand', 'purchase', 'purchaseOrder', 'purchasePlan','preparation','productField'].includes(form?.kind) || (form?.kind === 'warehouseDispatch')"
    @close="contract.close"
  >
    <template v-if="(form?.kind === 'purchase') && contractPurchase" #title-extra><StatusBadge :value="PURCHASE_LABELS[contractPurchase.status] || contractPurchase.status" /><span v-if="contractReadonly" class="pm-muted">只读</span></template>
    <ProcurementDisabledHint v-form-validation="{ gate: validation, errors, rules: action => procurementRules(form.kind, draft, action), action: draft?.decision, only: (key, action) => action !== 'return' || key === 'note', validateOnSubmit: form.kind !== 'purchase', focusServerErrors: form.kind !== 'purchase' }" ref="formElement" as="form" region :disabled="busy || form.kind==='purchaseOrder' && contractReadonly" :reason="busy?'正在办理操作，请稍候再试。':'当前采购单不可编辑。'" label="业务表单"
      v-if="draft && form"
      class="pm-dialog-form"
      novalidate
      @submit.prevent="submit"
    >
      <OperationLedgerField  :model-value="ledgerId" :state="state" :readonly="ledgerLocked" :readonly-text="['purchase','purchaseOrder'].includes(form.kind)" :disabled="busy||contractSaving||ledgerLoading" :linked="ledgerLinked" @clear-links="clearLedgerLinks" @update:model-value="changeLedger"/>
      <p v-if="form.kind==='purchase' && prefill.loading.value" role="status" class="pm-inline-info">正在读取合同主档资料…</p>
      <p v-if="form.kind==='purchase' && prefill.notice.value" role="status" class="pm-inline-info">{{ prefill.notice.value }} <ProcurementDisabledHint :disabled="prefill.loading.value || busy || contractSaving" reason="正在读取或保存合同，请稍候再重试。"><button type="button" class="pm-link-button" :disabled="prefill.loading.value || busy || contractSaving" @click="prefill.retry">重试预填</button></ProcurementDisabledHint></p>
      <ServerReminderEditor v-if="state.server&&['urge','completeUrge'].includes(form.kind)" :draft="draft" :errors="errors" :state="formState" :complete="form.kind==='completeUrge'"/><UrgeEditor v-else-if="['urge','myUrges','completeUrge'].includes(form.kind)" :draft="draft" :errors="errors" :complete="form.kind==='completeUrge'" :mine="form.kind==='myUrges'" :state="formState" :task="task" :tab="urgeTab" @tab-change="urgeTab=$event" @action="(kind,payload)=>emit('action',kind,payload)"/><PreparationEditor v-else-if="form.kind==='preparation'" :draft="draft" :errors="errors" :state="formState" @action="preparationAction"/><PurchasePlanEditor v-else-if="form.kind==='purchasePlan'" :draft="draft" :errors="errors" :state="formState"/>
      <PurchaseDemandEditor v-else-if="form.kind === 'demand' && draft.kind === 'purchase'" :draft="draft" :errors="errors" :state="formState"/>
      <DemandEditor
        v-else-if="form.kind === 'demand'"
        :draft="draft"
        :errors="errors"
        :state="formState"
      />
      <PurchaseDocumentEditor ref="orderEditor" v-else-if="form.kind==='purchaseOrder'" :draft="draft" :errors="errors" :state="formState" @supply-checked="clearSupplyFailure" />
      <PurchaseEditor
        @action="(kind,payload)=>emit('action',kind,payload)"
        v-else-if="form.kind === 'purchase'"
        :draft="draft"
        :errors="errors"
        :state="formState"
        @original="contract.openOriginal"
        :preview-image="previewImage"
        :readonly="contractReadonly"
        :purchase="contractPurchase"
      />
      <WarehouseDispatchConfirmation
        v-else-if="(form.kind==='warehouseDispatch')"
        :items="dispatchItems"
        :note="draft.note"
        @update:note="draft.note=$event"
      />
      <div v-else class="pm-dialog-body">
        <ProductFieldEditor v-if="form.kind==='productField'" :draft="draft" :errors="errors"/><WorkshopNodeEditor v-else-if="form.kind==='workshopNode'" :draft="draft" :errors="errors"/><template v-else-if="form.kind==='quantityRevision'"><p>{{purchase?.number}} · {{purchase?.name}}</p><p>将合同数量从 {{ formatDecimal(draft.expectedQuantity) }} {{purchase?.unit}} 调整为 {{ formatDecimal(draft.quantity) }} {{purchase?.unit}}。确认后原审批失效，合同转为草稿，需要重新生成并提交审批。</p></template>
        <template v-else-if="form.kind==='outsourcingStatus'"><p>{{purchase?.number}} · {{purchase?.name}} · {{purchase?.supplier}}</p><p>{{purchase?.status==='approved'?'确认已将委外合同发送给加工商，并下发加工任务？':`确认该委外件已全部加工完成？剩余 ${draft.quantity} ${purchase?.unit} 将计入加工完成数量。`}}</p></template>
        <template v-else-if="form.kind==='warehouseDispatch'"><h3>{{draft.purchaseIds?.length>1?'批量下推仓库':`${purchase?.number} · ${purchase?.name}`}}</h3><ul v-if="draft.purchaseIds?.length" class="pm-document-list"><li v-for="id in draft.purchaseIds" :key="id"><strong>{{state.purchases.find(p=>p.id===id)?.number}} · {{state.purchases.find(p=>p.id===id)?.name}}</strong><span>{{state.purchases.find(p=>p.id===id)?.quantity}} {{state.purchases.find(p=>p.id===id)?.unit}} · {{state.purchases.find(p=>p.id===id)?.supplier}}</span></li></ul><dl v-else class="pm-fields-grid"><div><dt>采购数量</dt><dd>{{ formatDecimal(purchase?.quantity) }} {{purchase?.unit}}</dd></div><div><dt>要求到货</dt><dd>{{purchase?.due}}</dd></div><div><dt>供应商</dt><dd>{{purchase?.supplier}}</dd></div><div><dt>采购负责人</dt><dd>{{purchase?.buyer}}</dd></div></dl><label>下推备注<textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="3"/></label></template><InventoryCallEditor v-else-if="form.kind==='inventoryCall'" :draft="draft" :errors="errors" @remind="remindInventory"/>
        <IntakeEditor
          v-else-if="form.kind === 'requestSourceChange'"
          :form="form"
          :task="task"
          :state="formState"
          :draft="draft"
          :errors="errors"
        />
        <PurchaseActionEditor
          v-else-if="
            ['purchaseReview', 'follow', 'return', 'returnUpdate', 'linkPurchase'].includes(
              form.kind,
            )
          "
          :form="form"
          :purchase="purchase"
          :state="formState"
          :draft="draft"
          :errors="errors"
          
        />
        <StockParameterEditor
          v-else
          :form="form"
          :draft="draft"
          :errors="errors"
        />
      </div>
      <div v-if="error" class="pm-form-error" role="alert">{{ error }}</div>
      <PurchaseContractEditorActions v-if="(form.kind === 'purchase')" :draft="draft" :busy="busy" :busy-action="contractBusyAction" :preview-open="Boolean(previewImage)" :purchase="contractPurchase" :state="formState" :writable="writable || contractSaving" :readonly="contractReadonly" :saving="contractSaving" :save-status="prefill.loading.value ? '正在读取预填资料…' : !prefill.userEdited.value && autosave.dirty.value ? '已预填，确认后保存' : autosave.status.value" :save-failure="autosave.failure.value" @action="contractAction" @workflow-action="(kind, payload) => emit('action', kind, payload)" @command="contractCommand" @retry="contract.retrySave" @close="contract.close" />
      <PurchaseReviewActions v-else-if="(form.kind === 'purchaseReview')" :busy="busy" :decision="draft.decision" :can-approve="approvalAllowed" @close="emit('close')" @submit="submit" />
      <footer v-else class="pm-dialog-footer">
        <template v-if="form.kind==='purchase'">
          <span v-if="draft.generated" class="pm-muted">V{{draft.generated.version}} · {{isContractCurrent(draft)?'已生成':'内容已修改'}}</span>
          <ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button type="button" class="pm-button" :disabled="busy" @click="contractAction('preview')"><ProcurementLoadingState v-if="contractBusyAction === 'preview'" variant="button" label="正在预览…" :request-key="`${purchase?.id || ''}:preview`" /><template v-else>预览合同</template></button></ProcurementDisabledHint>
          <ProcurementDisabledHint v-if="!contractReadonly" :disabled="busy" reason="正在办理操作，请稍候再试。"><button type="button" class="pm-button" :disabled="busy" @click="contractAction('generate')"><ProcurementLoadingState v-if="contractBusyAction === 'generate'" variant="button" label="正在生成…" :request-key="`${purchase?.id || ''}:generate`" submission /><template v-else>生成合同</template></button></ProcurementDisabledHint>
          <ProcurementDisabledHint :disabled="busy||!isContractCurrent(draft)" :reason="(busy) ? ('正在办理操作，请稍候再试。') : (!isContractCurrent(draft)) ? ('合同尚未生成或内容已变化，请先重新生成合同。') : ''"><button type="button" class="pm-button" :disabled="busy||!isContractCurrent(draft)" @click="contractAction('export')"><ProcurementLoadingState v-if="contractBusyAction === 'export'" variant="button" label="正在导出…" :request-key="`${purchase?.id || ''}:export`" /><template v-else>{{draft.contractKind==='outsourcing'?'下载委外合同 PDF':'导出 PDF'}}</template></button></ProcurementDisabledHint>
        </template>
        <ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button
          type="button"
          class="pm-button"
          :disabled="busy"
          @click="emit('close')"
        >
          {{ embedded ? '取消编辑' : '取消' }}</button
        ></ProcurementDisabledHint><ProcurementDisabledHint v-if="!contractReadonly&&(!['review','purchaseReview'].includes(form.kind)||approvalAllowed)&&form.kind!=='myUrges'&&(form.kind!=='urge'||urgeTab==='new')" :disabled="busy" reason="正在办理操作，请稍候再试。"><button

          type="submit"
          class="pm-button"
          :class="
            draft.decision === 'return' ||
            ['return', 'cancelStock'].includes(form.kind)
              ? 'pm-danger'
              : 'pm-primary'
          "
          :disabled="busy"
        >
          <ProcurementLoadingState v-if="busy && !contractBusyAction" variant="button" label="正在更新…" :request-key="form?.kind || ''" submission />
          <template v-else>{{ submitLabel }}</template>
        </button></ProcurementDisabledHint>
      </footer>
    </ProcurementDisabledHint>
  </FormSurface>
  <ContractOriginalDrawer v-if="contract.original.preview.value" :original="contract.original.preview.value" :suspended="suspended" @close="contract.original.close"/>
</template>
