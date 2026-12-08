<script setup>
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { apiGet, apiPost } from "@/api";
import ExpenseSelect from "./ExpenseSelect.vue";
import ExpenseEmployeePicker from "./ExpenseEmployeePicker.vue";
import ExpenseApprovalFieldDialog from "./ExpenseApprovalFieldDialog.vue";
import { CASH_SUBJECT_OPTIONS, cashSubjectError, claimCashSubjectLabel } from "@/utils/expenseCashSubject";
import { expenseRecipients, expenseRecipientNames } from "@/utils/expenseRecipients";
import { expenseRangeDays, expenseRangeError } from "@/utils/expenseDateRange";

const props = defineProps({ claim: { type: Object, required: true }, enabled: Boolean, busy: Boolean,
  itemDirty: Boolean, employees: { type: Array, default: () => [] }, directoryLoading: Boolean, directoryError: String });
const emit = defineEmits(["dirty-change", "busy-change", "open-change", "saved", "retry-directory"]);
const draft = ref({}), baseline = shallowRef(null), clean = shallowRef("");
const saving = shallowRef(false), stale = shallowRef(false), error = shallowRef(""), message = shallowRef("");
const titles = ref([]), titleLoading = shallowRef(false), titleError = shallowRef("");
const activeField = shallowRef(null), pickerOpen = shallowRef(false);
const fieldLabels = { company: "公司抬头", recipients: "收款人", expenseStartDate: "费用开始日期", expenseEndDate: "费用结束日期", cashSubject: "现金科目", reason: "报销事由", note: "备注说明" };
const fields = computed(() => [
  { key: "reason", class: "expense-field-reason", value: props.claim.reason },
  { key: "cashSubject", class: "expense-field-cash-subject", value: claimCashSubjectLabel(props.claim) },
  { key: "company", class: "expense-field-company", value: props.claim.company },
  { key: "department", class: "expense-field-department", label: "所在部门", value: props.claim.department || "未分配部门" },
  { key: "applicant", class: "expense-field-applicant", label: "申报人", value: props.claim.applicant },
  { key: "recipients", class: "expense-field-recipient", value: expenseRecipientNames(props.claim) },
  { key: "expenseStartDate", class: "expense-field-range-date", value: props.claim.expenseStartDate },
  { key: "expenseEndDate", class: "expense-field-range-date", value: props.claim.expenseEndDate },
  { key: "days", class: "expense-field-days", label: "出差天数", value: props.claim.travelDays ? `${props.claim.travelDays} 天` : "待计算" },
  { key: "note", class: "expense-field-note", label: "备注说明（选填）", value: props.claim.note },
]);
const fieldGroups = computed(() => [
  { key: "main", fields: fields.value.slice(0, 6) },
  { key: "dates", fields: fields.value.slice(6, 9) },
  { key: "note", fields: fields.value.slice(9) },
]);
function begin(field) {
  if (locked.value || !fieldLabels[field.key]) return;
  reset(); activeField.value = field.key;
}
function cancelField() { if (!saving.value) { reset(); activeField.value = null; } }
watch(activeField, value => emit("open-change", Boolean(value)), { flush: "sync" });
let attempt = null, acknowledged = null, disposed = false;
const signature = value => JSON.stringify(value);
const dirty = computed(() => signature(draft.value) !== clean.value);
const locked = computed(() => !props.enabled || props.busy || saving.value || props.itemDirty || stale.value);
const supported = computed(() => props.claim.approvalBasicEditVersion >= 2);
const days = computed(() => expenseRangeDays(draft.value.expenseStartDate, draft.value.expenseEndDate));
const companyOptions = computed(() => {
  const options = titles.value.filter(row => row.enabled !== false).map(row => ({ value: String(row.id), label: row.name }));
  if (draft.value.company && !options.some(row => row.value === draft.value.companyId)) {
    options.push({ value: draft.value.companyId, label: draft.value.company, disabled: true });
  }
  return options;
});
const companyId = computed({ get: () => draft.value.companyId, set: id => {
  const company = titles.value.find(row => String(row.id) === id);
  if (company) { draft.value.companyId = id; draft.value.company = company.name; }
} });
const recipientSelection = computed({
  get: () => draft.value.recipients?.length === 1 ? draft.value.recipients[0].id : "",
  set: id => {
    const employee = props.employees.find(row => row.id === id);
    if (employee) draft.value.recipients = [{ id: employee.id, name: employee.name }];
  },
});
function reset(claim = props.claim) {
  if (saving.value) return;
  const cash = [...new Set((claim.items || []).map(row => row.cashSubject || ""))];
  draft.value = { company: claim.company || "", companyId: claim.companyId || "",
    expenseStartDate: claim.expenseStartDate || "", expenseEndDate: claim.expenseEndDate || "",
    cashSubject: claim.cashSubject || (cash.length === 1 ? cash[0] : ""),
    recipients: expenseRecipients(claim), reason: claim.reason || "", note: claim.note || "" };
  baseline.value = { revision: claim.revision, nodeId: claim.currentNodeId, submissionRound: claim.submissionRound };
  clean.value = signature(draft.value); stale.value = false; error.value = ""; message.value = ""; attempt = null;
}
watch(() => props.claim, (next, previous) => {
  if (next === acknowledged) return;
  if (!dirty.value || next.recordId !== previous?.recordId || !baseline.value) reset(next);
  else if (next.revision !== baseline.value.revision || next.currentNodeId !== baseline.value.nodeId
    || next.submissionRound !== baseline.value.submissionRound) {
    stale.value = true;
    error.value = "单据或审批节点已变化，输入已保留。请重新打开单据核对后再修改。";
  }
}, { immediate: true });
watch(dirty, value => { emit("dirty-change", value); if (value) message.value = ""; }, { flush: "sync" });
watch(saving, value => emit("busy-change", value), { flush: "sync" });
async function loadTitles() {
  if (titleLoading.value) return;
  titleLoading.value = true; titleError.value = "";
  try {
    const result = await apiGet("/api/maijie-expense/settings/config/invoice-titles");
    if (!Array.isArray(result.data)) throw new Error("公司抬头加载失败");
    if (!disposed) titles.value = result.data;
  } catch (reason) { if (!disposed) titleError.value = reason.message || "公司抬头加载失败"; }
  finally { if (!disposed) titleLoading.value = false; }
}
void loadTitles();
async function save() {
  if (locked.value || !dirty.value || !supported.value) return;
  const field = activeField.value;
  error.value = ["expenseStartDate", "expenseEndDate"].includes(field)
    ? expenseRangeError(draft.value.expenseStartDate, draft.value.expenseEndDate, false) : "";
  if (error.value) return;
  const keys = field === "company" ? ["company", "companyId"] : [field];
  const body = { ...baseline.value, editField: field,
    basic: Object.fromEntries(keys.map(key => [key, JSON.parse(signature(draft.value[key]))])) };
  const digest = signature(body);
  if (!attempt || attempt.digest !== digest) attempt = { digest, key: crypto.randomUUID() };
  saving.value = true; message.value = "";
  try {
    const result = await apiPost(`/api/maijie-expense/approvals/${props.claim.recordId}/basic/amend`, { ...body, operationKey: attempt.key });
    if (!result.item || result.item.recordId !== props.claim.recordId) throw new Error("保存结果未确认，请重试。");
    saving.value = false;
    acknowledged = result.item;
    reset(result.item);
    activeField.value = null;
    message.value = "修改已保存，费用明细需重新确认已阅。";
    emit("saved", result.item);
  } catch (reason) { if (!disposed) error.value = reason.message || "保存失败，输入已保留，请重试。"; }
  finally { if (!disposed) saving.value = false; }
}
onBeforeUnmount(() => { disposed = true; emit("dirty-change", false); emit("busy-change", false); emit("open-change", false); });
</script>

