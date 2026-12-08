<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { ArrowRightLeft, Bell, CalendarDays, Lightbulb, ListChecks, MessageSquareText, MousePointer2, Paperclip, Plus, RefreshCw, Save, Send, Star, Trash2, UserRound, X } from "@lucide/vue";
import PlatformDetailDrawer from "./PlatformDetailDrawer.vue";
import PlatformEmployeePicker from "./PlatformEmployeePicker.vue";
import PlatformRichTextEditor from "./PlatformRichTextEditor.vue";
import PlatformVideoAttachmentField from "./PlatformVideoAttachmentField.vue";
import PlatformImagePreviewDialog from "./PlatformImagePreviewDialog.vue";
import PlatformFeedbackTaskDrawer from "./PlatformFeedbackTaskDrawer.vue";
import PlatformConfirmDialog from "./PlatformConfirmDialog.vue";
import PlatformSuggestionCommentDialog from "./PlatformSuggestionCommentDialog.vue";
import { sanitizeRichHtml, richTextToPlainText } from "./platform-rich-text.js";
import { PLATFORM_FEEDBACK_CREATED_EVENT } from "./feedback-source.js";
import "./software-suggestions.css";

const props = defineProps({
  appId: { type: String, required: true },
  title: { type: String, default: "本软件优化建议" },
  apiGet: { type: Function, required: true },
  apiPost: { type: Function, required: true },
  apiPatch: { type: Function, required: true },
  apiUpload: { type: Function, required: true },
  apiDelete: { type: Function, required: true },
  suspended: { type: Boolean, default: false },
});
const emit = defineEmits(["dirty-change", "busy-change", "request-leave"]);
const endpoint = computed(() => `/api/feedback/apps/${encodeURIComponent(props.appId)}/suggestions`);
const query = new URLSearchParams(window.location.search);
const keyword = ref(query.get("keyword") || "");
const scope = ref(["all", "mine", "following", "unread"].includes(query.get("view")) ? query.get("view") : "all");
const creator = ref(query.get("creator") || "");
const fromDate = ref(query.get("from") || "");
const toDate = ref(query.get("to") || "");
const unreadCount = ref(0);
const pendingVideo = ref(null);
const removeVideo = ref(false);
const videoError = ref("");
const previewSource = ref("");
const taskDrawerId = ref(0);
const taskDirty = ref(false);
const taskBusy = ref(false);
const taskButtonRef = ref(null);
const bodyRef = ref(null);
const followingBusy = ref(false);
let toastTimer;
let tableDrag;
let suppressTableClick = false;
let taskReturning = false;
const page = ref(Math.max(1, Number(query.get("page")) || 1));
const items = ref([]);
const total = ref(0);
const totalPages = ref(1);
const loading = ref(false);
const listError = ref("");
const notice = ref("");
const open = ref(false);
const mode = ref("view");
const item = ref(null);
const selectedId = ref(null);
const detailLoading = ref(false);
const saving = ref(false);
const deleting = ref(false);
const deleteTarget = ref(null);
const deleteError = ref("");
const tableRef = ref(null);
const actionError = ref("");
const fieldErrors = ref({});
const draft = ref({ title: "", detailHtml: "" });
const savedDraft = ref("");
const comment = ref("");
const commentOpen = ref(false);
const commentError = ref("");
const assignee = ref("");
const dueDate = ref("");
const employees = ref([]);
const selectedEmployee = ref(null);
const orgRevision = ref("");
const directoryLoading = ref(false);
const directoryError = ref("");
const titleInput = ref(null);
let listSequence = 0;
let detailSequence = 0;
let directorySequence = 0;
let searchTimer;
let employeeTimer;
let disposed = false;
let latestLocation = `${window.location.pathname}${window.location.search}`;
const tabs = [["all", "全部建议"], ["mine", "我提出的"], ["following", "我的关注"], ["unread", "未读提醒"]];
const existingVideos = computed(() => removeVideo.value ? [] : item.value?.attachments || []);
const busy = computed(() => saving.value || followingBusy.value || deleting.value || taskBusy.value);
const dirty = computed(() => open.value && (
  ((mode.value === "new" || mode.value === "edit") && JSON.stringify(draft.value) !== savedDraft.value)
  || (mode.value === "convert" && Boolean(assignee.value || dueDate.value))
  || Boolean(richTextToPlainText(comment.value)) || Boolean(pendingVideo.value || removeVideo.value) || taskDirty.value
));
const drawerTitle = computed(() => ({ new: "新增建议", edit: "编辑建议", convert: "转为任务", view: "建议详情" })[mode.value]);
watch(dirty, (value) => emit("dirty-change", Boolean(value)), { flush: "sync" });
watch(busy, (value) => emit("busy-change", Boolean(value)), { flush: "sync" });
watch(assignee, (value) => {
  const selected = employees.value.find((employee) => employee.userId === value);
  if (selected) selectedEmployee.value = selected;
});

