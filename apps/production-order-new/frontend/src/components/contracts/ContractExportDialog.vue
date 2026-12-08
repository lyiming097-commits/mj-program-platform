<script setup>
import { computed, ref, watch } from "vue";
import { Download, FileText, Printer } from "@lucide/vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import OrderFormSelect from "@/components/ui/OrderFormSelect.vue";

const props = defineProps({
  open: Boolean,
  title: { type: String, default: "合同导出" },
  order: { type: Object, default: null },
  contract: { type: Object, default: null },
  busy: Boolean,
});
const emit = defineEmits(["close", "confirm"]);

const format = ref("pdf");
const formats = [
  { value: "pdf", label: "PDF（打开打印窗口，可另存为 PDF）", hint: "适合打印、签章和发送给客户。" },
  { value: "doc", label: "Word / WPS 可编辑文件（.doc）", hint: "导出可继续编辑的合同排版文件。" },
  { value: "txt", label: "纯文本（.txt）", hint: "仅保留外部合同字段，适合复制到其他系统。" },
];

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}
function firstValue(...values) {
  return values.find((value) => String(value ?? "").trim() !== "") ?? "";
}
function numberValue(value) {
  const parsed = Number(String(value ?? "").replace(/,/g, ""));
  return Number.isFinite(parsed) ? parsed : 0;
}
function money(value) {
  return `¥${numberValue(value).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

const source = computed(() => asObject(props.contract || props.order?.contract));
const lines = computed(() => {
  const rows = source.value.lines || source.value.products || props.order?.products || [];
  return Array.isArray(rows) ? rows : [];
});
const summary = computed(() => {
  const customer = asObject(source.value.crmCustomer || props.order?.crmCustomer);
  const amount = lines.value.reduce((sum, row) => {
    const item = asObject(row);
    return sum + numberValue(item.amount ?? (numberValue(item.quantity) * numberValue(item.unitPrice ?? item.salePrice)));
  }, 0);
  return {
    no: firstValue(source.value.contractNo, source.value.no, props.order?.orderNo, "待生成"),
    customer: firstValue(source.value.customerName, source.value.customer, customer.name, props.order?.customer, "未填写"),
    signingUnit: firstValue(source.value.signingUnit, source.value.signingCompany, source.value.signingUnitProfile?.fullName, "未填写"),
    lineCount: lines.value.length,
    amount,
  };
});

watch(() => props.open, (open) => {
  if (open) format.value = "pdf";
});

function confirm() {
  emit("confirm", format.value);
}
</script>

<template>
  <ModalDialog v-if="open" :title="title" wide :busy="busy" @close="emit('close')">
    <div class="form-stack contract-export-dialog">
      <div class="contract-export-heading">
        <div>
          <strong>选择合同导出格式</strong>
          <p>仅导出合同外部信息；合同毛利、审批记录等内部字段不会进入文件。</p>
        </div>
        <Download class="contract-export-heading-icon" aria-hidden="true" />
      </div>
      <label class="contract-export-format-field">
        <span>导出格式</span>
        <OrderFormSelect
          v-model="format"
          :options="formats"
          :clearable="false"
          :searchable="false"
          :menu-min-width="320"
          aria-label="合同导出格式"
        />
        <small>{{ formats.find((item) => item.value === format)?.hint }}</small>
      </label>
      <dl class="contract-export-summary">
        <div><dt>合同编号</dt><dd>{{ summary.no }}</dd></div>
        <div><dt>客户</dt><dd>{{ summary.customer }}</dd></div>
        <div><dt>签约主体</dt><dd>{{ summary.signingUnit }}</dd></div>
        <div><dt>产品明细</dt><dd>{{ summary.lineCount }} 项 · {{ money(summary.amount) }}</dd></div>
      </dl>
      <p v-if="format === 'pdf'" class="form-hint"><Printer /> 确认后会打开打印窗口，可在浏览器打印面板中选择“另存为 PDF”。</p>
      <p v-else-if="format === 'doc'" class="form-hint"><FileText /> Word/WPS 文件使用合同结构化内容生成，下载后可继续编辑。</p>
      <p v-else class="form-hint"><FileText /> 纯文本文件包含合同编号、客户、签约主体、产品、交付、付款和条款等外部字段。</p>
    </div>
    <template #footer>
      <button class="secondary-button" type="button" @click="emit('close')">取消</button>
      <button class="primary-button" type="button" :disabled="busy" data-ai-action="contract.export.confirm" @click="confirm"><Download />确认导出</button>
    </template>
  </ModalDialog>
</template>

<style scoped>
.contract-export-dialog { gap: 16px; }
.contract-export-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; border-bottom: 1px solid #e2e8f0; padding-bottom: 12px; }
.contract-export-heading strong { color: #0f172a; font-size: 15px; }
.contract-export-heading p { margin: 4px 0 0; color: #64748b; font-size: 12px; line-height: 1.5; }
.contract-export-heading-icon { width: 20px; height: 20px; color: #2563eb; }
.contract-export-format-field { display: grid; gap: 6px; }
.contract-export-format-field > span { color: #475569; font-size: 12px; font-weight: 750; }
.contract-export-format-field small { color: #64748b; font-size: 11px; }
.contract-export-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 0; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; padding: 12px; }
.contract-export-summary div { display: grid; grid-template-columns: 76px minmax(0, 1fr); gap: 8px; min-width: 0; }
.contract-export-summary dt { color: #94a3b8; font-size: 11px; }
.contract-export-summary dd { min-width: 0; margin: 0; overflow: hidden; color: #334155; font-size: 12px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.form-hint { display: flex; align-items: flex-start; gap: 6px; margin: 0; }
.form-hint svg { width: 15px; height: 15px; margin-top: 1px; }
@media (max-width: 620px) { .contract-export-summary { grid-template-columns: 1fr; } }
</style>
