<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { PlatformSearchSelect } from "@platform-ui";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import { serviceApi } from "@/serviceApi";
import ModalShell from "@/components/ModalShell.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";

const props = defineProps({ project: { type: Object, required: true }, crm: { type: Object, default: null }, suspended: Boolean });
const emit = defineEmits(["close", "saved", "updated", "dirty-change", "busy-change"]);
let savedProject = JSON.parse(JSON.stringify(props.project)), disposed = false;
const sourceCrm = Boolean(savedProject.sourceCrmId);
const info = savedProject.businessData?.projectInfo || savedProject.businessData?.projectInfoRecords?.["early-approval"] || {};
const earlyNode = savedProject.nodes?.find(node => node.nodeKey === "early-approval");
const leads = { ...earlyNode?.businessData?.projectLeads, ...savedProject.projectLeads };
const leadEditable = Boolean(earlyNode?.enabled !== false && !["completed", "skipped"].includes(earlyNode?.status) && earlyNode?.permissions?.canEdit);
const member = selection => selection?.members?.[0] || selection || {};
const money = value => value === null || value === undefined || value === "" ? "" : String(Number(value) / 10000);
const natures = sourceCrm ? props.crm?.integrationWorkTypes : info.nature;
const draft = reactive({
  name: savedProject.name || "", customer: savedProject.customer || "",
  nature: Array.isArray(natures) ? natures.join("、") : natures || "",
  amount: money(sourceCrm ? props.crm?.amount : info.amount), designFee: money(info.designFee), grossProfit: money(info.grossProfit),
  actualStartDate: savedProject.actualStartDate || "", ownerUserId: savedProject.ownerUserId || "",
  design: member(leads.design).userId || "", solution: member(leads.solution).userId || "",
  tender: member(info.tenderOwner).userId || "", description: info.info ?? savedProject.summary ?? "",
});
let baseline = JSON.stringify(draft), savedLeadIds = { design: draft.design, solution: draft.solution };
const dirty = computed(() => JSON.stringify(draft) !== baseline);
const saving = ref(false), error = ref(""), fields = ref({}), discardOpen = ref(false);
const form = ref(null), employees = ref([]), directoryLoading = ref(false), directoryError = ref("");
const previousFocus = document.activeElement;
const currentNode = savedProject.nodes?.find(node => node.nodeKey === savedProject.currentNodeKey);
const originalPeople = [
  { userId: savedProject.ownerUserId, name: savedProject.ownerName }, member(leads.design), member(leads.solution), member(info.tenderOwner),
].filter(person => person.userId);
const directoryPeople = computed(() => [...new Map([...originalPeople, ...employees.value].map(person => [String(person.userId), person])).values()]);
const personFields = [
  { key: "ownerUserId", label: "销售负责人", disabled: sourceCrm }, { key: "design", label: "设计负责人", disabled: !leadEditable },
  { key: "solution", label: "方案负责人", disabled: !leadEditable }, { key: "tender", label: "投标负责人", disabled: false },
];
function employeeOptions({ q = "" } = {}) {
  return directoryPeople.value.filter(person => matchesDirectorySearchKeyword(q, { names: person.name, ids: person.userId, pinyin: person.pinyin, pinyinInitials: person.pinyinInitials }))
    .map(person => ({ value: String(person.userId), label: person.name || String(person.userId), pinyin: person.pinyin, pinyinInitials: person.pinyinInitials }));
}
function selectedName(userId) { return directoryPeople.value.find(person => String(person.userId) === userId)?.name || ""; }
async function loadDirectory() {
  directoryLoading.value = true; directoryError.value = "";
  try { const result = await serviceApi.employeeDirectory(); if (!disposed) employees.value = result.items || []; }
  catch (reason) { if (!disposed) directoryError.value = reason.message || "人员读取失败，请重试。"; }
  finally { if (!disposed) directoryLoading.value = false; }
}
function requestClose() {
  if (saving.value || props.suspended) return;
  if (dirty.value) discardOpen.value = true; else emit("close");
}
function discard() { baseline = JSON.stringify(draft); discardOpen.value = false; emit("dirty-change", false); emit("close"); }
function keydown(event) {
  if (props.suspended || discardOpen.value) return;
  const dialog = form.value?.closest('[role="dialog"]');
  if (!dialog) return;
  // Shared pickers own their open menus and the first Escape key.
  if (dialog.querySelector('[aria-expanded="true"]') || document.querySelector('.platform-search-select__options')) return;
  if (event.key === "Escape") { event.preventDefault(); event.stopImmediatePropagation(); requestClose(); }
  if (event.key !== "Tab") return;
  const controls = [...dialog.querySelectorAll('button, input, textarea, [tabindex="0"]')].filter(element => !element.disabled && element.getClientRects().length);
  const first = controls[0], last = controls.at(-1);
  if (!first) { event.preventDefault(); dialog.focus(); }
  else if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) { event.preventDefault(); first.focus(); }
}
function beforeUnload(event) { if (dirty.value || saving.value) { event.preventDefault(); event.returnValue = ""; } }
function validate() {
  const invalid = {};
  if (!draft.name.trim()) invalid.name = "请填写项目名称";
  if (!sourceCrm && !draft.customer.trim()) invalid.customer = "请填写客户名称";
  for (const [key, label] of [["amount", "项目金额"], ["designFee", "设计费"], ["grossProfit", "项目毛利"]]) {
    if (draft[key] !== "" && (!Number.isFinite(Number(draft[key])) || Math.abs(Number(draft[key])) > 1e10 || (key !== "grossProfit" && Number(draft[key]) < 0))) invalid[key] = `请填写有效的${label}`;
  }
  for (const field of personFields) if (!field.disabled && draft[field.key] && !selectedName(draft[field.key])) invalid[field.key] = "请从通讯录选择负责人";
  fields.value = invalid;
  if (Object.keys(invalid).length) { void nextTick(() => form.value?.querySelector('[aria-invalid="true"]')?.focus()); return false; }
  return true;
}
const rawMoney = value => value === "" ? null : (Number(value) * 10000).toFixed(2);
function person(userId) { return userId ? { userId, name: selectedName(userId) } : { userId: "", name: "" }; }
function accept(result) {
  const item = result?.item || result?.project || result?.data || result;
  if (String(item?.id) !== String(savedProject.id) || item.serviceType !== "presales") throw new Error("项目保存结果不一致，请重新核对。");
  savedProject = item; emit("updated", item); return item;
}
async function save() {
  if (saving.value || !props.project.permissions?.canManage || !validate()) return;
  if (!dirty.value) { emit("close"); return; }
  saving.value = true; error.value = "";
  let savedLeads = false;
  try {
    const changedLeads = Object.fromEntries(["design", "solution"].filter(role => leadEditable && draft[role] !== savedLeadIds[role]).map(role => [role, person(draft[role])]));
    if (Object.keys(changedLeads).length) {
      const node = savedProject.nodes.find(row => row.nodeKey === "early-approval");
      if (!node.updatedAt) throw new Error("缺少负责人版本，请关闭后刷新项目再试。");
      accept(await serviceApi.updateProjectNode(savedProject.id, node.nodeKey, { expectedUpdatedAt: node.updatedAt, businessData: { projectLeads: changedLeads } }));
      savedLeadIds = { design: draft.design, solution: draft.solution }; savedLeads = true;
    }
    if (!savedProject.draftVersion || !savedProject.updatedAt) throw new Error("缺少项目版本，请关闭后刷新项目再试。");
    const data = savedProject.businessData || {};
    const projectInfo = { ...(data.projectInfo || info), designFee: rawMoney(draft.designFee), grossProfit: rawMoney(draft.grossProfit), tenderOwner: person(draft.tender) };
    const payload = { expectedDraftVersion: savedProject.draftVersion, expectedUpdatedAt: savedProject.updatedAt, actualStartDate: draft.actualStartDate,
      businessData: { ...data, projectInfo } };
    if (!sourceCrm) {
      Object.assign(payload, { name: draft.name.trim(), customer: draft.customer.trim(), ownerUserId: draft.ownerUserId, ownerName: selectedName(draft.ownerUserId), summary: draft.description });
      Object.assign(projectInfo, { name: payload.name, customer: payload.customer, owner: payload.ownerName, info: draft.description,
        nature: draft.nature.split(/[、,，]/).map(value => value.trim()).filter(Boolean), amount: rawMoney(draft.amount) });
    }
    const item = accept(await serviceApi.updateProject(savedProject.id, payload));
    baseline = JSON.stringify(draft); emit("dirty-change", false); emit("saved", item);
  } catch (reason) { error.value = (savedLeads ? "负责人已保存，其他修改尚未保存。" : "") + (reason.message || "项目保存失败，请重试。"); }
  finally { saving.value = false; }
}
watch(dirty, value => emit("dirty-change", value));
watch(saving, value => emit("busy-change", value), { flush: "sync" });
onMounted(async () => {
  window.addEventListener("keydown", keydown); window.addEventListener("beforeunload", beforeUnload);
  void loadDirectory(); await nextTick(); form.value?.querySelector('input:not([readonly]):not([disabled])')?.focus();
});
onBeforeUnmount(() => {
  disposed = true; window.removeEventListener("keydown", keydown); window.removeEventListener("beforeunload", beforeUnload);
  emit("dirty-change", false); emit("busy-change", false);
  void nextTick(() => { if (previousFocus?.isConnected) previousFocus.focus(); });
});
defineExpose({ discard });
</script>