function dateTime(value) {
  return value ? new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(value)) : "—";
}
function syncUrl() {
  const url = new URL(window.location.href);
  for (const [key, value] of [["keyword", keyword.value.trim()], ["view", scope.value === "all" ? "" : scope.value], ["creator", creator.value], ["from", fromDate.value], ["to", toDate.value], ["page", page.value > 1 ? page.value : ""], ["suggestion", open.value && item.value ? item.value.id : ""]]) {
    if (value) url.searchParams.set(key, String(value)); else url.searchParams.delete(key);
  }
  url.searchParams.delete("categoryId");
  url.searchParams.delete("state");
  url.searchParams.delete("new");
  window.history.replaceState(window.history.state, "", url);
  latestLocation = `${url.pathname}${url.search}`;
}
async function loadList() {
  const sequence = ++listSequence;
  loading.value = true;
  listError.value = "";
  try {
    const data = await props.apiGet(endpoint.value, { keyword: keyword.value.trim(), view: scope.value, creator: creator.value, from: fromDate.value, to: toDate.value, page: page.value });
    if (disposed || sequence !== listSequence) return;
    items.value = data.items || [];
    total.value = data.total || 0;
    unreadCount.value = data.unreadCount || 0;
    totalPages.value = data.totalPages || 1;
    page.value = data.page || 1;
    syncUrl();
  } catch (error) {
    if (!disposed && sequence === listSequence) listError.value = error.message || "建议加载失败";
  } finally {
    if (!disposed && sequence === listSequence) loading.value = false;
  }
}
function filterChanged() {
  window.clearTimeout(searchTimer);
  page.value = 1;
  syncUrl();
  loadList();
}
function searchChanged() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(filterChanged, 250);
}
function turnPage(value) { page.value = value; loadList(); }
function resetDraft(value = {}) {
  draft.value = { title: value.title || "", detailHtml: value.detailHtml || plainHtml(value.detail || "") };
  pendingVideo.value = null;
  removeVideo.value = false;
  videoError.value = "";
  savedDraft.value = JSON.stringify(draft.value);
  comment.value = "";
  commentOpen.value = false;
  commentError.value = "";
  assignee.value = "";
  dueDate.value = "";
  selectedEmployee.value = null;
  actionError.value = "";
  fieldErrors.value = {};
}
async function startNew() {
  selectedId.value = null;
  item.value = null;
  resetDraft();
  mode.value = "new";
  open.value = true;
  await nextTick();
  titleInput.value?.focus();
}
async function showDetail(id, nextMode = "view") {
  selectedId.value = id;
  const sequence = ++detailSequence;
  resetDraft();
  item.value = null;
  mode.value = "view";
  open.value = true;
  detailLoading.value = true;
  try {
    const data = await props.apiGet(`${endpoint.value}/${id}`);
    if (disposed || sequence !== detailSequence) return;
    item.value = data.item;
    items.value = items.value.map(entry => entry.id === data.item.id ? { ...entry, ...data.item } : entry);
    resetDraft(item.value);
    mode.value = ["edit", "convert"].includes(nextMode) && item.value[nextMode === "edit" ? "canEdit" : "canConvert"] ? nextMode : "view";
    syncUrl();
    if (mode.value === "convert") loadEmployees();
    if (nextMode === "view" && item.value.followUnread) await markRead(item.value, sequence);
  } catch (error) {
    if (!disposed && sequence === detailSequence) actionError.value = error.message || "建议详情加载失败";
  } finally {
    if (!disposed && sequence === detailSequence) detailLoading.value = false;
  }
}
function discard() {
  ++detailSequence;
  ++directorySequence;
  window.clearTimeout(employeeTimer);
  open.value = false;
  taskDrawerId.value = 0;
  taskDirty.value = false;
  taskBusy.value = false;
  deleteTarget.value = null;
  resetDraft();
  detailLoading.value = false;
  syncUrl();
}
function requestAction(action) {
  if (busy.value) return;
  if (dirty.value) emit("request-leave", action); else action();
}
function close() { requestAction(discard); }
function edit() { requestAction(() => { resetDraft(item.value); mode.value = "edit"; open.value = true; }); }
function convert() { requestAction(() => { resetDraft(item.value); mode.value = "convert"; open.value = true; loadEmployees(); }); }
function requestDelete(entry = item.value) {
  if (!entry?.canDelete) return;
  requestAction(() => { deleteError.value = ""; deleteTarget.value = entry; });
}
function cancelDelete() { if (!deleting.value) deleteTarget.value = null; }
async function deleteSuggestion() {
  if (busy.value || !deleteTarget.value) return;
  const target = deleteTarget.value;
  deleting.value = true;
  deleteError.value = "";
  try {
    await props.apiDelete(`${endpoint.value}/${target.id}`, { body: { revision: target.revision } });
    if (disposed) return;
    deleteTarget.value = null;
    if (item.value?.id === target.id) discard();
    showNotice("建议已删除。");
    publishChange();
    await loadList();
    await nextTick();
    if (!open.value) tableRef.value?.focus();
  } catch (error) {
    if (!disposed) deleteError.value = error.message || "删除失败，请重试";
  } finally { if (!disposed) deleting.value = false; }
}
function reloadDetail() {
  const id = selectedId.value;
  requestAction(() => { if (id) showDetail(id); });
}
function viewTask() {
  const id = item.value?.task?.id;
  if (!busy.value && item.value?.task?.available && Number.isSafeInteger(id) && id > 0) taskDrawerId.value = id;
}
async function refreshTaskProgress() {
  const id = selectedId.value;
  const sequence = ++detailSequence;
  try {
    const data = await props.apiGet(`${endpoint.value}/${id}`);
    if (disposed || sequence !== detailSequence || selectedId.value !== id) return;
    item.value = data.item;
    items.value = items.value.map(entry => entry.id === id ? { ...entry, ...data.item } : entry);
    publishChange();
    // Keep a discussion draft while the task drawer opens, changes or closes.
  } catch (error) {
    if (!disposed && sequence === detailSequence) actionError.value = error.message || "刷新任务进度失败";
  }
}
function taskChanged(id) {
  refreshTaskProgress();
  const type = "platform-feedback-workflow-changed";
  window.dispatchEvent(new CustomEvent(type, { detail: { id, appId: props.appId } }));
  if (window.parent !== window) window.parent.postMessage({ type, appId: props.appId, itemId: id }, window.location.origin);
}
async function closeTask() {
  taskReturning = true;
  taskDrawerId.value = 0;
  taskDirty.value = false;
  taskBusy.value = false;
  await refreshTaskProgress();
  await nextTick();
  if (!disposed && open.value && !taskDrawerId.value) taskButtonRef.value?.focus();
  taskReturning = false;
}
async function loadEmployees(value = "") {
  const sequence = ++directorySequence;
  directoryLoading.value = true;
  directoryError.value = "";
  try {
    const data = await props.apiGet("/api/feedback/directory/employees", { keyword: value.trim(), limit: 20, offset: 0 });
    if (disposed || sequence !== directorySequence) return;
    employees.value = (data.items || []).map((employee) => ({ ...employee, userId: String(employee.userId || employee.id), departmentText: (employee.departments || []).map((department) => department.name).join(" / ") || "未分配部门" }));
    orgRevision.value = String(data.orgRevision ?? "");
  } catch (error) {
    if (!disposed && sequence === directorySequence) directoryError.value = error.message || "负责人加载失败";
  } finally {
    if (!disposed && sequence === directorySequence) directoryLoading.value = false;
  }
}
function employeeSearch(value) {
  window.clearTimeout(employeeTimer);
  employeeTimer = window.setTimeout(() => loadEmployees(value), 200);
}
async function submit() {
  if (busy.value || mode.value === "view") return;
  fieldErrors.value = {};
  actionError.value = "";
  if (mode.value === "convert") {
    if (!assignee.value) fieldErrors.value.assignee = "请选择负责人";
    if (directoryLoading.value || directoryError.value || !orgRevision.value) {
      actionError.value = "请先加载最新的负责人目录";
      return;
    }
  } else {
    if (!draft.value.title.trim()) fieldErrors.value.title = "请填写建议标题";
    if (!richTextToPlainText(draft.value.detailHtml)) fieldErrors.value.detail = "请填写建议说明";
  }
  if (Object.keys(fieldErrors.value).length) return;
  saving.value = true;
  const actionMode = mode.value;
  let contentPersisted = false;
  try {
    let data;
    if (actionMode === "convert") {
      data = await props.apiPost(`${endpoint.value}/${item.value.id}/convert`, { revision: item.value.revision, assigneeUserId: assignee.value, expectedCompletionDate: dueDate.value, orgRevision: orgRevision.value });
    } else if (actionMode === "edit" && JSON.stringify(draft.value) === savedDraft.value) {
      data = { item: item.value };
    } else if (actionMode === "edit") {
      data = await props.apiPatch(`${endpoint.value}/${item.value.id}`, { ...draft.value, revision: item.value.revision });
    } else {
      data = await props.apiPost(endpoint.value, draft.value);
    }
    if (disposed) return;
    item.value = data.item;
    selectedId.value = item.value.id;
    if (actionMode !== "convert") {
      contentPersisted = true;
      // Content is already persisted. Retry attachments against this ID, never create another suggestion.
      mode.value = "edit";
      savedDraft.value = JSON.stringify(draft.value);
      if (pendingVideo.value) {
        const form = new FormData();
        form.append("file", pendingVideo.value);
        form.append("attachmentType", "video");
        form.append("revision", item.value.revision);
        const attached = await props.apiUpload(`${endpoint.value}/${item.value.id}/attachments`, form);
        item.value = attached.item;
        pendingVideo.value = null;
        removeVideo.value = false;
      } else if (removeVideo.value) {
        const removed = await props.apiDelete(`${endpoint.value}/${item.value.id}/attachments`, { body: { revision: item.value.revision } });
        item.value = removed.item;
        removeVideo.value = false;
      }
    }
    resetDraft(item.value);
    mode.value = "view";
    showNotice(actionMode === "convert" ? "已转为任务，可查看执行进度。" : "建议已保存。");
    publishChange();
    if (actionMode === "convert" && item.value.task?.id) publishTaskCreated(item.value.task.id);
    syncUrl();
    await loadList();
  } catch (error) {
    if (!disposed) actionError.value = contentPersisted && (pendingVideo.value || removeVideo.value)
      ? `建议内容已保存，附件操作失败：${error.message || '请重试'}。请重试保存。`
      : error.message || "保存失败，请重试";
  } finally {
    if (!disposed) saving.value = false;
  }
}
async function postComment() {
  if (busy.value || !commentOpen.value || !item.value) return;
  fieldErrors.value.comment = "";
  commentError.value = "";
  if (!richTextToPlainText(comment.value)) { fieldErrors.value.comment = "请填写讨论意见"; return; }
  saving.value = true;
  try {
    const data = await props.apiPost(`${endpoint.value}/${item.value.id}/comments`, { contentHtml: comment.value });
    if (disposed) return;
    item.value = data.item;
    comment.value = "";
    fieldErrors.value = {};
    showNotice("讨论意见已保存。");
    publishChange();
    await loadList();
    commentOpen.value = false;
  } catch (error) {
    if (!disposed) commentError.value = error.message || "讨论意见保存失败";
  } finally {
    if (!disposed) saving.value = false;
  }
}
function handleFocus() {
  // Task return already refreshes progress without replacing the discussion draft.
  if (!commentOpen.value && !taskDrawerId.value && !taskReturning && !dirty.value && !busy.value && !deleteTarget.value) {
    loadList();
    if (open.value && item.value && mode.value === "view") showDetail(item.value.id);
  }
}
function plainHtml(text) {
  const node = document.createElement("p");
  node.textContent = text;
  return text ? node.outerHTML.replace(/\n/g, "<br>") : "";
}
function showNotice(message) {
  notice.value = message;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { notice.value = ""; }, 3200);
}
function publishChange() {
  const detail = { appId: props.appId };
  window.dispatchEvent(new CustomEvent("platform-software-suggestions-changed", { detail }));
  if (window.parent !== window) window.parent.postMessage({ type: "platform-software-suggestions-changed", ...detail }, window.location.origin);
}
function publishTaskCreated(id) {
  const detail = { id, appId: props.appId };
  window.dispatchEvent(new CustomEvent(PLATFORM_FEEDBACK_CREATED_EVENT, { detail }));
  if (window.parent !== window) window.parent.postMessage({
    type: PLATFORM_FEEDBACK_CREATED_EVENT, appId: props.appId, itemId: id,
  }, window.location.origin);
}
async function markRead(entry, sequence = detailSequence) {
  try {
    const data = await props.apiPost(`${endpoint.value}/${entry.id}/read`, { activityVersion: entry.activityVersion, taskUpdatedAt: entry.taskUpdatedAt });
    if (disposed) return;
    // Only read the version actually delivered; a later discussion remains unread.
    if (sequence === detailSequence && item.value?.id === entry.id) item.value = data.item;
    publishChange();
    await loadList();
  } catch (error) {
    if (!disposed) {
      const message = error.message || "标记已读失败";
      if (open.value) actionError.value = message; else listError.value = message;
    }
  }
}
async function toggleFollow(entry) {
  if (busy.value) return;
  actionError.value = "";
  followingBusy.value = true;
  try {
    const data = await props.apiPost(`${endpoint.value}/${entry.id}/follow`, { follow: !entry.isFollowed });
    if (disposed) return;
    if (item.value?.id === entry.id) item.value = data.item;
    publishChange();
    await loadList();
  } catch (error) {
    if (!disposed) {
      const message = error.message || "关注操作失败";
      if (open.value) actionError.value = message; else listError.value = message;
    }
  }
  finally { followingBusy.value = false; }
}
function resetFilters() {
  keyword.value = ""; creator.value = ""; fromDate.value = ""; toDate.value = "";
  filterChanged();
}
function setScope(value) { requestAction(() => { scope.value = value; filterChanged(); }); }
function navigate(path) {
  requestAction(() => {
    discard();
    const params = new URL(path, window.location.origin).searchParams;
    scope.value = ["all", "mine", "following", "unread"].includes(params.get("view")) ? params.get("view") : "all";
    keyword.value = params.get("keyword") || "";
    creator.value = params.get("creator") || "";
    fromDate.value = params.get("from") || ""; toDate.value = params.get("to") || "";
    page.value = Math.max(1, Number(params.get("page")) || 1);
    const id = Number(params.get("suggestion"));
    loadList();
    if (params.get("new") === "1") startNew(); else if (id > 0) showDetail(id);
  });
}
function startTableDrag(event) {
  if (event.button !== 0 || event.target.closest("button,a,input,select,[role=combobox],textarea,[contenteditable]")) return;
  const node = event.currentTarget;
  tableDrag = { node, x: event.clientX, scroll: node.scrollLeft, moved: false };
  suppressTableClick = false;
}
function moveTableDrag(event) {
  if (!tableDrag) return;
  const delta = event.clientX - tableDrag.x;
  if (Math.abs(delta) > 6) { tableDrag.moved = true; tableDrag.node.scrollLeft = tableDrag.scroll - delta; event.preventDefault(); }
}
function endTableDrag() { if (tableDrag?.moved) suppressTableClick = true; tableDrag = null; }
function captureTableClick(event) {
  if (suppressTableClick) { suppressTableClick = false; event.preventDefault(); event.stopPropagation(); }
}
function scrollTable(event) {
  if (event.target !== event.currentTarget || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
  event.preventDefault(); event.currentTarget.scrollLeft += event.key === "ArrowRight" ? 120 : -120;
}
function previewImage(event) {
  const image = event.target.closest(".suggestions-rich img");
  if (!image || event.type === "keydown" && !["Enter", " "].includes(event.key)) return;
  event.preventDefault(); event.stopPropagation(); previewSource.value = image.src;
}
function decorateSuggestionImages() {
  bodyRef.value?.querySelectorAll(".suggestions-rich img").forEach(image => {
    image.setAttribute("role", "button"); image.setAttribute("tabindex", "0"); image.setAttribute("aria-label", "预览建议图片");
  });
}
watch([item, mode], async () => {
  await nextTick();
  decorateSuggestionImages();
});
defineExpose({ discard, navigate, getLocation: () => latestLocation });
onMounted(() => {
  loadList();
  const selected = Number(query.get("suggestion"));
  if (query.get("new") === "1") startNew(); else if (selected > 0) showDetail(selected);
  window.addEventListener("pointermove", moveTableDrag);
  window.addEventListener("pointerup", endTableDrag);
  window.addEventListener("pointercancel", endTableDrag);
  window.addEventListener("focus", handleFocus);
});
onBeforeUnmount(() => {
  disposed = true;
  window.clearTimeout(searchTimer);
  window.clearTimeout(employeeTimer);
  window.clearTimeout(toastTimer);
  window.removeEventListener("pointermove", moveTableDrag);
  window.removeEventListener("pointerup", endTableDrag);
  window.removeEventListener("pointercancel", endTableDrag);
  window.removeEventListener("focus", handleFocus);
  emit("dirty-change", false);
  emit("busy-change", false);
});
</script>

<template>
  <section class="suggestions-workspace" aria-labelledby="suggestions-page-title">
    <div class="suggestions-subnav"><h1 id="suggestions-page-title" class="sr-only">{{ title }}</h1>
      <nav class="suggestions-tabs" aria-label="建议列表范围"><button v-for="[value,label] in tabs" :key="value" type="button" :class="{active:scope===value}" :aria-pressed="scope===value" @click="setScope(value)">{{ label }}<span v-if="value === 'unread' && unreadCount" class="suggestions-unread-count">{{ unreadCount }}</span></button></nav>
    </div>
    <div class="suggestions-panel">
      <header class="suggestions-toolbar">
        <div><h2>{{ title }}</h2><p>先记录想法，讨论确认后再转为任务。</p></div>
        <div class="suggestions-actions">
          <button type="button" class="suggestions-button" :disabled="loading" @click="resetFilters">重置</button>
          <button type="button" class="suggestions-button" :disabled="loading" @click="loadList"><RefreshCw :size="15" aria-hidden="true" />刷新</button>
          <button type="button" class="suggestions-button primary" @click="requestAction(startNew)"><Plus :size="15" aria-hidden="true" />新增建议</button>
        </div>
      </header>
      <div v-if="listError" class="suggestions-empty error" role="alert"><p>{{ listError }}</p><button type="button" class="suggestions-button" @click="loadList">重新加载</button></div>
      <div v-else ref="tableRef" class="suggestions-table-scroll" tabindex="0" aria-label="优化建议列表，左右方向键可横向浏览" :aria-busy="loading" @pointerdown="startTableDrag" @click.capture="captureTableClick" @keydown="scrollTable">
        <table :aria-label="title">
          <colgroup><col><col style="width:130px"><col style="width:140px"><col style="width:260px"><col style="width:72px"><col style="width:72px"></colgroup>
          <thead>
            <tr><th scope="col">标题</th><th scope="col">状态</th><th scope="col">提出人</th><th scope="col">提出时间</th><th scope="col">讨论</th><th scope="col">附件</th></tr>
            <tr class="suggestions-filter-row"><th><input v-model="keyword" type="search" aria-label="搜索建议" maxlength="200" placeholder="筛选标题、说明" @input="searchChanged" @keydown.enter.prevent="filterChanged" /></th><th></th>
              <th><input v-model="creator" type="search" aria-label="筛选提出人" maxlength="200" placeholder="筛选提出人" @input="searchChanged" /></th>
              <th><div class="suggestions-date-filter"><input v-model="fromDate" type="date" aria-label="提出时间起始日期" @change="filterChanged" /><span>至</span><input v-model="toDate" type="date" aria-label="提出时间截止日期" @change="filterChanged" /></div></th><th></th><th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="loading"><td colspan="6"><div class="suggestions-empty" role="status">正在加载建议…</div></td></tr>
            <tr v-else-if="!items.length"><td colspan="6"><div class="suggestions-empty"><Lightbulb :size="28" aria-hidden="true" /><h3>{{ keyword || creator || fromDate || toDate || scope !== 'all' ? '没有符合条件的建议' : '还没有优化建议' }}</h3><p>把需要讨论的改进想法记录在这里。</p></div></td></tr>
            <tr v-for="entry in loading ? [] : items" :key="entry.id" :class="{selected:open && item?.id===entry.id}" @click="requestAction(() => showDetail(entry.id))">
              <td><div class="suggestions-title-cell"><Bell v-if="entry.followUnread" :size="14" class="suggestions-unread" role="img" aria-label="有未读动态" /><button type="button" class="suggestions-link title" @click.stop="requestAction(() => showDetail(entry.id))">{{ entry.title }}</button></div></td>
              <td class="center"><span class="suggestions-state" :data-state="entry.state">{{ entry.stateLabel || '待讨论' }}</span></td>
              <td>{{ entry.creatorName }}</td><td class="suggestions-date">{{ dateTime(entry.createdAt) }}</td>
              <td class="center">{{ entry.commentCount || 0 }}</td><td class="center"><span v-if="entry.attachmentCount" class="suggestions-attachment-count"><Paperclip :size="14" aria-hidden="true" />{{ entry.attachmentCount }}</span><span v-else>—</span></td>
            </tr>
          </tbody>
        </table>
      </div>
      <footer class="suggestions-pagination"><span>共 {{ total }} 条 · 每页 20 条</span><div class="suggestions-actions"><button type="button" class="suggestions-button" :disabled="page <= 1 || loading" @click="turnPage(page - 1)">上一页</button><span aria-live="polite">{{ page }} / {{ totalPages }}</span><button type="button" class="suggestions-button" :disabled="page >= totalPages || loading" @click="turnPage(page + 1)">下一页</button></div></footer>
    </div>
  </section>

  <PlatformDetailDrawer :open="open" labelled-by="suggestion-drawer-title" :suspended="suspended || commentOpen || !!previewSource || !!deleteTarget || !!taskDrawerId" :close-on-backdrop="!busy" :close-on-escape="!busy" @close="close">
    <form class="suggestions-drawer" novalidate @submit.prevent="submit">
      <header class="suggestions-drawer-header"><span class="suggestions-icon"><Lightbulb :size="22" aria-hidden="true" /></span><div><h2 id="suggestion-drawer-title">{{ drawerTitle }}</h2><p v-if="item">{{ item.code }}</p><p v-else>记录需要讨论的改进想法</p></div><div class="suggestions-header-actions"><button v-if="mode === 'view' && item" type="button" class="suggestions-follow" :class="{followed:item.isFollowed}" :disabled="busy" :aria-label="item.isFollowed ? '取消关注建议' : '关注建议'" :aria-pressed="!!item.isFollowed" :title="item.isFollowed ? '取消关注' : '关注建议'" @click="toggleFollow(item)"><Star :size="18" aria-hidden="true" /></button><button type="button" class="suggestions-close" aria-label="关闭建议详情" :disabled="busy" @click="close"><X :size="20" aria-hidden="true" /></button></div></header>
      <div ref="bodyRef" class="suggestions-drawer-body" :aria-busy="detailLoading" @click="previewImage" @keydown="previewImage">
        <p v-if="detailLoading" role="status">正在加载建议详情…</p>
        <template v-else>
          <section v-if="mode === 'new' || item" class="suggestions-group"><h3>建议内容</h3>
            <template v-if="mode === 'new' || mode === 'edit'">
              <label for="suggestion-title">建议标题 <span class="required">*</span></label><input id="suggestion-title" ref="titleInput" v-model="draft.title" maxlength="200" :disabled="saving" :aria-invalid="!!fieldErrors.title" :aria-describedby="fieldErrors.title ? 'suggestion-title-error' : undefined" /><p v-if="fieldErrors.title" id="suggestion-title-error" class="suggestions-field-error">{{ fieldErrors.title }}</p>
              <label for="suggestion-detail">建议说明 <span class="required">*</span></label><PlatformRichTextEditor editor-id="suggestion-detail" v-model="draft.detailHtml" aria-label="建议说明" placeholder="描述希望改进的内容，可粘贴图片" :disabled="saving" :invalid="!!fieldErrors.detail" :aria-describedby="fieldErrors.detail ? 'suggestion-detail-error' : ''" /><p v-if="fieldErrors.detail" id="suggestion-detail-error" class="suggestions-field-error">{{ fieldErrors.detail }}</p>
              <div class="suggestions-video-field"><PlatformVideoAttachmentField id="suggestion-video" v-model="pendingVideo" :existing-attachments="existingVideos" :disabled="saving" :uploading="saving && !!pendingVideo" :error="videoError" @invalid="videoError=$event" @dismiss-error="videoError=''" @remove-existing="removeVideo=true" /></div>
              <p v-if="removeVideo && !pendingVideo" class="suggestions-hint">保存后移除视频附件。<button type="button" class="suggestions-link" :disabled="saving" @click="removeVideo=false">撤销移除</button></p>
            </template>
            <template v-else><h4>{{ item.title }}</h4><div class="suggestions-rich" v-html="sanitizeRichHtml(item.detailHtml || plainHtml(item.detail))"></div><dl class="suggestions-metadata"><div><dt>提出人</dt><dd>{{ item.creatorName }}</dd></div><div><dt>提出时间</dt><dd>{{ dateTime(item.createdAt) }}</dd></div></dl>
              <div v-for="attachment in item.attachments" :key="attachment.id" class="suggestions-video-preview"><video :src="attachment.url" controls preload="metadata" :aria-label="attachment.originalName"></video><a class="suggestions-link" :href="attachment.downloadUrl" :download="attachment.originalName">{{ attachment.originalName }} · 下载</a></div>
            </template>
          </section>
          <section v-if="mode === 'convert'" class="suggestions-group"><h3>任务安排</h3><p class="suggestions-hint">建议内容、图片、视频附件和已有讨论将一起带入任务。</p><label for="suggestion-assignee">负责人 <span class="required">*</span></label><PlatformEmployeePicker input-id="suggestion-assignee" v-model="assignee" :employees="employees" :selected-employee="selectedEmployee" :loading="directoryLoading" :disabled="saving" :invalid="!!fieldErrors.assignee" @search="employeeSearch" /><p v-if="fieldErrors.assignee" class="suggestions-field-error">{{ fieldErrors.assignee }}</p><p v-if="directoryError" class="suggestions-field-error" role="alert">{{ directoryError }} <button type="button" class="suggestions-link" @click="loadEmployees()">重试</button></p><label for="suggestion-date">预计完成日期</label><input id="suggestion-date" v-model="dueDate" type="date" :disabled="saving" /></section>
          <section v-if="item?.task || item?.state === 'unavailable'" class="suggestions-group suggestions-task-group">
            <div class="suggestions-group-header"><h3>执行进度</h3><button type="button" class="suggestions-button" :disabled="busy || detailLoading" @click="reloadDetail"><RefreshCw :size="15" aria-hidden="true" />刷新进度</button></div>
            <dl v-if="item.task" class="suggestions-task-fields">
              <div class="suggestions-task-field"><dt><UserRound :size="14" aria-hidden="true" />负责人</dt><dd>{{ item.task.assigneeName || '未设置' }}</dd></div>
              <div class="suggestions-task-field"><dt><CalendarDays :size="14" aria-hidden="true" />预计完成日期</dt><dd class="suggestions-task-date">{{ item.task.expectedCompletionDate || '未设置' }}</dd></div>
            </dl>
            <div v-if="item.task" class="suggestions-task-status suggestions-task-field">
              <dl v-if="item.task.available"><dt><MousePointer2 :size="14" aria-hidden="true" />操作</dt><dd><button ref="taskButtonRef" type="button" class="suggestions-button" :disabled="busy" @click="viewTask">查看任务</button></dd></dl>
              <dl class="suggestions-task-state-field"><dt><ListChecks :size="14" aria-hidden="true" />任务状态</dt><dd><span class="suggestions-state suggestions-task-state" :data-state="item.state">{{ item.task.stateLabel || item.stateLabel }}</span></dd></dl>
            </div>
            <p v-if="item.state === 'unavailable'" class="suggestions-hint">关联任务已移除，原建议与讨论仍保留。</p>
          </section>
          <section v-if="item && mode === 'view'" class="suggestions-group suggestions-discussion-group" aria-labelledby="suggestion-comments-title">
            <header class="suggestions-discussion-header"><h3 id="suggestion-comments-title">讨论记录</h3><span class="suggestions-count">{{ item.comments?.length || 0 }} 条</span><button type="button" class="suggestions-button primary" :disabled="busy" aria-haspopup="dialog" @click="commentOpen=true"><Send :size="16" aria-hidden="true" />发表意见</button></header>
            <ol v-if="item.comments?.length" class="suggestions-comments" aria-label="讨论记录">
              <li v-for="entry in item.comments" :key="entry.id">
                <div class="suggestions-comment-header">
                  <span class="suggestions-comment-kind"><MessageSquareText :size="14" aria-hidden="true" />讨论意见</span>
                  <div class="suggestions-comment-meta"><span>{{ entry.creatorName }}</span><span aria-hidden="true">·</span><time :datetime="entry.createdAt">{{ dateTime(entry.createdAt) }}</time></div>
                </div>
                <div class="suggestions-rich suggestions-comment-content" v-html="sanitizeRichHtml(entry.contentHtml || plainHtml(entry.content))"></div>
              </li>
            </ol>
            <p v-else class="suggestions-comments-empty">还没有讨论记录。</p>
          </section>
        </template>
      </div>
      <div v-if="actionError" class="suggestions-error-bar" role="alert">{{ actionError }} <button v-if="selectedId" type="button" class="suggestions-link" :disabled="saving" @click="reloadDetail">重新加载建议</button></div>
      <footer class="suggestions-drawer-footer">
        <button v-if="mode !== 'view'" type="button" class="suggestions-button" :disabled="busy" @click="close">取消</button>
        <template v-if="!detailLoading">
          <button v-if="mode === 'view' && item?.canDelete" type="button" class="suggestions-button danger" :disabled="busy" @click="requestDelete()"><Trash2 :size="16" aria-hidden="true" />删除</button>
          <button v-if="mode === 'view' && item?.canEdit" type="button" class="suggestions-button" :disabled="busy" @click="edit">编辑</button>
          <button v-if="mode === 'view' && item?.canConvert" type="button" class="suggestions-button primary" :disabled="busy" @click="convert"><ArrowRightLeft :size="16" aria-hidden="true" />转为任务</button>
          <button v-if="mode !== 'view'" type="submit" class="suggestions-button primary" :disabled="saving || (mode === 'convert' && (directoryLoading || !!directoryError))"><Save :size="16" aria-hidden="true" />{{ saving ? '正在保存…' : mode === 'convert' ? '确认转为任务' : '保存建议' }}</button>
        </template>
      </footer>
    </form>
  </PlatformDetailDrawer>
  <PlatformSuggestionCommentDialog :open="commentOpen" v-model="comment" :busy="saving" :suspended="suspended" :error="commentError" :field-error="fieldErrors.comment" @close="commentOpen=false" @submit="postComment" />
  <PlatformConfirmDialog :open="!!deleteTarget" title="删除建议" :message="`确认删除「${deleteTarget?.title || ''}」？删除后将从列表和提醒中移除，原内容、讨论、附件和关联任务保留。`" :busy="deleting" :error="deleteError" :suspended="suspended" @cancel="cancelDelete" @confirm="deleteSuggestion" />
  <PlatformImagePreviewDialog :open="!!previewSource" :source="previewSource" @close="previewSource=''" />
  <PlatformFeedbackTaskDrawer :item-id="taskDrawerId" :suspended="suspended" :return-focus-element="taskButtonRef" @close="closeTask" @changed="taskChanged" @dirty-change="taskDirty=$event" @busy-change="taskBusy=$event" />
  <Teleport to="body"><div v-if="notice" class="suggestions-toast" role="status" aria-live="polite">{{ notice }}</div></Teleport>
</template>

<style scoped>
.suggestions-workspace { --suggestion-row-height: 48px; display: flex; flex: 1; flex-direction: column; min-height: 0; color: var(--mj-body); }
.suggestions-subnav { display: flex; align-items: center; min-height: 48px; padding: 8px var(--mj-space); border-bottom: 1px solid var(--mj-border); background: var(--mj-surface); }
.suggestions-subnav h1 { margin: 0; padding: 6px var(--mj-space); border-radius: var(--mj-control-radius); font-size: var(--mj-text-size); color: var(--mj-surface); background: var(--mj-text); }
.suggestions-panel { display: flex; flex: 1; flex-direction: column; min-height: 0; margin: var(--mj-space); overflow: hidden; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); }
.suggestions-toolbar, .suggestions-pagination { display: flex; justify-content: space-between; align-items: center; gap: var(--mj-space); padding: var(--mj-space); flex-shrink: 0; }
.suggestions-toolbar { border-bottom: 1px solid var(--mj-border); }
.suggestions-toolbar h2 { margin: 0; color: var(--mj-text); font-size: var(--mj-text-size); }
.suggestions-toolbar p, .suggestions-hint { margin: 6px 0 0; font-size: var(--mj-caption-size); color: var(--mj-muted); line-height: 1.8; }
.suggestions-actions { display: flex; gap: 8px; align-items: center; }
.suggestions-button { display: inline-flex; height: var(--mj-control-height); flex-shrink: 0; align-items: center; justify-content: center; gap: 6px; padding: 0 var(--mj-space); border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); color: var(--mj-body); font-weight: 600; cursor: pointer; text-decoration: none; }
.suggestions-button:hover:enabled { border-color: var(--mj-primary); color: var(--mj-primary); }
.suggestions-button.primary { background: var(--mj-primary); border-color: var(--mj-primary); color: var(--mj-surface); }
.suggestions-button.primary:hover:enabled { background: var(--mj-primary-hover); color: var(--mj-surface); }
.suggestions-button.danger, .suggestions-link.danger { color: var(--mj-danger); }
.suggestions-button.danger:hover:enabled { border-color: var(--mj-danger); color: var(--mj-danger); }
.suggestions-button:disabled, .suggestions-close:disabled { opacity: .5; cursor: not-allowed; }
.suggestions-filters { display: flex; gap: var(--mj-space); align-items: end; padding: var(--mj-space); border-bottom: 1px solid var(--mj-border); background: var(--mj-surface-soft); }
.suggestions-filters > div { width: min(360px, 45%); display: grid; gap: 6px; font-size: var(--mj-caption-size); }
.suggestions-filters > div:last-child { width: 160px; }
input, textarea, select { width: 100%; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); color: var(--mj-text); padding: 8px 10px; font: inherit; }
input, select { height: var(--mj-control-height); }
textarea { resize: vertical; line-height: 1.8; min-height: 96px; }
[aria-invalid="true"] { border-color: var(--mj-danger); }
.suggestions-table-scroll { overflow: auto; flex: 1; min-height: 0; scrollbar-width: none; }
.suggestions-table-scroll::-webkit-scrollbar { display: none; }
table { width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }
th, td { padding: 10px var(--mj-space); border-bottom: 1px solid var(--mj-table-border); border-right: 1px solid var(--mj-table-border); }
th { background: var(--mj-surface-soft); color: var(--mj-body); white-space: nowrap; }
td { height: var(--suggestion-row-height); }

