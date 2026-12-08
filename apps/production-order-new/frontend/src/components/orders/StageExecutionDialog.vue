<script setup>
import { ExternalLink, History } from "@lucide/vue";
import { computed, onMounted, reactive, ref, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";
import ModalDialog from "@/components/ui/ModalDialog.vue";

const props = defineProps({ orderNo: { type: String, required: true }, product: { type: Object, required: true }, busy: Boolean, mutate: { type: Function, required: true } });
const emit = defineEmits(["close"]);
const error = ref("");
const submitting = ref(false);
const directoryError = ref("");
const employees = ref([]);
const purchaseActions = [
  { id: "inventory_call", label: "库存调用" },
  { id: "purchase_order", label: "采购下单" },
  { id: "purchase_arrival", label: "采购到货" },
  { id: "workshop_production", label: "车间生产" },
];
const defaultAction = { purchase: "inventory_call", assembly: "assembly_delivery", quality: "inspection", warehouse: "warehouse_entry" };
const form = reactive({ action: defaultAction[props.product.currentStep] || "", splitItemId: "", quantity: 0, ownerId: "", owner: "", supplier: "", requiredDate: "", actualAt: new Date().toISOString().slice(0, 16), unitPrice: null, parts: "", processHours: null, conclusion: "检验合格", warehouse: "", receiptNo: "", inventoryLocation: "", materialIssueNo: "", packageStatus: "包装完整", note: "", attachmentsText: "", purchaseOrderNo: "", purchaseBatchId: "", purchaseKind: "finished", purchaseInspection: "到货检验合格", acceptedQuantity: 0, supplierQuotesText: "", comparisonNote: "", reminderDaysText: "7、3、1" });
const availableSplits = computed(() => (props.product.splitItems || []).filter((item) => item.currentStep === props.product.currentStep));
const selectedSplit = computed(() => availableSplits.value.find((item) => String(item.id) === String(form.splitItemId)) || null);
const targetQuantity = computed(() => Number(selectedSplit.value?.quantity ?? props.product.quantity));
const matchingBatches = computed(() => (props.product.executionBatches || []).filter((item) => item.stepId === props.product.currentStep && item.action === form.action && String(item.splitItemId || "") === String(form.splitItemId || "") && !["failed", "returned"].includes(item.status)));
const completedQuantity = computed(() => matchingBatches.value.at(-1)?.cumulativeQuantity || 0);
const purchaseOrders = computed(() => (props.product.executionBatches || []).filter((item) => item.stepId === "purchase" && item.action === "purchase_order" && String(item.splitItemId || "") === String(form.splitItemId || "") && item.status !== "returned"));
const availablePurchaseOrders = computed(() => purchaseOrders.value.filter((item) => Number(item.detail?.receivedQuantity || 0) < Number(item.quantity)));
const selectedPurchaseOrder = computed(() => purchaseOrders.value.find((item) => String(item.id) === String(form.purchaseBatchId)) || null);
const acceptedPurchaseQuantity = computed(() => (props.product.executionBatches || []).filter((item) => item.stepId === "purchase" && item.action === "purchase_arrival" && String(item.splitItemId || "") === String(form.splitItemId || "") && item.status !== "returned").at(-1)?.cumulativeQuantity || 0);
const committedPurchaseQuantity = computed(() => purchaseOrders.value.reduce((sum, item) => sum + Math.max(0, Number(item.quantity) - Number(item.detail?.receivedQuantity || 0)), 0));

function batchPurchasePrice(batch) {
  const detail = batch?.detail && typeof batch.detail === "object" ? batch.detail : {};
  const raw = detail.unitPrice ?? detail.unit_price ?? detail.price;
  const value = Number(raw);
  return Number.isFinite(value) && value >= 0 ? value : null;
}
function localPurchaseHistory(scopeId = "") {
  return (props.product.executionBatches || [])
    .filter((batch) => batch.stepId === "purchase" && batch.action === "purchase_order" && String(batch.splitItemId || "") === String(scopeId || ""))
    .map((batch) => {
      const unitPrice = batchPurchasePrice(batch);
      return unitPrice === null ? null : {
        batchId: batch.id,
        supplier: batch.supplier || "",
        unitPrice,
        unit: batch.unit || selectedSplit.value?.unit || props.product.unit,
        quantity: batch.quantity,
        purchaseOrderNo: batch.detail?.purchaseOrderNo || "",
        purchasedAt: batch.actualAt || batch.createdAt || "",
      };
    })
    .filter(Boolean)
    .sort((left, right) => String(right.purchasedAt || "").localeCompare(String(left.purchasedAt || "")) || Number(right.batchId || 0) - Number(left.batchId || 0));
}
const purchasePriceHistory = computed(() => {
  const split = selectedSplit.value;
  if (split) {
    if (Array.isArray(split.purchasePriceHistory) && split.purchasePriceHistory.length) return split.purchasePriceHistory;
    return localPurchaseHistory(form.splitItemId);
  }
  if (Array.isArray(props.product.purchasePriceHistory) && props.product.purchasePriceHistory.length) return props.product.purchasePriceHistory;
  return localPurchaseHistory("");
});
const latestPurchase = computed(() => purchasePriceHistory.value[0] || null);
const purchaseSupplierOptions = computed(() => {
  const seen = new Set();
  return purchasePriceHistory.value.filter((item) => {
    const key = String(item.supplier || "").trim();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
});
const purchasePriceSuggestion = ref(null);
const purchasePriceTouched = ref(false);
const scopedWorkshopTasks = computed(() => (props.product.workshopTasks || []).filter((item) => {
  if (item.status === "cancelled") return false;
  if (props.product.currentStep === "purchase" && !["sheet", "wood"].includes(item.workshop)) return false;
  if (props.product.currentStep === "assembly" && item.workshop !== "assembly") return false;
  return String(item.splitItemId || "") === String(form.splitItemId || "");
}));
const workshopFlowRequired = computed(() => scopedWorkshopTasks.value.length > 0);
const workshopControlled = computed(() => form.action === "workshop_production" || (form.action === "assembly_delivery" && workshopFlowRequired.value));
const remainingQuantity = computed(() => {
  if (form.action === "purchase_order") return Math.max(0, targetQuantity.value - Number(acceptedPurchaseQuantity.value) - committedPurchaseQuantity.value);
  if (form.action === "purchase_arrival") return Math.max(0, Number(selectedPurchaseOrder.value?.quantity || 0) - Number(selectedPurchaseOrder.value?.detail?.receivedQuantity || 0));
  return Math.max(0, targetQuantity.value - Number(completedQuantity.value));
});
const actionLabel = computed(() => [...purchaseActions, { id: "assembly_delivery", label: "装配交付并送检" }, { id: "inspection", label: "登记检验" }, { id: "warehouse_entry", label: "成品入库" }].find((item) => item.id === form.action)?.label || "节点办理");
const operationBusy = computed(() => props.busy || submitting.value);

function resetQuantity() { form.quantity = remainingQuantity.value; }
watch([() => form.action, () => form.splitItemId, () => form.purchaseBatchId], resetQuantity, { immediate: true });
function refreshPurchasePriceSuggestion() {
  const suggestion = latestPurchase.value;
  const previous = purchasePriceSuggestion.value;
  if (form.action === "purchase_order" && suggestion && (!purchasePriceTouched.value || form.unitPrice === null || form.unitPrice === "" || Number(form.unitPrice) === Number(previous))) {
    form.unitPrice = Number(suggestion.unitPrice);
  }
  purchasePriceSuggestion.value = suggestion?.unitPrice ?? null;
}
function usePurchasePrice(entry = latestPurchase.value, { supplier = true } = {}) {
  if (!entry) return;
  form.unitPrice = Number(entry.unitPrice || 0);
  purchasePriceTouched.value = false;
  purchasePriceSuggestion.value = Number(entry.unitPrice || 0);
  if (supplier && entry.supplier) form.supplier = entry.supplier;
}
function onSupplierChange() {
  const value = String(form.supplier || "").trim();
  const match = purchasePriceHistory.value.find((item) => String(item.supplier || "").trim() === value);
  if (match) usePurchasePrice(match, { supplier: false });
}
watch([() => form.action, () => form.splitItemId, latestPurchase], () => {
  if (form.action !== "purchase_order") {
    purchasePriceTouched.value = false;
    purchasePriceSuggestion.value = null;
    return;
  }
  refreshPurchasePriceSuggestion();
}, { immediate: true });
watch(() => form.action, (action) => { form.conclusion = action === "inspection" ? "检验合格" : ""; });
watch(availablePurchaseOrders, (items) => { if (form.action === "purchase_arrival" && !items.some((item) => String(item.id) === String(form.purchaseBatchId))) form.purchaseBatchId = items[0]?.id || ""; }, { immediate: true });
watch(() => form.purchaseInspection, (value) => { if (value === "到货检验合格") form.acceptedQuantity = form.quantity; else if (value === "不合格，需退换") form.acceptedQuantity = 0; });
watch(() => form.quantity, (value) => { if (form.purchaseInspection === "到货检验合格") form.acceptedQuantity = value; });
function attachments() { return form.attachmentsText.split("\n").map((value) => value.trim()).filter(Boolean); }
function appendAttachmentFiles(event) {
  const names = [...(event?.target?.files || [])].map((file) => file.name).filter(Boolean);
  if (!names.length) return;
  form.attachmentsText = [...new Set([...attachments(), ...names])].join("\n");
  if (event?.target) event.target.value = "";
}
function supplierQuotes() { return form.supplierQuotesText.split("\n").map((value) => { const [supplier, unitPrice, note = ""] = value.split("|").map((item) => item.trim()); return supplier ? { supplier, unitPrice: Number(unitPrice || 0), note } : null; }).filter(Boolean); }
function chooseOwner() { form.owner = employees.value.find((item) => item.id === form.ownerId)?.name || ""; }
function requestClose() {
  if (operationBusy.value) return;
  emit("close");
}
function openWorkshop() {
  if (operationBusy.value || typeof window === "undefined") return;
  const task = (props.product.workshopTasks || []).find((item) => item.status !== "cancelled");
  const url = new URL(window.location.href);
  url.searchParams.set("workshop-order", props.orderNo);
  url.searchParams.set("workshop-product", props.product.productNo);
  if (task?.workshop) url.searchParams.set("workshop", task.workshop);
  if (task?.taskNo) url.searchParams.set("workshop-task", task.taskNo);
  url.hash = "#/workshop";
  window.history.pushState(null, "", `${url.pathname}${url.search}${url.hash}`);
  window.dispatchEvent(new Event("popstate"));
  emit("close");
}
async function submit() {
  if (operationBusy.value) return;
  error.value = "";
  if (props.product.splitMode === "split" && !form.splitItemId) { error.value = "请选择本次办理的拆单项"; return; }
  if (workshopControlled.value) {
    error.value = "该节点由车间任务的生产、检验和交接自动回写，请到车间排单办理";
    return;
  }
  const payload = {
    action: form.action,
    stepId: props.product.currentStep,
    splitItemId: form.splitItemId || undefined,
    quantity: Number(form.quantity),
    ownerId: form.ownerId || undefined,
    owner: form.owner,
    supplier: form.supplier,
    requiredDate: form.requiredDate,
    actualAt: form.actualAt,
    conclusion: form.conclusion,
    warehouse: form.warehouse,
    receiptNo: form.receiptNo,
    parts: form.parts.split("、").map((item) => item.trim()).filter(Boolean),
    processHours: form.processHours,
    packageStatus: form.packageStatus,
    purchaseOrderNo: form.purchaseOrderNo,
    purchaseBatchId: form.purchaseBatchId || undefined,
    purchaseKind: form.purchaseKind,
    purchaseInspection: form.purchaseInspection,
    acceptedQuantity: Number(form.acceptedQuantity || 0),
    supplierQuotes: supplierQuotes(),
    comparisonNote: form.comparisonNote,
    reminderDays: form.reminderDaysText.split(/[、,]/).map(Number).filter((item) => Number.isFinite(item) && item >= 0),
    note: form.note,
    inventoryLocation: form.inventoryLocation,
    materialIssueNo: form.materialIssueNo,
    attachments: attachments(),
    detail: form.unitPrice === null ? {} : { unitPrice: Number(form.unitPrice) },
  };
  submitting.value = true;
  try { await props.mutate(() => productionOrderApi.transitionProduct(props.orderNo, props.product.productNo, payload)); emit("close"); }
  catch (reason) { error.value = reason instanceof Error ? reason.message : "节点办理失败"; }
  finally { submitting.value = false; }
}
onMounted(async () => {
  try { employees.value = (await productionOrderApi.approvalDirectory()).items || []; }
  catch (reason) { directoryError.value = reason instanceof Error ? reason.message : "人员目录加载失败，将由系统记录当前登录人"; }
});
</script>

<template>
  <ModalDialog :title="`${product.name} · ${actionLabel}`" wide :busy="operationBusy" @close="requestClose">
    <div class="form-stack">
      <p v-if="error" class="inline-alert is-error" role="alert">{{ error }}</p>
      <div v-if="product.currentStep === 'purchase'" class="segmented-control" role="group" aria-label="备料方式"><button v-for="item in purchaseActions" :key="item.id" type="button" :class="{ active: form.action === item.id }" @click="form.action = item.id">{{ item.label }}</button></div>
      <p v-if="workshopControlled" class="inline-alert">车间任务必须依次完成资源预约、生产、独立检验和交接。交接后系统自动回写订单节点，订单中不重复登记完成数量。</p>
      <div class="summary-band"><span>{{ product.productNo }} · 目标 {{ targetQuantity }} {{ selectedSplit?.unit || product.unit }}</span><strong>已完成 {{ completedQuantity }}，剩余 {{ remainingQuantity }}</strong></div>
      <div class="form-grid columns-3">
        <label v-if="product.splitMode === 'split'" class="span-2"><span>拆单项</span><select v-model="form.splitItemId"><option value="">选择当前待办明细</option><option v-for="item in availableSplits" :key="item.id" :value="item.id">{{ item.categoryLabel }} · {{ item.name }} · {{ item.quantity }} {{ item.unit }}</option></select></label>
        <label v-if="!workshopControlled"><span>本次数量</span><input v-model.number="form.quantity" type="number" min="0.001" :max="remainingQuantity" step="0.001" /></label>
        <label v-if="!workshopControlled"><span>经办人</span><select v-model="form.ownerId" @change="chooseOwner"><option value="">当前登录人</option><option v-for="employee in employees" :key="employee.id" :value="employee.id">{{ employee.name }}{{ employee.departments?.length ? ` · ${employee.departments.join(' / ')}` : '' }}</option></select><small v-if="directoryError" role="alert">{{ directoryError }}</small></label>
        <label v-if="!workshopControlled"><span>实际完成时间</span><input v-model="form.actualAt" type="datetime-local" /></label>
        <template v-if="form.action === 'purchase_order'">
          <label><span>采购类型</span><select v-model="form.purchaseKind"><option value="finished">成品采购</option><option value="part">零部件采购</option></select></label><label><span>采购单号</span><input v-model.trim="form.purchaseOrderNo" required /></label><label><span>供应商</span><input v-model.trim="form.supplier" list="purchase-supplier-options" required @change="onSupplierChange" /><datalist id="purchase-supplier-options"><option v-for="item in purchaseSupplierOptions" :key="item.supplier" :value="item.supplier">最近价 ¥{{ Number(item.unitPrice || 0).toFixed(2) }}</option></datalist><small v-if="latestPurchase" class="field-hint">{{ latestPurchase.supplier }} · 最近采购价 ¥{{ Number(latestPurchase.unitPrice || 0).toFixed(2) }}</small></label><label><span>要求到货日期</span><input v-model="form.requiredDate" type="date" required /></label><label><span>采购单价</span><input v-model.number="form.unitPrice" type="number" min="0" step="0.01" @input="purchasePriceTouched = true" /><small v-if="latestPurchase" class="field-hint">最近采购价 ¥{{ Number(latestPurchase.unitPrice || 0).toFixed(2) }}<button type="button" class="inline-link-button" @click="usePurchasePrice()"><History />采用</button></small></label><label><span>到货提醒天数</span><input v-model.trim="form.reminderDaysText" placeholder="7、3、1" /></label><div v-if="purchasePriceHistory.length" class="purchase-price-history span-3"><div class="purchase-price-history-head"><span><History />最近采购记录</span><small>来自已登记的采购下单批次，可直接采用后再按本次报价调整。</small></div><div class="purchase-price-history-list"><button v-for="entry in purchasePriceHistory.slice(0, 5)" :key="entry.batchId || `${entry.supplier}-${entry.purchasedAt}`" type="button" class="purchase-price-history-item" @click="usePurchasePrice(entry)"><strong>{{ entry.supplier || '未记录供应商' }}</strong><span>¥{{ Number(entry.unitPrice || 0).toFixed(2) }} / {{ entry.unit || product.unit }}</span><small>{{ entry.purchaseOrderNo || '无采购单号' }} · {{ String(entry.purchasedAt || '').replace('T', ' ').slice(0, 16) || '未记录时间' }}</small></button></div></div><label class="span-3"><span>供应商比价（每行：供应商 | 单价 | 说明）</span><textarea v-model="form.supplierQuotesText" rows="3" /></label><label class="span-3"><span>单一来源说明（不足两家报价时必填）</span><input v-model.trim="form.comparisonNote" /></label>
        </template>
        <template v-if="form.action === 'inventory_call'">
          <label><span>库存库位</span><input v-model.trim="form.inventoryLocation" placeholder="如：成品库 A-01" /></label>
          <label><span>领料单号</span><input v-model.trim="form.materialIssueNo" placeholder="可选" /></label>
        </template>
        <template v-if="form.action === 'purchase_arrival'">
          <label class="span-2"><span>关联采购单</span><select v-model="form.purchaseBatchId" required><option value="">选择未收完的采购单</option><option v-for="item in availablePurchaseOrders" :key="item.id" :value="item.id">{{ item.detail?.purchaseOrderNo }} · {{ item.supplier }} · 剩余 {{ Number(item.quantity) - Number(item.detail?.receivedQuantity || 0) }} {{ item.unit }}</option></select></label><label><span>到货检验</span><select v-model="form.purchaseInspection"><option>到货检验合格</option><option>部分合格，需补货</option><option>不合格，需退换</option></select></label><label><span>本次合格数量</span><input v-model.number="form.acceptedQuantity" type="number" min="0" :max="form.quantity" step="0.001" :disabled="form.purchaseInspection === '不合格，需退换'" /></label>
        </template>
        <template v-if="form.action === 'workshop_production'">
          <div class="span-3 workshop-task-summary">
            <div v-for="task in scopedWorkshopTasks" :key="task.taskNo" class="workshop-task-summary-row"><div><strong>{{ task.processName }}</strong><span>{{ task.taskNo }} · {{ task.workshopLabel }}</span></div><div><b>{{ task.completedQuantity }} / {{ task.quantity }} {{ task.unit }}</b><span>{{ task.inspectionResult || task.statusLabel }}</span></div></div>
            <p v-if="!scopedWorkshopTasks.length" class="empty-copy">当前产品或拆单项未生成钣金/木工任务，请先在拆单决策或产品 BOM 中维护车间工时。</p>
          </div>
        </template>
        <template v-if="form.action === 'assembly_delivery' && workshopFlowRequired">
          <div class="span-3 workshop-task-summary">
            <div v-for="task in scopedWorkshopTasks" :key="task.taskNo" class="workshop-task-summary-row"><div><strong>{{ task.processName }}</strong><span>{{ task.taskNo }} · {{ task.workshopLabel }}</span></div><div><b>{{ task.completedQuantity }} / {{ task.quantity }} {{ task.unit }}</b><span>{{ task.inspectionResult || task.statusLabel }}</span></div></div>
          </div>
        </template>
        <template v-if="form.action === 'inspection'">
          <label><span>检验结论</span><select v-model="form.conclusion"><option>检验合格</option><option>检验不合格，返工处理</option></select></label><label><span>包装/外观</span><select v-model="form.packageStatus"><option>包装完整</option><option>轻微破损</option><option>数量异常</option><option>其他异常</option></select></label>
        </template>
        <template v-if="form.action === 'warehouse_entry'">
          <label><span>库位</span><input v-model.trim="form.warehouse" required /></label><label><span>入库单号</span><input v-model.trim="form.receiptNo" required /></label>
        </template>
        <label v-if="!workshopControlled" class="span-3"><span>结论或办理说明</span><input v-model.trim="form.conclusion" /></label>
        <label v-if="!workshopControlled" class="span-3"><span>附件名称或存储链接（每行一项）</span><textarea v-model="form.attachmentsText" rows="3" /><span class="attachment-picker"><input type="file" multiple accept="image/*,video/*,.pdf,.doc,.docx,.xls,.xlsx,.dwg,.dxf,.step,.stp,.iges,.igs,.zip,.rar,.7z" @change="appendAttachmentFiles" />选择本地附件</span></label>
        <label v-if="!workshopControlled" class="span-3"><span>备注</span><textarea v-model.trim="form.note" rows="2" /></label>
      </div>
      <section v-if="matchingBatches.length" class="form-section"><h3>本方式执行批次</h3><div class="execution-history"><div v-for="item in matchingBatches" :key="item.id"><b>第 {{ item.sequence }} 批 · {{ item.quantity }} {{ item.unit }}</b><span>累计 {{ item.cumulativeQuantity }} / {{ item.targetQuantity }} · {{ item.createdBy || '系统' }}</span><small>{{ item.actualAt.replace('T', ' ').slice(0, 16) }} · {{ item.conclusion }}</small></div></div></section>
    </div>
    <template #footer><button class="secondary-button" type="button" :disabled="operationBusy" @click="requestClose">取消</button><button v-if="workshopControlled" class="primary-button" type="button" :disabled="operationBusy" @click="openWorkshop"><ExternalLink /> 前往车间排单</button><button v-else class="primary-button" type="button" :disabled="operationBusy || !form.action || form.quantity <= 0 || form.quantity > remainingQuantity || (form.action === 'purchase_arrival' && !form.purchaseBatchId)" @click="submit">{{ operationBusy ? "办理中" : "确认本批办理" }}</button></template>
  </ModalDialog>
</template>

<style scoped>
.field-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  color: #64748b;
  font-size: 11px;
  line-height: 1.4;
}
.inline-link-button {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  border: 0;
  padding: 0;
  color: #2563eb;
  background: transparent;
  font: inherit;
  cursor: pointer;
}
.inline-link-button:hover { color: #1d4ed8; text-decoration: underline; }
.inline-link-button :deep(svg) { width: 12px; height: 12px; }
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
.purchase-price-history {
  display: grid;
  gap: 8px;
  border: 1px solid #dbe5f1;
  border-radius: 7px;
  padding: 10px;
  background: #f8fafc;
}
.purchase-price-history-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.purchase-price-history-head > span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #334155;
  font-weight: 700;
}
.purchase-price-history-head :deep(svg) { width: 14px; height: 14px; color: #2563eb; }
.purchase-price-history-head small { color: #64748b; }
.purchase-price-history-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 7px;
}
.purchase-price-history-item {
  display: grid;
  gap: 2px;
  min-width: 0;
  border: 1px solid #dce5ef;
  border-radius: 6px;
  padding: 8px;
  text-align: left;
  background: #fff;
  color: #334155;
  cursor: pointer;
}
.purchase-price-history-item:hover { border-color: #93c5fd; background: #eff6ff; }
.purchase-price-history-item strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.purchase-price-history-item span { color: #0f766e; font-size: 12px; font-variant-numeric: tabular-nums; }
.purchase-price-history-item small { overflow: hidden; color: #94a3b8; text-overflow: ellipsis; white-space: nowrap; }
@media (max-width: 640px) {
  .purchase-price-history-list { grid-template-columns: 1fr; }
}
</style>
