<script setup>
import { invoiceReceiptRequired, invoiceDetailsRequired } from "@/utils/expenseCashSubject";
import ExpenseCategoryPicker from "./ExpenseCategoryPicker.vue";
import { isMileageCategory, expenseCategoryNeedsSelection, expenseCalculationCategory, isRailExpenseCategory } from "@/utils/expenseCategories";
import ExpenseMatterGroupLabel from "./ExpenseMatterGroupLabel.vue";
import ExpenseMatterGroupSelect from "./ExpenseMatterGroupSelect.vue";
import { matterGroupFor } from "@/utils/expenseMatterGroups";
import { AIR, ROAD_WATER, BRIDGE_TOLL, VAT_TYPES, NEW_TYPES, TAX_RATE_OPTIONS, normalizeOtherTax, initializeAirConfirmations } from "@/utils/otherInvoiceTax";
import ExpenseCategoryLabel from "./ExpenseCategoryLabel.vue";
import { invoiceBuyerCheck } from "@/utils/invoiceBuyer";
import { computed, shallowRef, useId, watch } from "vue";
import { LoaderCircle, Trash2 } from "lucide-vue-next";

import ExpenseAttachmentField from "@/components/expense/ExpenseAttachmentField.vue";
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import { invoiceDeductionState, INVOICE_TYPE_OPTIONS } from "@/utils/invoiceTax";
import { RAIL_PAPER, RAIL_ELECTRONIC, normalizeTaxMeta, reconcileInvoiceTax, markInvoiceTaxManual, invoiceTaxSourceLabel } from "@/utils/railInvoiceTax";
import { clearInvoiceRecognition, expenseRecognitionState, mergeExpenseDateDefault, mergeInvoiceManualEdit } from "@/utils/invoiceRecognition";
import ExpenseAttributionFields from "./ExpenseAttributionFields.vue";
import ExpenseInlineDescription from "./ExpenseInlineDescription.vue";
import { isInvoiceOcrFile } from "@/composables/useInvoiceOcr";
import { attachmentKey } from "@/utils/attachmentFiles";

const props = defineProps({
  index: { type: Number, required: true },
  categories: { type: Array, default: () => [] },
  company: { type: String, default: "" },
  invoiceTaxRules: { type: Boolean, default: false },
  defaultExpenseDate: { type: Boolean, default: false },
  showRequiredErrors: { type: Boolean, default: false },
  showExpenseAttribution: Boolean,
  projectSearchKey: { type: String, default: "" },
  applicantDepartment: { type: String, default: "" },
  departmentManager: { type: String, default: "" },
  matterGroups: { type: Array, default: () => [] },
  combineAttribution: Boolean,
  allowCreateMatterGroup: Boolean,
  preserveInitialValues: Boolean,
  readonly: { type: Boolean, default: false },
  removable: { type: Boolean, default: true },
  approvalRemove: Boolean,
  removeDisabled: Boolean,
  menuZIndex: { type: Number, default: undefined },
  approvalEdit: Boolean,
  approvalView: Boolean,
  approvalFieldEditing: Boolean,
  approvalFileEditing: Boolean,
  grouped: { type: Boolean, default: false },
  validateReceiptUpload: { type: Function, default: null },
});

const emit = defineEmits(["edit-field", "category-change", "preview", "remove", "overlay-change", "recognize", "create-matter-group"]);
const fieldEditLabels = { date: "费用发生日期", amount: "报销金额", category: "费用类型", description: "费用说明" };
const mileageEditLabels = { origin: "出发地", destination: "目的地", distance: "实际里程" };
const item = defineModel({ type: Object, required: true });
const receiptRequired = computed(() => props.grouped ? invoiceReceiptRequired(item.value) : item.value.requiresInvoice !== false);
const detailsRequired = computed(() => props.grouped ? invoiceDetailsRequired(item.value) : item.value.requiresInvoice !== false);
const hasCashSubject = computed(() => ["cash", "mj-cmb"].includes(item.value.cashSubject));
const receiptHint = computed(() => !hasCashSubject.value ? "支持 PDF、OFD、JPG 和 PNG" :
  `${receiptRequired.value ? "现金科目须上传电子发票" : "CMB 电子发票选填"}；支持 PDF、OFD、JPG 和 PNG`);
const invoiceReadonly = computed(() => props.approvalEdit || (props.readonly && !props.approvalFileEditing));
const fieldId = `expense-required-${useId().replaceAll(":", "")}`;
const categoryMissing = computed(() => props.showRequiredErrors && (props.grouped ? expenseCategoryNeedsSelection(item.value.category) : !String(item.value.category || "").trim()));
const descriptionMissing = computed(() => props.showRequiredErrors && !String(item.value.description || "").trim());
const buyerCheck = computed(() => invoiceBuyerCheck(item.value, props.company));
const buyerCheckVisible = computed(() => props.grouped && !invoiceReadonly.value && !recognizing.value
  && Boolean(item.value.receiptFiles?.length || item.value.invoiceNo || props.showRequiredErrors));