tr:hover { background: var(--mj-primary-soft); }
.suggestions-date { white-space: nowrap; font-variant-numeric: tabular-nums; font-size: var(--mj-caption-size); color: var(--mj-muted); }
.suggestions-link { padding: 0; border: 0; background: transparent; color: var(--mj-primary); cursor: pointer; font: inherit; text-decoration: none; }
.suggestions-link:hover { text-decoration: underline; }
.suggestions-link.title { min-width: 0; text-align: left; line-height: 1.6; font-weight: 600; overflow-wrap: anywhere; }
.suggestions-state { display: inline-block; padding: 3px 7px; border-radius: 6px; background: var(--mj-workspace); color: var(--mj-muted); font-size: var(--mj-caption-size); white-space: nowrap; }
.suggestions-state[data-state="processing"], .suggestions-state[data-state="review"] { background: var(--mj-primary-soft); color: var(--mj-primary); }
.suggestions-state[data-state="archived"] { color: var(--mj-success); }
.suggestions-state[data-state="completed"], .suggestions-state[data-state="pending_abort"] { color: var(--mj-warning); }
.suggestions-pagination { border-top: 1px solid var(--mj-border); font-size: var(--mj-caption-size); color: var(--mj-muted); }
.suggestions-empty { display: flex; flex: 1; flex-direction: column; align-items: center; justify-content: center; gap: 10px; padding: 40px var(--mj-space); color: var(--mj-muted); }
.suggestions-empty h3, .suggestions-empty p { margin: 0; }
.suggestions-empty h3 { font-size: var(--mj-text-size); color: var(--mj-body); }
.suggestions-empty.error, .suggestions-field-error, .required { color: var(--mj-danger); }
.suggestions-notice { padding: 8px var(--mj-space); margin: 0; background: var(--mj-primary-soft); color: var(--mj-primary); font-size: var(--mj-caption-size); }
.suggestions-drawer { display: flex; flex-direction: column; height: 100%; min-height: 0; font-family: var(--mj-font); color: var(--mj-body); font-size: var(--mj-text-size); }
.suggestions-drawer-header { display: flex; align-items: center; gap: var(--mj-space); padding: 16px 20px; border-bottom: 1px solid var(--mj-border); background: var(--mj-surface); }
.suggestions-drawer-header h2 { margin: 0; color: var(--mj-text); font-size: 18px; }
.suggestions-drawer-header p { margin: 6px 0 0; color: var(--mj-muted); font-size: var(--mj-caption-size); }
.suggestions-icon { display: flex; flex-shrink: 0; justify-content: center; align-items: center; width: 40px; height: 40px; border-radius: 50%; background: var(--mj-primary-soft); color: var(--mj-primary); }
.suggestions-close { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 50%; border: 1px solid var(--mj-border); background: var(--mj-surface); color: var(--mj-muted); cursor: pointer; }
.suggestions-drawer-body { flex: 1; min-height: 0; overflow-y: auto; padding: 20px; background: var(--mj-workspace); }
.suggestions-group { margin-bottom: 16px; padding: 16px; border: 1px solid var(--mj-border); border-radius: var(--mj-control-radius); background: var(--mj-surface); }
.suggestions-group h3 { border-left: 3px solid var(--mj-primary); padding-left: 8px; margin: 0 0 16px; color: var(--mj-text); font-size: var(--mj-text-size); }
.suggestions-group-header { display: flex; align-items: center; justify-content: space-between; gap: var(--mj-space); margin-bottom: 16px; }
.suggestions-group-header h3 { margin-bottom: 0; }
.suggestions-task-group {
  --suggestion-task-padding: 20px;
  --suggestion-task-heading-size: 13px;
  --suggestion-task-value-size: 15px;
  --suggestion-task-column-gap: 32px;
  --suggestion-task-field-padding: 8px;
  --suggestion-task-label-gap: 2px;
  --suggestion-task-badge-height: 24px;
  --suggestion-task-badge-padding: 10px;
  --suggestion-task-shadow: 0 1px 2px rgb(0 0 0 / 5%);
  padding: var(--suggestion-task-padding);
  box-shadow: var(--suggestion-task-shadow);
}
.suggestions-task-group .suggestions-group-header { margin-bottom: var(--suggestion-task-padding); }
.suggestions-task-group h3 { font-size: var(--suggestion-task-heading-size); font-weight: 600; }
.suggestions-task-fields, .suggestions-task-status { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: var(--suggestion-task-column-gap); margin: 0; }
.suggestions-task-field { min-width: 0; padding: var(--suggestion-task-field-padding) 0; border-bottom: 1px solid var(--mj-surface-soft); }
.suggestions-task-field dt { display: flex; align-items: center; gap: var(--suggestion-task-field-padding); color: var(--mj-muted); font-size: var(--mj-caption-size); line-height: 1.5; }
.suggestions-task-field dt svg { flex-shrink: 0; }
.suggestions-task-field dd { margin: var(--suggestion-task-label-gap) 0 0; color: var(--mj-text); font-size: var(--suggestion-task-value-size); font-weight: 600; line-height: 1.6; overflow-wrap: anywhere; }
.suggestions-task-date { font-variant-numeric: tabular-nums; }
.suggestions-task-status { align-items: start; margin-top: var(--mj-space); }
.suggestions-task-status dl { margin: 0; }
.suggestions-task-state-field { grid-column: 2; }
.suggestions-task-status .suggestions-button { font-size: var(--mj-text-size); }
.suggestions-task-state { display: inline-flex; align-items: center; min-height: var(--suggestion-task-badge-height); padding: var(--suggestion-task-label-gap) var(--suggestion-task-badge-padding); border: 1px solid var(--mj-border); border-color: color-mix(in srgb, currentColor 20%, var(--mj-surface)); border-radius: 999px; font-weight: 600; line-height: 1.4; }
.suggestions-task-state[data-state="archived"] { background: color-mix(in srgb, var(--mj-success) 7%, var(--mj-surface)); }
.suggestions-task-state[data-state="completed"], .suggestions-task-state[data-state="pending_abort"] { background: color-mix(in srgb, var(--mj-warning) 7%, var(--mj-surface)); }
.suggestions-group h4 { margin: 0 0 var(--mj-space); color: var(--mj-text); font-size: 15px; line-height: 1.7; overflow-wrap: anywhere; }
.suggestions-group label { display: block; margin: 16px 0 6px; font-size: var(--mj-caption-size); color: var(--mj-muted); }
.suggestions-field-error { margin: 6px 0; font-size: var(--mj-caption-size); }
.suggestions-metadata { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--mj-space); margin: 16px 0; }
.suggestions-metadata dt { color: var(--mj-muted); font-size: var(--mj-caption-size); }
.suggestions-metadata dd { margin: 6px 0 0; color: var(--mj-text); }
.suggestions-discussion-group {
  --suggestion-discussion-inset: 20px;
  --suggestion-discussion-row-padding: 16px;
  --suggestion-discussion-heading-size: 13px;
  --suggestion-discussion-shadow: 0 1px 2px rgb(0 0 0 / 5%);
  padding: 0;
  overflow: hidden;
  box-shadow: var(--suggestion-discussion-shadow);
}
.suggestions-discussion-header { display: flex; align-items: center; gap: 8px; padding: var(--suggestion-discussion-row-padding) var(--suggestion-discussion-inset); border-bottom: 1px solid var(--mj-surface-soft); }
.suggestions-discussion-header h3 { margin: 0; font-size: var(--suggestion-discussion-heading-size); font-weight: 600; }
.suggestions-discussion-header .suggestions-count { margin-left: 0; }
.suggestions-discussion-header > .suggestions-button { margin-left: auto; }
.suggestions-comments { list-style: none; padding: 0; margin: 0; }
.suggestions-comments > li { padding: var(--suggestion-discussion-row-padding) var(--suggestion-discussion-inset); border-bottom: 1px solid var(--mj-surface-soft); }
.suggestions-comments > li:last-child { border-bottom: 0; }
.suggestions-comment-header { display: flex; flex-wrap: wrap; align-items: start; justify-content: space-between; gap: 8px var(--suggestion-discussion-row-padding); font-size: var(--mj-caption-size); line-height: 2; }
.suggestions-comment-kind { display: inline-flex; align-items: center; gap: 6px; color: var(--mj-muted); font-weight: 600; }
.suggestions-comment-kind svg { flex-shrink: 0; }
.suggestions-comment-meta { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 0 6px; min-width: 0; max-width: 100%; margin-left: auto; color: var(--mj-muted); overflow-wrap: anywhere; }
.suggestions-comment-meta time { white-space: nowrap; font-variant-numeric: tabular-nums; }
.suggestions-rich.suggestions-comment-content { margin-top: var(--mj-space); color: var(--mj-body); font-size: var(--mj-text-size); font-weight: 500; line-height: 1.75; }
.suggestions-comment-content :deep(p:first-child) { margin-top: 0; }
.suggestions-comment-content :deep(p:last-child) { margin-bottom: 0; }
.suggestions-comments-empty { margin: 0; padding: calc(var(--suggestion-discussion-row-padding) * 2) var(--suggestion-discussion-inset); color: var(--mj-muted); font-size: var(--mj-text-size); text-align: center; }
.suggestions-count { margin-left: 6px; font-size: var(--mj-caption-size); color: var(--mj-muted); font-weight: 400; }
.suggestions-group > .suggestions-button { margin-top: var(--mj-space); }
.suggestions-error-bar { padding: 10px 20px; border-top: 1px solid var(--mj-border); background: var(--mj-surface); color: var(--mj-danger); }
.suggestions-drawer-footer { display: flex; justify-content: center; gap: var(--mj-space); flex-shrink: 0; padding: 14px 20px; border-top: 1px solid var(--mj-border); background: var(--mj-surface); }

