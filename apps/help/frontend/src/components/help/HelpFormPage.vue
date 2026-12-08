<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  ArrowLeft,
  FileQuestion,
  LoaderCircle,
  MessageSquareText,
  RotateCcw,
  Save,
  X,
} from "@lucide/vue";
import {
  PlatformEmployeePicker,
  PlatformSearchSelect,
  PlatformVideoAttachmentField,
} from "@platform-ui";

import { apiDelete, apiGet, apiPatch, apiPost, apiUpload } from "@/api";
import HelpEmployeeMultiPicker from "@/components/help/HelpEmployeeMultiPicker.vue";
import HelpTitleSuggestions from "@/components/help/HelpTitleSuggestions.vue";
import RichTextEditor from "@/components/help/RichTextEditor.vue";
import {
  normalizeEmployee,
  normalizeHelpAttachment,
  normalizeHelpAttachments,
  normalizeHelpCategory,
  normalizeHelpItem,
  richTextToPlainText,
  sanitizeRichHtml,
} from "@/lib/help";

const props = defineProps({
  itemId: { type: [Number, String], default: "" },
  modal: { type: Boolean, default: false },
  drawer: { type: Boolean, default: false },
  fieldsOnly: { type: Boolean, default: false },
  suspended: { type: Boolean, default: false },
});

const emit = defineEmits([
  "cancel",
  "dirty-change",
  "partial-save-change",
  "ready-change",
  "saved",
  "saving-change",
]);
const draft = reactive({
  title: "",
  categoryId: "",
  detailHtml: "",
  helperUserId: "",
  collaboratorUserIds: [],
  expectedResolutionDate: "",
});
const employees = ref([]);
const categories = ref([]);
const employeeFallback = ref(null);
const collaboratorFallbacks = ref([]);
const pendingVideoFile = ref(null);
const existingVideoAttachments = ref([]);
const removedVideoAttachmentIds = ref([]);
const videoAttachmentError = ref("");
const videoAttachmentUploading = ref(false);
const partialSavePending = ref(false);
// A new item is created before its optional binary attachment is uploaded.
// Keep the returned id so a failed attachment retry patches the same item
// instead of creating a duplicate record.
const persistedItemId = ref("");
const orgRevision = ref("");
const loading = ref(true);
const employeeLoading = ref(false);
const saving = ref(false);
const closing = ref(false);
const errorMessage = ref("");
const directoryError = ref("");
const notFound = ref(false);
const forbidden = ref(false);
const loadFailed = ref(false);
const initialized = ref(false);
const initialSnapshot = ref("");
const dialogRef = ref(null);
const closeButtonRef = ref(null);
const titleInputRef = ref(null);
const fieldErrors = reactive({
  title: "",
  detailHtml: "",
  helperUserId: "",
});
let directorySequence = 0;
let pageSequence = 0;
let saveSequence = 0;
let directorySearchTimer = null;
let previousFocus = null;
let disposed = false;

const EMPLOYEE_SEARCH_LIMIT = 20;
const EMPLOYEE_SEARCH_DELAY_MS = 180;

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "a[href]",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[contenteditable="true"]',
  '[tabindex]:not([tabindex="-1"])',
].join(",");

const editing = computed(() => Boolean(String(props.itemId || "").trim()));
const overlay = computed(() => props.modal || props.drawer);
const selectedEmployee = computed(() => (
  employees.value.find((employee) => employee.userId === draft.helperUserId)
  || (employeeFallback.value?.userId === draft.helperUserId ? employeeFallback.value : null)
));
const selectedCollaboratorEmployees = computed(() => {
  const employeeMap = new Map();
  [employeeFallback.value, ...collaboratorFallbacks.value, ...employees.value].forEach((employee) => {
    if (employee?.userId) employeeMap.set(employee.userId, employee);
  });
  return draft.collaboratorUserIds.map((userId) => employeeMap.get(userId)).filter(Boolean);
});
const categoryOptions = computed(() => categories.value.map((category) => ({
  value: String(category.id),
  label: category.name,
})));
const titleDescribedBy = computed(() => [
  fieldErrors.title ? "help-title-error" : "",
  !editing.value ? "help-title-suggestions" : "",
].filter(Boolean).join(" ") || undefined);
const dirty = computed(() => initialized.value && formSnapshot() !== initialSnapshot.value);
const ready = computed(() => (
  initialized.value
  && !loading.value
  && !loadFailed.value
  && !employeeLoading.value
  && !videoAttachmentError.value
));

function setPartialSavePending(value) {
  const nextValue = Boolean(value);
  if (partialSavePending.value === nextValue) return;
  partialSavePending.value = nextValue;
  emit("partial-save-change", nextValue);
}

