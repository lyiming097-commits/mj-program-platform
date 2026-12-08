<script setup>
import { computed, reactive, ref } from "vue";

import { Eye, FileImage, Save } from "@lucide/vue";
import { productionOrderApi } from "@/api/productionOrderApi";
import ContractScanViewer from "@/components/contracts/ContractScanViewer.vue";
import ModalDialog from "@/components/ui/ModalDialog.vue";
import { useBusinessSettings } from "@/composables/useBusinessSettings";

const props = defineProps({
  orderNo: { type: String, required: true },
  orderVersion: { type: [String, Number], default: "" },
  product: { type: Object, required: true },
  accepted: Boolean,
  busy: Boolean,
  mutate: { type: Function, required: true },
});
const emit = defineEmits(["close"]);
const error = ref("");
const submitting = ref(false);
const previewOpen = ref(false);
const previewFiles = ref([]);
const previewTitle = ref("附件预览");
const { values } = useBusinessSettings();

const custom = props.product.customRequirements && typeof props.product.customRequirements === "object"
  ? props.product.customRequirements
  : {};
const form = reactive({
  name: props.product.name || "",
  specification: props.product.specification || "",
  productType: props.product.productType || "standard",
  quantity: Number(props.product.quantity || 0),
  unit: props.product.unit || "件",
  dueDate: props.product.dueDate || "",
  requirement: props.product.requirement || "",
  remark: props.product.remark || "",
  makeBuy: props.product.makeBuy || custom.makeBuy || "",
  customized: props.product.customized || custom.customized || "",
  shippingMethod: props.product.shippingMethod || custom.shippingMethod || "",
  labelContent: props.product.labelContent || custom.labelContent || "",
  brandModel: props.product.brandModel || custom.brandModel || "",
  customContent: props.product.customContent || custom.customContent || "",
  size: custom.size || custom.dimension || "",
  color: custom.color || "",
  functionRequirement: custom.function || custom.functional || custom.feature || "",
  packaging: custom.packaging || "",
  logo: custom.logo || "",
  other: custom.other || custom.grade || custom.acceptance || "",
  customNotes: custom.notes || "",
  drawingsText: Array.isArray(custom.drawings)
    ? custom.drawings.join("\n")
    : [custom.drawingPdf, custom.sourceFile, custom.cadFile, custom.pdf].filter(Boolean).length
      ? [custom.drawingPdf, custom.sourceFile, custom.cadFile, custom.pdf].filter(Boolean).join("\n")
      : Array.isArray(props.product.drawings)
        ? props.product.drawings.join("\n")
        : "",
  customFilesText: Array.isArray(custom.files)
    ? custom.files.join("\n")
    : Array.isArray(props.product.attachments)
      ? props.product.attachments.join("\n")
      : "",
  confirmFilesText: Array.isArray(custom.confirmFiles) ? custom.confirmFiles.join("\n") : "",
  processHours: {
    sheet: Number(props.product.processHours?.sheet || 0),
    wood: Number(props.product.processHours?.wood || 0),
    assembly: Number(props.product.processHours?.assembly || 0),
  },
});

const locked = computed(() => Boolean(props.accepted));
const operationBusy = computed(() => props.busy || submitting.value);
const previewOrder = computed(() => ({
  orderNo: props.orderNo,
  title: props.product.name || "产品附件",
}));
const productTypes = computed(() => {
  const configured = Array.isArray(values.value.contract_product_types) ? values.value.contract_product_types : [];
  const options = configured.map((label) => ({ value: String(label).includes("定制") ? "custom" : "standard", label }));
  const current = options.some((item) => item.value === form.productType)
    ? []
    : [{ value: form.productType, label: form.productType === "custom" ? "定制产品" : "历史类型" }];
  return [...current, ...options.filter((item, index, list) => list.findIndex((candidate) => candidate.value === item.value) === index)];
});