<template>
  <ModalShell open title="编辑项目" wide mask-class="as-project-edit-mask" :busy="saving" :suspended="suspended || discardOpen" @close="requestClose">
    <form id="as-project-edit-form" ref="form" class="as-project-edit-form" novalidate @submit.prevent="save">
      <p v-if="sourceCrm" id="as-project-edit-crm-note" class="as-project-edit-note">项目名称、客户、性质、金额、销售负责人和概况由 CRM 维护。</p>
      <p v-if="error" class="as-project-view-error" role="alert">{{ error }}</p>
      <div class="as-form-grid">
        <label class="as-field as-field--wide"><span>项目名称 <span aria-hidden="true">*</span></span><input v-model="draft.name" name="name" required maxlength="255" :readonly="sourceCrm" :disabled="saving" :aria-invalid="Boolean(fields.name)" :aria-describedby="fields.name ? 'as-project-name-error' : sourceCrm ? 'as-project-edit-crm-note' : undefined"><small v-if="fields.name" id="as-project-name-error">{{ fields.name }}</small></label>
        <label class="as-field"><span>客户名称</span><input v-model="draft.customer" name="customer" maxlength="255" :readonly="sourceCrm" :disabled="saving" :aria-invalid="Boolean(fields.customer)" :aria-describedby="fields.customer ? 'as-project-customer-error' : undefined"><small v-if="fields.customer" id="as-project-customer-error">{{ fields.customer }}</small></label>
        <label class="as-field"><span>项目性质</span><input v-model="draft.nature" name="nature" :readonly="sourceCrm" :disabled="saving"></label>
        <label class="as-field"><span>CRM 阶段</span><input :value="project.crmStage || ''" readonly aria-describedby="as-project-edit-node-note"></label>
        <label class="as-field"><span>当前节点</span><input :value="currentNode ? `${currentNode.sequence}. ${currentNode.name}` : ''" readonly aria-describedby="as-project-edit-node-note"></label>
        <label class="as-field"><span>项目金额（万元）</span><input v-model="draft.amount" type="number" step="0.000001" min="0" :readonly="sourceCrm" :disabled="saving" :aria-invalid="Boolean(fields.amount)" :aria-describedby="fields.amount ? 'as-project-amount-error' : undefined"><small v-if="fields.amount" id="as-project-amount-error">{{ fields.amount }}</small></label>
        <label class="as-field"><span>设计费（万元）</span><input v-model="draft.designFee" type="number" step="0.000001" min="0" :disabled="saving" :aria-invalid="Boolean(fields.designFee)" :aria-describedby="fields.designFee ? 'as-project-design-fee-error' : undefined"><small v-if="fields.designFee" id="as-project-design-fee-error">{{ fields.designFee }}</small></label>
        <label class="as-field"><span>项目毛利（万元）</span><input v-model="draft.grossProfit" type="number" step="0.000001" :disabled="saving" :aria-invalid="Boolean(fields.grossProfit)" :aria-describedby="fields.grossProfit ? 'as-project-profit-error' : undefined"><small v-if="fields.grossProfit" id="as-project-profit-error">{{ fields.grossProfit }}</small></label>
        <label class="as-field"><span>启动时间</span><input v-model="draft.actualStartDate" type="date" :disabled="saving"></label>
        <div v-for="field in personFields" :key="field.key" class="as-field"><label :for="`as-project-edit-${field.key}`">{{ field.label }}</label><PlatformSearchSelect v-model="draft[field.key]" :input-id="`as-project-edit-${field.key}`" :aria-label="field.label" :fetch-options="employeeOptions" :fetch-key="String(employees.length)" :selected-label="selectedName(draft[field.key])" :disabled="saving || field.disabled || directoryLoading || Boolean(directoryError)" :loading="directoryLoading" :invalid="Boolean(fields[field.key])" :aria-describedby="fields[field.key] ? `as-project-edit-${field.key}-error` : undefined" :menu-z-index="3250" placeholder="" size="form" /><small v-if="fields[field.key]" :id="`as-project-edit-${field.key}-error`">{{ fields[field.key] }}</small></div>
        <label class="as-field as-field--wide"><span>项目概况</span><textarea v-model="draft.description" rows="3" maxlength="5000" :readonly="sourceCrm" :disabled="saving"></textarea></label>
      </div>
      <p id="as-project-edit-node-note" class="as-project-edit-note">CRM 阶段由 CRM 维护，当前节点随项目流程推进更新。<template v-if="!leadEditable">设计、方案负责人由前期立项节点维护。</template></p>
      <p v-if="directoryError" class="as-project-view-error" role="alert">{{ directoryError }} <button type="button" class="as-task-text-button" @click="loadDirectory">重新读取人员</button></p>
    </form>
    <template #footer><button type="button" class="as-button as-button--secondary" :disabled="saving" @click="requestClose">取消</button><button type="submit" form="as-project-edit-form" class="as-button as-button--primary" :disabled="saving">{{ saving ? '保存中…' : '保存项目' }}</button></template>
  </ModalShell>
  <UnsavedChangesDialog :open="discardOpen" :layer="3300" @cancel="discardOpen=false" @confirm="discard" />
</template>