function collaboratorIdsWithHelper(helperUserId, userIds, previousHelperUserId = "") {
  const helperId = String(helperUserId || "").trim();
  const previousHelperId = String(previousHelperUserId || "").trim();
  const collaboratorIds = (Array.isArray(userIds) ? userIds : [])
    .map((value) => String(value || "").trim())
    .filter((value) => (
      value
      && value !== helperId
      && (!previousHelperId || previousHelperId === helperId || value !== previousHelperId)
    ));
  return [...new Set([...(helperId ? [helperId] : []), ...collaboratorIds])];
}

function currentVideoAttachmentSnapshot() {
  return {
    pending: pendingVideoFile.value
      ? `${pendingVideoFile.value.name}:${pendingVideoFile.value.size}:${pendingVideoFile.value.lastModified}`
      : "",
    existing: existingVideoAttachments.value.map((attachment) => attachment.id || attachment.originalName),
    removed: [...removedVideoAttachmentIds.value],
  };
}

function persistedVideoAttachmentSnapshot() {
  return {
    pending: "",
    existing: [...new Set([
      ...existingVideoAttachments.value.map((attachment) => attachment.id || attachment.originalName),
      ...removedVideoAttachmentIds.value,
    ])],
    removed: [],
  };
}

function formSnapshot({ videoAttachment = currentVideoAttachmentSnapshot() } = {}) {
  return JSON.stringify({
    title: draft.title.trim(),
    categoryId: String(draft.categoryId || "").trim(),
    detailHtml: sanitizeRichHtml(draft.detailHtml),
    helperUserId: String(draft.helperUserId || "").trim(),
    collaboratorUserIds: [...draft.collaboratorUserIds],
    expectedResolutionDate: String(draft.expectedResolutionDate || "").trim(),
    videoAttachment,
  });
}

function videoAttachmentsFrom(value) {
  const source = Array.isArray(value)
    ? value
    : value && typeof value === "object"
      ? [value]
      : [];
  return normalizeHelpAttachments(source)
    .filter((attachment) => (
      attachment.attachmentType === "video"
      || attachment.mimeType.toLowerCase().startsWith("video/")
      || !attachment.attachmentType
    ));
}

function setVideoAttachments(value) {
  existingVideoAttachments.value = videoAttachmentsFrom(value);
}

async function loadVideoAttachments(itemId) {
  const normalizedId = String(itemId || "").trim();
  if (!normalizedId) {
    setVideoAttachments([]);
    return [];
  }
  const data = await apiGet(`/api/help/items/${normalizedId}/attachments`);
  const attachments = videoAttachmentsFrom(data?.items);
  setVideoAttachments(attachments);
  return attachments;
}

async function uploadVideoAttachment(itemId, file) {
  const formData = new FormData();
  formData.append("file", file, file.name);
  formData.append("attachmentType", "video");
  const data = await apiUpload(`/api/help/items/${itemId}/attachments`, formData);
  return normalizeHelpAttachment(data?.item ?? data?.attachment ?? data);
}

async function deleteVideoAttachment(attachmentId) {
  const id = Number(attachmentId || 0);
  if (!Number.isFinite(id) || id <= 0) return;
  try {
    await apiDelete(`/api/help/attachments/${id}`);
  } catch (error) {
    // Deletion is idempotent from the form's perspective. Another editor may
    // have replaced or removed this optional video between load and save.
    if (Number(error?.status || 0) !== 404) throw error;
  }
}

async function syncVideoAttachments(itemId) {
  const pending = pendingVideoFile.value;
  const existing = [...existingVideoAttachments.value];
  const removedIds = [...removedVideoAttachmentIds.value];
  const hasChanges = Boolean(pending) || removedIds.length > 0;
  if (!hasChanges) return existing;

  videoAttachmentUploading.value = true;
  try {
    let uploaded = null;
    if (pending) {
      uploaded = await uploadVideoAttachment(itemId, pending);
      if (!uploaded.id) throw new Error("视频附件上传结果格式错误");
    }

    // The API replaces the existing video atomically when a new one is
    // uploaded. Do not issue a second DELETE for those rows: they have
    // already been removed and a 404 would make an otherwise successful save
    // look like a failure. Explicit removals still need deleting when no
    // replacement was uploaded.
    const idsToDelete = uploaded?.id ? new Set() : new Set(removedIds);
    for (const attachmentId of idsToDelete) await deleteVideoAttachment(attachmentId);

    const refreshed = await loadVideoAttachments(itemId);
    pendingVideoFile.value = null;
    removedVideoAttachmentIds.value = [];
    return refreshed;
  } finally {
    videoAttachmentUploading.value = false;
  }
}

