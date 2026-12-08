<script setup>
import { computed, reactive, ref } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ModalDialog from "@/components/ui/ModalDialog.vue";

const props = defineProps({ order: { type: Object, required: true }, busy: Boolean, mutate: { type: Function, required: true } });
const emit = defineEmits(["close"]);
const error = ref("");
const submitting = ref(false);
const evidenceLabels = { contract: "合同签订凭证", inspection: "检验凭证", logistics: "物流凭证", invoice: "开票凭证", payment: "收款凭证", acceptance: "验收凭证" };
const form = reactive({ note: "", evidence: Object.fromEntries(Object.keys(evidenceLabels).map((key) => [key, props.order.archiveEvidence?.[key] || ""])) });
const operationBusy = computed(() => props.busy || submitting.value);
function requestClose() {
  if (operationBusy.value) return;
  emit("close");
}
async function submit() {
  if (operationBusy.value) return;
  error.value = "";
  submitting.value = true;
  try { await props.mutate(() => productionOrderApi.archiveOrder(props.order.orderNo, form)); emit("close"); }
  catch (reason) { error.value = reason instanceof Error ? reason.message : "归档失败"; }
  finally { submitting.value = false; }
}
</script>
<template><ModalDialog :title="`${order.orderNo} · 完成归档`" :busy="operationBusy" @close="requestClose"><div class="form-stack"><p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p><p class="form-hint">归档会在服务端复核签收、物流关闭、开票、收款、费用、合同内部资料及以下凭证，任一未完成都会阻断。</p><div class="form-grid columns-2"><label v-for="(label, key) in evidenceLabels" :key="key"><span>{{ label }}</span><input v-model.trim="form.evidence[key]" placeholder="文件名或存储链接" /></label><label class="span-2"><span>归档说明</span><textarea v-model.trim="form.note" rows="3" /></label></div></div><template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestClose">取消</button><button class="primary-button" type="button" :disabled="operationBusy" @click="submit">{{ operationBusy ? "提交中" : "提交归档校验" }}</button></template></ModalDialog></template>