const matterGroup = computed(() => matterGroupFor(props.matterGroups, item.value));
const fieldGroups = computed(() => props.grouped ? [
  { key: "expense", title: "费用信息", fields: ["context", "description", "category", "finance"] },
  ...(props.approvalView && item.value.requiresInvoice === false && !hasCashSubject.value ? [] : [
    { key: "invoice", title: props.approvalView ? "电子票证" : item.value.requiresInvoice === false && !hasCashSubject.value ? "附件信息" : "发票信息", fields: item.value.requiresInvoice === false ? [] : ["invoiceDate", "invoiceType", "invoiceNo", "invoiceAmount", "amountWithoutTax", "taxAmount", "buyerName"] },
  ]),
  ...(props.approvalView ? [{ key: "supporting", title: "附件", fields: [] }] : []),
] : [{ key: "all", fields: ["date", "invoiceDate", "amount", "category", "invoiceType", "invoiceNo", "invoiceAmount", "amountWithoutTax", "taxAmount", "buyerName", "attribution", "description"] }]);
const selectedReceiptKey = shallowRef("");
const receiptChoices = computed(() => (item.value.receiptFiles || []).map((entry, index) => ({
  entry, value: attachmentKey(entry, index), label: entry.name,
})).filter(({ entry }) => entry.available !== false && isInvoiceOcrFile(entry) && (entry.file || entry.url)));
watch(receiptChoices, (choices, previous = []) => {
  const added = choices.find(choice => !previous.some(old => old.value === choice.value));
  if (added) selectedReceiptKey.value = added.value;
  else if (!choices.some(choice => choice.value === selectedReceiptKey.value)) selectedReceiptKey.value = choices[0]?.value || "";
}, { immediate: true });
const selectedReceipt = computed(() => receiptChoices.value.find(choice => choice.value === selectedReceiptKey.value)?.entry);
const recognizing = computed(() => ["queued", "recognizing"].includes(item.value.recognitionStatus));

function changeCategory(category) {
  const previousCategory = item.value.category;
  item.value = { ...item.value, category };
  emit("category-change", { previousCategory, category });
}

function updateReceiptFiles(files) {
  if (invoiceReadonly.value || recognizing.value) return;
  const removed = (item.value.receiptFiles || []).some(file => !files.includes(file));
  const next = removed ? clearInvoiceRecognition(item.value) : item.value;
  item.value = { ...next, receiptFiles: files };
}

// The grouped desktop form uses categories only as labels; keep the mobile form intact.
const showMileageFields = computed(() => !props.grouped && isMileageCategory(item.value.category));
const taxMeta = computed(() => normalizeTaxMeta(item.value.invoiceTaxMeta));
const invoiceTypes = computed(() => INVOICE_TYPE_OPTIONS.filter(type => props.invoiceTaxRules || ![RAIL_PAPER, ...NEW_TYPES].includes(type) || item.value.invoiceType === type));
const taxFieldsEnabled = computed(() => props.invoiceTaxRules && item.value.requiresInvoice !== false);
const showTaxBasis = computed(() => {
  const type = item.value.invoiceType;
  if (props.grouped) return taxFieldsEnabled.value && [RAIL_PAPER, RAIL_ELECTRONIC, AIR].includes(type);
  const category = expenseCalculationCategory(item.value);
  return taxFieldsEnabled.value && (isRailExpenseCategory(category) && [RAIL_PAPER, RAIL_ELECTRONIC].includes(type)
    || category === "飞机" && type === AIR);
});
const showDeductionChecks = computed(() => taxFieldsEnabled.value
  && [RAIL_PAPER, AIR, ...NEW_TYPES].includes(item.value.invoiceType));
const showInvoiceRate = computed(() => taxFieldsEnabled.value && VAT_TYPES.includes(item.value.invoiceType));
const otherTax = computed(() => normalizeOtherTax(taxMeta.value.otherTax?.invoiceType === item.value.invoiceType ? taxMeta.value.otherTax : {}));
function updateOtherTax(key, value) {
  updateTaxContext("otherTax", { ...otherTax.value, invoiceType: item.value.invoiceType, [key]: value, ...(key === "rate" ? { rateSource: "manual" } : {}) });
}
watch(() => [props.invoiceTaxRules, item.value.invoiceType, item.value.requiresInvoice, item.value.invoiceAmount, item.value.taxAmount, item.value.amountWithoutTax, item.value.description, JSON.stringify(item.value.invoiceTaxMeta)], () => {
  if (invoiceReadonly.value || props.approvalFileEditing || !props.invoiceTaxRules) return;
  const source = item.value.invoiceTaxMeta || ![RAIL_PAPER, RAIL_ELECTRONIC].includes(item.value.invoiceType) ? item.value : { ...item.value, invoiceTaxMeta: normalizeTaxMeta() };
  const next = reconcileInvoiceTax(props.grouped ? initializeAirConfirmations(source) : source);
  if (next !== item.value) item.value = next;
}, { immediate: !props.preserveInitialValues });
function editTax(field, event) {
  if (invoiceReadonly.value) return;
  const value = event.target.value;
  const next = { ...item.value, [field]: value === "" ? "" : Number(value) };
  item.value = mergeInvoiceManualEdit(props.invoiceTaxRules ? markInvoiceTaxManual(next, field) : next);
}
function updateTaxContext(key, value) {
  if (invoiceReadonly.value) return;
  item.value = mergeInvoiceManualEdit(reconcileInvoiceTax({ ...item.value, invoiceTaxMeta: { ...taxMeta.value, [key]: value } }));
}
// Approval views use the saved server decision; viewing must not recalculate it.
const deduction = computed(() => {
  if (!invoiceReadonly.value) return invoiceDeductionState(item.value, { company: props.company });
  const statusCode = item.value.deductionStatusCode || "pending";
  return {
    statusCode, status: item.value.deductionStatus || "待补充",
    reason: item.value.deductionReason || "暂无抵扣说明",
    deductibleTax: Number(item.value.deductibleTax) || 0,
    className: statusCode === "deductible" ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : statusCode === "pending" ? "border-amber-200 bg-amber-50 text-amber-700" : "border-slate-200 bg-slate-50 text-slate-600",
  };
});
const deductionClass = computed(() => deduction.value.className);
const deductionReason = computed(() => {
  const reason = deduction.value.reason;
  if (props.readonly || !props.grouped) return reason;
  if (props.grouped && !detailsRequired.value) return "未提供发票，不涉及抵扣";
  if (!item.value.invoiceNo || !(Number(item.value.invoiceAmount) > 0)) return "请识别原始票据，取得发票号码和价税合计";
  if (reason.startsWith("税额未确认")) return "税额尚未取得，请核对票种和计算条件，或重新识别原始票据";
  return reason.replace("请核对并填写票面税额", "请核对原票并重新识别票面税额").replace("需要补充购买方名称", "需要识别购买方名称");
});
const recognitionLabel = computed(() => {
  const state = expenseRecognitionState(item.value);
  if (props.readonly) return state.label;
  return state.label + ({ recognized: "，请核对", partial: props.grouped ? "，请核对原票后重新识别" : "，请补充", failed: props.grouped ? "，请重新识别" : "，请手工填写" }[state.value] || "");
});
const recognitionClass = computed(() => {
  const code = expenseRecognitionState(item.value).value;
  if (code === "failed") return "text-red-600";
  if (["partial", "recognizing", "pending"].includes(code)) return "text-amber-600";
  if (code === "not_required") return "text-slate-500";
  return "text-emerald-600";
});

