<script setup>
import { computed, onBeforeUnmount, shallowRef, useTemplateRef, watch } from "vue";
import ExpenseItemDrawer from "./ExpenseItemDrawer.vue";
import { useInvoiceOcr, isInvoiceOcrFile, readInvoiceReceipt } from "@/composables/useInvoiceOcr";
import { mergeReplacementInvoice } from "@/utils/invoiceRecognition";

const props = defineProps({
  claim: { type: Object, required: true }, index: { type: Number, required: true }, suspended: Boolean,
  categories: { type: Array, default: () => [] }, required: Boolean,
  departmentManager: { type: String, default: "" },
  matterGroups: { type: Array, required: true },
  expenseItems: { type: Array, required: true },
  saving: Boolean, saveDisabled: Boolean, saveError: { type: String, default: "" },
});
const emit = defineEmits(["close", "preview", "category-change", "busy-change", "save", "create-matter-group"]);
const draft = defineModel({ type: Object, required: true });
const drawer = useTemplateRef("drawer");
const recognizing = shallowRef(false);
const busy = computed(() => recognizing.value || props.saving);
const error = shallowRef("");
const { recognizeInvoice } = useInvoiceOcr();
let disposed = false;
watch(recognizing, value => emit("busy-change", value), { flush: "sync" });
async function recognize(entry) {
  if (busy.value || !entry || !isInvoiceOcrFile(entry) || entry.available === false) return;
  recognizing.value = true;
  draft.value.recognitionStatus = "recognizing";
  error.value = "";
  try {
    const result = await recognizeInvoice(await readInvoiceReceipt(entry));
    if (disposed) return;
    draft.value = mergeReplacementInvoice(draft.value, result, props.expenseItems,
      { allowedCategories: props.categories, defaultExpenseDate: true, invoiceTaxRules: true });
  } catch (reason) {
    if (!disposed) {
      draft.value.recognitionStatus = "failed";
      draft.value.recognitionMessage = reason.message;
      error.value = reason.message || "识别失败，请重试";
    }
  } finally { if (!disposed) recognizing.value = false; }
}
onBeforeUnmount(() => { disposed = true; emit("busy-change", false); });
</script>

<template>
  <ExpenseItemDrawer ref="drawer" v-model="draft" approval-edit :removable="false" :index="index"
    :matter-groups="matterGroups" allow-create-matter-group @create-matter-group="emit('create-matter-group')" :categories="categories" :company="claim.company"
    :applicant-department="claim.department || ''" :department-manager="departmentManager" :invoice-tax-rules="true" :show-required-errors="required"
    :show-expense-attribution="false" approval-view :busy="busy" :suspended="suspended"
    @close="emit('close')" @preview="emit('preview', $event)" @category-change="emit('category-change', $event)" @recognize="recognize">
    <template #finance-fields><slot name="finance-fields" /></template>
    <template #notice>
      <p class="mb-3 text-xs leading-5 text-slate-500">修改与费用明细表同步，点击“保存修改”统一保存。</p>
      <p v-if="!(claim.approvalFinanceEditVersion >= 1)" class="mb-3 rounded-md bg-amber-50 p-3 text-xs text-amber-800" role="status">核算金额和科目修改需发布配套后端后保存，当前修改已保留。</p>
      <p v-else-if="claim.approvalItemEditSupported !== true" class="mb-3 rounded-md bg-amber-50 p-3 text-xs text-amber-800" role="status">当前可预览编辑，配套后端发布后才能保存修改。</p>
    </template>
    <template #footer>
      <footer class="shrink-0 border-t border-slate-200 bg-white px-4 py-3">
        <p v-if="error || saveError" class="mb-2 text-xs leading-5 text-rose-600" role="alert">{{ error || saveError }}</p>
        <div class="flex items-center justify-end gap-2">
          <span v-if="recognizing" class="mr-auto text-xs text-slate-500" role="status">票据识别中…</span>
          <button type="button" class="expense-button-secondary" :disabled="busy" @click="drawer?.requestClose()">返回明细</button>
          <button type="button" class="expense-button-primary" :disabled="busy || saveDisabled" @click="emit('save')">{{ saving ? '保存中…' : '保存修改' }}</button>
        </div>
      </footer>
    </template>
  </ExpenseItemDrawer>
</template>