function applyDirectory(data) {
  employees.value = (Array.isArray(data?.items) ? data.items : [])
    .map(normalizeEmployee)
    .filter((employee) => employee.userId);
  orgRevision.value = String(data?.orgRevision ?? "").trim();
}

async function requestEmployeeDirectory(keyword, sequence) {
  try {
    const data = await apiGet("/api/help/directory/employees", {
      keyword,
      limit: EMPLOYEE_SEARCH_LIMIT,
      offset: 0,
    });
    if (sequence !== directorySequence) return;
    applyDirectory(data);
  } catch (error) {
    if (sequence !== directorySequence) return;
    employees.value = [];
    directoryError.value = error instanceof Error ? error.message : "人员目录加载失败";
  } finally {
    if (sequence === directorySequence) employeeLoading.value = false;
  }
}

function beginEmployeeDirectoryRequest() {
  const sequence = ++directorySequence;
  employeeLoading.value = true;
  directoryError.value = "";
  return sequence;
}

function loadEmployeeDirectory(keyword = "") {
  window.clearTimeout(directorySearchTimer);
  directorySearchTimer = null;
  const normalizedKeyword = String(keyword || "").trim();
  const sequence = beginEmployeeDirectoryRequest();
  return requestEmployeeDirectory(normalizedKeyword, sequence);
}

function queueEmployeeDirectorySearch(keyword = "", options = {}) {
  window.clearTimeout(directorySearchTimer);
  const normalizedKeyword = String(keyword || "").trim();
  const sequence = beginEmployeeDirectoryRequest();
  if (options?.immediate) {
    directorySearchTimer = null;
    requestEmployeeDirectory(normalizedKeyword, sequence);
    return;
  }
  directorySearchTimer = window.setTimeout(() => {
    directorySearchTimer = null;
    requestEmployeeDirectory(normalizedKeyword, sequence);
  }, EMPLOYEE_SEARCH_DELAY_MS);
}

function setDraftFromItem(rawItem) {
  const item = normalizeHelpItem(rawItem);
  if (!item.id) throw new Error("详情数据格式错误");
  if (!item.canEdit) {
    const error = new Error("当前账号没有编辑这条求助的权限");
    error.status = 403;
    error.code = "ITEM_WRITE_FORBIDDEN";
    throw error;
  }
  persistedItemId.value = String(item.id);
  draft.title = item.title;
  draft.categoryId = item.categoryId;
  draft.detailHtml = item.detailHtml;
  draft.helperUserId = item.helperUserId;
  draft.collaboratorUserIds = collaboratorIdsWithHelper(
    item.helperUserId,
    item.collaboratorUsers.map((employee) => employee.userId),
  );
  draft.expectedResolutionDate = item.expectedResolutionDate;
  setVideoAttachments(item.attachments);
  pendingVideoFile.value = null;
  removedVideoAttachmentIds.value = [];
  videoAttachmentError.value = "";
  employeeFallback.value = item.helperUserId ? normalizeEmployee({
    userId: item.helperUserId,
    name: item.helperName,
    avatarUrl: item.helperAvatarUrl,
    departments: [],
  }) : null;
  collaboratorFallbacks.value = item.collaboratorUsers.map(normalizeEmployee).filter((employee) => employee.userId);
}

async function loadPage() {
  const sequence = ++pageSequence;
  loading.value = true;
  errorMessage.value = "";
  directoryError.value = "";
  notFound.value = false;
  forbidden.value = false;
  loadFailed.value = false;
  initialized.value = false;
  categories.value = [];
  fieldErrors.title = "";
  fieldErrors.detailHtml = "";
  fieldErrors.helperUserId = "";
  pendingVideoFile.value = null;
  existingVideoAttachments.value = [];
  removedVideoAttachmentIds.value = [];
  videoAttachmentError.value = "";
  setPartialSavePending(false);
  persistedItemId.value = editing.value ? String(props.itemId || "").trim() : "";
  try {
    const [directoryData, categoryData, itemData] = await Promise.all([
      apiGet("/api/help/directory/employees", { keyword: "", limit: EMPLOYEE_SEARCH_LIMIT, offset: 0 }),
      apiGet("/api/help/categories"),
      editing.value ? apiGet(`/api/help/items/${props.itemId}`) : Promise.resolve(null),
    ]);
    if (sequence !== pageSequence) return;
    applyDirectory(directoryData);
    categories.value = (Array.isArray(categoryData?.items) ? categoryData.items : [])
      .map(normalizeHelpCategory)
      .filter((category) => category.id && category.name);
    if (editing.value) {
      setDraftFromItem(itemData?.item || {});
      // Older detail responses may not carry attachment metadata yet.
      if (!existingVideoAttachments.value.length) {
        try {
          await loadVideoAttachments(props.itemId);
        } catch (error) {
          // Detail responses from older deployments may not have the
          // attachment endpoint yet. Keep the form usable in that case.
          if (Number(error?.status || 0) !== 404) throw error;
          setVideoAttachments([]);
        }
      }
    }
    else {
      draft.title = "";
      draft.categoryId = "";
      draft.detailHtml = "";
      draft.helperUserId = "";
      draft.collaboratorUserIds = [];
      draft.expectedResolutionDate = "";
      employeeFallback.value = null;
      collaboratorFallbacks.value = [];
      setVideoAttachments([]);
      persistedItemId.value = "";
    }
    initialSnapshot.value = formSnapshot();
    initialized.value = true;
  } catch (error) {
    if (sequence !== pageSequence) return;
    const itemNotFound = editing.value && Number(error?.status || 0) === 404;
    const itemForbidden = editing.value && error?.code === "ITEM_WRITE_FORBIDDEN";
    loadFailed.value = true;
    notFound.value = itemNotFound;
    forbidden.value = itemForbidden;
    errorMessage.value = itemNotFound
      ? "这条求助不存在或已被删除"
      : itemForbidden
        ? "当前账号没有编辑这条求助的权限"
        : error instanceof Error ? error.message : "表单加载失败";
  } finally {
    if (sequence === pageSequence) loading.value = false;
  }
}

