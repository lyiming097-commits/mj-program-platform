<script setup>
import { onMounted, onBeforeUnmount } from 'vue';
import { computed, nextTick, reactive, ref, watch } from "vue";
import { Archive, CheckCircle2, ChevronLeft, ChevronRight, FileClock, FileText, FolderOpen, LoaderCircle, Pencil, Plus, RotateCcw, Save, Search, Trash2, Upload, X } from "@lucide/vue";
import { PlatformDetailDrawer, PlatformSearchSelect } from "@platform-ui";
import { apiDelete, apiFetchRaw, apiGet, apiPatch, apiPost, apiUpload } from "@/api";
import { ACTION_LABELS, API, ARCHITECTURE_ACCEPT, FILE_ACCEPT, STATUSES, attachmentValidationMessage, fieldsOf, formatSize, formatTime } from "@/prototypes";
import PrototypeFileLinks from "./PrototypeFileLinks.vue";

import PrototypeUploadDialog from "./PrototypeUploadDialog.vue";
import PrototypePreviewDialog from "./PrototypePreviewDialog.vue";
import PrototypeVersionEditDialog from "./PrototypeVersionEditDialog.vue";
import ExampleAttachmentField from "./examples/ExampleAttachmentField.vue";
import UnsavedChangesDialog from "./UnsavedChangesDialog.vue";
import ProductFilterSelect from "@/ui/FilterSelect.vue";
import { createEmployeeDirectory } from "@/composables/useEmployeeDirectory";

const props = defineProps({ session: { type: Object, default: () => ({}) }, recycleMode: Boolean, suspended: Boolean });
const emit = defineEmits(["dirty-change", "busy-change"]);



const canView = computed(() => Boolean(props.session.canViewApp));
const canEdit = computed(() => Boolean(props.session.canManageApp));
const canManage = computed(() => Boolean(props.session.canManageApp));
const initialParams = new URLSearchParams(window.location.search);
const filters = reactive({ q: initialParams.get("q") || "", status: initialParams.get("status") || "", sort: initialParams.get("sort") || "updated_desc", page: Math.max(1, Number(initialParams.get("page")) || 1) });
const items = ref([]), total = ref(0), totalPages = ref(1), loading = ref(false), listError = ref("");
const selected = ref(null), detailLoading = ref(false), detailFailed = ref(false), tab = ref(initialParams.get("tab") || "details");
const draft = reactive(fieldsOf()), editing = ref(false), creating = ref(false), snapshot = ref("");
const uploading = ref(false), prototypeFiles = ref([]), otherFiles = ref([]), architectureFiles = ref([]), changeNotes = ref("");
const versionEditInDialog = ref(false), versionEditDirty = ref(false), versionEditReturnFocus = ref(null);
const uploadInDialog = ref(false);
const uploadReturnFocus = ref(null);
const uploadDialogOpen = computed(() => uploading.value && uploadInDialog.value);
const previewFile = ref(null), previewReturnFocus = ref(null);
const editingVersion = ref(null), versionNotes = ref("");
const versionEditDialogOpen = computed(() => Boolean(editingVersion.value) && versionEditInDialog.value);
const saving = ref(false), operationError = ref(""), conflict = ref(false), downloadingId = ref(0), notice = ref("");
const noticeKey = ref(0);
const nameInput = ref(null), notesInput = ref(null), ownerInput = ref(null), fieldErrors = reactive({ name: "", status: "", ownerUserId: "", files: "", changeNotes: "", versionNotes: "" });
const ownerDirectory = createEmployeeDirectory();
const { employeeLoading, employeeError } = ownerDirectory;
const draftOwnerName = ref("");
const ownerOptions = computed(() => ownerDirectory.employeeOptionsFor(draft.ownerUserId, draftOwnerName.value).map((option) => {
  const employee = ownerDirectory.employeeById(option.value);
  const departments = employee?.departments || [];
  return {
    ...option,
    label: employee ? [employee.name, employee.userId, employee.departmentText].filter(Boolean).join(" · ") : `${option.label}（历史负责人）`,
    selectedLabel: employee?.name || option.label,
    disabled: !employee,
    searchFields: {
      names: [employee?.name || option.label, ...departments.map((entry) => entry.name || entry.deptName)],
      ids: [option.value, ...departments.map((entry) => entry.deptId || entry.id)],
      pinyin: [employee?.pinyin, ...departments.map((entry) => entry.pinyin)],
      pinyinInitials: [employee?.pinyinInitials, ...departments.map((entry) => entry.pinyinInitials)],
    },
  };
}));
function loadOwners() { return ownerDirectory.loadEmployees({ force: true }).catch(() => {}); }
function chooseOwner(userId) {
  draftOwnerName.value = ownerDirectory.employeeSelection(userId).name;
  fieldErrors.ownerUserId = "";
}
const discardOpen = ref(false), destructive = ref(null);
let discardAction = null, listSequence = 0, detailSequence = 0, disposed = false, noticeTimer;
const pageSize = 20;
const noticeDurationMs = 3000;
const sortOptions = [{ value: "updated_desc", label: "最近更新优先" }, { value: "updated_asc", label: "最早更新优先" }, { value: "name_asc", label: "按项目名称排序" }];
const dirty = computed(() => (editing.value && JSON.stringify(draft) !== snapshot.value)
  || (uploading.value && (changeNotes.value !== "" || prototypeFiles.value.length > 0 || otherFiles.value.length > 0 || architectureFiles.value.length > 0))
  || versionEditDirty.value
  || (editingVersion.value && !versionEditInDialog.value && versionNotes.value !== (editingVersion.value.changeNotes || "")));
const suspended = computed(() => props.suspended || discardOpen.value || Boolean(destructive.value));
const activeVersions = computed(() => (selected.value?.versions || []).filter((v) => !v.deletedAt));
const deletedVersions = computed(() => (selected.value?.versions || []).filter((v) => v.deletedAt));
const selectedDeleted = computed(() => Boolean(selected.value?.deletedAt));
const statusLabel = (value) => STATUSES.find((s) => s.value === value)?.label || value;

