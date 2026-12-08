<script setup>
import ProcurementFilterControl from '../components/procurement/ProcurementFilterControl.vue';
import { serverFieldErrors } from '../domain/form-validation.js';
import { createValidationGate } from '../validation/validation-gate.js';
import ProcurementDisabledHint from '../components/procurement/ProcurementDisabledHint.vue';

import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Building2, Edit3, Plus, Power, RefreshCw, Save, X } from "@lucide/vue";
import PlatformDetailDrawer from '../components/common/ValidatedDetailDrawer.vue';
import { PlatformSearchSelect } from "@platform-ui";
import { createLedgerGateway } from "../data/ledger-gateway.js";
import { useProcurementToast } from "../composables/useProcurementToast.js";
import UnsavedChangesDialog from "../components/UnsavedChangesDialog.vue";
import "../styles/ledger-maintenance.css";

const validation = createValidationGate();
const props = defineProps({
  embedded: Boolean,
  canManageApp: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
  requestLeave: { type: Function, default: null },
});
const emit = defineEmits(["dirty-change", "busy-change", "ledgers-updated"]);
const gateway = createLedgerGateway();
const feedback = useProcurementToast();
const ledgers = ref([]);
const loading = ref(true);
const error = ref("");
const saving = ref(false);
const drawerOpen = ref(false);
const dirty = ref(false);
const baseline = ref("");
const editingVersion = ref(null);
const pendingClose = ref(false);
const statusConfirmRow = ref(null);
const draft = ref(emptyDraft());
const selectedSubjectLabel = ref("");
const subjectOptions = ref([]);
const editingId = ref("");
const fieldErrors = ref({});
const formError = ref("");
const search = ref("");
const statusFilter = ref("all");
let subjectSearchGeneration = 0;
let pendingCloseAction = null;

const sortedLedgers = computed(() => [...ledgers.value].sort((a, b) => {
  if (Boolean(a.enabled) !== Boolean(b.enabled)) return a.enabled ? -1 : 1;
  return String(a.name || a.code).localeCompare(String(b.name || b.code), "zh-CN");
}));
const filteredLedgers = computed(() => sortedLedgers.value.filter(row => {
  if (statusFilter.value === "enabled" && !row.enabled) return false;
  if (statusFilter.value === "disabled" && row.enabled) return false;
  const term = search.value.trim().toLocaleLowerCase();
  return !term || [row.code, row.name, row.subjectName, row.subjectId].some(value => String(value || "").toLocaleLowerCase().includes(term));
}));
const isEditing = computed(() => Boolean(editingId.value));
const drawerTitle = computed(() => isEditing.value ? "编辑账套" : "新增账套");
const drawerLedger = computed(() => isEditing.value ? ledgers.value.find(row => row.id === editingId.value) : null);

function emptyDraft() {
  return { code: "", subjectId: "", enabled: true };
}

function setDirty(value) {
  dirty.value = Boolean(value) && JSON.stringify(draft.value) !== baseline.value;
  emit("dirty-change", dirty.value);
}

function setBusy(value) {
  saving.value = Boolean(value);
  emit("busy-change", saving.value);
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    ledgers.value = await gateway.list();
  } catch (reason) {
    error.value = reason?.message || "账套列表加载失败。";
  } finally {
    loading.value = false;
  }
}

function runLeave(action) {
  if (typeof props.requestLeave === "function") return props.requestLeave(action);
  if (!dirty.value) return action();
  pendingCloseAction = action;
  pendingClose.value = true;
  return true;
}

function openCreate() {
  runLeave(() => {
    subjectSearchGeneration += 1;
    editingId.value = "";
    draft.value = emptyDraft();
    selectedSubjectLabel.value = "";
    subjectOptions.value = [];
    formError.value = "";
    fieldErrors.value = {};
    drawerOpen.value = true;
    editingVersion.value = null;
    baseline.value = JSON.stringify(draft.value);
    setDirty(false);
  });
}