async function save() {
  if (operationBusy.value) return;
  error.value = "";
  if (!form.name.trim()) {
    error.value = "产品名称不能为空";
    return;
  }
  if (!(Number(form.quantity) > 0)) {
    error.value = "产品数量必须大于 0";
    return;
  }
  submitting.value = true;
  try {
    const customRequirements = {
      ...custom,
      makeBuy: form.makeBuy,
      customized: form.customized,
      shippingMethod: form.shippingMethod,
      labelContent: form.labelContent,
      brandModel: form.brandModel,
      customContent: form.customContent,
      size: form.size,
      color: form.color,
      function: form.functionRequirement,
      packaging: form.packaging,
      logo: form.logo,
      other: form.other,
      notes: form.customNotes,
      drawings: form.drawingsText.split("\n").map((item) => item.trim()).filter(Boolean),
      files: form.customFilesText.split("\n").map((item) => item.trim()).filter(Boolean),
      confirmFiles: form.confirmFilesText.split("\n").map((item) => item.trim()).filter(Boolean),
    };
    await props.mutate(() => productionOrderApi.updateProduct(props.orderNo, props.product.productNo, {
      version: props.orderVersion,
      name: form.name,
      specification: form.specification,
      productType: form.productType,
      quantity: Number(form.quantity),
      unit: form.unit,
      dueDate: form.dueDate,
      requirement: form.requirement,
      remark: form.remark,
      customRequirements,
      processHours: {
        sheet: Number(form.processHours.sheet || 0),
        wood: Number(form.processHours.wood || 0),
        assembly: Number(form.processHours.assembly || 0),
      },
      attachments: form.customFilesText.split("\n").map((item) => item.trim()).filter(Boolean),
      changeNote: "更新产品资料、定制要求和工时",
    }));
    emit("close");
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "产品资料保存失败";
  } finally {
    submitting.value = false;
  }
}
function requestClose() {
  if (operationBusy.value) return;
  emit("close");
}
function appendFiles(event, field) {
  const names = [...(event?.target?.files || [])].map((file) => file.name).filter(Boolean);
  if (!names.length) return;
  const current = String(form[field] || "").split("\n").map((item) => item.trim()).filter(Boolean);
  form[field] = [...new Set([...current, ...names])].join("\n");
  if (event?.target) event.target.value = "";
}
function fileLines(value) {
  return String(value || "")
    .split("\n")
    .map((item) => item.trim())
    .filter(Boolean);
}
function openAttachmentPreview(value, title) {
  const files = fileLines(value);
  if (!files.length) return;
  previewFiles.value = files;
  previewTitle.value = title;
  previewOpen.value = true;
}
</script>

