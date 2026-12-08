<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { useSettlementContext } from '../../composables/useSettlementContext.js';
import { apiGet } from '../../api.js';
import { API } from '../../data/server/common.js';
import { invalidatePendingItems } from '../../domain/pending-items.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import ProcurementFormHost from './ProcurementFormHost.vue';
import SettlementDialogHost from '../settlement/v3/SettlementDialogHost.vue';
import '../../styles/settlement-v3.css';

const props = defineProps({ item:Object, identity:String, requestLeave:Function, suspended:Boolean });
const emit = defineEmits(['close','dirty-change','busy-change']);
const business = useProcurementBusiness(), state = computed(() => business.state.value);
const feedback = useProcurementToast();
const account = ref(''), form = ref(null), record = ref(null), operation = ref(null), editor = ref(null);
const loading = ref(false), saving = ref(false), dirty = ref(false), error = ref('');
const context = useSettlementContext({ state, account, autoLoad:false });
let sequence = 0, disposed = false;
const ws = reactive({ ...context, state, account, fixedLedgerId:account, readOnly:false,
  kind:computed(() => record.value?.kind || 'requests'), params:{}, current:{loading:false},
  query:() => ({ledgerId:account.value}), reload:refreshRecord });
watch(() => loading.value || saving.value, value => emit('busy-change', value), {flush:'sync'});
watch(dirty, value => emit('dirty-change', value), {flush:'sync'});
function check(row) {
  if (!row?.ledgerId || row.ledgerId === 'all' || row.ledgerId !== props.item.ledgerId)
    throw new Error('单据公司账套已变化或信息不完整，请刷新待办核对');
  account.value = row.ledgerId;
}
async function prepare() {
  const serial = ++sequence, key = props.identity;
  loading.value = true; error.value = '';
  try {
    const item = props.item;
    if (item.kind === 'intake') {
      await business.ensureTask(item.recordId, true);
      if (disposed || serial !== sequence || key !== props.identity) return;
      const task = state.value.tasks.find(x => x.id === item.recordId);
      check(task?.server);
      if (task?.server?.status !== 'pending_review') throw new Error('任务已由其他人员办理，请刷新待办');
      form.value = {kind:'review', taskId:item.recordId};
    } else if (item.kind === 'contract') {
      await business.ensurePurchase(item.targetId, true);
      if (disposed || serial !== sequence || key !== props.identity) return;
      const purchase = state.value.purchases.find(x => x.id === item.targetId);
      check(purchase?.server);
      if (purchase?.status !== 'pending' || purchase.server.approverUserId !== state.value.context.userId)
        throw new Error('合同状态或指定审批人已变化，请刷新待办');
      form.value = {kind:'purchaseReview', purchaseId:item.targetId};
    } else if (item.kind === 'reminder') {
      const reminder = (await apiGet(`${API}/reminders/${item.recordId}`)).item;
      if (disposed || serial !== sequence || key !== props.identity) return;
      check(reminder);
      if (reminder.status !== 'open' || reminder.recipientUserId !== state.value.context.userId)
        throw new Error('催办已办结或接收人已变化，请刷新待办');
      form.value = {kind:'completeUrge', reminder};
    } else {
      const kind = item.kind === 'invoice' ? 'invoices' : 'requests';
      const row = (await context.gateway.detail(kind, item.recordId)).item;
      if (disposed || serial !== sequence || key !== props.identity) return;
      check(row);
      await nextTick();
      await context.loadMetadata();
      if (disposed || serial !== sequence || key !== props.identity) return;
      if (context.metadata.error) throw new Error(context.metadata.error);
      record.value = {kind, id:row.id};
    }
  } catch (cause) { if (!disposed && serial === sequence && key === props.identity) error.value = cause.message || '办理资料读取失败，请重试'; }
  finally { if (!disposed && serial === sequence && key === props.identity) loading.value = false; }
}
function leave(action, options = {}) { props.requestLeave(action, {dirty:dirty.value, ...options}); }
function close() { if (!loading.value && !saving.value) leave(() => emit('close')); }
function closeOperation() { operation.value = null; dirty.value = false; }
function closeEditor() { editor.value = null; dirty.value = false; }
async function action(value) {
  if (saving.value || loading.value) return;
  const serial = ++sequence, key = props.identity;
  loading.value = true; error.value = '';
  try {
    const allowed = ['approve','reject','accept','return','pay','confirm-invoice-later','review-invoice','edit','ticket','reminder','provide-invoices','correct','withdraw','submit-invoice'];
    if (!allowed.includes(value.type)) throw new Error('请从对应业务入口办理此操作');
    const row = (await context.gateway.detail(value.kind, value.row.id)).item;
    if (disposed || serial !== sequence || key !== props.identity) return;
    check(row);
    const permission = {reject:'approve','confirm-invoice-later':'invoiceLater','review-invoice':'review',edit:value.associationOnly?'associate':'edit'}[value.type] || value.type;
    if (!['ticket','reminder','provide-invoices','correct','submit-invoice'].includes(value.type) && !row.actions?.[permission])
      throw new Error('记录已变化或当前账号无办理权限，请刷新待办');
    if (value.type === 'edit') editor.value = {type:value.kind, seed:{id:row.id,associationOnly:value.associationOnly}};
    else if (value.type === 'ticket') editor.value = {type:'ticket',seed:value.seed};
    else operation.value = { ...value, row };
  } catch (cause) { if (!disposed && serial === sequence && key === props.identity) feedback.error(cause.message || '办理资料读取失败'); }
  finally { if (!disposed && serial === sequence && key === props.identity) loading.value = false; }
}
async function refreshRecord() {
  invalidatePendingItems();
  ws.current.loading = true;
  // RecordDrawer reloads the authoritative detail on the falling edge.
  await nextTick();
  ws.current.loading = false;
}
function saved() { dirty.value = false; void refreshRecord(); }
function formSaved() { dirty.value = false; invalidatePendingItems(); emit('close'); }
watch(() => [props.item.id, props.identity], prepare, {immediate:true});
onBeforeUnmount(() => { disposed = true; sequence++; emit('dirty-change', false); emit('busy-change', false); });
</script>
<template>
  <BusinessDialog v-if="!form&&!record" open :title="item.typeLabel" :busy="loading" :suspended="suspended" @close="close">
    <div class="pm-dialog-body"><p v-if="loading" role="status">正在读取正式单据…</p><p v-if="error" role="alert" class="pm-form-error">{{error}}</p></div>
    <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="loading" reason="正在读取正式单据，请稍候。"><button class="pm-button" type="button" :disabled="loading" @click="close">返回待办</button></ProcurementDisabledHint><button v-if="error" class="pm-button pm-primary" type="button" @click="prepare">重试读取</button></footer>
  </BusinessDialog>
  <ProcurementFormHost v-if="form" :form="form" :state="state" :command="business.command" :suspended="suspended" @close="close" @saved="formSaved" @dirty-change="dirty=$event" @busy-change="saving=$event" />
  <SettlementDialogHost v-if="record" :ws="ws" :record="record" :editor="editor" :operation="operation" :request-leave="leave" :suspended="suspended" @close-record="close" @close-editor="closeEditor" @close-operation="closeOperation" @action="action" @saved="saved" @document-saved="closeEditor();saved()" @dirty-change="dirty=$event" @busy-change="saving=$event" />
</template>
