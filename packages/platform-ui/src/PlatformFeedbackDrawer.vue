<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { AlertTriangle, LoaderCircle, MessageSquareText, Save, X } from "@lucide/vue";
import { createPlatformApiClient } from "./api-client.js";
import { backdropDismiss as vBackdropDismiss } from "./backdrop-dismiss.js";
import { normalizePlatformFeedbackContext } from "./feedback-source.js";
import PlatformEmployeePicker from "./PlatformEmployeePicker.vue";
import PlatformFeedbackTitleSuggestions from "./PlatformFeedbackTitleSuggestions.vue";
import PlatformRichTextEditor from "./PlatformRichTextEditor.vue";
import PlatformSearchSelect from "./PlatformSearchSelect.vue";
import PlatformRecentSelections from "./PlatformRecentSelections.vue";
import { useFeedbackRecentSelections } from "./feedback-recent-selections.js";
import PlatformVideoAttachmentField from "./PlatformVideoAttachmentField.vue";
import { richTextToPlainText, sanitizeRichHtml } from "./platform-rich-text.js";
import { createPlatformSessionStore } from "./session-store.js";

const props = defineProps({
  open: { type: Boolean, default: false },
  appId: { type: String, default: "" },
  sourceId: { type: String, default: "" },
  sourceTypeLabel: { type: String, default: "" },
  sourceLabel: { type: String, default: "" },
  initialTitle: { type: String, default: "" },
  titleHint: { type: String, default: "" },
  zIndex: { type: [Number, String], default: 1000 },
});

const emit = defineEmits(["update:open", "created"]);

const apiBaseUrl = typeof window === "undefined" ? "" : window.location.origin;
const sessionStore = createPlatformSessionStore({ apiBaseUrl });
const { apiGet, apiPatch, apiPost, apiUpload } = createPlatformApiClient({
  apiBaseUrl,
  sessionStore,
  defaultTimeoutMs: 60_000,
});
const EMPLOYEE_SEARCH_LIMIT = 20;
const recent = useFeedbackRecentSelections(apiGet);

const draft = ref({
  title: "",
  categoryId: "",
  detailHtml: "",
  assigneeUserId: "",
  expectedCompletionDate: "",
});
const pendingVideoFile = ref(null);
const videoAttachmentError = ref("");
const videoAttachmentUploading = ref(false);
const partialSavePending = ref(false);
// Persist the proposal before uploading its optional binary attachment so a
// failed upload can be retried without creating a duplicate proposal.
const persistedItemId = ref("");
const employees = ref([]);
const categories = ref([]);
const employeeFallback = ref(null);
const orgRevision = ref("");
const loading = ref(false);
const categoryLoading = ref(false);
const initialLoading = ref(false);
const saving = ref(false);
const saveCompleted = ref(false);
const submissionSourceContext = ref({ appId: "", sourceId: "" });
const errorMessage = ref("");
const directoryError = ref("");
const categoryError = ref("");
const fieldErrors = ref({ title: "", categoryId: "", detailHtml: "", assigneeUserId: "", expectedCompletionDate: "" });
const desktopViewport = window.matchMedia("(min-width: 768px)");
const expectedCompletionDateRequired = ref(desktopViewport.matches);
const initialDraftSnapshot = ref({
  title: "",
  categoryId: "",
  detailHtml: "",
  assigneeUserId: "",
  expectedCompletionDate: "",
  videoAttachment: "",
});
const discardConfirmOpen = ref(false);
const dialogRef = ref(null);
const discardDialogRef = ref(null);
const discardContinueButtonRef = ref(null);
const discardConfirmButtonRef = ref(null);
const titleInputRef = ref(null);
let previousFocus = null;
let discardTriggerElement = null;
let loadSequence = 0;
let previousBodyOverflow = "";
let directoryTimer = null;

const FOCUSABLE_SELECTOR = [
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  "[tabindex]:not([tabindex=\"-1\"])",
  "[contenteditable=\"true\"]",
].join(",");

const isOpen = computed(() => Boolean(props.open));
const selectedEmployee = computed(() => (
  employees.value.find((employee) => employee.userId === draft.value.assigneeUserId)
  || (employeeFallback.value?.userId === draft.value.assigneeUserId ? employeeFallback.value : null)
));
const categoryOptions = computed(() => categories.value.map((category) => ({
  value: String(category.id),
  label: category.name,
})));
const titleDescribedBy = computed(() => [
  fieldErrors.value.title ? "platform-feedback-title-error" : "",
  props.titleHint ? "platform-feedback-title-hint" : "",
  "platform-feedback-title-suggestions",
].filter(Boolean).join(" "));
const categoryDescribedBy = computed(() => [
  fieldErrors.value.categoryId ? "platform-feedback-category-required-error" : "",
  categoryError.value ? "platform-feedback-category-error" : "",
].filter(Boolean).join(" ") || undefined);
const visibleSourceTypeLabel = computed(() => String(props.sourceTypeLabel || "关联内容").trim() || "关联内容");
const visibleSourceLabel = computed(() => String(props.sourceLabel || "").trim());
const childMenuZIndex = computed(() => {
  const drawerZIndex = Number(props.zIndex);
  return Number.isFinite(drawerZIndex) ? Math.trunc(drawerZIndex) + 1 : 1300;
});
function draftSnapshot() {
  return {
    title: String(draft.value.title || "").trim(),
    categoryId: String(draft.value.categoryId || "").trim(),
    detailHtml: sanitizeRichHtml(draft.value.detailHtml),
    assigneeUserId: String(draft.value.assigneeUserId || "").trim(),
    expectedCompletionDate: String(draft.value.expectedCompletionDate || "").trim(),
    videoAttachment: pendingVideoFile.value
      ? `${pendingVideoFile.value.name}:${pendingVideoFile.value.size}:${pendingVideoFile.value.lastModified}`
      : "",
  };
}