function syncUrl() {
  const url = new URL(window.location.href);
  for (const key of ["q", "status", "sort", "page", "record", "tab"]) url.searchParams.delete(key);
  if (filters.q.trim()) url.searchParams.set("q", filters.q.trim());
  if (filters.status) url.searchParams.set("status", filters.status);
  if (filters.sort !== "updated_desc") url.searchParams.set("sort", filters.sort);
  if (filters.page > 1) url.searchParams.set("page", filters.page);
  if (selected.value?.id) {
    url.searchParams.set("record", selected.value.id);
    if (tab.value !== "details") url.searchParams.set("tab", tab.value);
  }
  window.history.replaceState(window.history.state, "", url);
}
function showNotice(message) {
  window.clearTimeout(noticeTimer);
  notice.value = message;
  noticeKey.value += 1;
  noticeTimer = window.setTimeout(closeNotice, noticeDurationMs);
}
function closeNotice() {
  window.clearTimeout(noticeTimer);
  notice.value = "";
}
async function loadList() {
  if (!canView.value || (props.recycleMode && !canManage.value)) return;
  const sequence = ++listSequence;
  loading.value = true; listError.value = "";
  try {
    const data = await apiGet(`${API}/requirements`, { ...filters, pageSize, deleted: props.recycleMode ? "1" : "" });
    if (disposed || sequence !== listSequence) return;
    items.value = data.items || []; total.value = data.total || 0; totalPages.value = data.totalPages || 1;
    filters.page = data.page || 1; syncUrl();
  } catch (error) {
    if (!disposed && sequence === listSequence) listError.value = error.message || "原型加载失败";
  } finally {
    if (!disposed && sequence === listSequence) loading.value = false;
  }
}
function applyFilters() { filters.page = 1; filters.sort ||= "updated_desc"; syncUrl(); loadList(); }
function resetFilters() { Object.assign(filters, { q: "", status: "", sort: "updated_desc", page: 1 }); syncUrl(); loadList(); }
function changePage(page) { filters.page = page; syncUrl(); loadList(); }
function clearDraft() {
  ownerDirectory.resetEmployees();
  draftOwnerName.value = "";
  editing.value = false; creating.value = false; uploading.value = false;
  prototypeFiles.value = []; otherFiles.value = []; architectureFiles.value = []; changeNotes.value = ""; editingVersion.value = null; versionNotes.value = "";
  versionEditInDialog.value = false; versionEditDirty.value = false;
  fieldErrors.name = ""; fieldErrors.status = ""; fieldErrors.ownerUserId = ""; fieldErrors.files = ""; fieldErrors.changeNotes = ""; fieldErrors.versionNotes = ""; conflict.value = false;
}
function requestAction(action) {
  if (saving.value || props.suspended || discardOpen.value || destructive.value) return;
  if (dirty.value) { discardAction = action; discardOpen.value = true; }
  else action();
}
function discardAndContinue() {
  const action = discardAction; discardAction = null; discardOpen.value = false; clearDraft(); operationError.value = ""; action?.();
}
function closeDetail() { requestAction(() => { ++detailSequence; selected.value = null; clearDraft(); operationError.value = ""; syncUrl(); }); }
function startCreate() {
  requestAction(() => {
    clearDraft(); operationError.value = ""; selected.value = { id: null, status: "prototype" }; tab.value = "details";
    Object.assign(draft, fieldsOf()); snapshot.value = JSON.stringify(draft); creating.value = true; editing.value = true;

    loadOwners();
    nextTick(() => nameInput.value?.focus());
  });
}
async function fetchDetail(id) {
  const sequence = ++detailSequence; detailLoading.value = true; detailFailed.value = false; operationError.value = "";
  try {
    const data = await apiGet(`${API}/requirements/${id}`);
    if (disposed || sequence !== detailSequence) return;
    selected.value = data.item; syncUrl();
  } catch (error) {
    if (!disposed && sequence === detailSequence) { detailFailed.value = true; operationError.value = error.message || "详情加载失败"; }
  } finally { if (!disposed && sequence === detailSequence) detailLoading.value = false; }
}
function openDetail(row, targetTab = "details") {
  requestAction(() => { clearDraft(); selected.value = row; tab.value = targetTab; syncUrl(); fetchDetail(row.id); });
}
function startEdit() {
  requestAction(() => {
    clearDraft(); tab.value = "details";
    Object.assign(draft, fieldsOf(selected.value)); snapshot.value = JSON.stringify(draft); editing.value = true; operationError.value = ""; syncUrl();

    draftOwnerName.value = selected.value.owner || "";
    loadOwners();
    nextTick(() => nameInput.value?.focus());
  });
}
function switchTab(value) { requestAction(() => { clearDraft(); tab.value = value; operationError.value = ""; syncUrl(); }); }
async function performSave(work, message) {
  if (saving.value || conflict.value) return;
  saving.value = true; operationError.value = "";
  try {
    const data = await work();
    if (disposed) return;
    selected.value = data.item;
    await loadList();
    if (disposed) return;
    saving.value = false;
    clearDraft(); syncUrl(); showNotice(message);
  } catch (error) {
    if (!disposed) {
      operationError.value = error.message || "保存失败，请重试"; conflict.value = error.status === 409;
      if (editing.value && /负责人/.test(error.message || "")) {
        fieldErrors.ownerUserId = operationError.value;
        nextTick(() => ownerInput.value?.focus());
      }
    }
  } finally { if (!disposed) saving.value = false; }
}
function saveRequirement() {
  fieldErrors.name = draft.name.trim() ? "" : "请输入项目名称";
  if (fieldErrors.name) { nameInput.value?.focus(); return; }
  fieldErrors.status = STATUSES.some((value) => value.value === draft.status) ? "" : "请选择状态";
  if (fieldErrors.status) return;
  fieldErrors.ownerUserId = draft.ownerUserId ? "" : "请选择负责人";
  if (fieldErrors.ownerUserId) { ownerInput.value?.focus(); return; }
  const payload = fieldsOf(draft);

  return performSave(() => creating.value ? apiPost(`${API}/requirements`, payload)
    : apiPatch(`${API}/requirements/${selected.value.id}`, { ...payload, revision: selected.value.revision }), creating.value ? "原型已创建，可以上传首个原型版本" : "原型已保存");
}
function startUpload() {
  const trigger = document.activeElement;
  requestAction(() => {
  clearDraft();
  uploadReturnFocus.value = trigger;
  uploadInDialog.value = true;
  if (tab.value === "activity" || !uploadInDialog.value) tab.value = "versions";
  uploading.value = true; operationError.value = ""; syncUrl();
  if (!uploadInDialog.value) nextTick(() => notesInput.value?.focus());
}); }
function closeUpload() { requestAction(() => { clearDraft(); operationError.value = ""; }); }
function addFiles(event, category) {
  const files = [...event.target.files]; event.target.value = "";
  const existing = category === "prototype" ? prototypeFiles.value : otherFiles.value;
  setFiles([...existing, ...files], category);
}
function setFiles(files, category) {
  if (saving.value || suspended.value) return;
  const groups = { prototype: prototypeFiles, other: otherFiles, architecture: architectureFiles };
  const existing = Object.entries(groups).filter(([key]) => key !== category).flatMap(([, group]) => group.value);
  fieldErrors.files = attachmentValidationMessage(files, { imagesOnly: category === "architecture", existing });
  if (fieldErrors.files) return;
  const target = groups[category];
  target.value = files;
}
function saveVersion() {
  fieldErrors.files = prototypeFiles.value.length ? "" : "请至少选择一个原型附件";
  fieldErrors.changeNotes = changeNotes.value.trim() ? "" : "请填写版本更新日志";
  if (fieldErrors.changeNotes) { notesInput.value?.focus(); return; }
  if (fieldErrors.files) { (document.getElementById("prototype-files-prototype-choose") || document.getElementById("prototype-files-prototype"))?.focus(); return; }
  const form = new FormData(); form.append("revision", selected.value.revision); form.append("changeNotes", changeNotes.value.trim());
  prototypeFiles.value.forEach((f) => form.append("prototypeFiles", f)); otherFiles.value.forEach((f) => form.append("otherFiles", f));
  architectureFiles.value.forEach((f) => form.append("architectureFiles", f));
  return performSave(() => apiUpload(`${API}/requirements/${selected.value.id}/versions`, form, { timeoutMs: 180000 }), "新版本已保存，历史附件继续保留");
}
function closeVersionEditor() { requestAction(() => { clearDraft(); operationError.value = ""; }); }
function saveVersionChanges({ changeNotes, removeAttachmentIds, prototypeFiles, otherFiles, architectureFiles }) {
  if (!canEdit.value || suspended.value || !editingVersion.value) return;
  const form = new FormData(); form.append("revision", selected.value.revision);
  form.append("changeNotes", changeNotes);
  form.append("removeAttachmentIds", JSON.stringify(removeAttachmentIds));
  for (const [field, files] of Object.entries({ prototypeFiles, otherFiles, architectureFiles })) files.forEach((file) => form.append(field, file));
  return performSave(() => apiUpload(`${API}/requirements/${selected.value.id}/versions/${editingVersion.value.id}/update`, form, { timeoutMs: 180000 }), "版本已保存");
}
function confirmAttachmentRemoval({ file, confirm }) {
  destructive.value = { title: "删除附件", message: `确认删除「${file.name}」？保存版本后生效，旧文件不可恢复，操作记录保留。`, onConfirm: confirm };
}
function focusVersionNotes() { nextTick(() => [...document.querySelectorAll("[data-version-notes]")].find((input) => input.getClientRects().length)?.focus()); }
function editVersion(version) {
  if (!canEdit.value || selectedDeleted.value || version.deletedAt) return;
  const trigger = document.activeElement;
  requestAction(() => {
    clearDraft(); editingVersion.value = version; versionNotes.value = version.changeNotes || "";
    versionEditInDialog.value = true;
    versionEditReturnFocus.value = trigger; fieldErrors.versionNotes = ""; operationError.value = "";
    if (!versionEditInDialog.value) focusVersionNotes();
  });
}
function saveVersionNotes() {
  fieldErrors.versionNotes = versionNotes.value.trim() ? "" : "请填写版本更新日志";
  if (fieldErrors.versionNotes) { focusVersionNotes(); return; }
  return performSave(() => apiPatch(`${API}/requirements/${selected.value.id}/versions/${editingVersion.value.id}`, {
    revision: selected.value.revision, changeNotes: versionNotes.value.trim(),
  }), "版本更新日志已保存");
}
function confirmDelete(version = null) {
  destructive.value = {
    title: version ? `删除 ${version.label}` : "删除原型",
    message: version ? "删除后此版本不再提供下载，文件仍保留，可由管理员恢复。其他版本不受影响。" : `将“${selected.value.name}”移入回收站，所有版本暂时停止下载，恢复后可继续使用。`,
    version,
  };
}
async function deleteConfirmed() {
  if (destructive.value?.onConfirm) { const confirm = destructive.value.onConfirm; destructive.value = null; confirm(); return; }
  const version = destructive.value?.version; destructive.value = null;
  const path = `${API}/requirements/${selected.value.id}${version ? `/versions/${version.id}` : ""}`;
  await performSave(() => apiDelete(path, { body: { revision: selected.value.revision } }), version ? "版本已删除，可在详情中恢复" : "原型已移入回收站");
  if (!version && selected.value?.deletedAt && !operationError.value) { selected.value = null; syncUrl(); }
}
function restore(version = null) {
  return performSave(() => apiPost(`${API}/requirements/${selected.value.id}${version ? `/versions/${version.id}` : ""}/restore`, {
    revision: selected.value.revision,
  }), version ? "版本已恢复" : "原型已恢复");
}
function reloadForConflict() {
  requestAction(() => { const id = selected.value.id; clearDraft(); fetchDetail(id); loadList(); });
}
function preview(file) {
  if (saving.value || suspended.value || selectedDeleted.value || props.recycleMode) return;
  previewReturnFocus.value = document.activeElement;
  previewFile.value = file;
}
async function download(file) {
  if (downloadingId.value) return;
  downloadingId.value = file.id; operationError.value = "";
  try {
    const response = await apiFetchRaw(file.downloadUrl, {}, null, { timeoutMs: 180000 });
    const blob = await response.blob();
    if (disposed) return;
    const url = URL.createObjectURL(blob); const anchor = document.createElement("a");
    anchor.href = url; anchor.download = file.name; document.body.appendChild(anchor); anchor.click(); anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) { if (!disposed) operationError.value = error.message || "下载失败，请重试"; }
  finally { if (!disposed) downloadingId.value = 0; }
}
let drag = null;
function startTableDrag(event) {
  event.currentTarget.dataset.dragged = "false";
  if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest("button,a,input,select,textarea,[contenteditable]")) return;
  drag = { element: event.currentTarget, pointerId: event.pointerId, x: event.clientX, start: event.currentTarget.scrollLeft };
}
function moveTableDrag(event) {
  if (!drag || event.pointerId !== drag.pointerId) return;
  if (Math.abs(event.clientX - drag.x) > 4) { drag.element.dataset.dragged = "true"; event.preventDefault(); drag.element.scrollLeft = drag.start - (event.clientX - drag.x); }
}
function suppressDraggedClick(event) {
  if (event.currentTarget.dataset.dragged !== "true") return;
  event.currentTarget.dataset.dragged = "false";
  if (event.detail === 0) return;
  event.preventDefault(); event.stopPropagation();
}
function handleRowClick(event, row) {
  if (event.target.closest("button,a,input,select,textarea,[contenteditable]")) return;
  openDetail(row);
}
function scrollTable(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault(); event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}
function stopTableDrag() { drag = null; }
watch(dirty, (value) => emit("dirty-change", Boolean(value)), { immediate: true });
watch(saving, (value) => emit("busy-change", value));
watch(() => props.suspended, (value) => {
  if (value) ownerDirectory.resetEmployees();
  else if (editing.value && canEdit.value) loadOwners();
});