function validate() {
  fieldErrors.title = draft.title.trim() ? "" : "请输入标题";
  fieldErrors.detailHtml = richTextToPlainText(draft.detailHtml) ? "" : "请输入详情";
  fieldErrors.helperUserId = draft.helperUserId ? "" : "请选择帮助负责人";
  if (!orgRevision.value) directoryError.value = directoryError.value || "人员目录版本不可用，请刷新后重试";
  return !fieldErrors.title
    && !fieldErrors.detailHtml
    && !fieldErrors.helperUserId
    && !videoAttachmentError.value
    && Boolean(orgRevision.value);
}

function showDatePicker(input) {
  if (!input || input.disabled || typeof input.showPicker !== "function") return false;
  try {
    input.showPicker();
    return true;
  } catch {
    return false;
  }
}

function openDatePicker(event) {
  showDatePicker(event.currentTarget);
}

function handleDatePickerKeydown(event) {
  if (!["Enter", " "].includes(event.key)) return;
  if (showDatePicker(event.currentTarget)) event.preventDefault();
}

async function save() {
  if (saving.value || !validate()) return;
  const sequence = ++saveSequence;
  // When a new item's JSON save succeeded but its optional video upload did
  // not, retry against the already-created item instead of POSTing another.
  const targetItemId = String(
    editing.value ? props.itemId || "" : persistedItemId.value || "",
  ).trim();
  saving.value = true;
  emit("saving-change", true);
  errorMessage.value = "";
  try {
    const payload = {
      title: draft.title.trim(),
      categoryId: draft.categoryId || "",
      detailHtml: sanitizeRichHtml(draft.detailHtml),
      helperUserId: draft.helperUserId,
      collaboratorUserIds: [...draft.collaboratorUserIds],
      expectedResolutionDate: draft.expectedResolutionDate,
      orgRevision: orgRevision.value,
    };
    const data = targetItemId
      ? await apiPatch(`/api/help/items/${targetItemId}`, payload)
      : await apiPost("/api/help/items", payload);
    if (disposed || sequence !== saveSequence) return;
    const savedItem = normalizeHelpItem(data?.item || {});
    if (!savedItem.id) throw new Error("保存结果格式错误");
    persistedItemId.value = String(savedItem.id);
    initialSnapshot.value = formSnapshot({
      videoAttachment: persistedVideoAttachmentSnapshot(),
    });
    if (pendingVideoFile.value || removedVideoAttachmentIds.value.length) {
      setPartialSavePending(true);
    }
    const savedAttachments = await syncVideoAttachments(savedItem.id);
    if (disposed || sequence !== saveSequence) return;
    // `syncVideoAttachments` always reloads the server state when there are
    // attachment changes. An empty result therefore means the last video was
    // intentionally removed, not that the old response should be reused.
    savedItem.attachments = savedAttachments;
    draft.title = savedItem.title;
    draft.categoryId = savedItem.categoryId;
    draft.detailHtml = savedItem.detailHtml || payload.detailHtml;
    draft.helperUserId = savedItem.helperUserId;
    draft.collaboratorUserIds = collaboratorIdsWithHelper(
      savedItem.helperUserId,
      savedItem.collaboratorUsers.map((employee) => employee.userId),
    );
    draft.expectedResolutionDate = savedItem.expectedResolutionDate;
    collaboratorFallbacks.value = savedItem.collaboratorUsers;
    initialSnapshot.value = formSnapshot();
    setPartialSavePending(false);
    emit("dirty-change", false);
    emit("saved", savedItem);
  } catch (error) {
    if (disposed || sequence !== saveSequence) return;
    if (error?.code === "ORG_REVISION_CONFLICT") {
      await loadEmployeeDirectory("");
      if (disposed || sequence !== saveSequence) return;
      errorMessage.value = "公司人员目录已更新，请重新确认帮助负责人和协助人后再保存。";
    } else if (partialSavePending.value) {
      errorMessage.value = pendingVideoFile.value
        ? "求助内容已保存，但视频附件上传失败。请重新保存重试，或移除待上传视频后保存。"
        : "求助内容已保存，但视频附件删除失败。请重新保存重试。";
    } else if (targetItemId && Number(error?.status || 0) === 404) {
      notFound.value = true;
      loadFailed.value = true;
      errorMessage.value = "这条求助不存在或已被删除";
    } else if (targetItemId && error?.code === "ITEM_WRITE_FORBIDDEN") {
      forbidden.value = true;
      loadFailed.value = true;
      errorMessage.value = "当前账号没有编辑这条求助的权限";
    } else if (error?.code === "CROSS_ORIGIN_WRITE_BLOCKED") {
      errorMessage.value = "请求未通过安全校验，请重试；如仍失败请刷新页面。";
    } else {
      errorMessage.value = error instanceof Error ? error.message : "保存失败";
    }
  } finally {
    if (!disposed && sequence === saveSequence) {
      saving.value = false;
      emit("saving-change", false);
    }
  }
}