<template>
  <div class="expense-basic-layout expense-basic-readonly" role="group" aria-label="报销基础信息字段">
    <dl v-for="group in fieldGroups" :key="group.key" :class="group.key === 'dates' ? 'expense-date-range' : 'expense-basic-field-group'" :aria-label="group.key === 'dates' ? '费用日期范围' : undefined">
      <div v-for="field in group.fields" :key="field.key" class="expense-basic-value" :class="field.class" :data-field="field.key">
        <dt>{{ field.label || fieldLabels[field.key] }}</dt>
        <dd><button v-if="enabled && fieldLabels[field.key]" type="button" class="expense-editable-value" :aria-label="`修改${fieldLabels[field.key]}`" aria-haspopup="dialog" :disabled="locked" @click="begin(field)">{{ field.value || '未填写' }}</button><span v-else class="expense-basic-value-text">{{ field.value || '未填写' }}</span></dd>
      </div>
    </dl>
  </div>
  <p v-if="message" role="status" class="px-2 pb-2 text-xs text-slate-500">{{ message }}</p>
  <ExpenseApprovalFieldDialog v-if="activeField" :title="fieldLabels[activeField]" :dirty="dirty" :busy="saving" :suspended="pickerOpen"
    :save-disabled="locked || !supported" :error="error || (activeField === 'company' ? titleError : '')"
    :notice="!supported ? '配套后端发布后可保存。' : ''" @save="save" @cancel="cancelField">
    <label class="expense-field"><span>{{ fieldLabels[activeField] }}</span>
      <ExpenseSelect v-if="activeField === 'company'" v-model="companyId" :options="companyOptions" aria-label="公司抬头" :min-menu-width="300" :disabled="locked || titleLoading || Boolean(titleError)" wrap-label />
      <ExpenseEmployeePicker v-else-if="activeField === 'recipients'" v-model="recipientSelection" wrap-label label="收款人"
        description="选择一位收款员工，替换原收款人。" :employees="employees" :selected-label="draft.recipients.map(row => row.name).join('、')"
        :disabled="locked" :loading="directoryLoading" :error="directoryError" @open-change="pickerOpen = $event" @retry="emit('retry-directory')" />
      <input v-else-if="['expenseStartDate', 'expenseEndDate'].includes(activeField)" v-model="draft[activeField]" :aria-label="fieldLabels[activeField]" class="expense-input" type="date" required :disabled="locked" />
      <ExpenseSelect v-else-if="activeField === 'cashSubject'" v-model="draft.cashSubject" :options="CASH_SUBJECT_OPTIONS" aria-label="现金科目" :disabled="locked" />
      <textarea v-else v-model="draft[activeField]" :aria-label="fieldLabels[activeField]" class="expense-input py-2" rows="3" :maxlength="activeField === 'reason' ? 80 : 200" :required="activeField === 'reason'" :disabled="locked" />
    </label>
    <p v-if="['expenseStartDate', 'expenseEndDate'].includes(activeField)" class="mt-2 text-xs text-slate-500">出差天数：{{ days ?? '待补充日期' }}</p>
    <button v-if="activeField === 'company' && titleError" type="button" class="expense-button-secondary mt-2" :disabled="titleLoading" @click="loadTitles">重试加载公司</button>
  </ExpenseApprovalFieldDialog>
</template>