defineExpose({ discard: () => { clearDraft(); selected.value = null; discardOpen.value = false; syncUrl(); } });
onMounted(() => {
  loadList();
  const recordId = Number(initialParams.get("record"));
  if (canView.value && recordId > 0 && (!props.recycleMode || canManage.value)) {
    selected.value = { id: recordId }; if (!["details", "versions", "activity"].includes(tab.value)) tab.value = "details"; fetchDetail(recordId);
  }
  window.addEventListener("pointermove", moveTableDrag); window.addEventListener("pointerup", stopTableDrag);
});
onBeforeUnmount(() => {
  ownerDirectory.resetEmployees();
  disposed = true; ++listSequence; ++detailSequence; window.clearTimeout(noticeTimer);
  window.removeEventListener("pointermove", moveTableDrag); window.removeEventListener("pointerup", stopTableDrag);
  emit("dirty-change", false); emit("busy-change", false);
});
</script>

<template>
  <section v-if="!canView || (recycleMode && !canManage)" class="app-workspace-state prototype-empty"><Archive :size="32" /><h1>暂无{{ recycleMode ? '管理' : '查看' }}权限</h1><p>请联系应用管理员分配权限。</p></section>
  <section v-else class="prototype-workspace" aria-label="原型管理工作台">
    <h1 v-if="!recycleMode" class="sr-only prototype-desktop-heading">原型管理</h1>

    <div v-if="operationError && !selected" class="prototype-error" role="alert">{{ operationError }}</div>
    <div class="prototype-list-panel" :inert="selected || previewFile ? true : undefined">
      <form id="prototype-requirement-filters" class="prototype-toolbar" @submit.prevent="applyFilters">
        <header v-if="recycleMode" class="prototype-page-header prototype-list-header prototype-desktop-only"><h1>回收站</h1><p>已删除的原型与附件仍保留，可恢复使用。</p></header>

        <div class="prototype-toolbar-end"><button type="button" class="prototype-text-button prototype-desktop-only" @click="resetFilters">重置</button><PlatformSearchSelect v-model="filters.sort" class="prototype-sort" :options="sortOptions" aria-label="排序方式" :menu-z-index="90" @change="applyFilters" />
          <button type="button" class="prototype-icon-button" aria-label="刷新原型列表" :disabled="loading" @click="loadList"><RotateCcw :size="16" /></button>
          <button v-if="canEdit && !recycleMode" class="prototype-button primary prototype-create-desktop" type="button" data-testid="create-requirement" @click="startCreate"><Plus :size="16" />新建原型</button></div>
      </form>
      <div class="prototype-table-scroll" :class="{ 'has-list-state': listError || loading || !items.length }" role="region" aria-label="原型表格，可横向滚动" :aria-busy="loading" tabindex="0" @pointerdown="startTableDrag" @click.capture="suppressDraggedClick" @keydown="scrollTable">
        <table class="prototype-table prototype-requirement-table" data-testid="requirement-table"><caption class="sr-only">{{ recycleMode ? '已删除的原型' : '原型列表' }}</caption>
          <thead><tr><th scope="col" class="prototype-number">序号</th><th scope="col"><span class="prototype-desktop-only">项目名称</span></th><th scope="col" class="prototype-desktop-only">客户名称</th><th scope="col" class="prototype-desktop-only">负责人</th><th scope="col">备注</th><th scope="col">状态</th><th scope="col"><span class="prototype-desktop-only">版本数</span></th><th scope="col"><span class="prototype-desktop-only">最新版本原型</span></th><th scope="col"><span class="prototype-desktop-only">最新版本备注</span></th><th scope="col" :aria-sort="filters.sort === 'updated_desc' ? 'descending' : filters.sort === 'updated_asc' ? 'ascending' : 'none'">{{ recycleMode ? '删除时间 / 操作人' : '更新时间 / 更新人' }}</th></tr>
            <tr class="prototype-filter-row" aria-label="原型筛选">
              <td></td><td colspan="2"><div class="prototype-table-search"><label class="prototype-search"><Search :size="16" aria-hidden="true" /><input v-model="filters.q" form="prototype-requirement-filters" type="search" aria-label="搜索原型" placeholder="搜索项目、客户、需求说明或备注" maxlength="200" /></label><button type="submit" form="prototype-requirement-filters" class="prototype-button">查询</button></div></td><td></td><td></td>
              <td><PlatformSearchSelect v-model="filters.status" class="prototype-filter" :options="STATUSES" placeholder="全部状态" aria-label="状态筛选" :menu-z-index="90" @change="applyFilters" /></td>
              <td></td><td></td><td></td><td></td>
            </tr>
          </thead>
          <tbody v-if="!listError && !loading"><tr v-for="(row, index) in items" :key="row.id" class="prototype-clickable-row" @click="handleRowClick($event, row)"><td class="prototype-muted">{{ (filters.page - 1) * pageSize + index + 1 }}</td>
            <td><button type="button" class="prototype-record-name" :title="row.name" @click="openDetail(row)">{{ row.name }}</button></td>
            <td class="prototype-desktop-only"><span class="prototype-cell-remarks" :title="row.customer">{{ row.customer || '未填写客户' }}</span></td>
            <td class="prototype-desktop-only"><span class="prototype-cell-owner" :title="row.owner || '未指定'">{{ row.owner || '未指定' }}</span></td>
            <td><span class="prototype-cell-remarks" :title="row.remarks">{{ row.remarks || '—' }}</span></td><td><span class="prototype-status" :class="row.status">{{ row.statusLabel }}</span></td>
            <td><div class="prototype-desktop-only"><button v-if="row.versionCount" type="button" class="prototype-text-button" :aria-label="`查看 ${row.versionCount} 个版本`" @click="openDetail(row, 'versions')">{{ row.versionCount }}</button><span v-else class="prototype-muted">0</span></div></td>
            <td><PrototypeFileLinks :files="row.latestVersion?.prototypeAttachments || []" :max-rows="2" :disabled="recycleMode" :downloading-id="downloadingId" @download="download" @preview="preview" @more="openDetail(row, 'versions')" /></td>
            <td><div class="prototype-desktop-only"><span class="prototype-cell-remarks" :title="row.latestVersion?.changeNotes">{{ row.latestVersion?.changeNotes || '—' }}</span></div></td>
            <td><span class="prototype-time">{{ formatTime(recycleMode ? row.deletedAt : row.updatedAt) }}</span><p class="prototype-cell-caption" :title="recycleMode ? row.deletedByName : row.updatedByName">{{ recycleMode ? row.deletedByName : row.updatedByName }}</p></td>
            </tr></tbody>
        </table>
        <div v-if="listError" class="prototype-error prototype-list-state" role="alert">{{ listError }}<button class="prototype-text-button" type="button" @click="loadList">重试</button></div>
        <div v-else-if="loading" class="prototype-empty prototype-list-state" role="status"><LoaderCircle class="animate-spin" :size="24" /><p>正在加载原型…</p></div>
        <div v-else-if="!items.length" class="prototype-empty prototype-list-state"><FolderOpen :size="34" /><h2>{{ filters.q || filters.status ? '没有符合条件的原型' : recycleMode ? '回收站为空' : '还没有原型' }}</h2>
          <p>{{ filters.q || filters.status ? '调整搜索条件后再试。' : recycleMode ? '删除的原型会出现在这里。' : '先记录客户需求，再上传首个原型版本。' }}</p>
          <button v-if="canEdit && !recycleMode && !filters.q && !filters.status" type="button" class="prototype-button primary" @click="startCreate">新建原型</button></div>
      </div>
      <footer class="prototype-pagination"><span>共 {{ total }} 条原型</span><div><button type="button" class="prototype-icon-button" aria-label="上一页" :disabled="loading || filters.page <= 1" @click="changePage(filters.page - 1)"><ChevronLeft :size="16" /></button><span>第 {{ filters.page }} / {{ totalPages }} 页</span><button type="button" class="prototype-icon-button" aria-label="下一页" :disabled="loading || filters.page >= totalPages" @click="changePage(filters.page + 1)"><ChevronRight :size="16" /></button></div></footer>
    </div>
  </section>

  <PlatformDetailDrawer :open="Boolean(selected)" :suspended="suspended || uploadDialogOpen || versionEditDialogOpen || Boolean(previewFile)" :close-on-backdrop="!saving" :close-on-escape="!saving" labelled-by="prototype-detail-title" @close="closeDetail">
    <header class="prototype-drawer-header" :data-version-layout="!creating ? '' : undefined"><div class="prototype-drawer-title"><span class="prototype-title-icon"><FileClock :size="21" /></span><div><h2 id="prototype-detail-title">{{ creating ? '新建原型' : selected?.name || '原型详情' }}</h2><p><span>{{ creating ? '待保存' : `原型 #${selected?.id}` }}</span><span class="prototype-status" :class="selectedDeleted ? 'abandoned' : selected?.status">{{ selectedDeleted ? '回收站' : statusLabel(editing ? draft.status : selected?.status) }}</span></p></div></div>
      <button type="button" class="prototype-icon-button" aria-label="关闭原型详情" :disabled="saving" @click="closeDetail"><X :size="20" /></button></header>
    <nav v-if="!creating" class="prototype-detail-tabs" aria-label="原型详情页面"><div role="tablist" aria-label="原型详情">
      <button v-for="entry in [{ id: 'details', name: '原型信息' }, { id: 'versions', name: `版本记录 (${selected?.versionCount || 0})` }, { id: 'activity', name: '操作记录' }]" :id="`prototype-tab-${entry.id}`" :key="entry.id" type="button" role="tab" :aria-selected="tab === entry.id" :aria-controls="`prototype-panel-${entry.id}`" :class="{ active: tab === entry.id }" :disabled="saving" @click="switchTab(entry.id)">{{ entry.name }}</button>
    </div></nav>
    <div class="prototype-drawer-content" :inert="saving ? true : undefined">
      <div v-if="detailLoading" class="prototype-empty" role="status"><LoaderCircle class="animate-spin" :size="24" />正在加载详情…</div>
      <div v-else-if="detailFailed" class="prototype-empty"><p>详情暂时无法加载</p><button type="button" class="prototype-button" @click="fetchDetail(selected.id)">重试加载</button></div>
      <template v-else>
        <section v-if="tab === 'details'" id="prototype-panel-details" class="prototype-info-panel" :role="creating ? undefined : 'tabpanel'" :aria-labelledby="creating ? undefined : 'prototype-tab-details'">
          <form id="prototype-requirement-form" @submit.prevent="saveRequirement">
          <section class="prototype-info-section" aria-labelledby="prototype-info-section-title"><h3 id="prototype-info-section-title">原型信息</h3><fieldset :disabled="saving" class="prototype-fields">
            <div class="prototype-field"><label for="prototype-name">项目名称 <span v-if="editing" class="prototype-required">*</span></label><input v-if="editing" id="prototype-name" ref="nameInput" v-model="draft.name" required maxlength="200" :aria-invalid="Boolean(fieldErrors.name)" :aria-describedby="fieldErrors.name ? 'prototype-name-error' : undefined" /><p v-else>{{ selected?.name }}</p><span v-if="fieldErrors.name" id="prototype-name-error" class="prototype-field-error">{{ fieldErrors.name }}</span></div>
            <div class="prototype-field"><label for="prototype-customer">客户名称</label><input v-if="editing" id="prototype-customer" v-model="draft.customer" maxlength="200" placeholder="可稍后填写" /><p v-else>{{ selected?.customer || '未填写' }}</p></div>
            <div class="prototype-field"><label for="prototype-status">状态 <span v-if="editing" class="prototype-required">*</span></label><PlatformSearchSelect v-if="editing" v-model="draft.status" input-id="prototype-status" :options="STATUSES" aria-label="原型状态" :invalid="Boolean(fieldErrors.status)" :menu-z-index="90" /><span v-if="fieldErrors.status" class="prototype-field-error">{{ fieldErrors.status }}</span><p v-if="!editing"><span class="prototype-status" :class="selected?.status">{{ selected?.statusLabel }}</span></p></div>
            <div class="prototype-field prototype-owner-field"><label for="prototype-owner">负责人 <span v-if="editing" class="prototype-required">*</span></label><ProductFilterSelect v-if="editing" ref="ownerInput" v-model="draft.ownerUserId" input-id="prototype-owner" :options="ownerOptions" :clearable="false" :disabled="saving || suspended" :loading="employeeLoading" :error="employeeError" loading-text="正在读取人员目录…" placeholder="请选择负责人" search-placeholder="搜索姓名、工号、部门或拼音" aria-label="选择原型负责人" :aria-invalid="Boolean(fieldErrors.ownerUserId)" :aria-describedby="fieldErrors.ownerUserId ? 'prototype-owner-error' : ''" :menu-z-index="90" control-height="var(--mj-control-height)" directory-search teleport-menu @retry="loadOwners" @change="chooseOwner" /><span v-if="editing && fieldErrors.ownerUserId" id="prototype-owner-error" class="prototype-field-error" role="alert">{{ fieldErrors.ownerUserId }}</span><p v-if="!editing">{{ selected?.owner || '未指定' }}</p></div>

            <div class="prototype-field full"><label for="prototype-description">需求说明</label><textarea v-if="editing" id="prototype-description" v-model="draft.description" rows="5" maxlength="10000" placeholder="记录客户想解决的问题、沟通结果和验收要求" /><p v-else class="prototype-long-text">{{ selected?.description || '未填写' }}</p></div>
            <div class="prototype-field full"><label for="prototype-remarks">备注</label><textarea v-if="editing" id="prototype-remarks" v-model="draft.remarks" rows="3" maxlength="4000" /><p v-else class="prototype-long-text">{{ selected?.remarks || '未填写' }}</p></div>
          </fieldset><p v-if="creating" class="prototype-help">可以先保存原型，之后再上传首个原型版本。</p></section>

          </form>
        </section>
        <section v-if="!creating && ['details', 'versions'].includes(tab)" id="prototype-panel-versions" :class="{ 'prototype-details-versions': tab === 'details' }" :role="tab === 'versions' ? 'tabpanel' : undefined" :aria-labelledby="tab === 'versions' ? 'prototype-tab-versions' : 'prototype-version-section-title'">
          <form v-if="uploading && !uploadInDialog" novalidate class="prototype-info-section" @submit.prevent="saveVersion"><h3>上传新版本</h3><div class="prototype-field"><label for="prototype-change-notes">版本更新日志 <span class="prototype-required">*</span></label><textarea id="prototype-change-notes" ref="notesInput" v-model="changeNotes" required rows="3" maxlength="4000" placeholder="说明本次调整，以及对应的客户反馈" :aria-invalid="Boolean(fieldErrors.changeNotes)" :aria-describedby="fieldErrors.changeNotes ? 'prototype-change-notes-error' : undefined" /><p v-if="fieldErrors.changeNotes" id="prototype-change-notes-error" class="prototype-field-error" role="alert">{{ fieldErrors.changeNotes }}</p></div>
            <div v-for="category in [{ id: 'prototype', label: '原型附件', files: prototypeFiles }, { id: 'other', label: '其他附件', files: otherFiles }]" :key="category.id" class="prototype-upload-field">
              <label :for="`prototype-files-${category.id}`">{{ category.label }}<span v-if="category.id === 'prototype'" class="prototype-required"> *</span></label>
              <input :id="`prototype-files-${category.id}`" type="file" multiple :accept="FILE_ACCEPT" :aria-invalid="Boolean(fieldErrors.files)" aria-describedby="prototype-upload-help prototype-files-error" @change="addFiles($event, category.id)" />
              <ul v-if="category.files.length" class="prototype-pending-files"><li v-for="(file, index) in category.files" :key="index"><FileText :size="15" /><span :title="file.name">{{ file.name }}</span><small>{{ formatSize(file.size) }} · 待上传</small><button type="button" class="prototype-icon-button" :aria-label="`移除待上传附件 ${file.name}`" @click="category.files.splice(index, 1)"><X :size="14" /></button></li></ul>
            </div><p id="prototype-upload-help" class="prototype-help">支持 HTML、PDF、ZIP、图片和常见文档。单文件 ≤50MB，每版最多 20 个文件、合计 ≤100MB。HTML 下载后打开，多文件原型请打包 ZIP。</p><p id="prototype-files-error" class="prototype-field-error" :role="fieldErrors.files ? 'alert' : undefined">{{ fieldErrors.files }}</p>
            <div class="prototype-inline-actions"><button class="prototype-button primary" type="submit" :disabled="saving || conflict"><Upload :size="16" />保存新版本</button><button class="prototype-button" type="button" @click="requestAction(clearDraft)">取消上传</button></div>
          </form>
          <section class="prototype-info-section prototype-desktop-only"><header class="prototype-version-section-header"><h3 id="prototype-version-section-title">版本记录 ({{ activeVersions.length }})</h3><button v-if="canEdit && !selectedDeleted" type="button" class="prototype-button primary" :disabled="saving || conflict || editing || uploading || Boolean(editingVersion)" @click="startUpload"><Upload :size="16" />上传新版本</button></header>
            <div class="prototype-table-scroll prototype-version-scroll" role="region" aria-label="版本记录子表，可横向滚动" tabindex="0" @pointerdown="startTableDrag" @click.capture="suppressDraggedClick" @keydown="scrollTable">
              <table class="prototype-table prototype-version-table" data-testid="version-table"><caption class="sr-only">原型版本记录</caption><thead><tr><th scope="col">版本</th><th scope="col">版本更新日志</th><th scope="col">原型附件</th><th scope="col">其他附件</th><th scope="col">架构图</th><th scope="col">上传人 / 时间</th><th v-if="canEdit && !selectedDeleted" scope="col">版本管理</th></tr></thead>
                <tbody><tr v-for="version in activeVersions" :key="version.id"><td><strong>{{ version.label }}</strong><p v-if="version.id === selected?.latestVersion?.id" class="prototype-latest">最新</p></td>
                  <td><p class="prototype-long-text">{{ version.changeNotes || '未填写版本更新日志' }}</p></td>
                  <td><PrototypeFileLinks :files="version.prototypeAttachments" :disabled="selectedDeleted" :downloading-id="downloadingId" @download="download" @preview="preview" /></td><td><PrototypeFileLinks :files="version.otherAttachments" :disabled="selectedDeleted" :downloading-id="downloadingId" @download="download" @preview="preview" /></td>
                  <td><PrototypeFileLinks :files="version.architectureAttachments || []" :disabled="selectedDeleted" :downloading-id="downloadingId" @download="download" @preview="preview" /></td>
                  <td>{{ version.createdByName }}<p class="prototype-cell-caption">{{ formatTime(version.createdAt) }}</p></td>
                  <td v-if="canEdit && !selectedDeleted"><div class="prototype-version-actions"><button type="button" class="prototype-text-button" :aria-label="`修改 ${version.label} 版本`" :disabled="saving || editing || uploading || Boolean(editingVersion) || conflict" @click="editVersion(version)">修改版本</button><button v-if="canManage" type="button" class="prototype-text-button danger" :aria-label="`删除 ${version.label}`" :disabled="editing || uploading || Boolean(editingVersion) || conflict" @click="confirmDelete(version)">删除</button></div></td>
                </tr><tr v-if="!activeVersions.length"><td :colspan="canEdit && !selectedDeleted ? 7 : 6" class="prototype-muted">尚未上传原型，上传后自动生成 V1。</td></tr></tbody>
              </table>
            </div>
          </section>


          <section v-if="canManage && deletedVersions.length" class="prototype-info-section"><h3>已删除的版本</h3><div v-for="version in deletedVersions" :key="version.id" class="prototype-deleted-version"><div><strong>{{ version.label }}</strong><p>{{ version.deletedByName }} · {{ formatTime(version.deletedAt) }}</p></div><button type="button" class="prototype-button" :disabled="saving || editing || selectedDeleted || Boolean(editingVersion) || uploading || conflict" :aria-label="`恢复 ${version.label}`" @click="restore(version)"><RotateCcw :size="14" />恢复</button></div></section>
        </section>

        <section v-if="tab === 'activity'" id="prototype-panel-activity" class="prototype-info-section" role="tabpanel" aria-labelledby="prototype-tab-activity"><h3>操作记录</h3><p class="prototype-help">显示最近 100 条操作，完整记录由系统保留。</p><ol class="prototype-activities"><li v-for="activity in selected?.activities || []" :key="activity.id"><span class="prototype-activity-dot" /><div><strong>{{ ACTION_LABELS[activity.action] || activity.action }} {{ activity.details.version || '' }}</strong><p>{{ activity.actorName }}<span v-if="activity.operatorName">（由 {{ activity.operatorName }} 代理）</span> · {{ formatTime(activity.createdAt) }}</p><div v-for="(change, field) in activity.details.changes || {}" :key="field" class="prototype-change"><span>{{ field }}</span><del>{{ field === '状态' ? statusLabel(change.before) : change.before || '未填写' }}</del><span>→ {{ field === '状态' ? statusLabel(change.after) : change.after || '未填写' }}</span></div><p v-if="activity.details.changeNotes" class="prototype-long-text">{{ activity.details.changeNotes }}</p><div v-if="activity.action === 'version_update' && activity.details.before !== activity.details.after" class="prototype-change"><del>{{ activity.details.before || '未填写' }}</del><span>→ {{ activity.details.after || '未填写' }}</span></div><template v-for="group in ['added', 'removed']" :key="group"><p v-for="file in activity.details[group] || []" :key="file.id" class="prototype-long-text">{{ group === 'added' ? '新增附件' : '删除附件' }}：{{ file.name }}（{{ { prototype: '原型附件', other: '其他附件', architecture: '架构图' }[file.category] || '附件' }}，{{ formatSize(file.size) }}）</p></template></div></li></ol></section>
      </template>
    </div>
    <div v-if="operationError && !uploadDialogOpen && !versionEditDialogOpen" class="prototype-error prototype-drawer-error" role="alert">{{ operationError }}<button v-if="conflict" type="button" class="prototype-text-button" @click="reloadForConflict">重新加载并核对</button></div>
    <div v-if="saving && !uploadDialogOpen && !versionEditDialogOpen" class="prototype-saving" role="status"><LoaderCircle :size="16" class="animate-spin" /><span>{{ uploading ? '正在上传并保存新版本…' : '正在保存…' }}</span><progress v-if="uploading" aria-label="正在上传版本附件" /></div>
    <footer class="prototype-drawer-footer" :class="{ 'prototype-desktop-footer-empty': !editing && (uploading || editingVersion || (selectedDeleted ? !canManage : !canEdit)) }">
      <template v-if="editing"><button type="submit" form="prototype-requirement-form" class="prototype-button primary" :disabled="saving || conflict"><Save :size="16" />保存原型</button><button type="button" class="prototype-button" :disabled="saving" @click="creating ? closeDetail() : requestAction(clearDraft)">取消</button></template>
      <template v-else-if="!detailLoading && !detailFailed">
        <div class="prototype-desktop-footer-actions"><button v-if="canManage && !selectedDeleted && !uploading && !editingVersion" type="button" class="prototype-button danger-solid" aria-label="删除原型" :disabled="saving || conflict" @click="confirmDelete()"><Trash2 :size="16" />删除</button><button v-if="canEdit && !selectedDeleted && !uploading && !editingVersion" type="button" class="prototype-button primary" aria-label="编辑原型" :disabled="saving || conflict" @click="startEdit"><Pencil :size="16" />编辑</button><button v-if="canManage && selectedDeleted" type="button" class="prototype-button primary" :disabled="saving || conflict" @click="restore()"><RotateCcw :size="16" />恢复原型</button></div>

      </template>
    </footer>
  </PlatformDetailDrawer>
  <PrototypeUploadDialog :open="uploadDialogOpen" :suspended="suspended" :busy="saving" :conflict="conflict" :error="operationError" :return-focus="uploadReturnFocus" @close="closeUpload" @reload="reloadForConflict">
    <form id="prototype-version-upload-form" novalidate @submit.prevent="saveVersion"><fieldset :disabled="saving">
      <section class="prototype-version-form-card" aria-labelledby="prototype-upload-content-title">
        <header class="prototype-version-form-card-head"><h3 id="prototype-upload-content-title">版本内容</h3></header>
        <div class="prototype-field"><label for="prototype-dialog-change-notes">版本更新日志 <span class="prototype-required">*</span></label><textarea id="prototype-dialog-change-notes" ref="notesInput" v-model="changeNotes" required rows="3" maxlength="4000" placeholder="说明本次调整，以及对应的客户反馈" :aria-invalid="Boolean(fieldErrors.changeNotes)" :aria-describedby="fieldErrors.changeNotes ? 'prototype-dialog-notes-error' : undefined" /><p v-if="fieldErrors.changeNotes" id="prototype-dialog-notes-error" class="prototype-field-error" role="alert">{{ fieldErrors.changeNotes }}</p></div>
      </section>
      <section class="prototype-version-form-card" aria-labelledby="prototype-upload-attachments-title">
        <header class="prototype-version-form-card-head"><h3 id="prototype-upload-attachments-title">版本附件</h3><span>{{ prototypeFiles.length + otherFiles.length + architectureFiles.length }} 个待上传</span></header>
        <section class="prototype-version-attachment-section" aria-label="版本附件：原型附件分区">
          <h4 id="prototype-upload-prototype-title"><label for="prototype-files-prototype">原型附件 <span class="prototype-required">*</span></label></h4>
          <div class="prototype-upload-field">
            <ExampleAttachmentField id="prototype-files-prototype" :model-value="prototypeFiles" :accept="FILE_ACCEPT" dropzone list-appearance="version" selected-label="待上传原型附件" choose-label="选择原型附件" drop-hint="拖拽文件到这里，或点击选择" :disabled="saving || suspended" :invalid="Boolean(fieldErrors.files)" described-by="prototype-upload-help prototype-files-error" @update:model-value="setFiles($event, 'prototype')" />
            <p id="prototype-files-error" class="prototype-field-error" :role="fieldErrors.files ? 'alert' : undefined">{{ fieldErrors.files }}</p>
          </div>
        </section>
        <section class="prototype-version-attachment-section" aria-label="版本附件：架构图分区">
          <h4 id="prototype-upload-architecture-title"><label for="prototype-files-architecture">架构图</label></h4>
          <div class="prototype-upload-field">
            <ExampleAttachmentField id="prototype-files-architecture" :model-value="architectureFiles" :accept="ARCHITECTURE_ACCEPT" list-appearance="version" selected-label="待上传架构图" choose-label="选择架构图" drop-hint="支持多张图片，也可拖入这里" :disabled="saving || suspended" :invalid="Boolean(fieldErrors.files)" described-by="prototype-upload-help prototype-files-error" @update:model-value="setFiles($event, 'architecture')" />
          </div>
        </section>
        <section class="prototype-version-attachment-section" aria-label="版本附件：其他附件分区">
          <h4 id="prototype-upload-other-title"><label for="prototype-files-other">其他附件</label></h4>
          <div class="prototype-upload-field">
            <ExampleAttachmentField id="prototype-files-other" :model-value="otherFiles" :accept="FILE_ACCEPT" list-appearance="version" selected-label="待上传其他附件" choose-label="选择其他附件" drop-hint="也可将文件拖入这里" :disabled="saving || suspended" :invalid="Boolean(fieldErrors.files)" described-by="prototype-upload-help prototype-files-error" @update:model-value="setFiles($event, 'other')" />
          </div>
        </section>
        <p id="prototype-upload-help" class="prototype-help">支持 HTML、PDF、ZIP、图片和常见文档；架构图支持 PNG、JPG/JPEG、GIF、WEBP、SVG。单文件 ≤50MB，每版全部附件最多 20 个、合计 ≤100MB。单文件 HTML 可在线预览，多文件原型请打包 ZIP 下载后打开。</p>
      </section>
    </fieldset></form>
  </PrototypeUploadDialog>
  <PrototypeVersionEditDialog :version="versionEditDialogOpen ? editingVersion : null" :suspended="suspended || Boolean(previewFile)" :busy="saving" :conflict="conflict" :error="operationError" :return-focus="versionEditReturnFocus" :downloading-id="downloadingId" @close="closeVersionEditor" @save="saveVersionChanges" @reload="reloadForConflict" @dirty-change="versionEditDirty = $event" @preview="preview" @download="download" @confirm-remove="confirmAttachmentRemoval" />
  <PrototypePreviewDialog :file="previewFile" :return-focus="previewReturnFocus" :suspended="suspended" @close="previewFile = null" />
  <Teleport to="body">
    <div class="prototype-toast-layer">
      <Transition name="prototype-toast">
        <div v-if="notice" class="prototype-toast-panel" role="status" aria-live="polite" aria-atomic="true" :style="{ '--prototype-toast-duration': `${noticeDurationMs}ms` }">
          <CheckCircle2 class="prototype-toast-icon" :size="16" aria-hidden="true" />
          <span class="prototype-toast-message">{{ notice }}</span>
          <button type="button" class="prototype-toast-close" aria-label="关闭提示" title="关闭提示" @click="closeNotice"><X :size="14" aria-hidden="true" /></button>
          <span :key="noticeKey" class="prototype-toast-progress" aria-hidden="true" />
        </div>
      </Transition>
    </div>
  </Teleport>
  <UnsavedChangesDialog :open="discardOpen" @cancel="discardOpen = false; discardAction = null" @confirm="discardAndContinue" />
  <UnsavedChangesDialog :open="Boolean(destructive)" :title="destructive?.title" :message="destructive?.message" cancel-text="取消" confirm-text="确认删除" @cancel="destructive = null" @confirm="deleteConfirmed" />
</template>