watch([() => props.defaultExpenseDate, () => taxMeta.value.travelDate], () => {
  if (!props.readonly && props.defaultExpenseDate) {
    const next = mergeExpenseDateDefault(item.value);
    if (next !== item.value) item.value = next;
  }
}, { immediate: true });

function preview(file = null) {
  emit("preview", { item: item.value, file });
}

function markManualEdit() {
  if (invoiceReadonly.value) return;
  item.value = mergeInvoiceManualEdit(item.value);
}

function updateInvoiceBuyer() {
  if (invoiceReadonly.value) return;
  item.value = mergeInvoiceManualEdit({ ...item.value, buyerNameFromCompany: false });
}
</script>

<template>
  <article class="expense-line-item rounded-lg border border-slate-200 bg-white p-4 shadow-sm" :class="{ 'expense-line-item--grouped': grouped, 'expense-line-item--readonly': readonly, 'expense-line-item--approval': grouped && approvalView }">
    <header class="flex items-center gap-3 border-b border-slate-100 pb-3">
      <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-600 text-xs font-bold text-white">{{ index + 1 }}</span>
      <div class="min-w-0 flex-1">
        <strong class="block truncate text-sm text-slate-900"><ExpenseCategoryLabel :category="item.category" compact /></strong>
        <small class="mt-0.5 flex items-center gap-1 text-xs" :class="recognitionClass"><LoaderCircle v-if="item.recognitionStatus === 'recognizing'" class="h-3 w-3 animate-spin" />{{ recognitionLabel }}</small>
      </div>
      <button v-if="removable && (!readonly || grouped && approvalRemove)" type="button" :disabled="removeDisabled" :class="grouped ? 'expense-button-danger shrink-0 whitespace-nowrap' : 'expense-icon-button h-8 w-8 text-rose-500'" :aria-label="grouped ? '删除本条费用' : '删除费用'" @click="emit('remove')"><Trash2 class="h-4 w-4" aria-hidden="true" /><span v-if="grouped">删除本条费用</span></button>
    </header>

    <section v-for="(group, groupIndex) in fieldGroups" :key="group.key" :data-section="grouped ? group.key : undefined" :class="grouped ? 'expense-field-section' : 'expense-field-section--legacy'" :aria-labelledby="grouped ? `${fieldId}-${group.key}-heading` : undefined">
      <header v-if="grouped" class="expense-field-section-header">
        <span v-if="!approvalView || group.key !== 'expense'" class="expense-field-section-number" aria-hidden="true">{{ String(groupIndex + 1).padStart(2, '0') }}</span>
        <div class="min-w-0">
          <h3 :id="`${fieldId}-${group.key}-heading`">{{ group.title }}</h3>
          <template v-if="!approvalView || group.key !== 'expense'">
            <p v-if="approvalView && group.key === 'invoice'">原始票据及票面金额</p>
            <p v-else-if="approvalView && group.key === 'supporting'">补充材料、路线截图等</p>
            <p v-else-if="readonly">{{ group.key === 'expense' ? '查看本笔费用的事项、说明、类型和核算信息' : '查看已提交的票据、税额依据和附件' }}</p>
            <p v-else>{{ group.key === 'expense' ? (item.requiresInvoice === false ? '与费用明细表同步，金额按实际填写值保存' : '与费用明细表同步，核算金额可直接修改') : item.requiresInvoice === false ? '上传与本笔费用相关的附件' : '票面信息由识别填入，税额按规则自动计算；可选择票种和税率' }}</p>
          </template>
        </div>
      </header>
      <div v-if="grouped && group.key === 'invoice' && (item.requiresInvoice !== false || hasCashSubject)" class="expense-invoice-source">
        <ExpenseAttachmentField :model-value="item.receiptFiles" @update:model-value="updateReceiptFiles" :readonly="invoiceReadonly" :disabled="recognizing" :validate-additions="validateReceiptUpload" :show-file-details="approvalView" upload-zone title="原始票据" :hint="receiptHint" accept=".pdf,.ofd,.jpg,.jpeg,.png" :required="receiptRequired"
          @preview="preview" @dialog-change="emit('overlay-change', $event)">
          <template #upload-actions><button type="button" class="expense-button-secondary shrink-0" :disabled="!selectedReceipt || recognizing" @click="emit('recognize', selectedReceipt)"><LoaderCircle v-if="recognizing" class="h-4 w-4 animate-spin" />{{ recognizing ? '识别中…' : '识别发票' }}</button></template>
        </ExpenseAttachmentField>
        <div v-if="!invoiceReadonly && receiptChoices.length > 1" class="expense-invoice-recognition">
          <ExpenseSelect v-model="selectedReceiptKey" :options="receiptChoices" aria-label="选择待识别票据" :disabled="recognizing" />
        </div>
      </div>
      <div v-if="group.fields.length" class="mt-4 grid gap-3 md:items-start md:grid-cols-2 xl:grid-cols-3" :class="{ 'expense-section-fields': grouped }">
      <template v-for="field in group.fields" :key="field">
      <template v-if="field === 'finance'">
        <slot name="finance-fields" />
        <div v-if="$slots['ownership-fields']" class="expense-ownership-fields"><slot name="ownership-fields" /></div>
      </template>
      <div v-if="readonly && approvalFieldEditing && fieldEditLabels[field]" class="expense-field" :class="{ 'expense-description-detail md:col-span-2 xl:col-span-3': field === 'description' }">
        <span><i class="text-rose-500" aria-hidden="true">*</i> {{ fieldEditLabels[field] }}</span>
        <button type="button" class="expense-editable-value" :aria-label="`修改${fieldEditLabels[field]}`" aria-haspopup="dialog" @click="emit('edit-field', { key: field, label: fieldEditLabels[field] })"><ExpenseCategoryLabel v-if="field === 'category'" :category="item.category" compact wrap-label /><template v-else>{{ item[field] || '未填写' }}</template></button>
      </div>
      <template v-else>
      <div v-if="field === 'date'" class="expense-field">
        <span><label :for="`${fieldId}-date`"><i>*</i> 费用发生日期</label></span>
        <input :id="`${fieldId}-date`" v-model="item.date" :readonly="readonly" class="expense-input" :type="readonly ? 'text' : 'date'" :placeholder="readonly ? '未填写' : undefined" :aria-describedby="readonly ? undefined : `${fieldId}-date-hint`" />
        <small v-if="!readonly" :id="`${fieldId}-date-hint`">{{ defaultExpenseDate && item.requiresInvoice !== false ? '自动带入识别到的出行日期（发车、起飞、启航等），未识别到请手动填写' : '请填写实际发生费用的日期' }}</small>
        <button v-if="!readonly && defaultExpenseDate && item.requiresInvoice !== false && taxMeta.travelDate && item.date !== taxMeta.travelDate" type="button" class="text-left text-xs text-blue-600 hover:text-blue-700" @click="item.date = taxMeta.travelDate">使用出行日期 {{ taxMeta.travelDate }}</button>
      </div>
      <label v-if="field === 'invoiceDate' && item.requiresInvoice !== false" class="expense-field"><span>开票日期</span><input v-model="item.invoiceDate" class="expense-input" :readonly="readonly || grouped" :type="readonly ? 'text' : 'date'" :placeholder="readonly ? '未填写' : undefined" @input="markManualEdit" /><small v-if="!readonly">{{ grouped ? '由票面识别填入' : 'OCR 自动填写，未识别可补填' }}</small></label>
      <label v-if="field === 'amount'" class="expense-field"><span><i>*</i> 报销金额（元）</span><input v-model.number="item.amount" class="expense-input" :readonly="readonly" min="0" :placeholder="readonly ? '未填写' : '0.00'" step="0.01" type="number" /></label>
      <label v-if="field === 'category'" class="expense-field"><span><i>*</i> 费用类型</span><div v-if="readonly && grouped" class="expense-input flex items-center"><ExpenseCategoryLabel :category="item.category" compact wrap-label /></div><input v-else-if="readonly" class="expense-input" :value="item.category" readonly placeholder="未填写" /><ExpenseCategoryPicker v-else :model-value="item.category" @update:model-value="changeCategory" :options="categories" aria-label="费用类型" :invalid="categoryMissing" :described-by="`${fieldId}-category`" :min-menu-width="190" /><small v-if="!readonly" :id="`${fieldId}-category`" :role="categoryMissing ? 'alert' : undefined">{{ categoryMissing ? '请选择费用类型' : '必填，请选择实际费用类型' }}</small></label>
      <slot v-if="field === 'category'" name="accounting-subject" />
      <template v-if="!grouped && field === 'category'"><slot name="finance-fields" /><slot name="ownership-fields" /></template>
      <label v-if="field === 'invoiceType' && item.requiresInvoice !== false" class="expense-field"><span><i v-if="detailsRequired">*</i> 票种</span><input v-if="invoiceReadonly" class="expense-input" :value="item.invoiceType" readonly placeholder="未填写" /><ExpenseSelect v-else v-model="item.invoiceType" :options="invoiceTypes" :disabled="grouped && recognizing" aria-label="票种" :min-menu-width="220" @change="markManualEdit" /></label>
      <label v-if="field === 'invoiceNo' && item.requiresInvoice !== false" class="expense-field"><span><i v-if="detailsRequired">*</i> 发票号码</span><input v-model.trim="item.invoiceNo" class="expense-input" :readonly="readonly || grouped" maxlength="128" :placeholder="readonly ? '未填写' : grouped ? '识别后自动填入' : '识别失败时可手工填写'" @input="markManualEdit" /></label>
      <label v-if="field === 'invoiceAmount' && item.requiresInvoice !== false" class="expense-field"><span><i v-if="detailsRequired">*</i> 发票价税合计（元）</span><input v-model.number="item.invoiceAmount" class="expense-input" :readonly="readonly || grouped" min="0" :placeholder="readonly ? '未填写' : grouped ? '识别后自动填入' : '0.00'" step="0.01" type="number" @input="markManualEdit" /></label>
      <label v-if="field === 'amountWithoutTax' && item.requiresInvoice !== false" class="expense-field"><span>发票不含税金额（元）</span><input :value="item.amountWithoutTax" class="expense-input" :readonly="readonly || grouped" min="0" :placeholder="readonly ? '未填写' : grouped ? '识别或计算后自动填入' : '未确认时留空'" step="0.01" type="number" @input="editTax('amountWithoutTax', $event)" /><small v-if="invoiceTaxRules && invoiceTaxSourceLabel(item, 'amountWithoutTax')">{{ invoiceTaxSourceLabel(item, 'amountWithoutTax') }}</small></label>
      <label v-if="field === 'taxAmount' && item.requiresInvoice !== false" class="expense-field"><span>发票税额（元）</span><input :value="item.taxAmount" class="expense-input" :readonly="readonly || grouped" min="0" :placeholder="readonly ? '未填写' : grouped ? '识别或计算后自动填入' : '未确认时留空，明确零税额填0'" step="0.01" type="number" @input="editTax('taxAmount', $event)" /><small v-if="invoiceTaxRules && invoiceTaxSourceLabel(item, 'taxAmount')">{{ invoiceTaxSourceLabel(item, 'taxAmount') }}</small></label>
      <label v-if="field === 'buyerName' && item.requiresInvoice !== false" class="expense-field"><span><i v-if="grouped ? buyerCheck.required : item.invoiceType === '增值税专用发票'">*</i> 购买方名称</span><input :value="grouped && !readonly && item.buyerNameFromCompany ? '' : item.buyerName" class="expense-input" :readonly="readonly || grouped" maxlength="255" :placeholder="readonly ? '未填写' : grouped ? '由原始票据识别' : '默认使用公司抬头，可按票面修改'" :aria-invalid="buyerCheckVisible && buyerCheck.error || undefined" :aria-describedby="grouped && !readonly ? `${fieldId}-buyer-check` : undefined" @input="item.buyerName = $event.target.value.trim(); updateInvoiceBuyer()" /><small v-if="grouped && !readonly">报销公司：{{ company || '请先选择公司抬头' }}</small><small v-if="grouped && !readonly" :id="`${fieldId}-buyer-check`" :class="buyerCheckVisible && buyerCheck.error ? 'text-rose-600' : ''" :role="buyerCheckVisible && buyerCheck.error ? 'alert' : undefined">{{ buyerCheckVisible ? buyerCheck.message : '购买方须与报销公司一致，识别结果不会被公司抬头覆盖。' }}</small><small v-else-if="item.buyerNameFromCompany && item.buyerName">已带入公司抬头，请核对票面购买方</small></label>
      <ExpenseAttributionFields :menu-z-index="menuZIndex" v-if="field === 'attribution' && showExpenseAttribution" :key="`${projectSearchKey}:${item.stableId || item.id}`" v-model="item" :field-id="fieldId" :readonly="readonly" :show-required-errors="showRequiredErrors" :project-search-key="projectSearchKey" :applicant-department="applicantDepartment" :department-manager="departmentManager" :combine-selection="combineAttribution" />
      <div v-if="field === 'context'" class="expense-context-fields">
      <div class="expense-field">
        <span>事项分组</span>
        <button v-if="readonly && approvalFieldEditing" type="button" class="expense-editable-value" aria-label="修改事项分组" aria-haspopup="dialog" @click="emit('edit-field', { key: 'matterGroup', label: '事项分组' })"><ExpenseMatterGroupLabel :group="matterGroup" /></button>
        <div v-else-if="readonly" class="expense-input flex items-center" role="group" aria-label="事项分组"><ExpenseMatterGroupLabel :group="matterGroup" /></div>
        <ExpenseMatterGroupSelect v-else v-model="item.matterGroupId" :groups="matterGroups" aria-label="事项分组" wrap-label
          :allow-create="allowCreateMatterGroup" :disabled="recognizing || (!allowCreateMatterGroup && !matterGroups.length)" @create="emit('create-matter-group')" />
      </div>
      <div v-if="readonly || item.expenseAttribution !== 'project'" class="expense-field">
        <span>工程项目</span>
        <button v-if="readonly && approvalFieldEditing && item.expenseAttribution === 'project'" type="button" class="expense-editable-value" aria-label="修改工程项目" aria-haspopup="dialog" @click="emit('edit-field', { key: 'project', label: '工程项目' })">{{ item.projectName || '—' }}</button>
        <span v-else :class="{ 'expense-input flex items-center': !approvalView }">{{ item.expenseAttribution === 'project' ? item.projectName || '—' : '—' }}</span>
      </div>
      <slot v-else name="project-field">
        <ExpenseAttributionFields v-model="item" project-only :field-id="`${fieldId}-project`" label="工程项目"
          :project-search-key="projectSearchKey" :menu-z-index="menuZIndex" :show-required-errors="showRequiredErrors" :disabled="recognizing" />
      </slot>
      </div>
      <div v-if="field === 'description'" class="expense-field expense-description-detail md:col-span-2 xl:col-span-3">
        <span><i>*</i> 费用说明</span>
        <ExpenseInlineDescription v-model="item.description" label="费用说明" :readonly="readonly" :invalid="descriptionMissing" :described-by="descriptionMissing ? `${fieldId}-description` : undefined" />
        <small v-if="descriptionMissing" :id="`${fieldId}-description`" role="alert">请填写费用说明</small>
      </div>
      </template>
      </template>
      </div>

    <div v-if="['invoice', 'all'].includes(group.key) && showInvoiceRate" class="mt-3 grid gap-3 md:grid-cols-2">
        <label class="expense-field mt-2"><span>票面税率／征收率</span><input v-if="invoiceReadonly" class="expense-input" :value="TAX_RATE_OPTIONS.find(option => option.value === otherTax.rate)?.label || '未填写'" readonly /><ExpenseSelect v-else :model-value="otherTax.rate" :options="TAX_RATE_OPTIONS" :disabled="grouped && recognizing" aria-label="票面税率／征收率" @update:model-value="updateOtherTax('rate', $event)" /></label>
    </div>

    <section v-if="['invoice', 'all'].includes(group.key) && (showTaxBasis || showDeductionChecks)"
      class="mt-3 rounded-md border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600"
      :aria-label="showTaxBasis ? '税额计算依据' : '抵扣核对'">
      <fieldset :disabled="approvalEdit" class="m-0 min-w-0 border-0 p-0">
      <strong class="block text-slate-700">{{ showTaxBasis ? '税额计算依据' : '抵扣核对' }}</strong>
      <template v-if="item.invoiceType === RAIL_ELECTRONIC">
        <label class="expense-field mt-2"><span>适用税率</span><input class="expense-input" value="9%" readonly :aria-describedby="`${fieldId}-rail-tax-basis`" /></label>
        <p :id="`${fieldId}-rail-tax-basis`" class="mt-2">高铁、动车等铁路电子客票适用 9% 税率。税额 = 含税票价 ÷ 1.09 × 9%，四舍五入到分。</p>
        <p class="mt-2">不含税金额 = 含税票价 − 税额。缺失金额按已知金额或上述公式自动补齐。</p>
        <p class="mt-2">退票费、红字、退款、免税或不征税票据不套用此公式。</p>
        <p v-if="taxMeta.formulaBlocked" class="mt-2 text-amber-700">当前票面信息不满足自动补算条件，请核对原票后重新识别。</p>
      </template>
      <template v-else-if="item.invoiceType === RAIL_PAPER">
        <label v-if="showTaxBasis" class="expense-field mt-2 mb-3"><span>适用税率</span><input class="expense-input" value="9%" readonly /></label>
      <div class="grid items-start gap-3 md:grid-cols-2">
        <label class="expense-field"><span>乘车日期</span><input :value="taxMeta.travelDate" class="expense-input" :type="readonly ? 'text' : 'date'" :placeholder="readonly ? '未填写' : undefined" :readonly="readonly || grouped" @input="updateTaxContext('travelDate', $event.target.value)" /></label>
        <label class="flex items-start gap-2 py-2"><input :checked="taxMeta.railPaperConfirmed" type="checkbox" :disabled="invoiceReadonly || grouped && recognizing" class="mt-0.5" @change="updateTaxContext('railPaperConfirmed', $event.target.checked)" /><span>已核对为实名纸质客票，票面注明乘车人身份信息且未单列税额</span></label>
      </div>
      <p v-if="showTaxBasis" class="mt-2">乘车日期在 2019 年 4 月 1 日至 2025 年 9 月 30 日、符合计算条件时，按票价 ÷ 1.09 × 9% 补算税额。最终抵扣以财务审核为准。</p>
      <p v-if="showTaxBasis && grouped" class="mt-2">不含税金额 = 含税票价 − 税额。保留已有票面金额，计算金额四舍五入到分。</p>
      <p v-if="showTaxBasis && taxMeta.formulaBlocked" class="mt-2 text-amber-700">{{ grouped ? '票面存在税额栏或异常金额，请核对原票后重新识别。' : '票面存在税额栏或异常金额，请按票面／查验结果填写。' }}</p>
      </template>
      <template v-else-if="item.invoiceType === AIR">
        <div v-if="showTaxBasis" class="mt-2 grid gap-3 md:grid-cols-2">
          <label class="expense-field"><span>票价与燃油附加费之和（不含税，元）</span><input :value="otherTax.airTaxableNet" class="expense-input" type="number" min="0" step="0.01" :readonly="readonly || grouped" :placeholder="readonly ? '未填写' : grouped ? '识别后自动填入' : '按电子行程单填写'" @input="updateOtherTax('airTaxableNet', $event.target.value)" /></label>
          <label class="expense-field"><span>民航发展基金等非应税金额（元）</span><input :value="otherTax.airNonTaxable" class="expense-input" type="number" min="0" step="0.01" :readonly="readonly || grouped" :placeholder="readonly ? '未填写' : grouped ? '识别后自动填入' : '无此项请填 0'" @input="updateOtherTax('airNonTaxable', $event.target.value)" /></label>
        </div>
        <label class="mt-2 flex items-start gap-2"><input :checked="otherTax.airElectronicConfirmed" type="checkbox" :disabled="invoiceReadonly || grouped && recognizing" @change="updateOtherTax('airElectronicConfirmed', $event.target.checked)" /><span>已核对为数电航空电子行程单，以上票价和燃油附加费均不含税</span></label>
        <p v-if="showTaxBasis" class="mt-2">按不含税票价与燃油附加费之和 × 9% 补算；不含税金额、税额和非应税金额需与票面合计一致。旧纸质行程单不套用此公式。</p>
      </template>
      <template v-else-if="item.invoiceType === ROAD_WATER">
        <label class="expense-field mt-2"><span>实际出行日期</span><input :value="taxMeta.travelDate" class="expense-input" :type="readonly ? 'text' : 'date'" :placeholder="readonly ? '未填写' : undefined" :readonly="readonly || grouped" @input="updateTaxContext('travelDate', $event.target.value)" /></label>
        <label class="mt-2 flex items-start gap-2"><input :checked="otherTax.namedPassengerConfirmed" type="checkbox" :disabled="invoiceReadonly || grouped && recognizing" @change="updateOtherTax('namedPassengerConfirmed', $event.target.checked)" /><span>票面列明旅客身份信息</span></label>
      </template>
      <template v-else-if="item.invoiceType === BRIDGE_TOLL">
        <label class="mt-2 flex items-start gap-2"><input :checked="otherTax.bridgeTollConfirmed" type="checkbox" :disabled="invoiceReadonly || grouped && recognizing" @change="updateOtherTax('bridgeTollConfirmed', $event.target.checked)" /><span>已核对为桥、闸通行费发票，非财政票据或普通公路收费收据</span></label>
      </template>
      <label v-if="[AIR, ROAD_WATER].includes(item.invoiceType)" class="mt-2 flex items-start gap-2"><input :checked="otherTax.domesticBusinessConfirmed" type="checkbox" :disabled="invoiceReadonly || grouped && recognizing" @change="updateOtherTax('domesticBusinessConfirmed', $event.target.checked)" /><span>已确认是本单位员工或接受的劳务派遣员工国内公务出行，非福利或个人消费</span></label>
      </fieldset>
    </section>

    <div v-if="!approvalView && group.key !== 'expense' && item.requiresInvoice !== false" class="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-xs" :class="deductionClass">
      <span><strong>{{ deduction.statusCode === 'pending' ? '抵扣信息待补充' : deduction.status }}</strong> · {{ deductionReason }}</span>
      <span class="font-semibold">{{ readonly ? '可抵扣税额' : '预计可抵扣' }} {{ deduction.deductibleTax.toFixed(2) }} 元</span>
    </div>

    <p v-if="['invoice', 'all'].includes(group.key) && item.recognitionMessage" role="status" class="mt-3 text-xs" :class="item.recognitionStatus === 'failed' ? 'text-red-600' : 'text-amber-600'"><span v-if="item.recognitionStatus === 'manual'">原识别提示：</span>{{ item.recognitionMessage }}</p>

    <div v-if="group.key === 'all' && showMileageFields" class="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
      <template v-if="readonly && approvalFieldEditing">
        <div v-for="(label, key) in mileageEditLabels" :key="key" class="expense-field"><span>{{ label }}</span><button type="button" class="expense-editable-value" :aria-label="`修改${label}`" aria-haspopup="dialog" @click="emit('edit-field', { key, label })">{{ item[key] || '未填写' }}</button></div>
      </template>
      <template v-else>
      <label class="expense-field"><span>出发地（选填）</span><input v-model.trim="item.origin" :readonly="readonly" class="expense-input" placeholder="例如：杭州余杭区" /></label>
      <label class="expense-field"><span>目的地（选填）</span><input v-model.trim="item.destination" :readonly="readonly" class="expense-input" placeholder="例如：上海虹桥站" /></label>
      <label class="expense-field"><span>实际里程（选填）</span><div class="relative"><input v-model.number="item.distance" :readonly="readonly" class="expense-input pr-10" min="0" step="0.1" type="number" /><span class="absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-400">km</span></div></label>
      </template>
      <p class="text-xs text-slate-500 md:col-span-2">路线信息仅作补充说明，金额按填写值保存。</p>
    </div>

    <div v-if="approvalView ? group.key === 'supporting' : group.key !== 'expense'" class="mt-4 grid gap-4 md:grid-cols-2" :class="{ 'expense-section-attachments': grouped }">
      <ExpenseAttachmentField
        :readonly="invoiceReadonly"
        v-if="!grouped && item.requiresInvoice !== false"
        v-model="item.receiptFiles"
        :validate-additions="validateReceiptUpload"
        title="原始票据"
        hint="支持 PDF、OFD、JPG 和 PNG"
        upload-label="上传原始票据"
        accept=".pdf,.ofd,.jpg,.jpeg,.png"
        required
        @preview="preview"
        @dialog-change="emit('overlay-change', $event)"
      />
      <ExpenseAttachmentField
        :readonly="invoiceReadonly"
        v-if="grouped ? item.routeFiles?.length : showMileageFields"
        v-model="item.routeFiles"
        :title="grouped ? '其他附件' : '路线截图'"
        :hint="grouped ? '此前保存的补充材料' : '上传可核验实际里程的路线截图'"
        :upload-label="grouped ? '上传附件' : '上传路线截图'"
        accept=".jpg,.jpeg,.png"
        @preview="preview"
        @dialog-change="emit('overlay-change', $event)"
      />
      <ExpenseAttachmentField
        :readonly="invoiceReadonly"
        v-model="item.supplementFiles"
        :upload-zone="grouped"
        title="补充附件"
        hint="行程单、消费清单、情况说明等"
        upload-label="上传附件"
        @preview="preview"
        @dialog-change="emit('overlay-change', $event)"
      />
    </div>
    </section>
  </article>
