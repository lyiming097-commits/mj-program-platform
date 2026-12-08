<script setup>
import AttachmentUploadButton from '../../procurement/AttachmentUploadButton.vue';
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, useId, watch } from 'vue';
import BusinessDialog from '../../procurement/BusinessDialog.vue';
import Control from '../../procurement/ProcurementFilterControl.vue';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import { date, money } from '../../../domain/settlement-v3.js';
import { advanceAmount, advanceFileAccept, validateAdvance } from '../../../domain/employee-advance.js';

const props = defineProps({ ws: Object, operation: Object, requestLeave: Function, suspended: Boolean });
const emit = defineEmits(['close', 'saved', 'dirty-change', 'busy-change']);
const identity = props.ws.identity, id = useId();
const sourceKind = props.operation.kind === 'expenses' ? 'expense' : 'goods';
const source = ref(null), loading = ref(false), saving = ref(false), error = ref(''), files = ref([]), fields = ref({}), formElement = ref(null);
const form = reactive({ employeeUserId: props.ws.state.context?.userId || '', paidDate: date(), amount: '', bankAccount: '', bankName: '', note: '' });
const baseline = JSON.stringify(form);
const supported = computed(() => props.ws.state.server?.access?.features?.employeeAdvanceUpload === true);
const validationRules = () => Object.entries(validateAdvance(form, source.value, files.value, date(), maxFileBytes.value)).map(([key, error]) => ({ key, error }));
const busy = computed(() => loading.value || saving.value);
const dirty = computed(() => JSON.stringify(form) !== baseline || files.value.length > 0);
const people = computed(() => props.ws.metadata.people.map(person => ({ ...person, value: person.userId, label: person.rawName || person.name })));
const description = computed(() => source.value?.businessName || source.value?.category || source.value?.itemName || '');
const supplier = computed(() => source.value?.supplierName || source.value?.issuerName || source.value?.payeeName || '');
const maxFileBytes = computed(() => props.ws.state.server?.access?.employeeAdvanceLimits?.maxFileBytes || 48 * 1024 ** 2);
let disposed = false, sequence = 0, operationId = crypto.randomUUID();
// File identity is tracked by object, so replacing a file with the same name/size
// still creates a new command; an unchanged failed command keeps its operation ID.
watch(() => [JSON.stringify(form), ...files.value], () => { operationId = crypto.randomUUID(); fields.value = {}; });
watch(dirty, value => emit('dirty-change', value), { immediate: true });
watch(busy, value => emit('busy-change', value), { flush: 'sync', immediate: true });
const current = () => !disposed && identity === props.ws.identity;
async function load() {
  const serial = ++sequence;
  loading.value = true; error.value = '';
  try {
    const result = await props.ws.gateway.source(sourceKind, props.operation.row.id);
    if (current() && serial === sequence) source.value = result.item.source;
  } catch (cause) {
    if (current() && serial === sequence) error.value = cause.message || '来源读取失败，请重试';
  } finally {
    if (current() && serial === sequence) loading.value = false;
  }
}
function close() {
  if (busy.value) return;
  const action = () => emit('close');
  if (props.requestLeave) props.requestLeave(action, { dirty: dirty.value, discard: action }); else action();
}
function selectFiles(event) {
  files.value = [...files.value, ...event.target.files];
  event.target.value = '';
}
async function submit() {
  if (busy.value || !supported.value || !source.value || !current()) return;
  fields.value = validateAdvance(form, source.value, files.value, date(), maxFileBytes.value);
  if (Object.keys(fields.value).length) {
    await nextTick();
    formElement.value?.querySelector('[aria-invalid="true"]')?.focus();
    return;
  }
  saving.value = true; error.value = '';
  try {
    const payload = { ...form, amount: advanceAmount(form.amount), ledgerId: source.value.ledgerId,
      [sourceKind === 'expense' ? 'expenseId' : 'purchaseOrderId']: source.value.id, operationId };
    const result = await props.ws.gateway.registerAdvance(payload, files.value, source.value.version);
    if (!current()) return;
    emit('saved', result.item); emit('close');
  } catch (cause) {
    if (current()) error.value = cause.message || '保存失败，表单和已选凭证已保留';
  } finally {
    if (current()) saving.value = false;
  }
}
onMounted(load);
onBeforeUnmount(() => { disposed = true; sequence++; });
</script>