const hasUnsavedChanges = computed(() => {
  const current = draftSnapshot();
  const initial = initialDraftSnapshot.value;
  return current.title !== initial.title
    || current.categoryId !== initial.categoryId
    || current.detailHtml !== initial.detailHtml
    || current.assigneeUserId !== initial.assigneeUserId
    || current.expectedCompletionDate !== initial.expectedCompletionDate
    || current.videoAttachment !== initial.videoAttachment;
});

function resetForm() {
  draft.value = {
    title: "",
    categoryId: "",
    detailHtml: "",
    assigneeUserId: "",
    expectedCompletionDate: "",
  };
  pendingVideoFile.value = null;
  videoAttachmentError.value = "";
  videoAttachmentUploading.value = false;
  partialSavePending.value = false;
  persistedItemId.value = "";
  fieldErrors.value = { title: "", categoryId: "", detailHtml: "", assigneeUserId: "", expectedCompletionDate: "" };
  errorMessage.value = "";
  saveCompleted.value = false;
  directoryError.value = "";
  categoryError.value = "";
  employees.value = [];
  categories.value = [];
  employeeFallback.value = null;
  orgRevision.value = "";
  initialDraftSnapshot.value = draftSnapshot();
  discardConfirmOpen.value = false;
  discardTriggerElement = null;
}

function normalizeCategory(item = {}) {
  return {
    id: Number(item.id || 0),
    name: String(item.name || "").trim(),
  };
}

async function loadCategories() {
  categoryLoading.value = true;
  categoryError.value = "";
  try {
    const data = await apiGet("/api/feedback/categories");
    if (!isOpen.value) return;
    categories.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeCategory)
      .filter((category) => category.id && category.name);
  } catch (error) {
    if (!isOpen.value) return;
    categories.value = [];
    categoryError.value = error instanceof Error ? error.message : "分类加载失败";
  } finally {
    categoryLoading.value = false;
  }
}

function normalizeEmployee(item = {}) {
  const userId = String(item.userId ?? item.user_id ?? item.id ?? "").trim();
  const name = String(item.name ?? item.rawName ?? userId).trim() || userId;
  const departments = Array.isArray(item.departments) ? item.departments : [];
  const departmentText = departments
    .map((department) => String(department?.name ?? department?.id ?? "").trim())
    .filter(Boolean)
    .join(" / ");
  return {
    userId,
    name,
    departmentText: departmentText || "未分配部门",
  };
}

async function loadDirectory(keyword = "") {
  const sequence = ++loadSequence;
  loading.value = true;
  directoryError.value = "";
  try {
    const data = await apiGet("/api/feedback/directory/employees", {
      keyword: String(keyword || "").trim(),
      limit: EMPLOYEE_SEARCH_LIMIT,
      offset: 0,
    });
    if (sequence !== loadSequence) return;
    employees.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeEmployee)
      .filter((employee) => employee.userId)
      .slice(0, EMPLOYEE_SEARCH_LIMIT);
    orgRevision.value = String(data?.orgRevision ?? "").trim();
    if (!orgRevision.value) directoryError.value = "人员目录版本不可用，请刷新后重试";
  } catch (error) {
    if (sequence !== loadSequence) return;
    employees.value = [];
    directoryError.value = error instanceof Error ? error.message : "人员目录加载失败";
  } finally {
    if (sequence === loadSequence) loading.value = false;
  }
}

function queueDirectorySearch(keyword = "", options = {}) {
  window.clearTimeout(directoryTimer);
  loading.value = true;
  directoryError.value = "";
  const normalizedKeyword = String(keyword || "").trim();
  if (options?.immediate) {
    directoryTimer = null;
    loadDirectory(normalizedKeyword);
    return;
  }
  directoryTimer = window.setTimeout(() => {
    directoryTimer = null;
    loadDirectory(normalizedKeyword);
  }, 180);
}