<template>
  <ModalDialog :title="`${product.name || '产品'} · 产品资料`" :busy="operationBusy" wide @close="requestClose">
    <div class="form-stack product-edit-dialog">
      <p v-if="locked" class="inline-alert is-warning" role="status">订单已接单，产品关键资料已锁定；如需变更请走订单变更流程。</p>
      <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>
      <div class="form-grid columns-3">
        <label><span>产品名称</span><input v-model.trim="form.name" :disabled="locked" required /></label>
        <label><span>规格型号</span><input v-model.trim="form.specification" :disabled="locked" /></label>
        <label><span>产品类型</span><select v-model="form.productType" :disabled="locked"><option v-for="item in productTypes" :key="item.value" :value="item.value">{{ item.label }}</option></select></label>
        <label><span>数量</span><input v-model.number="form.quantity" type="number" min="0.001" step="0.001" :disabled="locked" required /></label>
        <label><span>单位</span><input v-model.trim="form.unit" :disabled="locked" /></label>
        <label><span>纳期</span><input v-model="form.dueDate" type="date" :disabled="locked" /></label>
        <label><span>自制 / 外购</span><input v-model.trim="form.makeBuy" :disabled="locked" /></label>
        <label><span>是否定制</span><input v-model.trim="form.customized" :disabled="locked" /></label>
        <label><span>发货方式</span><input v-model.trim="form.shippingMethod" :disabled="locked" /></label>
        <label><span>标签内容</span><input v-model.trim="form.labelContent" :disabled="locked" /></label>
        <label><span>品牌型号</span><input v-model.trim="form.brandModel" :disabled="locked" /></label>
        <label><span>定制内容</span><input v-model.trim="form.customContent" :disabled="locked" /></label>
      </div>
      <section class="form-section product-custom-requirements">
        <div class="section-title-row">
          <div><h3>定制要求</h3><p>定制产品请分别登记尺寸、颜色、功能、包装、Logo 和其他验收依据，便于合同、生产和交付核对。</p></div>
        </div>
        <div class="form-grid columns-3">
          <label><span>尺寸</span><textarea v-model.trim="form.size" rows="2" :disabled="locked" placeholder="例如：1200 × 600 × 750 mm" /></label>
          <label><span>颜色</span><textarea v-model.trim="form.color" rows="2" :disabled="locked" placeholder="例如：按客户色卡" /></label>
          <label><span>功能</span><textarea v-model.trim="form.functionRequirement" rows="2" :disabled="locked" placeholder="填写功能或配置要求" /></label>
          <label><span>包装</span><textarea v-model.trim="form.packaging" rows="2" :disabled="locked" placeholder="填写包装、分箱或防护要求" /></label>
          <label><span>Logo</span><textarea v-model.trim="form.logo" rows="2" :disabled="locked" placeholder="填写标识、印刷或贴标要求" /></label>
          <label><span>其他</span><textarea v-model.trim="form.other" rows="2" :disabled="locked" placeholder="填写适用场景、验收或其他要求" /></label>
          <label class="span-3"><span>定制备注</span><textarea v-model.trim="form.customNotes" rows="3" :disabled="locked" placeholder="填写客户确认过的补充说明、内部交接和注意事项" /></label>
        </div>
      </section>
      <section class="form-section product-edit-section">
        <div class="section-title-row"><div><h3>生产工时</h3><p>修改后会同步未开始的车间任务。</p></div></div>
        <div class="form-grid columns-3">
          <label><span>钣金工时</span><input v-model.number="form.processHours.sheet" type="number" min="0" step="0.01" :disabled="locked" /></label>
          <label><span>木工工时</span><input v-model.number="form.processHours.wood" type="number" min="0" step="0.01" :disabled="locked" /></label>
          <label><span>装配工时</span><input v-model.number="form.processHours.assembly" type="number" min="0" step="0.01" :disabled="locked" /></label>
        </div>
      </section>
      <div class="form-grid columns-2">
        <label class="span-2"><span>需求 / 技术要求</span><textarea v-model.trim="form.requirement" rows="4" :disabled="locked" /></label>
        <label class="span-2"><span>产品备注</span><textarea v-model.trim="form.remark" rows="3" :disabled="locked" /></label>
        <label class="span-2"><span>图纸 / CAD附件（每行一个文件名或存储链接）</span><textarea v-model="form.drawingsText" rows="3" :disabled="locked" /><span class="attachment-picker"><input type="file" multiple accept=".pdf,.dwg,.dxf,.step,.stp,.iges,.igs,.zip,.rar,.7z,image/*" :disabled="locked" @change="appendFiles($event, 'drawingsText')" />选择本地图纸文件</span><span v-if="fileLines(form.drawingsText).length" class="attachment-preview-row"><span class="attachment-count"><FileImage />{{ fileLines(form.drawingsText).length }} 个文件</span><button type="button" class="text-button" @click.prevent.stop="openAttachmentPreview(form.drawingsText, '图纸 / CAD附件预览')"><Eye />预览附件</button></span></label>
        <label class="span-2"><span>定制内容附件（每行一个文件名或存储链接）</span><textarea v-model="form.customFilesText" rows="3" :disabled="locked" /><span v-if="fileLines(form.customFilesText).length" class="attachment-preview-row"><span class="attachment-count"><FileImage />{{ fileLines(form.customFilesText).length }} 个文件</span><button type="button" class="text-button" @click.prevent.stop="openAttachmentPreview(form.customFilesText, '定制内容附件预览')"><Eye />预览附件</button></span></label>
        <label class="span-2"><span>客户确认附件（每行一个文件名或存储链接）</span><textarea v-model="form.confirmFilesText" rows="3" :disabled="locked" /><span v-if="fileLines(form.confirmFilesText).length" class="attachment-preview-row"><span class="attachment-count"><FileImage />{{ fileLines(form.confirmFilesText).length }} 个文件</span><button type="button" class="text-button" @click.prevent.stop="openAttachmentPreview(form.confirmFilesText, '客户确认附件预览')"><Eye />预览附件</button></span></label>
      </div>
    </div>
    <template #footer>
      <button class="secondary-button" type="button" :disabled="operationBusy" @click="requestClose">取消</button>
      <button class="primary-button" type="button" :disabled="operationBusy || locked" data-ai-action="orders.product.save" @click="save"><Save /> {{ operationBusy ? "保存中" : "保存产品资料" }}</button>
    </template>
  </ModalDialog>
  <ContractScanViewer :open="previewOpen" :order="previewOrder" :files="previewFiles" :title="previewTitle" empty-title="暂无附件" empty-description="该产品当前没有登记可查看的附件。" @close="previewOpen = false" />
</template>

<style scoped>
.attachment-picker {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 5px;
  color: #2563eb;
  font-size: 11px;
  cursor: pointer;
}
.attachment-picker input { max-width: 180px; color: #64748b; font-size: 11px; }
.attachment-preview-row { display: inline-flex; align-items: center; flex-wrap: wrap; gap: 10px; margin-top: 6px; }
.attachment-count { display: inline-flex; align-items: center; gap: 4px; color: #64748b; font-size: 11px; }
.attachment-count svg { width: 13px; height: 13px; color: #2563eb; }
.attachment-preview-row .text-button { display: inline-flex; align-items: center; gap: 4px; }
.attachment-preview-row .text-button svg { width: 13px; height: 13px; }
</style>