function openEdit(row) {
  runLeave(() => {
    subjectSearchGeneration += 1;
    editingId.value = row.id;
    draft.value = { code: row.code || "", subjectId: row.subjectId || "", enabled: row.enabled !== false };
    selectedSubjectLabel.value = row.subjectName || row.subjectSnapshot?.name || row.name || row.subjectId || "";
    subjectOptions.value = [];
    formError.value = "";
    fieldErrors.value = {};
    drawerOpen.value = true;
    editingVersion.value = Number(row.version || 1);
    baseline.value = JSON.stringify(draft.value);
    setDirty(false);
  });
}

function closeDrawer() {
  if (saving.value) return;
  if (dirty.value) {
    runLeave(() => {
      drawerOpen.value = false;
      editingId.value = "";
      editingVersion.value = null;
      setDirty(false);
    });
    return;
  }
  drawerOpen.value = false;
  editingId.value = "";
  editingVersion.value = null;
}

function updateField(key, value) {
  draft.value[key] = value;
  formError.value = "";
  setDirty(true);
}

function updateSubject(value) {
  selectedSubjectLabel.value = subjectOptions.value.find(row => row.value === value)?.label || "";
  updateField("subjectId", value);
}

function validate() {
  if (!String(draft.value.code || "").trim()) return "请填写账套编号。";
  if (!String(draft.value.subjectId || "").trim()) return "请填写 Auth 公司主体 ID。";
  return "";
}

async function searchSubjects({ q, page = 1, pageSize = 20 }) {
  const request = ++subjectSearchGeneration;
  const response = await gateway.subjects(q);
  if (request !== subjectSearchGeneration) return { items: [], pagination: { page, total: 0 } };
  if (!Array.isArray(response?.items)) throw new Error("公司主体目录返回格式不正确，请重试。");
  const items = (response?.items || []).map(row => ({
    ...row,
    searchText: [q, row.value, row.pinyin, row.pinyinInitials].filter(Boolean).join(" "),
  }));
  subjectOptions.value = items;
  return { items: items.slice(0, pageSize), pagination: { page, total: items.length } };
}

function discard() {
  if (saving.value) return;
  subjectSearchGeneration += 1;
  if (drawerOpen.value) {
    drawerOpen.value = false;
    editingId.value = "";
    editingVersion.value = null;
  }
  if (baseline.value) draft.value = JSON.parse(baseline.value);
  setDirty(false);
}

async function save() {
  if (!validation.validate()) return;
  if (saving.value) return;
  formError.value = validate();
  if (formError.value) return;
  setBusy(true);
  try {
    let result;
    if (isEditing.value) {
      result = await gateway.update(editingId.value, {
        expectedVersion: editingVersion.value,
        code: draft.value.code.trim(),
        subjectId: draft.value.subjectId.trim(),
        enabled: Boolean(draft.value.enabled),
      });
    } else {
      result = await gateway.create({
        code: draft.value.code.trim(),
        subjectId: draft.value.subjectId.trim(),
        enabled: Boolean(draft.value.enabled),
      });
    }
    if (!result?.item) throw new Error("账套保存接口返回格式不正确。");
    feedback.success(isEditing.value ? "账套已更新。" : "账套已创建。");
    drawerOpen.value = false;
    editingId.value = "";
    editingVersion.value = null;
    baseline.value = JSON.stringify(emptyDraft());
    setDirty(false);
    await load();
    emit("ledgers-updated");
  } catch (reason) {
    fieldErrors.value = serverFieldErrors(reason);
    formError.value = reason?.message || "账套保存失败，请重试。";
    feedback.error(formError.value);
  } finally {
    setBusy(false);
  }
}

async function toggle(row) {
  if (saving.value) return;
  const action = row.enabled ? "停用" : "启用";
  statusConfirmRow.value = { row, action };
}

function cancelStatusConfirm() {
  statusConfirmRow.value = null;
}

async function confirmToggle() {
  const target = statusConfirmRow.value;
  statusConfirmRow.value = null;
  if (!target) return;
  const { row, action } = target;
  setBusy(true);
  try {
    const result = await gateway.update(row.id, { expectedVersion: Number(row.version || 1), enabled: !row.enabled });
    if (!result?.item) throw new Error("账套状态接口返回格式不正确。");
    feedback.success(`账套已${action}。`);
    await load();
    emit("ledgers-updated");
  } catch (reason) {
    feedback.error(reason?.message || `账套${action}失败。`);
  } finally {
    setBusy(false);
  }
}

