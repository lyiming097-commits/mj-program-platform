<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { apiDelete, apiFetchRaw, apiGet, apiPost, apiPut, apiUpload } from "@/api";
import ContractRegisterDrawer from "./ContractRegisterDrawer.vue";
import { contractGroups, newContractDraft } from "./contractRegisterFields";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useUnsavedChangesGuard } from "@/composables/useUnsavedChangesGuard";
const props = defineProps({ suspended: Boolean, readonly: Boolean });
const emit = defineEmits(["changed", "notice", "active"]);
const endpoint = "/api/production-order-new/contract-register";
const row = ref(null), draft = ref(newContractDraft()), snapshot = ref("");
const drawerRef = ref(null), fixedOpportunity = ref(null);
const editing = ref(false), busy = ref(false), fieldErrors = ref({}), operationError = ref("");
const confirm = ref(""), pendingAction = ref(null), attachmentToDelete = ref(null);
const opportunities = ref([]), opportunitiesLoading = ref(false), opportunitiesError = ref("");
const opportunityQuery = ref("");
const pendingFiles = ref([]), uploadStatus = ref("");
const dirty = computed(() => editing.value && (JSON.stringify(draft.value) !== snapshot.value || pendingFiles.value.length > 0));
useUnsavedChangesGuard(() => dirty.value || busy.value);
watch(row, value => emit("active", Boolean(value)));
let opportunitySequence = 0, detailSequence = 0, opportunityTimer;
async function searchOpportunities(value = "") {
  opportunityQuery.value = value;
  clearTimeout(opportunityTimer);
  const sequence = ++opportunitySequence;
  opportunitiesLoading.value = true;
  opportunitiesError.value = "";
  opportunityTimer = setTimeout(async () => {
    try {
      const result = await apiGet(`${endpoint}/opportunities?q=${encodeURIComponent(value)}`);
      if (sequence !== opportunitySequence) return;
      const selected = opportunities.value.find(item => item.value === draft.value.opportunityId);
      opportunities.value = result.items || [];
      if (selected && !opportunities.value.some(item => item.value === selected.value)) opportunities.value.unshift(selected);
    } catch (reason) { if (sequence === opportunitySequence) opportunitiesError.value = reason.message; }
    finally { if (sequence === opportunitySequence) opportunitiesLoading.value = false; }
  }, 200);
}
function startEdit() {
  if (props.readonly) return;
  pendingFiles.value = [];
  draft.value = newContractDraft(row.value);
  snapshot.value = JSON.stringify(draft.value);
  fieldErrors.value = {};
  operationError.value = "";
  opportunities.value = row.value?.opportunityId ? [{ value: row.value.opportunityId, label: row.value.opportunityName || row.value.opportunityId, description: row.value.opportunityCustomerName, searchText: row.value.opportunityCustomerName }] : [];
  editing.value = true;
  if (!fixedOpportunity.value) searchOpportunities();
  nextTick(() => drawerRef.value?.focusField(fixedOpportunity.value ? "name" : "opportunityId"));
}
function create(opportunity = null, order = null) {
  if (props.readonly) return;
  fixedOpportunity.value = opportunity;
  ++detailSequence; row.value = { orderId: order?.id || "", orderLabel: order ? [order.orderNumber, order.name].filter(Boolean).join(" · ") : "", orderNumber: order?.orderNumber || "", status: "draft", opportunityId: opportunity?.id || "", opportunityName: opportunity?.name || "", opportunityCustomerName: opportunity?.customerName || "" }; startEdit();
}
async function open(item, opportunity = null) {
  fixedOpportunity.value = opportunity;
  const sequence = ++detailSequence;
  operationError.value = "";
  try {
    const result = await apiGet(`${endpoint}/${item.id}`);
    if (sequence !== detailSequence) return;
    row.value = result.item;
    editing.value = false;
    await nextTick();
    document.getElementById("contract-register-form")?.scrollTo({ top: 0 });
    operationError.value = "";
  } catch (reason) { if (sequence === detailSequence) operationError.value = reason.message; }
}
function closeNow() { ++opportunitySequence; clearTimeout(opportunityTimer); row.value = null; pendingFiles.value = []; editing.value = false; operationError.value = ""; ++detailSequence; }
function guardAction(action) {
  if (busy.value) return;
  if (!dirty.value) return action();
  pendingAction.value = action;
  confirm.value = "discard";
}
function close() { guardAction(closeNow); }
function cancel() { guardAction(() => { if (!row.value?.id) closeNow(); else editing.value = false; }); }
function discard() {
  const action = pendingAction.value;
  confirm.value = "";
  pendingAction.value = null;
  action?.();
}
function setField(key, value) { draft.value = { ...draft.value, [key]: value }; delete fieldErrors.value[key]; }
function validate() {
  const errors = {};
  contractGroups.flatMap(group => group.fields).forEach(field => {
    if (field.required && !String(draft.value[field.key]).trim()) errors[field.key] = `请填写${field.label}`;
  });
  if (!errors.amount && (!/^\d+(\.\d{1,2})?$/.test(String(draft.value.amount)) || Number(draft.value.amount) >= 1e14)) errors.amount = "请输入非负金额，最多两位小数、十四位整数";
  if (draft.value.orderEffect === "adjustment" && !/^-?\d+(\.\d{1,2})?$/.test(String(draft.value.adjustmentAmount))) errors.adjustmentAmount = "请输入增减金额，减少时填写负数";
  if (draft.value.startDate && draft.value.endDate && draft.value.endDate < draft.value.startDate) errors.endDate = "到期日期不能早于生效日期";
  if (["signed", "executing", "completed"].includes(draft.value.status) && !draft.value.signingDate) errors.signingDate = "当前状态须填写签订日期";
  fieldErrors.value = errors;
  return !Object.keys(errors).length;
}
async function focusError() {
  await nextTick();
  const key = Object.keys(fieldErrors.value)[0];
  if (key) await drawerRef.value?.focusField(key);
}
async function save() {
  if (busy.value || props.readonly || props.suspended) return;
  operationError.value = "";
  if (!validate()) { operationError.value = "请检查标记的合同字段"; await focusError(); return; }
  busy.value = true;
  let fieldsSaved = false;
  try {
    const result = row.value.id
      ? await apiPut(`${endpoint}/${row.value.id}`, { ...draft.value, updatedAt: row.value.updatedAt })
      : await apiPost(endpoint, { ...draft.value });
    row.value = result.item;
    fieldsSaved = true;
    snapshot.value = JSON.stringify(draft.value);
    const count = pendingFiles.value.length;
    while (pendingFiles.value.length) {
      const file = pendingFiles.value[0];
      uploadStatus.value = `正在上传 ${count - pendingFiles.value.length + 1}/${count}：${file.name}`;
      const form = new FormData(); form.append("file", file); form.append("updatedAt", row.value.updatedAt);
      const uploaded = await apiUpload(`${endpoint}/${row.value.id}/attachments`, form);
      row.value = { ...row.value, updatedAt: uploaded.updatedAt, attachments: [...(row.value.attachments || []), uploaded.item] };
      pendingFiles.value = pendingFiles.value.slice(1);
    }
    editing.value = false;
    emit("notice", "合同已保存");
    await nextTick();
    document.getElementById("contract-register-form")?.scrollTo({ top: 0 });
  } catch (reason) {
    operationError.value = fieldsSaved ? `合同信息已保存，附件未全部上传：${reason.message}。未上传文件已保留，可重试保存。` : reason.message;
    fieldErrors.value = reason.data?.fieldErrors || {};
  } finally { busy.value = false; uploadStatus.value = ""; }
  if (fieldsSaved) emit("changed", row.value);
  if (fieldsSaved && pendingFiles.value.length) { await nextTick(); await drawerRef.value?.showAttachments(); }
  if (editing.value) await focusError();
}
async function remove() {
  if (busy.value || props.readonly || props.suspended) return;
  busy.value = true;
  try {
    await apiDelete(`${endpoint}/${row.value.id}`, { body: { updatedAt: row.value.updatedAt } });
    confirm.value = "";
    closeNow();
    emit("notice", "合同已删除");
    emit("changed");
  } catch (reason) { confirm.value = ""; operationError.value = reason.message; }
  finally { busy.value = false; }
}