<template>
  <BusinessDialog :validation="{rules: validationRules}" open title="登记个人垫付" panel-class="pm-v3-operation pm-v3-advance-dialog" :busy="busy" :suspended="suspended" @close="close">
    <template #subtitle><strong>{{ source?.number || operation.row.number }}</strong><template v-if="description"> · {{ description }}</template> · 对外未结余额 <strong>{{ source ? `¥${money(source.available)}` : '—' }}</strong></template>
    <form ref="formElement" class="pm-v3-advance-form" novalidate @submit.prevent="submit">
      <div class="pm-dialog-body">
        <p v-if="!supported" class="pm-inline-info" role="status">后端待发布：个人垫付账户与支付凭证保存需要配套后端更新。</p>
        <p v-if="loading" role="status">正在读取来源及可登记余额…</p>
        <p class="pm-v3-advance-note">登记员工已经实际支付的金额和凭证。保存后，该部分从对供应商 / 服务商的可申请金额中扣除，并进入员工报销。</p>
        <div class="pm-form-grid pm-v3-advance-fields">
          <div class="pm-field pm-v3-advance-field"><label :for="`${id}-person`">垫付人 <b class="pm-required" aria-hidden="true">*</b></label><Control v-validation-field="{key:'employeeUserId',label:'垫付人',value:form.employeeUserId,required:true}" v-model="form.employeeUserId" type="search-select" :input-id="`${id}-person`" :options="people" placeholder="请选择垫付人" search-placeholder="搜索员工" aria-label="垫付人" aria-required="true" :invalid="Boolean(fields.employeeUserId)" :aria-describedby="fields.employeeUserId ? `${id}-person-error` : ''" :disabled="busy || !supported" :error="ws.metadata.error" @retry="ws.loadMetadata()" /><small v-if="fields.employeeUserId" :id="`${id}-person-error`">{{ fields.employeeUserId }}</small></div>
          <div class="pm-field pm-v3-advance-field"><label :for="`${id}-date`">垫付日期 <b class="pm-required" aria-hidden="true">*</b></label><ProcurementDisabledHint :disabled="busy || !supported" :reason="!supported ? '后端待发布' : '正在读取或保存，请稍候。'"><input v-validation-field="{key:'paidDate',label:'垫付日期',value:form.paidDate,required:true}" :id="`${id}-date`" v-model="form.paidDate" type="date" :max="date()" aria-required="true" :aria-invalid="Boolean(fields.paidDate)" :aria-describedby="fields.paidDate ? `${id}-date-error` : undefined" :disabled="busy || !supported" /></ProcurementDisabledHint><small v-if="fields.paidDate" :id="`${id}-date-error`">{{ fields.paidDate }}</small></div>
          <div class="pm-field pm-v3-advance-field"><label :for="`${id}-amount`">垫付金额 <b class="pm-required" aria-hidden="true">*</b></label><ProcurementDisabledHint :disabled="busy || !supported" :reason="!supported ? '后端待发布' : '正在读取或保存，请稍候。'"><input data-money="true" v-validation-field="{key:'amount',label:'垫付金额',value:form.amount,required:true}" :id="`${id}-amount`" v-model="form.amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" :max="source?.available" aria-required="true" :aria-invalid="Boolean(fields.amount)" :aria-describedby="fields.amount ? `${id}-amount-error` : undefined" :disabled="busy || !supported" /></ProcurementDisabledHint><small v-if="fields.amount" :id="`${id}-amount-error`">{{ fields.amount }}</small></div>
          <div class="pm-field pm-v3-advance-field"><label :for="`${id}-account`">报销收款账户</label><ProcurementDisabledHint :disabled="busy || !supported" :reason="!supported ? '后端待发布' : '正在读取或保存，请稍候。'"><input v-validation-field="{key:'bankAccount',label:'报销收款账户',value:form.bankAccount,required:false}" :id="`${id}-account`" v-model="form.bankAccount" maxlength="255" placeholder="可在报销申请时补齐" autocomplete="off" :disabled="busy || !supported" /></ProcurementDisabledHint></div>
          <div class="pm-field pm-v3-advance-field"><label :for="`${id}-bank`">开户行</label><ProcurementDisabledHint :disabled="busy || !supported" :reason="!supported ? '后端待发布' : '正在读取或保存，请稍候。'"><input v-validation-field="{key:'bankName',label:'开户行',value:form.bankName,required:false}" :id="`${id}-bank`" v-model="form.bankName" maxlength="255" :disabled="busy || !supported" /></ProcurementDisabledHint></div>
          <div class="pm-field pm-v3-advance-field"><label :for="`${id}-supplier`">原服务商 / 供应商</label><input :id="`${id}-supplier`" :value="supplier" readonly /></div>
          <div class="pm-field pm-v3-advance-field pm-full-field"><label :for="`${id}-note`">垫付说明</label><ProcurementDisabledHint :disabled="busy || !supported" :reason="!supported ? '后端待发布' : '正在读取或保存，请稍候。'"><textarea v-validation-field="{key:'note',label:'垫付说明',value:form.note,required:false}" :id="`${id}-note`" v-model="form.note" rows="2" maxlength="4000" :disabled="busy || !supported" /></ProcurementDisabledHint></div>
          <div class="pm-field pm-v3-advance-field pm-full-field"><label :for="`${id}-files`">支付凭证 <b class="pm-required" aria-hidden="true">*</b></label><ProcurementDisabledHint :disabled="busy || !supported" :reason="!supported ? '后端待发布' : '正在读取或保存，请稍候。'"><AttachmentUploadButton><input v-validation-field="{key:'files',label:'支付凭证',value:files,required:true}" :id="`${id}-files`" type="file" aria-label="附件" multiple :accept="advanceFileAccept" aria-required="true" :aria-invalid="Boolean(fields.files)" :aria-describedby="`${id}-files-hint${fields.files ? ` ${id}-files-error` : ''}`" :disabled="busy || !supported" @change="selectFiles" /></AttachmentUploadButton></ProcurementDisabledHint><small v-if="fields.files" :id="`${id}-files-error`">{{ fields.files }}</small><span :id="`${id}-files-hint`" class="pm-v3-hint">最多 10 个文件，合计不超过 48MiB；支持 PDF、PNG、JPG、JPEG、WebP。</span><ul v-if="files.length" class="pm-v3-advance-files" aria-label="已选支付凭证"><li v-for="(file,index) in files" :key="index"><span>{{ file.name }}</span><ProcurementDisabledHint :disabled="busy" reason="正在读取或保存，请稍候。"><button type="button" class="pm-link-button" :aria-label="`移除支付凭证 ${file.name}`" :disabled="busy" @click="files=files.filter((_,i)=>i!==index)">移除</button></ProcurementDisabledHint></li></ul></div>
        </div>
      </div>
      <p v-if="error" class="pm-settlement-error pm-v3-advance-error" role="alert">{{ error }} <ProcurementDisabledHint :disabled="busy" reason="正在读取或保存，请稍候。"><button v-if="!saving" type="button" class="pm-link-button" :disabled="loading" @click="load">重新读取余额</button></ProcurementDisabledHint></p>
      <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="正在读取或保存，请稍候。"><button type="button" class="pm-button secondary" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy || !supported || !source" :reason="!supported ? '后端待发布' : '请先完成来源读取。'"><button type="submit" class="pm-button" :disabled="busy || !supported || !source">{{ saving ? '正在保存…' : '保存垫付记录' }}</button></ProcurementDisabledHint></footer>
    </form>
  </BusinessDialog>
</template>
