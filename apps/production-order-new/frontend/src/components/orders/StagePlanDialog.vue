<script setup>
import { computed, onMounted, reactive, ref } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ModalDialog from "@/components/ui/ModalDialog.vue";

const props = defineProps({ orderNo: { type: String, required: true }, product: { type: Object, required: true }, stage: { type: Object, default: null }, busy: Boolean, mutate: { type: Function, required: true } });
const emit = defineEmits(["close"]);
const error = ref("");
const submitting = ref(false);
const employees = ref([]);
const form = reactive({ ownerId: props.stage?.ownerId || "", owner: props.stage?.owner || "", plannedDate: props.stage?.plannedDate || props.product.dueDate || "", approvalNote: props.stage?.approvalNote || "", reminderDays: Array.isArray(props.stage?.detail?.reminderDays) ? props.stage.detail.reminderDays[0] : props.stage?.detail?.reminderDays ?? 2 });
function chooseOwner() { form.owner = employees.value.find((item) => item.id === form.ownerId)?.name || ""; }
const operationBusy = computed(() => props.busy || submitting.value);
function requestClose() {
  if (operationBusy.value) return;
  emit("close");
}
async function save() {
  if (operationBusy.value) return;
  error.value = "";
  submitting.value = true;
  try {
    await props.mutate(() => productionOrderApi.updateStagePlan(props.orderNo, { productNo: props.product.productNo, stepId: props.product.currentStep === "shipped" ? "shipping" : props.product.currentStep, ...form, detail: { reminderDays: Number(form.reminderDays || 0) } }));
    emit("close");
  } catch (reason) { error.value = reason instanceof Error ? reason.message : "节点计划保存失败"; }
  finally { submitting.value = false; }
}
onMounted(async () => {
  try { employees.value = (await productionOrderApi.approvalDirectory()).items || []; }
  catch (reason) { error.value = reason instanceof Error ? reason.message : "人员目录加载失败"; }
});
</script>
<template><ModalDialog :title="`${product.name} · 节点计划`" :busy="operationBusy" @close="requestClose"><div class="form-stack"><p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p><div class="summary-band"><span>当前节点</span><strong>{{ product.currentStepLabel }}</strong></div><div class="form-grid columns-2"><label><span>节点负责人</span><select v-model="form.ownerId" @change="chooseOwner"><option value="">选择在职人员</option><option v-for="employee in employees" :key="employee.id" :value="employee.id">{{ employee.name }}{{ employee.departments?.length ? ` · ${employee.departments.join(' / ')}` : '' }}</option></select></label><label><span>计划完成日期</span><input v-model="form.plannedDate" type="date" /></label><label><span>提前提醒天数</span><input v-model.number="form.reminderDays" type="number" min="0" /></label><label class="span-2"><span>超过订单交期的审批说明</span><textarea v-model.trim="form.approvalNote" rows="3" /></label></div></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestClose">取消</button><button class="primary-button" type="button" :disabled="operationBusy || !form.ownerId" @click="save">{{ operationBusy ? "保存中" : "保存计划" }}</button></template></ModalDialog></template>