function addFiles(files) {
  operationError.value = "";
  const accepted = [];
  for (const file of files) {
    if (!/\.(pdf|docx?|xlsx?|jpe?g|png|webp)$/i.test(file.name) || file.size <= 0 || file.size > 10 * 1024 * 1024) {
      operationError.value = "支持 PDF、Word、Excel 和 JPG/PNG/WebP 图片，单份须大于 0 且不超过 10MB";
      continue;
    }
    accepted.push(file);
  }
  pendingFiles.value = accepted;
}
async function downloadAttachment(file) {
  operationError.value = "";
  try {
    const response = await apiFetchRaw(`${endpoint}/${row.value.id}/attachments/${file.id}`, { method: "GET" });
    const url = URL.createObjectURL(await response.blob()), anchor = document.createElement("a");
    anchor.href = url; anchor.download = file.name; document.body.appendChild(anchor); anchor.click(); anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (reason) { operationError.value = reason.message; }
}
async function removeAttachment() {
  if (busy.value || props.readonly || props.suspended) return;
  busy.value = true;
  try {
    const file = attachmentToDelete.value;
    const result = await apiDelete(`${endpoint}/${row.value.id}/attachments/${file.id}`, { body: { updatedAt: row.value.updatedAt } });
    row.value = { ...row.value, updatedAt: result.updatedAt, attachments: row.value.attachments.filter(item => item.id !== file.id) };
    emit("changed", row.value);
  } catch (reason) { operationError.value = reason.message; }
  finally { busy.value = false; confirm.value = ""; }
}
function confirmAction() { if (confirm.value === "delete") remove(); else if (confirm.value === "attachment") removeAttachment(); else discard(); }
const confirmTitle = computed(() => confirm.value === "delete" ? "删除合同" : confirm.value === "attachment" ? "删除合同附件" : "是否放弃修改");
const confirmMessage = computed(() => confirm.value === "delete" ? `删除后，合同“${row.value?.name}”将从台账中移除，CRM 商机保留。` : confirm.value === "attachment" ? `确认删除附件“${attachmentToDelete.value?.name}”？` : "当前合同的修改及待上传文件尚未保存。");
onBeforeUnmount(() => { ++opportunitySequence; ++detailSequence; clearTimeout(opportunityTimer); });
defineExpose({ create, open, cancelPendingOpen: () => { ++detailSequence; } });
</script>

<template>
  <p v-if="operationError && !row" role="alert" class="px-4 py-2 text-sm text-red-600">{{ operationError }}</p>
  <ContractRegisterDrawer ref="drawerRef" :row="readonly && row ? { ...row, canEdit: false } : row" :draft="draft" :editing="editing" :busy="busy" :suspended="suspended || Boolean(confirm)" :errors="fieldErrors" :error="operationError" :fixed-opportunity="fixedOpportunity" :pending-files="pendingFiles" :upload-status="uploadStatus" :opportunities="opportunities" :opportunities-loading="opportunitiesLoading" :opportunities-error="opportunitiesError" @close="close" @cancel="cancel" @save="save" @edit="startEdit" @delete="confirm = 'delete'" @set-field="setField" @search-opportunities="searchOpportunities" @retry-opportunities="searchOpportunities(opportunityQuery)" @add-files="addFiles" @attachment-error="operationError = $event" @download-attachment="downloadAttachment" @delete-attachment="file => { attachmentToDelete = file; confirm = 'attachment'; }" />
  <UnsavedChangesDialog :open="Boolean(confirm) && !suspended" :title="confirmTitle" :message="confirmMessage" :cancel-text="confirm === 'discard' ? '继续编辑' : '取消'" :confirm-text="confirm === 'discard' ? '确认放弃' : '确认删除'" :confirm-disabled="busy" @cancel="() => { if (!busy) confirm = ''; }" @confirm="confirmAction" />
</template>