</template>

<style scoped>
.expense-line-item--readonly .expense-field i { display: none; }
.expense-description-detail :deep(textarea) { min-height: 40px; padding: 8px 10px; font-size: 14px; }
.expense-line-item :deep([aria-invalid="true"]) { border-color: var(--color-rose-500); }
.expense-field small[role="alert"] { color: var(--color-rose-600); font-size: 12px; }
.expense-field-section--legacy { display: contents; }
.expense-line-item--grouped { --section-gap: 16px; --section-inset: 16px; border: 0; padding: 0; background: transparent; box-shadow: none; }
.expense-line-item--grouped > header { border: 1px solid var(--color-slate-200); border-radius: 8px; padding: 12px var(--section-inset); background: white; }
.expense-field-section { min-width: 0; margin-top: var(--section-gap); border: 1px solid var(--color-slate-200); border-radius: 8px; padding: var(--section-inset); background: white; }
.expense-field-section-header { display: flex; align-items: center; gap: 12px; border-bottom: 1px solid var(--color-slate-100); padding-bottom: 12px; }
.expense-field-section-number { display: flex; width: 32px; height: 32px; flex: none; align-items: center; justify-content: center; border-radius: 8px; background: var(--color-blue-50); color: var(--color-blue-600); font-size: 12px; font-weight: 700; }
.expense-field-section-header h3 { color: var(--color-slate-900); font-size: 14px; font-weight: 700; }
.expense-field-section-header p { margin-top: 4px; color: var(--color-slate-500); font-size: 12px; line-height: 1.5; }
.expense-invoice-recognition { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 12px; }
.expense-invoice-recognition p { overflow-wrap: anywhere; }
.expense-section-fields, .expense-section-attachments { grid-template-columns: minmax(0, 1fr); }
.expense-section-fields > .expense-field { min-width: 0; grid-column: auto; }
.expense-section-fields > .expense-field[class*="col-span"] { grid-column: 1 / -1; }
.expense-context-fields, .expense-ownership-fields { display: grid; grid-column: 1 / -1; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; gap: inherit; min-width: 0; }
.expense-context-fields > *, .expense-ownership-fields > * { min-width: 0; }
.expense-field-section :deep(input[readonly]) { background: var(--color-slate-50); color: var(--color-slate-600); cursor: default; }
.expense-field-section :deep(input[readonly]::-webkit-inner-spin-button), .expense-field-section :deep(input[readonly]::-webkit-calendar-picker-indicator) { display: none; }
@container (min-width: 540px) { .expense-section-fields, .expense-section-attachments { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@container (min-width: 940px) { .expense-section-fields { grid-template-columns: repeat(3, minmax(0, 1fr)); } }

.expense-line-item--approval > header { gap: 8px; padding: 7px 10px; }
.expense-line-item--approval > header > span { width: 28px; height: 28px; }
.expense-line-item--approval > [data-section="expense"] { margin-top: 8px; padding: 10px; }
.expense-line-item--approval > [data-section="expense"] .expense-field-section-header { padding-bottom: 7px; }
.expense-line-item--approval > [data-section="expense"] .expense-section-fields {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  gap: 6px;
  margin-top: 8px;
}
.expense-line-item--approval > [data-section="expense"] .expense-section-fields > :not(.expense-context-fields),
.expense-line-item--approval > [data-section="expense"] .expense-context-fields > * {
  flex: 1 1 calc((100% - 12px) / 3);
  min-width: min(100%, 120px);
  align-content: start;
  gap: 2px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 5px 8px;
  background: #fbfdff;
  overflow-wrap: anywhere;
}
.expense-line-item--approval > [data-section="expense"] .expense-section-fields > .expense-description-detail { flex-basis: 100%; }
.expense-line-item--approval > [data-section="expense"] .expense-context-fields { flex: 1 1 100%; }
.expense-line-item--approval > [data-section="expense"] .expense-section-fields > .expense-field > span:first-child,
.expense-line-item--approval > [data-section="expense"] .expense-context-fields > .expense-field > span:first-child {
  color: #64748b;
  font-size: 12px;
  line-height: 16px;
}
.expense-line-item--approval > [data-section="expense"] .expense-section-fields :deep(input[readonly]) {
  height: auto;
  border: 0;
  padding: 0;
  background: transparent;
  color: #334155;
  font-weight: 650;
  line-height: 18px;
}
.expense-line-item--approval > [data-section="expense"] :deep(.expense-description-full) { min-height: 0; padding: 0; }
</style>