function handleEmployeeChange(userId) {
  const previousHelperUserId = draft.helperUserId;
  const nextHelperUserId = String(userId || "").trim();
  draft.helperUserId = nextHelperUserId;
  draft.collaboratorUserIds = collaboratorIdsWithHelper(
    nextHelperUserId,
    draft.collaboratorUserIds,
    previousHelperUserId,
  );
  fieldErrors.helperUserId = "";
  const employee = employees.value.find((candidate) => candidate.userId === nextHelperUserId);
  if (employee) employeeFallback.value = employee;
  handleCollaboratorChange(draft.collaboratorUserIds);
}

function handleCollaboratorChange(userIds) {
  const currentEmployees = new Map();
  [employeeFallback.value, ...collaboratorFallbacks.value, ...employees.value].forEach((employee) => {
    if (employee?.userId) currentEmployees.set(employee.userId, employee);
  });
  draft.collaboratorUserIds = collaboratorIdsWithHelper(draft.helperUserId, userIds);
  collaboratorFallbacks.value = draft.collaboratorUserIds
    .map((userId) => currentEmployees.get(userId))
    .filter(Boolean);
}

function handleVideoFileChange(file) {
  pendingVideoFile.value = file || null;
  videoAttachmentError.value = "";
}

function handleVideoAttachmentInvalid(message) {
  videoAttachmentError.value = String(message || "视频附件格式无效");
}

function dismissVideoAttachmentError() {
  videoAttachmentError.value = "";
}

function handleVideoAttachmentRemove(attachment) {
  const attachmentId = Number(attachment?.id || 0);
  if (attachmentId > 0 && !removedVideoAttachmentIds.value.includes(attachmentId)) {
    removedVideoAttachmentIds.value = [...removedVideoAttachmentIds.value, attachmentId];
  }
  existingVideoAttachments.value = existingVideoAttachments.value.filter((candidate) => (
    attachmentId > 0 ? candidate.id !== attachmentId : candidate !== attachment
  ));
  videoAttachmentError.value = "";
}

function requestCancel() {
  if (saving.value || closing.value) return;
  closing.value = true;
  emit("cancel");
}

function focusableElements() {
  if (!dialogRef.value) return [];
  return [...dialogRef.value.querySelectorAll(FOCUSABLE_SELECTOR)]
    .filter((element) => element.getClientRects().length > 0);
}