.sr-only { position:absolute; width:1px; height:1px; padding:0; overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; }
.suggestions-tabs { display:flex; gap:8px; }
.suggestions-tabs button { display:flex; align-items:center; gap:6px; padding:6px 12px; border:0; border-radius:6px; background:transparent; color:var(--mj-body); font-size:13px; font-weight:600; cursor:pointer; }
.suggestions-tabs button.active { background:var(--mj-text); color:var(--mj-surface); }
.suggestions-unread-count { min-width:18px; border-radius:9px; background:var(--mj-danger); color:white; padding:0 4px; font-size:11px; }
table { table-layout:fixed; min-width:900px; }
thead { position:sticky; top:0; z-index:1; }
th { height:38px; font-size:12px; text-align:center; }
th,td { padding:7px 10px; }
td { height:44px; cursor:pointer; }
.suggestions-filter-row th { height:42px; padding:4px 6px; background:var(--mj-surface); }
.suggestions-filter-row input { height:30px; font-size:12px; padding:4px 6px; }
.suggestions-filter-row :deep(.platform-search-select-trigger) { height:30px; border-radius:6px; }
.suggestions-filter-row :deep(.platform-search-select-input) { height:30px; font-size:12px; }
.suggestions-date-filter { display:flex; align-items:center; gap:4px; }
.suggestions-date-filter input { min-width:0; padding:2px; }
.suggestions-title-cell { display:flex; align-items:flex-start; gap:6px; }
.suggestions-unread { flex-shrink:0; margin-top:3px; color:var(--mj-danger); }
.suggestions-header-actions { display:flex; align-items:center; gap:8px; margin-left:auto; }
.suggestions-header-actions .suggestions-follow { width:36px; height:36px; border:1px solid var(--mj-border); border-radius:50%; }
.suggestions-follow { display:grid; place-items:center; padding:5px; background:transparent; border:0; border-radius:4px; color:var(--mj-muted); cursor:pointer; }
.suggestions-follow.followed { color:var(--mj-primary); }
.suggestions-follow.followed :deep(svg) { fill:var(--mj-primary-soft); }
.suggestions-follow:disabled { opacity:.5; }
.center { text-align:center; }
.suggestions-attachment-count { display:inline-flex; align-items:center; gap:4px; }
tr.selected { background:var(--mj-primary-soft); }
.suggestions-rich { line-height:1.8; overflow-wrap:anywhere; }
.suggestions-rich :deep(img) { max-width:100%; max-height:360px; object-fit:contain; cursor:zoom-in; }
@media (min-width: 768px) {
  /* Match the proposal detail and shared rich-text editor thumbnails. */
  .suggestions-rich :deep(img) {
    --suggestions-image-size: 4.5rem;
    display: inline-block;
    width: var(--suggestions-image-size);
    height: var(--suggestions-image-size);
    aspect-ratio: 1 / 1;
    margin: 0 0.375rem 0 0;
    border: 1px solid var(--mj-border);
    border-radius: 4px;
    background: var(--mj-surface-soft);
    object-fit: cover;
    vertical-align: text-bottom;
  }
  .suggestions-rich :deep(img:focus-visible) {
    outline: 2px solid var(--mj-primary);
    outline-offset: 2px;
  }
}
.suggestions-rich :deep(p) { margin:8px 0; }
.suggestions-rich :deep(a) { color:var(--mj-primary); }
.suggestions-rich :deep(ul), .suggestions-rich :deep(ol) { padding-left:24px; }
.suggestions-rich :deep(ul) { list-style:disc; }
.suggestions-rich :deep(ol) { list-style:decimal; }
.suggestions-video-field { margin-top:16px; }
.suggestions-video-preview { display:grid; gap:8px; margin-top:16px; }
.suggestions-video-preview video { max-width:100%; width:100%; max-height:300px; border-radius:6px; background:#0f172a; }
.suggestions-toast { position:fixed; top:72px; right:24px; z-index:1500; max-width:360px; padding:11px 14px; border:1px solid #bbf7d0; border-radius:8px; background:#f0fdf4; color:#166534; box-shadow:0 12px 28px rgb(15 23 42 / 14%); font:600 14px/1.5 var(--mj-font); }
  html[data-platform-layout="desktop"] .suggestions-rich :deep(img) {
    --suggestions-image-size: 4.5rem;
    display: inline-block;
    width: var(--suggestions-image-size);
    height: var(--suggestions-image-size);
    aspect-ratio: 1 / 1;
    margin: 0 0.375rem 0 0;
    border: 1px solid var(--mj-border);
    border-radius: 4px;
    background: var(--mj-surface-soft);
    object-fit: cover;
    vertical-align: text-bottom;
  }
  html[data-platform-layout="desktop"] .suggestions-rich :deep(img:focus-visible) {
    outline: 2px solid var(--mj-primary);
    outline-offset: 2px;
  }
</style>