function handleEmployeeChange(userId) {
  const normalizedUserId = String(userId || "").trim();
  draft.value.assigneeUserId = normalizedUserId;
  const employee = employees.value.find((item) => item.userId === normalizedUserId);
  employeeFallback.value = normalizedUserId
    ? employee || (employeeFallback.value?.userId === normalizedUserId ? employeeFallback.value : null)
    : null;
  fieldErrors.value.assigneeUserId = "";
}

function selectRecentAssignee(option) {
  if (saving.value) return;
  employeeFallback.value = normalizeEmployee(option.employee);
  handleEmployeeChange(option.value);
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

async function uploadVideoAttachment(itemId, file) {
  const formData = new FormData();
  formData.append("file", file, file.name);
  formData.append("attachmentType", "video");
  return apiUpload(`/api/feedback/items/${itemId}/attachments`, formData);
}

function validate() {
  fieldErrors.value = {
    title: draft.value.title.trim() ? "" : "请输入标题",
    categoryId: draft.value.categoryId ? "" : "请选择分类",
    detailHtml: richTextToPlainText(draft.value.detailHtml) ? "" : "请输入详情",
    assigneeUserId: draft.value.assigneeUserId ? "" : "请选择负责人",
    expectedCompletionDate: expectedCompletionDateRequired.value && !draft.value.expectedCompletionDate
      ? "请选择期望完成时间" : "",
  };
  if (!orgRevision.value && !directoryError.value) {
    directoryError.value = "人员目录版本不可用，请刷新后重试";
  }
  return !Object.values(fieldErrors.value).some(Boolean)
    && Boolean(orgRevision.value)
    && !loading.value
    && !directoryError.value
    && !videoAttachmentError.value;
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

function handleViewportChange(event) {
  expectedCompletionDateRequired.value = event.matches;
  if (!event.matches) fieldErrors.value.expectedCompletionDate = "";
}

function handleDatePickerKeydown(event) {
  if (!["Enter", " "].includes(event.key)) return;
  if (showDatePicker(event.currentTarget)) event.preventDefault();
}

async function save() {
  if (saving.value || saveCompleted.value || !validate()) return;
  const targetItemId = String(persistedItemId.value || "").trim();
  saving.value = true;
  errorMessage.value = "";
  try {
    const data = targetItemId
      ? await apiPatch(`/api/feedback/items/${targetItemId}`, {
        title: draft.value.title.trim(),
        categoryId: draft.value.categoryId || "",
        detailHtml: sanitizeRichHtml(draft.value.detailHtml),
        assigneeUserId: draft.value.assigneeUserId,
        expectedCompletionDate: draft.value.expectedCompletionDate,
        orgRevision: orgRevision.value,
      })
      : await apiPost("/api/feedback/items", {
        title: draft.value.title.trim(),
        categoryId: draft.value.categoryId || "",
        detailHtml: sanitizeRichHtml(draft.value.detailHtml),
        assigneeUserId: draft.value.assigneeUserId,
        expectedCompletionDate: draft.value.expectedCompletionDate,
        orgRevision: orgRevision.value,
        ...submissionSourceContext.value,
      });
    const item = data?.item;
    if (!item?.id) throw new Error("保存结果格式错误");
    persistedItemId.value = String(item.id);
    initialDraftSnapshot.value = {
      ...draftSnapshot(),
      videoAttachment: "",
    };
    if (pendingVideoFile.value) {
      partialSavePending.value = true;
      videoAttachmentUploading.value = true;
      try {
        const uploadResult = await uploadVideoAttachment(item.id, pendingVideoFile.value);
        if (!uploadResult?.item?.id) throw new Error("视频附件上传结果格式错误");
        pendingVideoFile.value = null;
        videoAttachmentError.value = "";
        partialSavePending.value = false;
      } finally {
        videoAttachmentUploading.value = false;
      }
    }
    partialSavePending.value = false;
    saveCompleted.value = true;
    emit("created", item);
    closeDrawer({ force: true });
  } catch (error) {
    if (error?.code === "ORG_REVISION_CONFLICT") {
      draft.value.assigneeUserId = "";
      employeeFallback.value = null;
      await loadDirectory();
      errorMessage.value = "公司人员目录已更新，请重新选择负责人后再保存。";
    } else if (partialSavePending.value) {
      errorMessage.value = "提议内容已保存，但视频附件上传失败。请点击保存重试，或移除待上传视频后再次保存。";
    } else if (error?.code === "CROSS_ORIGIN_WRITE_BLOCKED") {
      errorMessage.value = "请求未通过安全校验，请重试；如仍失败请刷新页面。";
    } else {
      errorMessage.value = error instanceof Error ? error.message : "保存失败";
    }
  } finally {
    saving.value = false;
  }
}

function closeDrawer({ force = false } = {}) {
  if (saving.value && !force) return;
  discardConfirmOpen.value = false;
  discardTriggerElement = null;
  emit("update:open", false);
}

function requestClose() {
  if (saving.value || discardConfirmOpen.value) return;
  if (!hasUnsavedChanges.value) {
    closeDrawer();
    return;
  }
  discardTriggerElement = document.activeElement;
  discardConfirmOpen.value = true;
  nextTick(() => discardContinueButtonRef.value?.focus?.());
}

function continueEditing() {
  discardConfirmOpen.value = false;
  const focusTarget = discardTriggerElement;
  discardTriggerElement = null;
  nextTick(() => {
    if (focusTarget?.isConnected && dialogRef.value?.contains(focusTarget)) {
      focusTarget.focus?.();
    } else {
      dialogRef.value?.focus?.();
    }
  });
}

function confirmDiscard() {
  if (saving.value) return;
  discardConfirmOpen.value = false;
  discardTriggerElement = null;
  closeDrawer();
}

function handleKeydown(event) {
  if (!isOpen.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    if (discardConfirmOpen.value) {
      continueEditing();
    } else {
      requestClose();
    }
    return;
  }
  if (event.key !== "Tab" || !dialogRef.value) return;
  const focusContainer = discardConfirmOpen.value ? discardDialogRef.value : dialogRef.value;
  const focusable = [...(focusContainer?.querySelectorAll(FOCUSABLE_SELECTOR) || [])]
    .filter((element) => element.getClientRects().length > 0);
  if (!focusable.length) {
    event.preventDefault();
    focusContainer?.focus?.();
    return;
  }
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const focusInsideContainer = focusContainer?.contains(document.activeElement);
  if (event.shiftKey && (document.activeElement === first || !focusInsideContainer)) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !focusInsideContainer)) {
    event.preventDefault();
    first.focus();
  }
}