function handleOverlayKeydown(event) {
  if (!overlay.value || event.defaultPrevented) return;
  if (props.suspended || document.querySelector('[role="alertdialog"][aria-modal="true"]')) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    requestCancel();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  if (!focusable.length) {
    event.preventDefault();
    dialogRef.value?.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const active = document.activeElement;
  if (event.shiftKey && (active === first || !dialogRef.value?.contains(active))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (active === last || !dialogRef.value?.contains(active))) {
    event.preventDefault();
    first.focus();
  }
}

async function prepareOverlay() {
  previousFocus = document.activeElement;
  document.body.classList.add(props.drawer ? "help-form-drawer-open" : "help-form-modal-open");
  window.addEventListener("keydown", handleOverlayKeydown);
  await nextTick();
  closeButtonRef.value?.focus?.();
}

function cleanupOverlay() {
  window.removeEventListener("keydown", handleOverlayKeydown);
  document.body.classList.remove(props.drawer ? "help-form-drawer-open" : "help-form-modal-open");
  const focusTarget = previousFocus;
  previousFocus = null;
  window.setTimeout(() => {
    if (focusTarget?.isConnected) focusTarget.focus?.();
  }, 0);
}

watch(dirty, (value) => emit("dirty-change", value), { immediate: true });
watch(ready, (value) => emit("ready-change", value), { immediate: true });
watch(() => draft.title, () => {
  if (draft.title.trim()) fieldErrors.title = "";
});
watch(() => draft.detailHtml, () => {
  if (richTextToPlainText(draft.detailHtml)) fieldErrors.detailHtml = "";
});
watch(() => props.itemId, loadPage);
watch(() => props.suspended, (value, previousValue) => {
  if (previousValue && !value) closing.value = false;
});
watch(loading, async (value) => {
  if (!value && (overlay.value || props.fieldsOnly)) {
    await nextTick();
    titleInputRef.value?.focus?.();
  }
});

onMounted(() => {
  if (overlay.value) prepareOverlay();
  loadPage();
});
onBeforeUnmount(() => {
  disposed = true;
  pageSequence += 1;
  directorySequence += 1;
  saveSequence += 1;
  window.clearTimeout(directorySearchTimer);
  if (overlay.value) cleanupOverlay();
  emit("dirty-change", false);
  emit("partial-save-change", false);
  emit("ready-change", false);
  emit("saving-change", false);
});

defineExpose({ save });
</script>

<template>
  <Teleport to="body" :disabled="!overlay">
    <div
      :class="drawer
        ? 'fixed inset-0 z-[70] flex justify-end'
        : modal
          ? 'fixed inset-0 z-[200] flex flex-col overflow-y-auto bg-slate-950/40 p-0 sm:p-4'
        : fieldsOnly
          ? 'contents'
          : 'mx-auto w-full max-w-[1040px]'"
      :data-help-drawer-root="drawer ? '' : undefined"
      :inert="overlay && suspended ? true : undefined"
      :aria-hidden="overlay && suspended ? 'true' : undefined"
      v-backdrop-dismiss="($event) => { overlay && !suspended && requestCancel() }"
    >
      <div v-if="drawer" class="absolute inset-0 bg-black/30" aria-hidden="true" v-backdrop-dismiss="($event) => { !suspended && requestCancel() }" />

      <button
        v-if="!overlay && !fieldsOnly"
        type="button"
        class="mb-4 inline-flex h-9 items-center gap-2 rounded-md px-2 text-sm font-medium text-slate-600 hover:bg-white hover:text-blue-700"
        @click="requestCancel"
      >
        <ArrowLeft class="h-4 w-4" />
        {{ editing ? "返回详情" : "返回列表" }}
      </button>

      <section
        ref="dialogRef"
        class="relative flex w-full flex-col"
        :class="drawer
          ? 'app-drawer-slide-in relative h-[100dvh] w-full bg-[#f8fafc] shadow-2xl md:w-1/2'
          : modal
            ? 'mx-auto my-auto min-h-[100dvh] border border-slate-200 bg-white rounded-none shadow-2xl sm:min-h-0 sm:max-w-[960px] sm:rounded-lg'
          : fieldsOnly
            ? 'contents'
            : 'rounded-lg border border-slate-200 bg-white shadow-sm'"
        :data-help-drawer-panel="drawer ? '' : undefined"
        :role="overlay ? 'dialog' : undefined"
        :aria-modal="overlay && !suspended ? 'true' : undefined"
        :aria-labelledby="overlay ? 'help-form-title' : undefined"
        :aria-busy="loading || saving ? 'true' : undefined"
        :tabindex="overlay ? -1 : undefined"
        @click.stop
      >
        <header
          v-if="!fieldsOnly"
          class="flex shrink-0 items-start gap-3 border-b border-slate-100 bg-white px-5 py-4 sm:px-6 sm:py-5"
          :class="modal ? 'sticky top-0 z-20' : drawer ? 'z-10 shadow-[0_4px_20px_-8px_rgba(0,0,0,0.05)]' : ''"
          :data-help-drawer-header="drawer ? '' : undefined"
        >
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><MessageSquareText class="h-5 w-5" /></span>
          <div class="min-w-0 flex-1">
            <h1 id="help-form-title" class="line-clamp-1 text-lg font-semibold text-slate-950" :title="editing ? draft.title : '发起求助'">{{ editing ? "编辑求助" : "发起求助" }}</h1>
            <p class="mt-1 text-sm text-slate-500">{{ editing ? "更新求助内容与参与人员" : "填写求助内容并指定帮助负责人" }}</p>
          </div>
          <button
            v-if="overlay"
            ref="closeButtonRef"
            type="button"
            class="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
            title="关闭"
            :aria-label="editing ? '关闭编辑求助' : '关闭发起求助'"
            :disabled="saving || closing"
            @click="requestCancel"
          >
            <X class="h-4 w-4" />
          </button>
        </header>

        <div v-if="loading" class="flex min-h-[300px] flex-1 items-center justify-center gap-2 text-sm text-slate-400">
          <LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />
          正在加载表单...
        </div>

        <section v-else-if="loadFailed" class="flex min-h-[300px] flex-1 flex-col items-center justify-center px-6 text-center">
          <span class="flex h-12 w-12 items-center justify-center rounded-lg bg-slate-100 text-slate-500"><FileQuestion class="h-5 w-5" /></span>
          <h2 class="mt-4 text-base font-semibold text-slate-900">{{ errorMessage }}</h2>
          <button v-if="!notFound && !forbidden" type="button" class="mt-4 inline-flex h-9 items-center gap-2 rounded-md border border-slate-200 bg-white px-3 text-sm font-medium text-slate-600 hover:bg-slate-50" @click="loadPage"><RotateCcw class="h-4 w-4" />重试</button>
        </section>

        <form v-else class="flex min-h-0 flex-1 flex-col" :class="fieldsOnly ? 'contents' : drawer ? 'overflow-hidden' : ''" @submit.prevent="save">
          <div v-if="errorMessage" class="shrink-0 border-b border-red-100 bg-red-50 px-5 py-3 text-sm text-red-700 sm:px-7" role="alert">{{ errorMessage }}</div>

          <div
            class="flex-1"
            :class="fieldsOnly
              ? 'space-y-6'
              : drawer
                ? 'help-form-drawer-scroll space-y-6 overflow-y-auto p-4 sm:p-6 md:flex md:min-h-0 md:flex-col md:gap-6 md:space-y-0 md:overflow-hidden'
                : 'space-y-6 px-5 py-5 sm:px-7 sm:py-6'"
          >
            <div class="grid gap-5 md:grid-cols-3 md:items-start" :class="drawer ? 'md:shrink-0' : ''">
              <div class="min-w-0 md:col-span-3">
                <label for="help-title" class="mb-2 block text-sm font-semibold text-slate-800">标题 <span class="text-red-500">*</span></label>
                <input
                  id="help-title"
                  data-ai-field="help.title"
                  ref="titleInputRef"
                  v-model="draft.title"
                  type="text"
                  maxlength="200"
                  class="h-11 w-full rounded-lg border bg-white px-3 text-sm text-slate-900 outline-none placeholder:text-slate-400"
                  :class="fieldErrors.title ? 'border-red-400 ring-2 ring-red-100' : 'border-slate-200 focus:border-blue-400 focus:ring-2 focus:ring-blue-100'"
                  placeholder="请输入标题"
                  :disabled="saving"
                  :aria-invalid="Boolean(fieldErrors.title)"
                  :aria-describedby="titleDescribedBy"
                />
                <HelpTitleSuggestions
                  v-if="!editing"
                  id="help-title-suggestions"
                  :keyword="draft.title"
                />
                <p v-if="fieldErrors.title" id="help-title-error" class="mt-1.5 text-xs text-red-600">{{ fieldErrors.title }}</p>
              </div>

              <div class="min-w-0">
                <label for="help-category" class="mb-2 block text-sm font-semibold text-slate-800">分类</label>
                <PlatformSearchSelect
                  v-model="draft.categoryId"
                  input-id="help-category"
                  data-ai-field="help.category"
                  :options="categoryOptions"
                  aria-label="分类"
                  placeholder="请选择分类"
                  search-placeholder="搜索分类"
                  empty-text="暂无匹配分类"
                  :disabled="saving"
                />
              </div>

              <div v-if="!fieldsOnly" id="help-form-helper-slot" class="min-w-0" />
              <Teleport defer :to="fieldsOnly ? '#help-helper-editor' : '#help-form-helper-slot'">
                <div class="min-w-0">
                  <label v-if="!fieldsOnly" for="help-helper" class="mb-2 block text-sm font-semibold text-slate-800">帮助负责人 <span class="text-red-500">*</span></label>
                  <div class="relative w-full">
                    <PlatformEmployeePicker
                      input-id="help-helper"
                      data-ai-field="help.helper"
                      :model-value="draft.helperUserId"
                      :employees="employees"
                      :selected-employee="selectedEmployee"
                      :loading="employeeLoading"
                      :disabled="saving"
                      :invalid="Boolean(fieldErrors.helperUserId || directoryError)"
                      @update:model-value="handleEmployeeChange"
                      @search="queueEmployeeDirectorySearch"
                    />
                  </div>
                  <p v-if="fieldErrors.helperUserId" class="mt-1.5 text-xs text-red-600">{{ fieldErrors.helperUserId }}</p>
                  <div v-if="directoryError" class="mt-2 flex items-center gap-2 text-xs text-red-600">
                    <span>{{ directoryError }}</span>
                    <button type="button" class="font-semibold text-blue-600 hover:text-blue-700" :disabled="employeeLoading" @click="loadEmployeeDirectory('')">重新加载</button>
                  </div>
                </div>
              </Teleport>

              <div class="min-w-0">
                <label for="help-expected-resolution-date" class="mb-2 block text-sm font-semibold text-slate-800">期望解决时间</label>
                <input
                  id="help-expected-resolution-date"
                  data-ai-field="help.expected-resolution-date"
                  v-model="draft.expectedResolutionDate"
                  type="date"
                  class="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                  :disabled="saving"
                  autocomplete="off"
                  @click="openDatePicker"
                  @keydown="handleDatePickerKeydown"
                />
              </div>

              <div v-if="!fieldsOnly" id="help-form-collaborators-slot" class="min-w-0 md:col-span-3" />
              <Teleport defer :to="fieldsOnly ? '#help-collaborators-editor' : '#help-form-collaborators-slot'">
                <div class="min-w-0">
                  <label v-if="!fieldsOnly" for="help-collaborators" class="mb-2 block text-sm font-semibold text-slate-800">协助人</label>
                  <HelpEmployeeMultiPicker
                    input-id="help-collaborators"
                    data-ai-field="help.collaborators"
                    :model-value="draft.collaboratorUserIds"
                    :locked-values="draft.helperUserId ? [draft.helperUserId] : []"
                    :employees="employees"
                    :selected-employees="selectedCollaboratorEmployees"
                    :loading="employeeLoading"
                    :disabled="saving"
                    :invalid="Boolean(directoryError)"
                    @update:model-value="handleCollaboratorChange"
                    @search="queueEmployeeDirectorySearch"
                  />
                </div>
              </Teleport>
            </div>

            <PlatformVideoAttachmentField
              data-ai-field="help.video-attachment"
              :model-value="pendingVideoFile"
              :existing-attachments="existingVideoAttachments"
              :disabled="saving"
              :uploading="videoAttachmentUploading"
              :error="videoAttachmentError"
              @update:model-value="handleVideoFileChange"
              @dismiss-error="dismissVideoAttachmentError"
              @remove-existing="handleVideoAttachmentRemove"
              @invalid="handleVideoAttachmentInvalid"
            />

            <div :class="drawer ? 'md:flex md:min-h-0 md:flex-1 md:flex-col' : ''">
              <div class="mb-2 flex shrink-0 items-center justify-between gap-3">
                <label class="block text-sm font-semibold text-slate-800">详情 <span class="text-red-500">*</span></label>
              </div>
              <RichTextEditor v-model="draft.detailHtml" data-ai-field="help.detail" :fill-height="drawer" :invalid="Boolean(fieldErrors.detailHtml)" :disabled="saving" placeholder="请输入求助详情" />
              <p v-if="fieldErrors.detailHtml" class="mt-1.5 shrink-0 text-xs text-red-600">{{ fieldErrors.detailHtml }}</p>
            </div>

          </div>

          <footer
            v-if="!fieldsOnly"
            class="flex shrink-0 items-center justify-center gap-2 border-t border-slate-100 bg-slate-50 px-5 py-4 sm:px-7"
            :class="modal ? 'sticky bottom-0 z-20' : ''"
          >
            <button type="submit" data-ai-action="help.form.submit" class="inline-flex h-10 min-w-[112px] items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-blue-300" :disabled="saving || employeeLoading || Boolean(videoAttachmentError)">
              <LoaderCircle v-if="saving" class="h-4 w-4 animate-spin" />
              <Save v-else class="h-4 w-4" />
              {{ saving ? "保存中..." : editing ? "保存修改" : "发起求助" }}
            </button>
            <button type="button" data-ai-action="help.form.cancel" class="inline-flex h-10 items-center justify-center rounded-lg border border-slate-200 bg-white px-5 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50" :disabled="saving" @click="requestCancel">取消</button>
          </footer>
        </form>
      </section>
    </div>
  </Teleport>
</template>