function cancelPendingClose() { pendingClose.value = false; pendingCloseAction = null; }
function confirmPendingClose() {
  const action = pendingCloseAction;
  pendingCloseAction = null;
  pendingClose.value = false;
  discard();
  action?.();
}


onMounted(() => { load(); });
onBeforeUnmount(() => { subjectSearchGeneration += 1; emit("dirty-change", false); });
defineExpose({ discard });
</script>

<template>
  <section class="ledger-maintenance-workspace" :class="{ 'ledger-maintenance-embedded': embedded }">
    <header class="ledger-maintenance-header">
      <div>
        <p v-if="!embedded" class="procurement-page-kicker">设置 / 基础资料</p>
        <h1 class="procurement-settings-current-title">账套维护</h1>
        <p>{{ embedded ? '维护账套主数据及启用状态。' : '维护账套主数据及启用状态。采购业务配置请进入“采购设置”。' }}</p>
      </div>
      <div class="ledger-maintenance-actions">
        <ProcurementDisabledHint :disabled="loading || saving" :reason="(loading) ? ('正在加载数据，请稍候再试。') : (saving) ? ('正在保存，请稍候再操作。') : ''"><button type="button" class="procurement-button procurement-button-secondary" :disabled="loading || saving" @click="load"><RefreshCw :size="16" />刷新</button></ProcurementDisabledHint>
        <ProcurementDisabledHint v-if="canManageApp" :disabled="saving" reason="正在保存，请稍候再操作。"><button type="button" class="procurement-button procurement-button-primary" :disabled="saving" @click="openCreate"><Plus :size="16" />新增账套</button></ProcurementDisabledHint>
      </div>
    </header>

    <section v-if="!canManageApp" class="procurement-panel ledger-maintenance-denied" role="alert">
      <Building2 :size="20" />
      <div><strong>暂无账套主数据维护权限</strong><p>账套维护仅对系统管理员或应用管理员开放。</p></div>
    </section>
    <section v-else class="procurement-panel ledger-maintenance-panel" :aria-busy="loading || saving">
      <div  class="ledger-maintenance-filters"><label class="ledger-maintenance-search"><ProcurementFilterControl inline v-validation-field="{ key: 'search', value: search }" v-model="search" type="search" placeholder="搜索编号、名称或公司主体" aria-label="搜索账套"/></label><div class="ledger-maintenance-status-filter" role="group" aria-label="账套状态筛选"><button v-for="[value,label] in [['all','全部'],['enabled','启用'],['disabled','停用']]" :key="value" type="button" :aria-pressed="statusFilter === value" @click="statusFilter=value">{{ label }}</button></div><span class="ledger-maintenance-count">{{ filteredLedgers.length }} 条</span></div>
      <div v-if="loading" class="ledger-maintenance-state">正在加载账套…</div>
      <div v-else-if="error" class="ledger-maintenance-state ledger-maintenance-error" role="alert"><span>{{ error }}</span><button type="button" class="procurement-button procurement-button-secondary" @click="load">重新加载</button></div>
      <div v-else-if="!ledgers.length" class="ledger-maintenance-state">暂无账套，请新增账套主数据。</div>
      <div v-else-if="!filteredLedgers.length" class="ledger-maintenance-state">没有符合条件的账套。</div>
      <div v-else class="ledger-maintenance-table-wrap">
        <table class="ledger-maintenance-table">
          <thead><tr><th>账套名称</th><th>账套编号</th><th>{{ ('绑定公司主体') }}</th><th>状态</th><th >更新时间</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="row in filteredLedgers" :key="row.id">
              <td><strong>{{ row.name }}</strong></td>
              <td class="ledger-code">{{ row.code }}</td>
              <td ><strong>{{ row.subjectName || row.subjectSnapshot?.name || row.subjectId }}</strong><small>{{ row.subjectId }}</small></td>
              <td><span class="ledger-status" :class="row.enabled ? 'is-enabled' : 'is-disabled'">{{ row.enabled ? '启用' : '停用' }}</span></td>
              <td >{{ row.updatedAt || '—' }}</td>
              <td class="ledger-maintenance-row-actions"><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><button type="button" class="procurement-button procurement-button-secondary" :disabled="saving" @click="openEdit(row)"><Edit3 :size="14" />编辑</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><button type="button" class="procurement-button" :class="row.enabled ? 'procurement-button-danger' : 'procurement-button-secondary'" :disabled="saving" @click="toggle(row)"><Power :size="14" />{{ row.enabled ? '停用' : '启用' }}</button></ProcurementDisabledHint></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <PlatformDetailDrawer :validation="{ gate: validation, errors: fieldErrors, identity: drawerOpen + editingId }" :open="drawerOpen" :suspended="suspended || saving || pendingClose || Boolean(statusConfirmRow)" labelled-by="ledger-maintenance-drawer-title" @close="closeDrawer">
      <div class="ledger-drawer-header"><div class="ledger-drawer-title"><div class="ledger-drawer-icon"><Building2 :size="18" /></div><div><h2 id="ledger-maintenance-drawer-title">{{ drawerTitle }}</h2><span>{{ isEditing ? drawerLedger?.name || drawerLedger?.code : '账套主数据' }}</span></div></div><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><button type="button" class="ledger-drawer-close" aria-label="关闭账套编辑" :disabled="saving" @click="closeDrawer"><X :size="19" /></button></ProcurementDisabledHint></div>
      <div class="ledger-drawer-body">
        <section class="ledger-drawer-section"><h3>账套信息</h3><label>账套编号<span class="required">*</span><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><input v-validation-field="{ key: 'code', value: draft.code, required: true, label: '账套编号' }" :value="draft.code" maxlength="64" :disabled="saving" :aria-invalid="Boolean(formError && !draft.code)" @input="updateField('code', $event.target.value)" /></ProcurementDisabledHint></label><label >绑定公司主体<span class="required">*</span><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><PlatformSearchSelect v-validation-field="{ key: 'subjectId', value: draft.subjectId, required: true, label: '公司主体' }" :model-value="draft.subjectId" :fetch-options="searchSubjects" :fetch-key="`ledger-subject-${editingId || 'new'}`" :selected-label="selectedSubjectLabel || draft.subjectId" :disabled="saving" :invalid="Boolean(formError && !draft.subjectId)" :menu-z-index="90" aria-label="绑定公司主体" placeholder="搜索公司名称、主体 ID 或拼音" search-placeholder="输入名称、ID、全拼或拼音首字母" empty-text="没有匹配的公司主体" @change="updateSubject"/></ProcurementDisabledHint></label><p class="ledger-drawer-help">保存时由 Auth 校验公司主体，并自动回填账套名称。若保持原主体，可直接修改其他字段。</p><label class="ledger-enabled-field"><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><input type="checkbox" :checked="draft.enabled" :disabled="saving" @change="updateField('enabled', $event.target.checked)" /></ProcurementDisabledHint>启用账套</label></section>
        <p v-if="formError" class="ledger-drawer-error" role="alert">{{ formError }}</p>
      </div>
      <div class="ledger-drawer-footer"><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><button type="button" class="procurement-button procurement-button-secondary" :disabled="saving" @click="closeDrawer">取消</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="saving" reason="正在保存，请稍候再操作。"><button data-validation-submit type="button" class="procurement-button procurement-button-primary" :disabled="saving" @click="save"><Save :size="16" />{{ saving ? '保存中…' : '保存账套' }}</button></ProcurementDisabledHint></div>
    </PlatformDetailDrawer>
    <UnsavedChangesDialog :open="pendingClose" message="当前账套修改尚未保存，离开后本次修改不会保留。" @cancel="cancelPendingClose" @confirm="confirmPendingClose" />
    <UnsavedChangesDialog :open="Boolean(statusConfirmRow)" :title="`确认${statusConfirmRow?.action || ''}账套？`" :message="statusConfirmRow ? `账套“${statusConfirmRow.row.name || statusConfirmRow.row.code}”${statusConfirmRow.action}后，${statusConfirmRow.action === '停用' ? '将不能作为新的业务账套选择，但历史单据仍会保留。' : '可以重新作为业务账套选择。'}` : ''" cancel-text="取消" :confirm-text="`确认${statusConfirmRow?.action || ''}`" @cancel="cancelStatusConfirm" @confirm="confirmToggle" />
  </section>
</template>