async function prepareOverlay() {
  previousFocus = document.activeElement;
  previousBodyOverflow = document.body.style.overflow;
  document.body.style.overflow = "hidden";
  window.addEventListener("keydown", handleKeydown);
  await nextTick();
  titleInputRef.value?.focus?.();
}

function cleanupOverlay() {
  window.removeEventListener("keydown", handleKeydown);
  document.body.style.overflow = previousBodyOverflow;
  const focusTarget = previousFocus;
  previousFocus = null;
  window.setTimeout(() => {
    if (focusTarget?.isConnected) focusTarget.focus?.();
  }, 0);
}

watch(() => props.open, async (open, wasOpen) => {
  if (open && !wasOpen) {
    resetForm();
    recent.load();
    draft.value.title = String(props.initialTitle || "").trim().slice(0, 200);
    submissionSourceContext.value = normalizePlatformFeedbackContext({
      appId: props.appId,
      sourceId: props.sourceId,
    });
    initialDraftSnapshot.value = draftSnapshot();
    initialLoading.value = true;
    await prepareOverlay();
    await Promise.all([loadDirectory(), loadCategories()]);
    if (!isOpen.value) return;
    initialLoading.value = false;
    await nextTick();
    titleInputRef.value?.focus?.();
  } else if (!open && wasOpen) {
    recent.reset();
    initialLoading.value = false;
    loadSequence += 1;
    window.clearTimeout(directoryTimer);
    directoryTimer = null;
    cleanupOverlay();
  }
});

watch(() => draft.value.title, (title) => {
  if (title.trim()) fieldErrors.value.title = "";
});
watch(() => draft.value.categoryId, (categoryId) => {
  if (categoryId) fieldErrors.value.categoryId = "";
});
watch(() => draft.value.detailHtml, (detailHtml) => {
  if (richTextToPlainText(detailHtml)) fieldErrors.value.detailHtml = "";
});
watch(() => draft.value.expectedCompletionDate, (value) => {
  if (value) fieldErrors.value.expectedCompletionDate = "";
});

onMounted(() => desktopViewport.addEventListener("change", handleViewportChange));

onBeforeUnmount(() => {
  desktopViewport.removeEventListener("change", handleViewportChange);
  loadSequence += 1;
  window.clearTimeout(directoryTimer);
  if (isOpen.value) cleanupOverlay();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="platform-feedback-drawer-root"
      :style="{ zIndex: String(zIndex || 1000) }"
    >
      <div
        class="platform-feedback-drawer-backdrop"
        aria-hidden="true"
        v-backdrop-dismiss="requestClose"
      />
      <section
        ref="dialogRef"
        class="platform-feedback-drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="platform-feedback-drawer-title"
        :aria-busy="initialLoading || loading || categoryLoading || saving || videoAttachmentUploading ? 'true' : undefined"
        data-feedback-drawer-panel
        tabindex="-1"
        @click.stop
      >
        <header class="platform-feedback-drawer-header">
          <div class="platform-feedback-drawer-heading">
            <span class="platform-feedback-drawer-icon"><MessageSquareText :size="20" aria-hidden="true" /></span>
            <div>
              <h2 id="platform-feedback-drawer-title">我要提议</h2>
              <p>填写内容并指定跟进负责人</p>
            </div>
          </div>
          <button
            type="button"
            class="platform-feedback-drawer-close"
            title="关闭"
            aria-label="关闭我要提议"
            :disabled="saving"
            @click="requestClose"
          >
            <X :size="18" />
          </button>
        </header>

        <div v-if="initialLoading" class="platform-feedback-form-loading" role="status">
          <LoaderCircle :size="16" class="platform-feedback-spin" aria-hidden="true" />
          正在加载表单...
        </div>

        <form v-else :novalidate="expectedCompletionDateRequired" class="platform-feedback-drawer-form" @submit.prevent="save">
          <div v-if="errorMessage" class="platform-feedback-drawer-error" role="alert">{{ errorMessage }}</div>

          <div class="platform-feedback-drawer-body">
            <div v-if="visibleSourceLabel" class="platform-feedback-source-context" role="note">
              <span>{{ visibleSourceTypeLabel }}</span>
              <strong :title="visibleSourceLabel">{{ visibleSourceLabel }}</strong>
            </div>
            <div class="platform-feedback-fields-grid">
              <div class="platform-feedback-field platform-feedback-title-field">
                <label for="platform-feedback-title">标题 <span>*</span></label>
                <input
                  id="platform-feedback-title"
                  ref="titleInputRef"
                  v-model="draft.title"
                  type="text"
                  maxlength="200"
                  placeholder="请输入标题"
                  :disabled="saving"
                  :aria-invalid="Boolean(fieldErrors.title)"
                  :aria-describedby="titleDescribedBy"
                />
                <p
                  v-if="titleHint"
                  id="platform-feedback-title-hint"
                  class="platform-feedback-field-hint"
                >{{ titleHint }}</p>
                <PlatformFeedbackTitleSuggestions
                  id="platform-feedback-title-suggestions"
                  :keyword="draft.title"
                  :request="apiGet"
                />
                <p v-if="fieldErrors.title" id="platform-feedback-title-error" class="platform-feedback-field-error">{{ fieldErrors.title }}</p>
              </div>

            <div class="platform-feedback-field">
              <label for="platform-feedback-category">分类 <span>*</span></label>
              <PlatformSearchSelect
                v-model="draft.categoryId"
                input-id="platform-feedback-category"
                :options="categoryOptions"
                aria-label="分类"
                placeholder="请选择分类"
                search-placeholder="搜索分类"
                empty-text="暂无匹配分类"
                loading-text="正在加载分类..."
                :loading="categoryLoading"
                :disabled="saving || categoryLoading"
                :invalid="Boolean(fieldErrors.categoryId || categoryError)"
                :required="true"
                :aria-describedby="categoryDescribedBy"
                :menu-z-index="childMenuZIndex"
              />
              <p v-if="fieldErrors.categoryId" id="platform-feedback-category-required-error" class="platform-feedback-field-error">{{ fieldErrors.categoryId }}</p>
              <p v-if="categoryError" id="platform-feedback-category-error" class="platform-feedback-field-error">{{ categoryError }}</p>
              <PlatformRecentSelections
                label="分类" :items="recent.categories.value" :model-value="draft.categoryId"
                :loading="recent.loading.value" :error="recent.error.value" :disabled="saving || categoryLoading"
                @select="draft.categoryId = $event.value" @retry="recent.load"
              />
            </div>

            <div class="platform-feedback-field">
              <label for="platform-feedback-assignee">负责人 <span>*</span></label>
              <PlatformEmployeePicker
                input-id="platform-feedback-assignee"
                :model-value="draft.assigneeUserId"
                :employees="employees"
                :selected-employee="selectedEmployee"
                :loading="loading"
                :disabled="saving"
                :invalid="Boolean(fieldErrors.assigneeUserId || directoryError)"
                @update:model-value="handleEmployeeChange"
                @search="queueDirectorySearch"
              />
              <p v-if="fieldErrors.assigneeUserId" id="platform-feedback-assignee-error" class="platform-feedback-field-error">{{ fieldErrors.assigneeUserId }}</p>
              <PlatformRecentSelections
                label="负责人" :items="recent.assignees.value" :model-value="draft.assigneeUserId"
                :loading="recent.loading.value" :error="recent.error.value" :disabled="saving"
                @select="selectRecentAssignee" @retry="recent.load"
              />
              <div v-if="directoryError" class="platform-feedback-directory-error" role="alert">
                <span>{{ directoryError }}</span>
                <button type="button" :disabled="saving || loading" @click="queueDirectorySearch('', { immediate: true })">重新加载</button>
              </div>
            </div>

            <div class="platform-feedback-field">
              <label for="platform-feedback-date">期望完成时间 <span v-if="expectedCompletionDateRequired" aria-hidden="true">*</span></label>
              <div class="platform-feedback-date-input">
                <input
                  id="platform-feedback-date"
                  v-model="draft.expectedCompletionDate"
                  type="date"
                  :disabled="saving"
                  :required="expectedCompletionDateRequired"
                  :aria-invalid="Boolean(fieldErrors.expectedCompletionDate)"
                  :aria-describedby="fieldErrors.expectedCompletionDate ? 'platform-feedback-date-error' : undefined"
                  @click="openDatePicker"
                  @keydown="handleDatePickerKeydown"
                />
              </div>
              <p v-if="fieldErrors.expectedCompletionDate" id="platform-feedback-date-error" class="platform-feedback-field-error" role="alert">{{ fieldErrors.expectedCompletionDate }}</p>
            </div>
            </div>

            <PlatformVideoAttachmentField
              id="platform-feedback-video"
              :model-value="pendingVideoFile"
              :disabled="saving"
              :uploading="videoAttachmentUploading"
              :error="videoAttachmentError"
              @update:model-value="handleVideoFileChange"
              @dismiss-error="dismissVideoAttachmentError"
              @invalid="handleVideoAttachmentInvalid"
            />

            <div class="platform-feedback-field platform-feedback-detail-field">
              <label for="platform-feedback-detail">详情 <span>*</span></label>
              <PlatformRichTextEditor
                class="platform-feedback-detail-editor"
                editor-id="platform-feedback-detail"
                v-model="draft.detailHtml"
                :show-toolbar="false"
                :show-paste-button="true"
                :invalid="Boolean(fieldErrors.detailHtml)"
                :disabled="saving"
                aria-label="详情"
                :aria-describedby="fieldErrors.detailHtml ? 'platform-feedback-detail-error' : undefined"
                placeholder="请输入提议详情"
              />
              <p v-if="fieldErrors.detailHtml" id="platform-feedback-detail-error" class="platform-feedback-field-error">{{ fieldErrors.detailHtml }}</p>
            </div>
          </div>

          <footer class="platform-feedback-drawer-footer">
            <button
              type="submit"
              class="platform-feedback-primary-button"
              data-ai-action="feedback.proposal.submit"
              :disabled="saving || videoAttachmentUploading || loading || categoryLoading || Boolean(directoryError) || Boolean(categoryError) || Boolean(videoAttachmentError)"
            >
              <LoaderCircle v-if="saving" :size="16" class="platform-feedback-spin" />
              <Save v-else :size="16" aria-hidden="true" />
              {{ saving ? "保存中..." : "保存" }}
            </button>
            <button type="button" class="platform-feedback-secondary-button" data-ai-action="feedback.proposal.cancel" :disabled="saving" @click="requestClose">取消</button>
          </footer>
        </form>

        <div
          v-if="discardConfirmOpen"
          class="platform-feedback-discard-overlay"
          v-backdrop-dismiss="continueEditing"
        >
          <section
            ref="discardDialogRef"
            class="platform-feedback-discard-dialog"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="platform-feedback-discard-title"
            aria-describedby="platform-feedback-discard-message"
            tabindex="-1"
            @click.stop
          >
            <div class="platform-feedback-discard-content">
              <span class="platform-feedback-discard-icon" aria-hidden="true"><AlertTriangle :size="18" /></span>
              <div>
                <h3 id="platform-feedback-discard-title">{{ partialSavePending ? "退出当前编辑？" : "放弃未保存内容？" }}</h3>
                <p id="platform-feedback-discard-message">
                  {{ partialSavePending
                    ? "已成功保存的提议内容会保留；此后未保存的修改或未完成的视频附件变更不会保留。"
                    : "当前填写的内容尚未保存，退出后将不会保留。" }}
                </p>
              </div>
            </div>
            <div class="platform-feedback-discard-actions">
              <button
                ref="discardContinueButtonRef"
                type="button"
                class="platform-feedback-secondary-button"
                @click="continueEditing"
              >
                继续编辑
              </button>
              <button
                ref="discardConfirmButtonRef"
                type="button"
                class="platform-feedback-discard-confirm-button"
                @click="confirmDiscard"
              >
                {{ partialSavePending ? "退出" : "放弃退出" }}
              </button>
            </div>
          </section>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<style scoped>
.platform-feedback-drawer-root {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  justify-content: flex-end;
}

.platform-feedback-drawer-backdrop {
  position: absolute;
  inset: 0;
  background: rgba(0, 0, 0, 0.3);
}

.platform-feedback-drawer-panel {
  position: relative;
  display: flex;
  width: 50vw;
  height: 100vh;
  height: 100dvh;
  flex-direction: column;
  background: #f8fafc;
  box-shadow: 0 25px 50px -12px rgba(15, 23, 42, 0.25);
  animation: platform-feedback-drawer-in 260ms cubic-bezier(0.16, 1, 0.3, 1);
}

.platform-feedback-form-loading {
  display: flex;
  min-height: 300px;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #94a3b8;
  font-size: 14px;
}

.platform-feedback-discard-overlay {
  position: absolute;
  z-index: 2;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(248, 250, 252, 0.78);
  backdrop-filter: blur(2px);
}

.platform-feedback-discard-dialog {
  width: min(390px, 100%);
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  background: #fff;
  box-shadow: 0 20px 45px rgba(15, 23, 42, 0.18);
}

.platform-feedback-discard-content {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  border-bottom: 1px solid #f1f5f9;
  padding: 18px 20px 16px;
}

.platform-feedback-discard-icon {
  display: inline-flex;
  height: 34px;
  width: 34px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #fff7ed;
  color: #ea580c;
}

.platform-feedback-discard-content h3 {
  margin: 0;
  color: #0f172a;
  font-size: 15px;
  font-weight: 700;
  line-height: 1.35;
}

.platform-feedback-discard-content p {
  margin: 6px 0 0;
  color: #64748b;
  font-size: 13px;
  line-height: 1.6;
}

.platform-feedback-discard-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 20px 16px;
}

.platform-feedback-discard-confirm-button {
  display: inline-flex;
  height: 40px;
  align-items: center;
  justify-content: center;
  border: 1px solid #dc2626;
  border-radius: 7px;
  background: #dc2626;
  color: #fff;
  cursor: pointer;
  font: inherit;
  font-size: 14px;
  font-weight: 650;
  padding: 0 16px;
}

.platform-feedback-discard-confirm-button:hover,
.platform-feedback-discard-confirm-button:focus-visible {
  border-color: #b91c1c;
  background: #b91c1c;
}

.platform-feedback-drawer-header {
  display: flex;
  min-height: 93px;
  flex-shrink: 0;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  border-bottom: 1px solid #f1f5f9;
  background: #fff;
  padding: 20px 24px;
  box-shadow: 0 4px 20px -8px rgba(0, 0, 0, 0.05);
}

.platform-feedback-drawer-heading {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 12px;
}

.platform-feedback-drawer-icon {
  display: inline-flex;
  height: 40px;
  width: 40px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: #eff6ff;
  color: #2563eb;
}

.platform-feedback-drawer-heading h2 {
  margin: 0;
  color: #0f172a;
  font-size: 18px;
  font-weight: 700;
  line-height: 1.25;
}

.platform-feedback-drawer-heading p {
  margin: 4px 0 0;
  color: #64748b;
  font-size: 14px;
}

.platform-feedback-drawer-close,
.platform-feedback-secondary-button,
.platform-feedback-primary-button {
  font: inherit;
}

.platform-feedback-drawer-close {
  display: inline-flex;
  height: 36px;
  width: 36px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: #64748b;
  cursor: pointer;
}

.platform-feedback-drawer-close:hover,
.platform-feedback-drawer-close:focus-visible {
  background: #f1f5f9;
  color: #0f172a;
}

.platform-feedback-drawer-close:disabled,
.platform-feedback-secondary-button:disabled,
.platform-feedback-primary-button:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.platform-feedback-drawer-form {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  overflow: hidden;
}

.platform-feedback-drawer-body {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 24px;
  overflow: hidden;
  padding: 24px;
  scrollbar-width: none;
}

.platform-feedback-drawer-body::-webkit-scrollbar {
  display: none;
}

.platform-feedback-source-context {
  display: flex;
  min-height: 38px;
  flex-shrink: 0;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border: 1px solid #dbeafe;
  border-radius: 7px;
  background: #f8fbff;
  color: #475569;
  font-size: 13px;
  line-height: 20px;
}

.platform-feedback-source-context span {
  flex-shrink: 0;
  color: #64748b;
}

.platform-feedback-source-context strong {
  min-width: 0;
  overflow: hidden;
  color: #1e40af;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-feedback-fields-grid {
  display: grid;
  flex-shrink: 0;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-items: start;
  gap: 20px;
}

.platform-feedback-title-field {
  grid-column: 1 / -1;
}

.platform-feedback-field {
  min-width: 0;
}

.platform-feedback-field label {
  display: block;
  margin-bottom: 8px;
  color: #334155;
  font-size: 14px;
  font-weight: 650;
  line-height: 20px;
}

.platform-feedback-detail-field {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.platform-feedback-detail-field > label {
  flex-shrink: 0;
}

.platform-feedback-detail-editor,
.platform-feedback-detail-editor :deep(.platform-rich-editor) {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.platform-feedback-detail-editor :deep(.platform-rich-editor-toolbar) {
  flex-shrink: 0;
  justify-content: flex-end;
}

.platform-feedback-detail-editor :deep(.platform-rich-editor-content) {
  min-height: 0;
  max-height: none;
  flex: 1;
}

.platform-feedback-detail-heading {
  display: none;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}

.platform-feedback-detail-heading label {
  margin-bottom: 0;
}

.platform-feedback-paste-button {
  display: none;
  height: 32px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 6px;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  background: #fff;
  color: #475569;
  cursor: pointer;
  font: inherit;
  font-size: 12px;
  font-weight: 650;
  padding: 0 10px;
}

.platform-feedback-paste-button:hover,
.platform-feedback-paste-button:focus-visible {
  border-color: #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.platform-feedback-paste-button:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.platform-feedback-field label span {
  color: #dc2626;
}

.platform-feedback-field > input,
.platform-feedback-field > textarea,
.platform-feedback-date-input input {
  box-sizing: border-box;
  width: 100%;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  color: #0f172a;
  font: inherit;
  font-size: 14px;
  outline: 0;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.platform-feedback-field > input,
.platform-feedback-date-input input {
  height: 44px;
  padding: 0 12px;
}

.platform-feedback-field textarea {
  min-height: 170px;
  resize: vertical;
  padding: 12px;
  line-height: 1.6;
}

.platform-feedback-field > input:focus,
.platform-feedback-field > textarea:focus,
.platform-feedback-date-input input:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(147, 197, 253, 0.35);
}

.platform-feedback-field > input:disabled,
.platform-feedback-field > textarea:disabled,
.platform-feedback-date-input input:disabled {
  background: #f8fafc;
  cursor: not-allowed;
}

.platform-feedback-field > input[aria-invalid="true"],
.platform-feedback-field > textarea[aria-invalid="true"],
.platform-feedback-date-input input[aria-invalid="true"] {
  border-color: #f87171;
}

.platform-feedback-date-input {
  position: relative;
}

.platform-feedback-date-input input {
  cursor: pointer;
  padding-right: 12px;
}

#platform-feedback-date::-webkit-calendar-picker-indicator {
  display: none;
  -webkit-appearance: none;
}

.platform-feedback-field-error,
.platform-feedback-drawer-error,
.platform-feedback-directory-status {
  font-size: 13px;
}

.platform-feedback-field-error {
  margin: 6px 0 0;
  color: #dc2626;
}

.platform-feedback-field-hint {
  margin: 6px 0 0;
  color: #94a3b8;
  font-size: 12px;
  line-height: 18px;
}

.platform-feedback-drawer-error {
  border: 1px solid #fecaca;
  border-radius: 7px;
  background: #fef2f2;
  color: #b91c1c;
  padding: 10px 12px;
}

.platform-feedback-directory-error {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  color: #dc2626;
  font-size: 12px;
}

.platform-feedback-directory-error button {
  border: 0;
  background: transparent;
  color: #2563eb;
  cursor: pointer;
  font: inherit;
  font-weight: 650;
  padding: 0;
}

.platform-feedback-directory-error button:hover,
.platform-feedback-directory-error button:focus-visible {
  color: #1d4ed8;
  text-decoration: underline;
}

.platform-feedback-directory-error button:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.platform-feedback-drawer-footer {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border-top: 1px solid #f1f5f9;
  background: #f8fafc;
  padding: 16px 28px;
}

.platform-feedback-secondary-button,
.platform-feedback-primary-button {
  display: inline-flex;
  height: 40px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  border-radius: 8px;
  padding: 0 20px;
  cursor: pointer;
  font-size: 14px;
  font-weight: 650;
}

.platform-feedback-secondary-button {
  border: 1px solid #cbd5e1;
  background: #fff;
  color: #475569;
  font-weight: 500;
}

.platform-feedback-secondary-button:hover,
.platform-feedback-secondary-button:focus-visible {
  background: #f8fafc;
  color: #0f172a;
}

.platform-feedback-primary-button {
  min-width: 112px;
  border: 1px solid #2563eb;
  background: #2563eb;
  color: #fff;
}

.platform-feedback-primary-button:hover,
.platform-feedback-primary-button:focus-visible {
  border-color: #1d4ed8;
  background: #1d4ed8;
}

.platform-feedback-drawer-footer .platform-feedback-secondary-button {
  padding-right: 21px;
  padding-left: 21px;
}

.platform-feedback-spin {
  animation: platform-feedback-spin 0.9s linear infinite;
}

@keyframes platform-feedback-drawer-in {
  from { transform: translateX(100%); }
  to { transform: translateX(0); }
}

@media (max-width: 767px) {
  .platform-feedback-drawer-panel {
    width: 100vw;
    height: 100dvh;
    margin-block: 0;
    border-radius: 0;
  }

  .platform-feedback-drawer-body {
    display: block;
    overflow-y: auto;
    padding: 16px;
  }

  .platform-feedback-fields-grid {
    grid-template-columns: 1fr;
  }

  .platform-feedback-detail-field {
    display: block;
    margin-top: 24px;
  }

  .platform-feedback-detail-editor,
  .platform-feedback-detail-editor :deep(.platform-rich-editor) {
    display: block;
  }

  .platform-feedback-detail-editor :deep(.platform-rich-editor-content) {
    min-height: 260px;
    max-height: 52vh;
  }
}

@keyframes platform-feedback-spin {
  to { transform: rotate(360deg); }
}

@media (max-width: 640px) {
  .platform-feedback-drawer-header {
    min-height: 85px;
    padding-top: 16px;
    padding-right: 16px;
    padding-bottom: 16px;
    padding-left: 16px;
  }

  .platform-feedback-drawer-footer {
    padding-right: 20px;
    padding-left: 20px;
  }
}
</style>
